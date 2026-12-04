import { cn } from '@/lib/utils'
import type { SessionStatus } from '@/api/types'
import { STATUS_LABELS } from '@/lib/status'

const STATUS_STYLES: Record<SessionStatus, string> = {
  completed: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  in_progress: 'bg-sky-50 text-sky-800 ring-sky-200',
  abandoned: 'bg-amber-50 text-amber-800 ring-amber-200',
  declined: 'bg-slate-100 text-slate-700 ring-slate-200',
  opted_out: 'bg-rose-50 text-rose-800 ring-rose-200',
}

export function StatusBadge({ status, className }: { status: SessionStatus; className?: string }) {
  return (
    <span
      className={cn(
        'inline-flex items-center whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset',
        STATUS_STYLES[status],
        className,
      )}
    >
      {STATUS_LABELS[status]}
    </span>
  )
}
