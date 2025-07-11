/* eslint-disable @typescript-eslint/no-explicit-any */

interface SearchParams {
  q: string;
  limit?: number;
  speaker?: string;  // optional speaker filter
  emotion?: string;  // optional emotion filter
  [key: string]: string | number | boolean | undefined;
}

interface SearchResult {
  id: string;
  text: string;
  start_time: number;
  end_time: number;
  speaker: string;           // speaker for matched segment
  speakers: string[];        // all speakers in the call
  file_name: string;      // transcription json (legacy)
  audio_file: string;     // original audio file path or name
  score: number;
  emotions?: Record<string, number>;  // Emotion probabilities (e.g. {"happy": 0.7, "neutral": 0.2})
  dominant_emotion?: string;  // The emotion with the highest probability
}

interface SearchResponse {
  success: boolean;
  results: SearchResult[];
  query: string;
  total_results: number;
  error?: string;
}

interface UploadResponse {
  task_id?: string;
  success: boolean;
  processed_files: Array<{
    filename: string;
    savedPath: string;
    status: 'success' | 'error';
    error?: string;
  }>;
  message: string;
  error?: string;
}

interface RebuildIndexResponse {
  success: boolean;
  message: string;
  segment_count?: number;
  error?: string;
}

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// Speaker management API
export interface Speaker {
  id: string;
  name: string;
  created_at?: number;
  updated_at?: number;
  metadata?: {
    name?: string;
    [key: string]: unknown;
  };
}

export async function listSpeakers(): Promise<Speaker[]> {
  const res = await fetch(`${API_BASE_URL}/api/audio/speakers`, { cache: 'no-store' });
  if (!res.ok) throw new Error('Failed to fetch speakers');
  const data = await res.json();
  return data?.speakers ?? [];
}

export async function updateSpeakerName(id: string, name: string): Promise<Speaker> {
  const res = await fetch(`${API_BASE_URL}/api/audio/speakers/${id}`, {
    cache: 'no-store',
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) throw new Error('Failed to update speaker');
  const data = await res.json();
  return data.speaker;
}

export async function search(params: SearchParams): Promise<SearchResponse> {
  try {
    const searchParams = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined) {
        searchParams.append(key, String(value));
      }
    });

    const url = `${API_BASE_URL}/api/search?${searchParams}`;
    console.log('Making search request to:', url);
    
    const response = await fetch(url, {
      cache: 'no-store',
      headers: {
        'Content-Type': 'application/json',
      },
    });
    
    if (!response.ok) {
      const errorText = await response.text();
      console.error('Search API error:', {
        status: response.status,
        statusText: response.statusText,
        errorText,
        url,
      });
      
      if (response.status === 404) {
        return {
          success: false,
          results: [],
          query: params.q || '',
          total_results: 0,
          error: 'Search endpoint not found. The backend service might not be running or the endpoint is incorrect.',
        };
      }
      
      throw new Error(`Search failed (${response.status}): ${response.statusText}`);
    }

    const results = await response.json();
    return {
      success: true,
      results: results || [],
      query: params.q || '',
      total_results: results?.length || 0,
    };
  } catch (error) {
    console.error('Search API request failed:', error);
    return {
      success: false,
      results: [],
      query: params.q || '',
      total_results: 0,
      error: error instanceof Error ? error.message : 'Failed to perform search. Please check your connection and try again.',
    };
  }
}

export async function uploadFiles(files: File[]): Promise<UploadResponse> {
  try {
    const formData = new FormData();
    files.forEach(file => {
      formData.append('files', file);
    });

    const response = await fetch(`${API_BASE_URL}/api/audio/upload/batch`, {
      method: 'POST',
      body: formData,
    });

    if (!response.ok) {
      throw new Error(`Upload failed: ${response.statusText}`);
    }

    const data: any = await response.json();
    if (data) {
      if (typeof data.success === 'undefined') {
        data.success = true;
      }
      if (!data.processed_files || (Array.isArray(data.processed_files) && data.processed_files.length === 0)) {
        if (Array.isArray(data.files) && data.files.length > 0) {
          // Convert backend old key
          data.processed_files = data.files;
          delete data.files;
        } else {
          // Synthesise success entries for each uploaded file
          data.processed_files = files.map(f => ({
            filename: f.name,
            savedPath: '',
            status: 'success' as const,
          }));
        }
      }
    }
    // Ensure success flag
    return {
      ...data,
      success: true,
    } as UploadResponse;
  } catch (error) {
    console.error('Upload API error:', error);
    return {
      success: false,
      processed_files: files.map(file => ({
        filename: file.name,
        savedPath: '',
        status: 'error' as const,
        error: 'Failed to upload file',
      })),
      message: 'Failed to upload files',
      error: error instanceof Error ? error.message : 'Upload failed',
    };
  }
}

export async function getTaskStatus(taskId: string) {
  try {
    const response = await fetch(`${API_BASE_URL}/api/audio/tasks/${taskId}`);
    if (!response.ok) throw new Error(`Task status error: ${response.statusText}`);
    return await response.json();
  } catch (err) {
    console.error('Task status API error:', err);
    return null;
  }
}

