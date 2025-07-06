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
    <div className="flex flex-col h-full p-4 md:p-8 overflow-auto">
      <div className="max-w-4xl mx-auto w-full">
        <h1 className="text-3xl font-bold text-gray-900 mb-8">Speakers</h1>

        {indexReady && (
          <div className="mb-6 flex items-center space-x-4">
            <button
              onClick={triggerRecompute}
              disabled={processing}
              className="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
            >
              {processing ? "Recomputing..." : "Re-compute Global Speakers"}
            </button>
            {recomputeMsg && (
              <span className="text-sm text-gray-600">{recomputeMsg}</span>
            )}
          </div>
        )}

        {error && (
          <p className="mb-4 text-red-600 text-sm">{error}</p>
        )}

        {loading ? (
          <p>Loading...</p>
        ) : speakers.length === 0 ? (
          <p>No speakers found.</p>
        ) : (
          <div className="overflow-x-auto bg-white shadow rounded-lg ring-1 ring-gray-200">
            <table className="min-w-full divide-y divide-gray-200">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Name
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    ID
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Updated
                  </th>
                  <th className="px-4 py-3" />
                </tr>
              </thead>
              <tbody className="bg-white divide-y divide-gray-100">
                {speakers.map((s) => (
                  <tr key={s.id}>
                    <td className="px-4 py-2 whitespace-nowrap text-sm text-gray-900">
                      {editingId === s.id ? (
                        <input
                          className="border rounded px-2 py-1 text-sm w-full"
                          value={editName}
                          onChange={(e) => setEditName(e.target.value)}
                          autoFocus
                        />
                      ) : (
                        (typeof s.metadata?.name === "string" && s.metadata.name) || s.name || "Unnamed"
                      )}
                    </td>
                    <td className="px-4 py-2 whitespace-nowrap text-xs text-gray-500 truncate max-w-xs">
                      {s.id}
                    </td>
                    <td className="px-4 py-2 whitespace-nowrap text-xs text-gray-500">
                      {s.updated_at ? new Date(s.updated_at * 1000).toLocaleString() : ""}
                    </td>
                    <td className="px-4 py-2 whitespace-nowrap text-right text-sm font-medium space-x-2">
                      {editingId === s.id ? (
                        <>
                          <button
                            onClick={() => saveEdit(s.id)}
                            className="text-green-600 hover:text-green-800"
                          >
                            <CheckCircleIcon className="w-5 h-5" />
                          </button>
                          <button
                            onClick={cancelEdit}
                            className="text-gray-400 hover:text-gray-600"
                          >
                            <XCircleIcon className="w-5 h-5" />
                          </button>
                        </>
                      ) : (
                        <button
                          onClick={() => startEdit(s)}
                          className="text-blue-600 hover:text-blue-800"
                        >
                          <PencilIcon className="w-5 h-5" />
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
  );
}
