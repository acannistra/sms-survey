import { Navigate, useLocation, useParams } from 'react-router-dom'

/** Sends /surveys/:surveyId/responses to /surveys/:surveyId, with the same filters. */
export function LegacyResponsesRedirect() {
  const { surveyId } = useParams()
  const { search } = useLocation()
  return <Navigate to={`/surveys/${encodeURIComponent(surveyId ?? '')}${search}`} replace />
}
