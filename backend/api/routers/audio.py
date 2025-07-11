from fastapi import APIRouter, HTTPException, UploadFile, File, Query, Depends, status, BackgroundTasks
from fastapi.responses import JSONResponse
import logging
import os
from typing import List, Optional, Dict, Any
import glob
import json
import numpy as np
from pathlib import Path
import shutil
from datetime import datetime, timedelta
import time
import uuid

from models import ProcessedFile, AppConfig, get_db
from sqlalchemy.orm import Session
from tasks import AudioProcessingTask, TaskStatus
from task_manager import get_task_manager
from speaker_manager import get_speaker_manager
from pydantic import BaseModel

# ------------------------------
# Background progress tracking
# ------------------------------
import threading

speaker_recompute_progress = {
    "status": "idle",  # idle | running | completed | failed
    "processed": 0,
    "total": 0,
    "percentage": 0.0,
    "current_file": "",
    "start_time": None,
    "error": None,
}
progress_lock = threading.Lock()

# Initialize router and logger
router = APIRouter(prefix="/api/audio", tags=["audio"])
logger = logging.getLogger(__name__)

# File upload configuration
UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

class UploadResponse(BaseModel):
    task_id: str
    status: str
    message: str
    files: List[dict] = []

class TaskStatusResponse(BaseModel):
    task_id: str
    status: str
    progress: dict
    created_at: float
    updated_at: float
    language: str
    files: List[dict] = []

class AudioUploadParams(BaseModel):
    language: str = "ru"
    diarize: bool = True
    match_speakers: bool = True
    min_speaker_similarity: float = 0.7
    min_segment_duration: float = 0.5