export async function rebuildIndex(reanalyzeEmotions: boolean = true): Promise<RebuildIndexResponse> {
  try {
    // Build URL with query parameters
    const url = new URL(`${API_BASE_URL}/api/rebuild-index`);
    url.searchParams.append('reanalyze_emotions', reanalyzeEmotions.toString());
    
    const response = await fetch(url.toString(), {
      method: 'POST',
    });

    if (!response.ok) {
      throw new Error(`Rebuild index failed: ${response.statusText}`);
    }

    const data: any = await response.json();
    if (data && typeof data.success === 'undefined') {
      data.success = true;
    }
    return {
      ...data,
      success: true,
    } as RebuildIndexResponse;
  } catch (error) {
    console.error('Rebuild index API error:', error);
    return {
      success: false,
      message: 'Failed to rebuild index',
      error: error instanceof Error ? error.message : 'Rebuild index failed',
    };
  }
}

// ------------------------------
// Speaker utilities
// ------------------------------
export async function indexStatus(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/status`);
    if (!res.ok) throw new Error('Status fetch failed');
    const data: any = await res.json();
    return !(data?.is_processing); // ready when not rebuilding
  } catch (e) {
    console.error('indexStatus error', e);
    return false;
  }
}

export interface TaskFile {
  filename: string;
  status: string;
  progress: number;
  error?: string;
  result?: any;
}

export interface Task {
  id: string;
  status: string;
  language: string;
  progress: { current: number; total: number; percent: number };
  files: TaskFile[];
  created_at: number;
  updated_at: number;
  error?: string;
}

export async function listTasks(limit = 50, offset = 0): Promise<Task[]> {
  const url = `${API_BASE_URL}/api/audio/tasks?limit=${limit}&offset=${offset}`;
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Failed to list tasks: ${res.statusText}`);
  const data = await res.json();
  const tasksRaw = data?.tasks ?? [];
  // Normalize backend field names so the frontend can rely on `id`
  const tasks: Task[] = tasksRaw.map((t: any) => ({
    ...t,
    id: t.id ?? t.task_id ?? t.taskId ?? t.taskID, // fallbacks for various backend keys
  }));
  return tasks;
}

export async function resumeTasks(): Promise<{ success: boolean; resumed: number }> {
  const res = await fetch(`${API_BASE_URL}/api/audio/tasks/resume`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to resume tasks');
  return await res.json();
}

// Start background global speaker recompute task
export async function startRecomputeSpeakers(): Promise<{ status: string }> {
  const res = await fetch(`${API_BASE_URL}/api/audio/speakers/recompute`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to start speaker recompute');
  return await res.json();
}

// Poll background speaker recompute status
export interface SpeakerRecomputeStatus {
  status: 'idle' | 'running' | 'completed' | 'failed';
  processed?: number;
  percentage?: number;
  current_file?: string;
  error?: string;
}

export async function getSpeakerRecomputeStatus(): Promise<SpeakerRecomputeStatus> {
  const res = await fetch(`${API_BASE_URL}/api/audio/speakers/recompute/status`, { cache: 'no-store' });
  if (!res.ok) throw new Error('Failed to fetch recompute status');
  return await res.json();
}

// Backwards compatibility alias
export const recomputeSpeakers = startRecomputeSpeakers;

export async function getRebuildStatus() {
  try {
    const response = await fetch(`${API_BASE_URL}/api/status`);
    if (!response.ok) throw new Error(`Rebuild status error: ${response.statusText}`);
    return await response.json();
  } catch (err) {
    console.error('Rebuild status API error:', err);
    return null;
  }
}

// ------------------------------
// Settings API
// ------------------------------
export interface AppSettings {
  huggingface_token: string | null;
  whisper_model: string | null;
  language: string | null;
  speaker_similarity: number | null;
  min_speakers: number | null;
  max_speakers: number | null;
  speaker_merge_min_sim: number | null;
  emotion_analysis_enabled: boolean;
  allow_model_change: boolean;
  allow_similarity_change: boolean;
}

export interface UpdateSettingsPayload {
  huggingface_token?: string | null;
  whisper_model?: string | null;
  language?: string | null;
  speaker_similarity?: number | null;
  min_speakers?: number | null;
  max_speakers?: number | null;
  speaker_merge_min_sim?: number | null;
  emotion_analysis_enabled?: boolean;
}

export async function getSettings(): Promise<AppSettings> {
  const res = await fetch(`${API_BASE_URL}/api/config/`);
  if (!res.ok) {
    throw new Error('Failed to load settings');
  }
  return await res.json();
}

export async function updateSettings(payload: UpdateSettingsPayload): Promise<AppSettings> {
  const res = await fetch(`${API_BASE_URL}/api/config/`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || 'Failed to update settings');
  }
  return await res.json();
}

export async function resetSettings(): Promise<AppSettings> {
  const res = await fetch(`${API_BASE_URL}/api/config/reset`, {
    method: 'POST',
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || 'Failed to reset settings');
  }
  return await res.json();
}

// ------------------------------
// Clean all data
// ------------------------------
export async function cleanData() {
  const response = await fetch(`${API_BASE_URL}/api/clean-data`, { method: 'POST' });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || 'Failed to clean data');
  }
  return (await response.json()) as { success: boolean; deleted: boolean };
}

export function getAudioUrl(audioPath: string, startTime?: number): string {
  const fileName = audioPath ? audioPath.split('/').pop() || audioPath : audioPath;
  const url = new URL(`${API_BASE_URL}/audio/${fileName}`);
  if (startTime !== undefined) {
    url.searchParams.append('start', startTime.toString());
  }
  return url.toString();
}
