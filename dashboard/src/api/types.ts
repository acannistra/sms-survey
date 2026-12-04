export interface SurveyListItem {
  survey_id: string
  name: string
  description: string
  version: string
  start_words: string[]
}

export interface SurveyListResponse {
  surveys: SurveyListItem[]
}

export interface SurveyStatsResponse {
  survey_id: string
  sessions_started: number
  consents_given: number
  sessions_completed: number
  unique_participants: number
  active_last_48h: number
  opt_outs: number
  avg_completion_pct: number
}

export interface StepFunnelItem {
  step_id: string
  step_index: number
  step_type: string
  response_count: number
  drop_off_count: number
}

export interface StartWordItem {
  word: string
  count: number
}

export interface SurveyFunnelResponse {
  survey_id: string
  funnel: StepFunnelItem[]
  start_words: StartWordItem[]
}

export type SessionStatus = 'completed' | 'in_progress' | 'abandoned' | 'declined' | 'opted_out'

export const SESSION_STATUSES: SessionStatus[] = [
  'completed',
  'in_progress',
  'abandoned',
  'declined',
  'opted_out',
]

export interface ResponseColumn {
  key: string
  step_id: string
  step_type: string
}

export interface ResponseListItem {
  session_id: number
  respondent: string
  status: SessionStatus
  start_word: string | null
  started_at: string
  last_activity_at: string | null
  completed_at: string | null
  answered_count: number
  answers: Record<string, string | null>
}

export interface ResponseListResponse {
  survey_id: string
  columns: ResponseColumn[]
  status_counts: Record<SessionStatus, number>
  total: number
  page: number
  page_size: number
  items: ResponseListItem[]
}

export interface ResponseEntry {
  response_id: number
  step_id: string
  store_as: string | null
  question_text: string | null
  response_text: string
  stored_value: string | null
  is_valid: boolean
  responded_at: string
}

export interface ResponseDetail {
  session_id: number
  survey_id: string
  survey_name: string | null
  respondent: string
  status: SessionStatus
  start_word: string | null
  current_step: string
  started_at: string
  last_activity_at: string | null
  completed_at: string | null
  consent_given: boolean
  answers: Record<string, string | null>
  columns: ResponseColumn[]
  entries: ResponseEntry[]
  newer_session_id: number | null
  older_session_id: number | null
}
