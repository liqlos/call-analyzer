import os
import numpy as np
import torch
import logging
import pickle
import librosa
import torch.nn.functional as F
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass
from pathlib import Path
from transformers import AutoModelForAudioClassification, AutoFeatureExtractor

logger = logging.getLogger(__name__)

@dataclass
class EmotionResult:
    """Emotion analysis result for a speech segment."""
    start_time: float
    end_time: float
    emotions: Dict[str, float]  # Emotion name -> confidence score
    dominant_emotion: str

class EmotionAnalyzer:
    """Emotion analyzer using pre-trained Hugging Face model for audio emotion recognition."""
    
    # Default emotion categories
    EMOTIONS = ["neutral", "happy", "sad", "angry", "fearful", "surprise"]
    
    # Default model ID from Hugging Face
    DEFAULT_MODEL_ID = "ehcalabres/wav2vec2-lg-xlsr-en-speech-emotion-recognition"
    
    def __init__(self, model_id: Optional[str] = None, device: Optional[str] = None):
        """Initialize the emotion analyzer with a pre-trained model.
        
        Args:
            model_id: Hugging Face model ID or local path, defaults to speech emotion recognition model
            device: Device to run inference on ('cpu' or 'cuda')
        """
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        logger.info(f"Initializing emotion analyzer on {self.device}")
        
        # Set default model ID if not provided
        self.model_id = model_id or self.DEFAULT_MODEL_ID
        
        # Load pre-trained model and feature extractor
        self._load_model()
    
    def _load_model(self):
        """Load pre-trained model and feature extractor from Hugging Face."""
        try:
            logger.info(f"Loading emotion model {self.model_id}")
            
            # Load feature extractor for audio preprocessing
            self.feature_extractor = AutoFeatureExtractor.from_pretrained(self.model_id)
            
            # Load pre-trained model
            self.model = AutoModelForAudioClassification.from_pretrained(self.model_id).to(self.device)
            
            # Get emotion labels from model config
            if hasattr(self.model.config, 'id2label') and self.model.config.id2label:
                self.id2label = self.model.config.id2label
                self.EMOTIONS = list(self.id2label.values())
                logger.info(f"Loaded emotion labels from model: {self.EMOTIONS}")
            
            logger.info("Emotion model loaded successfully")
        except Exception as e:
            logger.error(f"Error loading emotion model: {e}")
            raise RuntimeError(f"Failed to load emotion recognition model: {e}")
    
    def _process_audio(self, audio_data: np.ndarray, sample_rate: int):
        """Process audio data for the model.
        
        Args:
            audio_data: Audio waveform
            sample_rate: Audio sample rate
            
        Returns:
            Processed features ready for model input
        """
        try:
            # Convert to mono if needed
            if len(audio_data.shape) > 1:
                audio_data = np.mean(audio_data, axis=0)
            
            # Resample if needed
            if sample_rate != self.feature_extractor.sampling_rate:
                audio_data = librosa.resample(
                    y=audio_data,
                    orig_sr=sample_rate, 
                    target_sr=self.feature_extractor.sampling_rate
                )
                sample_rate = self.feature_extractor.sampling_rate
            
            # Extract features using the model's feature extractor
            inputs = self.feature_extractor(
                audio_data, 
                sampling_rate=sample_rate,
                return_tensors="pt"
            )
            
            # Move to the appropriate device
            for key in inputs:
                if isinstance(inputs[key], torch.Tensor):
                    inputs[key] = inputs[key].to(self.device)
                    
            return inputs
            
        except Exception as e:
            logger.error(f"Error processing audio: {e}")
            raise RuntimeError(f"Failed to process audio: {e}")
    
    def analyze_segment(
        self, 
        audio_data: np.ndarray, 
        sample_rate: int, 
        start_time: float,
        end_time: float
    ) -> EmotionResult:
        """Analyze emotions in an audio segment using the pre-trained model.
        
        Args:
            audio_data: Audio waveform
            sample_rate: Audio sample rate
            start_time: Start time of segment in seconds
            end_time: End time of segment in seconds
            
        Returns:
            EmotionResult object with emotion scores
        """
        try:
            # Process audio for the model
            inputs = self._process_audio(audio_data, sample_rate)
            
            # Get model prediction
            with torch.no_grad():
                outputs = self.model(**inputs)
                logits = outputs.logits
                
                # Convert logits to probabilities
                probs = F.softmax(logits, dim=-1)[0].cpu().numpy()
            
            # Create emotion dictionary
            emotion_dict = {emotion: float(prob) for emotion, prob in zip(self.EMOTIONS, probs)}
            
            # Get dominant emotion
            dominant_idx = np.argmax(probs)
            dominant_emotion = self.EMOTIONS[dominant_idx]
            
            return EmotionResult(
                start_time=start_time,
                end_time=end_time,
                emotions=emotion_dict,
                dominant_emotion=dominant_emotion
            )
        except Exception as e:
            logger.error(f"Error predicting emotions: {e}")
            # Fallback to neutral emotion
            fallback_emotion = "neutral" if "neutral" in self.EMOTIONS else self.EMOTIONS[0]
            return EmotionResult(
                start_time=start_time,
                end_time=end_time,
                emotions={emotion: 0.1 for emotion in self.EMOTIONS},
                dominant_emotion=fallback_emotion
            )
    
    def analyze_audio_file(
        self, 
        audio_path: str, 
        segments: List[Dict[str, Any]]
    ) -> List[EmotionResult]:
        """Analyze emotions in all segments of an audio file.
        
        Args:
            audio_path: Path to audio file
            segments: List of transcription segments with start/end times
            
        Returns:
            List of EmotionResult objects for each segment
        """
        logger.info(f"Analyzing emotions in {audio_path}")
        
        try:
            # Load audio file
            audio_data, sample_rate = librosa.load(audio_path, sr=None)
            
            results = []
            
            # Process each segment
            for segment in segments:
                start_time = segment.get("start", 0)
                end_time = segment.get("end", 0)
                
                # Skip invalid segments
                if end_time <= start_time:
                    continue
                
                # Get audio data for segment
                start_sample = int(start_time * sample_rate)
                end_sample = min(int(end_time * sample_rate), len(audio_data))
                
                if end_sample <= start_sample:
                    continue
                    
                segment_audio = audio_data[start_sample:end_sample]
                
                # Analyze segment
                emotion_result = self.analyze_segment(
                    segment_audio, 
                    sample_rate, 
                    start_time, 
                    end_time
                )
                
                results.append(emotion_result)
            
            logger.info(f"Analyzed {len(results)} segments in {audio_path}")
            return results
        except Exception as e:
            logger.error(f"Error analyzing audio file {audio_path}: {e}")
            return []

    def get_overall_emotion(self, emotion_results: List[EmotionResult]) -> Dict[str, float]:
        """Calculate overall emotion for an audio file from segment emotions.
        
        Args:
            emotion_results: List of emotion results for all segments
            
        Returns:
            Dictionary of overall emotion scores
        """
        if not emotion_results:
            return {emotion: 0.0 for emotion in self.EMOTIONS}
        
        # Get weighted average of emotions based on segment duration
        total_duration = 0.0
        weighted_emotions = {emotion: 0.0 for emotion in self.EMOTIONS}
        
        for result in emotion_results:
            duration = result.end_time - result.start_time
            total_duration += duration
            
            for emotion, score in result.emotions.items():
                weighted_emotions[emotion] += score * duration
        
        # Normalize by total duration
        if total_duration > 0:
            for emotion in weighted_emotions:
                weighted_emotions[emotion] /= total_duration
        
        return weighted_emotions

# Global analyzer instance
_emotion_analyzer = None

def init_emotion_analyzer(model_path: Optional[str] = None, device: Optional[str] = None) -> EmotionAnalyzer:
    """Initialize the global emotion analyzer instance.
    
    Args:
        model_path: Path to pre-trained model file
        device: Device to run inference on
        
    Returns:
        EmotionAnalyzer instance
    """
    global _emotion_analyzer
    if _emotion_analyzer is None:
        _emotion_analyzer = EmotionAnalyzer(model_path, device)
    return _emotion_analyzer

def get_emotion_analyzer() -> EmotionAnalyzer:
    """Get the global emotion analyzer instance.
    
    Returns:
        EmotionAnalyzer instance
        
    Raises:
        RuntimeError: If emotion analyzer is not initialized
    """
    global _emotion_analyzer
    if _emotion_analyzer is None:
        raise RuntimeError("Emotion analyzer not initialized. Call init_emotion_analyzer first.")
    return _emotion_analyzer
