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
      <div className="flex h-full w-full items-center justify-center p-8">
        <span className="text-gray-600">Loading settings…</span>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl space-y-8 p-6">
      <h1 className="text-2xl font-semibold text-gray-900">Application Settings</h1>

      {/* HuggingFace Token */}
      <div className="space-y-2">
        <label className="block text-sm font-medium text-gray-700">
          HuggingFace Token
        </label>
        <input
          type="text"
          value={form.huggingface_token ?? ''}
          onChange={(e) => handleChange('huggingface_token', e.target.value)}
          className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-blue-500"
          placeholder="Optional: Token for Whisper large-v2, etc."
        />
      </div>

      {/* Whisper Model */}
      <div className="space-y-2">
        <label className="block text-sm font-medium text-gray-700">
          Whisper Model Size
        </label>
        <select
          value={form.whisper_model ?? WHISPER_MODELS[0]}
          onChange={(e) => handleChange('whisper_model', e.target.value)}
          disabled={!form.allow_model_change}
          className={`w-full rounded-md border border-gray-300 px-3 py-2 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-blue-500 disabled:bg-gray-100 ${!form.allow_model_change ? 'text-gray-700' : ''}`}
        >
          {WHISPER_MODELS.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>
        {!form.allow_model_change && (
          <p className="text-xs text-gray-500">
            Cannot change model while data exists. Please clear data first.
          </p>
        )}
      </div>

      {/* Speaker Similarity */}
      <div className="space-y-2">
        <label className="block text-sm font-medium text-gray-700">
          Speaker Similarity Threshold
        </label>
        <input
          type="number"
          min="0"
          max="1"
          step="0.05"
          value={form.speaker_similarity ?? 0.6}
          onChange={(e: React.ChangeEvent<HTMLInputElement>) => handleChange('speaker_similarity', parseFloat(e.target.value))}
          disabled={!form.allow_similarity_change}
          className={`w-full rounded-md border border-gray-300 px-3 py-2 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-blue-500 disabled:bg-gray-100 ${!form.allow_similarity_change ? 'text-gray-700' : ''}`}
        />
        {!form.allow_similarity_change && (
          <p className="text-xs text-gray-500">
            Cannot change similarity while data exists. Please clear data first.
          </p>
        )}
      </div>

      {/* Min Speakers */}
      <div className="space-y-2">
        <label className="block text-sm font-medium text-gray-700">
          Minimum Speakers
        </label>
        <input
          type="number"
          min="1"
          max="10"
          step="1"
          value={form.min_speakers ?? 2}
          onChange={(e: React.ChangeEvent<HTMLInputElement>) => handleChange('min_speakers', parseInt(e.target.value, 10))}
          className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-blue-500"
        />
      </div>

      {/* Max Speakers */}
      <div className="space-y-2">
        <label className="block text-sm font-medium text-gray-700">
          Maximum Speakers
        </label>
        <input
          type="number"
          min="1"
          max="20"
          step="1"
          value={form.max_speakers ?? 2}
          onChange={(e: React.ChangeEvent<HTMLInputElement>) => handleChange('max_speakers', parseInt(e.target.value, 10))}
          className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-blue-500"
        />
      </div>

      {/* Language */}
      <div className="space-y-2">
        <label className="block text-sm font-medium text-gray-700">Default Language</label>
        <select
          value={form.language ?? 'ru'}
          onChange={(e: React.ChangeEvent<HTMLSelectElement>) => handleChange('language', e.target.value)}
          className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-blue-500"
        >
          {LANG_OPTIONS.map((l) => (
            <option key={l.code} value={l.code}>
              {l.label}
            </option>
          ))}
        </select>
      </div>

      {/* Emotion Analysis Toggle */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <label className="block text-sm font-medium text-gray-700">Enable Emotion Analysis</label>
          <div className="relative inline-block w-12 align-middle select-none">
            <input
              type="checkbox"
              name="emotion_analysis_enabled"
              id="emotion_analysis_enabled"
              checked={form.emotion_analysis_enabled ?? true}
              onChange={(e: React.ChangeEvent<HTMLInputElement>) => handleChange('emotion_analysis_enabled', e.target.checked)}
              className="absolute block w-6 h-6 bg-white border-2 rounded-full appearance-none cursor-pointer checked:right-0 checked:border-blue-500 peer"
            />
            <label
              htmlFor="emotion_analysis_enabled"
              className="block h-6 overflow-hidden bg-gray-300 rounded-full cursor-pointer peer-checked:bg-blue-500"
            ></label>
          </div>
        </div>
        <p className="text-xs text-gray-500">
          When enabled, audio segments will be analyzed for emotional tone and displayed in search results.
        </p>
      </div>

      {/* Actions */}
      <div className="flex items-center space-x-4">
        <button
          onClick={handleApply}
          disabled={saving}
          className="inline-flex items-center rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-blue-700 disabled:opacity-50"
        >
          {saving ? (
            <ArrowPathIcon className="mr-2 h-5 w-5 animate-spin" />
          ) : (
            <CheckCircleIcon className="mr-2 h-5 w-5" />
          )}
          Apply
        </button>

        <button
          onClick={handleReset}
          disabled={resetting}
          className="inline-flex items-center rounded-md border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 shadow-sm hover:bg-gray-50 disabled:opacity-50"
        >
          {resetting ? (
            <ArrowPathIcon className="mr-2 h-5 w-5 animate-spin" />
          ) : (
            <XCircleIcon className="mr-2 h-5 w-5" />
          )}
          Reset to defaults
        </button>

        <button
          onClick={handleCleanData}
          disabled={cleaning}
          className="ml-auto inline-flex items-center rounded-md border border-red-300 px-4 py-2 text-sm font-medium text-red-600 shadow-sm hover:bg-red-50 disabled:opacity-50"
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
  );
}
