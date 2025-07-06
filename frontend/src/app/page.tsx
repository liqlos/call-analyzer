'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { MagnifyingGlassIcon, PlayIcon, PauseIcon } from '@heroicons/react/24/solid';
import { listSpeakers, type Speaker } from '@/lib/api';
import { useAudio } from '@/contexts/AudioContext';
import { toast } from 'react-hot-toast';
import { search, getAudioUrl } from '@/lib/api';

interface SearchResult {
  text: string;
  start_time: number;
  speaker: string; // speaker for matched segment
  speakers: string[]; // all speakers in the call
  file_name: string; // transcription json (legacy)
  audio_file: string;
  score: number;
}

export default function SearchPage() {
  const [query, setQuery] = useState('');
  const [speakers, setSpeakers] = useState<Speaker[]>([]);
  const [selectedSpeaker, setSelectedSpeaker] = useState<string>('');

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

  // Load speaker list on mount
  useEffect(() => {
    (async () => {
      try {
        const list = await listSpeakers();
        setSpeakers(list);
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
  }, [selectedSpeaker]);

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

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    if (query.trim()) {
      performSearch(query);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && query.trim()) {
      performSearch(query);
    }
  };

  const handleQueryChange = (newQuery: string) => {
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
    <div className="flex flex-col h-full">
      <div className="flex-1 p-4 md:p-8 overflow-auto">
        <div className="max-w-4xl mx-auto">
          <h1 className="text-3xl font-bold text-gray-900 mb-8">Search Audio Transcriptions</h1>
          
          <form onSubmit={handleSearch} className="mb-8">
            <div className="mb-4 flex gap-4 items-center">
              <label htmlFor="speaker" className="text-sm font-medium text-gray-700">Speaker:</label>
              <select
                id="speaker"
                value={selectedSpeaker}
                onChange={(e) => setSelectedSpeaker(e.target.value)}
                className="block w-60 py-2 px-3 border border-gray-300 bg-white rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500 sm:text-sm">
                <option value="">All speakers</option>
                {speakers.map((sp) => (
                  <option key={sp.id} value={sp.id}>{(typeof sp.metadata?.name === 'string' && sp.metadata.name) || sp.name || 'Unnamed'}</option>
                ))}
              </select>
            </div>
            <div className="relative rounded-md shadow-sm">
              <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
                <MagnifyingGlassIcon className="h-5 w-5 text-gray-400" aria-hidden="true" />
              </div>
              <input
                type="text"
                value={query}
                onChange={(e) => handleQueryChange(e.target.value)}
                onKeyDown={handleKeyDown}
                className="focus:ring-blue-500 focus:border-blue-500 block w-full pl-10 pr-12 py-4 sm:text-sm border-gray-300 rounded-md border"
                placeholder="Search in transcriptions..."
                aria-label="Search transcriptions"
              />
              <div className="absolute inset-y-0 right-0 flex items-center pr-3">
                <button
                  type="submit"
                  disabled={isLoading || !query.trim()}
                  className={`inline-flex items-center px-4 py-2 border border-transparent text-sm font-medium rounded-md shadow-sm text-white ${
                    isLoading || !query.trim() 
                      ? 'bg-blue-400 cursor-not-allowed' 
                      : 'bg-blue-600 hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500'
                  }`}
                >
                  {isLoading ? 'Searching...' : 'Search'}
                </button>
              </div>
            </div>
          </form>

          {isLoading ? (
            <div className="flex justify-center items-center py-12">
              <div className="animate-spin rounded-full h-12 w-12 border-t-2 border-b-2 border-blue-500"></div>
            </div>
          ) : results.length > 0 ? (
            <div className="space-y-4">
              <div className="text-sm text-gray-500">
                Found {results.length} result{results.length !== 1 ? 's' : ''} for &quot;{query}&quot;
              </div>
              <div className="bg-white shadow overflow-hidden sm:rounded-md">
                <ul className="divide-y divide-gray-200">
                  {results.map((result, index) => {
                    const isCurrent = currentlyPlayingIndex === index && isPlaying;
                    return (
                      <li key={index} className="mb-4">
                        <div 
                          className={`p-4 rounded-lg transition-colors ${
                            isCurrent
                              ? 'bg-blue-50 border-l-4 border-blue-500' 
                              : 'bg-white shadow'
                          }`}
                        >
                          <div className="flex justify-between items-start">
                            <div className="flex-1">
                              <div className="flex items-center text-sm text-gray-500 mb-1">
                                <span className="font-medium text-blue-600">{result.speakers.map(getSpeakerLabel).join(', ')}</span>
                                <span className="mx-2">•</span>
                                <span className="truncate max-w-xs">{(result.audio_file?.split('/')?.pop() || result.audio_file || result.file_name)}</span>
                                <span className="mx-2">•</span>
                                <span>{formatTime(result.start_time)}</span>
                              </div>
                              <p className="text-sm text-gray-700 mt-2">
                                {result.text}
                              </p>
                              <div className="mt-2 flex justify-between items-center">
                                <span className="px-2 py-1 text-xs font-medium bg-green-100 text-green-800 rounded-full">
                                  {Math.round(result.score * 100)}% match
                                </span>
                                <button
                                  onClick={() => handlePlayPause(result, index)}
                                  className={`p-2 rounded-full ${
                                    isCurrent
                                      ? 'bg-blue-600 text-white hover:bg-blue-700'
                                      : 'bg-blue-100 text-blue-600 hover:bg-blue-200'
                                  } transition-colors`}
                                  aria-label={isCurrent ? 'Pause' : 'Play'}
                                >
                                  {isCurrent ? (
                                    <PauseIcon className="h-5 w-5" />
                                  ) : (
                                    <PlayIcon className="h-5 w-5" />
                                  )}
                                </button>
                              </div>
                            </div>
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ul>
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
