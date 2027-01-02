import { CheckSquare, Loader2, Sparkles, Square, Wand2, Activity, Smile, Volume2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { api } from '../api'
import type { Project, TimelineMoment } from '../types'
import { formatTime } from '../utils'

interface HighlightTimelineProps {
  project: Project
  onGenerated: () => void
}

function tierColor(score: number): { bg: string; border: string; text: string; label: string } {
  if (score >= 75) {
    return {
      bg: 'bg-emerald-500/75 hover:bg-emerald-400',
      border: 'border-emerald-400/50',
      text: 'text-emerald-300',
      label: 'High',
    }
  }
  if (score >= 50) {
    return {
      bg: 'bg-amber-400/80 hover:bg-amber-300',
      border: 'border-amber-400/50',
      text: 'text-amber-300',
      label: 'Medium',
    }
  }
  return {
    bg: 'bg-rose-500/75 hover:bg-rose-400',
    border: 'border-rose-400/50',
    text: 'text-rose-300',
    label: 'Low',
  }
}

export function HighlightTimeline({ project, onGenerated }: HighlightTimelineProps) {
  const candidates = project.candidates || []
  const totalDur = Math.max(1, project.duration || Math.max(...candidates.map((c) => c.orig_end), 60))

  const [limit, setLimit] = useState<5 | 10 | 20>(10)
  const [sortBy, setSortBy] = useState<'score' | 'time'>('score')
  const [activeIdx, setActiveIdx] = useState<number>(0)
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [customStart, setCustomStart] = useState<number | null>(null)
  const [customEnd, setCustomEnd] = useState<number | null>(null)
  const [generating, setGenerating] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const visibleMoments = useMemo(() => {
    const withIdx = candidates.map((m, idx) => ({ ...m, _idx: idx }))
    const sorted = [...withIdx].sort((a, b) =>
      sortBy === 'score' ? b.score - a.score : a.orig_start - b.orig_start,
    )
    return sorted.slice(0, limit)
  }, [candidates, sortBy, limit])

  const activeMoment: (TimelineMoment & { _idx: number }) | null =
    visibleMoments.find((m) => m._idx === activeIdx) || visibleMoments[0] || null

  const editStart = customStart ?? activeMoment?.orig_start ?? 0
  const editEnd = customEnd ?? activeMoment?.orig_end ?? Math.min(totalDur, 30)

  const handleSelectMoment = (m: TimelineMoment & { _idx: number }) => {
    setActiveIdx(m._idx)
    setCustomStart(m.orig_start)
    setCustomEnd(m.orig_end)
    setMessage('')
    setError('')
  }

  const handleBarClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    const pct = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
    const clickedSec = Math.round(pct * totalDur * 10) / 10
    setCustomStart(Math.max(0, clickedSec))
    setCustomEnd(Math.min(totalDur, Math.round((clickedSec + 35) * 10) / 10))
    setMessage(`Selected custom section: ${formatTime(clickedSec)} – ${formatTime(Math.min(totalDur, clickedSec + 35))}`)
  }

  const toggleChecked = (idx: number) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(idx)) next.delete(idx)
      else next.add(idx)
      return next
    })
  }

  const generateActive = async () => {
    if (editEnd <= editStart + 1) {
      setError('End timestamp must be at least 1 second after start.')
      return
    }
    setGenerating(true)
    setError('')
    setMessage('')
    try {
      const payload: Record<string, unknown> = activeMoment
        ? { ...activeMoment, orig_start: editStart, orig_end: editEnd }
        : { title: `Highlight ${formatTime(editStart)}`, orig_start: editStart, orig_end: editEnd, score: 65 }
      const res = await api.generateFromMoments(project.id, [payload])
      setMessage(`Generated ${res.created} clip from cached analysis (no re-analysis)!`)
      onGenerated()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Generation failed')
    } finally {
      setGenerating(false)
    }
  }

  const generateBatch = async () => {
    if (selected.size === 0) return
    const items = candidates
      .map((m, idx) => ({ ...m, _idx: idx }))
      .filter((m) => selected.has(m._idx))
    setGenerating(true)
    setError('')
    setMessage('')
    try {
      const res = await api.generateFromMoments(project.id, items)
      setMessage(`Batch generated ${res.created} clip(s) cleanly!`)
      setSelected(new Set())
      onGenerated()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Batch generation failed')
    } finally {
      setGenerating(false)
    }
  }

  const generateAllBest = async () => {
    if (candidates.length === 0) return
    setGenerating(true)
    setError('')
    setMessage('')
    try {
      const res = await api.generateFromMoments(
        project.id,
        candidates.map((c) => ({ ...c }) as unknown as Record<string, unknown>),
      )
      setMessage(`Generated all ${res.created} best moment clip(s) from cached analysis!`)
      onGenerated()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Generate all failed')
    } finally {
      setGenerating(false)
    }
  }

  if (candidates.length === 0) return null

  return (
    <section className="rounded-2xl bg-[#0F121D] border border-white/[0.08] p-5 space-y-5 animate-fade-in">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-white flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-purple-400" />
            AI Best Moment Timeline
          </h2>
          <p className="text-xs text-zinc-400 mt-0.5">
            Click any highlighted band or point on the timeline to inspect, trim, or batch-generate clips using cached analysis.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <span className="inline-flex items-center gap-1.5 text-zinc-300">
            <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500" /> High
          </span>
          <span className="inline-flex items-center gap-1.5 text-zinc-300">
            <span className="w-2.5 h-2.5 rounded-sm bg-amber-400" /> Medium
          </span>
          <span className="inline-flex items-center gap-1.5 text-zinc-300">
            <span className="w-2.5 h-2.5 rounded-sm bg-rose-500" /> Low
          </span>
          <span className="inline-flex items-center gap-1.5 text-zinc-400">
            <span className="w-2.5 h-2.5 rounded-sm bg-zinc-700" /> Unanalysed
          </span>

          <select
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value) as 5 | 10 | 20)}
            className="ml-2 rounded-lg bg-[#07090F] border border-white/[0.1] px-2.5 py-1 text-xs text-white"
          >
            <option value={5}>Top 5</option>
            <option value={10}>Top 10</option>
            <option value={20}>Top 20</option>
          </select>

          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as 'score' | 'time')}
            className="rounded-lg bg-[#07090F] border border-white/[0.1] px-2.5 py-1 text-xs text-white"
          >
            <option value="score">Sort: Viral Score</option>
            <option value="time">Sort: Timeline</option>
          </select>

          <button
            type="button"
            disabled={generating}
            onClick={generateAllBest}
            className="ml-1 glow-btn px-3 py-1 rounded-lg text-[11px] font-bold text-white flex items-center gap-1 disabled:opacity-60"
          >
            {generating ? <Loader2 className="w-3 h-3 animate-spin" /> : <Sparkles className="w-3 h-3" />}
            Generate All Best Moments ({candidates.length})
          </button>
        </div>
      </div>

      {/* Main Interactive Full-Duration Timeline Bar */}
      <div className="space-y-1.5">
        <div
          onClick={handleBarClick}
          title="Click anywhere on the timeline to select a custom clip range"
          className="relative h-14 w-full rounded-xl bg-zinc-800/80 border border-white/[0.08] overflow-hidden cursor-crosshair"
        >
          {visibleMoments.map((m) => {
            const leftPct = Math.max(0, Math.min(100, (m.orig_start / totalDur) * 100))
            const widthPct = Math.max(1.2, Math.min(100 - leftPct, ((m.orig_end - m.orig_start) / totalDur) * 100))
            const tier = tierColor(m.score)
            const isAct = activeMoment?._idx === m._idx
            return (
              <button
                key={`${m._idx}-${m.orig_start}`}
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  handleSelectMoment(m)
                }}
                title={`[${m.score}] ${m.title} (${formatTime(m.orig_start)}–${formatTime(m.orig_end)})`}
                style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                className={`absolute top-1.5 bottom-1.5 rounded-md transition-all ${tier.bg} ${
                  isAct ? 'ring-2 ring-white z-10' : 'opacity-90'
                }`}
              />
            )
          })}

          {/* Custom selection marker */}
          {editEnd > editStart && (
            <div
              style={{
                left: `${Math.max(0, (editStart / totalDur) * 100)}%`,
                width: `${Math.max(0.8, ((editEnd - editStart) / totalDur) * 100)}%`,
              }}
              className="pointer-events-none absolute inset-y-0 border-x-2 border-purple-300 bg-purple-400/15"
            />
          )}
        </div>
        <div className="flex justify-between text-[10px] text-zinc-500 font-mono">
          <span>0:00</span>
          <span>{formatTime(totalDur * 0.25)}</span>
          <span>{formatTime(totalDur * 0.5)}</span>
          <span>{formatTime(totalDur * 0.75)}</span>
          <span>{formatTime(totalDur)}</span>
        </div>
      </div>

      {/* Selected Moment Details & Manual Timestamp Controls */}
      {activeMoment && (
        <div className="rounded-xl bg-[#090B13] border border-white/[0.07] p-4 grid lg:grid-cols-12 gap-4 items-center">
          <div className="lg:col-span-6 space-y-1.5">
            <div className="flex items-center gap-2">
              <span className={`px-2 py-0.5 rounded-full text-[11px] font-extrabold border ${tierColor(activeMoment.score).border} ${tierColor(activeMoment.score).text}`}>
                Score {activeMoment.score}/100
              </span>
              <span className="font-bold text-sm text-white truncate">{activeMoment.title}</span>
            </div>
            <p className="text-xs text-zinc-400 line-clamp-2">{activeMoment.reason || activeMoment.description}</p>

            {/* Signal Intensities */}
            <div className="grid grid-cols-3 gap-2 pt-1 text-[10px]">
              {[
                { icon: Activity, label: 'Action', val: activeMoment.action_intensity ?? 55, color: 'bg-sky-400' },
                { icon: Smile, label: 'Reaction', val: activeMoment.reaction_intensity ?? 55, color: 'bg-purple-400' },
                { icon: Volume2, label: 'Audio', val: activeMoment.audio_intensity ?? 55, color: 'bg-amber-400' },
              ].map(({ icon: Icon, label, val, color }) => (
                <div key={label} className="space-y-1">
                  <div className="flex items-center justify-between text-zinc-400">
                    <span className="flex items-center gap-1"><Icon className="w-3 h-3" />{label}</span>
                    <span className="text-zinc-200 font-bold">{val}</span>
                  </div>
                  <div className="h-1.5 rounded-full bg-white/[0.07] overflow-hidden">
                    <div className={`h-full rounded-full ${color}`} style={{ width: `${Math.min(100, val)}%` }} />
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="lg:col-span-6 flex flex-wrap items-end gap-3">
            <label className="flex-1 min-w-[95px] space-y-1">
              <span className="text-[11px] text-zinc-400">Start (s)</span>
              <input
                type="number"
                step={0.5}
                min={0}
                max={Math.max(0, editEnd - 1)}
                value={editStart}
                onChange={(e) => setCustomStart(Number(e.target.value))}
                className="w-full rounded-lg bg-[#07090F] border border-white/[0.1] px-2.5 py-1.5 text-xs text-white font-mono"
              />
            </label>
            <label className="flex-1 min-w-[95px] space-y-1">
              <span className="text-[11px] text-zinc-400">End (s)</span>
              <input
                type="number"
                step={0.5}
                min={editStart + 1}
                max={totalDur}
                value={editEnd}
                onChange={(e) => setCustomEnd(Number(e.target.value))}
                className="w-full rounded-lg bg-[#07090F] border border-white/[0.1] px-2.5 py-1.5 text-xs text-white font-mono"
              />
            </label>
            <button
              type="button"
              disabled={generating}
              onClick={generateActive}
              className="glow-btn px-4 py-2 rounded-xl text-xs font-bold text-white flex items-center gap-1.5 disabled:opacity-60"
            >
              {generating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Wand2 className="w-3.5 h-3.5" />}
              Generate Clip
            </button>
          </div>
        </div>
      )}

      {/* Batch Moments List */}
      <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
        {visibleMoments.map((m) => {
          const checked = selected.has(m._idx)
          const tier = tierColor(m.score)
          return (
            <div
              key={`row-${m._idx}-${m.orig_start}`}
              onClick={() => handleSelectMoment(m)}
              className={`cursor-pointer flex items-center gap-3 px-3 py-2 rounded-xl border text-xs transition-colors ${
                activeMoment?._idx === m._idx
                  ? 'bg-purple-500/12 border-purple-500/40'
                  : 'bg-white/[0.02] border-white/[0.05] hover:bg-white/[0.05]'
              }`}
            >
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  toggleChecked(m._idx)
                }}
                className="text-zinc-400 hover:text-purple-300 shrink-0"
                aria-label="Select moment for batch generation"
              >
                {checked ? (
                  <CheckSquare className="w-4 h-4 text-purple-400" />
                ) : (
                  <Square className="w-4 h-4" />
                )}
              </button>
              <span className={`font-extrabold tabular-nums w-9 text-center px-1.5 py-0.5 rounded border ${tier.border} ${tier.text}`}>
                {m.score}
              </span>
              <span className="font-semibold text-zinc-100 truncate flex-1">{m.title}</span>
              <span className="text-zinc-500 font-mono shrink-0">
                {formatTime(m.orig_start)}–{formatTime(m.orig_end)}
              </span>
            </div>
          )
        })}
      </div>

      {selected.size > 0 && (
        <div className="flex items-center justify-between pt-2 border-t border-white/[0.06]">
          <span className="text-xs text-zinc-300">
            <b>{selected.size}</b> moment(s) selected for batch generation
          </span>
          <button
            type="button"
            disabled={generating}
            onClick={generateBatch}
            className="glow-btn px-4 py-2 rounded-xl text-xs font-bold text-white flex items-center gap-1.5 disabled:opacity-60"
          >
            {generating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Wand2 className="w-3.5 h-3.5" />}
            Generate Selected ({selected.size})
          </button>
        </div>
      )}

      {message && (
        <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/30 px-3 py-2 text-xs text-emerald-200">
          {message}
        </div>
      )}
      {error && (
        <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}
    </section>
  )
}
