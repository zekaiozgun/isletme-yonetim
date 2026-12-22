'use client';

import { useRef, useState } from 'react';

interface TableSearchProps {
  placeholder?: string;
  emptyMessage?: string;
  /** Arama kutusuyla aynı satırda gösterilecek ek kontroller (örn. CSV indirme butonu). */
  actions?: React.ReactNode;
  children: React.ReactNode;
  /** Belirtilirse arama CLIENT-SIDE (satırları JS ile gizleme) değil
   * SUNUCU TARAFINDA yapılır: kutu, mevcut `q` değeriyle önceden
   * doldurulmuş bir GET formu olarak render edilir - Enter'a basmak (ya
   * da butona tıklamak) sayfayı `?q=...` ile yeniden yükler, satırlar
   * zaten backend tarafından filtrelenmiş gelir (bkz. ReportConfig.serverSearch). */
  serverQuery?: string;
}

/**
 * Sunucuda render edilmiş bir tabloyu (children) saran istemci bileşeni.
 * Arama kutusu, tbody icindeki her <tr>'nin data-search attribute'unu
 * (ResourceTable/ReportTable tarafindan doldurulur) sorguyla karsilastirip
 * CSS ile gizler/gosterir - satirlar yeniden render edilmez, tablo verisi
 * ve lookup cozumlemesi sunucuda kalir.
 */
export function TableSearch({
  placeholder = 'Ara...',
  emptyMessage = 'Aramanızla eşleşen kayıt yok.',
  actions,
  children,
  serverQuery,
}: TableSearchProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState('');
  const [noMatches, setNoMatches] = useState(false);

  function applyFilter(value: string) {
    const needle = value.trim().toLocaleLowerCase('tr-TR');
    const rows = containerRef.current?.querySelectorAll<HTMLElement>('tbody tr[data-search]');
    const cards = containerRef.current?.querySelectorAll<HTMLElement>('[data-search-card]');
    let visibleRows = 0;
    rows?.forEach((row) => {
      const haystack = row.dataset.search ?? '';
      const match = needle === '' || haystack.includes(needle);
      row.classList.toggle('hidden', !match);
      if (match) visibleRows += 1;
    });
    let visibleCards = 0;
    cards?.forEach((card) => {
      const haystack = card.dataset.searchCard ?? '';
      const match = needle === '' || haystack.includes(needle);
      card.classList.toggle('hidden', !match);
      if (match) visibleCards += 1;
    });
    const visibleCount = (rows && rows.length > 0 ? visibleRows : 0) + (cards && cards.length > 0 ? visibleCards : 0);
    setNoMatches(needle !== '' && visibleCount === 0);
  }

  if (serverQuery !== undefined) {
    return (
      <div>
        <form method="get" className="mb-3 flex flex-wrap items-center gap-3 print:hidden">
          <input
            type="search"
            name="q"
            defaultValue={serverQuery}
            placeholder={placeholder}
            className="min-h-[44px] w-full max-w-sm rounded border border-slate-300 px-3 py-2 text-base text-slate-900 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:py-1.5 sm:text-sm"
          />
          <button type="submit" className="min-h-[44px] rounded-lg bg-[#0f2942] px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-[#1a3c5e] sm:min-h-0 sm:px-3 sm:py-1.5">
            Ara
          </button>
          {actions}
        </form>
        <div>{children}</div>
      </div>
    );
  }

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-3 print:hidden">
        <input
          type="search"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            applyFilter(event.target.value);
          }}
          placeholder={placeholder}
          className="min-h-[44px] w-full max-w-sm rounded border border-slate-300 px-3 py-2 text-base text-slate-900 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:py-1.5 sm:text-sm"
        />
        {actions}
      </div>
      <div ref={containerRef}>{children}</div>
      {noMatches && <p className="mt-3 text-sm text-slate-500">{emptyMessage}</p>}
    </div>
  );
}
