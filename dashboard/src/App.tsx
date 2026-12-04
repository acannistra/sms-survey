import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { DateRangeProvider } from '@/context/DateRangeContext'
import { AppLayout } from '@/components/AppLayout'
import { HomePage } from '@/pages/HomePage'
import { SurveyPage } from '@/pages/SurveyPage'
import { LegacyResponsesRedirect } from '@/pages/LegacyResponsesRedirect'
import { ResponseDetailPage } from '@/pages/ResponseDetailPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: 1,
    },
  },
})

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <DateRangeProvider>
        {/* basename="/dashboard" — no trailing slash, matches Vite base: '/dashboard/' */}
        <BrowserRouter basename="/dashboard">
          <Routes>
            <Route element={<AppLayout />}>
              <Route index element={<HomePage />} />
              <Route path="surveys/:surveyId" element={<SurveyPage />} />
              {/* Earlier URL of the responses list */}
              <Route path="surveys/:surveyId/responses" element={<LegacyResponsesRedirect />} />
              <Route
                path="surveys/:surveyId/responses/:sessionId"
                element={<ResponseDetailPage />}
              />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </DateRangeProvider>
    </QueryClientProvider>
  )
}

export default App
