import { createContext, useContext, useMemo, useState, type ReactNode } from 'react'
import { startOfDay } from 'date-fns'
import { defaultEndDate, defaultStartDate } from '@/lib/dateUtils'

interface DateRangeValue {
  /** Values shown in the date picker. */
  startDate: Date | null
  endDate: Date | null
  /**
   * Values to send to the API. An end date of today becomes null, so data
   * that arrives after the page loads is not excluded.
   */
  queryStart: Date | null
  queryEnd: Date | null
  setRange: (start: Date | null, end: Date | null) => void
}

const DateRangeContext = createContext<DateRangeValue | null>(null)

export function DateRangeProvider({ children }: { children: ReactNode }) {
  const [startDate, setStartDate] = useState<Date | null>(defaultStartDate())
  const [endDate, setEndDate] = useState<Date | null>(defaultEndDate())

  const value = useMemo<DateRangeValue>(() => {
    const endIsToday = endDate !== null && endDate >= startOfDay(new Date())
    return {
      startDate,
      endDate,
      queryStart: startDate,
      queryEnd: endIsToday ? null : endDate,
      setRange: (start, end) => {
        setStartDate(start)
        setEndDate(end)
      },
    }
  }, [startDate, endDate])

  return <DateRangeContext.Provider value={value}>{children}</DateRangeContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useDateRange(): DateRangeValue {
  const value = useContext(DateRangeContext)
  if (!value) throw new Error('useDateRange must be used inside DateRangeProvider')
  return value
}
