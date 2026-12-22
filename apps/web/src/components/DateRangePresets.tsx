'use client';

import Link from 'next/link';
import { usePathname, useSearchParams } from 'next/navigation';
import { addDaysToIstanbulIso, previousMonthRangeIstanbul, todayIstanbulIso } from '@/lib/format';

interface Preset {
  label: string;
  start: string;
  end: string;
}

function buildPresets(): Preset[] {
  const today = todayIstanbulIso();
  const [yearStr, monthStr] = today.split('-');
  const year = Number(yearStr);
  const prevMonth = previousMonthRangeIstanbul();

  return [
    { label: 'Bu Ay', start: `${yearStr}-${monthStr}-01`, end: today },
    { label: 'Geçen Ay', start: prevMonth.start, end: prevMonth.end },
    { label: 'Son 3 Ay', start: addDaysToIstanbulIso(-90), end: today },
    { label: 'Bu Yıl', start: `${yearStr}-01-01`, end: today },
    { label: 'Geçen Yıl', start: `${year - 1}-01-01`, end: `${year - 1}-12-31` },
  ];
}

export function DateRangePresets({ currentStart, currentEnd }: { currentStart?: string; currentEnd?: string }) {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const presets = buildPresets();

  function buildHref(preset: Preset): string {
    const next = new URLSearchParams(searchParams.toString());
    next.set('start', preset.start);
    next.set('end', preset.end);
    return `${pathname}?${next.toString()}`;
  }

  return (
    <div className="flex flex-wrap items-center gap-1.5 pt-1">
      <span className="mr-1 text-xs text-slate-500">Hızlı dönem:</span>
      {presets.map((preset) => {
        const active = currentStart === preset.start && currentEnd === preset.end;
        return (
          <Link
            key={preset.label}
            href={buildHref(preset)}
            className={`rounded-full px-2.5 py-1 text-xs font-medium transition ${
              active
                ? 'bg-[#0f2942] text-white'
                : 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-100'
            }`}
          >
            {preset.label}
          </Link>
        );
      })}
    </div>
  );
}
