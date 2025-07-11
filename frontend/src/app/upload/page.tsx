/* eslint-disable @typescript-eslint/ban-ts-comment, @typescript-eslint/no-unused-vars, @typescript-eslint/no-explicit-any */
'use client';

import { useState, useCallback, useEffect, useRef } from 'react';
import { useDropzone } from 'react-dropzone';
import { ArrowUpTrayIcon, ArrowPathIcon, CheckCircleIcon, XCircleIcon, ClockIcon, InformationCircleIcon } from '@heroicons/react/24/outline';
import { toast } from 'react-hot-toast';
import Link from 'next/link';
import { uploadFiles, rebuildIndex, getTaskStatus, getRebuildStatus, cleanData, listTasks, Task } from '@/lib/api';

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
  // Load saved state from localStorage
  const saved = loadState();
  
  // Core upload state
  const [files, setFiles] = useState<UploadedFile[]>(() => saved?.files || []);
  const [taskId, setTaskId] = useState<string | null>(() => saved?.taskId || null);
  const [isUploading, setIsUploading] = useState(false);
  const [selectedPendingFiles, setSelectedPendingFiles] = useState<string[]>([]);
  const pendingUploadTimer = useRef<NodeJS.Timeout | null>(null);
  
  // Task history state
  const [tasks, setTasks] = useState<Task[]>([]);
  const [taskOffset, setTaskOffset] = useState(0);
  const [hasMoreTasks, setHasMoreTasks] = useState(true);
  const loadingTasksRef = useRef<boolean>(false);
  
  // UI state
  const sentinelRef = useRef<HTMLDivElement | null>(null);
  const [isRebuilding, setIsRebuilding] = useState(false);
  const [isCleaning, setIsCleaning] = useState(false);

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

  function getFileType(filename: string): 'audio' | 'unknown' {
    const ext = filename.split('.').pop()?.toLowerCase();
    if (['mp3', 'wav', 'm4a'].includes(ext || '')) return 'audio';
    return 'unknown';
  }

  const handleUpload = useCallback(async (forceUpload = false) => {
    if (isUploading && !forceUpload) {
      console.log('[DEBUG] Upload already in progress, not starting another');
      return;
    }
    
    // If force upload, make sure we set isUploading to false first
    if (forceUpload) {
      console.log('[DEBUG] Force upload requested, bypassing isUploading check');
      // Explicitly reset isUploading right away
      setIsUploading(false);
    }
    
    // Find all pending files
    const pendingFiles = files.filter(f => f.status === 'pending');
    if (!pendingFiles.length) {
      console.log('[DEBUG] No pending files to upload');
      return;
    }
    
    console.log(`[DEBUG] Starting upload of ${pendingFiles.length} files...`, {
      pendingFiles: pendingFiles.map(f => ({ name: f.name, status: f.status })),
      allFilesCount: files.length
    });
    
    // CRITICAL FIX: Clearly mark that we're uploading at the component level
    setIsUploading(true);
    
    // Mark selected pending files as uploading to show immediate UI feedback
    const selectedPendingFileNames = pendingFiles.map(f => f.name);
    
    // Store which files are currently being uploaded for UI status display
    setSelectedPendingFiles(selectedPendingFileNames);
    
    console.log(`[DEBUG] Marking files as uploading:`, selectedPendingFileNames);
    
    // First state update - mark files as uploading with a forced state refresh
    // Using a function to ensure we have the latest state
    setFiles(prevFiles => {
      const updatedFiles = prevFiles.map(f => {
        // Make sure we update all selected files to uploading state
        if (selectedPendingFileNames.includes(f.name) && f.status === 'pending') {
          console.log(`[DEBUG] Changing status for ${f.name}: pending -> uploading`);
          return { ...f, status: 'uploading' as const };
        }
        return f;
      });
      
      // Log the state change for debugging
      console.log('[DEBUG] Updated file statuses:', 
        updatedFiles
          .filter(f => selectedPendingFileNames.includes(f.name))
          .map(f => ({ name: f.name, status: f.status })));
      
      return updatedFiles;
    });
    
    // Force a longer delay to ensure the UI properly updates
    await new Promise(resolve => setTimeout(resolve, 200));

    try {
      const result = await uploadFiles(pendingFiles.map(f => f.file!));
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
      toast.success(`Uploaded ${successCount} of ${pendingFiles.length} files successfully`);
      
      const failedFiles = result.processed_files
        .filter(f => f.status === 'error' && f.error)
        .map(f => `${f.filename}: ${f.error}`);
        
      if (failedFiles.length > 0) {
        toast.error(`Some files failed to upload: ${failedFiles.join('; ')}`);
      }
      
      // Clear selected files as this batch is done
      setSelectedPendingFiles([]);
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
  }, [files, isUploading, setIsUploading, setFiles, setTaskId, taskId, toast, uploadFiles]);

  // Clear taskId automatically when no files remain
  useEffect(()=>{
    if(files.length===0){
      setTaskId(null);
    }
  },[files]);

  // Persist state
  useEffect(() => {
    saveState({ taskId, files });
  },[taskId, files]);

  // Add files on drop
  const onDrop = useCallback((acceptedFiles: File[]) => {
    const newFiles = acceptedFiles.map(file => ({
      file,
      name: file.name,
      size: file.size,
      type: getFileType(file.name),
      status: 'pending' as const,
    }));
    
    console.log(`[DEBUG] Added ${newFiles.length} new files`);
    
    // Add files to state as pending
    setFiles(prev => {
      const updatedFiles = [...prev, ...newFiles];
      return updatedFiles;
    });
    
    // Critical: Check if we need to start upload or if this is a batch during active upload
    if (!taskId && !isUploading) {
      console.log('[DEBUG] No active task or upload - immediately calling handleUpload');
      // Slight delay to ensure state updates complete
      setTimeout(() => {
        handleUpload();
      }, 100);
    } else {
      console.log('[DEBUG] Files added during active upload - will be handled when current upload completes');
    }
  }, [taskId, isUploading, handleUpload]);

  // Initialize useDropzone after handleUpload is defined
  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'audio/*': ['.mp3', '.wav', '.m4a'],
    },
    multiple: true,
  });
  
  // Auto-check for pending files and start upload automatically
  const checkForPendingFiles = useCallback(() => {
    console.log('[DEBUG] checkForPendingFiles called, current state:', {
      taskId,
      isUploading,
      filesCount: files.length,
      pendingCount: files.filter(f => f.status === 'pending').length,
      queuedCount: files.filter(f => f.status === 'queued').length,
      processingCount: files.filter(f => f.status === 'processing').length,
      successCount: files.filter(f => f.status === 'success').length,
      errorCount: files.filter(f => f.status === 'error').length
    });
    
    // Only run if there's no active task and we're not already uploading
    if (taskId || isUploading) {
      console.log('[DEBUG] Task already running, not checking for pending files');
      return;
    }
    
    // Check for any pending files that need to be uploaded
    const pendingFiles = files.filter(f => f.status === 'pending');
    if (pendingFiles.length > 0) {
      console.log(`[DEBUG] Found ${pendingFiles.length} pending files, starting new upload automatically`);
      
      // Clear any existing timer to prevent multiple uploads
      if (pendingUploadTimer.current) {
        clearTimeout(pendingUploadTimer.current);
        pendingUploadTimer.current = null;
      }
      
      // Use a short timeout to ensure React state is stable before upload
      pendingUploadTimer.current = setTimeout(() => {
        console.log('[DEBUG] Auto-upload timer triggered, starting handleUpload()');
        handleUpload();
      }, 100); // Reduced timeout for faster response
    } else {
      console.log('[DEBUG] No pending files found');
    }
  }, [taskId, isUploading, files, handleUpload]);

  // Function to safely schedule next batch upload after state updates are complete
  // This is a key function that handles all the batch synchronization logic
  const scheduleNextBatchUpload = useCallback(() => {
    console.log('[DEBUG] scheduleNextBatchUpload called - preparing to start next batch');
    
    // Static counter to prevent multiple parallel uploads
    // This is more reliable than a ref because it persists across renders
    let schedulerInvocationId = Date.now();
    console.log(`[DEBUG] Created scheduler with ID ${schedulerInvocationId}`);
    
    // CRITICAL FIX: FIRST we explicitly clear these flags to ensure state is reset
    // This guarantees that by the time the scheduler runs, we're ready for a new batch
    setIsUploading(false);
    setTaskId(null);
    
    // Longer delay to ensure React state is completely updated before proceeding
    // We now check multiple times to make absolutely sure we catch any pending files
    setTimeout(() => {
      // CRITICAL FIX: Force a re-fetch of the current state directly from the DOM
      // This bypasses React state closure issues and gives us the true live state
      const currentPendingFiles = document.querySelectorAll('[data-status="pending"]').length;
      
      console.log(`[DEBUG] Scheduler ${schedulerInvocationId} FIRST CHECK with fresh DOM state:`);
      console.log(`[DEBUG] Current pending files in DOM: ${currentPendingFiles}`);
      console.log(`[DEBUG] Current taskId: ${taskId === null ? 'null' : taskId}`);
      console.log(`[DEBUG] Current isUploading: ${isUploading}`);
      
      if (currentPendingFiles > 0) {
        // One more brief delay to ensure everything is stable
        setTimeout(() => {
          console.log(`[DEBUG] Scheduler ${schedulerInvocationId} SECOND CHECK, about to trigger new batch:`);
          console.log(`[DEBUG] Verified pending files: ${document.querySelectorAll('[data-status="pending"]').length}`);
          
          // CRITICAL FIX: Don't check isUploading here since we've already explicitly reset it
          // but React's state updates might not have propagated yet.
          // Just proceed if we find pending files.
          const pendingFileCount = document.querySelectorAll('[data-status="pending"]').length;
          if (pendingFileCount > 0) {
            console.log(`[DEBUG] Scheduler ${schedulerInvocationId}: Now triggering handleUpload with ${pendingFileCount} pending files`);
            handleUpload();
          } else {
            console.log(`[DEBUG] Scheduler ${schedulerInvocationId}: Final check - no pending files found`);
          }
        }, 200);
      } else {
        console.log(`[DEBUG] Scheduler ${schedulerInvocationId}: No pending files found, nothing to do`);
      }
    }, 500); // Shorter initial delay since we're now explicitly resetting state
  }, [taskId, isUploading, handleUpload]); // Only depend on these values, not files
  
  // Poll backend task status
  useEffect(() => {
    if (!taskId) return;
    
    console.log('Starting polling for task', taskId);
    setIsUploading(true);
    
    const interval = setInterval(async () => {
      try {
        const status = await getTaskStatus(taskId);
        console.log('Task status:', status);

        if (!status) {
          // Task not found (e.g. deleted on backend). Stop polling and clear persisted task id.
          console.log('Task not found, resetting state');
          clearInterval(interval);
          setTaskId(null);
          setIsUploading(false);
          setFiles(prev => prev.map(f => 
            f.status === 'processing' ? 
              {...f, status: 'error', error: 'Task not found'} : 
              f
          ));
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

        // Create a deep copy of the current files state to modify
        // This ensures we detect any status changes accurately
        setFiles(prev => {
          const updatedFiles = [...prev];
          
          // First, update all files that have entries in the backend status
          status.files.forEach((backendFile: any) => {
            if (!backendFile.filename) return;
            
            const normalize = (s: string) => s.normalize('NFC');
            const backendFilename = normalize(backendFile.filename.split('/').pop() || '');
            
            // Find matching file in our state
            const fileIndex = updatedFiles.findIndex(f => 
              normalize(f.name) === backendFilename
            );
            
            if (fileIndex >= 0) {
              const newStatus = mapBackendStatus(backendFile.status);
              anyProcessing = anyProcessing || newStatus === 'processing';
              
              // Only update if status is changing
              if (updatedFiles[fileIndex].status !== newStatus) {
                console.log(`[DEBUG] File ${updatedFiles[fileIndex].name} status change: ${updatedFiles[fileIndex].status} -> ${newStatus}`);
                updatedFiles[fileIndex] = { ...updatedFiles[fileIndex], status: newStatus };
              }
            }
          });
          
          return updatedFiles;
        });

      }
        // If task is complete or failed, reset the state
        if (status.status === 'completed' || status.status === 'failed') {
          console.log(`[DEBUG] Task ${taskId} ${status.status}, cleaning up and checking for more pending uploads`);
          console.log('[DEBUG] Files state at task completion:', {
            totalFiles: files.length,
            pendingCount: files.filter(f => f.status === 'pending').length,
            queuedCount: files.filter(f => f.status === 'queued').length,
            processingCount: files.filter(f => f.status === 'processing').length,
            successCount: files.filter(f => f.status === 'success').length,
            errorCount: files.filter(f => f.status === 'error').length
          });
          
          clearInterval(interval);
          
          // IMMEDIATE ACTION: Store any pending files before clearing state
          const pendingFiles = files.filter(f => f.status === 'pending');
          const hasPendingFiles = pendingFiles.length > 0;
          
          console.log(`[DEBUG] Found ${pendingFiles.length} pending files before state reset`);
          
          // Step 1: Clear the task ID and update upload status
          setTaskId(null);
          setIsUploading(false);
          
          // Step 2: Reset any queued files to pending state
          setFiles(prev => {
            return prev.map(f => 
              f.status === 'queued' ? { ...f, status: 'pending' as const } : f
            );
          });
          
          // DIRECT APPROACH: If we have pending files, immediately trigger handleUpload 
          // with forceUpload=true to bypass isUploading check
          if (hasPendingFiles) {
            console.log('[DEBUG] Pending files found, directly scheduling next batch');
            setTimeout(() => {
              console.log('[DEBUG] Directly triggering next batch upload with FORCE flag');
              handleUpload(true); // Use forceUpload=true to bypass isUploading check
            }, 500);
          } else {
            console.log('[DEBUG] No pending files found after task completion');
          }
        }
      } catch (error) {
        console.error('Error polling task status:', error);
        // Don't interrupt polling on temporary errors
      }
    },3000);
    return ()=>clearInterval(interval);
  },[taskId, files, checkForPendingFiles]);

  // Function to check rebuild status
  const checkRebuildStatus = useCallback(async () => {
    const status = await getRebuildStatus();
    if (!status) return { status: 'error' as const, progress: 0 };
    if (status.status === 'running' || status.status === 'queued' || status.status?.toString().toLowerCase().includes('running')) {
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
    let intervalId: ReturnType<typeof setInterval>;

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

    // Run an immediate check so the UI reflects progress instantly
    poll();

    intervalId = setInterval(poll, POLL_INTERVAL_MS);
    setPollingInterval(intervalId);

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
        
        // Clear upload history from localStorage
        localStorage.removeItem(STORAGE_KEY);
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
                <h2 className="text-lg font-medium text-gray-900">
                  Files to upload ({files.filter(f => f.status !== 'success').length})
                  {files.filter(f => f.status === 'success').length > 0 && (
                    <span className="ml-2 text-sm text-gray-500">
                      ({files.filter(f => f.status === 'success').length} of {files.length} completed)
                    </span>
                  )}
                </h2>
                <div className="flex space-x-4">
                  <button
                   onClick={() => handleUpload(false)}
                   disabled={files.filter(f => f.status === 'pending').length === 0 || isUploading}
                   className={`inline-flex items-center px-4 py-2 border border-transparent text-sm font-medium rounded-md shadow-sm text-white ${
                     files.filter(f => f.status === 'pending').length > 0 && !isUploading
                       ? 'bg-blue-600 hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500'
                       : 'bg-gray-400 cursor-not-allowed'
                   }`}
                 >
                   {isUploading ? 'Uploading...' : 'Upload All'}
                 </button>
                 
                 {/* Upload status indicators */}
                 {isUploading && (
                   <span className="text-sm text-amber-600 flex items-center animate-pulse">
                     <ClockIcon className="h-4 w-4 mr-1" />
                     Upload in progress...
                   </span>
                 )}
                 
                 {!isUploading && files.some(f => f.status === 'pending') && (
                   <span className="text-sm text-blue-600 flex items-center">
                     <InformationCircleIcon className="h-4 w-4 mr-1" />
                     {files.filter(f => f.status === 'pending').length} pending files
                   </span>
                 )}
                 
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
                    <li key={`${file.name}-${index}`} data-status={file.status} data-file-name={file.name}>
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
                              <p className="text-sm text-gray-500 truncate">
                                {isUploading && selectedPendingFiles.includes(file.name) ? 'Uploading...' :
                                 file.status === 'pending' ? 'Ready to upload' : 
                                 file.status === 'uploading' ? 'Uploading...' : 
                                 file.status === 'queued' ? 'Processing...' : 
                                 file.status === 'error' ? 'Error' : 
                                 file.status === 'success' ? 'Complete' : file.status}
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


        </div>
      </div>
    </div>
  );
}
