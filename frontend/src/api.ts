import type {
  AppPreferences,
  Clip,
  Project,
  SettingsResponse,
  UrlValidationResult,
  VerifyGeminiResult,
} from './types'

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `Request failed (${res.status})`
    try {
      const data = await res.json()
      msg = data.detail || data.error || data.message || msg
    } catch {
      // ignore non-json error bodies
    }
    throw new Error(msg)
  }
  return res.json() as Promise<T>
}

export const api = {
  async getSettings(): Promise<SettingsResponse> {
    return handleJson<SettingsResponse>(await fetch('/api/settings'))
  },

  async saveSettings(payload: {
    gemini_api_key?: string
    gemini_model?: string
    preferences?: Partial<AppPreferences>
  }): Promise<SettingsResponse> {
    return handleJson<SettingsResponse>(
      await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }),
    )
  },

  async verifyGemini(payload: {
    gemini_api_key?: string
    gemini_model?: string
  }): Promise<VerifyGeminiResult> {
    return handleJson<VerifyGeminiResult>(
      await fetch('/api/settings/verify-gemini', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }),
    )
  },

  async validateUrl(url: string): Promise<UrlValidationResult> {
    return handleJson<UrlValidationResult>(
      await fetch('/api/validate-url', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url }),
      }),
    )
  },

  async createProject(formData: FormData): Promise<Project> {
    const file = formData.get('file')
    const isVercelHost =
      typeof window !== 'undefined' && window.location.hostname.endsWith('.vercel.app')
    if (isVercelHost && file instanceof File && file.size > 4.2 * 1024 * 1024) {
      const mb = (file.size / (1024 * 1024)).toFixed(1)
      throw new Error(
        `This video is ${mb} MB, which exceeds Vercel's 4.5 MB serverless upload limit. Run ClipForge AI locally (double-click start.bat → http://127.0.0.1:8000) for unlimited video uploads and full YouTube URL support.`,
      )
    }
    try {
      return await handleJson<Project>(
        await fetch('/api/projects', {
          method: 'POST',
          body: formData,
        }),
      )
    } catch (err) {
      if (err instanceof TypeError && err.message.toLowerCase().includes('fetch')) {
        throw new Error(
          isVercelHost
            ? 'Upload blocked by Vercel serverless limits (max 4.5 MB file size / timeout). Use your local ClipForge AI app (start.bat → http://127.0.0.1:8000) for full video uploads and YouTube links.'
            : 'Could not reach the local backend server. Make sure start.bat is running on http://127.0.0.1:8000.',
        )
      }
      throw err
    }
  },

  async listProjects(): Promise<Project[]> {
    return handleJson<Project[]>(await fetch('/api/projects'))
  },

  async getProject(projectId: string): Promise<Project> {
    return handleJson<Project>(await fetch(`/api/projects/${encodeURIComponent(projectId)}`))
  },

  async deleteProject(projectId: string): Promise<{ deleted: boolean }> {
    return handleJson(
      await fetch(`/api/projects/${encodeURIComponent(projectId)}`, { method: 'DELETE' }),
    )
  },

  async cancelProject(projectId: string): Promise<{ cancelled: boolean }> {
    return handleJson(
      await fetch(`/api/projects/${encodeURIComponent(projectId)}/cancel`, { method: 'POST' }),
    )
  },

  async retryProject(projectId: string): Promise<Project> {
    return handleJson<Project>(
      await fetch(`/api/projects/${encodeURIComponent(projectId)}/retry`, { method: 'POST' }),
    )
  },

  async listClips(params?: {
    project_id?: string
    search?: string
    min_score?: number
    sort_by?: string
  }): Promise<Clip[]> {
    const q = new URLSearchParams()
    if (params?.project_id) q.set('project_id', params.project_id)
    if (params?.search) q.set('search', params.search)
    if (params?.min_score && params.min_score > 0) q.set('min_score', String(params.min_score))
    if (params?.sort_by) q.set('sort_by', params.sort_by)
    const qs = q.toString()
    return handleJson<Clip[]>(await fetch(`/api/clips${qs ? `?${qs}` : ''}`))
  },

  async getClip(clipId: string): Promise<Clip> {
    return handleJson<Clip>(await fetch(`/api/clips/${encodeURIComponent(clipId)}`))
  },

  async updateClip(clipId: string, payload: Partial<Clip>): Promise<Clip> {
    return handleJson<Clip>(
      await fetch(`/api/clips/${encodeURIComponent(clipId)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }),
    )
  },

  async renderClip(clipId: string, payload: Record<string, unknown>): Promise<Clip> {
    return handleJson<Clip>(
      await fetch(`/api/clips/${encodeURIComponent(clipId)}/render`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }),
    )
  },

  async deleteClip(clipId: string): Promise<{ deleted: boolean }> {
    return handleJson(
      await fetch(`/api/clips/${encodeURIComponent(clipId)}`, { method: 'DELETE' }),
    )
  },

  projectZipUrl(projectId: string): string {
    return `/api/projects/${encodeURIComponent(projectId)}/download-all`
  },

  async generateFromMoments(
    projectId: string,
    moments: Array<Record<string, unknown>>,
  ): Promise<{ created: number; clips: Clip[] }> {
    return handleJson(
      await fetch(`/api/projects/${encodeURIComponent(projectId)}/generate-moments`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ moments }),
      }),
    )
  },

  async getYouTubeStatus(): Promise<import('./types').YouTubeAuthStatus> {
    return handleJson(await fetch('/api/youtube/status'))
  },

  async saveYouTubeClient(payload: {
    client_id?: string
    client_secret?: string
    raw_json?: string
  }): Promise<import('./types').YouTubeAuthStatus> {
    return handleJson(
      await fetch('/api/youtube/client', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }),
    )
  },

  async connectYouTube(): Promise<{ auth_url: string }> {
    return handleJson(await fetch('/api/youtube/connect', { method: 'POST' }))
  },

  async disconnectYouTube(clearClient = false): Promise<import('./types').YouTubeAuthStatus> {
    return handleJson(
      await fetch('/api/youtube/disconnect', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ clear_client: clearClient }),
      }),
    )
  },

  async publishClipToYouTube(
    clipId: string,
    payload: {
      title: string
      description: string
      hashtags: string[]
      privacy_status: 'private' | 'unlisted' | 'public'
      made_for_kids: boolean
      publish_at?: string
      force_reupload?: boolean
    },
  ): Promise<import('./types').YouTubePublishResult> {
    return handleJson(
      await fetch(`/api/clips/${encodeURIComponent(clipId)}/publish-youtube`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }),
    )
  },

  async listYouTubeUploads(limit = 50): Promise<import('./types').YouTubeUploadRecord[]> {
    return handleJson(await fetch(`/api/youtube/uploads?limit=${limit}`))
  },

  async bulkUploadYouTube(payload: {
    items: Array<{
      clip_id: string
      title?: string
      description?: string
      hashtags?: string[]
      privacy_status?: 'private' | 'unlisted' | 'public'
      made_for_kids?: boolean
      publish_at?: string
    }>
    force_reupload?: boolean
  }): Promise<{
    queued: number
    skipped: Array<{ clip_id: string; reason: string }>
    uploads: import('./types').YouTubeUploadRecord[]
  }> {
    return handleJson(
      await fetch('/api/youtube/bulk-upload', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }),
    )
  },

  async getGeminiQuota(): Promise<import('./types').GeminiQuotaSnapshot> {
    return handleJson(await fetch('/api/gemini/quota'))
  },

  async resumeGeminiQuota(): Promise<{
    ok: boolean
    resumed_projects: string[]
    quota: import('./types').GeminiQuotaSnapshot
  }> {
    return handleJson(await fetch('/api/gemini/resume', { method: 'POST' }))
  },

  async createBatchProjects(payload: Record<string, unknown>): Promise<{
    created: number
    projects: Project[]
  }> {
    return handleJson(
      await fetch('/api/projects/batch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }),
    )
  },
}
