import {
  Check,
  CheckSquare,
  Clock,
  Copy,
  Download,
  Edit3,
  ExternalLink,
  Pause,
  Play,
  Sparkles,
  Square,
  Trash2,
  Youtube,
} from 'lucide-react'
import { useRef, useState } from 'react'
import type { Clip } from '../types'
import { formatTime, scoreColor } from '../utils'

interface ClipCardProps {
  clip: Clip
  onEdit: (clip: Clip) => void
  onDelete: (clip: Clip) => void
  onPublishYouTube?: (clip: Clip) => void
  selected?: boolean
  onToggleSelect?: (clip: Clip) => void
}

export function ClipCard({
  clip,
  onEdit,
  onDelete,
  onPublishYouTube,
  selected = false,
  onToggleSelect,
}: ClipCardProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const [playing, setPlaying] = useState(false)
  const [copied, setCopied] = useState(false)

  const togglePlay = () => {
    const v = videoRef.current
    if (!v) return
    if (v.paused) {
      v.play().catch(() => {})
    } else {
      v.pause()
    }
  }

  const copyCaption = async () => {
    const text =
      clip.caption ||
      `${clip.title}\n\n${clip.description}\n\n${(clip.hashtags || []).join(' ')}`
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {
      // ignore
    }
  }

  const cacheBust = clip.updated_at ? `?v=${Math.floor(clip.updated_at)}` : ''
  const videoSrc = clip.video_url ? `${clip.video_url}${cacheBust}` : ''
  const posterSrc = clip.thumbnail_url ? `${clip.thumbnail_url}${cacheBust}` : undefined

  const aspectClass =
    clip.aspect_ratio === '16:9'
      ? 'aspect-video'
      : clip.aspect_ratio === '1:1'
      ? 'aspect-square'
      : 'aspect-[9/16]'

  return (
    <article
      className={`group flex flex-col rounded-2xl bg-[#111420] border overflow-hidden transition-all duration-200 hover:-translate-y-0.5 hover:shadow-xl hover:shadow-purple-950/30 ${
        selected
          ? 'border-purple-400/80 ring-1 ring-purple-500/40'
          : 'border-white/[0.07] hover:border-purple-500/40'
      }`}
    >
      {/* Video Preview */}
      <div className={`relative w-full ${aspectClass} bg-black overflow-hidden`}>
        {videoSrc ? (
          <video
            ref={videoRef}
            src={videoSrc}
            poster={posterSrc}
            preload="metadata"
            playsInline
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onEnded={() => setPlaying(false)}
            onClick={togglePlay}
            className="w-full h-full object-contain cursor-pointer bg-black"
          />
        ) : (
          <div className="w-full h-full flex items-center justify-center text-zinc-500 text-sm">
            No preview
          </div>
        )}

        {/* Top Badges */}
        <div className="absolute top-3 inset-x-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            {onToggleSelect && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onToggleSelect(clip)
                }}
                aria-label={selected ? 'Deselect clip' : 'Select clip for bulk upload'}
                className={`p-1 rounded-lg backdrop-blur-md border transition-colors ${
                  selected
                    ? 'bg-purple-600/90 border-purple-400 text-white'
                    : 'bg-black/65 border-white/20 text-zinc-200 hover:bg-black/85'
                }`}
              >
                {selected ? (
                  <CheckSquare className="w-3.5 h-3.5" />
                ) : (
                  <Square className="w-3.5 h-3.5" />
                )}
              </button>
            )}
            <span
              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-extrabold border backdrop-blur-md pointer-events-none ${scoreColor(
                clip.score,
              )}`}
            >
              <Sparkles className="w-3 h-3" />
              {clip.score}
            </span>
          </div>
          <span className="inline-flex items-center gap-1 px-2 py-1 rounded-full text-[11px] font-semibold bg-black/70 text-zinc-100 border border-white/10 backdrop-blur-md pointer-events-none">
            <Clock className="w-3 h-3 text-purple-300" />
            {formatTime(clip.duration)}
          </span>
        </div>

        {/* Play/Pause Overlay Button */}
        <button
          onClick={togglePlay}
          aria-label={playing ? 'Pause video' : 'Play video'}
          className={`absolute bottom-3 right-3 w-10 h-10 rounded-full flex items-center justify-center backdrop-blur-md border border-white/20 transition-all ${
            playing
              ? 'bg-black/60 text-white opacity-80 hover:opacity-100'
              : 'bg-purple-600/85 hover:bg-purple-500 text-white shadow-lg shadow-purple-900/50'
          }`}
        >
          {playing ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4 ml-0.5" />}
        </button>

        {/* Aspect ratio pill */}
        <span className="absolute bottom-3 left-3 px-2 py-0.5 rounded-md text-[10px] font-bold uppercase tracking-wider bg-black/70 text-zinc-300 border border-white/10">
          {clip.aspect_ratio} · {clip.quality}
        </span>
      </div>

      {/* Info Body */}
      <div className="flex flex-col flex-1 p-4">
        <div className="flex items-start justify-between gap-2 mb-1.5">
          <h3 className="font-bold text-[15px] text-white leading-snug line-clamp-2">
            {clip.title}
          </h3>
        </div>

        <div className="text-[11px] text-zinc-500 font-medium mb-2.5">
          Source: {formatTime(clip.orig_start)} – {formatTime(clip.orig_end)}
          {clip.silence_removed && (
            <span className="ml-2 px-1.5 py-0.5 rounded bg-indigo-500/15 text-indigo-300 text-[10px]">
              Silence cut
            </span>
          )}
        </div>

        {clip.caption && (
          <p className="text-xs text-zinc-300/90 leading-relaxed line-clamp-3 mb-3 flex-1">
            {clip.caption}
          </p>
        )}

        {clip.hashtags && clip.hashtags.length > 0 && (
          <div className="flex flex-wrap gap-1 mb-3.5">
            {clip.hashtags.slice(0, 4).map((tag) => (
              <span
                key={tag}
                className="text-[10px] font-medium px-2 py-0.5 rounded-full bg-purple-500/10 text-purple-300 border border-purple-500/20"
              >
                {tag.startsWith('#') ? tag : `#${tag}`}
              </span>
            ))}
          </div>
        )}

        {/* Action buttons */}
        <div className="space-y-1.5 pt-3 border-t border-white/[0.06]">
          {onPublishYouTube && (
            clip.published_youtube_url ? (
              <a
                href={clip.published_youtube_url}
                target="_blank"
                rel="noreferrer"
                className="w-full flex items-center justify-center gap-1.5 py-2 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border border-emerald-500/30 text-[11px] font-bold transition-colors"
              >
                <Youtube className="w-3.5 h-3.5" />
                Published on YouTube <ExternalLink className="w-3 h-3" />
              </a>
            ) : (
              <button
                type="button"
                onClick={() => onPublishYouTube(clip)}
                className="w-full flex items-center justify-center gap-1.5 py-2 rounded-xl bg-red-600/20 hover:bg-red-600/35 text-red-200 border border-red-500/35 text-[11px] font-bold transition-colors"
              >
                <Youtube className="w-3.5 h-3.5" />
                Upload to YouTube Shorts
              </button>
            )
          )}
          <div className="grid grid-cols-4 gap-1.5">
          <a
            href={clip.download_url}
            download
            title="Download clip"
            className="flex flex-col items-center justify-center gap-1 py-2 rounded-xl bg-gradient-to-b from-purple-600/30 to-blue-600/25 hover:from-purple-600/45 hover:to-blue-600/40 text-purple-100 border border-purple-500/30 text-[10px] font-semibold transition-all"
          >
            <Download className="w-3.5 h-3.5" />
            Save
          </a>
          <button
            onClick={() => onEdit(clip)}
            title="Edit clip"
            className="flex flex-col items-center justify-center gap-1 py-2 rounded-xl bg-white/[0.04] hover:bg-white/[0.09] text-zinc-200 border border-white/[0.07] text-[10px] font-semibold transition-colors"
          >
            <Edit3 className="w-3.5 h-3.5" />
            Edit
          </button>
          <button
            onClick={copyCaption}
            title="Copy caption"
            className="flex flex-col items-center justify-center gap-1 py-2 rounded-xl bg-white/[0.04] hover:bg-white/[0.09] text-zinc-200 border border-white/[0.07] text-[10px] font-semibold transition-colors"
          >
            {copied ? (
              <Check className="w-3.5 h-3.5 text-emerald-400" />
            ) : (
              <Copy className="w-3.5 h-3.5" />
            )}
            {copied ? 'Copied' : 'Copy'}
          </button>
          <button
            onClick={() => onDelete(clip)}
            title="Delete clip"
            className="flex flex-col items-center justify-center gap-1 py-2 rounded-xl bg-white/[0.04] hover:bg-rose-500/20 text-zinc-400 hover:text-rose-300 border border-white/[0.07] hover:border-rose-500/30 text-[10px] font-semibold transition-colors"
          >
            <Trash2 className="w-3.5 h-3.5" />
            Delete
          </button>
          </div>
        </div>
      </div>
    </article>
  )
}
