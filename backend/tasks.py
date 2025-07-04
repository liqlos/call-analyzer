import os
import time
import json
import logging
import threading
import traceback
import hashlib
import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass, field, asdict
from enum import Enum
import uuid
import shutil

# Database imports
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from models import ProcessedFile, Base

# Speech-to-text imports
from speech_to_text import SpeechToTextProcessor

logger = logging.getLogger(__name__)

class TaskStatus(str, Enum):
    PENDING = "pending"
    UPLOADING = "uploading"
    TRANSCRIBATION = "transcribation"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

@dataclass
class TaskProgress:
    current: int = 0
    total: int = 0
    message: str = ""
    percent: float = 0.0

@dataclass
class FileProcessingStatus:
    filename: str
    status: TaskStatus = TaskStatus.PENDING
    progress: float = 0.0
    error: Optional[str] = None
    result: Optional[Dict] = None

@dataclass
class AudioProcessingTask:
    task_id: str
    output_dir: str
    language: str = "ru"
    status: TaskStatus = TaskStatus.PENDING
    progress: TaskProgress = field(default_factory=TaskProgress)
    files: List[FileProcessingStatus] = field(default_factory=list)
    error: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    
    def add_file(self, filename: str, file_path: str = None):
        """Add a new file to be processed.
        
        Args:
            filename: The name of the file
            file_path: Optional path to the file (will be stored in the result)
        """
        file_status = FileProcessingStatus(filename=filename)
        if file_path:
            file_status.result = {"file_path": file_path}
        self.files.append(file_status)
        self._update_overall_progress()
    
    def update_file_status(self, filename: str, status: TaskStatus, error: Optional[str] = None, result: Optional[Dict] = None):
        """Update status of a file."""
        for file in self.files:
            if file.filename == filename:
                file.status = status
                file.error = error
                file.result = result
                if status == TaskStatus.COMPLETED:
                    file.progress = 1.0
                self._update_overall_progress()
                return
        
    def _update_overall_progress(self):
        """Update overall task progress based on individual file statuses."""
        if not self.files:
            self.progress.current = 0
            self.progress.total = 1
            self.progress.percent = 0.0
            return
            
        total_files = len(self.files)
        completed = sum(1 for f in self.files if f.status == TaskStatus.COMPLETED)
        processing = sum(1 for f in self.files if f.status == TaskStatus.TRANSCRIBATION)
        
        if completed == total_files:
            self.status = TaskStatus.COMPLETED
        elif processing > 0 or any(f.status == TaskStatus.TRANSCRIBATION for f in self.files):
            self.status = TaskStatus.TRANSCRIBATION
        
        self.progress.current = completed
        self.progress.total = total_files
        self.progress.percent = (completed / total_files * 100) if total_files > 0 else 0
        self.updated_at = time.time()
    
    def update_progress(self, current: int, total: int, message: str = ""):
        self.progress.current = current
        self.progress.total = total
        self.progress.message = message
        self.progress.percent = (current / total * 100) if total > 0 else 0
        self.updated_at = time.time()
    
    def to_dict(self) -> Dict[str, Any]:
        result = asdict(self)
        # Convert enums to strings
        result["status"] = self.status.value
        for file_status in result.get("files", []):
            if "status" in file_status:
                file_status["status"] = file_status["status"].value
        
        # Add progress information
        result["progress"] = asdict(self.progress)
        result["created_at"] = datetime.datetime.fromtimestamp(self.created_at).isoformat()
        result["updated_at"] = datetime.datetime.fromtimestamp(self.updated_at).isoformat()
        
        # Add summary information
        result["processed_files"] = sum(1 for f in self.files if f.status in [TaskStatus.COMPLETED, TaskStatus.FAILED])
        result["total_files"] = len(self.files)
        result["queued_files"] = sum(1 for f in self.files if f.status == TaskStatus.PENDING)
        result["processing_files"] = sum(1 for f in self.files if f.status == TaskStatus.TRANSCRIBATION)
        result["completed_files"] = sum(1 for f in self.files if f.status == TaskStatus.COMPLETED)
        result["failed_files"] = sum(1 for f in self.files if f.status == TaskStatus.FAILED)
        
        return result

