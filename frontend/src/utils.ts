export function formatTime(sec: number): string {
  const s = Math.max(0, Math.floor(sec || 0))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const rem = s % 60
  if (h > 0) {
    return `${h}:${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`
  }
  return `${m}:${String(rem).padStart(2, '0')}`
}

export function formatRelativeDate(tsSeconds: number): string {
  if (!tsSeconds) return ''
  const date = new Date(tsSeconds * 1000)
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function scoreColor(score: number): string {
  if (score >= 85) return 'text-emerald-300 bg-emerald-500/15 border-emerald-500/35'
  if (score >= 70) return 'text-purple-200 bg-purple-500/20 border-purple-500/40'
  if (score >= 50) return 'text-amber-200 bg-amber-500/15 border-amber-500/35'
  return 'text-zinc-300 bg-zinc-700/30 border-zinc-600/40'
}

export function isYouTubeUrl(url: string): boolean {
  return /^https?:\/\/(?:www\.|m\.|music\.)?(?:youtube\.com\/(?:watch\?(?:.*&)?v=|shorts\/|live\/|embed\/)|youtu\.be\/)[A-Za-z0-9_-]{11}/.test(
    url.trim(),
  )
}
