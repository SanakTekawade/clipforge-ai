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
    return handleJson<Project>(
      await fetch('/api/projects', {
        method: 'POST',
        body: formData,
      }),
    )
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
}
