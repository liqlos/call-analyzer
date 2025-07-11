"""Config router for application settings.
Provides endpoints to view and update HuggingFace token, Whisper model level,
 and default audio language. Whisper model level can only be changed when
 no processed data exists (uploads, indices, or DB records).
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from models import AppConfig, ProcessedFile, get_db

router = APIRouter(prefix="/api/config", tags=["config"])

DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))
UPLOADS_DIR = DATA_DIR / "uploads"
INDICES_DIR = DATA_DIR / "indices"
AUDIO_PROC_DIR = DATA_DIR / "audio_processing"


class SettingsIn(BaseModel):
    huggingface_token: Optional[str] = Field(None, description="HuggingFace access token")
    whisper_model: Optional[str] = Field(
        None,
        description="Whisper model size (tiny, base, small, medium, large)",
    )
    language: Optional[str] = Field(None, description="Expected audio language (ISO code)")
    speaker_similarity: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Minimum cosine similarity (0-1) for speaker matching",
    )
    min_speakers: Optional[int] = Field(
        None,
        ge=0,
        le=9999,
        description="Minimum expected number of speakers in an audio file",
    )
    max_speakers: Optional[int] = Field(
        None,
        ge=0,
        le=9999,
        description="Maximum expected number of speakers in an audio file",
    )
    speaker_merge_min_sim: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Minimum cosine similarity (0-1) for merging similar speakers during clustering",
    )
    emotion_analysis_enabled: Optional[bool] = Field(
        None,
        description="Enable emotion analysis for audio transcription",
    )


class SettingsOut(SettingsIn):
    allow_model_change: bool = Field(
        True,
        description="Indicates whether Whisper model can be changed (no existing data).",
    )
    allow_similarity_change: bool = Field(
        True,
        description="Indicates whether speaker similarity can be changed (no existing data).",

    )

    class Config:
        orm_mode = True


def _data_exists(db: Session) -> bool:
    """Return True if indexed or processed data exists."""
    # Check processed files records
    if db.query(ProcessedFile).first() is not None:
        return True

    # Check uploads or indices folders have any files
    for p in (UPLOADS_DIR, INDICES_DIR, AUDIO_PROC_DIR):
        if p.exists() and any(p.iterdir()):
            return True
    return False


def _get_default_settings() -> dict:
    return {
        "huggingface_token": os.getenv("HUGGINGFACE_TOKEN"),
        "whisper_model": os.getenv("WHISPER_MODEL", "tiny"),
        "language": os.getenv("DEFAULT_LANGUAGE", "ru"),
        "speaker_similarity": float(os.getenv("MIN_SPEAKER_SIMILARITY", "0.6")),
        "min_speakers": int(os.getenv("MIN_SPEAKERS", "2")),
        "max_speakers": int(os.getenv("MAX_SPEAKERS", "2")),
        "speaker_merge_min_sim": float(os.getenv("SPEAKER_MERGE_MIN_SIM", "0.05")),
        "emotion_analysis_enabled": True,
    }


@router.get("/", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db)):
    cfg = AppConfig.get_or_create(db)
    defaults = _get_default_settings()

    allow_change = not _data_exists(db)

    return SettingsOut(
        huggingface_token=cfg.huggingface_token or defaults["huggingface_token"],
        whisper_model=cfg.whisper_model or defaults["whisper_model"],
        language=cfg.language or defaults["language"],
        speaker_similarity=cfg.speaker_similarity if cfg.speaker_similarity is not None else defaults["speaker_similarity"],
        min_speakers=cfg.min_speakers if cfg.min_speakers is not None else defaults["min_speakers"],
        max_speakers=cfg.max_speakers if cfg.max_speakers is not None else defaults["max_speakers"],
        emotion_analysis_enabled=cfg.emotion_analysis_enabled if cfg.emotion_analysis_enabled is not None else defaults["emotion_analysis_enabled"],
        speaker_merge_min_sim=cfg.speaker_merge_min_sim if cfg.speaker_merge_min_sim is not None else defaults["speaker_merge_min_sim"],
        allow_model_change=allow_change,
        allow_similarity_change=allow_change,
    )


@router.put("/", response_model=SettingsOut)
def update_settings(new_cfg: SettingsIn, db: Session = Depends(get_db)):
    allow_change = not _data_exists(db)
    if new_cfg.whisper_model and not allow_change:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot change Whisper model while data exists. Please clear all data first.",
        )
    if (new_cfg.speaker_similarity is not None or new_cfg.min_speakers is not None or new_cfg.max_speakers is not None) and not allow_change:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot change speaker settings while data exists. Please clear all data first.",
        )

    cfg = AppConfig.save_config(
        db,
        huggingface_token=new_cfg.huggingface_token,
        whisper_model=new_cfg.whisper_model,
        language=new_cfg.language,
        speaker_similarity=new_cfg.speaker_similarity,
        min_speakers=new_cfg.min_speakers,
        max_speakers=new_cfg.max_speakers,
        emotion_analysis_enabled=new_cfg.emotion_analysis_enabled,
        speaker_merge_min_sim=new_cfg.speaker_merge_min_sim,
    )

    # Update environment variables so other components can pick up changes right away
    if cfg.huggingface_token is not None:
        os.environ["HUGGINGFACE_TOKEN"] = cfg.huggingface_token
    if cfg.whisper_model is not None:
        os.environ["WHISPER_MODEL"] = cfg.whisper_model
    if cfg.language is not None:
        os.environ["DEFAULT_LANGUAGE"] = cfg.language
    if cfg.speaker_similarity is not None:
        os.environ["MIN_SPEAKER_SIMILARITY"] = str(cfg.speaker_similarity)
    if cfg.min_speakers is not None:
        os.environ["MIN_SPEAKERS"] = str(cfg.min_speakers)
    if cfg.max_speakers is not None:
        os.environ["MAX_SPEAKERS"] = str(cfg.max_speakers)
    if cfg.speaker_merge_min_sim is not None:
        os.environ["SPEAKER_MERGE_MIN_SIM"] = str(cfg.speaker_merge_min_sim)

    # Hot-reload task manager with new Whisper model (if running)
    if cfg.whisper_model:
        try:
            from task_manager import get_task_manager
            tm = get_task_manager()
            tm.update_model(cfg.whisper_model)
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning("Failed to hot-reload TaskManager with new model: %s", e)

    # Update speaker similarity in running TaskManager
    if cfg.speaker_similarity is not None:
        try:
            from task_manager import get_task_manager
            tm = get_task_manager()
            tm.update_speaker_similarity(cfg.speaker_similarity)
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning("Failed to hot-update TaskManager speaker similarity: %s", e)

    # Update speaker count bounds in running TaskManager
    try:
        from task_manager import get_task_manager
        tm = get_task_manager()
        tm.update_speaker_counts(min_speakers=cfg.min_speakers, max_speakers=cfg.max_speakers)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("Failed to hot-update TaskManager speaker counts: %s", e)

    return get_settings(db)


@router.post("/reset", response_model=SettingsOut)
def reset_settings(db: Session = Depends(get_db)):
    cfg = AppConfig.get_config(db)
    if cfg:
        db.delete(cfg)
        db.commit()
    return get_settings(db)
