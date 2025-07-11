from fastapi import FastAPI, HTTPException, Query, Response, Request, UploadFile, File, Form, Depends
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any, Union, Set
import os
import json
import numpy as np
from transformers import AutoTokenizer, AutoModel
import torch
import torch.nn.functional as F
import faiss
import glob
import time
import logging
import hashlib
import pickle
import shutil
import zipfile
import tempfile
from pathlib import Path
from typing import Optional, Tuple, List, Dict, Any
from fastapi import status as http_status
import io
import re
import sys
import time
import json
import uuid
import wave
import pydub
import logging
import threading
import tempfile
import traceback
import zipfile
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from queue import Queue
from contextlib import contextmanager

# Import reanalyze emotions functionality
from reanalyze_emotions import reanalyze_all_transcriptions

# Configure logging first thing
import logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
logger.info("Starting application initialization...")

# ------------------------------------------------------------------
# Helper: get Whisper model setting, prioritizing value saved in DB
# ------------------------------------------------------------------

def _get_startup_whisper_model() -> str:
    """Return Whisper model to use on startup.
    Order of precedence:
    1. app_config.whisper_model stored in the persistent DB (user choice)
    2. WHISPER_MODEL environment variable (compose/default)
    3. Hard-coded default 'medium'
    """
    # IMPORTANT: Always check DB first and return that value if exists, completely ignoring env vars
    # This ensures user settings always take precedence
    try:
        from models import SessionLocal, AppConfig  # local import to avoid early SQLAlchemy initialization issues
        with SessionLocal() as db:
            cfg = AppConfig.get_config(db)
            if cfg and cfg.whisper_model:
                logger.info("Found Whisper model '%s' in DB config - using this regardless of env vars", cfg.whisper_model)
                
                # Clear any environment variable to ensure consistency
                if "WHISPER_MODEL" in os.environ:
                    logger.info("Clearing WHISPER_MODEL env var to prevent conflicts with DB setting")
                    del os.environ["WHISPER_MODEL"]
                    
                return cfg.whisper_model
    except Exception as e:  # pragma: no cover
        logger.warning("Could not read Whisper model from DB (will check environment): %s", e)

    # Only check environment if DB setting doesn't exist
    env_val = os.getenv("WHISPER_MODEL")
    if env_val:
        logger.info("Using Whisper model from WHISPER_MODEL env: %s", env_val)
        return env_val

    # Hard-coded default
    logger.info("Falling back to default Whisper model 'medium'")
    return "medium"

# Initialize task manager before importing any routers
model_name_env = _get_startup_whisper_model()
logger.info(f"Initializing task manager with Whisper '{model_name_env}' model...")
try:
    from task_manager import init_task_manager, get_task_manager
    init_task_manager(
        output_dir="/app/data/audio_processing",
        model_name=model_name_env
    )
    logger.info(f"Task manager initialized successfully with Whisper '{model_name_env}' model")
except Exception as e:
    logger.error(f"Failed to initialize task manager: {e}")
    raise

# Import speaker management
logger.info("Initializing speaker manager...")
try:
    from speaker_manager import init_speaker_manager, get_speaker_manager
    logger.info("Speaker manager imports successful")
except Exception as e:
    logger.error(f"Failed to import speaker manager: {e}")
    raise

# Logging already configured at the top

# Mean Pooling - Take attention mask into account for correct averaging
def mean_pooling(model_output, attention_mask):
    token_embeddings = model_output[0] # First element of model_output contains all token embeddings
    input_mask_expanded = attention_mask.unsqueeze(-1).expand(token_embeddings.size()).float()
    return torch.sum(token_embeddings * input_mask_expanded, 1) / torch.clamp(input_mask_expanded.sum(1), min=1e-9)

class SentenceTransformerWrapper:
    def __init__(self, model_name='sentence-transformers/paraphrase-multilingual-mpnet-base-v2'):
        self.device = 'cuda' if torch.cuda.is_available() else 'cpu'
        logger.info(f"Loading model {model_name} on {self.device}")
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.model = AutoModel.from_pretrained(model_name).to(self.device)
        self.model.eval()
        logger.info("Model loaded successfully")
    
    def encode(self, sentences, batch_size=32, show_progress_bar=True, convert_to_numpy=True):
        all_embeddings = []
        
        for start_index in range(0, len(sentences), batch_size):
            batch_sentences = sentences[start_index:start_index + batch_size]
            
            # Tokenize sentences
            encoded_input = self.tokenizer(
                batch_sentences, 
                padding=True, 
                truncation=True, 
                return_tensors='pt',
                max_length=128
            ).to(self.device)
            
            # Compute token embeddings
            with torch.no_grad():
                model_output = self.model(**encoded_input)
            
            # Perform pooling
            sentence_embeddings = mean_pooling(
                model_output, 
                encoded_input['attention_mask']
            )
            
            # Normalize embeddings
            sentence_embeddings = F.normalize(sentence_embeddings, p=2, dim=1)
            
            if convert_to_numpy:
                sentence_embeddings = sentence_embeddings.cpu().numpy()
            
            all_embeddings.append(sentence_embeddings)
        
        return np.concatenate(all_embeddings, axis=0)

