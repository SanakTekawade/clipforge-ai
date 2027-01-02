export type PageId =
  | 'home'
  | 'create'
  | 'projects'
  | 'clips'
  | 'editor'
  | 'settings'

export type AspectRatio = '9:16' | '16:9' | '1:1' | 'original'
export type LayoutMode = 'smart_crop' | 'blur' | 'crop' | 'original'
export type VideoQuality = '720p' | '1080p' | '4k'

export interface SubtitleStyle {
  enabled: boolean
  font: string
  font_size: number
  primary_color: string
  highlight_color: string
  keyword_color?: string
  outline_color: string
  outline_width?: number
  shadow_size?: number
  bg_box: boolean
  bg_opacity?: number
  uppercase: boolean
  position: 'auto' | 'top' | 'middle' | 'lower_middle' | 'bottom' | 'custom'
  position_pct: number
  x_pct?: number
  words_per_line: number
  highlight_keywords: boolean
}

export interface ScoreBreakdown {
  // New 7-factor advanced scoring
  opening_hook?: number
  gameplay_action?: number
  streamer_reaction?: number
  audio_engagement?: number
  story_completeness?: number
  entertainment_value?: number
  retention_potential?: number
  // Legacy 4-factor compatibility
  hook_strength?: number
  emotion_surprise?: number
  standalone_clarity?: number
  payoff?: number
}

export interface TimelineMoment {
  orig_start: number
  orig_end: number
  title: string
  hook: string
  description: string
  reason: string
  hashtags: string[]
  youtube_title: string
  instagram_caption: string
  facebook_caption: string
  caption: string
  score: number
  action_intensity?: number
  reaction_intensity?: number
  audio_intensity?: number
  score_breakdown: ScoreBreakdown
}

export interface ClipWord {
  word: string
  start: number
  end: number
}

export interface Clip {
  id: string
  project_id: string
  clip_index: number
  file_path: string
  thumbnail_path: string
  video_url: string
  download_url: string
  thumbnail_url: string
  title: string
  hook: string
  description: string
  reason: string
  hashtags: string[]
  youtube_title: string
  instagram_caption: string
  facebook_caption: string
  caption: string
  score: number
  score_breakdown: ScoreBreakdown
  orig_start: number
  orig_end: number
  trim_start: number
  trim_end: number
  duration: number
  aspect_ratio: AspectRatio
  layout: LayoutMode
  quality: VideoQuality
  crop_x: number
  crop_y: number
  crop_zoom: number
  silence_removed: boolean
  subtitle_style: SubtitleStyle
  words?: ClipWord[]
  word_count?: number
  project_title?: string
  project_duration?: number
  published_youtube_id?: string
  published_youtube_url?: string
  created_at: number
  updated_at: number
}

export interface YouTubeAuthStatus {
  client_configured: boolean
  client_id_preview: string
  redirect_uri: string
  connected: boolean
  channel_title: string
  channel_id: string
  channel_thumbnail: string
}

export interface YouTubePublishResult {
  ok: boolean
  video_id: string
  title: string
  privacy_status: string
  publish_at?: string
  url: string
  studio_url: string
  clip: Clip
}

export interface YouTubeUploadRecord {
  id: string
  clip_id: string
  project_id: string
  title: string
  video_id: string
  url: string
  privacy_status: string
  publish_at: string
  status: 'queued' | 'uploading' | 'completed' | 'failed'
  progress: number
  error: string
  created_at: number
  updated_at: number
}

export interface GeminiQuotaSnapshot {
  date_key: string
  requests: number
  cache_hits: number
  errors_429: number
  errors_503: number
  retries: number
  paused_until: number
  last_error: string
  active_calls: number
  waiting_calls: number
  is_paused: boolean
  resume_in_seconds: number
}

export interface GamingSettings {
  auto_detect_facecam: boolean
  auto_track_gameplay: boolean
  facecam_position: 'top' | 'bottom'
  facecam_size_pct: number
  gameplay_size_pct: number
  manual_facecam_corner?: 'auto' | 'top-left' | 'top-right' | 'bottom-left' | 'bottom-right' | 'custom'
  manual_facecam_box?: { x: number; y: number; w: number; h: number } | null
  gameplay_crop_x?: number
  gameplay_crop_y?: number
  subtitle_position?: 'auto' | 'bottom' | 'lower_middle' | 'top' | 'custom'
  action_detection: boolean
  reaction_detection: boolean
  smart_viral_selection: boolean
  auto_reframing: boolean
  animated_captions: boolean
  preview_before_export: boolean
}

export interface ProjectSettings {
  max_clips: number
  min_duration: number
  max_duration: number
  aspect_ratio: AspectRatio
  layout: LayoutMode
  quality: VideoQuality
  focus_prompt: string
  enable_subtitles: boolean
  silence_removal: boolean
  whisper_model: string
  model?: string
  subtitle_style?: Partial<SubtitleStyle>
  gaming_mode?: boolean
  gaming_settings?: GamingSettings
}

export interface Project {
  id: string
  title: string
  source_type: 'youtube' | 'upload'
  source_url: string
  source_hash: string
  source_path: string
  thumbnail_url: string
  duration: number
  width: number
  height: number
  fps: number
  status: 'queued' | 'processing' | 'completed' | 'failed' | 'cancelled' | 'paused_quota'
  stage: string
  stage_detail: string
  progress: number
  warning: string
  error: string
  error_code: string
  settings: ProjectSettings
  has_transcript?: boolean
  candidate_count?: number
  candidates?: TimelineMoment[]
  clip_count?: number
  top_score?: number
  clips?: Clip[]
  created_at: number
  updated_at: number
}

export interface HardwareInfo {
  python_version: string
  platform: string
  ffmpeg_available: boolean
  ffmpeg_path: string | null
  ffmpeg_version: string
  ffprobe_available: boolean
  libass_available: boolean
  gpu: {
    available: boolean
    name: string | null
    vram: string | null
    driver: string | null
  }
  nvenc_available: boolean
  whisper_available: boolean
  whisper_cuda_available: boolean
  whisper_device: string
  mediapipe_available: boolean
  yt_dlp_available: boolean
  yt_dlp_version: string
  js_runtime: string[]
}

export interface AppPreferences {
  whisper_model: string
  default_quality: VideoQuality
  default_aspect_ratio: AspectRatio
  default_layout: LayoutMode
  render_preset?: 'fast' | 'balanced' | 'quality'
  use_gpu: boolean
  enable_subtitles: boolean
  enable_silence_removal: boolean
  cache_enabled: boolean
  subtitle_style: SubtitleStyle
}

export interface SettingsResponse {
  gemini_configured: boolean
  gemini_key_preview: string
  gemini_model: string
  recommended_models: string[]
  preferences: AppPreferences
  hardware: HardwareInfo
}

export interface UrlValidationResult {
  valid: boolean
  video_id: string
  title: string
  duration: number
  uploader: string
  thumbnail: string
  max_height: number
  supports_4k: boolean
  url: string
}

export interface VerifyGeminiResult {
  ok: boolean
  error_code?: string
  message: string
  model: string
  model_available: boolean
  suggested_model?: string
  available_models: string[]
}
