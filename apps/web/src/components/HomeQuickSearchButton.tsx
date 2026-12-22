'use client';

import { useState } from 'react';
import { QuickAnimalSearch } from '@/components/QuickAnimalSearch';

/** Ana sayfadaki karşılama bandı içinde yer alan hızlı küpe arama çubuğu -
 * tıklandığında mevcut QuickAnimalSearch penceresini açar (ek API yükü yok). */
export function HomeQuickSearchButton() {
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex min-h-[44px] w-full max-w-md items-center gap-2.5 rounded-xl border border-[#cbd9ea] bg-white/95 px-3.5 py-2.5 text-left text-sm text-slate-500 shadow-2xs transition-colors hover:border-emerald-500/60 hover:bg-white active:bg-slate-50"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="h-4 w-4 shrink-0 text-emerald-600"
        >
          <circle cx="11" cy="11" r="8" />
          <path d="m21 21-4.3-4.3" />
        </svg>
        <span className="truncate">Küpe no (son 4 hane) veya isim ile hayvan ara...</span>
      </button>
      <QuickAnimalSearch open={open} onClose={() => setOpen(false)} />
    </>
  );
}
