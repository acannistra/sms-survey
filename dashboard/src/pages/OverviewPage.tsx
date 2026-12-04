import { useParams } from 'react-router-dom'
import { useSurveyStats } from '@/hooks/useSurveyStats'
import { useSurveyFunnel } from '@/hooks/useSurveyFunnel'
import { useDateRange } from '@/context/DateRangeContext'
import { StatsGrid } from '@/components/StatsGrid'
import { FunnelChart } from '@/components/FunnelChart'
import { StartWordTable } from '@/components/StartWordTable'
import { LastUpdated } from '@/components/LastUpdated'
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card'

export function OverviewPage() {
  const { surveyId } = useParams()
  const { queryStart, queryEnd } = useDateRange()

  const {
    data: stats,
    isLoading: statsLoading,
    isFetching: statsFetching,
    refetch: refetchStats,
    dataUpdatedAt: statsUpdatedAt,
    error: statsError,
  } = useSurveyStats(surveyId ?? null, queryStart, queryEnd)

  const {
    data: funnel,
    isLoading: funnelLoading,
    refetch: refetchFunnel,
  } = useSurveyFunnel(surveyId ?? null, queryStart, queryEnd)

  function handleRefresh() {
    void refetchStats()
    void refetchFunnel()
  }

  if (statsError) {
    return <p className="text-sm text-rose-700">Could not load this survey: {statsError.message}</p>
  }

  return (
    <div className="space-y-8">
      <div className="flex justify-end">
        <LastUpdated
          updatedAt={statsUpdatedAt ? new Date(statsUpdatedAt) : null}
          onRefresh={handleRefresh}
          isRefreshing={statsFetching}
        />
      </div>

      {statsLoading ? (
        <p className="text-sm text-slate-400">Loading statistics…</p>
      ) : stats ? (
        <StatsGrid stats={stats} />
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Step Funnel</CardTitle>
        </CardHeader>
        <CardContent>
          {funnelLoading ? (
            <p className="text-sm text-slate-400">Loading funnel…</p>
          ) : funnel ? (
            <FunnelChart funnel={funnel.funnel} />
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Start Words</CardTitle>
        </CardHeader>
        <CardContent>
          {funnelLoading ? (
            <p className="text-sm text-slate-400">Loading…</p>
          ) : funnel ? (
            <StartWordTable startWords={funnel.start_words} />
          ) : null}
        </CardContent>
      </Card>
    </div>
  )
}
