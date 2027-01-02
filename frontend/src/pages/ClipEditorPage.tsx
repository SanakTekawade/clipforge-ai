import {
  ArrowLeft,
  Check,
  Copy,
  Download,
  Loader2,
  RefreshCw,
  Save,
  Scissors,
  Sliders,
  Sparkles,
  Subtitles,
  Youtube,
  ExternalLink,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api'
import { PublishYouTubeModal } from '../components/PublishYouTubeModal'
import type { AspectRatio, Clip, LayoutMode, SubtitleStyle, VideoQuality } from '../types'
import { formatTime, scoreColor } from '../utils'

interface ClipEditorPageProps {
  clipId: string | null
  allClips: Clip[]
  onSelectClip: (clipId: string) => void
  onClipUpdated: (clip: Clip) => void
  onBack: () => void
}

const DEFAULT_SUB: SubtitleStyle = {
  enabled: true,
  font: 'Arial Black',
  font_size: 58,
  primary_color: '#FFFFFF',
  highlight_color: '#A855F7',
  outline_color: '#000000',
  bg_box: false,
  uppercase: true,
  position: 'bottom',
  position_pct: 78,
  words_per_line: 3,
  highlight_keywords: true,
}

export function ClipEditorPage({
  clipId,
  allClips,
  onSelectClip,
  onClipUpdated,
  onBack,
}: ClipEditorPageProps) {
  const [clip, setClip] = useState<Clip | null>(null)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [rendering, setRendering] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [copiedField, setCopiedField] = useState('')

  // Editable form state
  const [title, setTitle] = useState('')
  const [hook, setHook] = useState('')
  const [description, setDescription] = useState('')
  const [youtubeTitle, setYoutubeTitle] = useState('')
  const [igCaption, setIgCaption] = useState('')
  const [fbCaption, setFbCaption] = useState('')
  const [caption, setCaption] = useState('')
  const [hashtagsText, setHashtagsText] = useState('')

  const [trimStart, setTrimStart] = useState(0)
  const [trimEnd, setTrimEnd] = useState(30)
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>('9:16')
  const [layout, setLayout] = useState<LayoutMode>('smart_crop')
  const [quality, setQuality] = useState<VideoQuality>('1080p')
  const [cropX, setCropX] = useState(0.5)
  const [cropY, setCropY] = useState(0.5)
  const [cropZoom, setCropZoom] = useState(1.0)
  const [silenceRemoval, setSilenceRemoval] = useState(false)
  const [subStyle, setSubStyle] = useState<SubtitleStyle>(DEFAULT_SUB)
  const [videoVersion, setVideoVersion] = useState(Date.now())
  const [publishOpen, setPublishOpen] = useState(false)

  useEffect(() => {
    const targetId = clipId || (allClips[0]?.id ?? null)
    if (!targetId) {
      setClip(null)
      return
    }
    setLoading(true)
    setError('')
    setMessage('')
    api
      .getClip(targetId)
      .then((c) => {
        setClip(c)
        setTitle(c.title)
        setHook(c.hook)
        setDescription(c.description)
        setYoutubeTitle(c.youtube_title)
        setIgCaption(c.instagram_caption)
        setFbCaption(c.facebook_caption)
        setCaption(c.caption)
        setHashtagsText((c.hashtags || []).join(' '))
        setTrimStart(c.trim_start)
        setTrimEnd(c.trim_end)
        setAspectRatio(c.aspect_ratio)
        setLayout(c.layout)
        setQuality(c.quality)
        setCropX(c.crop_x)
        setCropY(c.crop_y)
        setCropZoom(c.crop_zoom || 1.0)
        setSilenceRemoval(Boolean(c.silence_removed))
        setSubStyle({ ...DEFAULT_SUB, ...(c.subtitle_style || {}) })
        setVideoVersion(Date.now())
      })
      .catch((e) => setError(e instanceof Error ? e.message : 'Could not load clip'))
      .finally(() => setLoading(false))
  }, [clipId, allClips.length])

  const copyText = async (field: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text)
      setCopiedField(field)
      setTimeout(() => setCopiedField(''), 1500)
    } catch {
      // ignore
    }
  }

  const handleSaveMetadata = async () => {
    if (!clip) return
    setSaving(true)
    setMessage('')
    setError('')
    try {
      const tags = hashtagsText
        .split(/[\s,]+/)
        .map((t) => t.trim())
        .filter(Boolean)
        .map((t) => (t.startsWith('#') ? t : `#${t}`))
      const updated = await api.updateClip(clip.id, {
        title,
        hook,
        description,
        youtube_title: youtubeTitle,
        instagram_caption: igCaption,
        facebook_caption: fbCaption,
        caption,
        hashtags: tags,
      })
      setClip(updated)
      onClipUpdated(updated)
      setMessage('Metadata & captions saved.')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  const handleRerender = async () => {
    if (!clip) return
    if (trimEnd <= trimStart + 1) {
      setError('End time must be at least 1 second after start time.')
      return
    }
    setRendering(true)
    setMessage('')
    setError('')
    try {
      // Save metadata too
      const tags = hashtagsText
        .split(/[\s,]+/)
        .map((t) => t.trim())
        .filter(Boolean)
        .map((t) => (t.startsWith('#') ? t : `#${t}`))
      await api.updateClip(clip.id, {
        title,
        hook,
        description,
        youtube_title: youtubeTitle,
        instagram_caption: igCaption,
        facebook_caption: fbCaption,
        caption,
        hashtags: tags,
      })
      const updated = await api.renderClip(clip.id, {
        trim_start: trimStart,
        trim_end: trimEnd,
        aspect_ratio: aspectRatio,
        layout,
        quality,
        crop_x: cropX,
        crop_y: cropY,
        crop_zoom: cropZoom,
        silence_removed: silenceRemoval,
        subtitle_style: subStyle,
        hook,
      })
      setClip(updated)
      onClipUpdated(updated)
      setVideoVersion(Date.now())
      setMessage(`Re-rendered cleanly! New duration: ${formatTime(updated.duration)}.`)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Re-render failed')
    } finally {
      setRendering(false)
    }
  }

  if (allClips.length === 0 && !clip) {
    return (
      <div className="max-w-3xl mx-auto py-20 text-center animate-fade-in">
        <Sliders className="w-10 h-10 text-zinc-600 mx-auto mb-3" />
        <h1 className="text-xl font-bold text-white">No clips to edit yet</h1>
        <p className="text-sm text-zinc-400 mt-1">
          Generate clips from a video first, then open any clip here to trim, reframe, and style captions.
        </p>
      </div>
    )
  }

  const maxSourceDur = clip?.project_duration && clip.project_duration > 0 ? clip.project_duration : Math.max(trimEnd + 30, 120)

  return (
    <div className="max-w-7xl mx-auto space-y-6 animate-fade-in">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <button
            onClick={onBack}
            className="p-2 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] border border-white/[0.08] text-zinc-300"
            title="Back to clips"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div>
            <h1 className="text-xl sm:text-2xl font-extrabold text-white flex items-center gap-2">
              <Sliders className="w-5 h-5 text-purple-400" />
              Clip Editor
            </h1>
            {clip?.project_title && (
              <p className="text-xs text-zinc-400">{clip.project_title}</p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {allClips.length > 1 && (
            <select
              value={clip?.id || ''}
              onChange={(e) => onSelectClip(e.target.value)}
              className="rounded-xl bg-[#0F121D] border border-white/[0.1] px-3 py-2 text-xs text-white max-w-[240px]"
            >
              {allClips.map((c) => (
                <option key={c.id} value={c.id}>
                  [{c.score}] {c.title}
                </option>
              ))}
            </select>
          )}
          {clip?.download_url && (
            <a
              href={clip.download_url}
              download
              className="px-4 py-2 rounded-xl bg-white/[0.06] hover:bg-white/[0.1] border border-white/[0.1] text-xs font-semibold text-white flex items-center gap-1.5"
            >
              <Download className="w-3.5 h-3.5" />
              Download MP4
            </a>
          )}
          {clip && (
            clip.published_youtube_url ? (
              <a
                href={clip.published_youtube_url}
                target="_blank"
                rel="noreferrer"
                className="px-4 py-2 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-xs font-bold text-emerald-300 flex items-center gap-1.5"
              >
                <Youtube className="w-3.5 h-3.5" />
                Published <ExternalLink className="w-3 h-3" />
              </a>
            ) : (
              <button
                type="button"
                onClick={() => setPublishOpen(true)}
                className="px-4 py-2 rounded-xl bg-red-600/25 hover:bg-red-600/40 border border-red-500/40 text-xs font-bold text-red-100 flex items-center gap-1.5"
              >
                <Youtube className="w-3.5 h-3.5" />
                Upload to YouTube
              </button>
            )
          )}
          <button
            onClick={handleRerender}
            disabled={rendering || !clip}
            className="glow-btn px-5 py-2 rounded-xl text-xs font-bold text-white flex items-center gap-2 disabled:opacity-60"
          >
            {rendering ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                Rendering...
              </>
            ) : (
              <>
                <RefreshCw className="w-3.5 h-3.5" />
                Apply & Re-Render
              </>
            )}
          </button>
        </div>
      </div>

      {message && (
        <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/30 px-4 py-3 text-sm text-emerald-200">
          {message}
        </div>
      )}
      {error && (
        <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      {loading || !clip ? (
        <div className="h-[520px] rounded-2xl bg-[#111420] border border-white/[0.06] animate-pulse" />
      ) : (
        <div className="grid lg:grid-cols-12 gap-6">
          {/* Left: Live Video Preview + Score Breakdown */}
          <div className="lg:col-span-5 space-y-5">
            <div className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-4 flex flex-col items-center">
              <div
                className={`relative w-full max-w-[340px] rounded-xl overflow-hidden bg-black border border-white/[0.08] ${
                  aspectRatio === '16:9'
                    ? 'aspect-video max-w-full'
                    : aspectRatio === '1:1'
                    ? 'aspect-square'
                    : 'aspect-[9/16]'
                }`}
              >
                <video
                  key={videoVersion}
                  src={`${clip.video_url}?v=${videoVersion}`}
                  controls
                  playsInline
                  className="w-full h-full object-contain bg-black"
                />
              </div>
              <div className="w-full flex items-center justify-between text-xs text-zinc-400 mt-3 pt-3 border-t border-white/[0.06]">
                <span>Duration: <b className="text-white">{formatTime(clip.duration)}</b></span>
                <span>Orig: <b className="text-zinc-200">{formatTime(clip.orig_start)}–{formatTime(clip.orig_end)}</b></span>
                <span className={`px-2 py-0.5 rounded-full font-bold border ${scoreColor(clip.score)}`}>
                  <Sparkles className="w-3 h-3 inline mr-1" />
                  {clip.score}/100
                </span>
              </div>
            </div>

            {/* Viral Score Breakdown */}
            <div className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-5 space-y-3">
              <h2 className="text-sm font-bold text-white flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-purple-400" />
                AI Score Breakdown & Reason
              </h2>
              {clip.reason && (
                <p className="text-xs text-zinc-300 leading-relaxed bg-white/[0.03] border border-white/[0.05] p-3 rounded-xl">
                  {clip.reason}
                </p>
              )}
              <div className="grid grid-cols-2 gap-2.5 text-xs">
                {(clip.score_breakdown?.opening_hook !== undefined
                  ? [
                      { label: 'Opening Hook', val: clip.score_breakdown?.opening_hook, max: 20 },
                      { label: 'Gameplay Action', val: clip.score_breakdown?.gameplay_action, max: 15 },
                      { label: 'Streamer Reaction', val: clip.score_breakdown?.streamer_reaction, max: 15 },
                      { label: 'Audio Engagement', val: clip.score_breakdown?.audio_engagement, max: 10 },
                      { label: 'Story Completeness', val: clip.score_breakdown?.story_completeness, max: 15 },
                      { label: 'Entertainment', val: clip.score_breakdown?.entertainment_value, max: 15 },
                      { label: 'Retention', val: clip.score_breakdown?.retention_potential, max: 10 },
                    ]
                  : [
                      { label: 'Hook Strength', val: clip.score_breakdown?.hook_strength, max: 30 },
                      { label: 'Emotion / Surprise', val: clip.score_breakdown?.emotion_surprise, max: 25 },
                      { label: 'Standalone Clarity', val: clip.score_breakdown?.standalone_clarity, max: 25 },
                      { label: 'Payoff & Shareability', val: clip.score_breakdown?.payoff, max: 20 },
                    ]
                ).map(({ label, val, max }) => (
                  <div key={label} className="p-2.5 rounded-xl bg-white/[0.03] border border-white/[0.05]">
                    <div className="flex justify-between text-[11px] text-zinc-400 mb-1">
                      <span>{label}</span>
                      <span className="text-white font-bold">
                        {val ?? '–'}/{max}
                      </span>
                    </div>
                    <div className="h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-purple-500 to-blue-500"
                        style={{ width: `${Math.min(100, ((val ?? 0) / max) * 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Right: Controls & AI Content */}
          <div className="lg:col-span-7 space-y-5">
            {/* Trim & Reframe */}
            <section className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-5 space-y-4">
              <h2 className="text-sm font-bold text-white flex items-center gap-2">
                <Scissors className="w-4 h-4 text-purple-400" />
                Trim, Crop & Reframing
              </h2>

              <div className="grid sm:grid-cols-2 gap-4">
                <label className="block space-y-1">
                  <div className="flex justify-between text-xs text-zinc-400">
                    <span>Start Time (s)</span>
                    <span className="text-white font-mono">{formatTime(trimStart)}</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={Math.max(0, trimEnd - 1)}
                    step={0.5}
                    value={trimStart}
                    onChange={(e) => setTrimStart(Number(e.target.value))}
                    className="w-full accent-purple-500"
                  />
                  <input
                    type="number"
                    step={0.5}
                    value={trimStart}
                    onChange={(e) => setTrimStart(Number(e.target.value))}
                    className="w-full rounded-lg bg-[#07090F] border border-white/[0.09] px-2.5 py-1.5 text-xs text-white font-mono"
                  />
                </label>

                <label className="block space-y-1">
                  <div className="flex justify-between text-xs text-zinc-400">
                    <span>End Time (s)</span>
                    <span className="text-white font-mono">{formatTime(trimEnd)}</span>
                  </div>
                  <input
                    type="range"
                    min={trimStart + 1}
                    max={maxSourceDur}
                    step={0.5}
                    value={trimEnd}
                    onChange={(e) => setTrimEnd(Number(e.target.value))}
                    className="w-full accent-purple-500"
                  />
                  <input
                    type="number"
                    step={0.5}
                    value={trimEnd}
                    onChange={(e) => setTrimEnd(Number(e.target.value))}
                    className="w-full rounded-lg bg-[#07090F] border border-white/[0.09] px-2.5 py-1.5 text-xs text-white font-mono"
                  />
                </label>
              </div>

              <div className="grid sm:grid-cols-3 gap-3">
                <label className="block space-y-1">
                  <span className="text-xs text-zinc-400">Aspect Ratio</span>
                  <select
                    value={aspectRatio}
                    onChange={(e) => setAspectRatio(e.target.value as AspectRatio)}
                    className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                  >
                    <option value="9:16">9:16 Vertical</option>
                    <option value="16:9">16:9 Landscape</option>
                    <option value="1:1">1:1 Square</option>
                    <option value="original">Original</option>
                  </select>
                </label>
                <label className="block space-y-1">
                  <span className="text-xs text-zinc-400">Layout Mode</span>
                  <select
                    value={layout}
                    onChange={(e) => setLayout(e.target.value as LayoutMode)}
                    className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                  >
                    <option value="smart_crop">Smart Face Track</option>
                    <option value="blur">Blurred Background</option>
                    <option value="crop">Manual Crop</option>
                    <option value="original">Original</option>
                  </select>
                </label>
                <label className="block space-y-1">
                  <span className="text-xs text-zinc-400">Quality</span>
                  <select
                    value={quality}
                    onChange={(e) => setQuality(e.target.value as VideoQuality)}
                    className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                  >
                    <option value="720p">720p</option>
                    <option value="1080p">1080p</option>
                    <option value="4k">4K</option>
                  </select>
                </label>
              </div>

              <div className="grid sm:grid-cols-3 gap-3">
                <label className="block space-y-1">
                  <span className="text-xs text-zinc-400">
                    Horizontal Pan ({Math.round(cropX * 100)}%)
                  </span>
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step={0.02}
                    value={cropX}
                    onChange={(e) => setCropX(Number(e.target.value))}
                    className="w-full accent-purple-500"
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-xs text-zinc-400">
                    Vertical Pan ({Math.round(cropY * 100)}%)
                  </span>
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step={0.02}
                    value={cropY}
                    onChange={(e) => setCropY(Number(e.target.value))}
                    className="w-full accent-purple-500"
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-xs text-zinc-400">
                    Zoom ({cropZoom.toFixed(2)}x)
                  </span>
                  <input
                    type="range"
                    min={1}
                    max={2}
                    step={0.05}
                    value={cropZoom}
                    onChange={(e) => setCropZoom(Number(e.target.value))}
                    className="w-full accent-purple-500"
                  />
                </label>
              </div>

              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={silenceRemoval}
                  onChange={(e) => setSilenceRemoval(e.target.checked)}
                  className="w-4 h-4 accent-purple-500"
                />
                <span className="text-xs font-medium text-zinc-200">
                  Remove silences & dead air on re-render
                </span>
              </label>
            </section>

            {/* Subtitle Style */}
            <section className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-5 space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-bold text-white flex items-center gap-2">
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
                  {!subStyle.enabled && (
                    <p className="text-[11px] text-zinc-400 mt-0.5">
                      Click Apply &amp; Re-Render to export this clip without visible subtitles (transcript is preserved).
                    </p>
                  )}
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={subStyle.enabled}
                  onClick={() => setSubStyle({ ...subStyle, enabled: !subStyle.enabled })}
                  className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors ${
                    subStyle.enabled
                      ? 'bg-gradient-to-r from-purple-600 to-blue-600 border-purple-400/50'
                      : 'bg-zinc-800 border-white/10'
                  }`}
                >
                  <span
                    className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform ${
                      subStyle.enabled ? 'translate-x-6' : 'translate-x-1'
                    }`}
                  />
                </button>
              </div>

              {subStyle.enabled && (
                <div className="space-y-3 pt-2 border-t border-white/[0.06]">
                  <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
                    <label className="block space-y-1">
                      <span className="text-xs text-zinc-400">Font Family</span>
                      <select
                        value={subStyle.font}
                        onChange={(e) => setSubStyle({ ...subStyle, font: e.target.value })}
                        className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                      >
                        {['Arial Black', 'Impact', 'Montserrat', 'Segoe UI', 'Verdana', 'Tahoma'].map(
                          (f) => (
                            <option key={f} value={f}>
                              {f}
                            </option>
                          ),
                        )}
                      </select>
                    </label>
                    <label className="block space-y-1">
                      <span className="text-xs text-zinc-400">Position Preset</span>
                      <select
                        value={subStyle.position}
                        onChange={(e) => {
                          const p = e.target.value as SubtitleStyle['position']
                          const pctMap: Record<string, number> = {
                            auto: 76,
                            bottom: 81,
                            lower_middle: 68,
                            top: 18,
                            custom: subStyle.position_pct,
                          }
                          setSubStyle({ ...subStyle, position: p, position_pct: pctMap[p] ?? 76 })
                        }}
                        className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                      >
                        <option value="auto">Auto (Default)</option>
                        <option value="bottom">Bottom</option>
                        <option value="lower_middle">Lower Middle</option>
                        <option value="top">Top</option>
                        <option value="custom">Custom Position</option>
                      </select>
                    </label>
                    <label className="block space-y-1">
                      <span className="text-xs text-zinc-400">
                        Font Size ({subStyle.font_size}px)
                      </span>
                      <input
                        type="range"
                        min={32}
                        max={96}
                        value={subStyle.font_size}
                        onChange={(e) =>
                          setSubStyle({ ...subStyle, font_size: Number(e.target.value) })
                        }
                        className="w-full accent-purple-500 mt-2"
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-xs text-zinc-400">
                        Vertical Y ({subStyle.position_pct}%)
                      </span>
                      <input
                        type="range"
                        min={12}
                        max={90}
                        value={subStyle.position_pct}
                        onChange={(e) =>
                          setSubStyle({
                            ...subStyle,
                            position: 'custom',
                            position_pct: Number(e.target.value),
                          })
                        }
                        className="w-full accent-purple-500 mt-2"
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-xs text-zinc-400">
                        Horizontal X ({subStyle.x_pct ?? 50}%)
                      </span>
                      <input
                        type="range"
                        min={20}
                        max={80}
                        value={subStyle.x_pct ?? 50}
                        onChange={(e) =>
                          setSubStyle({ ...subStyle, x_pct: Number(e.target.value) })
                        }
                        className="w-full accent-purple-500 mt-2"
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-xs text-zinc-400">
                        BG Opacity ({subStyle.bg_opacity ?? 55}%)
                      </span>
                      <input
                        type="range"
                        min={0}
                        max={100}
                        value={subStyle.bg_opacity ?? 55}
                        onChange={(e) =>
                          setSubStyle({
                            ...subStyle,
                            bg_opacity: Number(e.target.value),
                            bg_box: Number(e.target.value) > 5,
                          })
                        }
                        className="w-full accent-purple-500 mt-2"
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-xs text-zinc-400">
                        Outline ({subStyle.outline_width ?? 4}px)
                      </span>
                      <input
                        type="range"
                        min={0}
                        max={8}
                        value={subStyle.outline_width ?? 4}
                        onChange={(e) =>
                          setSubStyle({ ...subStyle, outline_width: Number(e.target.value) })
                        }
                        className="w-full accent-purple-500 mt-2"
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-xs text-zinc-400">
                        Shadow ({subStyle.shadow_size ?? 2}px)
                      </span>
                      <input
                        type="range"
                        min={0}
                        max={6}
                        value={subStyle.shadow_size ?? 2}
                        onChange={(e) =>
                          setSubStyle({ ...subStyle, shadow_size: Number(e.target.value) })
                        }
                        className="w-full accent-purple-500 mt-2"
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-xs text-zinc-400">
                        Words / Line ({subStyle.words_per_line})
                      </span>
                      <input
                        type="range"
                        min={1}
                        max={6}
                        value={subStyle.words_per_line}
                        onChange={(e) =>
                          setSubStyle({ ...subStyle, words_per_line: Number(e.target.value) })
                        }
                        className="w-full accent-purple-500 mt-2"
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-xs text-zinc-400">Primary Text Color</span>
                      <div className="flex items-center gap-2 rounded-xl bg-[#07090F] border border-white/[0.1] px-2.5 py-1.5">
                        <input
                          type="color"
                          value={subStyle.primary_color}
                          onChange={(e) =>
                            setSubStyle({ ...subStyle, primary_color: e.target.value })
                          }
                          className="w-6 h-6 bg-transparent cursor-pointer"
                        />
                        <span className="text-xs font-mono text-zinc-300">
                          {subStyle.primary_color}
                        </span>
                      </div>
                    </label>
                    <label className="block space-y-1">
                      <span className="text-xs text-zinc-400">Highlight Color</span>
                      <div className="flex items-center gap-2 rounded-xl bg-[#07090F] border border-white/[0.1] px-2.5 py-1.5">
                        <input
                          type="color"
                          value={subStyle.highlight_color}
                          onChange={(e) =>
                            setSubStyle({ ...subStyle, highlight_color: e.target.value })
                          }
                          className="w-6 h-6 bg-transparent cursor-pointer"
                        />
                        <span className="text-xs font-mono text-zinc-300">
                          {subStyle.highlight_color}
                        </span>
                      </div>
                    </label>
                    <div className="flex flex-col justify-center gap-1.5 pt-2 text-xs text-zinc-200">
                      <label className="inline-flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={subStyle.uppercase}
                          onChange={(e) =>
                            setSubStyle({ ...subStyle, uppercase: e.target.checked })
                          }
                          className="accent-purple-500"
                        />
                        UPPERCASE
                      </label>
                      <label className="inline-flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={subStyle.highlight_keywords}
                          onChange={(e) =>
                            setSubStyle({ ...subStyle, highlight_keywords: e.target.checked })
                          }
                          className="accent-purple-500"
                        />
                        Highlight keywords
                      </label>
                    </div>
                  </div>

                  {/* Live Subtitle Preview */}
                  <div className="relative rounded-xl bg-gradient-to-br from-slate-900 to-zinc-950 border border-white/[0.08] h-20 overflow-hidden">
                    <div
                      style={{
                        position: 'absolute',
                        left: `${subStyle.x_pct ?? 50}%`,
                        top: '50%',
                        transform: 'translate(-50%, -50%)',
                        fontFamily: subStyle.font,
                        fontSize: `${Math.max(14, Math.min(26, subStyle.font_size * 0.36))}px`,
                        backgroundColor: subStyle.bg_box ? `rgba(0,0,0,${(subStyle.bg_opacity ?? 55) / 100})` : 'transparent',
                        padding: subStyle.bg_box ? '4px 12px' : '0',
                        borderRadius: '8px',
                        whiteSpace: 'nowrap',
                        textShadow: (subStyle.shadow_size ?? 2) > 0 ? `0 ${subStyle.shadow_size ?? 2}px ${(subStyle.shadow_size ?? 2) * 2}px rgba(0,0,0,0.9)` : 'none',
                        WebkitTextStroke: (subStyle.outline_width ?? 4) > 0 ? `${Math.min(2, (subStyle.outline_width ?? 4) * 0.35)}px ${subStyle.outline_color}` : 'none',
                      }}
                      className={`font-extrabold ${subStyle.uppercase ? 'uppercase' : ''}`}
                    >
                      <span style={{ color: subStyle.primary_color }}>LIVE </span>
                      <span style={{ color: subStyle.highlight_color }}>CAPTION </span>
                      <span style={{ color: subStyle.primary_color }}>PREVIEW</span>
                    </div>
                  </div>
                </div>
              )}
            </section>

            {/* AI Social Copy */}
            <section className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-5 space-y-3.5">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-bold text-white">AI-Generated Titles & Captions</h2>
                <button
                  onClick={handleSaveMetadata}
                  disabled={saving}
                  className="px-3.5 py-1.5 rounded-xl bg-white/[0.07] hover:bg-white/[0.12] border border-white/[0.1] text-xs font-semibold text-white flex items-center gap-1.5"
                >
                  {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
                  Save Text
                </button>
              </div>

              {[
                { key: 'title', label: 'Clip Title', value: title, set: setTitle, rows: 1 },
                { key: 'hook', label: 'Opening Hook', value: hook, set: setHook, rows: 2 },
                { key: 'desc', label: 'Short Description', value: description, set: setDescription, rows: 2 },
                { key: 'yt', label: 'YouTube Shorts Title', value: youtubeTitle, set: setYoutubeTitle, rows: 1 },
                { key: 'ig', label: 'Instagram Reels Caption', value: igCaption, set: setIgCaption, rows: 3 },
                { key: 'fb', label: 'Facebook Reels Caption', value: fbCaption, set: setFbCaption, rows: 2 },
                { key: 'tags', label: 'Hashtags', value: hashtagsText, set: setHashtagsText, rows: 1 },
              ].map(({ key, label, value, set, rows }) => (
                <div key={key} className="space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-semibold text-zinc-400">{label}</span>
                    <button
                      type="button"
                      onClick={() => copyText(key, value)}
                      className="text-[10px] text-purple-300 hover:text-purple-200 flex items-center gap-1"
                    >
                      {copiedField === key ? (
                        <>
                          <Check className="w-3 h-3 text-emerald-400" />
                          Copied
                        </>
                      ) : (
                        <>
                          <Copy className="w-3 h-3" />
                          Copy
                        </>
                      )}
                    </button>
                  </div>
                  {rows === 1 ? (
                    <input
                      value={value}
                      onChange={(e) => set(e.target.value)}
                      className="w-full rounded-xl bg-[#07090F] border border-white/[0.09] px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:border-purple-500/50"
                    />
                  ) : (
                    <textarea
                      rows={rows}
                      value={value}
                      onChange={(e) => set(e.target.value)}
                      className="w-full rounded-xl bg-[#07090F] border border-white/[0.09] px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:border-purple-500/50"
                    />
                  )}
                </div>
              ))}
            </section>
          </div>
        </div>
      )}

      <PublishYouTubeModal
        clip={publishOpen ? clip : null}
        onClose={() => setPublishOpen(false)}
        onPublished={(updated) => {
          setClip(updated)
          onClipUpdated(updated)
        }}
      />
    </div>
  )
}
