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
  code?: string;
}

export interface ActiveRationTemplate {
  startDate: string;
  note: string;
  items: { feedItemId: string; dailyQuantityPerAnimal: string; unitId: string; scopeId: string }[];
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

function formatIsoDateTr(iso: string): string {
  const parts = iso.split('-');
  if (parts.length === 3) return `${parts[2]}.${parts[1]}.${parts[0]}`;
  return iso;
}

function formatQty(value: number): string {
  return value.toLocaleString('tr-TR', { maximumFractionDigits: 2 });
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
  activeRationsByPen,
  penCounts,
}: {
  pens: PenOption[];
  feedItems: FeedItemOption[];
  units: UnitOption[];
  scopes: ScopeOption[];
  /** Belirtilirse form DÜZENLEME modunda çalışır (createPenRationAction yerine
   * updatePenRationAction çağrılır) - bkz. app/(app)/pen-rations/[id]/edit. */
  rationId?: number;
  initial?: RationFormInitial;
  /** Padok ID -> aktif rasyon (yeni rasyonda tek tuşla kopyalamak için). */
  activeRationsByPen?: Record<number, ActiveRationTemplate>;
  /** Padok ID -> güncel hayvan sayısı (anlık mikser toplamı önizlemesi için). */
  penCounts?: Record<number, number>;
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
  const [copiedNotice, setCopiedNotice] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isPending, startTransition] = useTransition();

  const selectedPenNum = penId ? Number(penId) : null;
  const activeTemplate = !rationId && selectedPenNum !== null ? activeRationsByPen?.[selectedPenNum] : undefined;
  const penAnimalCount = selectedPenNum !== null ? penCounts?.[selectedPenNum] : undefined;

  function handlePenChange(nextPenId: string) {
    setPenId(nextPenId);
    setCopiedNotice(false);
  }

  function handleCopyActiveRation() {
    if (!activeTemplate || activeTemplate.items.length === 0) return;
    const baseKey = nextKey;
    setRows(
      activeTemplate.items.map((item, idx) => ({
        key: baseKey + idx,
        feedItemId: item.feedItemId,
        dailyQuantityPerAnimal: item.dailyQuantityPerAnimal,
        unitId: item.unitId,
        scopeId: item.scopeId,
      }))
    );
    setNextKey(baseKey + activeTemplate.items.length);
    if (!note && activeTemplate.note) {
      setNote(activeTemplate.note);
    }
    setCopiedNotice(true);
    setError(null);
  }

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

  const feedItemMap = new Map(feedItems.map((f) => [String(f.id), f.name]));
  const unitMap = new Map(units.map((u) => [String(u.id), u.name]));
  const scopeMap = new Map(scopes.map((s) => [String(s.id), s]));

  const mixerLines = rows
    .map((row) => {
      const qty = Number(row.dailyQuantityPerAnimal);
      if (!row.feedItemId || Number.isNaN(qty) || qty <= 0) return null;
      const scope = scopeMap.get(row.scopeId);
      const isAllScope = !scope?.code || scope.code === 'TUMU';
      const unitName = unitMap.get(row.unitId) ?? '';
      return {
        key: row.key,
        feedName: feedItemMap.get(row.feedItemId) ?? 'Yem',
        qtyPerAnimal: qty,
        unitName,
        scopeName: scope?.name ?? '',
        isAllScope,
        totalForPen: isAllScope && penAnimalCount !== undefined ? qty * penAnimalCount : null,
      };
    })
    .filter((line): line is NonNullable<typeof line> => line !== null);

  const mixerTotalsByUnit = new Map<string, number>();
  let hasSubsetScope = false;
  for (const line of mixerLines) {
    if (line.totalForPen !== null) {
      mixerTotalsByUnit.set(line.unitName, (mixerTotalsByUnit.get(line.unitName) ?? 0) + line.totalForPen);
    } else if (!line.isAllScope) {
      hasSubsetScope = true;
    }
  }

