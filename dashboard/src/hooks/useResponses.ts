import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { getSession, listResponses } from '@/api/client'
import type { ResponseDetail, ResponseListResponse, SessionStatus } from '@/api/types'

export function useResponses(
  surveyId: string | undefined,
  startDate: Date | null,
  endDate: Date | null,
  statuses: SessionStatus[],
  page: number,
  pageSize: number,
) {
  return useQuery<ResponseListResponse, Error>({
    queryKey: [
      'responses',
      surveyId,
      startDate?.toISOString(),
      endDate?.toISOString(),
      statuses.join(','),
      page,
      pageSize,
    ],
    queryFn: () => listResponses(surveyId!, { startDate, endDate, statuses, page, pageSize }),
    enabled: !!surveyId,
    placeholderData: keepPreviousData,
    refetchInterval: 60000,
  })
}

export function useSessionDetail(sessionId: number | null) {
  return useQuery<ResponseDetail, Error>({
    queryKey: ['session', sessionId],
    queryFn: () => getSession(sessionId!),
    enabled: sessionId !== null && !Number.isNaN(sessionId),
  })
}
