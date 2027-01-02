import {
  CheckCircle2,
  CheckSquare,
  Download,
  Film,
  Loader2,
  Search,
  SlidersHorizontal,
  Square,
  X,
  Youtube,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { ClipCard } from '../components/ClipCard'
import { HighlightTimeline } from '../components/HighlightTimeline'
import { PublishYouTubeModal } from '../components/PublishYouTubeModal'
import type { Clip, Project, YouTubeUploadRecord } from '../types'

interface GeneratedClipsPageProps {
  projects: Project[]
  initialProjectId: string
  onSelectProjectFilter: (projectId: string) => void
  onEditClip: (clip: Clip) => void
  onClipDeleted: () => void
}

export function GeneratedClipsPage({
  projects,
  initialProjectId,
  onSelectProjectFilter,
  onEditClip,
  onClipDeleted,
}: GeneratedClipsPageProps) {
  const [clips, setClips] = useState<Clip[]>([])
  const [projectDetail, setProjectDetail] = useState<Project | null>(null)
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [minScore, setMinScore] = useState(0)
  const [sortBy, setSortBy] = useState('score_desc')
  const [error, setError] = useState('')
  const [publishClip, setPublishClip] = useState<Clip | null>(null)

  // Multi-select & Bulk YouTube upload state
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [bulkOpen, setBulkOpen] = useState(false)
  const [bulkPrivacy, setBulkPrivacy] = useState<'public' | 'unlisted' | 'private'>('private')
  const [bulkSchedule, setBulkSchedule] = useState('')
  const [bulkForce, setBulkForce] = useState(false)
  const [bulkMeta, setBulkMeta] = useState<Record<string, { title: string; tags: string }>>({})
  const [bulkSubmitting, setBulkSubmitting] = useState(false)
  const [bulkError, setBulkError] = useState('')
  const [bulkUploads, setBulkUploads] = useState<YouTubeUploadRecord[]>([])
  const [bulkPolling, setBulkPolling] = useState(false)

  const selectedClips = useMemo(
    () => clips.filter((c) => selectedIds.has(c.id)),
    [clips, selectedIds],
  )

  const toggleSelect = (clip: Clip) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(clip.id)) next.delete(clip.id)
      else next.add(clip.id)
      return next
    })
  }

  const toggleSelectAll = () => {
    if (selectedIds.size === clips.length && clips.length > 0) {
      setSelectedIds(new Set())
    } else {
      setSelectedIds(new Set(clips.map((c) => c.id)))
    }
  }

  const openBulkModal = () => {
    const meta: Record<string, { title: string; tags: string }> = {}
    for (const c of selectedClips) {
      meta[c.id] = {
        title: (c.youtube_title || c.title || '').slice(0, 100),
        tags: (c.hashtags || []).join(' '),
      }
    }
    setBulkMeta(meta)
    setBulkError('')
    setBulkUploads([])
    setBulkOpen(true)
  }

  // Poll YouTube upload history while bulk uploads are in flight
  useEffect(() => {
    if (!bulkPolling) return
    const idSet = new Set(bulkUploads.map((u) => u.id))
    const timer = setInterval(async () => {
      try {
        const res = await api.listYouTubeUploads(40)
        const tracked = res.filter((u) => idSet.size === 0 || idSet.has(u.id))
        if (tracked.length > 0) setBulkUploads(tracked)
        const active = tracked.some((u) => u.status === 'queued' || u.status === 'uploading')
        if (!active) {
          setBulkPolling(false)
          load()
        }
      } catch {
        // ignore transient poll errors
      }
    }, 1800)
    return () => clearInterval(timer)
  }, [bulkPolling, bulkUploads.length])

  const submitBulkUpload = async () => {
    if (selectedClips.length === 0) return
    setBulkSubmitting(true)
    setBulkError('')
    try {
      const publishAtIso = bulkSchedule ? new Date(bulkSchedule).toISOString() : undefined
      const items = selectedClips.map((c) => {
        const m = bulkMeta[c.id] || { title: c.youtube_title || c.title, tags: '' }
        const tags = m.tags
          .split(/[,\s]+/)
          .map((t) => t.replace(/^#/, '').trim())
          .filter(Boolean)
        return {
          clip_id: c.id,
          title: m.title.trim() || c.title,
          description: c.description || c.caption || '',
          hashtags: tags,
          privacy_status: bulkPrivacy,
          publish_at: publishAtIso,
        }
      })
      const res = await api.bulkUploadYouTube({
        items,
        force_reupload: bulkForce,
      })
      setBulkUploads(res.uploads || [])
      if (res.skipped && res.skipped.length > 0) {
        setBulkError(
          `Skipped ${res.skipped.length} clip(s): ` +
            res.skipped.map((s) => `${s.clip_id} (${s.reason})`).join(', '),
        )
      }
      if ((res.uploads || []).some((u) => u.status === 'queued' || u.status === 'uploading')) {
        setBulkPolling(true)
      }
    } catch (e) {
      setBulkError(e instanceof Error ? e.message : 'Bulk upload failed')
    } finally {
      setBulkSubmitting(false)
    }
  }

  useEffect(() => {
    if (!initialProjectId) {
      setProjectDetail(null)
      return
    }
    api
      .getProject(initialProjectId)
      .then((d) => setProjectDetail(d))
      .catch(() => setProjectDetail(null))
  }, [initialProjectId])

  const load = async () => {
    setLoading(true)
    setError('')
    try {
      const res = await api.listClips({
        project_id: initialProjectId || undefined,
        search,
        min_score: minScore,
        sort_by: sortBy,
      })
      setClips(res)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load clips')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    const t = setTimeout(load, 150)
    return () => clearTimeout(t)
  }, [initialProjectId, search, minScore, sortBy])

  const handleDelete = async (clip: Clip) => {
    if (!confirm(`Delete clip "${clip.title}"? This will remove the video file from disk.`)) return
    try {
      await api.deleteClip(clip.id)
      setClips((prev) => prev.filter((c) => c.id !== clip.id))
      onClipDeleted()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to delete clip')
    }
  }

  const activeProject = projects.find((p) => p.id === initialProjectId)

  return (
    <div className="max-w-7xl mx-auto space-y-6 animate-fade-in">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-white flex items-center gap-2.5">
            <Film className="w-7 h-7 text-purple-400" />
            Generated Clips
          </h1>
          <p className="text-sm text-zinc-400 mt-1">
            {activeProject
              ? `Showing clips from "${activeProject.title}"`
              : 'All generated viral clips sorted by AI score.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {clips.length > 0 && (
            <button
              type="button"
              onClick={toggleSelectAll}
              className="px-3.5 py-2.5 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] border border-white/[0.09] text-xs font-semibold text-zinc-200 flex items-center gap-1.5 transition-colors"
            >
              {selectedIds.size === clips.length ? (
                <CheckSquare className="w-4 h-4 text-purple-400" />
              ) : (
                <Square className="w-4 h-4 text-zinc-400" />
              )}
              {selectedIds.size === clips.length ? 'Clear Selection' : 'Select All'}
            </button>
          )}
          {selectedIds.size > 0 && (
            <button
              type="button"
              onClick={openBulkModal}
              className="px-4 py-2.5 rounded-xl bg-red-600/85 hover:bg-red-500 text-xs font-bold text-white flex items-center gap-1.5 shadow-lg shadow-red-950/40 transition-colors"
            >
              <Youtube className="w-4 h-4" />
              Bulk Upload to YouTube ({selectedIds.size})
            </button>
          )}
          {initialProjectId && clips.length > 0 && (
            <a
              href={api.projectZipUrl(initialProjectId)}
              className="glow-btn px-5 py-2.5 rounded-xl text-xs font-bold text-white flex items-center gap-2"
            >
              <Download className="w-4 h-4" />
              Download All as ZIP ({clips.length})
            </a>
          )}
        </div>
      </div>

      {/* Filters Bar */}
      <div className="rounded-2xl bg-[#0F121D] border border-white/[0.07] p-4 grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="flex items-center gap-2 rounded-xl bg-[#07090F] border border-white/[0.09] px-3 py-2">
          <Search className="w-4 h-4 text-zinc-500 shrink-0" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search title, hook, caption..."
            className="w-full bg-transparent text-xs text-white placeholder-zinc-500 focus:outline-none"
          />
          {search && (
            <button onClick={() => setSearch('')} className="text-zinc-500 hover:text-white">
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        <select
          value={initialProjectId}
          onChange={(e) => onSelectProjectFilter(e.target.value)}
          className="rounded-xl bg-[#07090F] border border-white/[0.09] px-3 py-2 text-xs text-white"
        >
          <option value="">All Projects</option>
          {projects
            .filter((p) => (p.clip_count || 0) > 0)
            .map((p) => (
              <option key={p.id} value={p.id}>
                {p.title} ({p.clip_count})
              </option>
            ))}
        </select>

        <div className="flex items-center gap-2 rounded-xl bg-[#07090F] border border-white/[0.09] px-3 py-2">
          <SlidersHorizontal className="w-3.5 h-3.5 text-purple-400 shrink-0" />
          <span className="text-[11px] text-zinc-400 whitespace-nowrap">
            Min Score: <b className="text-white">{minScore}</b>
          </span>
          <input
            type="range"
            min={0}
            max={95}
            step={5}
            value={minScore}
            onChange={(e) => setMinScore(Number(e.target.value))}
            className="w-full accent-purple-500"
          />
        </div>

        <select
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value)}
          className="rounded-xl bg-[#07090F] border border-white/[0.09] px-3 py-2 text-xs text-white"
        >
          <option value="score_desc">Sort: Viral Score (High → Low)</option>
          <option value="score_asc">Sort: Viral Score (Low → High)</option>
          <option value="newest">Sort: Newest First</option>
          <option value="duration_desc">Sort: Longest First</option>
          <option value="timeline">Sort: Video Timeline</option>
        </select>
      </div>

      {error && (
        <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-3.5 text-sm text-rose-200">
          {error}
        </div>
      )}

      {projectDetail && (projectDetail.candidates?.length || 0) > 0 && (
        <HighlightTimeline
          project={projectDetail}
          onGenerated={() => {
            load()
            onClipDeleted()
          }}
        />
      )}

      {loading ? (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-5">
          {[1, 2, 3, 4].map((i) => (
            <div
              key={i}
              className="h-96 rounded-2xl bg-[#111420] border border-white/[0.06] animate-pulse"
            />
          ))}
        </div>
      ) : clips.length === 0 ? (
        <div className="rounded-2xl bg-[#0F121D] border border-white/[0.06] py-16 text-center">
          <Film className="w-10 h-10 text-zinc-600 mx-auto mb-3" />
          <p className="text-sm text-zinc-400">
            No clips match your current filters.
          </p>
        </div>
      ) : (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-5">
          {clips.map((c) => (
            <ClipCard
              key={c.id}
              clip={c}
              selected={selectedIds.has(c.id)}
              onToggleSelect={toggleSelect}
              onEdit={onEditClip}
              onDelete={handleDelete}
              onPublishYouTube={(item) => setPublishClip(item)}
            />
          ))}
        </div>
      )}

      {/* Bulk YouTube Upload Modal */}
      {bulkOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
          <div className="w-full max-w-2xl max-h-[88vh] flex flex-col rounded-2xl bg-[#0F121D] border border-white/[0.1] shadow-2xl overflow-hidden">
            <div className="flex items-center justify-between px-5 py-4 border-b border-white/[0.08]">
              <div className="flex items-center gap-2.5">
                <Youtube className="w-5 h-5 text-red-400" />
                <div>
                  <h2 className="text-sm font-bold text-white">
                    Bulk Upload to YouTube Shorts ({selectedClips.length})
                  </h2>
                  <p className="text-[11px] text-zinc-400">
                    Edit SEO titles & hashtags, choose visibility or schedule, and track live progress.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setBulkOpen(false)}
                className="p-1.5 rounded-lg text-zinc-400 hover:text-white hover:bg-white/[0.08]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-4">
              {bulkUploads.length === 0 ? (
                <>
                  <div className="grid sm:grid-cols-2 gap-3">
                    <label className="space-y-1 text-xs">
                      <span className="text-zinc-400 font-semibold">Visibility</span>
                      <select
                        value={bulkPrivacy}
                        onChange={(e) => setBulkPrivacy(e.target.value as 'public' | 'unlisted' | 'private')}
                        className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                      >
                        <option value="private">Private (safest / draft)</option>
                        <option value="unlisted">Unlisted</option>
                        <option value="public">Public</option>
                      </select>
                    </label>
                    <label className="space-y-1 text-xs">
                      <span className="text-zinc-400 font-semibold">Schedule Publish (optional)</span>
                      <input
                        type="datetime-local"
                        value={bulkSchedule}
                        onChange={(e) => setBulkSchedule(e.target.value)}
                        className="w-full rounded-xl bg-[#07090F] border border-white/[0.1] px-3 py-2 text-xs text-white"
                      />
                    </label>
                  </div>

                  <label className="flex items-center gap-2 text-xs text-zinc-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={bulkForce}
                      onChange={(e) => setBulkForce(e.target.checked)}
                      className="rounded border-white/20 accent-purple-500"
                    />
                    Allow re-uploading clips that were already published to YouTube
                  </label>

                  <div className="space-y-2.5">
                    {selectedClips.map((c) => {
                      const m = bulkMeta[c.id] || { title: c.youtube_title || c.title, tags: '' }
                      return (
                        <div
                          key={c.id}
                          className="rounded-xl bg-[#07090F] border border-white/[0.07] p-3 space-y-2"
                        >
                          <div className="flex items-center justify-between text-[11px]">
                            <span className="text-zinc-400 font-semibold">Score {c.score} · {Math.round(c.duration)}s</span>
                            {c.published_youtube_url && (
                              <span className="text-amber-300">Already published (will skip unless allowed)</span>
                            )}
                          </div>
                          <input
                            type="text"
                            maxLength={100}
                            value={m.title}
                            onChange={(e) =>
                              setBulkMeta((prev) => ({
                                ...prev,
                                [c.id]: { ...m, title: e.target.value },
                              }))
                            }
                            placeholder="SEO YouTube Shorts Title"
                            className="w-full rounded-lg bg-[#0F121D] border border-white/[0.08] px-2.5 py-1.5 text-xs text-white"
                          />
                          <input
                            type="text"
                            value={m.tags}
                            onChange={(e) =>
                              setBulkMeta((prev) => ({
                                ...prev,
                                [c.id]: { ...m, tags: e.target.value },
                              }))
                            }
                            placeholder="#shorts #viral #gaming ..."
                            className="w-full rounded-lg bg-[#0F121D] border border-white/[0.08] px-2.5 py-1.5 text-[11px] text-zinc-300"
                          />
                        </div>
                      )
                    })}
                  </div>
                </>
              ) : (
                <div className="space-y-3">
                  {/* Overall Progress Bar */}
                  {(() => {
                    const total = bulkUploads.length
                    const avg = Math.round(
                      bulkUploads.reduce(
                        (acc, u) => acc + (u.status === 'completed' ? 100 : u.progress || 0),
                        0,
                      ) / Math.max(1, total),
                    )
                    const done = bulkUploads.filter(
                      (u) => u.status === 'completed' || u.status === 'failed',
                    ).length
                    return (
                      <div className="rounded-xl bg-[#07090F] border border-white/[0.08] p-3 space-y-1.5">
                        <div className="flex justify-between text-xs font-semibold">
                          <span className="text-white">
                            Overall Upload Progress ({done}/{total})
                          </span>
                          <span className="text-purple-300">{avg}%</span>
                        </div>
                        <div className="h-2 rounded-full bg-white/[0.07] overflow-hidden">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-purple-500 to-red-500 transition-all duration-300"
                            style={{ width: `${avg}%` }}
                          />
                        </div>
                      </div>
                    )
                  })()}

                  {bulkUploads.map((u) => (
                    <div
                      key={u.id}
                      className="rounded-xl bg-[#07090F] border border-white/[0.07] p-3 space-y-1.5 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-white truncate">{u.title}</span>
                        <span
                          className={`shrink-0 px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                            u.status === 'completed'
                              ? 'bg-emerald-500/20 text-emerald-300'
                              : u.status === 'failed'
                              ? 'bg-rose-500/20 text-rose-300'
                              : 'bg-purple-500/20 text-purple-300'
                          }`}
                        >
                          {u.status === 'uploading' && (
                            <Loader2 className="w-2.5 h-2.5 inline mr-1 animate-spin" />
                          )}
                          {u.status === 'completed' && (
                            <CheckCircle2 className="w-2.5 h-2.5 inline mr-1" />
                          )}
                          {u.status}
                        </span>
                      </div>
                      <div className="h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                        <div
                          className={`h-full rounded-full transition-all ${
                            u.status === 'completed'
                              ? 'bg-emerald-400'
                              : u.status === 'failed'
                              ? 'bg-rose-400'
                              : 'bg-purple-400'
                          }`}
                          style={{
                            width: `${u.status === 'completed' ? 100 : Math.max(4, Math.round(u.progress || 0))}%`,
                          }}
                        />
                      </div>
                      {u.error && <p className="text-[11px] text-rose-300">{u.error}</p>}
                      {u.url && (
                        <a
                          href={u.url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-[11px] text-emerald-300 hover:underline inline-block"
                        >
                          {u.url}
                        </a>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {bulkError && (
                <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-3 text-xs text-rose-200">
                  {bulkError}
                </div>
              )}
            </div>

            <div className="flex items-center justify-end gap-2 px-5 py-3.5 border-t border-white/[0.08] bg-[#090B13]">
              <button
                type="button"
                onClick={() => setBulkOpen(false)}
                className="px-4 py-2 rounded-xl bg-white/[0.06] hover:bg-white/[0.1] text-xs font-semibold text-zinc-200"
              >
                {bulkUploads.length > 0 ? 'Close' : 'Cancel'}
              </button>
              {bulkUploads.length === 0 && (
                <button
                  type="button"
                  disabled={bulkSubmitting}
                  onClick={submitBulkUpload}
                  className="px-5 py-2 rounded-xl bg-red-600 hover:bg-red-500 disabled:opacity-60 text-xs font-bold text-white flex items-center gap-1.5"
                >
                  {bulkSubmitting ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Youtube className="w-3.5 h-3.5" />
                  )}
                  Start Bulk Upload ({selectedClips.length})
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      <PublishYouTubeModal
        clip={publishClip}
        onClose={() => setPublishClip(null)}
        onPublished={(updated) => {
          setClips((prev) => prev.map((c) => (c.id === updated.id ? updated : c)))
        }}
      />
    </div>
  )
}