@router.post("/upload/batch", response_model=UploadResponse)
async def upload_batch_audio(
    files: List[UploadFile] = File(...),
    language: str = "ru",
    diarize: bool = True,
    match_speakers: bool = True,
    min_speaker_similarity: float = Query(0.7, ge=0.0, le=1.0, description="Minimum similarity score (0-1) for speaker matching"),
    min_segment_duration: float = Query(0.5, ge=0.1, description="Minimum duration in seconds for a segment to be considered"),
    db: Session = Depends(get_db)
):
    """
    Upload multiple audio files for batch processing with speaker diarization.
    
    This endpoint accepts multiple audio files, saves them to the server,
    and creates a background task for processing them with optional speaker diarization.
    """
    task_manager = get_task_manager()
    
    # If language not provided, use backend default
    if language is None:
        language = os.getenv("DEFAULT_LANGUAGE", "ru")

    # Update task manager settings
    task_manager.diarization_enabled = diarize
    # Allow matching speakers even when diarization is disabled so fallback embedding extraction can run
    task_manager.match_speakers = match_speakers
    task_manager.min_speaker_similarity = min_speaker_similarity
    task_manager.min_segment_duration = min_segment_duration
    
    try:
        # Create a new task using the task manager
        task_id = task_manager.create_task(language=language)
        task = task_manager.tasks.get(task_id)
        if not task:
            raise HTTPException(status_code=500, detail="Failed to create task")
        
        saved_files = []
        new_file_paths = []
        
        for file in files:
            try:
                # Save the file
                file_path = os.path.join(UPLOAD_FOLDER, file.filename)
                
                # Check if file already exists
                if os.path.exists(file_path):
                    # Generate a unique filename if file exists
                    base, ext = os.path.splitext(file.filename)
                    counter = 1
                    while os.path.exists(file_path):
                        new_filename = f"{base}_{counter}{ext}"
                        file_path = os.path.join(UPLOAD_FOLDER, new_filename)
                        counter += 1
                
                # Save the file
                with open(file_path, "wb") as buffer:
                    shutil.copyfileobj(file.file, buffer)
                
                # Check if file is a duplicate
                file_hash = ProcessedFile.compute_file_hash(file_path)
                is_duplicate = ProcessedFile.is_file_processed(db, file_path)
                
                # Clean up stale DB records if transcription file is missing
                if not is_duplicate:
                    # Check if there's a DB record but is_file_processed returned False due to missing transcription
                    existing_record = db.query(ProcessedFile).filter(ProcessedFile.file_hash == file_hash).first()
                    if existing_record:
                        logger.info(f"Deleting stale ProcessedFile record for {file_path} with missing transcription")
                        # Delete the stale record to ensure clean reprocessing
                        db.delete(existing_record)
                        db.commit()
                
                saved_files.append({
                    "filename": os.path.basename(file_path),
                    "path": file_path,
                    "size": os.path.getsize(file_path),
                    "status": "success" if is_duplicate else "success",
                    "duplicate": is_duplicate
                })
                
                if not is_duplicate:
                    # Queue for processing after all files saved
                    new_file_paths.append(file_path)
                
            except Exception as e:
                logger.error(f"Error processing file {file.filename}: {str(e)}")
                saved_files.append({
                    "filename": file.filename,
                    "error": str(e),
                    "status": "error"
                })
        
        # Add all new files to task in a single call so the processing thread sees the full list
        if new_file_paths:
            task_manager.add_files_to_task(task_id, new_file_paths)

        # Set status message based on whether any files were added
        status_message = "Files uploaded successfully"
        if not task.files:
            task.status = TaskStatus.COMPLETED
            status_message = "No new files to process (all files were duplicates)"
        
        return {
            "success": True,
            "task_id": task_id,
            "status": task.status.value,
            "message": status_message,
            "processed_files": saved_files
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error processing batch upload: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

# Single file upload endpoint (wrapper around batch upload)
@router.post("/upload", response_model=UploadResponse)
async def upload_audio(
    file: Optional[UploadFile] = File(None),
    files: Optional[List[UploadFile]] = File(None),
    language: str = "ru",
    diarize: bool = True,
    match_speakers: bool = True,
    min_speaker_similarity: float = Query(0.7, ge=0.0, le=1.0, description="Minimum similarity score (0-1) for speaker matching"),
    min_segment_duration: float = Query(0.5, ge=0.1, description="Minimum duration in seconds for a segment to be considered"),
    db: Session = Depends(get_db)
):
    """
    Upload a single audio file for processing with speaker diarization.
    
    This is a convenience wrapper around the batch upload endpoint.
    """
    # Determine files list
    upload_list = files if files else ([file] if file else [])
    if not upload_list:
        raise HTTPException(status_code=400, detail="No files provided")
    return await upload_batch_audio(
        upload_list, 
        language=language,
        diarize=diarize,
        match_speakers=match_speakers,
        min_speaker_similarity=min_speaker_similarity,
        min_segment_duration=min_segment_duration,
        db=db
    )

@router.get("/tasks/{task_id}")
async def get_task_status(
    task_id: str,
    include_files: bool = Query(True, description="Include detailed file information in the response")
):
    task_manager = get_task_manager()
    """
    Get the status of an audio processing task.
    
    Args:
        task_id: ID of the task to retrieve
        include_files: Whether to include detailed file information
        
    Returns:
        dict: Task status with optional file details
        
    Example Response:
        {
            "task_id": "12345",
            "status": "transcribation",
            "progress": {
                "current": 2,
                "total": 5,
                "completed": 1
            },
            "created_at": 1620000000.0,
            "updated_at": 1620000010.0,
            "language": "ru",
            "files": [
                {
                    "filename": "call1.mp3",
                    "status": "completed",
                    "details": "Transcription complete",
                    "started_at": 1620000001.0,
                    "completed_at": 1620000005.0
                },
                {
                    "filename": "call2.mp3",
                    "status": "transcribation",
                    "details": "Transcribing...",
                    "started_at": 1620000006.0
                },
                {
                    "filename": "call3.mp3",
                    "status": "pending"
                }
            ]
        }
    """
    task_manager = get_task_manager()
    task = task_manager.get_task(task_id)
    
    if not task:
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
    
    # Calculate completed count
    completed = sum(1 for f in task["files"] if f["status"] == TaskStatus.COMPLETED.value)
    
    response = {
        "task_id": task_id,
        "status": task["status"],
        "progress": {
            "current": task["progress"]["current"],
            "total": task["progress"]["total"],
            "completed": completed
        },
        "created_at": task["created_at"],
        "updated_at": task["updated_at"],
        "language": task["language"]
    }
    
    if include_files:
        response["files"] = [{
            "filename": f["filename"],
            "status": f["status"],
            "details": f.get("details"),

            "started_at": f.get("started_at"),
            "completed_at": f.get("completed_at"),
            "error": f.get("error")
        } for f in task["files"]]
    
    return response

@router.get("/tasks")
async def list_tasks(
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    include_files: bool = Query(False, description="Include detailed file information in the response")
):
    task_manager = get_task_manager()
    """
    List all audio processing tasks with pagination.
    
    Args:
        limit: Maximum number of tasks to return
        offset: Number of tasks to skip
        include_files: Whether to include detailed file information
        
    Returns:
        dict: Paginated list of tasks with status and progress
        
    Example Response:
        {
            "tasks": [
                {
                    "task_id": "12345",
                    "status": "transcribation",
                    "progress": {
                        "current": 2,
                        "total": 5,
                        "completed": 1
                    },
                    "created_at": 1620000000.0,
                    "updated_at": 1620000010.0,
                    "language": "ru"
                }
            ],
            "total": 1,
            "limit": 100,
            "offset": 0
        }
    """
    task_manager = get_task_manager()
    
    # Get all tasks
    all_tasks = []
    for task_id, task in task_manager.tasks.items():
        # Calculate completed count for each task
        completed = sum(1 for f in task.files if f.status == TaskStatus.COMPLETED)
        
        task_data = {
            "task_id": task_id,
            "status": task.status.value,
            "progress": {
                "current": task.progress.current,
                "total": task.progress.total,
                "completed": completed
            },
            "created_at": task.created_at,
            "updated_at": task.updated_at,
            "language": task.language
        }
        
        if include_files:
            task_data["files"] = [{
                "filename": f.filename,
                "status": f.status.value,
                "details": f.details,
                "started_at": f.started_at,
                "completed_at": f.completed_at,
                "error": f.error
            } for f in task.files]
            
        all_tasks.append(task_data)
    
    # Sort by creation time (newest first)
    all_tasks.sort(key=lambda x: x["created_at"], reverse=True)
    
    # Apply pagination
    paginated_tasks = all_tasks[offset:offset + limit]
    
    return {
        "tasks": paginated_tasks,
        "total": len(all_tasks),
        "limit": limit,
        "offset": offset
    }

@router.post("/tasks/resume")
async def resume_tasks():
    """Resume incomplete tasks that were in progress before a shutdown/sleep."""
    try:
        task_manager = get_task_manager()
        resumed = task_manager.resume_incomplete_tasks()
        return {"status": "success", "resumed": resumed}
    except Exception as e:
        logger.error(f"Error resuming tasks: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/tasks/clear")
async def clear_old_tasks(
    older_than_days: int = Query(7, ge=0, description="Remove tasks older than this many days")
):
    task_manager = get_task_manager()
    """
    Remove tasks older than the specified number of days.
    
    This endpoint permanently deletes completed tasks that are older than the specified
    number of days, along with their associated files and metadata. Only completed tasks
    are eligible for removal.
    
    Args:
        older_than_days: Remove tasks older than this many days (default: 7)
        
    Returns:
        dict: Response with removal status and message
        
    Example Responses:
        {
            "message": "Cleared 3 old tasks",
            "status": "success"
        }
        
        {
            "message": "No tasks older than 7 days to clear",
            "status": "success"
        }
        
    Status Codes:
        200: Tasks cleared successfully
        500: Error occurred while clearing tasks
    """
    try:
        task_manager = get_task_manager()
        removed = task_manager.clear_old_tasks(older_than_days)
        return {
            "removed": removed,
            "message": f"Removed {removed} tasks older than {older_than_days} days"
        }
    except Exception as e:
        logger.error(f"Error clearing old tasks: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# Speaker management endpoints
@router.post("/speakers")
async def create_speaker(name: str, metadata: dict = None):
    """
    Create a new speaker.
    """
    try:
        speaker_manager = get_speaker_manager()
        speaker = speaker_manager.create_speaker(name, metadata or {})
        return {"status": "success", "speaker": speaker.to_dict()}
    except Exception as e:
        logger.error(f"Error creating speaker: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/speakers/{speaker_id}")
async def get_speaker(speaker_id: str):
    """
    Get speaker by ID.
    """
    try:
        speaker_manager = get_speaker_manager()
        speaker = speaker_manager.get_speaker(speaker_id)
        if not speaker:
            raise HTTPException(status_code=404, detail="Speaker not found")
        return {"status": "success", "speaker": speaker.to_dict()}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting speaker: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@router.put("/speakers/{speaker_id}")
async def update_speaker(
    speaker_id: str,
    name: Optional[str] = None,
    metadata: Optional[dict] = None
):
    """
    Update speaker information.
    """
    try:
        speaker_manager = get_speaker_manager()
        
        # Only include provided fields in update
        update_data = {}
        if name is not None:
            update_data["name"] = name
        if metadata is not None:
            update_data["metadata"] = metadata
            
        speaker = speaker_manager.update_speaker(speaker_id, **update_data)
        if not speaker:
            raise HTTPException(status_code=404, detail="Speaker not found")
            
        return {"status": "success", "speaker": speaker.to_dict()}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating speaker: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/speakers/{speaker_id}")
async def delete_speaker(speaker_id: str):
    """
    Delete a speaker.
    """
    try:
        speaker_manager = get_speaker_manager()
        success = speaker_manager.delete_speaker(speaker_id)
        if not success:
            raise HTTPException(status_code=404, detail="Speaker not found")
        return {"status": "success"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting speaker: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/speakers")
async def list_speakers():
    """
    List all speakers.
    """
    try:
        speaker_manager = get_speaker_manager()
        return {
            "status": "success",
            "speakers": speaker_manager.list_speakers()
        }
    except Exception as e:
        logger.error(f"Error listing speakers: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

def _recompute_speakers_task(json_files: List[str]):
    """Long-running clustering task running in background thread."""
    from time import time as _time
    start_t = _time()
    processed_segments = 0
    try:
        speaker_manager = get_speaker_manager()
        # Reset existing speakers/embeddings
        speaker_manager.speakers = {}
        speaker_manager.embeddings = {}
        speaker_manager._update_embedding_matrix()

        # Pre-count total segments for progress
        total_segments = 0
        for jp in json_files:
            try:
                with open(jp, "r", encoding="utf-8") as f:
                    transcription = json.load(f)
                total_segments += len(transcription.get("segments", []))
            except Exception:
                pass

        with progress_lock:
            speaker_recompute_progress.update({
                "status": "running",
                "processed": 0,
                "total": total_segments,
                "percentage": 0.0,
                "start_time": start_t,
                "error": None,
            })

        # Retrieve clustering parameters
        try:
            tm = get_task_manager()
            min_spk = tm.min_speakers
            max_spk = tm.max_speakers
        except Exception:
            min_spk = int(os.getenv("MIN_SPEAKERS", "2"))
            max_spk = int(os.getenv("MAX_SPEAKERS", "2"))

        for idx, json_path in enumerate(json_files):
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    transcription = json.load(f)
                for seg in transcription.get("segments", []):
                    emb = seg.get("speaker_embedding")
                    raw_spk_id = seg.get("speaker")
                    if emb:
                        embedding = np.array(emb, dtype=np.float32)
                        processed_segments += 1
                        new_spk_id, _ = speaker_manager.add_or_identify_speaker(
                            embedding,
                            threshold=1.1,
                            min_speaker_count=min_spk,
                            max_speakers=max_spk,
                        )
                        if raw_spk_id and raw_spk_id != new_spk_id:
                            speaker_manager.aliases[raw_spk_id] = new_spk_id
                    # Update progress occasionally
                    if processed_segments % 100 == 0:
                        with progress_lock:
                            speaker_recompute_progress["processed"] = processed_segments
                            speaker_recompute_progress["percentage"] = (processed_segments / speaker_recompute_progress["total"] * 100) if speaker_recompute_progress["total"] else 0
                            speaker_recompute_progress["current_file"] = json_path
            except Exception as e:
                logger.warning(f"Failed processing {json_path}: {e}")

        # Merge similar speakers using config value or fallback to env var
        db = get_db()
        config = AppConfig.get_config(db)
        merge_min_sim = config.speaker_merge_min_sim if config and config.speaker_merge_min_sim is not None else float(os.getenv("SPEAKER_MERGE_MIN_SIM", "0.05"))
        while True:
            pair = speaker_manager.find_most_similar_pair(min_similarity=merge_min_sim)
            if pair is None:
                break
            a, b, _ = pair
            if not speaker_manager.merge_speakers(a, b):
                break

        speaker_manager._save_speakers()

        with progress_lock:
            speaker_recompute_progress.update({
                "status": "completed",
                "processed": processed_segments,
                "percentage": 100.0,
                "current_file": "",
            })
    except Exception as e:
        logger.error(f"Error in background speaker recompute: {e}", exc_info=True)
        with progress_lock:
            speaker_recompute_progress.update({
                "status": "failed",
                "error": str(e),
            })

@router.post("/speakers/recompute")
async def recompute_global_speakers(background_tasks: BackgroundTasks):
    """
    Recompute (cluster) global speakers from all stored transcriptions.

    Returns a summary with number of speakers and processed segments.
    """
    # If already running, return current status
    with progress_lock:
        if speaker_recompute_progress["status"] == "running":
            return {"status": "running"}

    # Gather list of transcription JSON files (reuse existing logic)
    search_dirs = [Path("/app/data/audio_processing"), Path("data/audio_processing")]
    json_files: List[str] = []
    for d in search_dirs:
        if d.exists():
            json_files.extend(glob.glob(str(d / "**/*.json"), recursive=True))

    # Schedule background task
    background_tasks.add_task(_recompute_speakers_task, json_files)

    return {"status": "started"}

# Progress polling endpoint
@router.get("/speakers/recompute/status")
async def get_recompute_status():
    """Return current progress of background speaker recompute task."""
    with progress_lock:
        return speaker_recompute_progress.copy()


@router.put("/speakers/{speaker_id}")
async def update_speaker_name(speaker_id: str, payload: Dict[str, str]):
    """Update/Rename a speaker via JSON body {"name": "John"}."""
    new_name = payload.get("name") if isinstance(payload, dict) else None
    if not new_name:
        raise HTTPException(status_code=400, detail="'name' field required")
    spm = get_speaker_manager()
    canonical_id = spm.canonicalize(speaker_id)
    success = spm.rename_speaker(canonical_id, new_name)
    if not success:
        raise HTTPException(status_code=404, detail="Speaker not found")
    return {"speaker": spm.speakers[canonical_id].to_dict()}


@router.post("/speakers/{speaker_id}/rename")
async def rename_speaker(speaker_id: str, new_name: str):
    """Rename a speaker (assign human-friendly label)."""
    try:
        spm = get_speaker_manager()
        success = spm.rename_speaker(speaker_id, new_name)
        if not success:
            raise HTTPException(status_code=404, detail="Speaker not found")
        return {"status": "success", "speaker_id": speaker_id, "new_name": new_name}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error renaming speaker: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/speakers/{speaker_id}/embedding")
async def add_speaker_embedding(speaker_id: str, embedding: List[float]):
    """
    Add an embedding for a speaker.
    """
    try:
        speaker_manager = get_speaker_manager()
        success = speaker_manager.add_speaker_embedding(speaker_id, embedding)
        if not success:
            raise HTTPException(status_code=404, detail="Speaker not found")
        return {"status": "success"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error adding speaker embedding: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
