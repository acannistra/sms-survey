import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { format } from 'date-fns'
import { useResponses } from '@/hooks/useResponses'
import { useSurveyStats } from '@/hooks/useSurveyStats'
import { StatsGrid } from '@/components/StatsGrid'
import { LastUpdated } from '@/components/LastUpdated'
import { useDateRange } from '@/context/DateRangeContext'
import { StatusBadge } from '@/components/StatusBadge'
import { STATUS_LABELS } from '@/lib/status'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import { SESSION_STATUSES, type SessionStatus } from '@/api/types'

const PAGE_SIZE = 50

function parseStatuses(values: string[]): SessionStatus[] {
  return values.filter((v): v is SessionStatus => SESSION_STATUSES.includes(v as SessionStatus))
}

function FilterChip({
  active,
  onClick,
  children,
}: {
  active: boolean
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
        active
          ? 'border-slate-900 bg-slate-900 text-white'
          : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50',
      )}
    >
      {children}
    </button>
  )
}

export function SurveyPage() {
  const { surveyId } = useParams()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const { queryStart, queryEnd } = useDateRange()

  const statuses = parseStatuses(searchParams.getAll('status'))
  const page = Math.max(1, Number(searchParams.get('page')) || 1)

  const { data, isLoading, isFetching, error, refetch, dataUpdatedAt } = useResponses(
    surveyId,
    queryStart,
    queryEnd,
    statuses,
    page,
    PAGE_SIZE,
  )
  const stats = useSurveyStats(surveyId ?? null, queryStart, queryEnd)

  function handleRefresh() {
    void refetch()
    void stats.refetch()
  }

  function updateParams(nextStatuses: SessionStatus[], nextPage: number) {
    const params = new URLSearchParams()
    for (const s of nextStatuses) params.append('status', s)
    if (nextPage > 1) params.set('page', String(nextPage))
    setSearchParams(params)
  }

  function toggleStatus(status: SessionStatus) {
    const next = statuses.includes(status)
      ? statuses.filter((s) => s !== status)
      : [...statuses, status]
    updateParams(next, 1)
  }

  function openSession(sessionId: number) {
    navigate(`responses/${sessionId}`, { state: { fromSearch: searchParams.toString() } })
  }

  if (error) {
    return <p className="text-sm text-rose-700">Could not load responses: {error.message}</p>
  }

  const counts = data?.status_counts
  const allCount = counts ? Object.values(counts).reduce((a, b) => a + b, 0) : undefined
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1
  const columns = data?.columns ?? []

  return (
    <div className="space-y-6">
      <div className="flex justify-end">
        <LastUpdated
          updatedAt={dataUpdatedAt ? new Date(dataUpdatedAt) : null}
          onRefresh={handleRefresh}
          isRefreshing={isFetching || stats.isFetching}
        />
      </div>

      {stats.isLoading ? (
        <p className="text-sm text-slate-400">Loading statistics…</p>
      ) : stats.data ? (
        <StatsGrid stats={stats.data} />
      ) : null}

      <div className="flex flex-wrap items-center gap-2">
        <FilterChip active={statuses.length === 0} onClick={() => updateParams([], 1)}>
          All{allCount !== undefined && ` (${allCount})`}
        </FilterChip>
        {SESSION_STATUSES.map((status) => (
          <FilterChip
            key={status}
            active={statuses.includes(status)}
            onClick={() => toggleStatus(status)}
          >
            {STATUS_LABELS[status]}
            {counts && ` (${counts[status]})`}
          </FilterChip>
        ))}
        {isFetching && !isLoading && <span className="text-xs text-slate-400">Updating…</span>}
      </div>

      <Card className="overflow-hidden">
        {isLoading ? (
          <p className="p-6 text-sm text-slate-400">Loading responses…</p>
        ) : data && data.items.length === 0 ? (
          <p className="p-6 text-sm text-slate-500">No responses match these filters.</p>
        ) : data ? (
          <div className="max-h-[70vh] overflow-auto">
            <table className="min-w-full border-separate border-spacing-0 text-left text-sm">
              <thead className="sticky top-0 z-10 bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="sticky left-0 z-20 border-b border-slate-200 bg-slate-50 px-4 py-3 font-medium">
                    Started
                  </th>
                  <th className="border-b border-slate-200 px-4 py-3 font-medium">Status</th>
                  <th className="border-b border-slate-200 px-4 py-3 font-medium">start_word</th>
                  <th className="border-b border-slate-200 px-4 py-3 font-medium">Answered</th>
                  {columns.map((col) => (
                    <th
                      key={col.key}
                      className="whitespace-nowrap border-b border-slate-200 px-4 py-3 font-mono font-medium normal-case"
                    >
                      {col.key}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr
                    key={item.session_id}
                    onClick={() => openSession(item.session_id)}
                    className="group cursor-pointer"
                  >
                    <td className="sticky left-0 whitespace-nowrap border-b border-slate-100 bg-white px-4 py-2.5 group-hover:bg-slate-50">
                      <Link
                        to={`responses/${item.session_id}`}
                        state={{ fromSearch: searchParams.toString() }}
                        onClick={(e) => e.stopPropagation()}
                        className="font-medium text-slate-900 hover:underline"
                      >
                        {format(new Date(item.started_at), 'MMM d, h:mm a')}
                      </Link>
                    </td>
                    <td className="border-b border-slate-100 px-4 py-2.5 group-hover:bg-slate-50">
                      <StatusBadge status={item.status} />
                    </td>
                    <td className="border-b border-slate-100 px-4 py-2.5 text-slate-600 group-hover:bg-slate-50">
                      {item.start_word ?? '—'}
                    </td>
                    <td className="border-b border-slate-100 px-4 py-2.5 tabular-nums text-slate-600 group-hover:bg-slate-50">
                      {item.answered_count}/{columns.length}
                    </td>
                    {columns.map((col) => {
                      const value = item.answers[col.key]
                      return (
                        <td
                          key={col.key}
                          title={value ?? undefined}
                          className="max-w-[16rem] truncate border-b border-slate-100 px-4 py-2.5 text-slate-800 group-hover:bg-slate-50"
                        >
                          {value ?? <span className="text-slate-300">—</span>}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </Card>

      {data && data.total > 0 && (
        <div className="flex items-center justify-between text-sm text-slate-600">
          <span>
            {(data.page - 1) * data.page_size + 1}–
            {Math.min(data.page * data.page_size, data.total)} of {data.total}
          </span>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={page <= 1}
              onClick={() => updateParams(statuses, page - 1)}
            >
              Previous
            </Button>
            <span className="tabular-nums">
              Page {page} of {totalPages}
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={page >= totalPages}
              onClick={() => updateParams(statuses, page + 1)}
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