class TaskManager:
    def __init__(self, output_dir: str, model_name: str = "medium"):
        self.tasks: Dict[str, AudioProcessingTask] = {}
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.model_name = model_name
        self.lock = threading.Lock()
        
        # Speaker diarization settings
        self.diarization_enabled = bool(os.getenv("DIARIZATION_ENABLED", "true").lower() == "true")
        self.match_speakers = bool(os.getenv("MATCH_SPEAKERS", "true").lower() == "true")
        self.min_speaker_similarity = float(os.getenv("MIN_SPEAKER_SIMILARITY", "0.6"))
        self.min_segment_duration = float(os.getenv("MIN_SEGMENT_DURATION", "0.5"))
        
        # Initialize database
        # Use same persistent database as models.py
        self.db_url = os.getenv("DATABASE_URL", "sqlite:////data/call_analyzer.db")
        self.engine = create_engine(self.db_url)
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        
        # Create tables if they don't exist
        Base.metadata.create_all(bind=self.engine)
        
        self._initialize_processor()
        
        # Initialize speaker manager if needed
        if self.diarization_enabled and self.match_speakers:
            from speaker_manager import init_speaker_manager
            speaker_data_dir = os.getenv("SPEAKER_DATA_DIR", "./speaker_data")
            os.makedirs(speaker_data_dir, exist_ok=True)
            init_speaker_manager(speaker_data_dir)
    
    def _initialize_processor(self):
        """Initialize the speech-to-text processor."""
        try:
            self.processor = SpeechToTextProcessor(model_name=self.model_name)
            logger.info("Speech-to-text processor initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize speech-to-text processor: {e}")
            raise
    
    def update_model(self, new_model_name: str):
        """Hot-swap Whisper model inside the running TaskManager."""
        if new_model_name == self.model_name:
            logger.info("TaskManager already using Whisper model '%s'", new_model_name)
            return
        logger.info("Updating TaskManager Whisper model from '%s' to '%s'", self.model_name, new_model_name)
        self.model_name = new_model_name
        # Re-initialize the speech-to-text processor with the new model
        self._initialize_processor()
    
    def update_speaker_similarity(self, new_similarity: float):
        """Hot-update the minimum speaker similarity threshold used during processing."""
        try:
            new_val = float(new_similarity)
        except (TypeError, ValueError):
            logger.warning("Invalid speaker similarity value: %s", new_similarity)
            return
        if not 0.0 <= new_val <= 1.0:
            logger.warning("Speaker similarity %.3f out of range [0,1]", new_val)
            return
        if abs(new_val - self.min_speaker_similarity) < 1e-6:
            logger.info("Speaker similarity unchanged (%.2f)", new_val)
            return
        logger.info("Updating min speaker similarity from %.2f to %.2f", self.min_speaker_similarity, new_val)
        self.min_speaker_similarity = new_val

    def create_task(self, language: str = "ru") -> str:
        """
        Create a new batch audio processing task.
        
        Args:
            language: Language code for transcription
            
        Returns:
            Task ID
        """
        task_id = str(uuid.uuid4())
        output_dir = self.output_dir / task_id
        output_dir.mkdir(parents=True, exist_ok=True)
        
        task = AudioProcessingTask(
            task_id=task_id,
            output_dir=str(output_dir),
            language=language
        )
        
        with self.lock:
            self.tasks[task_id] = task
        
        return task_id
        
    def add_files_to_task(self, task_id: str, file_paths: List[str]) -> bool:
        """
        Add files to an existing task for batch processing.
        
        Args:
            task_id: ID of the task to add files to
            file_paths: List of file paths to process
            
        Returns:
            True if files were added successfully, False otherwise
        """
        with self.lock:
            if task_id not in self.tasks:
                return False
                
            task = self.tasks[task_id]
            
            # Add files to task with full path
            for file_path in file_paths:
                # Store both the basename and full path
                task.add_file(os.path.basename(file_path), file_path=file_path)
                
            # If this is the first batch of files, start processing
            if len(task.files) == len(file_paths):
                self._start_processing(task_id)
                
        return True
        
    def _start_processing(self, task_id: str):
        """Start processing files for a task in a background thread."""
        thread = threading.Thread(
            target=self._process_audio_task,
            args=(task_id,),
            daemon=True
        )
        thread.start()
    
    def get_task(self, task_id: str) -> Optional[Dict]:
        """
        Get task information by ID.
        
        Args:
            task_id: Task ID
            
        Returns:
            Task information as a dictionary, or None if not found
        """
        with self.lock:
            task = self.tasks.get(task_id)
            return task.to_dict() if task else None
    
    def list_tasks(self, limit: int = 100, offset: int = 0) -> List[Dict]:
        """
        List all tasks with pagination.
        
        Args:
            limit: Maximum number of tasks to return
            offset: Number of tasks to skip
            
        Returns:
            List of task dictionaries
        """
        with self.lock:
            tasks = list(self.tasks.values())
            # Sort by creation time, newest first
            tasks.sort(key=lambda t: t.created_at, reverse=True)
            return [t.to_dict() for t in tasks[offset:offset + limit]]
    
    def _process_audio_task(self, task_id: str) -> None:
        """
        Process audio files in a background thread.
        
        Args:
            task_id: ID of the task to process
        """
        with self.lock:
            if task_id not in self.tasks:
                logger.error(f"Task {task_id} not found")
                return
            
            task = self.tasks[task_id]
            task.status = TaskStatus.TRANSCRIBATION
            task.updated_at = time.time()
            
            # Get list of files to process
            files_to_process = [f for f in task.files if f.status == TaskStatus.PENDING]
            
            if not files_to_process:
                logger.info(f"No files to process for task {task_id}")
                return
        
        try:
            db = self.SessionLocal()
            try:
                for file_status in files_to_process:
                    filename = file_status.filename
                    # Get the stored file_path from the file_status.result dictionary
                    file_path = file_status.result.get("file_path") if file_status.result else None
                    
                    # If no file_path is stored, try to construct it from the output_dir
                    if file_path and os.path.exists(file_path):
                        audio_path = Path(file_path)
                    else:
                        # Try the uploads directory as fallback
                        audio_path = Path(task.output_dir) / "uploads" / filename
                    
                    # Skip if file doesn't exist
                    if not audio_path.exists():
                        task.update_file_status(filename, TaskStatus.FAILED, f"File not found: {audio_path}")
                        continue
                        
                    # Check if file is already processed
                    file_hash = ProcessedFile.compute_file_hash(str(audio_path))
                    existing_file = db.query(ProcessedFile).filter(ProcessedFile.file_hash == file_hash).first()
                    
                    if existing_file:
                        logger.info(f"Skipping duplicate file (already processed): {filename}")
                        task.update_file_status(
                            filename, 
                            TaskStatus.COMPLETED,
                            result={"message": "Skipped - already processed"}
                        )
                        continue
                        
                    # Update file status to processing
                    task.update_file_status(filename, TaskStatus.TRANSCRIBATION)
                    
                    try:
                        # Create directory for this file's output
                        file_output_dir = Path(task.output_dir) / "files" / Path(filename).stem
                        file_output_dir.mkdir(parents=True, exist_ok=True)
                        
                        # Transcribe audio with speaker diarization
                        segments, detected_language = self.processor.transcribe_audio(
                            str(audio_path),
                            language=task.language,
                            initial_prompt="Стиль разговора: телефонный разговор.",
                            diarize=self.diarization_enabled,
                            match_speakers=self.match_speakers,
                            min_speaker_similarity=self.min_speaker_similarity,
                            min_segment_duration=self.min_segment_duration
                        )
                        
                        # Prepare output
                        output_path = file_output_dir / "transcription.json"
                        result = {
                            "audio_file": filename,
                            "language": detected_language,
                            "segments": segments,
                            "metadata": {
                                "model": self.model_name,
                                "processing_time": time.time() - task.created_at,
                                "created_at": datetime.datetime.now().isoformat()
                            }
                        }
                        
                        # Save transcription to file
                        with open(output_path, 'w', encoding='utf-8') as f:
                            json.dump(result, f, ensure_ascii=False, indent=2)
                        
                        # Add to processed files database
                        # Extract just the language code if detected_language is a dict, otherwise use as is
                        language_code = detected_language.get('language') if isinstance(detected_language, dict) else detected_language
                        
                        processed_file = ProcessedFile(
                            file_hash=file_hash,
                            file_path=str(audio_path),
                            file_name=filename,
                            file_size=os.path.getsize(audio_path),
                            transcription_path=str(output_path),
                            language=language_code,  # Store only the language code as string
                            model_used=self.model_name,
                            processing_time=time.time() - task.created_at
                        )
                        db.add(processed_file)
                        db.commit()
                        
                        # Update task status
                        task.update_file_status(
                            filename,
                            TaskStatus.COMPLETED,
                            result=result
                        )
                        
                        logger.info(f"Processed file {filename} in task {task_id}")
                        
                    except Exception as e:
                        db.rollback()
                        error_msg = f"Error processing file {filename}: {str(e)}"
                        logger.error(error_msg)
                        logger.error(traceback.format_exc())
                        task.update_file_status(
                            filename,
                            TaskStatus.FAILED,
                            error=error_msg
                        )
                        continue
                
                # Check if all files are processed
                with self.lock:
                    if task_id in self.tasks:
                        task = self.tasks[task_id]
                        if all(f.status in [TaskStatus.COMPLETED, TaskStatus.FAILED] for f in task.files):
                            if any(f.status == TaskStatus.FAILED for f in task.files):
                                task.status = TaskStatus.FAILED
                                task.error = "Some files failed to process"
                            else:
                                task.status = TaskStatus.COMPLETED
                            task.updated_at = time.time()
                
                logger.info(f"Task {task_id} completed")
                
            except Exception as e:
                db.rollback()
                raise
            finally:
                db.close()
                
        except Exception as e:
            error_msg = f"Unexpected error in task {task_id}: {str(e)}"
            logger.error(error_msg)
            logger.error(traceback.format_exc())
            
            with self.lock:
                if task_id in self.tasks:
                    task = self.tasks[task_id]
                    task.status = TaskStatus.FAILED
                    task.error = error_msg
                    task.updated_at = time.time()
    
    def _update_task_progress(self, task_id: str, current: int, total: int, message: str) -> None:
        """
        Update task progress.
        
        Args:
            task_id: Task ID
            current: Current progress value
            total: Total progress value
            message: Progress message
        """
        with self.lock:
            if task_id in self.tasks:
                task = self.tasks[task_id]
                task.update_progress(current, total, message)
                task.updated_at = time.time()
    
    def clear_old_tasks(self, older_than_days: int = 7) -> int:
        """
        Remove tasks older than the specified number of days.
        
        Args:
            older_than_days: Remove tasks older than this many days
            
        Returns:
            int: Number of tasks removed
        """
        if older_than_days < 0:
            raise ValueError("Days must be a non-negative number")
            
        cutoff_time = time.time() - (older_than_days * 24 * 60 * 60)
        removed = 0
        
        with self.lock:
            task_ids = list(self.tasks.keys())
            for task_id in task_ids:
                task = self.tasks[task_id]
                if task.updated_at < cutoff_time:
                    # Remove task directory if it exists
                    task_dir = Path(task.output_dir)
                    if task_dir.exists():
                        try:
                            shutil.rmtree(task_dir)
                        except Exception as e:
                            logger.warning(f"Failed to remove task directory {task_dir}: {e}")
                    
                    # Remove task from the manager
                    del self.tasks[task_id]
                    removed += 1
                    
        logger.info(f"Removed {removed} tasks older than {older_than_days} days")
        return removed

# Global task manager instance
task_manager: Optional[TaskManager] = None

def init_task_manager(output_dir: str, model_name: str = "medium") -> TaskManager:
    """
    Initialize the global task manager.
    
    Args:
        output_dir: Directory to store task outputs
        model_name: Name of the Whisper model to use
        
    Returns:
        Initialized TaskManager instance
    """
    global task_manager
    if task_manager is None:
        task_manager = TaskManager(output_dir, model_name)
    return task_manager

def get_task_manager() -> TaskManager:
    """
    Get the global task manager instance.
    
    Returns:
        TaskManager instance
        
    Raises:
        RuntimeError: If task manager is not initialized
    """
    if task_manager is None:
        raise RuntimeError("Task manager not initialized. Call init_task_manager() first.")
    return task_manager