def create_app():
    logger.info("Creating FastAPI application instance...")
    app = FastAPI(
        title="Call Analyzer API",
        description="API for batch processing and analyzing audio files with transcription and speaker diarization",
        version="1.0.0",
        openapi_url="/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc"
    )
    
    # Import and include routers with tags
    from api.routers import audio, config
    app.include_router(
        audio.router,
        prefix="/api",
        tags=["audio"],
        responses={404: {"description": "Not found"}},
    )

    # Include configuration router (settings)
    app.include_router(config.router)
    
    # Health check endpoint
    @app.get("/health", include_in_schema=False)
    async def health_check():
        logger.info("Health check endpoint called")
        # Basic check if the application is responsive
        return {"status": "ok", "message": "Service is running"}
    
    # Initialize task and speaker managers
    @app.on_event("startup")
    async def startup_event():
        """Initialize application services on startup."""
        logger.info("Starting up...")
        logger.info("Ensuring required directories exist...")
        
        try:
            # Ensure all required directories exist with proper permissions
            os.makedirs(UPLOAD_DIR, mode=0o777, exist_ok=True)
            os.makedirs(AUDIO_DIR, mode=0o777, exist_ok=True)
            os.makedirs(TRANSCRIPTION_DIR, mode=0o777, exist_ok=True)
            os.makedirs(INDEX_DIR, mode=0o777, exist_ok=True)
            
            # Initialize task manager (uses same model as env)
            from tasks import init_task_manager
            model_name_env = _get_startup_whisper_model()
            tm = init_task_manager(
                output_dir="/app/data/audio_processing",
                model_name=model_name_env
            )
            # Resume any incomplete tasks persisted in DB
            resume_count = tm.resume_incomplete_tasks()
            logger.info("Resumed %d incomplete tasks on startup", resume_count)
            os.makedirs("/app/data/audio_processing", exist_ok=True)
            os.makedirs("/app/data/speakers", exist_ok=True)
            logger.info("Ensured all required directories exist")
            

            
            # Initialize speaker manager
            init_speaker_manager("/app/data/speakers")
            
            logger.info("Application startup complete")
        
        except Exception as e:
            logger.error(f"Startup failed: {str(e)}")
            raise

    return app

app = create_app()

# Enable CORS with minimal settings for API-only service
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, replace with specific origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Range", "Content-Length", "Content-Type"],
    max_age=600,  # Cache preflight request for 10 minutes
)

# Mount static files
app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")

# Model and index
model = None
index = None
file_mapping = []
segment_info = []

# Constants
BASE_DIR = Path("/app")  # Use absolute path to /app
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
AUDIO_DIR = DATA_DIR / "uploads"  # unify naming (uploads holds audio)
TRANSCRIPTION_DIR = DATA_DIR / "audio_processing"  # Changed to canonical audio_processing directory
INDEX_DIR = DATA_DIR / "indices"

# Import routers
from api.routers import audio as audio_router

# Include routers
app.include_router(audio_router.router)

INDEX_FILE = INDEX_DIR / "faiss_index.index"
METADATA_FILE = INDEX_DIR / "metadata.pkl"

def load_model():
    """Load and return the sentence transformer model."""
    global model
    try:
        model = SentenceTransformerWrapper('sentence-transformers/paraphrase-multilingual-mpnet-base-v2')
        logger.info("Model loaded successfully")
        return model
    except Exception as e:
        logger.error(f"Failed to load model: {str(e)}")
        return None

def get_file_checksum(file_path: str) -> str:
    """Calculate MD5 checksum of a file."""
    hash_md5 = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            hash_md5.update(chunk)
    return hash_md5.hexdigest()

def get_transcription_files() -> List[Dict[str, Any]]:
    """Get list of transcription files with their checksums."""
    transcription_files = []
    for file_path in glob.glob('data/audio_processing/**/*.json', recursive=True):
        try:
            checksum = get_file_checksum(file_path)
            transcription_files.append({
                'path': file_path,
                'checksum': checksum,
                'mtime': os.path.getmtime(file_path)
            })
        except Exception as e:
            logger.error(f"Error processing {file_path}: {str(e)}")
    return transcription_files

def load_metadata() -> Optional[Dict[str, Any]]:
    """Load metadata from disk if it exists."""
    if not METADATA_FILE.exists():
        return None
    try:
        with open(METADATA_FILE, 'rb') as f:
            return pickle.load(f)
    except Exception as e:
        logger.error(f"Error loading metadata: {str(e)}")
        return None

def save_metadata(metadata: Dict[str, Any]) -> None:
    """Save metadata to disk."""
    try:
        with open(METADATA_FILE, 'wb') as f:
            pickle.dump(metadata, f)
    except Exception as e:
        logger.error(f"Error saving metadata: {str(e)}")

def save_index(faiss_index, metadata: Dict[str, Any]) -> None:
    """Save FAISS index and metadata to disk."""
    try:
        # Save FAISS index
        if hasattr(faiss_index, 'index'):  # If it's a GPU index
            cpu_index = faiss.index_gpu_to_cpu(faiss_index.index)
        else:
            cpu_index = faiss_index
        faiss.write_index(cpu_index, str(INDEX_FILE))
        
        # Save metadata
        save_metadata(metadata)
        logger.info(f"Saved index with {metadata['num_segments']} segments")
    except Exception as e:
        logger.error(f"Error saving index: {str(e)}")

def load_index() -> Tuple[Optional[Any], Optional[Dict[str, Any]]]:
    """Load FAISS index and metadata from disk if they exist."""
    if not INDEX_FILE.exists() or not METADATA_FILE.exists():
        return None, None
    
    try:
        # Load metadata first
        metadata = load_metadata()
        if not metadata:
            return None, None
            
        # Load FAISS index
        index = faiss.read_index(str(INDEX_FILE))
        
        # Move to GPU if available
        if torch.cuda.is_available():
            res = faiss.StandardGpuResources()
            index = faiss.index_cpu_to_gpu(res, 0, index)
            
        logger.info(f"Loaded index with {metadata['num_segments']} segments")
        return index, metadata
    except Exception as e:
        logger.error(f"Error loading index: {str(e)}")
        return None, None

