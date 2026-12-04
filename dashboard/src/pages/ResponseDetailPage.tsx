import { Link, Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { format } from 'date-fns'
import { useSessionDetail } from '@/hooks/useResponses'
import { StatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import type { ResponseEntry } from '@/api/types'

function formatTime(value: string | null): string {
  return value ? format(new Date(value), 'MMM d, yyyy h:mm a') : '—'
}

function MetaItem({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="mt-1 text-sm text-slate-900">{children}</dd>
    </div>
  )
}

function ConversationEntry({ entry }: { entry: ResponseEntry }) {
  const showStored =
    entry.is_valid &&
    entry.stored_value !== null &&
    entry.stored_value.trim().toLowerCase() !== entry.response_text.trim().toLowerCase()

  return (
    <li className="space-y-2">
      <div className="flex items-baseline gap-2 text-xs text-slate-500">
        <span className="font-mono">{entry.store_as ?? entry.step_id}</span>
        <span>·</span>
        <span>{format(new Date(entry.responded_at), 'h:mm a')}</span>
      </div>
      {entry.question_text && (
        <p className="max-w-2xl whitespace-pre-line rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-600">
          {entry.question_text}
        </p>
      )}
      <div className="flex flex-col items-end gap-1">
        <p
          className={cn(
            'max-w-2xl whitespace-pre-line rounded-lg px-3 py-2 text-sm',
            entry.is_valid
              ? 'bg-slate-900 text-white'
              : 'bg-rose-50 text-rose-900 ring-1 ring-inset ring-rose-200',
          )}
        >
          {entry.response_text}
        </p>
        {!entry.is_valid && <span className="text-xs text-rose-700">Not accepted, asked again</span>}
        {showStored && (
          <span className="text-xs text-slate-500">
            Recorded as <span className="font-medium text-slate-700">{entry.stored_value}</span>
          </span>
        )}
      </div>
    </li>
  )
}

export function ResponseDetailPage() {
  const { surveyId, sessionId: sessionParam } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const sessionId = Number(sessionParam)
  const { data, isLoading, error } = useSessionDetail(Number.isInteger(sessionId) ? sessionId : null)

  const fromSearch = (location.state as { fromSearch?: string } | null)?.fromSearch
  const listPath = `/surveys/${encodeURIComponent(surveyId ?? '')}/responses${fromSearch ? `?${fromSearch}` : ''}`

  if (!Number.isInteger(sessionId)) {
    return <p className="text-sm text-rose-700">This response link is not valid.</p>
  }
  if (isLoading) return <p className="text-sm text-slate-400">Loading response…</p>
  if (error || !data) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-rose-700">
          Could not load response {sessionId}
          {error ? `: ${error.message}` : '.'}
        </p>
        <Link to={listPath} className="text-sm text-slate-700 underline">
          Back to responses
        </Link>
      </div>
    )
  }

  // A link with the wrong survey ID still opens the correct page.
  if (data.survey_id !== surveyId) {
    return <Navigate to={`/surveys/${encodeURIComponent(data.survey_id)}/responses/${data.session_id}`} replace />
  }

  function goTo(id: number | null) {
    if (id !== null) navigate(`../${id}`, { relative: 'path', state: location.state })
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link to={listPath} className="text-sm text-slate-600 hover:text-slate-900">
          ← All responses
        </Link>
        <div className="flex gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={data.newer_session_id === null}
            onClick={() => goTo(data.newer_session_id)}
          >
            ← Newer
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={data.older_session_id === null}
            onClick={() => goTo(data.older_session_id)}
          >
            Older →
          </Button>
        </div>
      </div>

      <Card>
        <CardContent className="space-y-5 pt-6">
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-lg font-semibold text-slate-900">Response #{data.session_id}</h2>
            <StatusBadge status={data.status} />
          </div>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3 lg:grid-cols-6">
            <MetaItem label="Started">{formatTime(data.started_at)}</MetaItem>
            <MetaItem label="Last activity">{formatTime(data.last_activity_at)}</MetaItem>
            <MetaItem label="Ended">{formatTime(data.completed_at)}</MetaItem>
            <MetaItem label="Start word">{data.start_word ?? '—'}</MetaItem>
            <MetaItem label="Current step">
              <span className="font-mono text-xs">{data.current_step}</span>
            </MetaItem>
            <MetaItem label="Respondent">
              <span className="font-mono text-xs" title="First 12 characters of the phone hash">
                {data.respondent}
              </span>
            </MetaItem>
          </dl>
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <Card className="self-start">
          <CardHeader>
            <CardTitle>Answers</CardTitle>
          </CardHeader>
          <CardContent>
            {data.columns.length === 0 ? (
              <p className="text-sm text-slate-500">This survey has no answer fields.</p>
            ) : (
              <dl className="divide-y divide-slate-100">
                {data.columns.map((col) => {
                  const value = data.answers[col.key]
                  return (
                    <div key={col.key} className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-3 py-2">
                      <dt className="break-words font-mono text-xs leading-5 text-slate-500">{col.key}</dt>
                      <dd className="whitespace-pre-line break-words text-sm text-slate-900">
                        {value ?? <span className="text-slate-300">—</span>}
                      </dd>
                    </div>
                  )
                })}
              </dl>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Conversation</CardTitle>
          </CardHeader>
          <CardContent>
            {data.entries.length === 0 ? (
              <p className="text-sm text-slate-500">No replies yet.</p>
            ) : (
              <ol className="space-y-6">
                {data.entries.map((entry) => (
                  <ConversationEntry key={entry.response_id} entry={entry} />
                ))}
              </ol>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
