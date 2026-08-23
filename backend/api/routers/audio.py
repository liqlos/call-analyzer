import glob
import json
import logging
import os
import shutil
from pathlib import Path
from typing import List, Optional

import numpy as np
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from models import ProcessedFile, get_db
from pydantic import BaseModel
from speaker_manager import get_speaker_manager
from sqlalchemy.orm import Session
from task_manager import get_task_manager
from tasks import TaskStatus

# Initialize router and logger
router = APIRouter(prefix="/api/audio", tags=["audio"])
logger = logging.getLogger(__name__)

# File upload configuration
UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER") or os.path.join(os.getenv("DATA_DIR", "data"), "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Accepted audio container/codec extensions
AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac", ".wma", ".opus"}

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
                # Sanitize the filename: strip any directory components and
                # restrict to known audio extensions (prevents path traversal
                # and arbitrary file writes).
                original_name = os.path.basename(file.filename.replace("\\", "/"))
                ext = os.path.splitext(original_name)[1].lower()
                if not original_name or ext not in AUDIO_EXTENSIONS:
                    saved_files.append({
                        "filename": file.filename,
                        "error": f"Unsupported file type: {ext or 'none'}",
                        "status": "error"
                    })
                    continue

                # Save the file
                file_path = os.path.join(UPLOAD_FOLDER, original_name)
                
                # Check if file already exists
                if os.path.exists(file_path):
                    # Generate a unique filename if file exists
                    base, ext = os.path.splitext(original_name)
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
                
                saved_files.append({
                    "filename": os.path.basename(file_path),
                    "path": file_path,
                    "size": os.path.getsize(file_path),
                    "status": "success",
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
            "task_id": task_id,
            "status": task.status.value,
            "message": status_message,
            "files": saved_files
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
                "progress": f.progress,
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

@router.post("/speakers/recompute")
async def recompute_global_speakers():
    """
    Recompute (cluster) global speakers from all stored transcriptions.

    Returns a summary with number of speakers and processed segments.
    """
    try:
        speaker_manager = get_speaker_manager()

        # Reset existing speakers/embeddings
        speaker_manager.speakers = {}
        speaker_manager.embeddings = {}
        speaker_manager._update_embedding_matrix()

        processed_segments = 0

        # Determine similarity threshold – prefer the running TaskManager's value
        try:
            tm = get_task_manager()
            similarity_threshold = tm.min_speaker_similarity
        except Exception:
            similarity_threshold = float(os.getenv("MIN_SPEAKER_SIMILARITY", "0.6"))

        # Determine possible transcription directories (absolute and relative)
        transcription_dir = os.getenv("AUDIO_PROCESSING_DIR") or os.path.join(os.getenv("DATA_DIR", "data"), "audio_processing")
        search_dirs = [Path(transcription_dir), Path("data/audio_processing")]
        json_files = []
        for d in search_dirs:
            if d.exists():
                json_files.extend(glob.glob(str(d / "**/*.json"), recursive=True))

        if not json_files:
            logger.warning("No transcription JSON files found in expected directories")

        for json_path in json_files:
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    transcription = json.load(f)

                for seg in transcription.get("segments", []):
                    emb = seg.get("speaker_embedding")
                    if emb:
                        embedding = np.array(emb, dtype=np.float32)
                        processed_segments += 1
                        # Add or match speaker
                        speaker_manager.add_or_identify_speaker(embedding, threshold=similarity_threshold)
            except Exception as e:
                logger.warning(f"Failed processing {json_path}: {e}")

        return {
            "status": "success",
            "speaker_count": len(speaker_manager.speakers),
            "processed_segments": processed_segments,
        }
    except Exception as e:
        logger.error(f"Error during speaker recompute: {e}", exc_info=True)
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