def process_transcriptions():
    """Process transcriptions and build file/segment mappings."""
    global file_mapping, segment_info
    
    try:
        # Reset mappings
        file_mapping = {}
        segment_info = []
        
        # Get list of transcription files (search recursively: each upload stores JSON under its own task folder)
        transcription_files = list(TRANSCRIPTION_DIR.rglob("*.json"))
        if not transcription_files:
            logger.warning("No transcription files found – did you finish transcription? Uploads place JSON under data/audio_processing/<task_id>/")
            return False
        
        # Initialize progress tracking for this operation
        total_files = len(transcription_files)
        processed_files = 0
        total_segments = 0
        
        # Process each file
        for file_idx, file_path in enumerate(transcription_files):
            current_file = str(file_path.name)
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                # Add to file mapping
                file_id = len(file_mapping)
                file_mapping[file_id] = {
                    'path': str(file_path),
                    'name': data.get('audio_file') or file_path.name,
                    'segments': [],
                    'audio': data.get('audio_file')
                }
                
                # Process segments
                segments = data.get('segments', [])
                for segment_idx, segment in enumerate(segments):
                    segment_id = len(segment_info)
                    segment_info.append({
                        'text': segment.get('text', '').strip(),
                        'start_time': segment.get('start', 0.0),
                        'end_time': segment.get('end', 0.0),
                        'file_id': file_id,
                        'speaker': segment.get('speaker', 'Unknown'),
                        'emotions': segment.get('emotions', {}),
                        'dominant_emotion': segment.get('dominant_emotion')
                    })
                    file_mapping[file_id]['segments'].append(segment_id)
                    
                    # Update progress for every 10 segments to reduce overhead
                    if segment_idx % 10 == 0:
                        update_progress(segment_idx + 1, len(segments), current_file)
                
                processed_files += 1
                total_segments += len(segments)
                logger.info(f"Processed {file_path.name} with {len(file_mapping[file_id]['segments'])} segments")
                
                # Update progress after each file
                update_progress(processed_files, total_files, f"Transcribing {current_file}")
                
            except Exception as e:
                logger.error(f"Error processing {file_path}: {str(e)}")
                continue
                
        logger.info(f"Processed {len(file_mapping)} files with {len(segment_info)} total segments")
        
        # Reset progress after completion
        update_progress(0, 0, "")
        return True
        
    except Exception as e:
        logger.error(f"Error in process_transcriptions: {str(e)}")
        # Ensure we clear progress on error
        update_progress(0, 0, str(e))
        return False

