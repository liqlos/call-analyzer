#!/usr/bin/env python
"""
Test script for emotion analysis integration.
This script tests the emotion analysis features by:
1. Loading a sample audio file
2. Processing it with the SpeechToTextProcessor with emotion analysis enabled
3. Printing the resulting emotion data for verification
"""

import os
import json
import logging
from pathlib import Path
import argparse
from typing import Dict, Any

from speech_to_text import SpeechToTextProcessor
from emotion_analyzer import EmotionAnalyzer

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def test_emotion_analysis(audio_path: str, output_path: str = None, language: str = "ru") -> Dict[str, Any]:
    """
    Test emotion analysis on the provided audio file.
    
    Args:
        audio_path: Path to audio file to analyze
        output_path: Optional path to save the transcription with emotion data
        language: Language of the audio
        
    Returns:
        The transcription dictionary with emotion data
    """
    logger.info(f"Testing emotion analysis on file: {audio_path}")
    
    # Initialize the speech-to-text processor
    processor = SpeechToTextProcessor(model_name="tiny")
    
    # Process the audio with emotion analysis
    logger.info("Processing audio with emotion analysis...")
    segments, metadata = processor.transcribe_audio(
        audio_path=audio_path,
        language=language,
        diarize=True,
        analyze_emotions=True
    )
    
    # Prepare the transcription dictionary
    transcription = {
        "segments": segments,
        "metadata": metadata
    }
    
    # Save the result if output path is provided
    if output_path:
        output_dir = os.path.dirname(output_path)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir)
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(transcription, f, ensure_ascii=False, indent=2)
        logger.info(f"Saved transcription with emotion data to: {output_path}")
    
    # Print summary information
    total_segments = len(segments)
    segments_with_emotions = sum(1 for s in segments if 'emotions' in s)
    logger.info(f"Processed {total_segments} segments, {segments_with_emotions} with emotion data")
    
    if 'overall_emotions' in metadata:
        logger.info("Overall emotions detected:")
        for emotion, score in metadata['overall_emotions'].items():
            logger.info(f"  - {emotion}: {score:.4f}")
        
        if 'dominant_emotion' in metadata:
            logger.info(f"Dominant emotion: {metadata['dominant_emotion']}")
    
    return transcription

def main():
    parser = argparse.ArgumentParser(description="Test emotion analysis integration")
    parser.add_argument("audio_path", help="Path to the audio file to analyze")
    parser.add_argument("--output", "-o", help="Path to save the transcription JSON with emotion data")
    parser.add_argument("--language", "-l", default="ru", help="Language code (default: ru)")
    args = parser.parse_args()
    
    test_emotion_analysis(args.audio_path, args.output, args.language)

if __name__ == "__main__":
    main()