  return (
    <div className="max-w-2xl space-y-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <label className="mb-1 block text-sm font-medium text-slate-700">
            Padok <span className="text-red-500">*</span>
          </label>
          <select value={penId} onChange={(e) => handlePenChange(e.target.value)} className={fieldClass}>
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

      {activeTemplate && (
        <div className="flex flex-col gap-2.5 rounded-lg border border-sky-200 bg-sky-50/70 p-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-sm text-sky-900">
            <div className="font-medium">
              Bu padokta aktif bir rasyon var ({activeTemplate.items.length} kalem, başlangıç:{' '}
              {formatIsoDateTr(activeTemplate.startDate)}).
            </div>
            <div className="text-xs text-sky-700">
              {copiedNotice
                ? 'Mevcut rasyon kalemleri yüklendi — sadece değişen miktarları düzenleyip kaydedebilirsiniz.'
                : 'Baştan yazmak yerine mevcut kalemleri tek dokunuşla kopyalayabilirsiniz.'}
            </div>
          </div>
          <button
            type="button"
            onClick={handleCopyActiveRation}
            className="min-h-[40px] shrink-0 rounded-md border border-sky-300 bg-white px-3 py-1.5 text-sm font-medium text-sky-800 hover:bg-sky-100 sm:min-h-0"
          >
            Mevcut Rasyonu Kopyala
          </button>
        </div>
      )}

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

      {selectedPenNum !== null && penAnimalCount !== undefined && mixerLines.length > 0 && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50/70 p-3.5 text-sm">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-emerald-950">Anlık Günlük Mikser Özeti</span>
            <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-medium text-emerald-800">
              Padokta {penAnimalCount} hayvan
            </span>
          </div>
          {penAnimalCount === 0 ? (
            <p className="text-xs text-emerald-800">
              Bu padokta şu an aktif hayvan görünmüyor; hayvan taşındığında mikser toplamı otomatik hesaplanır.
            </p>
          ) : (
            <>
              <ul className="space-y-1 text-xs text-emerald-900">
                {mixerLines.map((line) => (
                  <li key={line.key} className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="font-medium">{line.feedName}</span>
                    {line.totalForPen !== null ? (
                      <span className="tabular-nums">
                        {formatQty(line.qtyPerAnimal)} × {penAnimalCount} ={' '}
                        <strong>
                          {formatQty(line.totalForPen)} {line.unitName}
                        </strong>
                      </span>
                    ) : (
                      <span className="text-emerald-700">
                        hayvan başı {formatQty(line.qtyPerAnimal)} {line.unitName} ({line.scopeName})
                      </span>
                    )}
                  </li>
                ))}
              </ul>
              {mixerTotalsByUnit.size > 0 && (
                <div className="mt-2.5 flex flex-wrap items-baseline justify-between gap-2 border-t border-emerald-200 pt-2 text-sm font-semibold text-emerald-950">
                  <span>Günlük Toplam Karışım</span>
                  <span className="tabular-nums">
                    {Array.from(mixerTotalsByUnit.entries())
                      .map(([unitName, total]) => `${formatQty(total)} ${unitName}`)
                      .join(' + ')}
                  </span>
                </div>
              )}
              {hasSubsetScope && (
                <p className="mt-1.5 text-[11px] text-emerald-700">
                  * Yalnızca buzağı veya yetişkin grubuna ayrılan kalemler genel toplama dahil edilmez; yaş grubu
                  sayısına göre ayrıca hesaplanır.
                </p>
              )}
            </>
          )}
        </div>
      )}

      {error && <div className="rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}

      <div className="sticky bottom-16 z-10 -mx-4 border-t border-slate-200 bg-white/95 px-4 py-3 backdrop-blur sm:static sm:mx-0 sm:border-t-0 sm:bg-transparent sm:p-0">
        <button
          type="button"
          onClick={handleSubmit}
          disabled={isPending}
          className="min-h-[44px] w-full rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-emerald-700 disabled:opacity-50 sm:min-h-0 sm:w-auto"
        >
          {isPending ? 'Kaydediliyor...' : rationId ? 'Değişiklikleri Kaydet' : 'Rasyonu Kaydet'}
        </button>
      </div>
    </div>
  );
}
