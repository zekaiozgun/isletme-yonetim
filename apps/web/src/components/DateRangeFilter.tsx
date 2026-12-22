import { Suspense } from 'react';
import { DateRangePresets } from '@/components/DateRangePresets';

export function DateRangeFilter({ start, end }: { start: string; end: string }) {
  return (
    <div className="mb-4 space-y-2 rounded border border-slate-200 bg-slate-50 p-3 print:hidden">
      <form method="get" className="flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor="start" className="mb-1 block text-xs font-medium text-slate-600">
            Başlangıç
          </label>
          <input
            type="date"
            id="start"
            name="start"
            defaultValue={start}
            className="min-h-[44px] rounded border border-slate-300 bg-white px-2.5 py-1.5 text-base text-slate-900 sm:min-h-0 sm:px-2 sm:text-sm"
          />
        </div>
        <div>
          <label htmlFor="end" className="mb-1 block text-xs font-medium text-slate-600">
            Bitiş
          </label>
          <input
            type="date"
            id="end"
            name="end"
            defaultValue={end}
            className="min-h-[44px] rounded border border-slate-300 bg-white px-2.5 py-1.5 text-base text-slate-900 sm:min-h-0 sm:px-2 sm:text-sm"
          />
        </div>
        <button
          type="submit"
          className="min-h-[44px] rounded-lg bg-[#0f2942] px-3.5 py-1.5 text-sm font-medium text-white transition-colors hover:bg-[#1a3c5e] sm:min-h-0 sm:px-3"
        >
          Filtrele
        </button>
      </form>
      <Suspense fallback={null}>
        <DateRangePresets currentStart={start} currentEnd={end} />
      </Suspense>
    </div>
  );
}
