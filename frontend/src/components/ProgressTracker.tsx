import {
  CheckCircle2,
  Loader2,
  RotateCcw,
  StopCircle,
  AlertTriangle,
  XCircle,
} from 'lucide-react'
import type { Project } from '../types'

const STAGES: { key: string; label: string }[] = [
  { key: 'validating', label: 'Validating video URL' },
  { key: 'importing', label: 'Importing video' },
  { key: 'extracting_audio', label: 'Extracting audio' },
  { key: 'transcribing', label: 'Transcribing speech' },
  { key: 'analysing', label: 'Analysing video' },
  { key: 'finding_moments', label: 'Finding viral moments' },
  { key: 'ranking', label: 'Ranking clips' },
  { key: 'tracking', label: 'Tracking speakers' },
  { key: 'captions', label: 'Generating captions' },
  { key: 'rendering', label: 'Rendering clips' },
  { key: 'completed', label: 'Completed' },
]

interface ProgressTrackerProps {
  project: Project
  onCancel: () => void
  onRetry: () => void
  onOpenClips?: () => void
}

export function ProgressTracker({
  project,
  onCancel,
  onRetry,
  onOpenClips,
}: ProgressTrackerProps) {
  const currentIdx = STAGES.findIndex((s) => s.key === project.stage)
  const isRunning = project.status === 'processing' || project.status === 'queued'
  const isDone = project.status === 'completed'
  const isFailed = project.status === 'failed'
  const isCancelled = project.status === 'cancelled'

  return (
    <div className="rounded-2xl bg-[#111420] border border-white/[0.08] p-6 animate-fade-in">
      <div className="flex flex-wrap items-start justify-between gap-4 mb-5">
        <div>
          <div className="flex items-center gap-2.5">
            {isRunning && <Loader2 className="w-5 h-5 text-purple-400 animate-spin" />}
            {isDone && <CheckCircle2 className="w-5 h-5 text-emerald-400" />}
            {isFailed && <XCircle className="w-5 h-5 text-rose-400" />}
            {isCancelled && <StopCircle className="w-5 h-5 text-amber-400" />}
            <h3 className="text-lg font-bold text-white truncate max-w-xl">
              {project.title}
            </h3>
          </div>
          <p className="text-sm text-zinc-400 mt-1">
            {project.stage_detail || project.stage}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-2xl font-extrabold tabular-nums gradient-text">
            {Math.round(project.progress)}%
          </span>
          {isRunning && (
            <button
              onClick={onCancel}
              className="ml-2 px-3.5 py-2 rounded-xl text-xs font-semibold bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/30 flex items-center gap-1.5 transition-colors"
            >
              <StopCircle className="w-3.5 h-3.5" />
              Cancel
            </button>
          )}
          {(isFailed || isCancelled) && (
            <button
              onClick={onRetry}
              className="ml-2 px-3.5 py-2 rounded-xl text-xs font-semibold bg-purple-500/20 hover:bg-purple-500/30 text-purple-200 border border-purple-500/35 flex items-center gap-1.5 transition-colors"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Retry
            </button>
          )}
          {isDone && onOpenClips && (
            <button
              onClick={onOpenClips}
              className="ml-2 px-4 py-2 rounded-xl text-xs font-semibold glow-btn text-white transition-all"
            >
              View {project.clip_count ?? 0} Clips
            </button>
          )}
        </div>
      </div>

      {/* Progress bar */}
      <div className="h-2.5 w-full rounded-full bg-white/[0.06] overflow-hidden mb-5">
        <div
          className={`h-full rounded-full transition-all duration-500 ${
            isFailed
              ? 'bg-rose-500'
              : isCancelled
              ? 'bg-amber-500'
              : isDone
              ? 'bg-gradient-to-r from-emerald-500 to-teal-400'
              : 'bg-gradient-to-r from-purple-500 via-indigo-500 to-blue-500'
          }`}
          style={{ width: `${Math.max(isRunning ? 3 : 0, Math.min(100, project.progress))}%` }}
        />
      </div>

      {/* Error banner */}
      {isFailed && project.error && (
        <div className="mb-5 rounded-xl bg-rose-500/10 border border-rose-500/30 p-3.5 text-sm text-rose-200 flex items-start gap-2.5">
          <XCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-400" />
          <div>
            {project.error_code && (
              <span className="font-mono text-[11px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-300 mr-2">
                {project.error_code}
              </span>
            )}
            <span>{project.error}</span>
          </div>
        </div>
      )}

      {/* Warning banner */}
      {project.warning && (
        <div className="mb-5 rounded-xl bg-amber-500/10 border border-amber-500/25 p-3 text-xs text-amber-200 flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
          <span>{project.warning}</span>
        </div>
      )}

      {/* Stage grid */}
      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2">
        {STAGES.map((st, idx) => {
          const completed = isDone || (currentIdx >= 0 && idx < currentIdx)
          const active = isRunning && st.key === project.stage
          return (
            <div
              key={st.key}
              className={`flex items-center gap-2 px-3 py-2 rounded-xl text-xs border transition-all ${
                completed
                  ? 'bg-emerald-500/10 border-emerald-500/25 text-emerald-300'
                  : active
                  ? 'bg-purple-500/15 border-purple-500/40 text-purple-100 font-semibold shadow-sm shadow-purple-900/30'
                  : 'bg-white/[0.02] border-white/[0.05] text-zinc-500'
              }`}
            >
              {completed ? (
                <CheckCircle2 className="w-3.5 h-3.5 shrink-0 text-emerald-400" />
              ) : active ? (
                <Loader2 className="w-3.5 h-3.5 shrink-0 text-purple-400 animate-spin" />
              ) : (
                <span className="w-3.5 h-3.5 rounded-full border border-zinc-600 shrink-0" />
              )}
              <span className="truncate">{st.label}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}
