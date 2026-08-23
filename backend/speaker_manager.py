import json
import logging
import shutil
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import faiss
import numpy as np

logger = logging.getLogger(__name__)

@dataclass
class Speaker:
    """Represents a speaker with their metadata and embeddings."""
    id: str
    name: str
    created_at: float
    updated_at: float
    embeddings: List[List[float]] = None
    metadata: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.embeddings is None:
            self.embeddings = []
        if self.metadata is None:
            self.metadata = {}
    
    def add_embedding(self, embedding: List[float]) -> None:
        """Add a new embedding for this speaker."""
        self.embeddings.append(embedding)
        self.updated_at = time.time()
    
    def get_average_embedding(self) -> Optional[np.ndarray]:
        """Get the average embedding for this speaker."""
        if not self.embeddings:
            return None
        return np.mean(np.array(self.embeddings), axis=0)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert speaker to dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "embeddings": self.embeddings,
            "metadata": self.metadata,
            "embedding_count": len(self.embeddings)
        }

class SpeakerManager:
    """Manages speaker information and identification."""
    
    def __init__(self, data_dir: str):
        """
        Initialize the speaker manager.
        
        Args:
            data_dir: Directory to store speaker data
        """
        self.data_dir = Path(data_dir)
        self.speakers_file = self.data_dir / "speakers.json"
        self.speakers: Dict[str, Speaker] = {}
        self.embeddings: Dict[str, np.ndarray] = {}  # speaker_id -> average embedding
        self.embedding_matrix: Optional[np.ndarray] = None
        self.speaker_ids: List[str] = []
        # Guards speakers/embeddings/FAISS index against concurrent task threads
        self._lock = threading.RLock()
        
        # Create data directory if it doesn't exist
        self.data_dir.mkdir(parents=True, exist_ok=True)
        
        # Load existing speakers
        self._load_speakers()
    
    def _load_speakers(self) -> None:
        """Load speakers from disk."""
        if not self.speakers_file.exists():
            logger.info(f"No speakers file found at {self.speakers_file}, starting with empty database")
            return
        
        try:
            with open(self.speakers_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            for speaker_data in data.get('speakers', []):
                speaker = Speaker(
                    id=speaker_data['id'],
                    name=speaker_data['name'],
                    created_at=speaker_data.get('created_at', time.time()),
                    updated_at=speaker_data.get('updated_at', time.time()),
                    embeddings=speaker_data.get('embeddings', []),
                    metadata=speaker_data.get('metadata', {})
                )
                self.speakers[speaker.id] = speaker
                
                # Update embeddings index
                avg_embedding = speaker.get_average_embedding()
                if avg_embedding is not None:
                    self.embeddings[speaker.id] = avg_embedding
            
            self._update_embedding_matrix()
            logger.info(f"Loaded {len(self.speakers)} speakers from {self.speakers_file}")
            
        except Exception as e:
            logger.error(f"Error loading speakers: {e}", exc_info=True)
            # Start with an empty database if there's an error
            self.speakers = {}
    
    def _save_speakers(self) -> None:
        """Save speakers to disk."""
        try:
            data = {
                'version': '1.0',
                'updated_at': time.time(),
                'speakers': [speaker.to_dict() for speaker in self.speakers.values()]
            }
            
            # Create a backup if the file exists
            if self.speakers_file.exists():
                backup_file = self.speakers_file.with_suffix('.bak')
                shutil.copy2(self.speakers_file, backup_file)
            
            # Write the new file
            with open(self.speakers_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                
        except Exception as e:
            logger.error(f"Error saving speakers: {e}", exc_info=True)
            raise
    
    def _update_embedding_matrix(self) -> None:
        """Update the embedding matrix and FAISS index for fast similarity search."""
        if not self.embeddings:
            self.embedding_matrix = None
            self.speaker_ids = []
            return
            
        # Update the simple embedding matrix (kept for backward compatibility)
        self.speaker_ids = list(self.embeddings.keys())
        self.embedding_matrix = np.array([self.embeddings[sid] for sid in self.speaker_ids])
        
        # Update the FAISS index for efficient similarity search
        self._build_faiss_index()
    
    def create_speaker(self, name: str, metadata: Optional[Dict] = None) -> Speaker:
        """
        Create a new speaker.
        
        Args:
            name: Speaker name
            metadata: Optional metadata
            
        Returns:
            Created Speaker object
        """
        speaker_id = str(uuid.uuid4())
        now = time.time()
        
        speaker = Speaker(
            id=speaker_id,
            name=name,
            created_at=now,
            updated_at=now,
            metadata=metadata or {}
        )
        
        self.speakers[speaker_id] = speaker
        self._save_speakers()
        
        return speaker
    
    def get_speaker(self, speaker_id: str) -> Optional[Speaker]:
        """
        Get a speaker by ID.
        
        Args:
            speaker_id: Speaker ID
            
        Returns:
            Speaker object or None if not found
        """
        return self.speakers.get(speaker_id)
    
    def update_speaker(self, speaker_id: str, name: str = None, metadata: Dict = None) -> Optional[Speaker]:
        """
        Update speaker information.
        
        Args:
            speaker_id: Speaker ID
            name: New name (optional)
            metadata: New metadata (optional)
            
        Returns:
            Updated Speaker object or None if not found
        """
        if speaker_id not in self.speakers:
            return None
        
        speaker = self.speakers[speaker_id]
        
        if name is not None:
            speaker.name = name
        
        if metadata is not None:
            speaker.metadata.update(metadata)
        
        speaker.updated_at = time.time()
        self._save_speakers()
        
        return speaker
    
    def delete_speaker(self, speaker_id: str) -> bool:
        """
        Delete a speaker.
        
        Args:
            speaker_id: Speaker ID
            
        Returns:
            True if speaker was deleted, False if not found
        """
        if speaker_id in self.speakers:
            del self.speakers[speaker_id]
            
            # Update embeddings index
            if speaker_id in self.embeddings:
                del self.embeddings[speaker_id]
                self._update_embedding_matrix()
            
            self._save_speakers()
            return True
        
        return False
    
    def list_speakers(self) -> List[Dict]:
        """
        List all speakers.
        
        Returns:
            List of speaker dictionaries
        """
        return [speaker.to_dict() for speaker in self.speakers.values()]
    
    def add_speaker_embedding(self, speaker_id: str, embedding: Union[List[float], np.ndarray]) -> bool:
        """
        Add an embedding for a speaker.
        
        Args:
            speaker_id: Speaker ID
            embedding: Speaker embedding vector (list or numpy array)
            
        Returns:
            True if successful, False if speaker not found
        """
        with self._lock:
            if speaker_id not in self.speakers:
                return False

            # Convert to numpy array if needed
            if isinstance(embedding, list):
                embedding = np.array(embedding, dtype=np.float32)

            # Ensure the embedding is normalized
            embedding = embedding / np.linalg.norm(embedding)

            speaker = self.speakers[speaker_id]
            speaker.add_embedding(embedding.tolist())  # Store as list for JSON serialization

            # Update the speaker's average embedding
            avg_embedding = speaker.get_average_embedding()
            if avg_embedding is not None:
                self.embeddings[speaker_id] = avg_embedding
                self._update_embedding_matrix()

            self._save_speakers()
        return True
        
    def get_speaker_embeddings(self, speaker_id: str) -> List[np.ndarray]:
        """
        Get all embeddings for a speaker.
        
        Args:
            speaker_id: Speaker ID
            
        Returns:
            List of numpy arrays containing the speaker's embeddings
        """
        speaker = self.get_speaker(speaker_id)
        if not speaker or not speaker.embeddings:
            return []
            
        return [np.array(emb, dtype=np.float32) for emb in speaker.embeddings]
        
    def find_similar_speakers(self, embedding: np.ndarray, k: int = 5, min_similarity: float = 0.7) -> List[Tuple[str, float]]:
        """
        Find the top-k most similar speakers to the given embedding.
        
        Args:
            embedding: Query embedding
            k: Maximum number of results to return
            min_similarity: Minimum similarity score (0-1)
            
        Returns:
            List of (speaker_id, similarity_score) tuples, sorted by score (descending)
        """
        if not hasattr(self, 'faiss_index') or not self.speaker_ids:
            return []
            
        # Ensure embedding is 2D array for FAISS
        if len(embedding.shape) == 1:
            embedding = embedding.reshape(1, -1)
            
        # Normalize the query embedding
        faiss.normalize_L2(embedding)
        
        # Search for similar speakers (lock: index may be rebuilt concurrently)
        with self._lock:
            k = min(k, len(self.speaker_ids))
            distances, indices = self.faiss_index.search(embedding, k=k)

            # Filter by min_similarity
            results = []
            for i in range(k):
                if indices[0][i] == -1:  # No more results
                    break

                score = float(distances[0][i])  # Inner product on normalized vectors == cosine similarity
                if score >= min_similarity and indices[0][i] < len(self.speaker_ids):
                    speaker_id = self.speaker_ids[indices[0][i]]
                    results.append((speaker_id, float(score)))

        return results
    
    def identify_speaker(self, embedding: np.ndarray, threshold: float = 0.7) -> Tuple[Optional[str], float]:
        """
        Identify the most similar speaker for the given embedding.
        
        Args:
            embedding: Speaker embedding to identify (numpy array)
            threshold: Similarity threshold (0-1)
            
        Returns:
            Tuple of (speaker_id, similarity_score) or (None, 0.0) if no match found
        """
        if not hasattr(self, 'faiss_index') or not self.speaker_ids:
            return None, 0.0
        
        # Ensure embedding is 2D array for FAISS
        if len(embedding.shape) == 1:
            embedding = embedding.reshape(1, -1)
            
        # Normalize the embedding
        faiss.normalize_L2(embedding)
        
        # Search for similar speakers (lock: index may be rebuilt concurrently)
        with self._lock:
            distances, indices = self.faiss_index.search(embedding, k=1)

            if indices[0][0] == -1:  # No match found
                return None, 0.0

            best_score = float(distances[0][0])  # Inner product on normalized vectors == cosine similarity
            best_idx = indices[0][0]
            matched_id = self.speaker_ids[best_idx] if best_idx < len(self.speaker_ids) else None
        
        if best_score >= threshold and matched_id is not None:
            return matched_id, float(best_score)
            
        return None, 0.0
        
    def add_or_identify_speaker(self, embedding: np.ndarray, threshold: float = 0.8, 
                              min_speaker_count: int = 2) -> Tuple[str, bool]:
        """
        Either identify an existing speaker or create a new one based on the embedding.
        
        Args:
            embedding: Speaker embedding to identify or add
            threshold: Similarity threshold for matching existing speakers
            min_speaker_count: Minimum number of segments required to create a new speaker
            
        Returns:
            Tuple of (speaker_id, is_new_speaker)
        """
        # Try to find a matching speaker
        speaker_id, score = self.identify_speaker(embedding, threshold)
        
        if speaker_id is not None:
            # Update the speaker's embedding with the new data
            self.add_speaker_embedding(speaker_id, embedding)
            return speaker_id, False
            
        # If no match found, create a new speaker
        speaker_name = f"Speaker {len(self.speakers) + 1}"
        speaker = self.create_speaker(speaker_name)
        self.add_speaker_embedding(speaker.id, embedding)
        
        return speaker.id, True
        
    def _build_faiss_index(self):
        """Build or update the FAISS index for fast similarity search."""
        if not self.embeddings:
            self.faiss_index = None
            return
            
        # Get all embeddings as a matrix
        embeddings = []
        self.speaker_ids = []
        
        for speaker_id, embedding in self.embeddings.items():
            if embedding is not None:
                embeddings.append(embedding)
                self.speaker_ids.append(speaker_id)
        
        if not embeddings:
            self.faiss_index = None
            return
            
        # Convert to numpy array and normalize
        embeddings = np.array(embeddings, dtype='float32')
        faiss.normalize_L2(embeddings)
        
        # Create or update FAISS index
        dimension = embeddings.shape[1]
        if not hasattr(self, 'faiss_index') or self.faiss_index is None:
            self.faiss_index = faiss.IndexFlatIP(dimension)  # Inner product (cosine similarity)
            
        # Clear existing index and add new vectors
        if self.faiss_index.ntotal > 0:
            self.faiss_index.reset()
            
        self.faiss_index.add(embeddings)

# Global speaker manager instance
speaker_manager: Optional[SpeakerManager] = None

def init_speaker_manager(data_dir: str) -> SpeakerManager:
    """
    Initialize the global speaker manager.
    
    Args:
        data_dir: Directory to store speaker data
        
    Returns:
        Initialized SpeakerManager instance
    """
    global speaker_manager
    if speaker_manager is None:
        speaker_manager = SpeakerManager(data_dir)
    return speaker_manager

def get_speaker_manager() -> SpeakerManager:
    """
    Get the global speaker manager instance.
    
    Returns:
        SpeakerManager instance
        
    Raises:
        RuntimeError: If speaker manager is not initialized
    """
    if speaker_manager is None:
        raise RuntimeError("Speaker manager not initialized. Call init_speaker_manager() first.")
    return speaker_manager
