import { Navigate } from 'react-router-dom'
import { useSurveys } from '@/hooks/useSurveys'

/** Opens the first survey, or shows a message if there are no surveys. */
export function HomePage() {
  const { data, isLoading, error } = useSurveys()

  if (isLoading) return <p className="text-sm text-slate-400">Loading surveys…</p>
  if (error) return <p className="text-sm text-rose-700">Could not load surveys: {error.message}</p>

  const first = data?.surveys[0]
  if (!first) return <p className="text-slate-500">No surveys are available.</p>
  return <Navigate to={`/surveys/${encodeURIComponent(first.survey_id)}`} replace />
}
