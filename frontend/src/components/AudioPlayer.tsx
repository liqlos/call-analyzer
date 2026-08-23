'use client';

import { useAudio } from '@/contexts/AudioContext';
import { PlayIcon, PauseIcon } from '@heroicons/react/24/solid';
import { useEffect, useRef, useState } from 'react';

const formatTime = (seconds: number): string => {
  if (isNaN(seconds)) return '0:00';
  const minutes = Math.floor(seconds / 60);
  const remainingSeconds = Math.floor(seconds % 60);
  return `${minutes}:${remainingSeconds.toString().padStart(2, '0')}`;
};

export default function AudioPlayer() {
  const {
    isPlaying,
    currentTime,
    duration,
    currentTrack,
    play,
    pause,
    seek,
  } = useAudio();
  
  const [isSeeking, setIsSeeking] = useState(false);
  const [seekValue, setSeekValue] = useState(0);
  const progressBarRef = useRef<HTMLDivElement>(null);

  // Update seek value when currentTime changes (unless user is dragging)
  useEffect(() => {
    if (!isSeeking) {
      setSeekValue(currentTime);
    }
  }, [currentTime, isSeeking]);

  const handlePlayPause = () => {
    if (isPlaying) {
      pause();
    } else if (currentTrack) {
      // Resume from the current position, not from the beginning
      play(currentTrack, currentTime);
    }
  };

  const handleSeekStart = () => {
    setIsSeeking(true);
  };

  const handleSeekChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const newTime = parseFloat(e.target.value);
    setSeekValue(newTime);
  };

  const handleSeekEnd = () => {
    seek(seekValue);
    setIsSeeking(false);
  };

  const calculateProgress = () => {
    if (duration === 0) return 0;
    return (seekValue / duration) * 100;
  };

  if (!currentTrack) {
    return null;
  }

  return (
    <div className="fixed bottom-0 left-0 right-0 bg-white border-t border-gray-200 shadow-lg">
      <div className="max-w-7xl mx-auto px-4 py-3 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between">
          <div className="flex items-center space-x-4 w-full">
            <button
              onClick={handlePlayPause}
              className="p-2 rounded-full bg-blue-600 text-white hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500"
              aria-label={isPlaying ? 'Pause' : 'Play'}
            >
              {isPlaying ? (
                <PauseIcon className="h-6 w-6" />
              ) : (
                <PlayIcon className="h-6 w-6" />
              )}
            </button>

            <div className="flex-1">
              <div className="flex items-center space-x-2">
                <span className="text-xs text-gray-500 w-10">
                  {formatTime(seekValue)}
                </span>
                <div className="flex-1 relative h-2 bg-gray-200 rounded-full overflow-hidden">
                  <div
                    ref={progressBarRef}
                    className="absolute top-0 left-0 h-full bg-blue-600"
                    style={{ width: `${calculateProgress()}%` }}
                  />
                  <input
                    type="range"
                    min="0"
                    max={duration || 100}
                    value={seekValue}
                    onChange={handleSeekChange}
                    onMouseDown={handleSeekStart}
                    onMouseUp={handleSeekEnd}
                    onTouchStart={handleSeekStart}
                    onTouchEnd={handleSeekEnd}
                    className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
                    aria-label="Seek audio"
                  />
                </div>
                <span className="text-xs text-gray-500 w-10">
                  {formatTime(duration)}
                </span>
              </div>
            </div>

            <div className="ml-4 flex-shrink-0">
              <div className="text-xs text-gray-500 truncate max-w-xs">
                {currentTrack.split('/').pop()}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
