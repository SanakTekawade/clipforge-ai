import {
  CheckCircle2,
  Cpu,
  KeyRound,
  Loader2,
  Save,
  Settings,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api'
import type {
  AppPreferences,
  AspectRatio,
  LayoutMode,
  SettingsResponse,
  VerifyGeminiResult,
  VideoQuality,
} from '../types'

interface SettingsPageProps {
  settings: SettingsResponse | null
  onSettingsUpdated: (s: SettingsResponse) => void
}

export function SettingsPage({ settings, onSettingsUpdated }: SettingsPageProps) {
  const [apiKeyInput, setApiKeyInput] = useState('')
  const [model, setModel] = useState(settings?.gemini_model || 'gemini-helium')
  const [prefs, setPrefs] = useState<AppPreferences | null>(settings?.preferences || null)
  const [verifying, setVerifying] = useState(false)
  const [verifyRes, setVerifyRes] = useState<VerifyGeminiResult | null>(null)
  const [saving, setSaving] = useState(false)
  const [savedMsg, setSavedMsg] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    if (settings) {
      setModel(settings.gemini_model)
      setPrefs(settings.preferences)
    }
  }, [settings])

  const handleVerify = async () => {
    setVerifying(true)
    setVerifyRes(null)
    setError('')
    try {
      const res = await api.verifyGemini({
        gemini_api_key: apiKeyInput.trim() || undefined,
        gemini_model: model.trim() || undefined,
      })
      setVerifyRes(res)
      if (res.ok && !res.model_available && res.suggested_model) {
        setModel(res.suggested_model)
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Verification failed')
    } finally {
      setVerifying(false)
    }
  }

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault()
    setSaving(true)
    setSavedMsg('')
    setError('')
    try {
      const updated = await api.saveSettings({
        gemini_api_key: apiKeyInput.trim() ? apiKeyInput.trim() : undefined,
        gemini_model: model.trim(),
        preferences: prefs || undefined,
      })
      onSettingsUpdated(updated)
      setApiKeyInput('')
      setSavedMsg('Settings saved to local .env & database.')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to save settings')
    } finally {
      setSaving(false)
    }
  }

  const hw = settings?.hardware
  const modelChoices = Array.from(
    new Set([
      ...(verifyRes?.available_models || []),
      ...(settings?.recommended_models || []),
      model,
    ]),
  ).filter(Boolean)

  return (
    <div className="max-w-4xl mx-auto space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl sm:text-3xl font-extrabold text-white flex items-center gap-2.5">
          <Settings className="w-7 h-7 text-purple-400" />
          Settings & System Health
        </h1>
        <p className="text-sm text-zinc-400 mt-1">
          Configure your Gemini API key securely in the backend `.env` file and tune GPU processing defaults.
        </p>
      </div>

      <form onSubmit={handleSave} className="space-y-6">
        {/* Gemini API Configuration */}
        <section className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-6 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-bold text-white flex items-center gap-2 text-base">
              <KeyRound className="w-4 h-4 text-purple-400" />
              Google Gemini API
            </h2>
            <span
              className={`px-2.5 py-1 rounded-full text-xs font-semibold ${
                settings?.gemini_configured
                  ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                  : 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
              }`}
            >
              {settings?.gemini_configured
                ? `Configured (${settings.gemini_key_preview})`
                : 'Not configured'}
            </span>
          </div>

          <p className="text-xs text-zinc-400 flex items-center gap-1.5">
            <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
            Your key is stored only in the backend <code className="text-zinc-200">.env</code> file and is never exposed to frontend code.
          </p>

          <label className="block space-y-1.5">
            <span className="text-xs font-semibold text-zinc-300">
              GEMINI_API_KEY (leave blank to keep existing key)
            </span>
            <input
              type="password"
              value={apiKeyInput}
              onChange={(e) => setApiKeyInput(e.target.value)}
              placeholder={
                settings?.gemini_configured
                  ? `Saved: ${settings.gemini_key_preview}`
                  : 'Paste your Gemini API key from aistudio.google.com/apikey'
              }
              className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3.5 py-2.5 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-purple-500/60"
            />
          </label>

          <div className="grid sm:grid-cols-3 gap-3 items-end">
            <label className="sm:col-span-2 block space-y-1.5">
              <span className="text-xs font-semibold text-zinc-300">
                Gemini Model (for video & audio analysis)
              </span>
              <input
                list="gemini-models"
                value={model}
                onChange={(e) => setModel(e.target.value)}
                className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3.5 py-2.5 text-sm text-white"
              />
              <datalist id="gemini-models">
                {modelChoices.map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
            </label>
            <button
              type="button"
              onClick={handleVerify}
              disabled={verifying}
              className="px-4 py-2.5 rounded-xl bg-white/[0.07] hover:bg-white/[0.12] border border-white/[0.1] text-xs font-semibold text-white flex items-center justify-center gap-2 disabled:opacity-50"
            >
              {verifying ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  Checking...
                </>
              ) : (
                'Verify Key & Model'
              )}
            </button>
          </div>

          {verifyRes && (
            <div
              className={`rounded-xl p-3.5 text-xs flex items-start gap-2.5 border ${
                verifyRes.ok && verifyRes.model_available
                  ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-200'
                  : verifyRes.ok
                  ? 'bg-amber-500/10 border-amber-500/30 text-amber-200'
                  : 'bg-rose-500/10 border-rose-500/30 text-rose-200'
              }`}
            >
              {verifyRes.ok ? (
                <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              ) : (
                <XCircle className="w-4 h-4 shrink-0 mt-0.5" />
              )}
              <div>
                <div className="font-semibold">{verifyRes.message}</div>
                {verifyRes.available_models?.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {verifyRes.available_models.slice(0, 8).map((m) => (
                      <button
                        type="button"
                        key={m}
                        onClick={() => setModel(m)}
                        className={`px-2 py-0.5 rounded-md text-[10px] font-mono border ${
                          model === m
                            ? 'bg-purple-600/40 border-purple-400 text-white'
                            : 'bg-black/30 border-white/10 text-zinc-300 hover:bg-white/10'
                        }`}
                      >
                        {m}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </section>

        {/* Processing Defaults */}
        {prefs && (
          <section className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-6 space-y-4">
            <h2 className="font-bold text-white text-base">Default Processing Preferences</h2>
            <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <label className="block space-y-1">
                <span className="text-xs text-zinc-400">Default Quality</span>
                <select
                  value={prefs.default_quality}
                  onChange={(e) =>
                    setPrefs({ ...prefs, default_quality: e.target.value as VideoQuality })
                  }
                  className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                >
                  <option value="720p">720p</option>
                  <option value="1080p">1080p</option>
                  <option value="4k">4K</option>
                </select>
              </label>

              <label className="block space-y-1">
                <span className="text-xs text-zinc-400">Default Aspect</span>
                <select
                  value={prefs.default_aspect_ratio}
                  onChange={(e) =>
                    setPrefs({ ...prefs, default_aspect_ratio: e.target.value as AspectRatio })
                  }
                  className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                >
                  <option value="9:16">9:16</option>
                  <option value="16:9">16:9</option>
                  <option value="1:1">1:1</option>
                  <option value="original">Original</option>
                </select>
              </label>

              <label className="block space-y-1">
                <span className="text-xs text-zinc-400">Default Reframing</span>
                <select
                  value={prefs.default_layout}
                  onChange={(e) =>
                    setPrefs({ ...prefs, default_layout: e.target.value as LayoutMode })
                  }
                  className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                >
                  <option value="smart_crop">Smart Face Track</option>
                  <option value="blur">Blurred Background</option>
                  <option value="crop">Center Crop</option>
                  <option value="original">Original</option>
                </select>
              </label>

              <label className="block space-y-1">
                <span className="text-xs text-zinc-400">Whisper Model</span>
                <select
                  value={prefs.whisper_model}
                  onChange={(e) => setPrefs({ ...prefs, whisper_model: e.target.value })}
                  className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                >
                  <option value="tiny">Tiny</option>
                  <option value="base">Base (Recommended)</option>
                  <option value="small">Small</option>
                  <option value="medium">Medium</option>
                </select>
              </label>
            </div>

            <div className="flex flex-wrap gap-5 pt-2 text-xs text-zinc-200">
              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={prefs.use_gpu}
                  onChange={(e) => setPrefs({ ...prefs, use_gpu: e.target.checked })}
                  className="accent-purple-500 w-4 h-4"
                />
                Use NVIDIA GPU acceleration (NVENC / CUDA)
              </label>
              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={prefs.cache_enabled}
                  onChange={(e) => setPrefs({ ...prefs, cache_enabled: e.target.checked })}
                  className="accent-purple-500 w-4 h-4"
                />
                Cache Gemini analysis & transcripts in SQLite (saves API cost)
              </label>
              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={prefs.enable_subtitles}
                  onChange={(e) => setPrefs({ ...prefs, enable_subtitles: e.target.checked })}
                  className="accent-purple-500 w-4 h-4"
                />
                Enable animated captions by default
              </label>
            </div>
          </section>
        )}

        {savedMsg && (
          <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/30 p-3 text-sm text-emerald-200">
            {savedMsg}
          </div>
        )}
        {error && (
          <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-3 text-sm text-rose-200">
            {error}
          </div>
        )}

        <button
          type="submit"
          disabled={saving}
          className="glow-btn px-6 py-3 rounded-xl text-sm font-bold text-white flex items-center gap-2 disabled:opacity-60"
        >
          {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
          Save Settings
        </button>
      </form>

      {/* Hardware Diagnostics */}
      {hw && (
        <section className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-6 space-y-4">
          <h2 className="font-bold text-white flex items-center gap-2 text-base">
            <Cpu className="w-4 h-4 text-purple-400" />
            Detected Hardware & Engine Status
          </h2>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
            {[
              {
                label: 'NVIDIA GPU',
                ok: hw.gpu.available,
                val: hw.gpu.available ? `${hw.gpu.name} (${hw.gpu.vram})` : 'CPU mode',
              },
              {
                label: 'FFmpeg NVENC',
                ok: hw.nvenc_available,
                val: hw.nvenc_available ? 'Hardware H.264 Ready' : 'Using CPU libx264',
              },
              {
                label: 'FFmpeg + libass',
                ok: hw.ffmpeg_available && hw.libass_available,
                val: hw.ffmpeg_available
                  ? `Ready (libass: ${hw.libass_available ? 'Yes' : 'No'})`
                  : 'Not found',
              },
              {
                label: 'Faster-Whisper',
                ok: hw.whisper_available,
                val: hw.whisper_available
                  ? `Installed (${hw.whisper_device.toUpperCase()})`
                  : 'Not installed',
              },
              {
                label: 'yt-dlp Importer',
                ok: hw.yt_dlp_available,
                val: hw.yt_dlp_available
                  ? `v${hw.yt_dlp_version} (JS: ${hw.js_runtime.join(', ') || 'none'})`
                  : 'Not installed',
              },
              {
                label: 'Python Runtime',
                ok: true,
                val: `Python ${hw.python_version}`,
              },
            ].map(({ label, ok, val }) => (
              <div
                key={label}
                className="p-3.5 rounded-xl bg-white/[0.025] border border-white/[0.06]"
              >
                <div className="flex items-center justify-between mb-1">
                  <span className="text-zinc-400 font-medium">{label}</span>
                  <span
                    className={`w-2 h-2 rounded-full ${
                      ok ? 'bg-emerald-400' : 'bg-amber-400'
                    }`}
                  />
                </div>
                <div className="text-zinc-100 font-semibold truncate">{val}</div>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
