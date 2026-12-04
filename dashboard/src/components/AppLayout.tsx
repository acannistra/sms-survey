import { NavLink, Outlet, useMatch, useNavigate, useParams } from 'react-router-dom'
import { useSurveys } from '@/hooks/useSurveys'
import { useDateRange } from '@/context/DateRangeContext'
import { SurveySelectorBar } from '@/components/SurveySelectorBar'
import { DateRangePicker } from '@/components/DateRangePicker'
import { ExportPanel } from '@/components/ExportPanel'
import { cn } from '@/lib/utils'

function NavTab({ to, end, children }: { to: string; end?: boolean; children: string }) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        cn(
          'border-b-2 px-1 pb-3 text-sm font-medium transition-colors',
          isActive
            ? 'border-slate-900 text-slate-900'
            : 'border-transparent text-slate-500 hover:text-slate-800',
        )
      }
    >
      {children}
    </NavLink>
  )
}

export function AppLayout() {
  const { surveyId } = useParams()
  const navigate = useNavigate()
  const { data: surveyList, isLoading } = useSurveys()
  const { startDate, endDate, queryStart, queryEnd, setRange } = useDateRange()
  const onDetailPage = useMatch('/surveys/:surveyId/responses/:sessionId') !== null

  function handleSurveyChange(id: string) {
    // Keep the current tab when the survey changes.
    const tab = window.location.pathname.includes('/responses') ? '/responses' : ''
    navigate(`/surveys/${encodeURIComponent(id)}${tab}`)
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white px-6 pt-4">
        <div className="mx-auto max-w-7xl space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="flex flex-wrap items-end gap-6">
              <h1 className="pb-1 text-xl font-semibold text-slate-900">Survey Dashboard</h1>
              <SurveySelectorBar
                surveys={surveyList?.surveys ?? []}
                selectedId={surveyId ?? null}
                onChange={handleSurveyChange}
                isLoading={isLoading}
              />
            </div>
            {surveyId && !onDetailPage && (
              <ExportPanel surveyId={surveyId} startDate={queryStart} endDate={queryEnd} />
            )}
          </div>
          {surveyId && (
            <nav className="flex gap-6">
              <NavTab to={`/surveys/${encodeURIComponent(surveyId)}`} end>
                Overview
              </NavTab>
              <NavTab to={`/surveys/${encodeURIComponent(surveyId)}/responses`}>
                Responses
              </NavTab>
            </nav>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-6 py-6">
        {surveyId && !onDetailPage && (
          <DateRangePicker startDate={startDate} endDate={endDate} onChange={setRange} />
        )}
        <Outlet />
      </main>
    </div>
  )
}
