import { Gamepad2, Link2, Loader2, Sparkles, Wand2, Scissors, Subtitles } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { UploadDropzone } from '../components/UploadDropzone'
import type {
  AppPreferences,
  AspectRatio,
  GamingSettings,
  LayoutMode,
  PageId,
  Project,
  SubtitleStyle,
  UrlValidationResult,
  VideoQuality,
} from '../types'
import { formatTime, isYouTubeUrl } from '../utils'

interface CreateClipsPageProps {
  preferences?: AppPreferences
  geminiConfigured: boolean
  onProjectCreated: (project: Project) => void
  onNavigate: (page: PageId) => void
}

const DEFAULT_FOCUS =
  'Find the most engaging and potentially viral moments in this video. Focus on surprising celebrity revelations, emotional reactions, controversial opinions, personal secrets, relationships, wealth, business success and funny moments. Select clips with a powerful opening hook, complete context and a satisfying ending. Prioritize moments suitable for YouTube Shorts, Instagram Reels and Facebook Reels.'

export function CreateClipsPage({
  preferences,
  geminiConfigured,
  onProjectCreated,
  onNavigate,
}: CreateClipsPageProps) {
  const [sourceMode, setSourceMode] = useState<'youtube' | 'batch' | 'upload'>('youtube')
  const [url, setUrl] = useState('')
  const [batchUrls, setBatchUrls] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<UrlValidationResult | null>(null)
  const [validating, setValidating] = useState(false)

  const [maxClips, setMaxClips] = useState(10)
  const [durationPreset, setDurationPreset] = useState<'15-30' | '30-45' | '30-60' | '60-90' | 'custom'>('30-60')
  const [customMin, setCustomMin] = useState(20)
  const [customMax, setCustomMax] = useState(50)
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>(preferences?.default_aspect_ratio || '9:16')
  const [layout, setLayout] = useState<LayoutMode>(preferences?.default_layout || 'smart_crop')
  const [quality, setQuality] = useState<VideoQuality>(preferences?.default_quality || '1080p')
  const [whisperModel, setWhisperModel] = useState(preferences?.whisper_model || 'base')
  const [analysisMode, setAnalysisMode] = useState<'fast' | 'visual'>('fast')
  const [focusPrompt, setFocusPrompt] = useState(DEFAULT_FOCUS)
  const [silenceRemoval, setSilenceRemoval] = useState(preferences?.enable_silence_removal ?? false)

  // Optional Gaming Facecam Mode (OFF by default — leaves normal workflow untouched)
  const [gamingMode, setGamingMode] = useState(false)
  const [gamingSettings, setGamingSettings] = useState<GamingSettings>({
    auto_detect_facecam: true,
    auto_track_gameplay: true,
    facecam_position: 'top',
    facecam_size_pct: 30,
    gameplay_size_pct: 70,
    manual_facecam_corner: 'auto',
    gameplay_crop_x: 0.5,
    gameplay_crop_y: 0.5,
    subtitle_position: 'auto',
    action_detection: true,
    reaction_detection: true,
    smart_viral_selection: true,
    auto_reframing: true,
    animated_captions: true,
    preview_before_export: true,
  })

  const [subStyle, setSubStyle] = useState<SubtitleStyle>(
    preferences?.subtitle_style || {
      enabled: true,
      font: 'Arial Black',
      font_size: 56,
      primary_color: '#FFFFFF',
      highlight_color: '#A855F7',
      outline_color: '#000000',
      outline_width: 4,
      shadow_size: 2,
      bg_box: false,
      bg_opacity: 55,
      uppercase: true,
      position: 'auto',
      position_pct: 76,
      x_pct: 50,
      words_per_line: 3,
      highlight_keywords: true,
    },
  )

  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const handleValidate = async () => {
    if (!url.trim()) return
    setValidating(true)
    setError('')
    setPreview(null)
    try {
      const res = await api.validateUrl(url.trim())
      setPreview(res)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to validate YouTube URL')
    } finally {
      setValidating(false)
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    if (!geminiConfigured) {
      setError('GEMINI_API_KEY is not configured. Add it in Settings first.')
      return
    }
    if (sourceMode === 'youtube' && !isYouTubeUrl(url)) {
      setError('Please enter a valid YouTube video URL.')
      return
    }
    if (sourceMode === 'batch' && !batchUrls.trim()) {
      setError('Paste one or more YouTube video URLs (one per line).')
      return
    }
    if (sourceMode === 'upload' && !file) {
      setError('Please select or drop a video file to upload.')
      return
    }

    let minD = 30
    let maxD = 60
    if (durationPreset === 'custom') {
      minD = Math.max(5, customMin)
      maxD = Math.max(minD + 5, customMax)
    } else {
      const parts = durationPreset.split('-').map(Number)
      minD = parts[0]
      maxD = parts[1]
    }

    if (sourceMode === 'batch') {
      setSubmitting(true)
      try {
        const res = await api.createBatchProjects({
          urls: batchUrls,
          max_clips: maxClips,
          min_duration: minD,
          max_duration: maxD,
          aspect_ratio: aspectRatio,
          layout,
          quality,
          focus_prompt: focusPrompt,
          enable_subtitles: subStyle.enabled,
          silence_removal: silenceRemoval,
          whisper_model: whisperModel,
          analysis_mode: analysisMode,
          subtitle_style: subStyle,
          gaming_mode: gamingMode,
          gaming_settings: gamingMode ? gamingSettings : {},
        })
        if (res.projects[0]) onProjectCreated(res.projects[0])
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Batch creation failed')
      } finally {
        setSubmitting(false)
      }
      return
    }

    const fd = new FormData()
    if (sourceMode === 'upload' && file) {
      fd.append('file', file)
    } else {
      fd.append('url', url.trim())
      if (preview?.title) fd.append('title', preview.title)
    }
    fd.append('max_clips', String(maxClips))
    fd.append('min_duration', String(minD))
    fd.append('max_duration', String(maxD))
    fd.append('aspect_ratio', aspectRatio)
    fd.append('layout', layout)
    fd.append('quality', quality)
    fd.append('focus_prompt', focusPrompt)
    fd.append('enable_subtitles', String(subStyle.enabled))
    fd.append('silence_removal', String(silenceRemoval))
    fd.append('whisper_model', whisperModel)
    fd.append('analysis_mode', analysisMode)
    fd.append('subtitle_style', JSON.stringify(subStyle))
    fd.append('gaming_mode', String(gamingMode))
    if (gamingMode) {
      fd.append('gaming_settings', JSON.stringify(gamingSettings))
    }

    setSubmitting(true)
    try {
      const proj = await api.createProject(fd)
      onProjectCreated(proj)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start processing')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="max-w-5xl mx-auto animate-fade-in">
      <div className="mb-6">
        <h1 className="text-2xl sm:text-3xl font-extrabold text-white flex items-center gap-2.5">
          <Sparkles className="w-7 h-7 text-purple-400" />
          Create Viral Clips
        </h1>
        <p className="text-sm text-zinc-400 mt-1">
          Configure AI viral detection, speaker tracking, silence removal, and animated captions.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-6">
        {/* Source Selection */}
        <section className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-6 space-y-4">
          <div className="flex items-center gap-2 p-1 rounded-xl bg-black/40 border border-white/[0.06] w-fit">
            <button
              type="button"
              onClick={() => setSourceMode('youtube')}
              className={`px-4 py-2 rounded-lg text-xs font-semibold transition-all ${
                sourceMode === 'youtube'
                  ? 'bg-purple-600 text-white shadow'
                  : 'text-zinc-400 hover:text-white'
              }`}
            >
              YouTube Link
            </button>
            <button
              type="button"
              onClick={() => setSourceMode('batch')}
              className={`px-4 py-2 rounded-lg text-xs font-semibold transition-all ${
                sourceMode === 'batch'
                  ? 'bg-purple-600 text-white shadow'
                  : 'text-zinc-400 hover:text-white'
              }`}
            >
              Batch YouTube URLs
            </button>
            <button
              type="button"
              onClick={() => setSourceMode('upload')}
              className={`px-4 py-2 rounded-lg text-xs font-semibold transition-all ${
                sourceMode === 'upload'
                  ? 'bg-purple-600 text-white shadow'
                  : 'text-zinc-400 hover:text-white'
              }`}
            >
              Upload Video File
            </button>
          </div>

          {sourceMode === 'youtube' ? (
            <div className="space-y-3">
              <div className="flex gap-2.5">
                <div className="flex items-center gap-2.5 flex-1 rounded-xl bg-[#07090F] border border-white/[0.1] px-3.5 py-3 focus-within:border-purple-500/60">
                  <Link2 className="w-4 h-4 text-purple-400 shrink-0" />
                  <input
                    type="url"
                    value={url}
                    onChange={(e) => {
                      setUrl(e.target.value)
                      setPreview(null)
                    }}
                    placeholder="https://www.youtube.com/watch?v=..."
                    className="w-full bg-transparent text-sm text-white placeholder-zinc-500 focus:outline-none"
                  />
                </div>
                <button
                  type="button"
                  onClick={handleValidate}
                  disabled={validating || !url.trim()}
                  className="px-4 py-3 rounded-xl bg-white/[0.06] hover:bg-white/[0.1] border border-white/[0.1] text-xs font-semibold text-white disabled:opacity-50"
                >
                  {validating ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Inspect'}
                </button>
              </div>
              {preview && (
                <div className="flex items-center gap-4 p-3 rounded-xl bg-emerald-500/5 border border-emerald-500/25">
                  {preview.thumbnail && (
                    <img
                      src={preview.thumbnail}
                      alt=""
                      className="w-28 h-16 rounded-lg object-cover bg-black shrink-0"
                    />
                  )}
                  <div className="min-w-0">
                    <div className="font-bold text-white text-sm truncate">{preview.title}</div>
                    <div className="text-xs text-zinc-400 mt-1">
                      {preview.uploader} · {formatTime(preview.duration)} · Max {preview.max_height}p
                    </div>
                  </div>
                </div>
              )}
            </div>
          ) : sourceMode === 'batch' ? (
            <div className="space-y-2">
              <textarea
                rows={4}
                value={batchUrls}
                onChange={(e) => setBatchUrls(e.target.value)}
                placeholder={'Paste multiple YouTube links (one per line):\nhttps://www.youtube.com/watch?v=...\nhttps://youtu.be/...'}
                className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3.5 py-2.5 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-purple-500/60"
              />
              <p className="text-[11px] text-zinc-500">
                Up to 20 URLs processed sequentially through the Gemini quota-safe queue.
              </p>
            </div>
          ) : (
            <UploadDropzone file={file} onSelect={setFile} />
          )}
        </section>

        {/* Clip & Output Settings */}
        <section className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-6 space-y-5">
          <h2 className="font-bold text-white flex items-center gap-2 text-base">
            <Scissors className="w-4 h-4 text-purple-400" />
            Clip & Export Settings
          </h2>

          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <label className="block space-y-1.5">
              <span className="text-xs font-semibold text-zinc-300">Number of Clips</span>
              <select
                value={maxClips}
                onChange={(e) => setMaxClips(Number(e.target.value))}
                className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2.5 text-sm text-white"
              >
                <option value={0}>All Best Moments (Max)</option>
                {[5, 10, 15, 20, 30].map((n) => (
                  <option key={n} value={n}>
                    Up to {n} clips
                  </option>
                ))}
              </select>
            </label>

            <label className="block space-y-1.5">
              <span className="text-xs font-semibold text-zinc-300">Clip Duration</span>
              <select
                value={durationPreset}
                onChange={(e) => setDurationPreset(e.target.value as typeof durationPreset)}
                className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2.5 text-sm text-white"
              >
                <option value="15-30">15–30 seconds</option>
                <option value="30-45">30–45 seconds</option>
                <option value="30-60">30–60 seconds</option>
                <option value="60-90">60–90 seconds</option>
                <option value="custom">Custom duration</option>
              </select>
            </label>

            <label className="block space-y-1.5">
              <span className="text-xs font-semibold text-zinc-300">Aspect Ratio</span>
              <select
                value={aspectRatio}
                onChange={(e) => setAspectRatio(e.target.value as AspectRatio)}
                className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2.5 text-sm text-white"
              >
                <option value="9:16">9:16 (Shorts / Reels)</option>
                <option value="16:9">16:9 (Landscape)</option>
                <option value="1:1">1:1 (Square)</option>
                <option value="original">Original</option>
              </select>
            </label>

            <label className="block space-y-1.5">
              <span className="text-xs font-semibold text-zinc-300">Video Quality</span>
              <select
                value={quality}
                onChange={(e) => setQuality(e.target.value as VideoQuality)}
                className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2.5 text-sm text-white"
              >
                <option value="720p">720p HD</option>
                <option value="1080p">1080p Full HD</option>
                <option value="4k">4K (when supported)</option>
              </select>
            </label>
          </div>

          {durationPreset === 'custom' && (
            <div className="grid grid-cols-2 gap-4 max-w-sm">
              <label className="block space-y-1">
                <span className="text-xs text-zinc-400">Min seconds</span>
                <input
                  type="number"
                  min={5}
                  max={295}
                  value={customMin}
                  onChange={(e) => setCustomMin(Number(e.target.value))}
                  className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-sm text-white"
                />
              </label>
              <label className="block space-y-1">
                <span className="text-xs text-zinc-400">Max seconds</span>
                <input
                  type="number"
                  min={10}
                  max={600}
                  value={customMax}
                  onChange={(e) => setCustomMax(Number(e.target.value))}
                  className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-sm text-white"
                />
              </label>
            </div>
          )}

          <div className="grid sm:grid-cols-2 gap-4">
            <label className="block space-y-1.5">
              <span className="text-xs font-semibold text-zinc-300">Reframing Style</span>
              <select
                value={layout}
                onChange={(e) => setLayout(e.target.value as LayoutMode)}
                className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2.5 text-sm text-white"
              >
                <option value="smart_crop">Auto Face Tracking (Speaker-focused)</option>
                <option value="blur">Full Frame + Blurred Background</option>
                <option value="crop">Static Center Crop</option>
                <option value="original">Keep Original Framing</option>
              </select>
            </label>

            <label className="block space-y-1.5">
              <span className="text-xs font-semibold text-zinc-300">Analysis Speed Mode</span>
              <select
                value={analysisMode}
                onChange={(e) => setAnalysisMode(e.target.value as 'fast' | 'visual')}
                className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2.5 text-sm text-white"
              >
                <option value="fast">Fast Transcript AI (~5–15s, Recommended)</option>
                <option value="visual">Deep Video + Audio (slower, uploads 1fps proxy)</option>
              </select>
            </label>
          </div>

          <label className="block space-y-1.5 max-w-sm">
            <span className="text-xs font-semibold text-zinc-300">Transcription Model (Local)</span>
            <select
              value={whisperModel}
              onChange={(e) => setWhisperModel(e.target.value)}
              className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2.5 text-sm text-white"
            >
              <option value="tiny">Tiny (Fastest)</option>
              <option value="base">Base (Recommended)</option>
              <option value="small">Small (Higher accuracy)</option>
              <option value="medium">Medium (Best quality, slower)</option>
            </select>
          </label>

          <label className="block space-y-1.5">
            <span className="text-xs font-semibold text-zinc-300">
              AI Viral Focus Instructions
            </span>
            <textarea
              rows={3}
              value={focusPrompt}
              onChange={(e) => setFocusPrompt(e.target.value)}
              className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3.5 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-purple-500/60"
            />
          </label>

          <label className="inline-flex items-center gap-2.5 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={silenceRemoval}
              onChange={(e) => setSilenceRemoval(e.target.checked)}
              className="w-4 h-4 rounded accent-purple-500"
            />
            <span className="text-sm text-zinc-200 font-medium">
              Automatic silence removal (jump-cut dead air while keeping A/V sync)
            </span>
          </label>

          {/* Optional Gaming Facecam Mode Toggle */}
          <div className="pt-4 mt-2 border-t border-white/[0.06] space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <div
                  className={`w-9 h-9 rounded-xl flex items-center justify-center border transition-colors ${
                    gamingMode
                      ? 'bg-purple-500/20 border-purple-500/45 text-purple-300'
                      : 'bg-white/[0.04] border-white/[0.08] text-zinc-400'
                  }`}
                >
                  <Gamepad2 className="w-5 h-5" />
                </div>
                <div>
                  <div className="text-sm font-bold text-white flex items-center gap-2">
                    Gaming Facecam Mode
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full uppercase tracking-wider ${
                        gamingMode
                          ? 'bg-purple-500/25 text-purple-200 border border-purple-400/35'
                          : 'bg-white/[0.06] text-zinc-400'
                      }`}
                    >
                      {gamingMode ? 'ON' : 'OFF'}
                    </span>
                  </div>
                  <p className="text-xs text-zinc-400">
                    Auto-splits horizontal gameplay + streamer facecam into a 9:16 vertical gaming Short.
                  </p>
                </div>
              </div>

              <button
                type="button"
                role="switch"
                aria-checked={gamingMode}
                onClick={() => setGamingMode((v) => !v)}
                className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full border transition-colors ${
                  gamingMode
                    ? 'bg-gradient-to-r from-purple-600 to-blue-600 border-purple-400/50'
                    : 'bg-zinc-800 border-white/10'
                }`}
              >
                <span
                  className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform ${
                    gamingMode ? 'translate-x-6' : 'translate-x-1'
                  }`}
                />
              </button>
            </div>

            {gamingMode && (
              <div className="rounded-2xl bg-[#090B13] border border-purple-500/25 p-5 space-y-5 animate-fade-in">
                <div className="grid md:grid-cols-12 gap-5 items-start">
                  {/* Live mini 9:16 split preview */}
                  <div className="md:col-span-3 flex flex-col items-center">
                    <div className="w-[108px] aspect-[9/16] rounded-xl overflow-hidden border border-white/15 bg-black flex flex-col shadow-lg">
                      {gamingSettings.facecam_position === 'top' ? (
                        <>
                          <div
                            style={{ height: `${gamingSettings.facecam_size_pct}%` }}
                            className="bg-gradient-to-br from-purple-700/60 to-indigo-800/60 flex items-center justify-center text-[9px] font-bold text-purple-100 border-b-2 border-purple-400/80"
                          >
                            Facecam {gamingSettings.facecam_size_pct}%
                          </div>
                          <div
                            style={{ height: `${gamingSettings.gameplay_size_pct}%` }}
                            className="bg-gradient-to-br from-slate-800 to-blue-950/80 flex items-center justify-center text-[9px] font-bold text-sky-200"
                          >
                            Gameplay {gamingSettings.gameplay_size_pct}%
                          </div>
                        </>
                      ) : (
                        <>
                          <div
                            style={{ height: `${gamingSettings.gameplay_size_pct}%` }}
                            className="bg-gradient-to-br from-slate-800 to-blue-950/80 flex items-center justify-center text-[9px] font-bold text-sky-200 border-b-2 border-purple-400/80"
                          >
                            Gameplay {gamingSettings.gameplay_size_pct}%
                          </div>
                          <div
                            style={{ height: `${gamingSettings.facecam_size_pct}%` }}
                            className="bg-gradient-to-br from-purple-700/60 to-indigo-800/60 flex items-center justify-center text-[9px] font-bold text-purple-100"
                          >
                            Facecam {gamingSettings.facecam_size_pct}%
                          </div>
                        </>
                      )}
                    </div>
                    <span className="text-[10px] text-zinc-500 mt-2">9:16 Layout Preview</span>
                  </div>

                  {/* Layout controls */}
                  <div className="md:col-span-9 space-y-4">
                    <div className="grid sm:grid-cols-3 gap-4">
                      <label className="block space-y-1.5">
                        <span className="text-xs font-semibold text-zinc-300">Facecam Position</span>
                        <select
                          value={gamingSettings.facecam_position}
                          onChange={(e) =>
                            setGamingSettings({
                              ...gamingSettings,
                              facecam_position: e.target.value as 'top' | 'bottom',
                            })
                          }
                          className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                        >
                          <option value="top">Top (Default)</option>
                          <option value="bottom">Bottom</option>
                        </select>
                      </label>

                      <label className="block space-y-1.5">
                        <div className="flex justify-between text-xs">
                          <span className="font-semibold text-zinc-300">Facecam Size</span>
                          <span className="text-purple-300 font-bold">
                            {gamingSettings.facecam_size_pct}%
                          </span>
                        </div>
                        <input
                          type="range"
                          min={25}
                          max={45}
                          step={1}
                          value={gamingSettings.facecam_size_pct}
                          onChange={(e) => {
                            const cam = Number(e.target.value)
                            setGamingSettings({
                              ...gamingSettings,
                              facecam_size_pct: cam,
                              gameplay_size_pct: 100 - cam,
                            })
                          }}
                          className="w-full accent-purple-500 mt-2"
                        />
                      </label>

                      <div className="space-y-1.5">
                        <div className="flex justify-between text-xs">
                          <span className="font-semibold text-zinc-300">Gameplay Size</span>
                          <span className="text-sky-300 font-bold">
                            {gamingSettings.gameplay_size_pct}%
                          </span>
                        </div>
                        <div className="rounded-xl bg-[#07090F] border border-white/[0.08] px-3 py-2 text-xs text-zinc-400">
                          Auto-filled ({gamingSettings.gameplay_size_pct}% height)
                        </div>
                      </div>
                    </div>

                    {/* Manual facecam & subtitle safe-zone controls */}
                    <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 pt-1">
                      <label className="block space-y-1">
                        <span className="text-[11px] font-semibold text-zinc-300">Facecam Region</span>
                        <select
                          value={gamingSettings.manual_facecam_corner || 'auto'}
                          onChange={(e) =>
                            setGamingSettings({
                              ...gamingSettings,
                              manual_facecam_corner: e.target.value as GamingSettings['manual_facecam_corner'],
                            })
                          }
                          className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-2.5 py-2 text-xs text-white"
                        >
                          <option value="auto">Auto Detect (Recommended)</option>
                          <option value="top-left">Manual: Top-Left</option>
                          <option value="top-right">Manual: Top-Right</option>
                          <option value="bottom-left">Manual: Bottom-Left</option>
                          <option value="bottom-right">Manual: Bottom-Right</option>
                        </select>
                      </label>

                      <label className="block space-y-1">
                        <span className="text-[11px] font-semibold text-zinc-300">Gaming Subtitle Pos</span>
                        <select
                          value={gamingSettings.subtitle_position || 'auto'}
                          onChange={(e) =>
                            setGamingSettings({
                              ...gamingSettings,
                              subtitle_position: e.target.value as GamingSettings['subtitle_position'],
                            })
                          }
                          className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-2.5 py-2 text-xs text-white"
                        >
                          <option value="auto">Auto Safe Zone (Default)</option>
                          <option value="bottom">Bottom (Gameplay)</option>
                          <option value="lower_middle">Lower Middle</option>
                          <option value="top">Top (Below Facecam)</option>
                          <option value="custom">Custom Position</option>
                        </select>
                      </label>

                      <label className="block space-y-1">
                        <span className="text-[11px] font-semibold text-zinc-300">
                          Gameplay Crop X ({Math.round((gamingSettings.gameplay_crop_x ?? 0.5) * 100)}%)
                        </span>
                        <input
                          type="range"
                          min={0}
                          max={1}
                          step={0.02}
                          value={gamingSettings.gameplay_crop_x ?? 0.5}
                          onChange={(e) =>
                            setGamingSettings({
                              ...gamingSettings,
                              gameplay_crop_x: Number(e.target.value),
                            })
                          }
                          className="w-full accent-purple-500 mt-2"
                        />
                      </label>

                      <label className="block space-y-1">
                        <span className="text-[11px] font-semibold text-zinc-300">
                          Gameplay Crop Y ({Math.round((gamingSettings.gameplay_crop_y ?? 0.5) * 100)}%)
                        </span>
                        <input
                          type="range"
                          min={0}
                          max={1}
                          step={0.02}
                          value={gamingSettings.gameplay_crop_y ?? 0.5}
                          onChange={(e) =>
                            setGamingSettings({
                              ...gamingSettings,
                              gameplay_crop_y: Number(e.target.value),
                            })
                          }
                          className="w-full accent-purple-500 mt-2"
                        />
                      </label>
                    </div>

                    {/* Feature checkboxes */}
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs text-zinc-200 pt-1">
                      {(
                        [
                          ['auto_detect_facecam', 'Auto Detect Facecam'],
                          ['auto_track_gameplay', 'Auto Track Gameplay'],
                          ['action_detection', 'Gaming Action Detection'],
                          ['reaction_detection', 'Reaction Detection'],
                          ['smart_viral_selection', 'Smart Viral Selection'],
                          ['auto_reframing', 'Auto Reframing'],
                          ['animated_captions', 'Animated Captions'],
                          ['preview_before_export', 'Preview Before Export'],
                        ] as const
                      ).map(([key, label]) => (
                        <label
                          key={key}
                          className="flex items-center gap-2 px-2.5 py-2 rounded-xl bg-white/[0.025] border border-white/[0.06] cursor-pointer hover:border-purple-500/35"
                        >
                          <input
                            type="checkbox"
                            checked={gamingSettings[key]}
                            onChange={(e) =>
                              setGamingSettings({
                                ...gamingSettings,
                                [key]: e.target.checked,
                              })
                            }
                            className="w-3.5 h-3.5 accent-purple-500"
                          />
                          <span className="truncate">{label}</span>
                        </label>
                      ))}
                    </div>

                    <p className="text-[11px] text-zinc-500">
                      Supports Hindi, English & Hinglish captions positioned safely away from the streamer&apos;s face. If no facecam is detected, ClipForge automatically falls back to standard vertical framing and notifies you.
                    </p>
                  </div>
                </div>
              </div>
            )}
          </div>
        </section>

        {/* Enable Subtitles ON/OFF Toggle & Styling */}
        <section className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-bold text-white flex items-center gap-2 text-base">
                <Subtitles className="w-4 h-4 text-purple-400" />
                Enable Subtitles
                <span
                  className={`text-[10px] font-bold px-2 py-0.5 rounded-full uppercase ${
                    subStyle.enabled
                      ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30'
                      : 'bg-white/[0.06] text-zinc-400'
                  }`}
                >
                  {subStyle.enabled ? 'ON' : 'OFF'}
                </span>
              </h2>
              <p className="text-xs text-zinc-400 mt-0.5">
                {subStyle.enabled
                  ? 'Animated captions will be burned onto generated clips.'
                  : 'Clips will export cleanly with no visible subtitles. Transcription is still used for AI viral analysis.'}
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={subStyle.enabled}
              onClick={() => setSubStyle({ ...subStyle, enabled: !subStyle.enabled })}
              className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full border transition-colors ${
                subStyle.enabled
                  ? 'bg-gradient-to-r from-purple-600 to-blue-600 border-purple-400/50'
                  : 'bg-zinc-800 border-white/10'
              }`}
            >
              <span
                className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform ${
                  subStyle.enabled ? 'translate-x-6' : 'translate-x-1'
                }`}
              />
            </button>
          </div>

          {subStyle.enabled && (
            <div className="space-y-4 pt-2 border-t border-white/[0.06] animate-fade-in">
              <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <label className="block space-y-1">
                  <span className="text-xs text-zinc-400">Font</span>
                  <select
                    value={subStyle.font}
                    onChange={(e) => setSubStyle({ ...subStyle, font: e.target.value })}
                    className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                  >
                    {['Arial Black', 'Impact', 'Montserrat', 'Segoe UI', 'Verdana'].map((f) => (
                      <option key={f} value={f}>
                        {f}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="block space-y-1">
                  <span className="text-xs text-zinc-400">Subtitle Position</span>
                  <select
                    value={subStyle.position}
                    onChange={(e) =>
                      setSubStyle({
                        ...subStyle,
                        position: e.target.value as SubtitleStyle['position'],
                      })
                    }
                    className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                  >
                    <option value="auto">Auto (Default Safe Area)</option>
                    <option value="bottom">Bottom</option>
                    <option value="lower_middle">Lower Middle</option>
                    <option value="top">Top</option>
                    <option value="custom">Custom Position</option>
                  </select>
                </label>

                <label className="block space-y-1">
                  <span className="text-xs text-zinc-400">Text Color</span>
                  <div className="flex items-center gap-2 rounded-xl bg-[#07090F] border border-white/[0.1] px-2.5 py-1.5">
                    <input
                      type="color"
                      value={subStyle.primary_color}
                      onChange={(e) => setSubStyle({ ...subStyle, primary_color: e.target.value })}
                      className="w-6 h-6 bg-transparent cursor-pointer"
                    />
                    <span className="text-xs text-zinc-300 font-mono">{subStyle.primary_color}</span>
                  </div>
                </label>

                <label className="block space-y-1">
                  <span className="text-xs text-zinc-400">Highlight Color</span>
                  <div className="flex items-center gap-2 rounded-xl bg-[#07090F] border border-white/[0.1] px-2.5 py-1.5">
                    <input
                      type="color"
                      value={subStyle.highlight_color}
                      onChange={(e) => setSubStyle({ ...subStyle, highlight_color: e.target.value })}
                      className="w-6 h-6 bg-transparent cursor-pointer"
                    />
                    <span className="text-xs text-zinc-300 font-mono">{subStyle.highlight_color}</span>
                  </div>
                </label>
              </div>

              <div className="grid sm:grid-cols-2 lg:grid-cols-5 gap-3 text-xs">
                <label className="block space-y-1">
                  <span className="text-zinc-400">Font Size ({subStyle.font_size}px)</span>
                  <input type="range" min={32} max={88} value={subStyle.font_size} onChange={(e) => setSubStyle({ ...subStyle, font_size: Number(e.target.value) })} className="w-full accent-purple-500" />
                </label>
                <label className="block space-y-1">
                  <span className="text-zinc-400">BG Opacity ({subStyle.bg_opacity ?? 55}%)</span>
                  <input type="range" min={0} max={100} value={subStyle.bg_opacity ?? 55} onChange={(e) => setSubStyle({ ...subStyle, bg_opacity: Number(e.target.value), bg_box: Number(e.target.value) > 5 })} className="w-full accent-purple-500" />
                </label>
                <label className="block space-y-1">
                  <span className="text-zinc-400">Outline ({subStyle.outline_width ?? 4}px)</span>
                  <input type="range" min={0} max={8} value={subStyle.outline_width ?? 4} onChange={(e) => setSubStyle({ ...subStyle, outline_width: Number(e.target.value) })} className="w-full accent-purple-500" />
                </label>
                <label className="block space-y-1">
                  <span className="text-zinc-400">Shadow ({subStyle.shadow_size ?? 2}px)</span>
                  <input type="range" min={0} max={6} value={subStyle.shadow_size ?? 2} onChange={(e) => setSubStyle({ ...subStyle, shadow_size: Number(e.target.value) })} className="w-full accent-purple-500" />
                </label>
                <label className="block space-y-1">
                  <span className="text-zinc-400">Words / Line ({subStyle.words_per_line})</span>
                  <input type="range" min={1} max={6} value={subStyle.words_per_line} onChange={(e) => setSubStyle({ ...subStyle, words_per_line: Number(e.target.value) })} className="w-full accent-purple-500" />
                </label>
              </div>

              {/* Live Subtitle Preview */}
              <div className="rounded-xl bg-gradient-to-br from-slate-900 to-zinc-950 border border-white/[0.07] h-20 flex items-center justify-center px-4 overflow-hidden">
                <div
                  style={{
                    fontFamily: subStyle.font,
                    fontSize: `${Math.max(14, Math.min(26, subStyle.font_size * 0.36))}px`,
                    backgroundColor: subStyle.bg_box ? `rgba(0,0,0,${(subStyle.bg_opacity ?? 55) / 100})` : 'transparent',
                    padding: subStyle.bg_box ? '4px 12px' : '0',
                    borderRadius: '8px',
                    textShadow: (subStyle.shadow_size ?? 2) > 0 ? `0 ${subStyle.shadow_size ?? 2}px ${(subStyle.shadow_size ?? 2) * 2}px rgba(0,0,0,0.9)` : 'none',
                    WebkitTextStroke: (subStyle.outline_width ?? 4) > 0 ? `${Math.min(2, (subStyle.outline_width ?? 4) * 0.35)}px ${subStyle.outline_color}` : 'none',
                  }}
                  className={`font-extrabold tracking-wide ${subStyle.uppercase ? 'uppercase' : ''}`}
                >
                  <span style={{ color: subStyle.primary_color }}>EPIC </span>
                  <span style={{ color: subStyle.highlight_color }}>CLUTCH </span>
                  <span style={{ color: subStyle.primary_color }}>MOMENT!</span>
                </div>
              </div>
            </div>
          )}
        </section>

        {error && (
          <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-4 text-sm text-rose-200 flex items-center justify-between gap-3">
            <span>{error}</span>
            {!geminiConfigured && (
              <button
                type="button"
                onClick={() => onNavigate('settings')}
                className="px-3 py-1.5 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 text-xs font-semibold shrink-0"
              >
                Configure API Key
              </button>
            )}
          </div>
        )}

        <button
          type="submit"
          disabled={submitting}
          className="w-full sm:w-auto glow-btn px-8 py-4 rounded-2xl text-sm font-bold text-white flex items-center justify-center gap-2 disabled:opacity-60 transition-all"
        >
          {submitting ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin" />
              Starting Pipeline...
            </>
          ) : (
            <>
              <Wand2 className="w-4 h-4" />
              Generate Clips Now
            </>
          )}
        </button>
      </form>
    </div>
  )
}