def build_faiss_index() -> bool:
    """Build FAISS index from processed segments with progress tracking."""
    global index, file_mapping, segment_info
    
    if not segment_info:
        logger.error("No segments to index")
        update_progress(0, 0, "No segments to index")
        return False
        
    try:
        # Initialize progress tracking
        total_segments = len(segment_info)
        update_progress(0, total_segments, "Starting index build...")
        
        # Set processing flag
        embedding_progress["is_processing"] = True
        embedding_progress["start_time"] = datetime.utcnow()
        embedding_progress["total_segments"] = total_segments
        
        logger.info(f"Starting FAISS index build for {total_segments} segments")
        
        # Get model and tokenizer
        try:
            model_instance = load_model()
            if model_instance is None or not hasattr(model_instance, 'encode'):
                error_msg = "Failed to load model or model doesn't have encode method"
                logger.error(error_msg)
                update_progress(0, total_segments, error_msg)
                return False
        except Exception as e:
            error_msg = f"Error loading model: {str(e)}"
            logger.error(error_msg)
            update_progress(0, total_segments, error_msg)
            return False
            
        # Generate embeddings in batches
        # Use a smaller batch size to allow finer-grained progress updates on small corpora
        batch_size = 8  # was 32
        embeddings = []
        processed = 0
        
        for i in range(0, len(segment_info), batch_size):
            batch = [seg['text'] for seg in segment_info[i:i+batch_size]]
            
            # Update progress before processing batch
            current_file = f"Processing batch {i//batch_size + 1}/{(len(segment_info) + batch_size - 1)//batch_size}"
            update_progress(i, total_segments, current_file)
            
            try:
                # Process batch
                batch_embeddings = model.encode(
                    batch, 
                    show_progress_bar=False, 
                    convert_to_numpy=False,  # We'll handle conversion to numpy after moving to CPU
                    batch_size=batch_size
                )
                
                # Move to CPU if it's a tensor and CUDA is available
                if torch.is_tensor(batch_embeddings):
                    if torch.cuda.is_available():
                        batch_embeddings = batch_embeddings.cpu()
                    # Convert to numpy if it's a tensor
                    batch_embeddings = batch_embeddings.numpy()
                # If it's already a numpy array, use it as is
                elif not isinstance(batch_embeddings, np.ndarray):
                    error_msg = f"Unexpected embedding type: {type(batch_embeddings)}"
                    logger.error(error_msg)
                    continue
                
                # Store batch embeddings
                embeddings.append(batch_embeddings)

                # Update progress for every processed segment to give smoother UI feedback
                for _ in batch:
                    processed += 1
                    update_progress(processed, total_segments, current_file)
                
                # Log progress every 10 batches to avoid log spam
                if (i // batch_size) % 10 == 0:
                    logger.info(f"Processed {processed}/{total_segments} segments")
                    
            except Exception as e:
                logger.error(f"Error processing batch starting at index {i}: {str(e)}")
                continue
        
        if not embeddings:
            error_msg = "No embeddings were generated"
            logger.error(error_msg)
            update_progress(0, total_segments, error_msg)
            return False
            
        # Concatenate all embeddings
        logger.info("Concatenating embeddings...")
        update_progress(processed, total_segments, "Finalizing index...")
        
        try:
            embeddings = np.concatenate(embeddings, axis=0)
            
            # Create FAISS index
            dimension = embeddings.shape[1]
            logger.info(f"Creating FAISS index with dimension {dimension}...")
            
            index = faiss.IndexFlatL2(dimension)
            index.add(embeddings)
            
            logger.info(f"FAISS index built with {index.ntotal} vectors")
            
            # Update progress
            update_progress(total_segments, total_segments, "Index build complete")
            return True
            
        except Exception as e:
            error_msg = f"Error creating FAISS index: {str(e)}"
            logger.error(error_msg)
            update_progress(0, total_segments, error_msg)
            return False
            
        logger.info(f"Index built with {len(embeddings)} segments")
        
        # Mark processing as complete
        embedding_progress["is_processing"] = False
        return True
        
    except Exception as e:
        logger.error(f"Error building index: {str(e)}")
        embedding_progress["is_processing"] = False
        return False

def load_transcriptions(force_rebuild: bool = False) -> bool:
    """Load transcriptions and build or load FAISS index."""
    global index, file_mapping, segment_info
    
    # Check if we can load existing index
    if not force_rebuild:
        loaded_index, metadata = load_index()
        if loaded_index is not None and metadata is not None:
            # Verify files haven't changed
            current_files = {f['path']: f for f in get_transcription_files()}
            metadata_files = {f['path']: f for f in metadata.get('files', [])}
            
            # Check for added/removed files
            if (set(current_files.keys()) == set(metadata_files.keys()) and
                all(current_files[f]['checksum'] == metadata_files[f]['checksum'] 
                    for f in current_files)):
                # All files match, use loaded index
                index = loaded_index
                file_mapping = metadata['file_mapping']
                segment_info = metadata['segment_info']
                logger.info("Using existing index (no changes detected)")
                return True
    
    # Need to rebuild index
    logger.info("Building new index (changes detected or forced rebuild)")
    
    # Process transcriptions
    if not process_transcriptions():
        return False
    
    # Build FAISS index
    if not build_faiss_index():
        return False
    
    # Save the new index
    save_index(index, {
        'files': get_transcription_files(),
        'file_mapping': file_mapping,
        'segment_info': segment_info,
        'num_segments': len(segment_info),
        'created_at': time.time()
    })
    
    return True

class SearchResult(BaseModel):
    text: str
    start_time: float
    file_name: str  # transcription JSON file name (legacy)
    audio_file: str  # original audio file path or name
    speaker: str  # speaker for the matched segment
    speakers: List[str]  # all speakers present in the call (deduplicated, canonical IDs)
    score: float
    emotions: Dict[str, float] = Field(default_factory=dict)  # Emotion probabilities
    dominant_emotion: Optional[str] = None  # Dominant emotion for the segment

@app.on_event("startup")
async def startup_event():
    """Initialize application services on startup."""
    logger.info("Starting up...")
    
    try:
        # Ensure all required directories exist
        os.makedirs("/app/data/uploads", exist_ok=True)
        os.makedirs("/app/data/indices", exist_ok=True)
        os.makedirs("/app/data/audio_processing", exist_ok=True)
        os.makedirs("/app/data/speakers", exist_ok=True)
        logger.info("Ensured all required directories exist")
        
        # Load the model
        if not load_model():
            raise RuntimeError("Failed to load model")
        
        # Optionally load/rebuild index on startup (controlled by AUTO_REBUILD_INDEX)
        auto_rebuild = os.getenv("AUTO_REBUILD_INDEX", "true").lower() == "true"
        logger.info(f"Loading index on startup (AUTO_REBUILD_INDEX={auto_rebuild})")
        start_time = time.time()

        if auto_rebuild:
            # Attempt to load existing index (or build a new one). If no transcriptions are present
            # we start up without an index instead of crashing – the user can upload audio later.
            if not load_transcriptions():
                logger.warning("No transcriptions found or failed to load index — starting without an index. Upload files to build one later.")
        else:
            # Only attempt to use an existing index; skip rebuilding
            loaded_index, metadata = load_index()
            if loaded_index is not None and metadata is not None:
                global index, file_mapping, segment_info
                index = loaded_index
                file_mapping = metadata['file_mapping']
                segment_info = metadata['segment_info']
                logger.info("Loaded existing index (auto rebuild disabled)")
            else:
                logger.info("No existing index found and auto rebuild disabled; starting without index.")
        
        logger.info(f"Startup completed in {time.time() - start_time:.2f} seconds")
    except Exception as e:
        logger.error(f"Startup failed: {str(e)}")
        raise

def _do_rebuild_index(reanalyze_emotions: bool = False):
    """Internal function to rebuild the index."""
    global index, file_mapping, segment_info
    
    try:
        with progress_lock:
            embedding_progress.update({
                "is_processing": True,
                "status": "running",
                "processed_segments": 0,
                "total_segments": 0,
                "start_time": datetime.utcnow(),
                "last_update": datetime.utcnow(),
                "error": None
            })
        
        # Reanalyze emotions if requested
        if reanalyze_emotions:
            logger.info("Starting emotion reanalysis before index rebuild...")
            try:
                with progress_lock:
                    embedding_progress["status"] = "running - emotion reanalysis"
                    embedding_progress["current_file"] = "Analyzing emotions in transcriptions"
                
                # Run the emotion reanalysis
                processed, success = reanalyze_all_transcriptions()
                
                logger.info(f"Emotion reanalysis complete: {success}/{processed} files processed")
                
                with progress_lock:
                    embedding_progress["status"] = "running - building index"
                    embedding_progress["current_file"] = ""
                
            except Exception as e:
                logger.error(f"Error during emotion reanalysis: {str(e)}", exc_info=True)
                # Continue with index rebuild even if emotion analysis fails
        
        logger.info("Starting index rebuild in background...")
        success = load_transcriptions(force_rebuild=True)
        
        if not success:
            error_msg = "Failed to rebuild index"
            with progress_lock:
                embedding_progress["error"] = error_msg
                embedding_progress["status"] = "failed"
            logger.error(error_msg)
            return False
            
        logger.info(f"Successfully rebuilt index with {len(segment_info)} segments")
        return True
        
    except Exception as e:
        error_msg = f"Error during index rebuild: {str(e)}"
        with progress_lock:
            embedding_progress["error"] = error_msg
            embedding_progress["status"] = "failed"
        logger.error(error_msg, exc_info=True)
        return False
    finally:
        with progress_lock:
            embedding_progress["is_processing"] = False
            if embedding_progress["status"] == "running" or embedding_progress["status"] == "running - building index" or embedding_progress["status"] == "running - emotion reanalysis":
                embedding_progress["status"] = "completed"

@app.post("/api/rebuild-index", tags=["admin"])
async def rebuild_index(force: bool = False, reanalyze_emotions: bool = False):
    """
    Trigger a rebuild of the search index in the background.
    
    Args:
        force: Force rebuild even if checksums haven't changed
        reanalyze_emotions: If True, reprocess audio files to update emotion data before rebuilding index
    
    Returns:
        Task ID that can be used to check status
    """
    with progress_lock:
        if embedding_progress["is_processing"]:
            return {
                "success": True,
                "status": "already_running",
                "message": "Index rebuild is already in progress",
                "task_id": embedding_progress.get("task_id")
            }
        
        # Generate a new task ID
        task_id = str(uuid.uuid4())
        embedding_progress["task_id"] = task_id
        
        # Reset progress
        embedding_progress.update({
            "is_processing": True,
            "status": "queued",
            "processed_segments": 0,
            "total_segments": 0,
            "percentage": 0,
            "current_file": "",
            "start_time": None,
            "last_update": datetime.utcnow(),
            "eta_seconds": 0,
            "segments_per_second": 0,
            "error": None
        })
    
    # Add the rebuild task to the queue with reanalyze_emotions flag
    task_queue.put({
        "function": lambda: _do_rebuild_index(reanalyze_emotions=reanalyze_emotions),
        "task_id": task_id
    })
    
    return {
        "success": True,
        "status": "started",
        "message": "Index rebuild started in background" + (
            " with emotion reanalysis" if reanalyze_emotions else ""
        ),
        "task_id": task_id
    }

@app.get("/api/search")
async def search(
    q: Optional[str] = Query(None),
    k: int = Query(10, alias="limit"),
    speaker: Optional[str] = Query(None, description="Filter results by speaker ID (canonical or alias)"),
    emotion: Optional[str] = Query(None, description="Filter results by dominant emotion")
) -> List[SearchResult]:
    # 'k' is number of results (alias 'limit' for frontend)
    if not model or not index:
        raise HTTPException(
            status_code=503, 
            detail="Service not ready. The system is still initializing."
        )
    
    # Allow empty query only if speaker or emotion filters are provided
    if (not q or not q.strip()) and not speaker and not emotion:
        raise HTTPException(status_code=400, detail="Please provide a search query or select a speaker/emotion filter")
    
    try:
        # If query is provided, use semantic search
        if q and q.strip():
            logger.info(f"Processing search query: {q[:100]}...")
            
            # Encode query (SentenceTransformer returns list/np.ndarray)
            query_embedding = model.encode([q], convert_to_numpy=True)
            if query_embedding.ndim == 1:
                query_embedding = query_embedding.reshape(1, -1)
            # FAISS expects float32
            query_embedding = query_embedding.astype('float32')
            
            # Search in FAISS
            k = min(k, 100)  # Limit max results
            distances, indices = index.search(query_embedding, k)
        else:
            # If no query but has filters, return all segments (we'll filter later)
            logger.info("No query provided, using filters only")
            indices = np.array([list(range(min(len(segment_info), 100)))])
            # Use dummy scores (all 1.0) since we're not doing semantic search
            distances = np.ones_like(indices, dtype=np.float32)
        
        # Initialize speaker manager for canonical mapping (may raise if not yet initialized)
        try:
            sm = get_speaker_manager()
        except Exception:
            sm = None
        # Canonical form of filter parameter (if provided)
        canonical_filter = sm.canonicalize(speaker) if (speaker and sm) else speaker

        # Prepare results
        results = []
        limit_results = 100  # Safety limit for non-query searches
        
        for i, (idx, score) in enumerate(zip(indices[0], distances[0])):
            if idx >= len(segment_info):
                continue

            # Apply early limit for non-query searches to avoid returning too many results
            if not q and len(results) >= limit_results:
                break
                
            seg = segment_info[idx]
            raw_seg_speaker = seg.get('speaker') or 'Unknown'
            canonical_seg_speaker = sm.canonicalize(raw_seg_speaker) if sm else raw_seg_speaker
            # Speaker filter (compare canonical IDs)
            if canonical_filter and canonical_seg_speaker != canonical_filter:
                continue
            
            # Emotion filter
            if emotion and seg.get('dominant_emotion') != emotion:
                continue

            file_id = seg.get('file_id') or seg.get('file_idx')  # backward compatibility
            if file_id is None or file_id not in file_mapping:
                continue
            file_info = file_mapping[file_id]

            # Helper to get display label for a speaker ID
            def _speaker_label(sid: str) -> str:
                if sm and sid in sm.speakers:
                    sp = sm.speakers[sid]
                    meta_name = None
                    try:
                        meta_name = sp.metadata.get("name") if sp.metadata else None
                    except Exception:
                        meta_name = None
                    if isinstance(meta_name, str) and meta_name:
                        return meta_name
                    return sp.name or sid
                return sid

            # Collect all speakers (canonical IDs) present in this call/file
            call_speaker_ids: Set[str] = set()
            try:
                seg_ids_for_file = file_info.get('segments', [])
                if seg_ids_for_file:
                    for sid in seg_ids_for_file:
                        if sid < len(segment_info):
                            s_spk_raw = segment_info[sid].get('speaker') or 'Unknown'
                            s_spk_canon = sm.canonicalize(s_spk_raw) if sm else s_spk_raw
                            call_speaker_ids.add(s_spk_canon)
            except Exception:
                # Fallback: at least include the segment speaker
                call_speaker_ids.add(canonical_seg_speaker)

            # Resolve display names
            matched_speaker_name = (
                sm.speakers[canonical_seg_speaker].metadata.get("name") if (sm and canonical_seg_speaker in sm.speakers and sm.speakers[canonical_seg_speaker].metadata and "name" in sm.speakers[canonical_seg_speaker].metadata)
                else sm.speakers[canonical_seg_speaker].name if (sm and canonical_seg_speaker in sm.speakers)
                else canonical_seg_speaker
            )
            call_speaker_names = set()
            for sid in call_speaker_ids:
                if sm and sid in sm.speakers:
                    call_speaker_names.add(sm.speakers[sid].metadata.get("name") if (sm.speakers[sid].metadata and "name" in sm.speakers[sid].metadata) else sm.speakers[sid].name)
                else:
                    call_speaker_names.add(sid)

            # Extract emotion data if available
            emotions = {}
            dominant_emotion = None
            if 'emotions' in seg and isinstance(seg['emotions'], dict):
                emotions = seg['emotions']
            if 'dominant_emotion' in seg:
                dominant_emotion = seg['dominant_emotion']
                
            results.append(SearchResult(
                text=seg['text'],
                start_time=seg['start_time'],
                file_name=(file_info.get('name') or file_info.get('file_name') or "unknown"),
                audio_file=(file_info.get('audio') or file_info.get('name') or file_info.get('file_name') or "unknown"),
                speaker=matched_speaker_name,
                speakers=sorted(call_speaker_names),
                score=float(score),
                emotions=emotions,
                dominant_emotion=dominant_emotion
            ))
        
        logger.info(f"Found {len(results)} results")
        return results
        
    except Exception as e:
        logger.error(f"Search error: {str(e)}")
        raise HTTPException(status_code=500, detail="An error occurred during search")

def safe_path_join(*args) -> str:
    """Safely join path components, handling unicode."""
    try:
        return os.path.join(*args)
    except (UnicodeEncodeError, UnicodeDecodeError):
        # If there's an encoding error, try with unicode strings
        return os.path.join(*[str(arg).encode('utf-8').decode('latin-1') for arg in args])

def find_audio_file(file_name: str) -> Optional[str]:
    """Find audio file by trying different naming patterns."""
    # Normalize the input filename
    file_name = os.path.normpath(file_name)
    
    # Try exact match first
    try:
        if os.path.exists(file_name):
            return file_name
    except (UnicodeEncodeError, UnicodeDecodeError) as e:
        logger.warning(f"Encoding error with filename: {file_name}: {str(e)}")
        # Try with encoded path
        try:
            encoded_path = file_name.encode('utf-8').decode('latin-1')
            if os.path.exists(encoded_path):
                return encoded_path
        except Exception as e:
            logger.warning(f"Failed to handle encoded path {file_name}: {str(e)}")
    
    # Extract base name and try different patterns
    base_name = os.path.basename(file_name)
    base_name_without_ext = os.path.splitext(base_name)[0]
    
    # Common patterns to try
    patterns = [
        base_name,  # Original filename
        base_name.replace('.json', '.mp3'),  # .json -> .mp3
        base_name.replace('_', ' '),  # Underscores to spaces
        base_name.lower(),  # Lowercase
        base_name.upper(),  # Uppercase
        base_name_without_ext,  # Without extension
        base_name_without_ext + '.mp3',  # Add .mp3 extension
        base_name_without_ext.replace('_', '') + '.mp3',  # Remove underscores and add .mp3
    ]
    
    # Try each pattern in the audio directory
    audio_dir = 'data/uploads'
    for pattern in patterns:
        try:
            path = safe_path_join(audio_dir, pattern)
            if os.path.exists(path):
                return path
        except Exception as e:
            logger.warning(f"Error checking path {pattern} in {audio_dir}: {str(e)}")
    
    # Try to find by base name in the audio directory (case insensitive)
    try:
        for file in os.listdir(audio_dir):
            try:
                if (base_name_without_ext.lower() in file.lower() and 
                    file.lower().endswith(('.mp3', '.wav', '.ogg'))):
                    return safe_path_join(audio_dir, file)
            except Exception as e:
                logger.warning(f"Error checking file {file}: {str(e)}")
                continue
    except Exception as e:
        logger.error(f"Error listing directory {audio_dir}: {str(e)}")
    
    logger.warning(f"Could not find audio file for: {file_name}")
    return None

def parse_range_header(range_header: Optional[str], file_size: int) -> Tuple[int, int]:
    """Parse the Range header and return (start_byte, end_byte)."""
    if not range_header:
        return 0, file_size - 1
    
    try:
        range_type, range_spec = range_header.split('=')
        if range_type.strip().lower() != 'bytes':
            return 0, file_size - 1
            
        start_str, end_str = range_spec.split('-')
        start_byte = int(start_str) if start_str else 0
        end_byte = int(end_str) if end_str else file_size - 1
        
        # Ensure the range is within file bounds
        end_byte = min(end_byte, file_size - 1)
        return start_byte, end_byte
    except Exception as e:
        logger.warning(f"Invalid range header '{range_header}': {str(e)}")
        return 0, file_size - 1

@app.get("/audio/{file_name}")
async def get_audio(
    file_name: str, 
    request: Request,
    start: float = 0.0  # Start time in seconds
):
    """Stream audio file with support for range requests and start time offset.
    
    Args:
        file_name: Name of the audio file
        request: The HTTP request object
        start: Start time in seconds from the beginning of the file
    """
    logger.info(f"Requested audio file: {file_name} with start time: {start} seconds")
    
    # Security: Prevent directory traversal
    if '..' in file_name or file_name.startswith('/'):
        raise HTTPException(status_code=400, detail="Invalid file name")
    
    # Try to find the audio file using different patterns
    audio_path = find_audio_file(file_name)
    
    # If not found, try to find it in the file mapping
    if not audio_path or not os.path.exists(audio_path):
        for file_info in file_mapping:
            if file_info['file_name'] == file_name:
                audio_path = file_info['audio_path']
                break
    
    if not audio_path or not os.path.exists(audio_path):
        logger.warning(f"Audio file not found (tried multiple patterns): {file_name}")
        raise HTTPException(status_code=404, detail="Audio file not found")
    
    try:
        # Get file info
        file_size = os.path.getsize(audio_path)
        range_header = request.headers.get('Range')
        
        # If no range header, we'll serve from the start time if provided
        if not range_header and start > 0:
            # Estimate bytes per second (assuming 16kHz, 16-bit, mono = 32000 bytes/second)
            # This is a rough estimate and may need adjustment based on your audio format
            bytes_per_second = 32000  # 16kHz * 16-bit / 8 bits/byte * 1 channel
            start_byte = int(start * bytes_per_second)
            start_byte = min(start_byte, file_size - 1)  # Don't go past end of file
            
            # Create a range header that starts from the calculated position
            range_header = f"bytes={start_byte}-"
        
        # Parse the range header (either from the request or our calculated one)
        start_byte, end_byte = parse_range_header(range_header, file_size)
        
        # Calculate content length
        content_length = end_byte - start_byte + 1
        
        # Read the requested chunk of the file
        with open(audio_path, 'rb') as f:
            f.seek(start_byte)
            data = f.read(content_length)
        
        # Create appropriate headers
        headers = {
            "Content-Range": f"bytes {start_byte}-{end_byte}/{file_size}",
            "Content-Length": str(content_length),
            "Content-Type": "audio/mpeg",
            "Accept-Ranges": "bytes",
            "Content-Disposition": f"inline; filename={os.path.basename(audio_path)}",
            "X-Content-Duration": str((file_size / 32000))  # Estimated duration in seconds
        }
        
        # Return response with appropriate status code
        status_code = 206 if range_header else 200
        
        return Response(
            content=data,
            status_code=status_code,
            headers=headers,
            media_type="audio/mpeg"
        )
        
    except Exception as e:
        logger.error(f"Error serving audio file {audio_path}: {str(e)}")
        # Fall back to serving the whole file if anything goes wrong
        try:
            return FileResponse(
                audio_path.encode('utf-8'),
                media_type="audio/mpeg",
                headers={"Accept-Ranges": "bytes"}
            )
        except Exception as e:
            logger.error(f"Error in FileResponse fallback for {audio_path}: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Error serving audio file: {str(e)}")
    
    raise HTTPException(status_code=404, detail=f"Audio file not found: {file_name}")

# Additional imports
import threading
import uuid
import re
import logging
import time
from datetime import datetime, timedelta
import os
import json
import shutil
import traceback

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Global variables to track embedding progress
embedding_progress = {
    "total_segments": 0,
    "processed_segments": 0,
    "is_processing": False,
    "start_time": None,
    "last_update": None,
    "error": None,
    "current_file": None,
    "eta_seconds": 0,
    "segments_per_second": 0,
    "percentage": 0
}

# Global variables for progress tracking and background tasks
import threading
from queue import Queue

embedding_progress = {
    "is_processing": False,
    "processed_segments": 0,
    "total_segments": 0,
    "percentage": 0,
    "current_file": "",
    "start_time": None,
    "last_update": None,
    "eta_seconds": 0,
    "segments_per_second": 0,
    "error": None,
    "task_id": None,
    "status": "idle"  # idle, running, completed, failed
}

# Thread-safe queue for background tasks
task_queue = Queue()

# Lock for thread-safe updates to global state
progress_lock = threading.Lock()

# Background worker function
def background_worker():
    while True:
        task = task_queue.get()
        if task is None:  # Shutdown signal
            break
        
        try:
            with progress_lock:
                embedding_progress["is_processing"] = True
                embedding_progress["status"] = "running"
                embedding_progress["error"] = None
            
            # Execute the task
            success = task["function"](*task.get("args", []), **task.get("kwargs", {}))
            
            with progress_lock:
                embedding_progress["is_processing"] = False
                embedding_progress["status"] = "completed" if success else "failed"
                if not success and not embedding_progress["error"]:
                    embedding_progress["error"] = "Task failed without error message"
        
        except Exception as e:
            with progress_lock:
                embedding_progress["is_processing"] = False
                embedding_progress["status"] = "failed"
                embedding_progress["error"] = str(e)
                logger.error(f"Background task failed: {str(e)}", exc_info=True)
        
        task_queue.task_done()

# Start the background worker thread
worker_thread = threading.Thread(target=background_worker, daemon=True)
worker_thread.start()

def update_progress(processed, total, current_file=None):
    """Update the progress of the embedding process."""
    with progress_lock:
        embedding_progress["processed_segments"] = processed
        embedding_progress["total_segments"] = total
        embedding_progress["last_update"] = datetime.utcnow()
        if current_file:
            embedding_progress["current_file"] = current_file
        
        # Calculate ETA if we have progress
        if processed > 0 and total > 0 and embedding_progress.get("start_time"):
            elapsed = (datetime.utcnow() - embedding_progress["start_time"]).total_seconds()
            segments_per_second = processed / elapsed if elapsed > 0 else 0
            remaining_segments = total - processed
            eta_seconds = remaining_segments / segments_per_second if segments_per_second > 0 else 0
            embedding_progress["eta_seconds"] = int(eta_seconds)
            embedding_progress["segments_per_second"] = round(segments_per_second, 2)
        
        # Update percentage
        embedding_progress["percentage"] = (processed / total * 100) if total > 0 else 0

@app.get("/api/status")
async def get_status():
    """
    Get the current status of the embedding process.
    This endpoint is designed to be lightweight and responsive even during heavy processing.
    """
    try:
        # Make a shallow copy to avoid thread safety issues
        with progress_lock:
            status = embedding_progress.copy()
        
        # Add some computed fields
        status["is_processing"] = status.get("status", "idle") in ["running", "queued"]
        
        # Calculate time elapsed if we have a start time
        if status.get("start_time"):
            status["elapsed_seconds"] = (datetime.utcnow() - status["start_time"]).total_seconds()
        else:
            status["elapsed_seconds"] = 0
        
        # Ensure we have all required fields
        status.setdefault("processed_segments", 0)
        status.setdefault("total_segments", 0)
        status.setdefault("percentage", 0)
        status.setdefault("current_file", "")
        return status
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ---------------------------------------------------------------------------
# Admin utilities
# ---------------------------------------------------------------------------

from pathlib import Path
import shutil

DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))
UPLOADS_DIR = DATA_DIR / "uploads"
TRANSCRIPTION_DIR = DATA_DIR / "audio_processing"
INDEX_DIR = DATA_DIR / "index"

