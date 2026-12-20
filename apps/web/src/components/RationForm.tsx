'use client';

import { useState, useTransition } from 'react';
import { useRouter } from 'next/navigation';
import { createPenRationAction, updatePenRationAction, type RationItemInput } from '@/lib/actions';

interface PenOption {
  id: number;
  label: string;
}

interface FeedItemOption {
  id: number;
  name: string;
}

interface UnitOption {
  id: number;
  name: string;
}

interface ScopeOption {
  id: number;
  name: string;
}

interface ItemRow {
  key: number;
  feedItemId: string;
  dailyQuantityPerAnimal: string;
  unitId: string;
  scopeId: string;
}

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function emptyRow(key: number, defaultUnitId: string, defaultScopeId: string): ItemRow {
  return { key, feedItemId: '', dailyQuantityPerAnimal: '', unitId: defaultUnitId, scopeId: defaultScopeId };
}

export interface RationFormInitial {
  penId: string;
  startDate: string;
  note: string;
  items: { feedItemId: string; dailyQuantityPerAnimal: string; unitId: string; scopeId: string }[];
}

export function RationForm({
  pens,
  feedItems,
  units,
  scopes,
  rationId,
  initial,
}: {
  pens: PenOption[];
  feedItems: FeedItemOption[];
  units: UnitOption[];
  scopes: ScopeOption[];
  /** Belirtilirse form DÜZENLEME modunda çalışır (createPenRationAction yerine
   * updatePenRationAction çağrılır) - bkz. app/(app)/pen-rations/[id]/edit. */
  rationId?: number;
  initial?: RationFormInitial;
}) {
  const router = useRouter();
  const defaultUnitId = units[0] ? String(units[0].id) : '';
  const defaultScopeId = scopes[0] ? String(scopes[0].id) : '';
  const [penId, setPenId] = useState(initial?.penId ?? '');
  const [startDate, setStartDate] = useState(initial?.startDate ?? todayIso());
  const [note, setNote] = useState(initial?.note ?? '');
  const [rows, setRows] = useState<ItemRow[]>(
    initial && initial.items.length > 0
      ? initial.items.map((item, index) => ({ key: index, ...item }))
      : [emptyRow(0, defaultUnitId, defaultScopeId)]
  );
  const [nextKey, setNextKey] = useState(rows.length);
  const [error, setError] = useState<string | null>(null);
  const [isPending, startTransition] = useTransition();

  function updateRow(key: number, patch: Partial<ItemRow>) {
    setRows((prev) => prev.map((row) => (row.key === key ? { ...row, ...patch } : row)));
  }

  function addRow() {
    setRows((prev) => [...prev, emptyRow(nextKey, defaultUnitId, defaultScopeId)]);
    setNextKey((k) => k + 1);
  }

  function removeRow(key: number) {
    setRows((prev) => (prev.length > 1 ? prev.filter((row) => row.key !== key) : prev));
  }

  function handleSubmit() {
    setError(null);

    if (!penId) {
      setError('Padok seçin.');
      return;
    }
    if (!startDate) {
      setError('Başlangıç tarihi seçin.');
      return;
    }

    const items: RationItemInput[] = [];
    for (const row of rows) {
      if (!row.feedItemId && !row.dailyQuantityPerAnimal) continue; // bos satir - atla
      if (!row.feedItemId || !row.dailyQuantityPerAnimal || !row.unitId || !row.scopeId) {
        setError('Her rasyon kalemi için yem ürünü, miktar, birim ve uygulanacak grup seçilmeli.');
        return;
      }
      const quantity = Number(row.dailyQuantityPerAnimal);
      if (Number.isNaN(quantity) || quantity <= 0) {
        setError('Miktarlar geçerli bir pozitif sayı olmalı.');
        return;
      }
      items.push({
        feedItemId: Number(row.feedItemId),
        dailyQuantityPerAnimal: quantity,
        unitId: Number(row.unitId),
        scopeId: Number(row.scopeId),
      });
    }

    if (items.length === 0) {
      setError('En az bir rasyon kalemi (yem ürünü + miktar) girin.');
      return;
    }

    startTransition(async () => {
      const result = rationId
        ? await updatePenRationAction(rationId, Number(penId), startDate, note, items)
        : await createPenRationAction(Number(penId), startDate, note, items);
      if (result.error !== undefined) {
        setError(result.error);
        return;
      }
      router.push('/pen-rations');
    });
  }

  const fieldClass =
    'min-h-[44px] w-full rounded border border-slate-300 px-3 py-2 text-base text-slate-900 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:py-1.5 sm:text-sm';

  return (
    <div className="max-w-2xl space-y-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <label className="mb-1 block text-sm font-medium text-slate-700">
            Padok <span className="text-red-500">*</span>
          </label>
          <select value={penId} onChange={(e) => setPenId(e.target.value)} className={fieldClass}>
            <option value="" disabled>
              Seçiniz...
            </option>
            {pens.map((pen) => (
              <option key={pen.id} value={pen.id}>
                {pen.label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-sm font-medium text-slate-700">
            Başlangıç Tarihi <span className="text-red-500">*</span>
          </label>
          <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className={fieldClass} />
        </div>
      </div>

      <div>
        <label className="mb-1 block text-sm font-medium text-slate-700">Not</label>
        <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} className={fieldClass} />
      </div>

      <div>
        <div className="mb-2 flex flex-wrap items-center justify-between gap-1">
          <label className="block text-sm font-medium text-slate-700">
            Rasyon Kalemleri <span className="text-red-500">*</span>
          </label>
          <span className="text-xs text-slate-400">Miktar: hayvan başına, günlük</span>
        </div>
        <div className="space-y-2.5">
          {rows.map((row) => (
            <div key={row.key} className="flex flex-col gap-2 rounded-lg border border-slate-200 bg-slate-50/50 p-2.5 sm:flex-row sm:flex-wrap sm:items-center sm:bg-transparent sm:p-2">
              <select
                value={row.feedItemId}
                onChange={(e) => updateRow(row.key, { feedItemId: e.target.value })}
                className="min-h-[44px] w-full rounded border border-slate-300 bg-white px-2.5 py-2 text-base text-slate-900 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:flex-1 sm:px-2 sm:py-1.5 sm:text-sm"
              >
                <option value="">Yem ürünü seçin...</option>
                {feedItems.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  inputMode="decimal"
                  step="0.001"
                  min="0"
                  placeholder="Miktar"
                  value={row.dailyQuantityPerAnimal}
                  onChange={(e) => updateRow(row.key, { dailyQuantityPerAnimal: e.target.value })}
                  className="min-h-[44px] flex-1 rounded border border-slate-300 bg-white px-2.5 py-2 text-base text-slate-900 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:w-28 sm:flex-none sm:px-2 sm:py-1.5 sm:text-sm"
                />
                <select
                  value={row.unitId}
                  onChange={(e) => updateRow(row.key, { unitId: e.target.value })}
                  className="min-h-[44px] w-28 rounded border border-slate-300 bg-white px-2.5 py-2 text-base text-slate-900 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:w-24 sm:px-2 sm:py-1.5 sm:text-sm"
                >
                  {units.map((unit) => (
                    <option key={unit.id} value={unit.id}>
                      {unit.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex items-center gap-2 sm:w-auto">
                <select
                  value={row.scopeId}
                  onChange={(e) => updateRow(row.key, { scopeId: e.target.value })}
                  className="min-h-[44px] flex-1 rounded border border-slate-300 bg-white px-2.5 py-2 text-base text-slate-900 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:w-48 sm:flex-none sm:px-2 sm:py-1.5 sm:text-sm"
                  title="Bu kalem padoktaki hangi hayvanlara uygulanır"
                >
                  {scopes.map((scope) => (
                    <option key={scope.id} value={scope.id}>
                      {scope.name}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={() => removeRow(row.key)}
                  disabled={rows.length === 1}
                  className="flex h-11 w-11 shrink-0 items-center justify-center rounded border border-slate-200 bg-white text-sm text-slate-500 hover:bg-slate-100 hover:text-red-600 disabled:opacity-30 sm:h-auto sm:w-auto sm:border-0 sm:bg-transparent sm:px-2 sm:py-1.5"
                  aria-label="Kalemi kaldır"
                >
                  ✕
                </button>
              </div>
            </div>
          ))}
        </div>
        <button
          type="button"
          onClick={addRow}
          className="mt-2 min-h-[44px] w-full rounded border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 sm:min-h-0 sm:w-auto sm:py-1.5"
        >
          + Kalem Ekle
        </button>
      </div>

      {error && <div className="rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}

      <div className="sticky bottom-16 z-10 -mx-4 border-t border-slate-200 bg-white/95 px-4 py-3 backdrop-blur sm:static sm:mx-0 sm:border-t-0 sm:bg-transparent sm:p-0">
        <button
          type="button"
          onClick={handleSubmit}
          disabled={isPending}
          className="min-h-[44px] w-full rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-50 sm:min-h-0 sm:w-auto"
        >
          {isPending ? 'Kaydediliyor...' : rationId ? 'Değişiklikleri Kaydet' : 'Rasyonu Kaydet'}
        </button>
      </div>
    </div>
  );
}
