import { UploadCloud, FileVideo, X } from 'lucide-react'
import { useRef, useState } from 'react'

interface UploadDropzoneProps {
  file: File | null
  onSelect: (file: File | null) => void
  compact?: boolean
}

export function UploadDropzone({ file, onSelect, compact = false }: UploadDropzoneProps) {
  const inputRef = useRef<HTMLInputElement | null>(null)
  const [dragging, setDragging] = useState(false)

  const handleFiles = (files: FileList | null) => {
    if (!files || files.length === 0) return
    onSelect(files[0])
  }

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault()
        setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault()
        setDragging(false)
        handleFiles(e.dataTransfer.files)
      }}
      onClick={() => inputRef.current?.click()}
      className={`cursor-pointer rounded-2xl border-2 border-dashed transition-all duration-200 ${
        dragging
          ? 'border-purple-400 bg-purple-500/10'
          : file
          ? 'border-emerald-500/40 bg-emerald-500/5'
          : 'border-white/[0.12] hover:border-purple-500/45 bg-white/[0.02] hover:bg-white/[0.04]'
      } ${compact ? 'p-4' : 'p-7'}`}
    >
      <input
        ref={inputRef}
        type="file"
        accept="video/*,.mkv,.mov,.mp4,.webm,.avi,.m4v"
        className="hidden"
        onChange={(e) => handleFiles(e.target.files)}
      />

      {file ? (
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-10 h-10 rounded-xl bg-emerald-500/15 flex items-center justify-center shrink-0">
              <FileVideo className="w-5 h-5 text-emerald-400" />
            </div>
            <div className="min-w-0">
              <div className="text-sm font-semibold text-white truncate">
                {file.name}
              </div>
              <div className="text-xs text-zinc-400">
                {(file.size / (1024 * 1024)).toFixed(1)} MB · Ready to upload
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation()
              onSelect(null)
              if (inputRef.current) inputRef.current.value = ''
            }}
            className="p-2 rounded-lg text-zinc-400 hover:text-white hover:bg-white/10"
            aria-label="Remove file"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      ) : (
        <div className="flex flex-col items-center text-center gap-2">
          <div className="w-11 h-11 rounded-2xl bg-gradient-to-br from-purple-500/20 to-blue-500/20 border border-purple-500/25 flex items-center justify-center">
            <UploadCloud className="w-5 h-5 text-purple-300" />
          </div>
          <div className="text-sm font-semibold text-zinc-200">
            Drag & drop a video file, or{' '}
            <span className="text-purple-400 underline underline-offset-2">
              browse
            </span>
          </div>
          <div className="text-xs text-zinc-500">
            MP4, MOV, MKV, WebM, AVI supported · Great fallback when YouTube links are restricted
          </div>
        </div>
      )}
    </div>
  )
}
