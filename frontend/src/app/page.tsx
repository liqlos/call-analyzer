'use client';

import React, { useState, useEffect, useCallback, useRef } from 'react';
import { MagnifyingGlassIcon, PlayIcon, PauseIcon, ExclamationCircleIcon } from '@heroicons/react/24/solid';
import { listSpeakers, type Speaker } from '@/lib/api';
import { useAudio } from '@/contexts/AudioContext';
import { toast } from 'react-hot-toast';
import { search, getAudioUrl, getSettings } from '@/lib/api';
import WordCloud from '@/components/WordCloud';

interface SearchResult {
  text: string;
  start_time: number;
  speaker: string; // speaker for matched segment
  speakers: string[]; // all speakers in the call
  file_name: string; // transcription json (legacy)
  audio_file: string;
  score: number;
  emotions?: Record<string, number>; // Emotion probabilities
  dominant_emotion?: string; // The emotion with highest probability
}

// Helper function to get styles based on emotion
const getEmotionStyles = (emotion: string): string => {
  switch (emotion.toLowerCase()) {
    case 'happy':
      return 'bg-yellow-100 text-yellow-800';
    case 'sad':
      return 'bg-blue-100 text-blue-800';
    case 'angry':
      return 'bg-red-100 text-red-800';
    case 'fearful':
      return 'bg-purple-100 text-purple-800';
    case 'surprise':
      return 'bg-pink-100 text-pink-800';
    default: // neutral or any other
      return 'bg-gray-100 text-gray-800';
  }
};

