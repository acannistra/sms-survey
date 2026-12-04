import type { SessionStatus } from '@/api/types'

export const STATUS_LABELS: Record<SessionStatus, string> = {
  completed: 'Completed',
  in_progress: 'In progress',
  abandoned: 'Abandoned',
  declined: 'Declined',
  opted_out: 'Opted out',
}
