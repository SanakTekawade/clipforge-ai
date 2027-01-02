import {
  ArrowRight,
  Captions,
  Film,
  FolderKanban,
  Link2,
  Loader2,
  Sparkles,
  UserCheck,
  Wand2,
  Zap,
} from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { UploadDropzone } from '../components/UploadDropzone'
import type { AppPreferences, PageId, Project, UrlValidationResult } from '../types'
import { formatRelativeDate, formatTime, isYouTubeUrl } from '../utils'

interface HomePageProps {
  projects: Project[]
  preferences?: AppPreferences
  geminiConfigured: boolean
  onProjectCreated: (project: Project) => void
  onNavigate: (page: PageId, projectId?: string) => void
}

export function HomePage({
  projects,
  preferences,
  geminiConfigured,
  onProjectCreated,
  onNavigate,
}: HomePageProps) {
  const [url, setUrl] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [maxClips, setMaxClips] = useState(10)
  const [durationPreset, setDurationPreset] = useState('30-60')
  const [aspectRatio, setAspectRatio] = useState(preferences?.default_aspect_ratio || '9:16')
  const [quality, setQuality] = useState(preferences?.default_quality || '1080p')
  const [validating, setValidating] = useState(false)
  const [preview, setPreview] = useState<UrlValidationResult | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const handleValidate = async () => {
    setError('')
    setPreview(null)
    if (!url.trim()) return
    setValidating(true)
    try {
      const res = await api.validateUrl(url.trim())
      setPreview(res)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not validate URL')
    } finally {
      setValidating(false)
    }
  }

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    if (!geminiConfigured) {
      setError('Add your Gemini API key in Settings before generating clips.')
      return
    }
    if (!file && !url.trim()) {
      setError('Paste a YouTube video link or upload a video file.')
      return
    }
    if (!file && !isYouTubeUrl(url.trim())) {
      setError('Please enter a valid YouTube link (youtube.com/watch?v=..., youtu.be/..., or /shorts/...).')
      return
    }

    const [minD, maxD] = durationPreset.split('-').map(Number)
    const fd = new FormData()
    if (file) {
      fd.append('file', file)
    } else {
      fd.append('url', url.trim())
      if (preview?.title) fd.append('title', preview.title)
    }
    fd.append('max_clips', String(maxClips))
    fd.append('min_duration', String(minD || 30))
    fd.append('max_duration', String(maxD || 60))
    fd.append('aspect_ratio', aspectRatio)
    fd.append('layout', preferences?.default_layout || 'smart_crop')
    fd.append('quality', quality)
    fd.append('enable_subtitles', String(preferences?.enable_subtitles ?? true))
    fd.append('silence_removal', String(preferences?.enable_silence_removal ?? false))
    fd.append('whisper_model', preferences?.whisper_model || 'base')
    fd.append('analysis_mode', 'fast')

    setSubmitting(true)
    try {
      const proj = await api.createProject(fd)
      onProjectCreated(proj)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start job')
    } finally {
      setSubmitting(false)
    }
  }

  const totalClips = projects.reduce((acc, p) => acc + (p.clip_count || 0), 0)
  const completedProjects = projects.filter((p) => p.status === 'completed').length

  return (
    <div className="max-w-6xl mx-auto space-y-10 animate-fade-in">
      {/* Hero section */}
      <section className="relative overflow-hidden rounded-3xl border border-white/[0.08] bg-[#0D101B] p-6 sm:p-10 lg:p-12">
        {/* Ambient glows */}
        <div className="pointer-events-none absolute -top-32 -left-24 w-96 h-96 rounded-full bg-purple-600/20 blur-[110px]" />
        <div className="pointer-events-none absolute -bottom-32 -right-24 w-96 h-96 rounded-full bg-blue-600/20 blur-[110px]" />

        <div className="relative z-10 max-w-3xl mx-auto text-center">
          <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-purple-500/15 border border-purple-500/30 text-purple-200 text-xs font-semibold mb-6">
            <Sparkles className="w-3.5 h-3.5 text-purple-400" />
            Gemini AI Viral Analysis + Local GPU Video Engine
          </div>
          <h1 className="text-3xl sm:text-5xl font-extrabold tracking-tight text-white leading-[1.12]">
            Turn one long video into{' '}
            <span className="gradient-text">viral short clips</span> in minutes
          </h1>
          <p className="text-zinc-400 text-sm sm:text-base mt-4 max-w-2xl mx-auto">
            Paste a YouTube link or drop a video. ClipForge AI detects hooks, tracks speakers, removes dead air, burns animated captions, and exports ready-to-post Shorts & Reels.
          </p>

          {/* Main URL Input Bar */}
          <form onSubmit={handleGenerate} className="mt-8 space-y-4 text-left">
            <div className="flex flex-col sm:flex-row gap-2.5 p-2 rounded-2xl bg-[#07090F] border border-white/[0.1] focus-within:border-purple-500/60 shadow-2xl shadow-purple-950/30 transition-colors">
              <div className="flex items-center gap-3 flex-1 px-3 py-1.5">
                <Link2 className="w-5 h-5 text-purple-400 shrink-0" />
                <input
                  type="url"
                  value={url}
                  onChange={(e) => {
                    setUrl(e.target.value)
                    setFile(null)
                    setPreview(null)
                    setError('')
                  }}
                  onBlur={() => {
                    if (url.trim() && isYouTubeUrl(url) && !preview) {
                      handleValidate()
                    }
                  }}
                  placeholder="Paste a YouTube video link (https://youtube.com/watch?v=...)"
                  className="w-full bg-transparent text-white placeholder-zinc-500 text-sm sm:text-base focus:outline-none"
                />
                {validating && <Loader2 className="w-4 h-4 text-purple-400 animate-spin shrink-0" />}
              </div>
              <button
                type="submit"
                disabled={submitting}
                className="glow-btn px-6 py-3.5 rounded-xl text-sm font-bold text-white flex items-center justify-center gap-2 shrink-0 disabled:opacity-60 transition-all"
              >
                {submitting ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    Starting...
                  </>
                ) : (
                  <>
                    <Wand2 className="w-4 h-4" />
                    Generate Clips
                  </>
                )}
              </button>
            </div>

            {/* Quick settings bar */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              <select
                value={maxClips}
                onChange={(e) => setMaxClips(Number(e.target.value))}
                aria-label="Number of clips"
                className="rounded-xl bg-[#0C0F19] border border-white/[0.08] px-3 py-2 text-xs text-zinc-200 focus:outline-none focus:border-purple-500/50"
              >
                <option value={0}>All Best Moments (Max)</option>
                {[5, 10, 15, 20, 30].map((n) => (
                  <option key={n} value={n}>
                    Up to {n} clips
                  </option>
                ))}
              </select>
              <select
                value={durationPreset}
                onChange={(e) => setDurationPreset(e.target.value)}
                aria-label="Clip duration"
                className="rounded-xl bg-[#0C0F19] border border-white/[0.08] px-3 py-2 text-xs text-zinc-200 focus:outline-none focus:border-purple-500/50"
              >
                <option value="15-30">15–30 sec</option>
                <option value="30-45">30–45 sec</option>
                <option value="30-60">30–60 sec</option>
                <option value="60-90">60–90 sec</option>
              </select>
              <select
                value={aspectRatio}
                onChange={(e) => setAspectRatio(e.target.value as typeof aspectRatio)}
                aria-label="Aspect ratio"
                className="rounded-xl bg-[#0C0F19] border border-white/[0.08] px-3 py-2 text-xs text-zinc-200 focus:outline-none focus:border-purple-500/50"
              >
                <option value="9:16">9:16 Shorts / Reels</option>
                <option value="16:9">16:9 Landscape</option>
                <option value="1:1">1:1 Square</option>
                <option value="original">Original Ratio</option>
              </select>
              <select
                value={quality}
                onChange={(e) => setQuality(e.target.value as typeof quality)}
                aria-label="Video quality"
                className="rounded-xl bg-[#0C0F19] border border-white/[0.08] px-3 py-2 text-xs text-zinc-200 focus:outline-none focus:border-purple-500/50"
              >
                <option value="720p">720p HD</option>
                <option value="1080p">1080p Full HD</option>
                <option value="4k">4K (if supported)</option>
              </select>
            </div>

            {/* URL Preview Card */}
            {preview && (
              <div className="flex items-center gap-3.5 p-3 rounded-2xl bg-white/[0.03] border border-emerald-500/30 animate-fade-in">
                {preview.thumbnail && (
                  <img
                    src={preview.thumbnail}
                    alt=""
                    className="w-24 h-14 rounded-lg object-cover shrink-0 bg-black"
                  />
                )}
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-bold text-white truncate">
                    {preview.title}
                  </div>
                  <div className="text-xs text-zinc-400 mt-0.5">
                    {preview.uploader} · {formatTime(preview.duration)} · Max {preview.max_height}p
                    {preview.supports_4k && (
                      <span className="ml-2 px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[10px] font-bold">
                        4K ready
                      </span>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* Drag and drop fallback */}
            <div className="pt-1">
              <div className="flex items-center gap-3 my-2">
                <div className="h-px flex-1 bg-white/[0.06]" />
                <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
                  Or upload a video file
                </span>
                <div className="h-px flex-1 bg-white/[0.06]" />
              </div>
              <UploadDropzone
                file={file}
                compact
                onSelect={(f) => {
                  setFile(f)
                  if (f) {
                    setUrl('')
                    setPreview(null)
                    setError('')
                  }
                }}
              />
            </div>

            {error && (
              <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 px-4 py-3 text-sm text-rose-200 flex items-center justify-between gap-3">
                <span>{error}</span>
                {!geminiConfigured && (
                  <button
                    type="button"
                    onClick={() => onNavigate('settings')}
                    className="px-3 py-1.5 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 text-xs font-semibold shrink-0"
                  >
                    Open Settings
                  </button>
                )}
              </div>
            )}

            <div className="text-center pt-1">
              <button
                type="button"
                onClick={() => onNavigate('create')}
                className="text-xs font-semibold text-purple-300 hover:text-purple-200 inline-flex items-center gap-1"
              >
                Need custom durations, subtitle styling, or AI focus prompt? Open Create Clips Studio
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </form>
        </div>
      </section>

      {/* Feature Highlights */}
      <section className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          {
            icon: Sparkles,
            title: 'AI Viral Scoring',
            desc: 'Gemini watches & listens to score hooks, emotion, clarity, and payoff (0–100).',
          },
          {
            icon: UserCheck,
            title: 'Speaker Tracking',
            desc: 'Auto face detection with smooth camera panning keeps the speaker centered.',
          },
          {
            icon: Captions,
            title: 'Animated Captions',
            desc: 'Faster-Whisper word-level timestamps with karaoke keyword highlights.',
          },
          {
            icon: Zap,
            title: 'RTX GPU Accelerated',
            desc: 'Uses NVIDIA NVENC encoding & CUDA Whisper with automatic CPU fallback.',
          },
        ].map(({ icon: Icon, title, desc }) => (
          <div
            key={title}
            className="rounded-2xl bg-[#0F121D] border border-white/[0.06] p-5 hover:border-purple-500/30 transition-colors"
          >
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-purple-500/20 to-blue-500/15 border border-purple-500/25 flex items-center justify-center mb-3.5">
              <Icon className="w-5 h-5 text-purple-300" />
            </div>
            <h3 className="font-bold text-white text-sm">{title}</h3>
            <p className="text-xs text-zinc-400 mt-1.5 leading-relaxed">{desc}</p>
          </div>
        ))}
      </section>

      {/* Stats + Recent Projects */}
      <section className="grid lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 rounded-2xl bg-[#0F121D] border border-white/[0.06] p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="font-bold text-white flex items-center gap-2">
              <FolderKanban className="w-4 h-4 text-purple-400" />
              Recent Projects
            </h2>
            <button
              onClick={() => onNavigate('projects')}
              className="text-xs font-semibold text-purple-300 hover:text-purple-200"
            >
              View all →
            </button>
          </div>
          {projects.length === 0 ? (
            <div className="text-center py-10 text-sm text-zinc-500">
              No projects yet. Paste a YouTube link or upload a video above to generate your first batch of viral clips!
            </div>
          ) : (
            <div className="space-y-2.5">
              {projects.slice(0, 4).map((p) => (
                <button
                  key={p.id}
                  onClick={() =>
                    onNavigate(p.status === 'completed' ? 'clips' : 'projects', p.id)
                  }
                  className="w-full flex items-center gap-3.5 p-3 rounded-xl bg-white/[0.02] hover:bg-white/[0.05] border border-white/[0.05] text-left transition-colors"
                >
                  {p.thumbnail_url ? (
                    <img
                      src={p.thumbnail_url}
                      alt=""
                      className="w-16 h-10 rounded-lg object-cover shrink-0 bg-black"
                    />
                  ) : (
                    <div className="w-16 h-10 rounded-lg bg-white/[0.04] flex items-center justify-center shrink-0">
                      <Film className="w-4 h-4 text-zinc-600" />
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-semibold text-white truncate">
                      {p.title}
                    </div>
                    <div className="text-xs text-zinc-500">
                      {formatRelativeDate(p.created_at)} · {p.clip_count || 0} clips
                    </div>
                  </div>
                  <span
                    className={`text-[11px] font-semibold px-2.5 py-1 rounded-full capitalize ${
                      p.status === 'completed'
                        ? 'bg-emerald-500/15 text-emerald-300'
                        : p.status === 'failed'
                        ? 'bg-rose-500/15 text-rose-300'
                        : p.status === 'cancelled'
                        ? 'bg-amber-500/15 text-amber-300'
                        : 'bg-purple-500/20 text-purple-200 animate-pulse'
                    }`}
                  >
                    {p.status}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-2xl bg-[#0F121D] border border-white/[0.06] p-5 flex flex-col justify-between gap-4">
          <h2 className="font-bold text-white">Workspace Snapshot</h2>
          <div className="space-y-3">
            <div className="p-4 rounded-xl bg-white/[0.03] border border-white/[0.05]">
              <div className="text-xs text-zinc-400">Completed Projects</div>
              <div className="text-3xl font-extrabold text-white mt-1 tabular-nums">
                {completedProjects}
              </div>
            </div>
            <div className="p-4 rounded-xl bg-white/[0.03] border border-white/[0.05]">
              <div className="text-xs text-zinc-400">Generated Clips</div>
              <div className="text-3xl font-extrabold gradient-text mt-1 tabular-nums">
                {totalClips}
              </div>
            </div>
          </div>
          <button
            onClick={() => onNavigate('clips')}
            className="w-full py-2.5 rounded-xl text-xs font-semibold bg-white/[0.06] hover:bg-white/[0.1] text-white border border-white/[0.08] transition-colors"
          >
            Browse All Generated Clips
          </button>
        </div>
      </section>
    </div>
  )
}