export default function SearchPage() {
  const [query, setQuery] = useState('');
  const [speakers, setSpeakers] = useState<Speaker[]>([]);
  const [selectedSpeaker, setSelectedSpeaker] = useState<string>('');
  const [selectedEmotion, setSelectedEmotion] = useState<string>('');
  const [emotionAnalysisEnabled, setEmotionAnalysisEnabled] = useState<boolean>(true);
  
  // List of available emotions for the dropdown
  const emotions = [
    { value: 'neutral', label: 'Neutral' },
    { value: 'happy', label: 'Happy' },
    { value: 'sad', label: 'Sad' },
    { value: 'angry', label: 'Angry' },
    { value: 'fearful', label: 'Fearful' },
    { value: 'surprise', label: 'Surprise' }
  ];

  // Helper to get display label for a speaker ID (prefers renamed metadata)
  const getSpeakerLabel = (idOrLabel: string): string => {
    const found = speakers.find((s: Speaker) => s.id === idOrLabel);
    if (found) {
      return (typeof found.metadata?.name === 'string' && found.metadata.name) || found.name || 'Unnamed';
    }
    // fallback – it might already be a literal label
    return idOrLabel;
  };
  const [isLoading, setIsLoading] = useState(false);
  const [results, setResults] = useState<SearchResult[]>([]);
  const { isPlaying, play, pause, currentTrack } = useAudio();
  const [currentlyPlayingIndex, setCurrentlyPlayingIndex] = useState<number | null>(null);

  const debounceTimeout = useRef<NodeJS.Timeout | null>(null);

  const performSearch = useCallback(async (searchQuery: string) => {
    if (!searchQuery.trim()) {
      setResults([]);
      return;
    }

    setIsLoading(true);
    try {
      // Always refresh speaker list before performing a search to capture recent renames
      try {
        const latestSpeakers = await listSpeakers();
        setSpeakers(latestSpeakers);
      } catch (err) {
        console.error('Failed to refresh speakers list', err);
      }

      const searchResponse = await search({ 
        q: searchQuery,
        limit: 50,
        speaker: selectedSpeaker || undefined,
        emotion: selectedEmotion || undefined,
      });
      
      if (!searchResponse.success) {
        throw new Error(searchResponse.error || 'Search failed');
      }
      
      setResults(searchResponse.results);
    } catch (error) {
      console.error('Search error:', error);
      const errorMessage = error instanceof Error ? error.message : 'Failed to perform search';
      toast.error(errorMessage);
      setResults([]);
    } finally {
      setIsLoading(false);
    }
  }, [selectedSpeaker]);

  // Load speaker list and settings on mount
  useEffect(() => {
    (async () => {
      try {
        const list = await listSpeakers();
        setSpeakers(list);
        
        // Load emotion analysis setting
        try {
          const settings = await getSettings();
          setEmotionAnalysisEnabled(settings.emotion_analysis_enabled ?? true);
        } catch (err) {
          console.error('Failed to fetch settings', err);
          // Default to enabled if settings can't be loaded
          setEmotionAnalysisEnabled(true);
        }
      } catch (err) {
        console.error('Failed to fetch speakers', err);
      }
    })();
  }, []);

  // Trigger new search when speaker selection changes
  useEffect(() => {
    if (query.trim()) {
      performSearch(query);
    }
  }, [selectedSpeaker, selectedEmotion]);

  // Debounced search
  const debouncedSearch = useCallback((searchQuery: string) => {
    if (debounceTimeout.current) {
      clearTimeout(debounceTimeout.current);
    }
    
    debounceTimeout.current = setTimeout(() => {
      performSearch(searchQuery);
    }, 300);
  }, [performSearch]);

  // Clean up timeout on unmount
  useEffect(() => {
    return () => {
      if (debounceTimeout.current) {
        clearTimeout(debounceTimeout.current);
        debounceTimeout.current = null;
      }
    };
  }, []);

  const handleSearch = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (query.trim()) {
      performSearch(query);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && query.trim()) {
      performSearch(query);
    }
  };

  const handleQueryChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const newQuery = e.target.value;
    setQuery(newQuery);
    if (newQuery.trim()) {
      debouncedSearch(newQuery);
    } else {
      setResults([]);
    }
  };

  const handlePlayPause = (result: SearchResult, index: number) => {
    const audioUrl = getAudioUrl(result.audio_file, result.start_time);
    
    if (currentTrack === audioUrl && isPlaying) {
      pause();
      setCurrentlyPlayingIndex(null);
    } else {
      // Pass the audio URL and the start time in seconds
      play(audioUrl, result.start_time);
      setCurrentlyPlayingIndex(index);
    }
  };

  // Format time in seconds to MM:SS
  const formatTime = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${mins}:${secs.toString().padStart(2, '0')}`;
  };

  return (
    <div className="flex flex-col h-full bg-gray-50">
      <div className="flex-1 p-4 md:p-8 lg:p-10 overflow-auto">
        <div className="max-w-5xl mx-auto">
          <div className="mb-8 text-center">
            <h1 className="text-4xl font-extrabold text-transparent bg-clip-text bg-gradient-to-r from-blue-600 to-indigo-700 mb-2">Audio Transcription Search</h1>
            <p className="text-gray-500">Search through your audio transcriptions with powerful filters</p>
          </div>
          
          <div className="bg-white rounded-xl shadow-xl p-6 mb-10">
            <form onSubmit={handleSearch} className="space-y-6">
              <div className="flex flex-col md:flex-row gap-4 items-start md:items-center">
                <div className="flex-1 min-w-[200px]">
                  <label htmlFor="speaker" className="block text-sm font-medium text-gray-700 mb-1">Speaker</label>
                  <select
                    id="speaker"
                    value={selectedSpeaker}
                    onChange={(e: React.ChangeEvent<HTMLSelectElement>) => setSelectedSpeaker(e.target.value)}
                    className="block w-full py-2.5 px-4 border border-gray-300 bg-white rounded-lg shadow-sm focus:outline-none focus:ring-indigo-500 focus:border-indigo-500 sm:text-sm transition-all duration-200"
                  >
                    <option value="">All speakers</option>
                    {speakers.map((sp: Speaker) => (
                      <option key={sp.id} value={sp.id}>{(typeof sp.metadata?.name === 'string' && sp.metadata.name) || sp.name || 'Unnamed'}</option>
                    ))}
                  </select>
                </div>
                
                {emotionAnalysisEnabled && (
                  <div className="flex-1 min-w-[150px]">
                    <label htmlFor="emotion" className="block text-sm font-medium text-gray-700 mb-1">Emotion</label>
                    <select
                      id="emotion"
                      value={selectedEmotion}
                      onChange={(e: React.ChangeEvent<HTMLSelectElement>) => setSelectedEmotion(e.target.value)}
                      className="block w-full py-2.5 px-4 border border-gray-300 bg-white rounded-lg shadow-sm focus:outline-none focus:ring-indigo-500 focus:border-indigo-500 sm:text-sm transition-all duration-200"
                    >
                      <option value="">All emotions</option>
                      {emotions.map((emotion) => (
                        <option key={emotion.value} value={emotion.value}>{emotion.label}</option>
                      ))}
                    </select>
                  </div>
                )}
              </div>
              
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-4 flex items-center pointer-events-none">
                  <MagnifyingGlassIcon className="h-5 w-5 text-gray-400" aria-hidden="true" />
                </div>
                <input
                  type="text"
                  value={query}
                  onChange={handleQueryChange}
                  onKeyDown={handleKeyDown}
                  className="block w-full pl-12 pr-20 py-4 rounded-lg border-2 border-gray-200 focus:border-indigo-500 focus:ring-indigo-500 text-gray-900 placeholder-gray-500 transition-all duration-200"
                  placeholder="Search for keywords, phrases, or topics..."
                  aria-label="Search transcriptions"
                />
                <div className="absolute inset-y-0 right-0 flex items-center pr-3">
                  <button
                    type="submit"
                    disabled={isLoading || !query.trim()}
                    className={`inline-flex items-center gap-2 px-5 py-2.5 rounded-lg shadow-sm text-white font-medium transition-all duration-200 ${
                      isLoading || !query.trim() 
                        ? 'bg-indigo-300 cursor-not-allowed' 
                        : 'bg-gradient-to-r from-blue-600 to-indigo-700 hover:from-blue-700 hover:to-indigo-800 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500'
                    }`}
                  >
                    {isLoading ? (
                      <>
                        <svg className="animate-spin -ml-1 mr-2 h-4 w-4 text-white" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
                          <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                          <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                        </svg>
                        Searching...
                      </>
                    ) : 'Search'}
                  </button>
                </div>
              </div>
            </form>
          </div>

          {isLoading ? (
            <div className="flex justify-center items-center py-16">
              <div className="flex flex-col items-center animate-fadeIn">
                <div className="animate-spin rounded-full h-16 w-16 border-4 border-indigo-200 border-t-indigo-600 mb-4"></div>
                <p className="text-gray-500 font-medium">Searching through transcriptions...</p>
                <div className="text-xs text-gray-400 mt-2 animate-pulse">Analyzing audio segments...</div>
              </div>
            </div>
          ) : results.length > 0 ? (
            <div className="space-y-6">
              <div className="bg-indigo-50 border border-indigo-100 rounded-lg p-4 flex items-center justify-between">
                <div className="text-sm font-medium text-indigo-800">
                  Found <span className="font-semibold">{results.length}</span> result{results.length !== 1 ? 's' : ''} for &quot;<span className="font-semibold">{query}</span>&quot;
                </div>
                <div className="text-xs text-indigo-600 bg-white rounded-full px-3 py-1 shadow-sm">
                  {selectedSpeaker && speakers.find((s: Speaker) => s.id === selectedSpeaker) ? 
                    <span className="font-medium">Speaker: {getSpeakerLabel(selectedSpeaker)}</span> : null}
                  {selectedSpeaker && selectedEmotion && <span className="mx-1">•</span>}
                  {selectedEmotion && <span className="font-medium">Emotion: {selectedEmotion}</span>}
                </div>
              </div>
              
              <div className="flex flex-col lg:flex-row gap-6">
                <div className="lg:w-2/3 space-y-6">
                  {results.map((result, index) => {
                  const isCurrent = currentlyPlayingIndex === index && isPlaying;
                  return (
                    <div 
                      key={index}
                      className={`bg-white rounded-xl shadow-md overflow-hidden transition-all duration-300 transform ${isCurrent ? 'scale-[1.01] ring-2 ring-indigo-500' : 'hover:shadow-lg hover:translate-y-[-2px]'}`}
                    >
                      <div className="p-6">
                        <div className="flex flex-col">
                          {/* Header with metadata */}
                          <div className="flex justify-between items-center mb-3">
                            <div className="flex items-center space-x-3">
                              <div className="h-9 w-9 bg-gradient-to-br from-indigo-400 to-purple-500 rounded-full flex items-center justify-center text-white text-xs font-bold">
                                {result.speakers[0]?.substring(0, 2).toUpperCase() || 'SP'}
                              </div>
                              <div>
                                <div className="font-medium text-gray-900">{result.speakers.map(getSpeakerLabel).join(', ')}</div>
                                <div className="text-xs text-gray-500 flex items-center">
                                  <span>{formatTime(result.start_time)}</span>
                                  <span className="mx-1">•</span>
                                  <span className="truncate max-w-xs">{(result.audio_file?.split('/')?.pop() || result.audio_file || result.file_name)}</span>
                                </div>
                              </div>
                            </div>
                            <button
                              onClick={() => handlePlayPause(result, index)}
                              className={`flex items-center justify-center h-10 w-10 rounded-full transition-all ${isCurrent ? 'bg-indigo-600 text-white shadow-md' : 'bg-indigo-100 text-indigo-600 hover:bg-indigo-200'}`}
                              aria-label={isCurrent ? 'Pause' : 'Play'}
                            >
                              {isCurrent ? (
                                <PauseIcon className="h-5 w-5" />
                              ) : (
                                <PlayIcon className="h-5 w-5" />
                              )}
                            </button>
                          </div>
                          
                          {/* Transcription text */}
                          <div className="py-2">
                            <p className="text-gray-700 relative z-0 transition-all duration-200 group-hover:text-gray-900">
                              {/* Highlight searched query within text */}
                              {query && result.text ? (
                                <span dangerouslySetInnerHTML={{
                                  __html: result.text.replace(
                                    new RegExp(`(${query.replace(/[-\/\\^$*+?.()|[\]{}]/g, '\\$&')})`, 'gi'),
                                    '<mark class="bg-yellow-200 px-1 rounded transition-all duration-200 hover:bg-yellow-300">$1</mark>'
                                  )
                                }} />
                              ) : (
                                result.text
                              )}
                            </p>
                          </div>
                          
                          {/* Footer with emotions and match score */}
                          <div className="mt-3 pt-3 border-t border-gray-100">
                            <div className="flex flex-wrap justify-between items-center">
                              <div className="flex items-center space-x-2">
                                <span className="px-2.5 py-1 text-xs font-medium bg-green-100 text-green-800 rounded-full">
                                  {Math.round(result.score * 100)}% match
                                </span>
                                {emotionAnalysisEnabled && result.dominant_emotion && (
                                  <span className={`px-2.5 py-1 text-xs font-medium rounded-full ${getEmotionStyles(result.dominant_emotion)}`}>
                                    {result.dominant_emotion}
                                  </span>
                                )}
                              </div>
                              
                              {emotionAnalysisEnabled ? (
                                result.emotions && Object.keys(result.emotions).length > 0 ? (
                                  <div className="flex flex-wrap gap-1">
                                    {Object.entries(result.emotions || {})
                                      .sort((a: [string, unknown], b: [string, unknown]) => Number(b[1]) - Number(a[1]))
                                      .slice(0, 3) // Show only top 3 emotions
                                      .map(([emotion, probability]) => (
                                        <div 
                                          key={emotion} 
                                          className={`text-xs px-2 py-1 rounded-full ${getEmotionStyles(emotion)}`}
                                          title={`${emotion}: ${Math.round(Number(probability) * 100)}%`}
                                        >
                                          {emotion}: {(Number(probability) * 100).toFixed(1)}%
                                        </div>
                                      ))
                                    }
                                  </div>
                                ) : (
                                  <div className="text-xs text-gray-500">
                                    No emotions detected
                                  </div>
                                )
                              ) : (
                                <div className="flex items-center text-xs text-gray-500">
                                  <ExclamationCircleIcon className="h-4 w-4 mr-1" />
                                  Emotion recognition disabled
                                </div>
                              )}
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>
                  );
                })}
                </div>
                <div className="lg:w-1/3 sticky top-4 self-start h-[calc(100vh-240px)]">
                  <WordCloud searchResults={results} minWordLength={4} maxWords={30} />
                </div>
              </div>
            </div>
          ) : query ? (
            <div className="text-center py-12">
              <p className="text-gray-500">No results found for &quot;{query}&quot;</p>
            </div>
          ) : (
            <div className="text-center py-12">
              <p className="text-gray-500">Enter a search term to find matching audio segments</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
