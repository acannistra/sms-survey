import { Card } from '@/components/ui/card'
import type { SurveyStatsResponse } from '@/api/types'

interface StatCardProps {
  title: string
  value: string | number
}

function StatCard({ title, value }: StatCardProps) {
  return (
    <Card className="px-4 py-3">
      <p className="text-xs font-medium text-slate-500">{title}</p>
      <p className="mt-1 text-xl font-semibold tabular-nums text-slate-900">{value}</p>
    </Card>
  )
}

interface StatsGridProps {
  stats: SurveyStatsResponse
}

export function StatsGrid({ stats }: StatsGridProps) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
      <StatCard title="Sessions Started" value={stats.sessions_started} />
      <StatCard title="Consents Given" value={stats.consents_given} />
      <StatCard title="Completed" value={stats.sessions_completed} />
      <StatCard title="Unique Participants" value={stats.unique_participants} />
      <StatCard title="Active (last 48h)" value={stats.active_last_48h} />
      <StatCard title="Opt-outs (global)" value={stats.opt_outs} />
      <StatCard
        title="Completion Rate"
        value={`${stats.avg_completion_pct.toFixed(1)}%`}
      />
    </div>
  )
}
