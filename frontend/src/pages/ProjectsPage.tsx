import {
  Download,
  Film,
  FolderKanban,
  RotateCcw,
  Trash2,
  ExternalLink,
  Plus,
} from 'lucide-react'
import { api } from '../api'
import { ProgressTracker } from '../components/ProgressTracker'
import type { PageId, Project } from '../types'
import { formatRelativeDate, formatTime } from '../utils'

interface ProjectsPageProps {
  projects: Project[]
  onCancel: (projectId: string) => void
  onRetry: (projectId: string) => void
  onDelete: (projectId: string) => void
  onOpenProjectClips: (projectId: string) => void
  onNavigate: (page: PageId) => void
}

export function ProjectsPage({
  projects,
  onCancel,
  onRetry,
  onDelete,
  onOpenProjectClips,
  onNavigate,
}: ProjectsPageProps) {
  const activeProjects = projects.filter(
    (p) => p.status === 'processing' || p.status === 'queued',
  )
  const historyProjects = projects.filter(
    (p) => p.status !== 'processing' && p.status !== 'queued',
  )

  return (
    <div className="max-w-6xl mx-auto space-y-6 animate-fade-in">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-white flex items-center gap-2.5">
            <FolderKanban className="w-7 h-7 text-purple-400" />
            My Projects
          </h1>
          <p className="text-sm text-zinc-400 mt-1">
            Track live jobs and reopen past projects without re-analysing videos.
          </p>
        </div>
        <button
          onClick={() => onNavigate('create')}
          className="glow-btn px-5 py-2.5 rounded-xl text-xs font-bold text-white flex items-center gap-2"
        >
          <Plus className="w-4 h-4" />
          New Project
        </button>
      </div>

      {/* Live processing trackers */}
      {activeProjects.length > 0 && (
        <div className="space-y-4">
          <h2 className="text-xs font-bold uppercase tracking-wider text-purple-300">
            Active Processing ({activeProjects.length})
          </h2>
          {activeProjects.map((p) => (
            <ProgressTracker
              key={p.id}
              project={p}
              onCancel={() => onCancel(p.id)}
              onRetry={() => onRetry(p.id)}
              onOpenClips={() => onOpenProjectClips(p.id)}
            />
          ))}
        </div>
      )}

      {/* History */}
      {projects.length === 0 ? (
        <div className="rounded-2xl bg-[#0F121D] border border-white/[0.06] py-16 text-center">
          <Film className="w-10 h-10 text-zinc-600 mx-auto mb-3" />
          <p className="text-sm text-zinc-400">No projects saved yet.</p>
          <button
            onClick={() => onNavigate('home')}
            className="mt-4 px-5 py-2.5 rounded-xl bg-purple-600/25 hover:bg-purple-600/35 border border-purple-500/35 text-xs font-semibold text-purple-200"
          >
            Create your first clip project
          </button>
        </div>
      ) : (
        <div className="space-y-3">
          {activeProjects.length > 0 && historyProjects.length > 0 && (
            <h2 className="text-xs font-bold uppercase tracking-wider text-zinc-500 pt-2">
              Project History ({historyProjects.length})
            </h2>
          )}
          <div className="grid gap-3.5">
            {historyProjects.map((p) => (
              <div
                key={p.id}
                className="rounded-2xl bg-[#0F121D] border border-white/[0.07] hover:border-purple-500/30 p-4 transition-all"
              >
                {p.status === 'failed' || p.status === 'cancelled' || p.status === 'paused_quota' ? (
                  <ProgressTracker
                    project={p}
                    onCancel={() => onCancel(p.id)}
                    onRetry={() => onRetry(p.id)}
                  />
                ) : (
                  <div className="flex flex-col sm:flex-row sm:items-center gap-4">
                    {p.thumbnail_url ? (
                      <img
                        src={p.thumbnail_url}
                        alt=""
                        className="w-full sm:w-36 h-20 rounded-xl object-cover bg-black shrink-0"
                      />
                    ) : (
                      <div className="w-full sm:w-36 h-20 rounded-xl bg-white/[0.04] flex items-center justify-center shrink-0">
                        <Film className="w-6 h-6 text-zinc-600" />
                      </div>
                    )}

                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="font-bold text-white text-base truncate max-w-md">
                          {p.title}
                        </h3>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-500/15 text-emerald-300 border border-emerald-500/25">
                          Completed
                        </span>
                      </div>
                      <div className="text-xs text-zinc-400 flex flex-wrap items-center gap-x-3 gap-y-1">
                        <span>{formatRelativeDate(p.created_at)}</span>
                        <span>· {p.clip_count || 0} clips</span>
                        {(p.top_score || 0) > 0 && (
                          <span className="text-purple-300 font-semibold">
                            · Top score {p.top_score}
                          </span>
                        )}
                        {p.duration > 0 && <span>· Source {formatTime(p.duration)}</span>}
                        <span className="uppercase text-[10px] px-1.5 py-0.5 rounded bg-white/[0.05] text-zinc-400">
                          {p.settings?.aspect_ratio || '9:16'} · {p.settings?.quality || '1080p'}
                        </span>
                      </div>
                      {p.source_url && (
                        <a
                          href={p.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-[11px] text-zinc-500 hover:text-purple-300 truncate max-w-md"
                        >
                          <ExternalLink className="w-3 h-3" />
                          {p.source_url}
                        </a>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      <button
                        onClick={() => onOpenProjectClips(p.id)}
                        className="px-4 py-2 rounded-xl text-xs font-bold glow-btn text-white"
                      >
                        Open Clips ({p.clip_count || 0})
                      </button>
                      {(p.clip_count || 0) > 0 && (
                        <a
                          href={api.projectZipUrl(p.id)}
                          className="p-2 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] border border-white/[0.08] text-zinc-200"
                          title="Download all as ZIP"
                        >
                          <Download className="w-4 h-4" />
                        </a>
                      )}
                      <button
                        onClick={() => onRetry(p.id)}
                        className="p-2 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] border border-white/[0.08] text-zinc-300"
                        title="Re-run with current settings (uses cache)"
                      >
                        <RotateCcw className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => onDelete(p.id)}
                        className="p-2 rounded-xl bg-white/[0.04] hover:bg-rose-500/20 border border-white/[0.08] hover:border-rose-500/30 text-zinc-400 hover:text-rose-300"
                        title="Delete project"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
