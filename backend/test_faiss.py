import logging
import numpy as np
import faiss
import torch
import sys
import os
from pathlib import Path

# Set up logging
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Constants
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
INDEX_DIR = DATA_DIR / "indices"
INDEX_FILE = INDEX_DIR / "faiss_index.index"
METADATA_FILE = INDEX_DIR / "metadata.pkl"

def load_index():
    """Load FAISS index and metadata from disk."""
    logger.info(f"Loading index from {INDEX_FILE}")
    
    if not INDEX_FILE.exists() or not METADATA_FILE.exists():
        logger.error("Index files not found")
        return None, None
    
    try:
        # Load FAISS index
        index = faiss.read_index(str(INDEX_FILE))
        logger.info(f"Loaded index with {index.ntotal} vectors")
        
        # Load metadata
        import pickle
        with open(METADATA_FILE, 'rb') as f:
            metadata = pickle.load(f)
        
        return index, metadata
        
    except Exception as e:
        logger.error(f"Error loading index: {e}", exc_info=True)
        return None, None

def test_search(index, query_text, model, k=5):
    """Test search functionality with a query."""
    try:
        logger.info(f"Testing search with query: {query_text}")
        
        # Encode query
        logger.info("Encoding query...")
        query_embedding = model.encode([query_text])[0].astype('float32')
        logger.info(f"Query embedding shape: {query_embedding.shape}")
        
        # Perform search
        logger.info("Performing search...")
        distances, indices = index.search(np.array([query_embedding]), k)
        logger.info(f"Search complete. Found {len(indices[0])} results.")
        
        return distances, indices
        
    except Exception as e:
        logger.error(f"Error during search: {e}", exc_info=True)
        return None, None

def main():
    # Load the model
    logger.info("Loading model...")
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer('sentence-transformers/paraphrase-multilingual-mpnet-base-v2')
    logger.info("Model loaded successfully")
    
    # Load the index
    index, metadata = load_index()
    if index is None or metadata is None:
        logger.error("Failed to load index")
        return 1
    
    # Test search
    query = "test"
    distances, indices = test_search(index, query, model)
    
    if distances is not None and indices is not None:
        logger.info("Search results:")
        for i, (distance, idx) in enumerate(zip(distances[0], indices[0])):
            logger.info(f"{i+1}. Index: {idx}, Distance: {distance}")
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
