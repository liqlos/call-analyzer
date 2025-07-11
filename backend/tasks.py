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
from models import ProcessedFile, Base, TaskRecord, TaskFileRecord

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
    FILE_WAIT_TIMEOUT = int(os.getenv("FILE_WAIT_TIMEOUT", "30"))  # seconds to wait for missing uploads
    # ----------------------
    # Persistence helpers
    # ----------------------
    def _persist_new_task(self, task: 'AudioProcessingTask') -> None:
        """Insert a new TaskRecord row if it does not exist."""
        db = self.SessionLocal()
        try:
            if not db.query(TaskRecord).filter(TaskRecord.id == task.task_id).first():
                db.add(TaskRecord(
                    id=task.task_id,
                    language=task.language,
                    status=task.status.value,
                    created_at=task.created_at,
                    updated_at=task.updated_at,
                ))
                db.commit()
        finally:
            db.close()

    def _persist_new_file(self, task_id: str, filename: str, file_path: Optional[str] = None) -> None:
        db = self.SessionLocal()
        try:
            if not db.query(TaskFileRecord).filter(
                TaskFileRecord.task_id == task_id,
                TaskFileRecord.filename == filename
            ).first():
                db.add(TaskFileRecord(
                    task_id=task_id,
                    filename=filename,
                    file_path=file_path,
                    status="pending",
                ))
                db.commit()
        finally:
            db.close()

    def resume_incomplete_tasks(self) -> int:
        """
        Load tasks from the database (plus any orphan task directories) into memory and
        resume processing for any task that still has files in a non-terminal state.

        Returns
        -------
        int
            Number of tasks that were resumed.
        """
        db = self.SessionLocal()
        resumed = 0
        try:
            # Pull all task records from DB
            records: List[TaskRecord] = db.query(TaskRecord).all()
            existing_ids = {r.id for r in records}

            # Detect orphan task directories that pre-date DB persistence
            for dir_entry in self.output_dir.iterdir():
                if not dir_entry.is_dir():
                    continue
                candidate = dir_entry.name
                if candidate in existing_ids:
                    continue
                try:
                    uuid.UUID(candidate)
                except ValueError:
                    # Not a task folder (e.g. some other directory)
                    continue
                # Create a synthetic TaskRecord so that the task becomes visible
                new_rec = TaskRecord(
                    id=candidate,
                    status=TaskStatus.PENDING.value,
                    language="ru",
                )
                db.add(new_rec)
                db.commit()
                records.append(new_rec)
                existing_ids.add(candidate)

            # Reconstruct tasks and resume where needed
            for rec in records:
                if rec.id in self.tasks:
                    continue  # already loaded in memory

                try:
                    rec_status_enum = TaskStatus(rec.status)
                except ValueError:
                    rec_status_enum = TaskStatus.PENDING

                task = AudioProcessingTask(
                    task_id=rec.id,
                    output_dir=str(self.output_dir / rec.id),
                    language=rec.language,
                    status=rec_status_enum,
                )

                # Fetch file rows for the task
                file_rows: List[TaskFileRecord] = (
                    db.query(TaskFileRecord)
                    .filter(TaskFileRecord.task_id == rec.id)
                    .all()
                )

                # If none exist, reconstruct from uploads dir
                if not file_rows:
                    uploads_dir = Path(task.output_dir) / "uploads"
                    if uploads_dir.exists():
                        for up_file in uploads_dir.iterdir():
                            if up_file.is_file():
                                self._persist_new_file(rec.id, up_file.name, str(up_file))
                                file_rows.append(
                                    TaskFileRecord(
                                        task_id=rec.id,
                                        filename=up_file.name,
                                        status=TaskStatus.PENDING.value,
                                    )
                                )

                # Build FileProcessingStatus list
                for fr in file_rows:
                    try:
                        fr_status_enum = TaskStatus(fr.status)
                        
                        # Validate COMPLETED status by checking transcription existence
                        if fr_status_enum == TaskStatus.COMPLETED:
                            # Find expected transcription path
                            transcription_path = os.path.join(task.output_dir, "transcriptions", f"{os.path.splitext(fr.filename)[0]}.json")
                            
                            # If transcription file doesn't exist, reset status to PENDING
                            if not os.path.exists(transcription_path):
                                logger.warning(f"Missing transcription file for '{fr.filename}' in task {rec.id} - resetting to PENDING")
                                fr_status_enum = TaskStatus.PENDING
                                
                                # Update database record
                                fr.status = TaskStatus.PENDING.value
                                db.add(fr)
                    except ValueError:
                        fr_status_enum = TaskStatus.PENDING
                    
                    task.files.append(
                        FileProcessingStatus(filename=fr.filename, status=fr_status_enum)
                    )

                task._update_overall_progress()

                # DEBUG: log counts of file statuses in this task
                logger.info(
                    "Task %s files: %s",
                    task.task_id,
                    {s.value: sum(1 for f in task.files if f.status == s) for s in (
                        TaskStatus.PENDING,
                        TaskStatus.UPLOADING,
                        TaskStatus.TRANSCRIBATION,
                        TaskStatus.COMPLETED,
                        TaskStatus.FAILED,
                    )},
                )
                self.tasks[task.task_id] = task
                logger.info("Task %s: reconstructed with status %s (completed=%d, failed=%d, pending=%d, uploading=%d, transcribation=%d)",
                            task.task_id,
                            task.status.value,
                            sum(1 for f in task.files if f.status == TaskStatus.COMPLETED),
                            sum(1 for f in task.files if f.status == TaskStatus.FAILED),
                            sum(1 for f in task.files if f.status == TaskStatus.PENDING),
                            sum(1 for f in task.files if f.status == TaskStatus.UPLOADING),
                            sum(1 for f in task.files if f.status == TaskStatus.TRANSCRIBATION))
                # If DB status is stale (e.g., previously left in 'transcribation'), update it now
                if task.status in (
                    TaskStatus.COMPLETED,
                    TaskStatus.FAILED,
                    TaskStatus.CANCELLED,
                ):
                    self._update_task_record_status(task)

                if any(
                    f.status in (
                        TaskStatus.PENDING,
                        TaskStatus.UPLOADING,
                        TaskStatus.TRANSCRIBATION,
                    )
                    for f in task.files
                ):
                    self._start_processing(task.task_id)
                    resumed += 1
        finally:
            db.close()

        logger.info("Resumed %d incomplete tasks from DB", resumed)
        return resumed



    # ----------------------
    # Persistence update helpers
    # ----------------------
    def _update_file_record(self, task_id: str, filename: str, status: str, result_json: Optional[Dict] = None, error: Optional[str] = None):
        """Persist status update for a single file."""
        db = self.SessionLocal()
        try:
            rec = db.query(TaskFileRecord).filter(TaskFileRecord.task_id == task_id, TaskFileRecord.filename == filename).first()
            if rec:
                rec.status = status
                rec.result_json = result_json
                rec.updated_at = datetime.datetime.utcnow().timestamp()
                db.commit()
        finally:
            db.close()

    def _update_task_record_status(self, task: 'AudioProcessingTask'):
        """Persist overall task status to DB."""
        db = self.SessionLocal()
        try:
            rec = db.query(TaskRecord).filter(TaskRecord.id == task.task_id).first()
            if rec:
                rec.status = task.status.value
                rec.updated_at = datetime.datetime.utcnow().timestamp()
                db.commit()
        finally:
            db.close()

    def update_file_status(self, task_id: str, filename: str, status: TaskStatus, error: Optional[str] = None, result: Optional[Dict] = None):
        """Central method to update in-memory and DB status of a file."""
        with self.lock:
            if task_id not in self.tasks:
                logger.warning("Task %s not found when updating file status", task_id)
                return
            task = self.tasks[task_id]
            task.update_file_status(filename, status, error=error, result=result)  # type: ignore
            logger.info("Task %s: file '%s' status -> %s", task_id, filename, status.value)
            # Persist file
            self._update_file_record(task_id, filename, status.value, result_json=result, error=error)
            # If overall task reached a terminal state, persist task status
            if task.status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                self._update_task_record_status(task)

    # ----------------------
    # Standard TaskManager API
    # ----------------------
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
        # Speaker count hints
        self.min_speakers = int(os.getenv("MIN_SPEAKERS", "2"))
        self.max_speakers = int(os.getenv("MAX_SPEAKERS", "2"))
        # Adaptive similarity EMA parameters
        self.speaker_ema = float(os.getenv("SPEAKER_EMA_INIT", "2.0"))
        self.ema_alpha = float(os.getenv("SPEAKER_EMA_ALPHA", "0.1"))
        # Similarity adaptation parameters (configurable via env)
        self.sim_step = float(os.getenv("SPEAKER_SIM_STEP", "0.05"))
        self.sim_floor = float(os.getenv("SPEAKER_SIM_FLOOR", "0.35"))
        self.sim_ceiling = float(os.getenv("SPEAKER_SIM_CEILING", "0.9"))
        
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
            speaker_data_dir = os.getenv("SPEAKER_DATA_DIR", "/app/data/speakers")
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

    def _adapt_similarity(self, speaker_count: int):
        """Update EMA of speaker count and adjust similarity accordingly."""
        try:
            self.speaker_ema = self.ema_alpha * speaker_count + (1 - self.ema_alpha) * self.speaker_ema
            max_allowed = self.max_speakers + 1  # 3 if max=2
            min_allowed = max(1, self.min_speakers - 1)
            changed = False
            # If we detect *too many* speakers, similarity threshold is too strict – lower it to merge clusters.
            if self.speaker_ema > max_allowed and self.min_speaker_similarity > self.sim_floor:
                self.min_speaker_similarity = round(max(self.min_speaker_similarity - self.sim_step, self.sim_floor), 2)
                changed = True
            # If we detect *too few* speakers, threshold is too lax – raise it.
            elif self.speaker_ema < min_allowed and self.min_speaker_similarity < self.sim_ceiling:
                self.min_speaker_similarity = round(min(self.min_speaker_similarity + self.sim_step, self.sim_ceiling), 2)
                changed = True
            if changed:
                logger.info("Adaptive similarity adjusted to %.2f (EMA %.2f)", self.min_speaker_similarity, self.speaker_ema)
                # Persist to DB
                try:
                    db = self.SessionLocal()
                    from models import AppConfig
                    cfg = AppConfig.get_config(db)
                    if cfg:
                        cfg.speaker_similarity = self.min_speaker_similarity
                        db.commit()
                except Exception as e:
                    logger.warning("Failed to persist adaptive similarity: %s", e)
                finally:
                    try:
                        db.close()
                    except Exception:
                        pass
        except Exception as e:
            logger.warning("Adaptive similarity update failed: %s", e)

    def update_speaker_counts(self, min_speakers: int = None, max_speakers: int = None):
        """Hot-update expected speaker count bounds."""
        changed = False
        if min_speakers is not None and min_speakers != self.min_speakers:
            self.min_speakers = int(min_speakers)
            changed = True
        if max_speakers is not None and max_speakers != self.max_speakers:
            self.max_speakers = int(max_speakers)
            changed = True
        if changed:
            logger.info("Updated speaker count bounds: min=%d max=%d", self.min_speakers, self.max_speakers)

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

        # Persist task
        self._persist_new_task(task)
        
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
                logger.info("Task %s: processing file '%s'", task_id, file_path)
                filename = os.path.basename(file_path)
                task.add_file(filename, file_path=file_path)
                # Persist file record with absolute path
                self._persist_new_file(task_id, filename, file_path)
                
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
    
    def _load_task_from_db(self, task_id: str) -> Optional['AudioProcessingTask']:
        """Reconstruct a task from the DB if it is not currently in memory."""
        db = self.SessionLocal()
        try:
            rec = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
            if not rec:
                return None
            try:
                rec_status_enum = TaskStatus(rec.status)
            except ValueError:
                rec_status_enum = TaskStatus.PENDING
            task = AudioProcessingTask(
                task_id=rec.id,
                output_dir=str(self.output_dir / rec.id),
                language=rec.language,
                status=rec_status_enum,
            )
            # Load file rows
            files = db.query(TaskFileRecord).filter(TaskFileRecord.task_id == rec.id).all()
            if not files:
                uploads_dir = Path(task.output_dir) / "uploads"
                if uploads_dir.exists():
                    for up_file in uploads_dir.iterdir():
                        if up_file.is_file():
                            filename = up_file.name
                            self._persist_new_file(rec.id, filename, str(up_file))
                            files.append(TaskFileRecord(task_id=rec.id, filename=filename, status="pending"))
            for fr in files:
                try:
                    fr_status_enum = TaskStatus(fr.status)
                except ValueError:
                    fr_status_enum = TaskStatus.PENDING
                fps = FileProcessingStatus(filename=fr.filename, status=fr_status_enum)
                if fr.file_path:
                    fps.result = {"file_path": fr.file_path}
                task.files.append(fps)
            task._update_overall_progress()
            self.tasks[task_id] = task
            return task
        finally:
            db.close()

    def get_task(self, task_id: str) -> Optional[Dict]:
        """
        Get task information by ID. Will attempt lazy DB load if not present in memory.
        """
        with self.lock:
            task = self.tasks.get(task_id)
        if not task:
            task = self._load_task_from_db(task_id)
        return task.to_dict() if task else None
    
    def list_tasks(self, limit: int = 100, offset: int = 0) -> List[Dict]:
        """Return paginated tasks ordered by creation time (newest first)."""
        db = self.SessionLocal()
        try:
            records: List[TaskRecord] = (
                db.query(TaskRecord)
                .order_by(TaskRecord.created_at.desc())
                .offset(offset)
                .limit(limit)
                .all()
            )
            task_dicts: List[Dict] = []
            for rec in records:
                task = self.tasks.get(rec.id) or self._load_task_from_db(rec.id)
                if task:
                    task_dicts.append(task.to_dict())
            return task_dicts
        finally:
            db.close()

        

        """
        with self.lock:
            tasks = list(self.tasks.values())
            # Sort by creation time, newest first
            tasks.sort(key=lambda t: t.created_at, reverse=True)
            
            # Get tasks from DB
            db = self.SessionLocal()
            try:
                db_tasks = db.query(TaskRecord).offset(offset).limit(limit).all()
                db_tasks = [task.to_dict() for task in db_tasks]
            finally:
                db.close()
            
            # Combine in-memory and DB tasks
            tasks = tasks[offset:offset + limit] + db_tasks
        """
        # LEGACY LIST_TASKS DUPLICATE BLOCK END
            

    
    def _process_audio_task(self, task_id: str) -> None:
        logger.info("Task %s: starting processing thread", task_id)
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
        # Persist task status
        self._update_task_record_status(task)
        task.updated_at = time.time()

        # Get list of files to process
        files_to_process = [f for f in task.files if f.status in (TaskStatus.PENDING, TaskStatus.TRANSCRIBATION, TaskStatus.UPLOADING)]
        logger.info("Task %s: files to process before loop: %s", task_id, [f"{fs.filename}:{fs.status.value}" for fs in files_to_process])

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
                        # Try the per-task uploads directory as fallback
                        audio_path = Path(task.output_dir) / "uploads" / filename
                        # Global uploads directory fallback
                        if not audio_path.exists():
                            global_upload = Path(os.getenv("UPLOAD_FOLDER", "/data/uploads")) / filename
                            audio_path = global_upload
                    
                    # Wait for file to appear if missing
                    if not audio_path.exists():
                        waited = 0
                        while waited < self.FILE_WAIT_TIMEOUT and not audio_path.exists():
                            time.sleep(1)
                            waited += 1
                        if not audio_path.exists():
                            logger.warning(
                                "Task %s: file not found after %d s '%s' (mark failed)",
                                task_id,
                                waited,
                                filename,
                            )
                            self.update_file_status(
                                task_id,
                                filename,
                                TaskStatus.FAILED,
                                f"File not found after resume: {filename}",
                            )
                            continue

                    # Check if file is already processed
                    file_hash = ProcessedFile.compute_file_hash(str(audio_path))
                    if db.query(ProcessedFile).filter(ProcessedFile.file_hash == file_hash).first():
                        logger.info("Task %s: skipping duplicate file %s", task_id, filename)
                        self.update_file_status(
                            task_id,
                            filename,
                            TaskStatus.COMPLETED,
                            result={"message": "Skipped - already processed"},
                        )
                        continue
                    
                    # Update file status to processing
                    self.update_file_status(task_id, filename, TaskStatus.TRANSCRIBATION)
                    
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
                            min_speakers=self.min_speakers,
                            max_speakers=self.max_speakers,
                            min_segment_duration=self.min_segment_duration
                        )
                        
                        # Adaptive similarity update based on speakers in this transcription
                        try:
                            unique_speakers = len({seg.get("speaker") for seg in segments if seg.get("speaker") is not None})
                            self._adapt_similarity(unique_speakers)
                        except Exception as e:
                            logger.debug("Adaptive similarity update failed: %s", e)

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
                        self.update_file_status(task_id, 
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
                        self.update_file_status(task_id, 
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
                                self._update_task_record_status(task)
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