@app.post("/api/clean-data", tags=["admin"])
async def clean_data():
    """Delete all uploaded audio, transcriptions, index files, and speaker data.
    Fails if any task (transcription or embedding) is running."""
    with progress_lock:
        if embedding_progress.get("is_processing"):
            raise HTTPException(status_code=400, detail="Cannot clean while index rebuild is running")
    if task_queue.qsize() > 0:
        raise HTTPException(status_code=400, detail="Cannot clean while transcription tasks are in progress")

    deleted_any = False
    for p in [UPLOADS_DIR, TRANSCRIPTION_DIR, INDEX_DIR, DATA_DIR / "indices"]:
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
            deleted_any = True
            p.mkdir(parents=True, exist_ok=True)
    
    # Clear speakers data
    try:
        from speaker_manager import get_speaker_manager
        # Delete speakers.json file if it exists
        speakers_file = DATA_DIR / "speakers.json"
        if speakers_file.exists():
            speakers_file.unlink()
            deleted_any = True
            logger.info("Deleted speakers.json file during clean_data")
        
        # Reset the speaker manager if it's initialized
        speaker_manager = get_speaker_manager()
        if speaker_manager:
            speaker_manager.speakers = {}
            speaker_manager.embeddings = {}
            speaker_manager.embedding_matrix = None
            speaker_manager.speaker_ids = []
            speaker_manager.aliases = {}
            speaker_manager._save_speakers()  # Save empty speakers data
            logger.info("Reset speaker manager during clean_data")
    except Exception as e:
        logger.error("Failed to clear speakers data during clean_data: %s", e)

    # Remove database records of processed files so model change can be allowed
    try:
        from models import SessionLocal, ProcessedFile  # local import to avoid circular
        db_session = SessionLocal()
        db_session.query(ProcessedFile).delete()
        db_session.commit()
        db_session.close()
    except Exception as e:
        logger.error("Failed to clear ProcessedFile table during clean_data: %s", e)

    # Reset progress dict
    with progress_lock:
        for k in list(embedding_progress.keys()):
            embedding_progress[k] = None if k != "is_processing" else False
        embedding_progress["status"] = "idle"
        embedding_progress["percentage"] = 0

    return {"success": True, "deleted": deleted_any}

