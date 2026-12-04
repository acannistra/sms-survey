import { Outlet, useMatch, useNavigate, useParams } from 'react-router-dom'
import { useSurveys } from '@/hooks/useSurveys'
import { useDateRange } from '@/context/DateRangeContext'
import { SurveySelectorBar } from '@/components/SurveySelectorBar'
import { DateRangePicker } from '@/components/DateRangePicker'
import { ExportPanel } from '@/components/ExportPanel'

export function AppLayout() {
  const { surveyId } = useParams()
  const navigate = useNavigate()
  const { data: surveyList, isLoading } = useSurveys()
  const { startDate, endDate, queryStart, queryEnd, setRange } = useDateRange()
  const onDetailPage = useMatch('/surveys/:surveyId/responses/:sessionId') !== null

  function handleSurveyChange(id: string) {
    navigate(`/surveys/${encodeURIComponent(id)}`)
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white px-6 py-4">
        <div className="mx-auto max-w-7xl">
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
