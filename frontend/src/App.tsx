import { useCallback, useEffect, useState } from 'react'
import { api } from './api'
import { Sidebar } from './components/Sidebar'
import { ClipEditorPage } from './pages/ClipEditorPage'
import { CreateClipsPage } from './pages/CreateClipsPage'
import { GeneratedClipsPage } from './pages/GeneratedClipsPage'
import { HomePage } from './pages/HomePage'
import { ProjectsPage } from './pages/ProjectsPage'
import { SettingsPage } from './pages/SettingsPage'
import type { Clip, PageId, Project, SettingsResponse } from './types'

export function App() {
  const [page, setPage] = useState<PageId>('home')
  const [settings, setSettings] = useState<SettingsResponse | null>(null)
  const [projects, setProjects] = useState<Project[]>([])
  const [allClips, setAllClips] = useState<Clip[]>([])
  const [selectedProjectId, setSelectedProjectId] = useState('')
  const [editingClipId, setEditingClipId] = useState<string | null>(null)
  const [backendError, setBackendError] = useState('')

  const refreshProjects = useCallback(async () => {
    try {
      const list = await api.listProjects()
      setProjects(list)
      setBackendError('')
    } catch (e) {
      setBackendError(
        e instanceof Error
          ? `Backend unavailable: ${e.message}`
          : 'Could not reach ClipForge AI backend.',
      )
    }
  }, [])

  const refreshClips = useCallback(async () => {
    try {
      const list = await api.listClips({ sort_by: 'score_desc' })
      setAllClips(list)
    } catch {
      // ignore
    }
  }, [])

  const refreshSettings = useCallback(async () => {
    try {
      const s = await api.getSettings()
      setSettings(s)
    } catch {
      // ignore
    }
  }, [])

  useEffect(() => {
    refreshSettings()
    refreshProjects()
    refreshClips()
  }, [refreshSettings, refreshProjects, refreshClips])

  // Auto-poll whenever any project is queued/processing
  const activeCount = projects.filter(
    (p) => p.status === 'queued' || p.status === 'processing',
  ).length

  useEffect(() => {
    if (activeCount === 0) return
    const timer = setInterval(() => {
      refreshProjects()
      refreshClips()
    }, 1800)
    return () => clearInterval(timer)
  }, [activeCount, refreshProjects, refreshClips])

  const handleNavigate = (target: PageId, projectId?: string) => {
    if (projectId !== undefined) {
      setSelectedProjectId(projectId)
    }
    setPage(target)
  }

  const handleProjectCreated = (proj: Project) => {
    setProjects((prev) => [proj, ...prev])
    setSelectedProjectId(proj.id)
    setPage('projects')
  }

  const handleCancel = async (projectId: string) => {
    try {
      await api.cancelProject(projectId)
      refreshProjects()
    } catch {
      // ignore
    }
  }

  const handleRetry = async (projectId: string) => {
    try {
      await api.retryProject(projectId)
      refreshProjects()
    } catch {
      // ignore
    }
  }

  const handleDeleteProject = async (projectId: string) => {
    if (!confirm('Delete this project and all of its generated clips?')) return
    try {
      await api.deleteProject(projectId)
      if (selectedProjectId === projectId) setSelectedProjectId('')
      refreshProjects()
      refreshClips()
    } catch {
      // ignore
    }
  }

  const handleEditClip = (clip: Clip) => {
    setEditingClipId(clip.id)
    setPage('editor')
  }

  return (
    <div className="min-h-screen flex bg-[#06070B] text-zinc-100">
      <Sidebar
        activePage={page}
        onNavigate={(p) => handleNavigate(p)}
        geminiConfigured={Boolean(settings?.gemini_configured)}
        activeJobsCount={activeCount}
        hardware={settings?.hardware}
      />

      <main className="flex-1 min-w-0 pt-16 lg:pt-0">
        <div className="p-5 sm:p-8 lg:p-10">
          {backendError && (
            <div className="mb-6 rounded-xl bg-rose-500/10 border border-rose-500/30 px-4 py-3 text-sm text-rose-200">
              {backendError}
            </div>
          )}

          {page === 'home' && (
            <HomePage
              projects={projects}
              preferences={settings?.preferences}
              geminiConfigured={Boolean(settings?.gemini_configured)}
              onProjectCreated={handleProjectCreated}
              onNavigate={handleNavigate}
            />
          )}

          {page === 'create' && (
            <CreateClipsPage
              preferences={settings?.preferences}
              geminiConfigured={Boolean(settings?.gemini_configured)}
              onProjectCreated={handleProjectCreated}
              onNavigate={handleNavigate}
            />
          )}

          {page === 'projects' && (
            <ProjectsPage
              projects={projects}
              onCancel={handleCancel}
              onRetry={handleRetry}
              onDelete={handleDeleteProject}
              onOpenProjectClips={(pid) => {
                setSelectedProjectId(pid)
                setPage('clips')
              }}
              onNavigate={(p) => handleNavigate(p)}
            />
          )}

          {page === 'clips' && (
            <GeneratedClipsPage
              projects={projects}
              initialProjectId={selectedProjectId}
              onSelectProjectFilter={setSelectedProjectId}
              onEditClip={handleEditClip}
              onClipDeleted={() => {
                refreshProjects()
                refreshClips()
              }}
            />
          )}

          {page === 'editor' && (
            <ClipEditorPage
              clipId={editingClipId}
              allClips={allClips}
              onSelectClip={(id) => setEditingClipId(id)}
              onClipUpdated={(updated) => {
                setAllClips((prev) =>
                  prev.map((c) => (c.id === updated.id ? updated : c)),
                )
              }}
              onBack={() => setPage('clips')}
            />
          )}

          {page === 'settings' && (
            <SettingsPage
              settings={settings}
              onSettingsUpdated={(s) => setSettings(s)}
            />
          )}
        </div>
      </main>
    </div>
  )
}

export default App
