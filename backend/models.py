from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, Boolean, JSON, create_engine, Float
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, scoped_session
import hashlib
import os
from pathlib import Path

# Database setup
# Store SQLite DB in /data (mounted volume) by default so settings persist across container restarts
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:////data/call_analyzer.db")
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine))
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

class ProcessedFile(Base):
    """Model to track processed audio files and their hashes."""
    __tablename__ = "processed_files"
    
    id = Column(Integer, primary_key=True, index=True)
    file_hash = Column(String(64), unique=True, index=True, nullable=False)
    file_path = Column(String, nullable=False)
    file_name = Column(String, nullable=False)
    file_size = Column(Integer, nullable=False)
    processed_at = Column(DateTime, default=datetime.utcnow)
    transcription_path = Column(String, nullable=True)
    language = Column(String(10), default="ru")
    file_metadata = Column(JSON, default={})  # Renamed from 'metadata' to avoid SQLAlchemy conflict
    model_used = Column(String(50), nullable=True)  # Track which model was used for processing
    processing_time = Column(Float, nullable=True)  # Track processing time in seconds
    
    @classmethod
    def compute_file_hash(cls, file_path: str, chunk_size: int = 65536) -> str:
        """Compute SHA-256 hash of a file."""
        sha256_hash = hashlib.sha256()
        with open(file_path, "rb") as f:
            for byte_block in iter(lambda: f.read(chunk_size), b""):
                sha256_hash.update(byte_block)
        return sha256_hash.hexdigest()
    
    @classmethod
    def is_file_processed(cls, db, file_path: str) -> bool:
        """Check if a file has already been processed and if its transcription still exists."""
        if not os.path.exists(file_path):
            return False
            
        file_hash = cls.compute_file_hash(file_path)
        processed_record = db.query(cls).filter(cls.file_hash == file_hash).first()
        
        # If no record exists, it's definitely not processed
        if not processed_record:
            return False
            
        # If there's a record but no transcription path stored, consider it unprocessed
        if not processed_record.transcription_path:
            return False
            
        # If the transcription file doesn't exist on disk, consider it unprocessed
        if not os.path.exists(processed_record.transcription_path):
            return False
            
        # File exists and has valid transcription data
        return True
    
    @classmethod
    def mark_as_processed(
        cls, 
        db, 
        file_path: str, 
        transcription_path: str = None, 
        language: str = "ru",
        metadata: dict = None,
        model_used: str = None,
        processing_time: float = None
    ) -> 'ProcessedFile':
        """Mark a file as processed in the database."""
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")
            
        file_hash = cls.compute_file_hash(file_path)
        file_stat = os.stat(file_path)
        
        processed_file = ProcessedFile(
            file_hash=file_hash,
            file_path=str(file_path),
            file_name=os.path.basename(file_path),
            file_size=file_stat.st_size,
            transcription_path=str(transcription_path) if transcription_path else None,
            language=language,
            file_metadata=metadata or {},
            model_used=model_used,
            processing_time=processing_time
        )
        
        db.add(processed_file)
        db.commit()
        db.refresh(processed_file)
        return processed_file

# -------------------------------------------------
# Task persistence models
# -------------------------------------------------
class TaskRecord(Base):
    __tablename__ = "tasks"

    id = Column(String, primary_key=True)
    language = Column(String, default="ru")
    status = Column(String, default="pending")  # pending, running, done
    created_at = Column(Float, default=lambda: datetime.utcnow().timestamp())
    updated_at = Column(Float, default=lambda: datetime.utcnow().timestamp())


class TaskFileRecord(Base):
    __tablename__ = "task_files"

    task_id = Column(String, primary_key=True)
    filename = Column(String, primary_key=True)
    file_path = Column(String, nullable=True)  # absolute path of the uploaded file on disk
    status = Column(String, default="pending")   # pending, processing, done, failed
    result_json = Column(JSON, nullable=True)
    updated_at = Column(Float, default=lambda: datetime.utcnow().timestamp())

# -------------------------------------------------
# Application configuration (settings) model
# -------------------------------------------------
class AppConfig(Base):
    """Stores application-wide configuration editable via Settings page."""
    __tablename__ = "app_config"

    id = Column(Integer, primary_key=True, default=1)
    huggingface_token = Column(String, nullable=True)
    whisper_model = Column(String, nullable=True)
    language = Column(String(10), nullable=True, default="ru")
    speaker_similarity = Column(Float, nullable=True)  # Min similarity threshold for speaker matching
    # Minimum and maximum number of speakers expected in an audio file (used by clustering)
    min_speakers = Column(Integer, nullable=True)
    max_speakers = Column(Integer, nullable=True)
    speaker_merge_min_sim = Column(Float, nullable=True)  # Min similarity threshold for speaker merging during clustering
    emotion_analysis_enabled = Column(Boolean, nullable=True, default=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @classmethod
    def get_config(cls, db):
        return db.query(cls).filter(cls.id == 1).first()

    @classmethod
    def get_or_create(cls, db):
        cfg = cls.get_config(db)
        if cfg is None:
            cfg = cls(id=1)
            db.add(cfg)
            db.commit()
            db.refresh(cfg)
        return cfg

    @classmethod
    def save_config(cls, db, **kwargs):
        cfg = cls.get_or_create(db)
        for key, value in kwargs.items():
            if value is not None:
                setattr(cfg, key, value)
        db.commit()
        db.refresh(cfg)
        return cfg

# Create tables
def init_db():
    Base.metadata.create_all(bind=engine)

# Initialize database on import
init_db()

# --- Ensure new columns exist in existing SQLite DB (rudimentary migration) ---
if engine.url.get_backend_name() == "sqlite":
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    with engine.begin() as conn:
        columns = [col["name"] for col in insp.get_columns("app_config")]
        if "speaker_similarity" not in columns:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN speaker_similarity FLOAT"))
        if "min_speakers" not in columns:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN min_speakers INTEGER"))
        if "max_speakers" not in columns:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN max_speakers INTEGER"))
        if "emotion_analysis_enabled" not in columns:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN emotion_analysis_enabled BOOLEAN DEFAULT 1"))
        if "speaker_merge_min_sim" not in columns:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN speaker_merge_min_sim FLOAT"))

        # ---- rudimentary migration for task_files.file_path ----
        columns_tf = [col["name"] for col in insp.get_columns("task_files")]
        if "file_path" not in columns_tf:
            conn.execute(text("ALTER TABLE task_files ADD COLUMN file_path TEXT"))