# ------------------------------------------------------------
# Health check endpoint
# ------------------------------------------------------------

@app.api_route("/health", methods=["GET", "HEAD"])
async def health_check(request: Request):
    """
    Lightweight health check endpoint that's always available.
    This endpoint should be extremely fast and not depend on any external services.
    """
    try:
        # For HEAD requests, just return a 200 status with no body
        if request.method == "HEAD":
            return Response(status_code=200)
            
        # For GET requests, return the full health check response
        return {
            "status": "ok",
            "timestamp": datetime.utcnow().isoformat(),
            "api": "running",
            "version": "1.0.0"
        }
    except Exception as e:
        # Even if something goes wrong, return a 200 OK with error status
        return {
            "status": "error",
            "message": f"Health check error: {str(e)}",
            "timestamp": datetime.utcnow().isoformat()
        }

# File upload models
class UploadResponse(BaseModel):
    success: bool
    message: str
    processed_files: List[Dict[str, str]] = []
    errors: List[str] = []

def process_uploaded_file(file: UploadFile, file_type: str, target_dir: Path) -> Dict[str, str]:
    """Process an uploaded file and save it to the appropriate directory."""
    try:
        # Ensure the target directory exists
        target_dir.mkdir(parents=True, exist_ok=True)
        
        # Create a safe filename
        safe_filename = file.filename.replace(" ", "_")
        file_path = target_dir / safe_filename
        
        # Save the file
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
            
        return {
            "filename": safe_filename,
            "saved_path": str(file_path),
            "type": file_type,
            "status": "success"
        }
    except Exception as e:
        return {
            "filename": file.filename,
            "error": str(e),
            "type": file_type,
            "status": "error"
        }

