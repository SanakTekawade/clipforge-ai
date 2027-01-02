import {
  CheckCircle2,
  Copy,
  Cpu,
  KeyRound,
  Link2,
  Loader2,
  Save,
  Settings,
  ShieldCheck,
  Unlink,
  XCircle,
  Youtube,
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
  YouTubeAuthStatus,
  GeminiQuotaSnapshot,
  YouTubeUploadRecord,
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

  // YouTube OAuth auto-upload state
  const [ytStatus, setYtStatus] = useState<YouTubeAuthStatus | null>(null)
  const [ytClientId, setYtClientId] = useState('')
  const [ytClientSecret, setYtClientSecret] = useState('')
  const [ytRawJson, setYtRawJson] = useState('')
  const [ytBusy, setYtBusy] = useState(false)
  const [ytMsg, setYtMsg] = useState('')
  const [ytErr, setYtErr] = useState('')
  const [quota, setQuota] = useState<GeminiQuotaSnapshot | null>(null)
  const [uploads, setUploads] = useState<YouTubeUploadRecord[]>([])

  const loadQuotaAndUploads = () => {
    api.getGeminiQuota().then(setQuota).catch(() => {})
    api.listYouTubeUploads(20).then(setUploads).catch(() => {})
  }

  const handleResumeQuota = async () => {
    try {
      const r = await api.resumeGeminiQuota()
      setQuota(r.quota)
      setSavedMsg(`Resumed ${r.resumed_projects.length} paused job(s).`)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to resume')
    }
  }

  const loadYtStatus = () => {
    api
      .getYouTubeStatus()
      .then((s) => setYtStatus(s))
      .catch(() => {})
  }

  useEffect(() => {
    loadYtStatus()
    loadQuotaAndUploads()
    const onMsg = (e: MessageEvent) => {
      if (e.data && e.data.type === 'youtube_connected') {
        loadYtStatus()
        setYtMsg('YouTube channel connected successfully!')
      }
    }
    window.addEventListener('message', onMsg)
    return () => window.removeEventListener('message', onMsg)
  }, [])

  const handleSaveYtClient = async () => {
    setYtBusy(true)
    setYtErr('')
    setYtMsg('')
    try {
      const s = await api.saveYouTubeClient({
        client_id: ytClientId.trim(),
        client_secret: ytClientSecret.trim(),
        raw_json: ytRawJson.trim(),
      })
      setYtStatus(s)
      setYtClientId('')
      setYtClientSecret('')
      setYtRawJson('')
      setYtMsg('OAuth credentials saved locally (never uploaded to GitHub).')
    } catch (e) {
      setYtErr(e instanceof Error ? e.message : 'Failed to save credentials')
    } finally {
      setYtBusy(false)
    }
  }

  const handleConnectYt = async () => {
    setYtBusy(true)
    setYtErr('')
    setYtMsg('')
    try {
      const { auth_url } = await api.connectYouTube()
      window.open(auth_url, 'clipforge_yt_oauth', 'width=540,height=680')
      setYtMsg('Complete Google sign-in in the popup window. Click Refresh if needed.')
    } catch (e) {
      setYtErr(e instanceof Error ? e.message : 'Failed to start YouTube sign-in')
    } finally {
      setYtBusy(false)
    }
  }

  const handleDisconnectYt = async () => {
    setYtBusy(true)
    setYtErr('')
    try {
      const s = await api.disconnectYouTube(false)
      setYtStatus(s)
      setYtMsg('Disconnected YouTube channel.')
    } catch (e) {
      setYtErr(e instanceof Error ? e.message : 'Failed to disconnect')
    } finally {
      setYtBusy(false)
    }
  }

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
                <span className="text-xs text-zinc-400">Render Speed Preset</span>
                <select
                  value={prefs.render_preset || 'balanced'}
                  onChange={(e) =>
                    setPrefs({
                      ...prefs,
                      render_preset: e.target.value as 'fast' | 'balanced' | 'quality',
                    })
                  }
                  className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                >
                  <option value="fast">Fast (Quickest render)</option>
                  <option value="balanced">Balanced (Recommended)</option>
                  <option value="quality">Quality (Best sharpness)</option>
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

      {/* YouTube Shorts Auto-Upload Integration */}
      <section className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-bold text-white flex items-center gap-2 text-base">
            <Youtube className="w-5 h-5 text-red-500" />
            YouTube Shorts Auto-Upload
          </h2>
          <span
            className={`px-2.5 py-1 rounded-full text-xs font-semibold ${
              ytStatus?.connected
                ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                : ytStatus?.client_configured
                ? 'bg-purple-500/15 text-purple-200 border border-purple-500/30'
                : 'bg-zinc-700/30 text-zinc-400 border border-zinc-600/40'
            }`}
          >
            {ytStatus?.connected
              ? `Connected: ${ytStatus.channel_title}`
              : ytStatus?.client_configured
              ? 'Credentials saved — ready to connect'
              : 'Not connected'}
          </span>
        </div>

        <p className="text-xs text-zinc-400 leading-relaxed">
          Connect your YouTube channel via official Google OAuth 2.0 to upload generated clips straight to YouTube Shorts with AI titles, descriptions, and hashtags. Tokens stay strictly local in <code className="text-zinc-200">data/youtube_auth.json</code> (gitignored).
        </p>

        {/* Copyable Redirect URI */}
        <div className="rounded-xl bg-[#07090F] border border-white/[0.08] p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="min-w-0">
            <div className="text-[10px] uppercase tracking-wider text-zinc-500 font-semibold">
              Authorized Redirect URI (add this in Google Cloud Console)
            </div>
            <code className="text-purple-300 break-all">
              {ytStatus?.redirect_uri || 'http://127.0.0.1:8000/api/youtube/oauth/callback'}
            </code>
          </div>
          <button
            type="button"
            onClick={() =>
              navigator.clipboard.writeText(
                ytStatus?.redirect_uri || 'http://127.0.0.1:8000/api/youtube/oauth/callback',
              )
            }
            className="px-3 py-1.5 rounded-lg bg-white/[0.06] hover:bg-white/[0.12] text-zinc-200 flex items-center gap-1 shrink-0"
          >
            <Copy className="w-3 h-3" /> Copy URI
          </button>
        </div>

        <details className="rounded-xl bg-white/[0.02] border border-white/[0.06] p-3 text-xs text-zinc-400">
          <summary className="cursor-pointer font-semibold text-zinc-200">
            Quick 4-step Google Cloud setup (takes ~3 min, free)
          </summary>
          <ol className="list-decimal list-inside space-y-1 mt-2 leading-relaxed">
            <li>Open Google Cloud Console → create a project → enable <b>YouTube Data API v3</b>.</li>
            <li>Configure <b>OAuth consent screen</b> (External → add your Gmail as a Test User).</li>
            <li>Go to <b>Credentials → Create Credentials → OAuth client ID → Web application</b>.</li>
            <li>Paste the Redirect URI above into <b>Authorized redirect URIs</b>, then copy the Client ID &amp; Client Secret below (or paste the downloaded JSON).</li>
          </ol>
        </details>

        {ytStatus?.connected ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-emerald-500/10 border border-emerald-500/25 p-3.5">
            <div className="flex items-center gap-3">
              {ytStatus.channel_thumbnail && (
                <img src={ytStatus.channel_thumbnail} alt="" className="w-9 h-9 rounded-full" />
              )}
              <div>
                <div className="text-sm font-bold text-white">{ytStatus.channel_title}</div>
                <div className="text-[11px] text-emerald-300">Ready for 1-click YouTube Shorts upload</div>
              </div>
            </div>
            <button
              type="button"
              disabled={ytBusy}
              onClick={handleDisconnectYt}
              className="px-3.5 py-2 rounded-xl bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/30 text-xs font-semibold text-rose-200 flex items-center gap-1.5"
            >
              <Unlink className="w-3.5 h-3.5" /> Disconnect
            </button>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="grid sm:grid-cols-2 gap-3">
              <input
                value={ytClientId}
                onChange={(e) => setYtClientId(e.target.value)}
                placeholder={
                  ytStatus?.client_configured
                    ? `Saved: ${ytStatus.client_id_preview}`
                    : 'Google OAuth Client ID'
                }
                className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
              />
              <input
                type="password"
                value={ytClientSecret}
                onChange={(e) => setYtClientSecret(e.target.value)}
                placeholder="Google OAuth Client Secret"
                className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
              />
            </div>
            <textarea
              rows={2}
              value={ytRawJson}
              onChange={(e) => setYtRawJson(e.target.value)}
              placeholder="Or paste entire client_secret_*.json content here..."
              className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white font-mono"
            />
            <div className="flex flex-wrap gap-2.5">
              <button
                type="button"
                disabled={ytBusy || (!ytRawJson.trim() && (!ytClientId.trim() || !ytClientSecret.trim()))}
                onClick={handleSaveYtClient}
                className="px-4 py-2 rounded-xl bg-white/[0.08] hover:bg-white/[0.14] border border-white/[0.1] text-xs font-semibold text-white disabled:opacity-40"
              >
                Save Credentials
              </button>
              <button
                type="button"
                disabled={ytBusy || !ytStatus?.client_configured}
                onClick={handleConnectYt}
                className="px-4 py-2 rounded-xl bg-red-600 hover:bg-red-500 text-xs font-bold text-white flex items-center gap-1.5 disabled:opacity-40"
              >
                <Link2 className="w-3.5 h-3.5" /> Connect YouTube Channel
              </button>
              <button
                type="button"
                onClick={loadYtStatus}
                className="px-3 py-2 rounded-xl bg-white/[0.04] hover:bg-white/[0.08] text-xs text-zinc-300"
              >
                Refresh Status
              </button>
            </div>
          </div>
        )}

        {ytMsg && (
          <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/30 p-3 text-xs text-emerald-200">
            {ytMsg}
          </div>
        )}
        {ytErr && (
          <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-3 text-xs text-rose-200">
            {ytErr}
          </div>
        )}

        {uploads.length > 0 && (
          <div className="pt-3 border-t border-white/[0.06] space-y-2">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-bold text-zinc-300">Recent YouTube Upload History</h3>
              <button type="button" onClick={loadQuotaAndUploads} className="text-[11px] text-purple-300 hover:text-purple-200">
                Refresh
              </button>
            </div>
            <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
              {uploads.map((u) => (
                <div key={u.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl bg-[#07090F] border border-white/[0.06] text-xs">
                  <div className="min-w-0 flex-1">
                    <div className="text-zinc-100 font-semibold truncate">{u.title}</div>
                    <div className="text-[10px] text-zinc-500">
                      {u.privacy_status.toUpperCase()}
                      {u.publish_at ? ` · Scheduled: ${new Date(u.publish_at).toLocaleString()}` : ''}
                      {u.error ? ` · ${u.error}` : ''}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                      u.status === 'completed'
                        ? 'bg-emerald-500/15 text-emerald-300'
                        : u.status === 'failed'
                        ? 'bg-rose-500/15 text-rose-300'
                        : 'bg-purple-500/20 text-purple-200'
                    }`}>
                      {u.status === 'uploading' ? `${Math.round(u.progress)}%` : u.status}
                    </span>
                    {u.url && (
                      <a href={u.url} target="_blank" rel="noreferrer" className="text-[11px] text-purple-300 hover:underline">
                        Open ↗
                      </a>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Gemini API Quota & Queue Status */}
      {quota && (
        <section className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-6 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-bold text-white text-base">Gemini API Quota &amp; Queue ({quota.date_key})</h2>
            {quota.is_paused ? (
              <button
                type="button"
                onClick={handleResumeQuota}
                className="px-3.5 py-1.5 rounded-xl bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-xs font-bold text-amber-200"
              >
                Resume Paused Jobs Now
              </button>
            ) : (
              <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                Queue Healthy
              </span>
            )}
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 text-xs">
            {[
              { label: 'API Requests', val: quota.requests },
              { label: 'Cache Hits Saved', val: quota.cache_hits },
              { label: '429 Rate Limits', val: quota.errors_429 },
              { label: '503 Retries', val: quota.errors_503 },
              { label: 'Active / Waiting', val: `${quota.active_calls} / ${quota.waiting_calls}` },
            ].map(({ label, val }) => (
              <div key={label} className="p-3 rounded-xl bg-white/[0.03] border border-white/[0.05]">
                <div className="text-[11px] text-zinc-400">{label}</div>
                <div className="text-lg font-extrabold text-white mt-0.5 tabular-nums">{val}</div>
              </div>
            ))}
          </div>
          {quota.is_paused && (
            <p className="text-xs text-amber-200">
              Daily quota cooldown active — auto-resumes in ~{Math.max(1, Math.round(quota.resume_in_seconds / 60))} min. {quota.last_error}
            </p>
          )}
        </section>
      )}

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
