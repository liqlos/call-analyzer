import os
import json
import logging
import tempfile
import numpy as np
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple, Union
from dataclasses import dataclass, field
import torch
import whisper
from pyannote.audio import Pipeline
from pyannote.audio.pipelines.speaker_verification import PretrainedSpeakerEmbedding
from speechbrain.pretrained import EncoderClassifier
from pyannote.core import Annotation, Segment
from tqdm import tqdm
import torchaudio
import torchaudio.functional as F
import time
from datetime import datetime

# Import database models
from models import AppConfig, get_db

# Import speaker manager
from speaker_manager import get_speaker_manager, SpeakerManager

# Import emotion analyzer
from emotion_analyzer import get_emotion_analyzer, init_emotion_analyzer, EmotionAnalyzer, EmotionResult

logger = logging.getLogger(__name__)

@dataclass
class TranscriptionSegment:
    start: float
    end: float
    text: str
    speaker: Optional[str] = None
    speaker_embedding: Optional[np.ndarray] = None

class SpeechToTextProcessor:
    # NOTE: We assume typical phone calls involve at most **two** human speakers.
    # Conference calls are currently out-of-scope. A small delta is allowed (≤3 speakers)
    # to tolerate very short utterances / silence or edge cases.

    def __init__(self, model_name: str = "medium", device: str = None):
        """
        Initialize the speech-to-text processor with Whisper model.
        
        Args:
            model_name: Name of the Whisper model (tiny, base, small, medium, large)
            device: Device to run the model on (cuda or cpu)
        """
        self.model_name = model_name  # Store model_name as instance variable
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        logger.info(f"Loading Whisper model '{model_name}' on {self.device}")
        
        # Load Whisper model
        self.model = whisper.load_model(model_name, device=self.device)
        
        # Initialize speaker diarization (only if HUGGINGFACE_TOKEN is provided)
        huggingface_token = os.environ.get("HUGGINGFACE_TOKEN")
        self.diarization_enabled = bool(huggingface_token)
        
        # Convert device string to torch.device
        if isinstance(self.device, str):
            self.device = torch.device(self.device)
        
        # Try to initialize diarization pipeline if token provided
        if self.diarization_enabled:
            try:
                self.diarization_pipeline = Pipeline.from_pretrained(
                    "pyannote/speaker-diarization@2.1",
                    use_auth_token=huggingface_token
                ).to(self.device)
                logger.info("Speaker diarization enabled")
            except Exception as e:
                logger.warning(f"Failed to initialize speaker diarization: {e}")
                self.diarization_enabled = False
                self.diarization_pipeline = None
        else:
            self.diarization_pipeline = None
            logger.warning("Speaker diarization token not set – diarization disabled (will still extract embeddings)")

        # Initialize speaker embedding model (independent of diarization)
        # Load speaker embedding model – try pyannote wrapper first, then SpeechBrain directly
        self.embedding_model = None
        try:
            self.embedding_model = PretrainedSpeakerEmbedding(
                "pyannote/embedding",
                device=torch.device(self.device),
                use_auth_token=huggingface_token
            )
            self._embedding_api = "pyannote"
            logger.info("Pyannote 'embedding' speaker model loaded")
        except Exception as e:
            logger.warning(f"Pyannote PretrainedSpeakerEmbedding failed: {e}. Falling back to SpeechBrain EncoderClassifier")
            try:
                self.embedding_model = EncoderClassifier.from_hparams(
                    source="speechbrain/spkrec-ecapa-voxceleb",
                    run_opts={"device": str(self.device)}
                )
                self._embedding_api = "speechbrain"
                logger.info("SpeechBrain EncoderClassifier loaded")
            except Exception as e2:
                logger.error(f"Failed to load SpeechBrain EncoderClassifier: {e2}")

        logger.info("Speech processing models loaded successfully")
    
    def transcribe_audio(
        self, 
        audio_path: str, 
        language: str = "ru",
        initial_prompt: str = None,
        diarize: bool = True,
        match_speakers: bool = True,
        min_speaker_similarity: float = 0.6,
        min_segment_duration: float = 0.5,
        min_speakers: int = 2,
        max_speakers: int = 2,
        analyze_emotions: Optional[bool] = None
    ) -> Tuple[List[Dict], Dict]:
        """
        Transcribe audio file and perform speaker diarization if requested.
        
        Args:
            audio_path: Path to the audio file
            language: Language code (e.g., 'ru' for Russian)
            initial_prompt: Optional initial prompt for the model
            diarize: Whether to perform speaker diarization
            match_speakers: Whether to match speakers against the global registry
            min_speaker_similarity: Minimum similarity score (0-1) for speaker matching
            min_segment_duration: Minimum duration in seconds for a segment to be considered
            min_speakers: Minimum number of speakers to detect
            max_speakers: Maximum number of speakers to detect
            
        Returns:
            Tuple of (segments, metadata)
        """
        logger.info(f"Transcribing audio: {audio_path}")
        
        # Transcribe audio with Whisper
        result = self.model.transcribe(
            audio_path,
            language=language,
            initial_prompt=initial_prompt,
            verbose=False
        )
        
        segments = result.get("segments", [])
        
        # Filter out very short segments
        if min_segment_duration > 0:
            segments = [s for s in segments if s['end'] - s['start'] >= min_segment_duration]
            
        # Initialize emotion data placeholders
        for segment in segments:
            segment["emotions"] = {}
            segment["dominant_emotion"] = "neutral"
        
        if diarize and segments and self.diarization_enabled:
            logger.info("Performing speaker diarization")
            diarization = self.diarization_pipeline(audio_path)
            segments = self._align_speakers(
                segments,
                diarization,
                audio_path,
                match_speakers=match_speakers,
                min_similarity=min_speaker_similarity,
                min_speakers=min_speakers,
                max_speakers=max_speakers
            )
            
            # Post-processing: ensure speaker count within allowed delta (<= max_speakers + 1)
            try:
                unique_cnt = self._count_unique_speakers(segments)
                target_max = max_speakers + 1  # allow delta +1
                if unique_cnt > target_max:
                    # Tighten similarity gradually and merge clusters locally
                    local_thr = min_speaker_similarity
                    attempts = 0
                    while unique_cnt > target_max and local_thr < 0.9 and attempts < 8:
                        local_thr = round(local_thr + 0.05, 2)
                        segments = self._recluster_locally(segments, local_thr)
                        unique_cnt = self._count_unique_speakers(segments)
                        attempts += 1
                    logger.info("Local reclustering finished with %d speakers (thr %.2f attempts %d)", unique_cnt, local_thr, attempts)
            except Exception as e:
                logger.debug("Local reclustering error: %s", e)
        else:
            # Fallback: still compute embeddings per segment for global speaker clustering
            # Always compute embeddings if embedding model is available
            if self.embedding_model is not None:
                try:
                    waveform, sample_rate = torchaudio.load(audio_path)
                except Exception as e:
                    logger.error(f"Failed to load audio for embedding extraction: {e}")
                    return segments, {"language": language, "model": self.model_name}

                # Get speaker manager once
                try:
                    speaker_manager = get_speaker_manager()
                except Exception as e:
                    logger.warning(f"Failed to get speaker manager: {e}")
                    speaker_manager = None

                for seg in segments:
                    start_sample = int(seg["start"] * sample_rate)
                    end_sample = min(int(seg["end"] * sample_rate), waveform.shape[1])
                    
                    if end_sample <= start_sample:
                        continue
                    segment_audio = waveform[:, start_sample:end_sample]
                    embedding = self._extract_speaker_embedding(segment_audio, sample_rate)
                    if embedding is None:
                        continue
                    seg["speaker_embedding"] = embedding.tolist()
                    if match_speakers and speaker_manager is not None:
                        speaker_id, _ = speaker_manager.add_or_identify_speaker(
                            embedding,
                            threshold=min_speaker_similarity,
                            min_speaker_count=min_speakers
                        )
                        seg["speaker"] = speaker_id
        
        # Get app config to check if emotion analysis is enabled
        if analyze_emotions is None:
            db = next(get_db())
            app_config = AppConfig.get_or_create(db)
            analyze_emotions = app_config.emotion_analysis_enabled if app_config.emotion_analysis_enabled is not None else True
        
        # Perform emotion analysis if requested
        if analyze_emotions:
            try:
                # Try to get or initialize emotion analyzer
                try:
                    emotion_analyzer = get_emotion_analyzer()
                except RuntimeError:
                    # Initialize if not done yet
                    emotion_analyzer = init_emotion_analyzer(device=self.device)
                
                # Analyze emotions in segments
                emotion_results = emotion_analyzer.analyze_audio_file(audio_path, segments)
                
                # Add emotion data to segments
                for i, emotion_result in enumerate(emotion_results):
                    if i < len(segments):
                        segments[i]["emotions"] = emotion_result.emotions
                        segments[i]["dominant_emotion"] = emotion_result.dominant_emotion
                
                # Calculate overall emotions
                overall_emotions = emotion_analyzer.get_overall_emotion(emotion_results)
                
                # Add overall emotions to metadata
                return segments, {
                    "language": language, 
                    "model": self.model_name,
                    "overall_emotions": overall_emotions
                }
            except Exception as e:
                logger.error(f"Error during emotion analysis: {e}")
            
        return segments, {"language": language, "model": self.model_name}
    
    def _extract_speaker_embedding(self, waveform: torch.Tensor, sample_rate: int) -> Optional[np.ndarray]:
        """
        Extract speaker embedding from audio waveform.
        
        Args:
            waveform: Audio waveform tensor
            sample_rate: Sample rate of the audio
            
        Returns:
            Speaker embedding as numpy array, or None if extraction fails
        """
        if not hasattr(self, 'embedding_model') or self.embedding_model is None:
            return None
            
        try:
            # Resample to 16kHz if needed
            if sample_rate != 16000:
                waveform = F.resample(waveform, sample_rate, 16000)
                
            # Convert to mono if needed
            if len(waveform.shape) > 1 and waveform.shape[0] > 1:
                waveform = torch.mean(waveform, dim=0, keepdim=True)
                
            # Extract embedding
            # Try up to three different input shapes: (B, T), (T,), (1, T)
            candidates = []
            errors = []
            with torch.no_grad():
                # PretrainedSpeakerEmbedding expects a 2D Tensor (channels, samples) at 16 kHz
                # Prefer encode_batch if available (safer return signature)
                # Build a single-batch waveform tensor (B=1, T)
                wbatch = waveform.squeeze().unsqueeze(0)
                if self._embedding_api == "speechbrain":
                    # SpeechBrain expects shape (B, T) or (B, T, C) at 16 kHz
                    try:
                        emb = self.embedding_model.encode_batch(wbatch)
                        candidates.append(emb)
                    except Exception as e:
                        errors.append(f"speechbrain encode_batch failed: {e}")
                # Continue with generic attempts below
                # Prefer calling the model with (wavs, wav_lens) if supported
            
                if self._embedding_api == "pyannote":
                    # Pyannote wrapper expects just (wavs)
                    # Pyannote expects shape (B, C, T)
                    try:
                        candidates.append(self.embedding_model(wbatch.unsqueeze(1)))  # (B,1,T)
                    except Exception as e:
                        errors.append(f"pyannote model(B,1,T): {e}")
                    # fallback original 2D just in case
                    try:
                        candidates.append(self.embedding_model(wbatch))
                    except Exception as e:
                        errors.append(f"pyannote model(2D): {e}")
                else:
                    wav_lens = torch.ones(wbatch.size(0), device=wbatch.device)
                    try:
                        candidates.append(self.embedding_model.encode_batch(wbatch))
                    except Exception as e:
                        errors.append(f"speechbrain encode_batch(2D): {e}")
                    try:
                        wbatch3 = wbatch.unsqueeze(-1)
                        candidates.append(self.embedding_model.encode_batch(wbatch3))
                    except Exception as e:
                        errors.append(f"speechbrain encode_batch(3D): {e}")

                try:
                    candidates.append(self.embedding_model(wbatch))
                except Exception as e:
                    errors.append(f"model(wbatch): {e}")
                # 3) direct call with squeezed tensor
                try:
                    squeezed_ch_first = waveform if waveform.dim()==2 else waveform.unsqueeze(0)
                    # ensure (C, T)
                    candidates.append(self.embedding_model.encode_batch(squeezed_ch_first))
                except Exception as e:
                    errors.append(f"encode_batch(ch_first): {e}")
                embedding_out = None
                for cand in candidates:
                    if cand is not None:
                        embedding_out = cand
                        break
                if embedding_out is None:
                    raise RuntimeError("All embedding extraction attempts failed: " + "; ".join(errors))

                # Finalize embedding tensor/array
                if isinstance(embedding_out, tuple):
                    embedding = embedding_out[0]
                else:
                    embedding = embedding_out

                # Convert to 1-D numpy array
                if isinstance(embedding, torch.Tensor):
                    embedding = embedding.squeeze().cpu().numpy()
                else:
                    embedding = np.asarray(embedding).squeeze()

                norm = np.linalg.norm(embedding)
                if norm == 0:
                    return None
                embedding = embedding / norm
                return embedding.astype(np.float32)
        except Exception as e:
            logger.error(f"Error extracting speaker embedding: {e}")
            return None
            
    def _align_speakers(
         self, 
         segments: List[Dict], 
         diarization: Annotation,
         audio_path: str,
         match_speakers: bool = True,
         min_similarity: float = 0.6,
         min_speakers: int = 2,
         max_speakers: int = 2
     ) -> List[Dict]:
        """
        Align speaker diarization with transcription segments and optionally match with global speakers.
        
        Args:
            segments: List of transcription segments
            diarization: Speaker diarization result
            audio_path: Path to the audio file
            match_speakers: Whether to match speakers against the global registry
            min_similarity: Minimum similarity score (0-1) for speaker matching
            min_speakers: Minimum number of speakers to detect
            max_speakers: Maximum number of speakers to detect
            
        Returns:
            List of segments with speaker information
        """
        if not self.diarization_enabled:
            return segments
            
        # Load the audio file for embedding extraction
        try:
            waveform, sample_rate = torchaudio.load(audio_path)
        except Exception as e:
            logger.error(f"Failed to load audio file for speaker embedding: {e}")
            return segments
            
        # Convert segments to TranscriptionSegment objects with speaker info
        transcript_segments = []
        for seg in segments:
            segment = TranscriptionSegment(
                start=seg["start"],
                end=seg["end"],
                text=seg["text"].strip()
            )
            
            # Extract audio for this segment
            start_sample = int(seg["start"] * sample_rate)
            end_sample = min(int(seg["end"] * sample_rate), waveform.shape[1])
            
            if end_sample > start_sample:
                segment_audio = waveform[:, start_sample:end_sample]
                segment.speaker_embedding = self._extract_speaker_embedding(segment_audio, sample_rate)
            
            transcript_segments.append(segment)
        
        # Get speaker manager if needed
        speaker_manager = None
        if match_speakers and self.diarization_enabled:
            try:
                speaker_manager = get_speaker_manager()
            except Exception as e:
                logger.warning(f"Failed to get speaker manager: {e}")
        
        # Process each segment
        for segment in transcript_segments:
            if segment.speaker_embedding is None:
                continue
                
            # Try to match with global speakers if enabled
            if speaker_manager is not None:
                speaker_id, is_new = speaker_manager.add_or_identify_speaker(
                     segment.speaker_embedding,
                     threshold=min_similarity,
                     min_speaker_count=min_speakers,
                     max_speakers=max_speakers
                 )
                segment.speaker = speaker_id
                
                if is_new:
                    logger.info(f"Created new speaker: {speaker_id}")
                else:
                    logger.debug(f"Matched with existing speaker: {speaker_id}")
            else:
                # If no speaker manager, just use the diarization speaker ID
                speaker_segments = []
                for item in diarization.itertracks(yield_label=True):
                    # Depending on pyannote version, itertracks may return 2 or 3 values
                    if len(item) == 3:
                        turn, _, speaker = item
                    else:
                        turn, speaker = item
                    if turn.start > segment.end:
                        break
                    if turn.end < segment.start:
                        continue
                    overlap_start = max(turn.start, segment.start)
                    overlap_end = min(turn.end, segment.end)
                    if overlap_end > overlap_start:
                        speaker_segments.append((overlap_start, overlap_end, speaker))
                
                # Assign the most common speaker
                if speaker_segments:
                    speaker_times = {}
                    for start, end, speaker in speaker_segments:
                        duration = end - start
                        speaker_times[speaker] = speaker_times.get(speaker, 0) + duration
                    
                    if speaker_times:
                        segment.speaker = max(speaker_times.items(), key=lambda x: x[1])[0]
        
        # Convert back to dictionary format
        result = []
        for seg in transcript_segments:
            result_seg = {
                "start": seg.start,
                "end": seg.end,
                "text": seg.text,
                "speaker": seg.speaker,
                "speaker_embedding": seg.speaker_embedding.tolist() if seg.speaker_embedding is not None else None
            }
            result.append(result_seg)
        
        return result

    # ------------------------------------------------------------------
    # Local clustering helper (fast, avoids re-running full diarization)
    # ------------------------------------------------------------------
    def _recluster_locally(self, segments: List[Dict], threshold: float) -> List[Dict]:
        """Merge speaker embeddings greedily until similarity ≥ threshold.
        Returns a **new** list with updated 'speaker' labels (spk0, spk1, …).
        """
        clusters: List[Dict[str, Any]] = []  # each has 'centroid' (np.ndarray) & 'id'
        for seg in segments:
            emb = seg.get("speaker_embedding")
            if emb is None:
                # Keep existing speaker label if no embedding
                continue
            embedding = np.asarray(emb, dtype=np.float32)
            assigned = False
            for cl in clusters:
                sim = float(np.dot(cl["centroid"], embedding))
                if sim >= threshold:
                    seg["speaker"] = cl["id"]
                    # update centroid (running average)
                    cl["centroid"] = (cl["centroid"] + embedding) / 2.0
                    assigned = True
                    break
            if not assigned:
                new_id = f"spk{len(clusters)}"
                clusters.append({"id": new_id, "centroid": embedding})
                seg["speaker"] = new_id
        return segments

    def _count_unique_speakers(self, segments: List[Dict]) -> int:
        return len({s.get("speaker") for s in segments if s.get("speaker") is not None})


def save_transcription(transcription: Dict, output_path: str) -> None:
    """
    Save transcription to a JSON file.
    
    Args:
        transcription: Transcription dictionary
        output_path: Path to save the transcription
    """
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(transcription, f, ensure_ascii=False, indent=2)

def load_transcription(input_path: str) -> Dict:
    """
    Load transcription from a JSON file.
    
    Args:
        input_path: Path to the transcription file
        
    Returns:
        Transcription dictionary
    """
    with open(input_path, 'r', encoding='utf-8') as f:
        return json.load(f)
