'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import type { QuickAnimalSearchItem } from '@/app/api/animals/search/route';

function statusBadgeClass(status: string | null): string {
  if (status === 'Aktif') return 'bg-emerald-100 text-emerald-800';
  if (status === 'Öldü') return 'bg-red-100 text-red-800';
  return 'bg-amber-100 text-amber-800';
}

export function QuickAnimalSearch({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [query, setQuery] = useState('');
  const [items, setItems] = useState<QuickAnimalSearchItem[]>([]);
  const [loading, setLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  function handleClose() {
    setQuery('');
    onClose();
  }

  useEffect(() => {
    if (!open) return;
    const timer = setTimeout(() => inputRef.current?.focus(), 60);
    return () => clearTimeout(timer);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setQuery('');
        onClose();
      }
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setLoading(true);
      try {
        const res = await fetch(`/api/animals/search?q=${encodeURIComponent(query.trim())}`, {
          signal: controller.signal,
        });
        if (res.ok) {
          const data = (await res.json()) as { items?: QuickAnimalSearchItem[] };
          setItems(data.items ?? []);
        }
      } catch {
        // İptal veya ağ hatası
      } finally {
        setLoading(false);
      }
    }, query.trim() === '' ? 0 : 180);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [open, query]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-slate-900/50 p-3 pt-14 sm:pt-20 print:hidden" onClick={handleClose}>
      <div
        className="w-full max-w-md overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-slate-200 px-3 py-2.5">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="h-5 w-5 shrink-0 text-slate-400">
            <circle cx="11" cy="11" r="8" />
            <path d="m21 21-4.3-4.3" />
          </svg>
          <input
            ref={inputRef}
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Küpe son 4 hane veya isim..."
            className="min-h-[40px] w-full bg-transparent text-base text-slate-900 placeholder:text-slate-400 focus:outline-none sm:text-sm"
          />
          <button
            type="button"
            onClick={handleClose}
            aria-label="Aramayı kapat"
            className="rounded px-2 py-1 text-xs font-medium text-slate-500 hover:bg-slate-100 hover:text-slate-800"
          >
            Kapat
          </button>
        </div>

        <div className="max-h-[65vh] overflow-y-auto divide-y divide-slate-100">
          {loading && items.length === 0 ? (
            <p className="px-4 py-6 text-center text-sm text-slate-400">Aranıyor...</p>
          ) : items.length === 0 ? (
            <p className="px-4 py-6 text-center text-sm text-slate-400">Eşleşen hayvan bulunamadı.</p>
          ) : (
            items.map((animal) => (
              <div key={animal.id} className="flex items-center justify-between gap-2 px-3.5 py-2.5 hover:bg-slate-50">
                <Link href={`/animals/${animal.id}/profile`} onClick={handleClose} className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-base font-semibold text-slate-900 sm:text-sm">{animal.tag_number}</span>
                    {animal.status_name && (
                      <span className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium ${statusBadgeClass(animal.status_name)}`}>
                        {animal.status_name}
                      </span>
                    )}
                  </div>
                  {animal.name && <p className="truncate text-xs text-slate-500">{animal.name}</p>}
                </Link>
                <div className="flex shrink-0 items-center gap-1.5">
                  <Link
                    href={`/health-events/new?animal_id=${animal.id}`}
                    onClick={handleClose}
                    className="rounded border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                  >
                    + Sağlık
                  </Link>
                  <Link
                    href={`/weight-records/new?animal_id=${animal.id}`}
                    onClick={handleClose}
                    className="rounded border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                  >
                    + Tartım
                  </Link>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
