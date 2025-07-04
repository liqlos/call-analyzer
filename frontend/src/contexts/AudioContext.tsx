'use client';

import { createContext, useContext, useRef, useState, ReactNode, useCallback, useEffect } from 'react';

type AudioContextType = {
  isPlaying: boolean;
  currentTime: number;
  duration: number;
  currentTrack: string | null;
  startTime: number;
  play: (src: string, startTime?: number) => void;
  pause: () => void;
  seek: (time: number) => void;
  setCurrentTime: (time: number) => void;
  setDuration: (duration: number) => void;
};

const AudioContext = createContext<AudioContextType | undefined>(undefined);

export function AudioProvider({ children }: { children: ReactNode }) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [currentTrack, setCurrentTrack] = useState<string | null>(null);
  const [startTime, setStartTime] = useState(0);
  const [shouldPlay, setShouldPlay] = useState(false);

  // Initialize audio element
  useEffect(() => {
    const audio = new Audio();
    audioRef.current = audio;

    const handleTimeUpdate = () => {
      if (audioRef.current) {
        setCurrentTime(audioRef.current.currentTime);
      }
    };

    const handleEnded = () => {
      setIsPlaying(false);
      setCurrentTime(0);
      setStartTime(0);
    };

    const handleLoadedMetadata = () => {
      if (audioRef.current) {
        setDuration(audioRef.current.duration);
      }
    };

    audio.addEventListener('timeupdate', handleTimeUpdate);
    audio.addEventListener('ended', handleEnded);
    audio.addEventListener('loadedmetadata', handleLoadedMetadata);

    return () => {
      audio.pause();
      audio.removeEventListener('timeupdate', handleTimeUpdate);
      audio.removeEventListener('ended', handleEnded);
      audio.removeEventListener('loadedmetadata', handleLoadedMetadata);
      audioRef.current = null;
    };
  }, []);

  // Handle play/pause
  useEffect(() => {
    if (!audioRef.current) return;

    if (shouldPlay) {
      audioRef.current.play().catch(error => {
        console.error('Error playing audio:', error);
        setIsPlaying(false);
        setShouldPlay(false);
      });
    } else {
      audioRef.current.pause();
    }
  }, [shouldPlay]);

  const play = useCallback((src: string, startTime: number = 0) => {
    if (!audioRef.current) return;

    // Always set the source first if it's different
    if (audioRef.current.src !== src) {
      audioRef.current.src = src;
    }

    // If it's a new track or different start time, reset the audio
    if (currentTrack !== src || Math.abs(audioRef.current.currentTime - startTime) > 0.5) {
      audioRef.current.pause();
      audioRef.current.currentTime = startTime;
      setCurrentTrack(src);
      setStartTime(startTime);
      setShouldPlay(true);
      setIsPlaying(true);
      
      // Load the new source and set the time
      audioRef.current.load();
      audioRef.current.currentTime = startTime;
      
      // Play after the metadata is loaded
      const onLoadedMetadata = () => {
        if (audioRef.current) {
          audioRef.current.currentTime = startTime;
          audioRef.current.play().catch(error => {
            console.error('Error playing audio:', error);
            setIsPlaying(false);
            setShouldPlay(false);
          });
        }
      };
      
      audioRef.current.addEventListener('loadedmetadata', onLoadedMetadata, { once: true });
      
      return () => {
        if (audioRef.current) {
          audioRef.current.removeEventListener('loadedmetadata', onLoadedMetadata);
        }
      };
    } else if (!isPlaying) {
      // If it's the same track and not playing, just resume
      setShouldPlay(true);
      setIsPlaying(true);
    } else {
      // If it's the same track and playing, pause
      setShouldPlay(false);
      setIsPlaying(false);
    }
  }, [currentTrack, isPlaying]);

  const pause = useCallback(() => {
    setShouldPlay(false);
    setIsPlaying(false);
  }, []);

  const seek = useCallback((time: number) => {
    if (!audioRef.current) return;
    
    const newTime = Math.max(0, Math.min(time, duration || 0));
    audioRef.current.currentTime = newTime;
    setCurrentTime(newTime);
    
    // If we were playing before seeking, continue playing
    if (isPlaying) {
      setShouldPlay(true);
    }
  }, [duration, isPlaying]);

  const value = {
    isPlaying,
    currentTime,
    duration,
    currentTrack,
    startTime,
    play,
    pause,
    seek,
    setCurrentTime,
    setDuration,
  };

  return (
    <AudioContext.Provider value={value}>
      {children}
      <audio ref={audioRef} className="hidden" />
    </AudioContext.Provider>
  );
}

export function useAudio() {
  const context = useContext(AudioContext);
  if (context === undefined) {
    throw new Error('useAudio must be used within an AudioProvider');
  }
  return context;
}
