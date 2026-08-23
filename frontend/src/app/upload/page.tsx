/* eslint-disable @typescript-eslint/ban-ts-comment, @typescript-eslint/no-unused-vars, @typescript-eslint/no-explicit-any */
'use client';

import { useState, useCallback, useEffect, useRef } from 'react';
import { useDropzone } from 'react-dropzone';
import { ArrowUpTrayIcon, ArrowPathIcon, CheckCircleIcon, XCircleIcon, ClockIcon } from '@heroicons/react/24/outline';
import { toast } from 'react-hot-toast';
import Link from 'next/link';
import { uploadFiles, rebuildIndex, getTaskStatus, getRebuildStatus, cleanData, resumeTasks, listTasks, Task, TaskStatusHttpError } from '@/lib/api';

const STORAGE_KEY = 'call_analyzer_upload_state';

interface SavedUploadState {
  taskId: string | null;
  files: UploadedFile[];
}

function loadState(): SavedUploadState | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as SavedUploadState) : null;
  } catch {
    return null;
  }
}
function saveState(state: SavedUploadState) {
  if (typeof window === 'undefined') return;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {}
}

interface UploadedFile {
  file?: File;
  name: string;
  size: number;
  type: 'audio' | 'unknown';
  status: 'pending' | 'queued' | 'processing' | 'uploading' | 'success' | 'error';
  error?: string;
}

const TASK_PAGE_SIZE = 50;

