"use client";

import { useEffect, useState } from "react";
import { PencilIcon, CheckCircleIcon, XCircleIcon } from "@heroicons/react/24/outline";
import {
  Speaker,
  listSpeakers,
  updateSpeakerName,
  indexStatus,
  startRecomputeSpeakers,
  getSpeakerRecomputeStatus,
} from "@/lib/api";

export default function SpeakersPage() {
  const [speakers, setSpeakers] = useState<Speaker[]>([]);
  const [loading, setLoading] = useState(true);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [indexReady, setIndexReady] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [recomputeMsg, setRecomputeMsg] = useState<string | null>(null);

  useEffect(() => {
    async function fetchData() {
      try {
        const ready = await indexStatus();
        setIndexReady(ready);
        const data = await listSpeakers();
        setSpeakers(data);
      } catch (err) {
        console.error(err);
        setError("Failed to load speakers");
      } finally {
        setLoading(false);
      }
    }
    fetchData();
  }, []);

  const startEdit = (s: Speaker) => {
    setEditingId(s.id);
    setEditName((typeof s.metadata?.name === "string" && s.metadata.name) || s.name || "");
  };

  const triggerRecompute = async () => {
    setProcessing(true);
    setError(null);
    setRecomputeMsg("Starting speaker recompute...");

    try {
      await startRecomputeSpeakers();

      // Poll backend status every 3 seconds
      const pollInterval = 3000;
      const timer = window.setInterval(async () => {
        try {
          const status = await getSpeakerRecomputeStatus();
          if (status.status === "running") {
            const pct = status.percentage ?? 0;
            const processed = status.processed ?? 0;
            setRecomputeMsg(`Processing ${processed} segments • ${pct.toFixed(1)}%`);
          } else {
            // Completed or failed
            window.clearInterval(timer);
            setProcessing(false);
            if (status.status === "completed") {
              setRecomputeMsg("Speaker recompute completed");
              const updated = await listSpeakers();
              setSpeakers(updated);
            } else if (status.status === "failed") {
              setError(status.error ?? "Speaker recompute failed");
            }
          }
        } catch (e) {
          console.error(e);
          window.clearInterval(timer);
          setProcessing(false);
          setError("Polling failed");
        }
      }, pollInterval);
    } catch (err) {
      console.error(err);
      setProcessing(false);
      setError("Failed to start speaker recompute");
    }
  };

  const cancelEdit = () => {
    setEditingId(null);
    setEditName("");
  };

  const saveEdit = async (id: string) => {
    if (!editName.trim()) return;
    try {
      await updateSpeakerName(id, editName.trim());
      const fresh = await listSpeakers();
      setSpeakers(fresh);
      cancelEdit();
    } catch (err) {
      console.error(err);
      setError("Update failed");
    }
  };

  return (
    <div className="flex flex-col h-full bg-gray-50">
      <div className="flex-1 p-4 md:p-8 lg:p-10 overflow-auto">
        <div className="max-w-5xl mx-auto w-full">
          <div className="mb-8 text-center">
            <h1 className="text-4xl font-extrabold text-transparent bg-clip-text bg-gradient-to-r from-blue-600 to-indigo-700 mb-2">Speaker Management</h1>
            <p className="text-gray-500">View and manage all speakers in your audio database</p>
          </div>

          <div className="bg-white rounded-xl shadow-xl p-6 mb-10">
            {indexReady && (
              <div className="mb-6 flex items-center flex-wrap gap-4">
                <button
                  onClick={triggerRecompute}
                  disabled={processing}
                  className={`inline-flex items-center gap-2 px-5 py-2.5 rounded-lg shadow-sm text-white font-medium transition-all duration-200 ${
                    processing ? 'bg-indigo-300 cursor-not-allowed' : 'bg-gradient-to-r from-blue-600 to-indigo-700 hover:from-blue-700 hover:to-indigo-800'
                  }`}
                >
                  {processing ? (
                    <>
                      <svg className="animate-spin -ml-1 mr-2 h-4 w-4 text-white" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
                        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                      </svg>
                      Recomputing...
                    </>
                  ) : "Re-compute Global Speakers"}
                </button>
                {recomputeMsg && (
                  <span className={`px-4 py-2 rounded-full text-sm ${processing ? 'bg-indigo-50 text-indigo-700' : 'bg-green-50 text-green-700'}`}>
                    {recomputeMsg}
                  </span>
                )}
              </div>
            )}

            {error && (
              <div className="mb-6 p-4 bg-red-50 border-l-4 border-red-500 text-red-700 rounded-md">
                <p className="text-sm font-medium">{error}</p>
              </div>
            )}

            {loading ? (
              <div className="flex justify-center items-center py-16">
                <div className="flex flex-col items-center">
                  <div className="animate-spin rounded-full h-12 w-12 border-4 border-indigo-200 border-t-indigo-600 mb-4"></div>
                  <p className="text-gray-500 font-medium">Loading speakers...</p>
                </div>
              </div>
            ) : speakers.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-16 text-center">
                <div className="rounded-full bg-gray-100 p-4 mb-4">
                  <svg xmlns="http://www.w3.org/2000/svg" className="h-10 w-10 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3z" />
                  </svg>
                </div>
                <p className="text-lg font-medium text-gray-700">No speakers found</p>
                <p className="mt-2 text-gray-500">Upload audio files to detect speakers automatically</p>
              </div>
            ) : (
              <div className="overflow-hidden rounded-xl border border-gray-200">
                <table className="min-w-full divide-y divide-gray-200">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="px-6 py-4 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Name
                      </th>
                      <th className="px-6 py-4 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        ID
                      </th>
                      <th className="px-6 py-4 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Updated
                      </th>
                      <th className="px-6 py-4" />
                    </tr>
                  </thead>
                  <tbody className="bg-white divide-y divide-gray-200">
                    {speakers.map((speaker: Speaker) => (
                      <tr key={speaker.id} className="hover:bg-gray-50 transition-colors duration-150">
                        <td className="px-6 py-4">
                          {editingId === speaker.id ? (
                            <input 
                              type="text" 
                              value={editName}
                              onChange={(e) => setEditName(e.target.value)}
                              className="block w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-indigo-500 focus:border-indigo-500"
                              autoFocus
                            />
                          ) : (
                            <div className="flex items-center">
                              <div className="h-8 w-8 bg-gradient-to-br from-indigo-400 to-purple-500 rounded-full flex items-center justify-center text-white text-xs font-bold mr-3">
                                {((typeof speaker.metadata?.name === "string" && speaker.metadata.name) || speaker.name || "US").substring(0, 2).toUpperCase()}
                              </div>
                              <span className="font-medium text-gray-900">
                                {(typeof speaker.metadata?.name === "string" && speaker.metadata.name) || 
                                speaker.name || 
                                "Unnamed speaker"}
                              </span>
                            </div>
                          )}
                        </td>
                        <td className="px-6 py-4">
                          <span className="text-sm text-gray-500 font-mono">{speaker.id.substring(0, 12)}...</span>
                        </td>
                        <td className="px-6 py-4">
                          <span className="text-sm text-gray-500">{speaker.metadata && typeof speaker.metadata.updated === 'string' ? new Date(speaker.metadata.updated).toLocaleString() : "Never"}</span>
                        </td>
                        <td className="px-6 py-4 text-right">
                          {editingId === speaker.id ? (
                            <div className="flex justify-end space-x-2">
                              <button
                                onClick={() => saveEdit(speaker.id)}
                                className="inline-flex items-center px-3 py-2 border border-transparent text-sm font-medium rounded-md text-white bg-green-600 hover:bg-green-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-green-500 transition-all duration-150"
                              >
                                <CheckCircleIcon className="h-4 w-4 mr-1" />
                                Save
                              </button>
                              <button
                                onClick={cancelEdit}
                                className="inline-flex items-center px-3 py-2 border border-gray-300 text-sm font-medium rounded-md text-gray-700 bg-white hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500 transition-all duration-150"
                              >
                                <XCircleIcon className="h-4 w-4 mr-1" />
                                Cancel
                              </button>
                            </div>
                          ) : (
                            <button 
                              onClick={() => startEdit(speaker)}
                              className="inline-flex items-center px-3 py-2 border border-gray-300 rounded-md shadow-sm text-sm font-medium text-gray-700 bg-white hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500 transition-all duration-150"
                            >
                              <PencilIcon className="h-4 w-4 mr-1" />
                              Edit
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
