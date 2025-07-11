"""
Tool to reanalyze emotion data in all existing transcriptions
"""

import os
import json
import time
import logging
import argparse
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import torchaudio
import numpy as np
import torch

# Import from the emotion analyzer module
from emotion_analyzer import get_emotion_analyzer, init_emotion_analyzer, EmotionResult

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def find_audio_file(transcription_path: Path, audio_filename: Optional[str] = None) -> Optional[Path]:
    """
    Find the audio file corresponding to a transcription file.
    
    Args:
        transcription_path: Path to the transcription JSON file
        audio_filename: Optional filename from the transcription metadata
        
    Returns:
        Path to the audio file or None if not found
    """
    # First, try using the audio_filename from the transcription
    if audio_filename:
        # Check upload directory first (typical location)
        upload_dir = Path(os.environ.get("DATA_DIR", "/app/data")) / "uploads"
        
        # Try various combinations
        candidates = [
            upload_dir / audio_filename,  # Direct path
            upload_dir / Path(audio_filename).name,  # Just the filename
        ]
        
        # Try common audio extensions if needed
        if not any(ext in audio_filename.lower() for ext in [".wav", ".mp3", ".flac", ".ogg", ".m4a"]):
            for ext in [".wav", ".mp3", ".flac", ".ogg", ".m4a"]:
                candidates.append(upload_dir / f"{audio_filename}{ext}")
                candidates.append(upload_dir / f"{Path(audio_filename).stem}{ext}")
        
        # Check all candidates
        for candidate in candidates:
            if candidate.exists():
                return candidate
    
    # If we get here, we need to try to infer the audio file from the transcription path
    # Extract task_id from transcription path (assuming path like .../audio_processing/{task_id}/transcription.json)
    task_id = transcription_path.parent.name
    
    # Look in the uploads directory for files with matching task_id in filename
    upload_dir = Path(os.environ.get("DATA_DIR", "/app/data")) / "uploads"
    if upload_dir.exists():
        for ext in [".wav", ".mp3", ".flac", ".ogg", ".m4a"]:
            for candidate in upload_dir.glob(f"*{task_id}*{ext}"):
                return candidate
    
    # Couldn't find the audio file
    return None

def reanalyze_transcription_emotion(transcription_path: Path) -> bool:
    """
    Reanalyze emotion data for a single transcription file.
    
    Args:
        transcription_path: Path to the transcription JSON file
        
    Returns:
        True if successful, False otherwise
    """
    try:
        # Load the transcription
        with open(transcription_path, 'r', encoding='utf-8') as f:
            transcription = json.load(f)
        
        # Get audio filename from transcription
        audio_filename = transcription.get("audio_file")
        
        # Find the corresponding audio file
        audio_path = find_audio_file(transcription_path, audio_filename)
        if not audio_path:
            logger.warning(f"Could not find audio file for {transcription_path}")
            return False
        
        # Get emotion analyzer
        emotion_analyzer = get_emotion_analyzer()
        if not emotion_analyzer:
            logger.error("Emotion analyzer not initialized")
            return False
        
        # Load audio file
        logger.info(f"Processing audio: {audio_path}")
        try:
            waveform, sample_rate = torchaudio.load(str(audio_path))
            # Convert to mono if stereo
            if waveform.shape[0] > 1:
                waveform = torch.mean(waveform, dim=0, keepdim=True)
        except Exception as e:
            logger.error(f"Failed to load audio file {audio_path}: {e}")
            return False
        
        # Process each segment
        segments = transcription.get("segments", [])
        for i, segment in enumerate(segments):
            start_time = segment.get("start", 0)
            end_time = segment.get("end", 0)
            
            # Extract segment audio
            start_sample = int(start_time * sample_rate)
            end_sample = int(end_time * sample_rate)
            
            if start_sample >= waveform.shape[1] or end_sample > waveform.shape[1]:
                logger.warning(f"Segment {i} time range [{start_time}-{end_time}] is invalid for audio length {waveform.shape[1]/sample_rate:.2f}s")
                continue
                
            segment_waveform = waveform[:, start_sample:end_sample]
            
            # Analyze emotions for this segment
            try:
                emotion_result = emotion_analyzer.analyze_segment(
                    segment_waveform, 
                    sample_rate, 
                    start_time=start_time, 
                    end_time=end_time
                )
                
                # Update segment with new emotion data
                segment["emotions"] = emotion_result.emotions
                segment["dominant_emotion"] = emotion_result.dominant_emotion
                
                logger.debug(f"Processed segment {i+1}/{len(segments)} with emotions: {emotion_result.emotions}")
            except Exception as e:
                logger.error(f"Failed to analyze emotions for segment {i} of {transcription_path}: {e}")
                # Continue with other segments
        
        # Save the updated transcription
        with open(transcription_path, 'w', encoding='utf-8') as f:
            json.dump(transcription, f, ensure_ascii=False, indent=2)
        
        logger.info(f"Successfully updated emotions in {transcription_path}")
        return True
        
    except Exception as e:
        logger.error(f"Error processing {transcription_path}: {e}")
        return False

def reanalyze_all_transcriptions() -> Tuple[int, int]:
    """
    Reanalyze all transcription files in the data directory.
    
    Returns:
        Tuple of (processed_count, success_count)
    """
    # Initialize the emotion analyzer first
    try:
        # Initialize with default settings (will use appropriate model based on config)
        init_emotion_analyzer()
        logger.info("Emotion analyzer initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize emotion analyzer: {e}")
        return 0, 0
        
    # Find all transcription files
    data_dir = Path(os.environ.get("DATA_DIR", "/app/data"))
    transcription_dir = data_dir / "audio_processing"
    
    if not transcription_dir.exists():
        logger.warning(f"Transcription directory {transcription_dir} does not exist")
        return 0, 0
    
    # Find all JSON files recursively
    transcription_files = list(transcription_dir.rglob("*.json"))
    
    if not transcription_files:
        logger.warning("No transcription files found")
        return 0, 0
    
    logger.info(f"Found {len(transcription_files)} transcription files to process")
    
    # Process each file
    processed_count = 0
    success_count = 0
    
    for i, file_path in enumerate(transcription_files):
        logger.info(f"Processing {i+1}/{len(transcription_files)}: {file_path.name}")
        processed_count += 1
        
        if reanalyze_transcription_emotion(file_path):
            success_count += 1
    
    logger.info(f"Reanalysis complete: {success_count}/{processed_count} files successfully processed")
    return processed_count, success_count

def main():
    """Run the emotion reanalysis tool."""
    parser = argparse.ArgumentParser(description="Reanalyze emotions in existing transcriptions")
    parser.add_argument("--data-dir", help="Data directory path", default="/app/data")
    args = parser.parse_args()
    
    # Set data directory from args
    os.environ["DATA_DIR"] = args.data_dir
    
    # Run reanalysis
    start_time = time.time()
    processed, success = reanalyze_all_transcriptions()
    duration = time.time() - start_time
    
    logger.info(f"Completed in {duration:.2f}s - Processed: {processed}, Success: {success}")

if __name__ == "__main__":
    main()