def process_zip_file(file: UploadFile) -> Dict[str, Any]:
    """Process a zip file containing transcriptions and/or audio files."""
    temp_dir = tempfile.mkdtemp()
    results = {
        "processed_files": [],
        "errors": []
    }
    
    try:
        # Save the uploaded zip file
        zip_path = os.path.join(temp_dir, file.filename)
        with open(zip_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Extract the zip file
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            zip_ref.extractall(temp_dir)
        
        # Process extracted files
        for root, _, files in os.walk(temp_dir):
            for filename in files:
                file_path = Path(root) / filename
                rel_path = file_path.relative_to(temp_dir)
                
                # Skip macOS metadata files
                if '__MACOSX' in str(rel_path) or filename.startswith('.'):
                    continue
                
                # Determine file type and target directory
                if filename.lower().endswith('.json'):
                    target_dir = TRANSCRIPTION_DIR
                    file_type = 'transcription'
                elif filename.lower().endswith(('.mp3', '.wav', '.ogg', '.m4a')):
                    target_dir = AUDIO_DIR
                    file_type = 'audio'
                else:
                    results['errors'].append(f"Unsupported file type: {filename}")
                    continue
                
                # Create target directory if it doesn't exist
                target_path = target_dir / filename
                target_path.parent.mkdir(parents=True, exist_ok=True)
                
                # Move the file to the appropriate directory
                try:
                    shutil.move(str(file_path), str(target_path))
                    results['processed_files'].append({
                        'filename': filename,
                        'type': file_type,
                        'saved_path': str(target_path),
                        'status': 'success'
                    })
                except Exception as e:
                    results['errors'].append(f"Error processing {filename}: {str(e)}")
    
    except Exception as e:
        results['errors'].append(f"Error processing zip file: {str(e)}")
    finally:
        # Clean up temporary directory
        shutil.rmtree(temp_dir, ignore_errors=True)
    
    return results

@app.post("/api/upload", response_model=UploadResponse)
async def upload_files(
    files: List[UploadFile] = File(...),
    is_zip: bool = Form(False)
) -> UploadResponse:
    """
    Handle file uploads for transcriptions and audio files.
    
    Supports:
    - Multiple file uploads
    - ZIP file uploads (set is_zip=True)
    - Automatic file type detection
    """
    processed_files = []
    errors = []
    
    try:
        if is_zip and len(files) == 1 and files[0].filename.lower().endswith('.zip'):
            # Process as a zip file
            result = process_zip_file(files[0])
            processed_files.extend(result.get('processed_files', []))
            errors.extend(result.get('errors', []))
        else:
            # Process individual files
            for file in files:
                filename = file.filename.lower()
                
                if filename.endswith('.json'):
                    result = process_uploaded_file(file, 'transcription', TRANSCRIPTION_DIR)
                elif any(filename.endswith(ext) for ext in ['.mp3', '.wav', '.ogg', '.m4a']):
                    result = process_uploaded_file(file, 'audio', AUDIO_DIR)
                else:
                    result = {
                        'filename': file.filename,
                        'error': 'Unsupported file type',
                        'status': 'error'
                    }
                
                if result.get('status') == 'error':
                    errors.append(f"Error processing {file.filename}: {result.get('error')}")
                else:
                    processed_files.append(result)
        
        # Index rebuild is now manual only – no automatic trigger here
        
        return UploadResponse(
            success=len(errors) == 0,
            message=f"Processed {len(processed_files)} files successfully" + 
                   (f" with {len(errors)} errors" if errors else ""),
            processed_files=processed_files,
            errors=errors
        )
    
    except Exception as e:
        return JSONResponse(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=UploadResponse(
                success=False,
                message=f"Error processing upload: {str(e)}",
                processed_files=processed_files,
                errors=errors + [str(e)]
            ).dict()
        )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
