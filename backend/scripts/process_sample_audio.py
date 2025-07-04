#!/usr/bin/env python3
"""
Test script to verify the audio processing pipeline.
This script uploads a sample audio file and monitors the processing status.
"""

import os
import sys
import time
import json
import logging
import requests
from pathlib import Path
from typing import Dict, Any, Optional

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configuration
BASE_URL = "http://localhost:8000/api"
SAMPLE_AUDIO_PATH = Path("../sample_audio.mp3")  # Update this path as needed

class AudioProcessorTester:
    def __init__(self, base_url: str = BASE_URL):
        self.base_url = base_url
        self.session = requests.Session()
        self.session.headers.update({
            'accept': 'application/json',
        })
    
    def upload_audio(self, file_path: Path) -> Optional[Dict[str, Any]]:
        """Upload an audio file for processing."""
        if not file_path.exists():
            logger.error(f"Audio file not found: {file_path}")
            return None
        
        url = f"{self.base_url}/audio/upload"
        
        try:
            with open(file_path, 'rb') as f:
                files = {'file': (file_path.name, f, 'audio/mp3')}
                response = self.session.post(url, files=files)
                response.raise_for_status()
                return response.json()
        except Exception as e:
            logger.error(f"Error uploading file: {e}")
            return None
    
    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Get the status of a processing task."""
        url = f"{self.base_url}/audio/tasks/{task_id}"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error getting task status: {e}")
            return None
    
    def wait_for_task_completion(self, task_id: str, timeout: int = 300, interval: int = 5) -> bool:
        """Wait for a task to complete."""
        start_time = time.time()
        
        while True:
            status = self.get_task_status(task_id)
            if not status:
                return False
            
            logger.info(f"Status: {status.get('status')} - {status.get('progress', {}).get('message', '')}")
            
            if status.get('status') == 'completed':
                return True
            elif status.get('status') in ('failed', 'cancelled'):
                logger.error(f"Task failed: {status.get('error', 'Unknown error')}")
                return False
            
            if time.time() - start_time > timeout:
                logger.error(f"Task timed out after {timeout} seconds")
                return False
            
            time.sleep(interval)
    
    def list_speakers(self) -> Optional[Dict[str, Any]]:
        """List all known speakers."""
        url = f"{self.base_url}/audio/speakers"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error listing speakers: {e}")
            return None
    
    def test_audio_processing(self, audio_path: Path) -> bool:
        """Test the audio processing pipeline."""
        logger.info(f"Starting audio processing test with file: {audio_path}")
        
        # Step 1: Upload the audio file
        logger.info("Uploading audio file...")
        upload_result = self.upload_audio(audio_path)
        if not upload_result:
            logger.error("Failed to upload audio file")
            return False
        
        task_id = upload_result.get('task_id')
        if not task_id:
            logger.error("No task ID returned from upload")
            return False
        
        logger.info(f"Upload successful. Task ID: {task_id}")
        
        # Step 2: Wait for processing to complete
        logger.info("Waiting for processing to complete...")
        if not self.wait_for_task_completion(task_id):
            logger.error("Audio processing failed")
            return False
        
        # Step 3: Get the final task status
        final_status = self.get_task_status(task_id)
        if not final_status:
            logger.error("Failed to get final task status")
            return False
        
        logger.info("\n=== Processing Complete ===")
        logger.info(f"Status: {final_status.get('status')}")
        
        # Log some details about the transcription
        if 'result' in final_status and 'transcription_path' in final_status['result']:
            try:
                with open(final_status['result']['transcription_path'], 'r', encoding='utf-8') as f:
                    transcription = json.load(f)
                    
                logger.info(f"Language: {transcription.get('language', 'unknown')}")
                logger.info(f"Number of segments: {len(transcription.get('segments', []))}")
                
                # Log speaker information if available
                speakers = set()
                for seg in transcription.get('segments', []):
                    if 'speaker' in seg:
                        speakers.add(seg['speaker'])
                
                if speakers:
                    logger.info(f"Detected speakers: {', '.join(speakers)}")
                
                # Log first few segments
                logger.info("\n=== Sample Transcription ===")
                for seg in transcription.get('segments', [])[:5]:
                    speaker = seg.get('speaker', 'Unknown')
                    logger.info(f"[{speaker}] {seg.get('text', '')}")
                
                if len(transcription.get('segments', [])) > 5:
                    logger.info("... (truncated)")
                    
            except Exception as e:
                logger.error(f"Error reading transcription: {e}")
        
        return True

def main():
    # Check if audio file exists
    if not SAMPLE_AUDIO_PATH.exists():
        logger.error(f"Sample audio file not found at {SAMPLE_AUDIO_PATH}")
        logger.info("Please place a sample audio file at this location or update the path.")
        return 1
    
    tester = AudioProcessorTester()
    
    # Test audio processing
    logger.info("=== Testing Audio Processing ===")
    success = tester.test_audio_processing(SAMPLE_AUDIO_PATH)
    
    if success:
        logger.info("\n=== Audio Processing Test Passed ===")
        
        # List known speakers
        logger.info("\n=== Listing Known Speakers ===")
        speakers = tester.list_speakers()
        if speakers:
            logger.info(f"Found {len(speakers.get('speakers', []))} speakers")
            for i, speaker in enumerate(speakers.get('speakers', [])[:5], 1):
                logger.info(f"{i}. {speaker.get('name', 'Unknown')} (ID: {speaker.get('id')})")
            if len(speakers.get('speakers', [])) > 5:
                logger.info(f"... and {len(speakers['speakers']) - 5} more")
        
        return 0
    else:
        logger.error("\n=== Audio Processing Test Failed ===")
        return 1

if __name__ == "__main__":
    sys.exit(main())
