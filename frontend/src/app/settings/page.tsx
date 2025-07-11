/* eslint-disable @typescript-eslint/no-explicit-any */
'use client';

import React, { useState, useEffect } from 'react';
import { toast } from 'react-hot-toast';
import {
  getSettings,
  updateSettings,
  resetSettings,
  cleanData,
  AppSettings,
} from '@/lib/api';
import {
  ArrowPathIcon,
  CheckCircleIcon,
  XCircleIcon,
  TrashIcon,
} from '@heroicons/react/24/outline';

// Comprehensive list of common Whisper checkpoints (OpenAI + .en + large variants)
const WHISPER_MODELS = [
  'tiny',
  'tiny.en',
  'base',
  'base.en',
  'small',
  'small.en',
  'medium',
  'medium.en',
  'large-v1',
  'large-v2',
  'large-v3',
];
const LANG_OPTIONS = [
  { code: 'ru', label: 'Russian (ru)' },
  { code: 'en', label: 'English (en)' },
  { code: 'de', label: 'German (de)' },
  { code: 'fr', label: 'French (fr)' },
  { code: 'es', label: 'Spanish (es)' },
];

export default function SettingsPage() {
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [form, setForm] = useState<AppSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [cleaning, setCleaning] = useState(false);

  // Load settings on mount
  useEffect(() => {
    let mounted = true;
    (async () => {
      try {
        const data = await getSettings();
        if (mounted) {
          // If backend returns null/empty model, fall back to first option
          const normalized = {
            ...data,
            whisper_model:
              data.whisper_model && data.whisper_model.trim() !== ''
                ? data.whisper_model
                : WHISPER_MODELS[0],
          } as AppSettings;
          setSettings(normalized);
          setForm(normalized);
        }
      } catch (err) {
        console.error('Failed to load settings', err);
        toast.error('Failed to load settings');
      }
    })();
    return () => {
      mounted = false;
    };
  }, []);

  const handleChange = (
    key: keyof AppSettings,
    value: string | number | null | boolean,
  ) => {
    if (!form) return;
    setForm({ ...form, [key]: value } as AppSettings);
  };

  const handleWhisperModelChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    if (!form) return;
    setForm({ ...form, whisper_model: e.target.value } as AppSettings);
  };

  const handleHuggingFaceTokenChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!form) return;
    setForm({ ...form, huggingface_token: e.target.value } as AppSettings);
  };

  const handleSpeakerSimilarityThresholdChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!form) return;
    setForm({ ...form, speaker_similarity: parseFloat(e.target.value) } as AppSettings);
  };

  const handleMinSpeakersChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!form) return;
    setForm({ ...form, min_speakers: parseInt(e.target.value, 10) } as AppSettings);
  };

  const handleMaxSpeakersChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!form) return;
    setForm({ ...form, max_speakers: parseInt(e.target.value, 10) } as AppSettings);
  };

  const handleSpeakerMergeMinSimChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!form) return;
    setForm({ ...form, speaker_merge_min_sim: parseFloat(e.target.value) } as AppSettings);
  };

  const handleLanguageChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    if (!form) return;
    setForm({ ...form, language: e.target.value } as AppSettings);
  };

  const handleEmotionAnalysisEnabledChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!form) return;
    setForm({ ...form, emotion_analysis_enabled: e.target.checked } as AppSettings);
  };

  const handleApply = async () => {
    if (!form) return;
    setSaving(true);
    try {
      const updated = await updateSettings({
        huggingface_token: form.huggingface_token,
        whisper_model: form.whisper_model,
        speaker_similarity: form.speaker_similarity,
        min_speakers: form.min_speakers,
        max_speakers: form.max_speakers,
        speaker_merge_min_sim: form.speaker_merge_min_sim,
        language: form.language,
        emotion_analysis_enabled: form.emotion_analysis_enabled,
      });
      setSettings(updated);
      setForm(updated);
      toast.success('Settings applied');
    } catch (err: any) {
      console.error('Apply settings error', err);
      toast.error(err?.message || 'Failed to apply settings');
    } finally {
      setSaving(false);
    }
  };

  const handleReset = async () => {
    if (!confirm('Reset settings to defaults?')) return;
    setResetting(true);
    try {
      const fresh = await resetSettings();
      setSettings(fresh);
      setForm(fresh);
      toast.success('Settings reset to defaults');
    } catch (err: any) {
      console.error('Reset settings error', err);
      toast.error(err?.message || 'Failed to reset settings');
    } finally {
      setResetting(false);
    }
  };

  const handleCleanData = async () => {
    if (!confirm('This will delete all indexed and uploaded data. Continue?')) return;
    setCleaning(true);
    try {
      const res = await cleanData();
      if (res.success) {
        // Clear upload history from localStorage
        localStorage.removeItem('call_analyzer_upload_state');
        
        // Dispatch event to notify other components/pages
        const cleanDataEvent = new CustomEvent('call_analyzer_data_cleaned');
        window.dispatchEvent(cleanDataEvent);
        
        toast.success('All data cleared');
        // refetch settings to re-enable model change
        const fresh = await getSettings();
        setSettings(fresh);
        setForm(fresh);
      } else {
        toast.error('Failed to clear data');
      }
    } catch (err: any) {
      console.error('Clean data error', err);
      toast.error(err?.message || 'Failed to clear data');
    } finally {
      setCleaning(false);
    }
  };

  if (!form) {
    return (
      <div className="flex h-full w-full items-center justify-center p-8 bg-gray-50">
        <div className="flex flex-col items-center">
          <div className="animate-spin rounded-full h-12 w-12 border-4 border-indigo-200 border-t-indigo-600 mb-4"></div>
          <p className="text-gray-500 font-medium">Loading settings...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full bg-gray-50">
      <div className="flex-1 p-4 md:p-8 lg:p-10 overflow-auto">
        <div className="max-w-3xl mx-auto w-full">
          <div className="mb-8 text-center">
            <h1 className="text-4xl font-extrabold text-transparent bg-clip-text bg-gradient-to-r from-blue-600 to-indigo-700 mb-2">Application Settings</h1>
            <p className="text-gray-500">Configure the behavior of your call analyzer application</p>
          </div>
          
          <div className="bg-white rounded-xl shadow-xl p-8 space-y-8 mb-10">
            {/* HuggingFace Token */}
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-600">
                HuggingFace Token
              </label>
              <input
                type="text"
                value={form.huggingface_token ?? ''}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => handleChange('huggingface_token', e.target.value)}
                className="w-full rounded-lg border border-gray-300 px-4 py-2.5 text-sm shadow-sm transition-all duration-200 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                placeholder="Optional: Token for Whisper large-v2, etc."
              />
              <p className="text-xs text-gray-500">
                Required for accessing certain Whisper models like large-v2/v3.
              </p>
            </div>

            {/* Whisper Model */}
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-600">
                Whisper Model Size
              </label>
              <div className={`relative ${!form.allow_model_change ? 'opacity-75' : ''}`}>
                <select
                  value={form.whisper_model ?? WHISPER_MODELS[0]}
                  onChange={(e: React.ChangeEvent<HTMLSelectElement>) => handleChange('whisper_model', e.target.value)}
                  disabled={!form.allow_model_change}
                  className={`w-full appearance-none rounded-lg border border-gray-300 px-4 py-2.5 text-sm shadow-sm transition-all duration-200 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20 disabled:bg-gray-50 ${!form.allow_model_change ? 'text-gray-500' : 'text-gray-800'}`}
                >
                  {WHISPER_MODELS.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
                <div className="pointer-events-none absolute inset-y-0 right-0 flex items-center px-2 text-gray-700">
                  <svg className="h-4 w-4 fill-current" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">
                    <path d="M9.293 12.95l.707.707L15.657 8l-1.414-1.414L10 10.828 5.757 6.586 4.343 8z" />
                  </svg>
                </div>
              </div>
              {!form.allow_model_change && (
                <p className="text-xs text-gray-500">
                  Cannot change model while data exists. Please clear data first.
                </p>
              )}
            </div>

            {/* Speaker Similarity */}
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-600">
                Speaker Similarity Threshold
              </label>
              <div className="flex items-center gap-4">
                <input
                  type="range"
                  min="0"
                  max="1"
                  step="0.05"
                  value={form.speaker_similarity ?? 0.6}
                  onChange={(e: React.ChangeEvent<HTMLInputElement>) => handleChange('speaker_similarity', parseFloat(e.target.value))}
                  disabled={!form.allow_similarity_change}
                  className={`w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-blue-600 ${!form.allow_similarity_change ? 'opacity-70' : ''}`}
                />
                <span className="text-sm font-medium w-12 text-center">{form.speaker_similarity ?? 0.6}</span>
              </div>
              <input
                type="number"
                min="0"
                max="1"
                step="0.05"
                value={form.speaker_similarity ?? 0.6}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => handleChange('speaker_similarity', parseFloat(e.target.value))}
                disabled={!form.allow_similarity_change}
                className={`w-full rounded-lg border border-gray-300 px-4 py-2.5 text-sm shadow-sm transition-all duration-200 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20 disabled:bg-gray-50 ${!form.allow_similarity_change ? 'text-gray-500' : 'text-gray-800'}`}
              />
              {!form.allow_similarity_change && (
                <p className="text-xs text-gray-500">
                  Cannot change similarity while data exists. Please clear data first.
                </p>
              )}
            </div>

            {/* Min Speakers */}
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-600">
                Minimum Speakers
              </label>
              <input
                type="number"
                min="1"
                max="10"
                step="1"
                value={form.min_speakers ?? 2}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => handleChange('min_speakers', parseInt(e.target.value, 10))}
                className="w-full rounded-lg border border-gray-300 px-4 py-2.5 text-sm shadow-sm transition-all duration-200 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
              />
              <p className="text-xs text-gray-500">
                The minimum number of speakers to detect in audio files.
              </p>
            </div>

            {/* Max Speakers */}
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-600">
                Maximum Speakers
              </label>
              <input
                type="number"
                min="1"
                max="20"
                step="1"
                value={form.max_speakers ?? 2}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => handleChange('max_speakers', parseInt(e.target.value, 10))}
                className="w-full rounded-lg border border-gray-300 px-4 py-2.5 text-sm shadow-sm transition-all duration-200 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
              />
              <p className="text-xs text-gray-500">
                The maximum number of speakers to detect in audio files.
              </p>
            </div>

            {/* Speaker Merge Minimum Similarity */}
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-600">
                Speaker Merge Minimum Similarity
              </label>
              <div className="flex items-center gap-4">
                <input
                  type="range"
                  min="0"
                  max="0.5"
                  step="0.01"
                  value={form.speaker_merge_min_sim ?? 0.05}
                  onChange={(e: React.ChangeEvent<HTMLInputElement>) => handleChange('speaker_merge_min_sim', parseFloat(e.target.value))}
                  className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-blue-600"
                />
                <span className="text-sm font-medium w-12 text-center">{form.speaker_merge_min_sim ?? 0.05}</span>
              </div>
              <input
                type="number"
                min="0"
                max="0.5"
                step="0.01"
                value={form.speaker_merge_min_sim ?? 0.05}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => handleChange('speaker_merge_min_sim', parseFloat(e.target.value))}
                className="w-full rounded-lg border border-gray-300 px-4 py-2.5 text-sm shadow-sm transition-all duration-200 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
              />
              <p className="text-xs text-gray-500">
                Minimum similarity threshold for merging speakers during clustering. Lower values allow more aggressive merging, which improves performance but may reduce accuracy.
              </p>
            </div>

            {/* Language */}
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-600">Default Language</label>
              <div className="relative">
                <select
                  value={form.language ?? 'ru'}
                  onChange={(e: React.ChangeEvent<HTMLSelectElement>) => handleChange('language', e.target.value)}
                  className="w-full appearance-none rounded-lg border border-gray-300 px-4 py-2.5 text-sm shadow-sm transition-all duration-200 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20 text-gray-800"
                >
                  {LANG_OPTIONS.map((l) => (
                    <option key={l.code} value={l.code}>
                      {l.label}
                    </option>
                  ))}
                </select>
                <div className="pointer-events-none absolute inset-y-0 right-0 flex items-center px-2 text-gray-700">
                  <svg className="h-4 w-4 fill-current" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">
                    <path d="M9.293 12.95l.707.707L15.657 8l-1.414-1.414L10 10.828 5.757 6.586 4.343 8z" />
                  </svg>
                </div>
              </div>
              <p className="text-xs text-gray-500">
                Default language for transcription.
              </p>
            </div>

            {/* Emotion Analysis Toggle */}
            <div className="space-y-2 bg-gradient-to-r from-blue-50 to-indigo-50 p-4 rounded-xl border border-blue-100">
              <div className="flex items-center justify-between">
                <label className="block text-sm font-medium text-gray-700">Enable Emotion Analysis</label>
                <div className="relative inline-block w-14 align-middle select-none">
                  <input
                    type="checkbox"
                    name="emotion_analysis_enabled"
                    id="emotion_analysis_enabled"
                    checked={form.emotion_analysis_enabled ?? true}
                    onChange={(e: React.ChangeEvent<HTMLInputElement>) => handleChange('emotion_analysis_enabled', e.target.checked)}
                    className="peer sr-only"
                  />
                  <div className="h-6 w-11 rounded-full bg-gray-200 after:absolute after:left-[2px] after:top-[2px] after:h-5 after:w-5 after:rounded-full after:border after:border-gray-300 after:bg-white after:transition-all after:content-[''] peer-checked:bg-blue-600 peer-checked:after:translate-x-full peer-checked:after:border-white peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-blue-400"></div>
                </div>
              </div>
              <p className="text-xs text-gray-600">
                When enabled, audio segments will be analyzed for emotional tone and displayed in search results.
              </p>
            </div>

            {/* Actions */}
            <div className="pt-6 mt-8 border-t border-gray-100">
              <div className="flex flex-wrap items-center gap-4">
                <button
                  onClick={handleApply}
                  disabled={saving}
                  className="inline-flex items-center rounded-lg bg-gradient-to-r from-blue-600 to-indigo-700 px-6 py-2.5 text-sm font-medium text-white shadow-md transition-all duration-200 hover:shadow-lg hover:from-blue-700 hover:to-indigo-800 disabled:opacity-60"
                >
                  {saving ? (
                    <ArrowPathIcon className="mr-2 h-5 w-5 animate-spin" />
                  ) : (
                    <CheckCircleIcon className="mr-2 h-5 w-5" />
                  )}
                  Apply Settings
                </button>

                <button
                  onClick={handleReset}
                  disabled={resetting}
                  className="inline-flex items-center rounded-lg border border-gray-300 bg-white px-6 py-2.5 text-sm font-medium text-gray-700 shadow-sm transition-all duration-200 hover:bg-gray-50 hover:shadow-md disabled:opacity-60"
                >
                  {resetting ? (
                    <ArrowPathIcon className="mr-2 h-5 w-5 animate-spin" />
                  ) : (
                    <XCircleIcon className="mr-2 h-5 w-5" />
                  )}
                  Reset to Defaults
                </button>

                <button
                  onClick={handleCleanData}
                  disabled={cleaning}
                  className="ml-auto inline-flex items-center rounded-lg border border-red-300 bg-white px-6 py-2.5 text-sm font-medium text-red-600 shadow-sm transition-all duration-200 hover:bg-red-50 hover:shadow-md disabled:opacity-60"
                >
                  {cleaning ? (
                    <ArrowPathIcon className="mr-2 h-5 w-5 animate-spin" />
                  ) : (
                    <TrashIcon className="mr-2 h-5 w-5" />
                  )}
                  Clear All Data
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
