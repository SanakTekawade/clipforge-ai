import { CheckCircle2, ExternalLink, Loader2, Upload, X, Youtube } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api'
import type { Clip, YouTubeAuthStatus, YouTubePublishResult } from '../types'

interface PublishYouTubeModalProps {
  clip: Clip | null
  onClose: () => void
  onPublished: (updatedClip: Clip) => void
}

export function PublishYouTubeModal({ clip, onClose, onPublished }: PublishYouTubeModalProps) {
  const [status, setStatus] = useState<YouTubeAuthStatus | null>(null)
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [hashtagsText, setHashtagsText] = useState('')
  const [privacy, setPrivacy] = useState<'private' | 'unlisted' | 'public'>('private')
  const [madeForKids, setMadeForKids] = useState(false)
  const [scheduleAt, setScheduleAt] = useState('')
  const [forceReupload, setForceReupload] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<YouTubePublishResult | null>(null)

  useEffect(() => {
    if (!clip) return
    setTitle(clip.youtube_title || clip.title || '')
    setDescription(clip.description || clip.caption || '')
    setHashtagsText((clip.hashtags || []).join(' '))
    setPrivacy('private')
    setMadeForKids(false)
    setError('')
    setResult(null)
    api
      .getYouTubeStatus()
      .then((s) => setStatus(s))
      .catch(() => setStatus(null))
  }, [clip])

  if (!clip) return null

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault()
    setUploading(true)
    setError('')
    try {
      const tags = hashtagsText
        .split(/[\s,]+/)
        .map((t) => t.trim())
        .filter(Boolean)
      const isoSchedule = scheduleAt ? new Date(scheduleAt).toISOString() : undefined
      const res = await api.publishClipToYouTube(clip.id, {
        title: title.trim(),
        description: description.trim(),
        hashtags: tags,
        privacy_status: isoSchedule ? 'private' : privacy,
        made_for_kids: madeForKids,
        publish_at: isoSchedule,
        force_reupload: forceReupload,
      })
      setResult(res)
      if (res.clip) onPublished(res.clip)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed')
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4 animate-fade-in">
      <div className="w-full max-w-lg rounded-2xl bg-[#10131E] border border-white/[0.1] shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between px-5 py-4 border-b border-white/[0.07]">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-red-600/20 border border-red-500/35 flex items-center justify-center">
              <Youtube className="w-4 h-4 text-red-400" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-white">Upload to YouTube Shorts</h2>
              <p className="text-[11px] text-zinc-400">
                {status?.connected
                  ? `Connected: ${status.channel_title}`
                  : 'Connect your channel in Settings first'}
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-zinc-400 hover:text-white hover:bg-white/10"
            aria-label="Close"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5">
          {result ? (
            <div className="space-y-4 text-center py-3">
              <CheckCircle2 className="w-12 h-12 text-emerald-400 mx-auto" />
              <div>
                <h3 className="text-lg font-bold text-white">Uploaded to YouTube!</h3>
                <p className="text-xs text-zinc-400 mt-1">
                  Privacy: <b className="text-zinc-200 uppercase">{result.privacy_status}</b>
                </p>
              </div>
              <div className="flex flex-wrap justify-center gap-2.5 pt-2">
                <a
                  href={result.url}
                  target="_blank"
                  rel="noreferrer"
                  className="glow-btn px-4 py-2.5 rounded-xl text-xs font-bold text-white inline-flex items-center gap-1.5"
                >
                  Open YouTube Short <ExternalLink className="w-3.5 h-3.5" />
                </a>
                <a
                  href={result.studio_url}
                  target="_blank"
                  rel="noreferrer"
                  className="px-4 py-2.5 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] border border-white/[0.1] text-xs font-semibold text-white inline-flex items-center gap-1.5"
                >
                  Edit in Studio <ExternalLink className="w-3.5 h-3.5" />
                </a>
              </div>
            </div>
          ) : (
            <form onSubmit={handleUpload} className="space-y-4">
              {status && !status.connected && (
                <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-3 text-xs text-amber-200">
                  YouTube is not connected yet. Open <b>Settings → YouTube Shorts Auto-Upload</b> to save your Google OAuth credentials and connect your channel.
                </div>
              )}

              <label className="block space-y-1">
                <span className="text-xs font-semibold text-zinc-300">
                  Title (max 100 chars · #Shorts auto-added)
                </span>
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  maxLength={100}
                  required
                  className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white focus:outline-none focus:border-purple-500/60"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-xs font-semibold text-zinc-300">Description</span>
                <textarea
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white focus:outline-none focus:border-purple-500/60"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-xs font-semibold text-zinc-300">Hashtags / Tags</span>
                <input
                  value={hashtagsText}
                  onChange={(e) => setHashtagsText(e.target.value)}
                  placeholder="#shorts #gaming #viral"
                  className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white focus:outline-none focus:border-purple-500/60"
                />
              </label>

              <div className="grid grid-cols-2 gap-3 items-center">
                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-zinc-300">Visibility</span>
                  <select
                    value={privacy}
                    onChange={(e) =>
                      setPrivacy(e.target.value as 'private' | 'unlisted' | 'public')
                    }
                    className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                  >
                    <option value="private">Private (Recommended)</option>
                    <option value="unlisted">Unlisted</option>
                    <option value="public">Public</option>
                  </select>
                </label>

                <label className="inline-flex items-center gap-2 pt-5 text-xs text-zinc-200 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={madeForKids}
                    onChange={(e) => setMadeForKids(e.target.checked)}
                    className="accent-purple-500 w-4 h-4"
                  />
                  Made for kids
                </label>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center">
                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-zinc-300">
                    Schedule Publish (optional)
                  </span>
                  <input
                    type="datetime-local"
                    value={scheduleAt}
                    onChange={(e) => setScheduleAt(e.target.value)}
                    className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                  />
                </label>
                <label className="inline-flex items-center gap-2 pt-5 text-xs text-zinc-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={forceReupload}
                    onChange={(e) => setForceReupload(e.target.checked)}
                    className="accent-purple-500 w-4 h-4"
                  />
                  Allow re-upload (if already posted)
                </label>
              </div>

              {error && (
                <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-3 text-xs text-rose-200">
                  {error}
                </div>
              )}

              <div className="flex justify-end gap-2 pt-2 border-t border-white/[0.07]">
                <button
                  type="button"
                  onClick={onClose}
                  className="px-4 py-2 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] text-xs font-semibold text-zinc-300"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={uploading || Boolean(status && !status.connected)}
                  className="px-5 py-2 rounded-xl bg-red-600 hover:bg-red-500 text-xs font-bold text-white flex items-center gap-1.5 disabled:opacity-50"
                >
                  {uploading ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      Uploading...
                    </>
                  ) : (
                    <>
                      <Upload className="w-3.5 h-3.5" />
                      Upload to YouTube
                    </>
                  )}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  )
}
