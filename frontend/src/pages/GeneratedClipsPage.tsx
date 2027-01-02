import { Download, Film, Search, SlidersHorizontal, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api'
import { ClipCard } from '../components/ClipCard'
import { HighlightTimeline } from '../components/HighlightTimeline'
import { PublishYouTubeModal } from '../components/PublishYouTubeModal'
import type { Clip, Project } from '../types'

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
              onEdit={onEditClip}
              onDelete={handleDelete}
              onPublishYouTube={(item) => setPublishClip(item)}
            />
          ))}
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