export default function UploadPage() {
  const saved = loadState();
  const [files, setFiles] = useState<UploadedFile[]>(() => {
    // File objects don't survive JSON.stringify: restored "pending" entries
    // have no real file to upload, surface them as errors instead.
    return (saved?.files ?? []).map(f =>
      f.status === 'pending' && !(f.file instanceof File)
        ? { ...f, file: undefined, status: 'error', error: 'File was lost after page reload — please re-add it' }
        : f,
    );
  });
  const [isRebuilding, setIsRebuilding] = useState(false);
  const [isResuming, setIsResuming] = useState(false);
  const [isCleaning, setIsCleaning] = useState(false);
  // Task list paging state
  const [tasks, setTasks] = useState<Task[]>([]);
  const [taskOffset, setTaskOffset] = useState(0);
  const [hasMoreTasks, setHasMoreTasks] = useState(true);
  const loadingTasksRef = useRef<boolean>(false);
  const [taskId, setTaskId] = useState<string | null>(() => saved?.taskId ?? null);

  const [rebuildStatus, setRebuildStatus] = useState<{
    status: 'idle' | 'building' | 'success' | 'error';
    message: string;
    progress?: number;
    totalSegments?: number;
    processedSegments?: number;
  }>({ status: 'idle', message: '' });
  
  const [pollingInterval, setPollingInterval] = useState<ReturnType<typeof setInterval> | null>(null);

  // -------------------
  // Task list helpers
  // -------------------
  const loadMoreTasks = useCallback(async () => {
    if (loadingTasksRef.current || !hasMoreTasks) return;
    loadingTasksRef.current = true;
    try {
      const page = await listTasks(TASK_PAGE_SIZE, taskOffset);
      setTasks(prev => [...prev, ...page]);
      setTaskOffset(prev => prev + page.length);
      if (page.length < TASK_PAGE_SIZE) {
        setHasMoreTasks(false);
      }
      // If no current task selected, pick the newest one
      if (!taskId && page.length > 0) {
        setTaskId(page[0].id);
      }
    } catch (e) {
      console.error('Failed to load tasks', e);
      toast.error('Failed to load tasks');
    } finally {
      loadingTasksRef.current = false;
    }
  }, [taskOffset, hasMoreTasks, taskId]);

  // Initial fetch
  useEffect(() => {
    loadMoreTasks();
  }, []);

  // Infinite scroll observer
  const sentinelRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!sentinelRef.current) return;
    const observer = new IntersectionObserver(entries => {
      const first = entries[0];
      if (first.isIntersecting) {
        loadMoreTasks();
      }
    }, { threshold: 1 });
    observer.observe(sentinelRef.current);
    return () => observer.disconnect();
  }, [loadMoreTasks]);

  const onDrop = useCallback((acceptedFiles: File[]) => {
    const newFiles = acceptedFiles.map(file => ({
      file,
      name: file.name,
      size: file.size,
      type: getFileType(file.name),
      status: 'pending' as const,
    }));
    setFiles(prev => [...prev, ...newFiles]);
  }, []);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'audio/*': ['.mp3', '.wav', '.m4a'],
    },
    multiple: true,
  });

  function getFileType(filename: string): 'audio' | 'unknown' {
    const ext = filename.split('.').pop()?.toLowerCase();
    if (['mp3', 'wav', 'm4a'].includes(ext || '')) return 'audio';
    return 'unknown';
  }

  const handleResume = async () => {
    setTasks([]);
    setTaskOffset(0);
    setHasMoreTasks(true);
    setIsResuming(true);
    try {
      const res = await resumeTasks();
      toast.success(`Resumed ${res.resumed} tasks`);
      await loadMoreTasks();
      // Optionally re-fetch statuses
    } catch (e) {
      console.error('Resume error', e);
      toast.error(e instanceof Error ? e.message : 'Failed to resume tasks');
    } finally {
      setIsResuming(false);
    }
  };

  // When polling individual task, handle 404 by resetting to newest
  const fetchTaskStatusSafe = useCallback(async (id: string) => {
    try {
      return await getTaskStatus(id);
    } catch (e: any) {
      if (e instanceof TaskStatusHttpError && e.status === 404) {
        // fallback: reload task list and pick newest
        await loadMoreTasks();
        return null;
      }
      throw e;
    }
  }, [loadMoreTasks]);

  const handleUpload = async () => {
    const filesToUpload = files.filter(f => f.status === 'pending');
    
    if (filesToUpload.length === 0) {
      toast.error('No files to upload');
      return;
    }

    // Update status to uploading
    setFiles(prev => 
      prev.map(f => 
        f.status === 'pending' ? { ...f, status: 'uploading' as const } : f
      )
    );

    try {
      const result = await uploadFiles(filesToUpload.map(f => f.file!));
      console.log('uploadFiles returned', result);
      
      if (!result.success) {
        throw new Error(result.error || 'Upload failed');
      }
      
      // Update file statuses based on response
      setFiles(prev => 
        prev.map(f => {
          const processedFile = result.processed_files.find(
            pf => pf.filename === f.name
          );
          
          if (processedFile) {
            return {
              ...f,
              status: processedFile.status === 'error' ? 'error' : 'queued',
              error: processedFile.error,
            };
          }
          return f;
        })
      );

      // Store task id and start polling
      if(result.task_id){
        setTaskId(result.task_id);
      }

      const successCount = result.processed_files.filter(f => f.status === 'success').length;
      toast.success(`Uploaded ${successCount} of ${filesToUpload.length} files successfully`);
      
      const failedFiles = result.processed_files
        .filter(f => f.status === 'error' && f.error)
        .map(f => `${f.filename}: ${f.error}`);
        
      if (failedFiles.length > 0) {
        toast.error(`Some files failed to upload: ${failedFiles.join('; ')}`);
      }
    } catch (error) {
      console.error('Upload error:', error);
      const errorMessage = error instanceof Error ? error.message : 'Failed to upload files';
      toast.error(errorMessage);
      
      // Mark all uploading files as error
      setFiles(prev => 
        prev.map(f => 
          f.status === 'uploading' 
            ? { ...f, status: 'error' as const, error: errorMessage }
            : f
        )
      );
    }
  };

  // Clear taskId automatically when no files remain
  useEffect(()=>{
    if(files.length===0){
      setTaskId(null);
    }
  },[files]);

  // Persist state (File objects cannot be serialized — keep metadata only)
  useEffect(() => {
    saveState({
      taskId,
      files: files.map(({ file, ...rest }) => {
        void file;
        return rest;
      }),
    });
  }, [taskId, files]);

  // Poll backend task status
  useEffect(()=>{
    if(!taskId) return;
    let busy = false;
    const interval = setInterval(async ()=>{
      if (busy) return; // skip tick while the previous request is still in flight
      busy = true;
      let status: Awaited<ReturnType<typeof getTaskStatus>> | null = null;
      try {
        status = await fetchTaskStatusSafe(taskId);
      } catch (err) {
        // Transient failure (backend restarting, network blip): keep polling.
        console.error('Task status poll failed', err);
        busy = false;
        return;
      }
      if(!status){
        // Task not found (e.g. deleted on backend). Stop polling and clear persisted task id.
        clearInterval(interval);
        busy = false;
        setTaskId(null);
        setFiles(prev=>prev.map(f=>f.status==='processing'?{...f,status:'error',error:'Task not found'}:f));
        return;
      }
      
      const isProcessingState = (s: string | undefined) => {
        if (!s) return false;
        return ["processing", "transcribing", "transcribation", "running"].includes(s.toLowerCase());
      };

      if (status.files && Array.isArray(status.files)) {
        let anyProcessing = false;
        const mapBackendStatus = (s: string | undefined): UploadedFile['status'] => {
          if (!s) return 'queued';
          switch (s.toLowerCase()) {
            case 'pending':
            case 'queued':
              return 'queued';
            case 'processing':
            case 'running':
            case 'transcribing':
            case 'transcribation':
              return 'processing';
            case 'completed':
              return 'success';
            case 'failed':
              return 'error';
            default:
              return 'queued';
          }
        };

        setFiles(prev => prev.map(f => {
          // Local files that have not been sent yet are not known to the
          // backend — leave them untouched instead of overwriting their state.
          if (f.status === 'pending' || f.status === 'uploading') return f;
          // backend may send just base filename; normalize by comparing base names
          // Match by filename after unicode normalization (NFC) to handle Cyrillic differences
          const normalize = (s: string) => s.normalize('NFC');
          const backend = status.files.find((bf: any) => {
            if (!bf.filename) return false;
            return normalize(bf.filename.split('/').pop() || '') === normalize(f.name);
          });
          if (!backend) return f; // not part of this task — don't clobber local state
          const newStatus = mapBackendStatus(backend.status);
          anyProcessing = anyProcessing || newStatus === 'processing';
          return { ...f, status: newStatus };
        }));

      }
      const terminal = ['completed', 'failed', 'cancelled'];
      if(terminal.includes((status.status || '').toLowerCase())){
        clearInterval(interval);
      }
      busy = false;
    },3000);
    return ()=>clearInterval(interval);
  },[taskId]);

  // Function to check rebuild status
  const checkRebuildStatus = useCallback(async () => {
    const status = await getRebuildStatus();
    // Transport failure (backend restarting, network blip) must not be
    // reported as a terminal error — the rebuild may still be running.
    if (!status) return { status: 'building' as const, progress: 0 };
    if (status.status === 'running' || status.status === 'queued') {
      const total = status.total_segments || 0;
      const processed = status.processed_segments || 0;
      return {
        status: 'building' as const,
        progress: total > 0 ? Math.floor((processed / total) * 100) : 0,
        totalSegments: total,
        processedSegments: processed,
      };
    }
    if (status.status === 'completed') {
      return {
        status: 'success' as const,
        progress: 100,
        totalSegments: status.total_segments,
        processedSegments: status.total_segments, // all processed
      };
    }
    return { status: 'error' as const, progress: status.percentage || 0, processedSegments: status.processed_segments };
  }, [/* no deps */]);


  // Function to start polling for rebuild status
  const startPolling = useCallback(() => {
    // Clear any previously running interval
    if (pollingInterval) {
      clearInterval(pollingInterval);
    }

    const POLL_INTERVAL_MS = 500; // poll every 0.5 s for smoother progress updates

    // Store interval id so we can reference inside poll
    const poll = async () => {
      const status = await checkRebuildStatus();

      setRebuildStatus(prev => ({
        ...prev,
        status: status.status,
        progress: status.progress,
        totalSegments: status.totalSegments ?? prev.totalSegments,
        processedSegments: status.processedSegments ?? prev.processedSegments,
        message: status.status === 'building'
          ? `Rebuilding index… ${status.processedSegments ?? 0}/${status.totalSegments ?? 0} segments (${status.progress}%)`
          : status.status === 'success'
            ? `Index rebuilt with ${status.totalSegments} segments`
            : 'Error rebuilding index',
      }));

      // Finish when no longer building
      if (status.status !== 'building') {
        clearInterval(intervalId);
        setPollingInterval(null);
        setIsRebuilding(false);
        if (status.status === 'success') {
          toast.success('Index rebuilt successfully');
        }
      }
    };

    const intervalId = setInterval(poll, POLL_INTERVAL_MS);
    setPollingInterval(intervalId);

    // Run an immediate check so the UI reflects progress instantly
    poll();

    // Return a cleanup function in case caller wants to stop polling manually
    return () => clearInterval(intervalId);
  }, [checkRebuildStatus, pollingInterval]);
  
  // Clean up interval on unmount
  useEffect(() => {
    return () => {
      if (pollingInterval) {
        clearInterval(pollingInterval);
      }
    };
  }, [pollingInterval]);

  // Rebuild index handler
  const handleRebuildIndex = async () => {
    if (isRebuilding) return;
    setIsRebuilding(true);
    setRebuildStatus({ status: 'building', message: 'Starting rebuild...', progress: 0, processedSegments: 0 });
    try {
      const result = await rebuildIndex();
      if (!result.success) {
        throw new Error(result.error || 'Failed to start index rebuild');
      }
      startPolling();
    } catch (error) {
      console.error('Rebuild error:', error);
      const errorMessage = error instanceof Error ? error.message : 'Failed to rebuild index';
      setRebuildStatus({ status: 'error', message: errorMessage, progress: 0, processedSegments: 0 });
      toast.error(errorMessage);
      setIsRebuilding(false);
    }
  };

  // Clean all data handler
  const handleCleanData = () => {
    if (isCleaning) return;
    if (typeof window !== 'undefined') {
      const confirmed = window.confirm('This will delete all uploaded data, transcriptions, and index files. Continue?');
      if (!confirmed) return;
    }
    // run async cleanup without blocking UI loop
    (async () => {
      setIsCleaning(true);
      try {
        const res = await cleanData();
        if (!res.success) {
          throw new Error('Failed to clean data');
        }
        // Reset local state
        setFiles([]);
        setTaskId(null);
        setRebuildStatus({ status: 'idle', message: '', processedSegments: 0 });
        toast.success('All data cleaned successfully');
      } catch (error) {
        const msg = error instanceof Error ? error.message : 'Failed to clean data';
        toast.error(msg);
      } finally {
        setIsCleaning(false);
      }
    })();
  };


  const handleClearCompleted = () => {
    setFiles(prev => prev.filter(f => !(f.status === 'success' || f.status === 'error')));
  };

  const removeFile = (index: number) => {
    setFiles(prev => prev.filter((_, i) => i !== index));
  };

  const getStatusIcon = (status: UploadedFile['status']) => {
    switch (status) {
      case 'success':
        return <CheckCircleIcon className="h-5 w-5 text-green-500" />;
      case 'error':
        return <XCircleIcon className="h-5 w-5 text-red-500" />;
      case 'processing':
        return <ArrowPathIcon className="h-5 w-5 text-blue-500 animate-spin" />;
      case 'queued':
        return <ClockIcon className="h-5 w-5 text-gray-400" />;
      case 'uploading':
        return <ArrowPathIcon className="h-5 w-5 text-blue-500 animate-spin" />;
      default:
        return null;
    }
  };

  return (
    <div className="flex flex-col h-full">
      <div className="flex-1 p-4 md:p-8 overflow-auto">
        <div className="max-w-4xl mx-auto">
          <h1 className="text-3xl font-bold text-gray-900 mb-8">Upload Audio Files</h1>
          
          <div 
            {...getRootProps()} 
            className={`border-2 border-dashed rounded-lg p-12 text-center cursor-pointer transition-colors ${
              isDragActive ? 'border-blue-500 bg-blue-50' : 'border-gray-300 hover:border-blue-400'
            }`}
          >
            <input {...getInputProps()} />
            <div className="flex flex-col items-center justify-center space-y-2">
              <ArrowUpTrayIcon className="h-12 w-12 text-gray-400" />
              <p className="text-lg font-medium text-gray-700">
                {isDragActive ? 'Drop the files here' : 'Drag & drop files here, or click to select'}
              </p>
              <p className="text-sm text-gray-500">
                Supported formats: .mp3, .wav, .m4a
              </p>
            </div>
          </div>

          {files.length > 0 && (
            <div className="mt-8">
              <div className="flex justify-between items-center mb-4">
                <h2 className="text-lg font-medium text-gray-900">Files to upload ({files.length})</h2>
                <div className="flex space-x-4">
                 <button
                   onClick={handleUpload}
                  disabled={!files.some(f => f.status === 'pending')}
                  className={`inline-flex items-center px-4 py-2 border border-transparent text-sm font-medium rounded-md shadow-sm text-white ${
                    files.some(f => f.status === 'pending')
                      ? 'bg-blue-600 hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500'
                      : 'bg-gray-400 cursor-not-allowed'
                  }`}
                >
                  Upload All
                 </button>
                 <button
                    onClick={handleResume}
                    disabled={isResuming}
                    className={`inline-flex items-center px-3 py-2 border border-transparent text-sm font-medium rounded-md shadow-sm text-white ${
                      isResuming ? 'bg-green-400 cursor-not-allowed' : 'bg-green-600 hover:bg-green-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-green-500'
                    }`}
                  >
                    {isResuming ? (
                      <>
                        <ArrowPathIcon className="animate-spin -ml-1 mr-2 h-4 w-4" />
                        Resuming...
                      </>
                    ) : (
                      'Resume Tasks'
                    )}
                  </button>
                 <div ref={sentinelRef} />
                 <button
                   onClick={handleClearCompleted}
                   disabled={!files.some(f => f.status === 'success' || f.status === 'error')}
                   className={`inline-flex items-center px-3 py-2 border border-transparent text-sm font-medium rounded-md shadow-sm text-gray-700 ${
                     files.some(f => f.status === 'success' || f.status === 'error')
                       ? 'bg-gray-200 hover:bg-gray-300'
                       : 'bg-gray-100 cursor-not-allowed'
                   }`}
                 >
                   Clear Completed
                 </button>
                </div>
              </div>

              <div className={`bg-white shadow overflow-hidden sm:rounded-md ${files.length > 10 ? 'max-h-80 overflow-y-auto' : ''}`}>
                <ul className="divide-y divide-gray-200">
                  {files.map((file, index) => (
                    <li key={`${file.name}-${index}`}>
                      <div className="px-4 py-4 sm:px-6">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center min-w-0">
                            <div className="flex-shrink-0">
                              {getStatusIcon(file.status)}
                            </div>
                            <div className="ml-3 overflow-hidden">
                              <p className="text-sm font-medium text-gray-900 truncate">
                                {file.name}
                              </p>
                              <p className="text-xs text-gray-500">
                                {file.status === 'queued' && 'Queued'}
                                {file.status === 'processing' && 'Transcribing...'}
                                {file.status === 'pending' && 'Ready to upload'}
                                {file.status === 'success' && 'Completed'}
                                {file.status === 'error' && 'Error'}
                              </p>
                              <p className="text-xs text-gray-500">
                                {file.type === 'audio' ? 'Audio' : 'Other'} • {Math.round((file.file?.size ?? file.size) / 1024)} KB
                              </p>
                            </div>
                          </div>
                          <div className="ml-2 flex-shrink-0">
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                removeFile(index);
                              }}
                              className="text-gray-400 hover:text-gray-500"
                            >
                              <span className="sr-only">Remove</span>
                              <XCircleIcon className="h-5 w-5" />
                            </button>
                          </div>
                        </div>
                        {file.status === 'error' && file.error && (
                          <p className="mt-1 text-xs text-red-600">{file.error}</p>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}
          
          {/* Rebuild Index Section */}
          <div className="mt-8 border-t border-gray-200 pt-6">
            <div className="flex justify-between items-center mb-4">
              <div>
                <h2 className="text-lg font-medium text-gray-900">Rebuild Search Index</h2>
                <p className="text-sm text-gray-500 mt-1">
                  After uploading new files, you&apos;ll need to rebuild the search index to make them searchable.
                </p>
              </div>
              <button
                onClick={handleRebuildIndex}
                disabled={isRebuilding || files.some(f => ['pending','queued','uploading','processing'].includes(f.status)) || rebuildStatus.status==='building'}
                className={`inline-flex items-center px-4 py-2 border border-transparent text-sm font-medium rounded-md shadow-sm text-white ${
                  isRebuilding
                    ? 'bg-blue-400 cursor-not-allowed'
                    : 'bg-blue-600 hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500'
                }`}
              >
                {isRebuilding ? (
                  <>
                    <ArrowPathIcon className="animate-spin -ml-1 mr-2 h-4 w-4" />
                    Rebuilding...
                  </>
                ) : (
                  'Rebuild Index'
                )}
              </button>
              <button
                onClick={handleCleanData}
                disabled={isCleaning || isRebuilding || files.some(f => ['pending','queued','uploading','processing'].includes(f.status))}
                className={`ml-4 inline-flex items-center px-4 py-2 border border-transparent text-sm font-medium rounded-md shadow-sm text-white ${
                  isCleaning
                    ? 'bg-red-400 cursor-not-allowed'
                    : 'bg-red-600 hover:bg-red-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-red-500'
                }`}
              >
                {isCleaning ? (
                  <>
                    <ArrowPathIcon className="animate-spin -ml-1 mr-2 h-4 w-4" />
                    Cleaning...
                  </>
                ) : (
                  'Clean All Data'
                )}
              </button>
            </div>
            
            {/* Rebuild Status */}
            {(rebuildStatus.status === 'building' || rebuildStatus.status === 'success' || rebuildStatus.status === 'error') && (
              <div className={`mt-4 p-4 rounded-md ${
                rebuildStatus.status === 'success' ? 'bg-green-50 border border-green-200' :
                rebuildStatus.status === 'error' ? 'bg-red-50 border border-red-200' :
                'bg-blue-50 border border-blue-200'
              }`}>
                <div className="flex items-center">
                  <div className="flex-shrink-0">
                    {rebuildStatus.status === 'success' ? (
                      <CheckCircleIcon className="h-5 w-5 text-green-400" />
                    ) : rebuildStatus.status === 'error' ? (
                      <XCircleIcon className="h-5 w-5 text-red-400" />
                    ) : (
                      <ArrowPathIcon className="h-5 w-5 text-blue-400 animate-spin" />
                    )}
                  </div>
                  <div className="ml-3 w-full">
                    <p className={`text-sm font-medium ${
                      rebuildStatus.status === 'success' ? 'text-green-800' :
                      rebuildStatus.status === 'error' ? 'text-red-800' : 'text-blue-800'
                    }`}>
                      {rebuildStatus.message}
                    </p>
                    {rebuildStatus.status === 'building' && (
                      <div className="mt-2 w-full bg-gray-200 rounded-full h-2.5">
                        <div 
                          className="bg-blue-600 h-2.5 rounded-full transition-all duration-300" 
                          style={{ width: `${rebuildStatus.progress}%` }}
                        ></div>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>

          <div className="mt-8 border-t border-gray-200 pt-6">
            <h2 className="text-lg font-medium text-gray-900 mb-4">How to use</h2>
            <ol className="list-decimal pl-5 space-y-2 text-sm text-gray-700">
              <li>Upload your audio files (.mp3, .wav, .m4a)</li>
              <li>Click &quot;Upload All&quot; to upload the files to the server</li>
              <li>Click &quot;Rebuild Index&quot; to update the search index with the new files</li>
              <li>Go to the <Link href="/" className="text-blue-600 hover:underline">Search</Link> page to search through your transcriptions</li>
            </ol>
          </div>
        </div>
      </div>
    </div>
  );
}
