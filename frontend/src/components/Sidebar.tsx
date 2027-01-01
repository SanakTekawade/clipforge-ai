import {
  FolderKanban,
  Home,
  Scissors,
  Settings,
  Sliders,
  Sparkles,
  Film,
  Menu,
  X,
} from 'lucide-react'
import { useState } from 'react'
import type { HardwareInfo, PageId } from '../types'

interface SidebarProps {
  activePage: PageId
  onNavigate: (page: PageId) => void
  geminiConfigured: boolean
  activeJobsCount: number
  hardware?: HardwareInfo
}

const NAV_ITEMS: { id: PageId; label: string; icon: typeof Home }[] = [
  { id: 'home', label: 'Home', icon: Home },
  { id: 'create', label: 'Create Clips', icon: Sparkles },
  { id: 'projects', label: 'My Projects', icon: FolderKanban },
  { id: 'clips', label: 'Generated Clips', icon: Film },
  { id: 'editor', label: 'Clip Editor', icon: Sliders },
  { id: 'settings', label: 'Settings', icon: Settings },
]

export function Sidebar({
  activePage,
  onNavigate,
  geminiConfigured,
  activeJobsCount,
  hardware,
}: SidebarProps) {
  const [mobileOpen, setMobileOpen] = useState(false)

  const handleNav = (id: PageId) => {
    onNavigate(id)
    setMobileOpen(false)
  }

  const content = (
    <div className="flex h-full flex-col bg-[#0B0D14] border-r border-white/[0.06]">
      {/* Brand */}
      <div className="flex items-center justify-between px-5 py-5 border-b border-white/[0.06]">
        <button
          onClick={() => handleNav('home')}
          className="flex items-center gap-3 group text-left"
        >
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-purple-500 via-indigo-500 to-blue-500 flex items-center justify-center shadow-lg shadow-purple-600/30 group-hover:scale-105 transition-transform">
            <Scissors className="w-5 h-5 text-white" />
          </div>
          <div>
            <div className="font-extrabold tracking-tight text-white text-[17px] leading-none">
              ClipForge <span className="gradient-text">AI</span>
            </div>
            <div className="text-[11px] text-zinc-500 mt-1 font-medium">
              Viral Video Studio
            </div>
          </div>
        </button>
        <button
          className="lg:hidden p-1.5 rounded-lg text-zinc-400 hover:text-white"
          onClick={() => setMobileOpen(false)}
          aria-label="Close navigation"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      {/* Nav */}
      <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
          const active = activePage === id
          return (
            <button
              key={id}
              onClick={() => handleNav(id)}
              className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all duration-150 ${
                active
                  ? 'bg-gradient-to-r from-purple-600/25 via-indigo-600/20 to-blue-600/15 text-white border border-purple-500/30 shadow-sm shadow-purple-900/20'
                  : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.04] border border-transparent'
              }`}
            >
              <span className="flex items-center gap-3">
                <Icon
                  className={`w-4 h-4 ${
                    active ? 'text-purple-400' : 'text-zinc-500'
                  }`}
                />
                {label}
              </span>
              {id === 'projects' && activeJobsCount > 0 && (
                <span className="px-2 py-0.5 text-[10px] font-bold rounded-full bg-purple-500/25 text-purple-200 animate-pulse">
                  {activeJobsCount}
                </span>
              )}
              {id === 'settings' && !geminiConfigured && (
                <span className="w-2 h-2 rounded-full bg-amber-400" title="API key required" />
              )}
            </button>
          )
        })}
      </nav>

      {/* Hardware & API status footer */}
      <div className="p-3.5 border-t border-white/[0.06] space-y-2.5">
        <div
          onClick={() => handleNav('settings')}
          className="cursor-pointer rounded-xl bg-white/[0.03] hover:bg-white/[0.06] border border-white/[0.06] p-3 transition-colors"
        >
          <div className="flex items-center justify-between text-xs mb-1.5">
            <span className="text-zinc-400 font-medium">Gemini API</span>
            <span
              className={`inline-flex items-center gap-1.5 font-semibold ${
                geminiConfigured ? 'text-emerald-400' : 'text-amber-400'
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  geminiConfigured ? 'bg-emerald-400' : 'bg-amber-400'
                }`}
              />
              {geminiConfigured ? 'Ready' : 'Key needed'}
            </span>
          </div>
          {hardware && (
            <div className="flex items-center justify-between text-[11px] text-zinc-500">
              <span>Encoder</span>
              <span className="text-zinc-300 font-medium">
                {hardware.nvenc_available
                  ? 'NVENC GPU'
                  : hardware.ffmpeg_available
                  ? 'CPU x264'
                  : 'FFmpeg missing'}
              </span>
            </div>
          )}
        </div>
      </div>
    </div>
  )

  return (
    <>
      {/* Mobile topbar */}
      <div className="lg:hidden fixed top-0 inset-x-0 z-40 h-14 bg-[#0B0D14]/95 backdrop-blur border-b border-white/[0.06] flex items-center justify-between px-4">
        <button
          onClick={() => setMobileOpen(true)}
          className="p-2 rounded-lg text-zinc-300 hover:bg-white/5"
          aria-label="Open menu"
        >
          <Menu className="w-5 h-5" />
        </button>
        <div className="font-extrabold text-white flex items-center gap-2">
          <Scissors className="w-4 h-4 text-purple-400" />
          ClipForge <span className="gradient-text">AI</span>
        </div>
        <div className="w-9" />
      </div>

      {/* Desktop sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 h-screen sticky top-0">
        {content}
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="lg:hidden fixed inset-0 z-50 flex">
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative w-64 h-full z-10">{content}</aside>
        </div>
      )}
    </>
  )
}
