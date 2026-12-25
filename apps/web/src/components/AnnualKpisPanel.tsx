'use client';

import { useState } from 'react';
import { fetchAnnualKpisAction, type AnnualKpisData } from '@/lib/actions';
import { StatTile } from '@/components/StatTile';

function formatPercent(value: number | null): string {
  return typeof value === 'number' ? `%${value}` : '—';
}

function formatDaysValue(value: number | null): string {
  return typeof value === 'number' ? `${value} gün` : '—';
}

/**
 * Yıllık Performans Özeti (katlanabilir / isteğe bağlı yüklenen bölüm).
 * Günlük Özet açılışını yavaşlatmamak için başlangıçta kapalı gelir;
 * kullanıcı açtığında tek seferlik Server Action ile 3 yıllık KPI'yı çeker.
 */
export function AnnualKpisPanel({ penOccupancyRate }: { penOccupancyRate: number | null }) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<AnnualKpisData | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleToggle() {
    const nextOpen = !open;
    setOpen(nextOpen);
    if (nextOpen && data === null && !loading) {
      setLoading(true);
      setError(null);
      const outcome = await fetchAnnualKpisAction();
      if (outcome.error) {
        setError(outcome.error);
      } else if (outcome.data) {
        setData(outcome.data);
      }
      setLoading(false);
    }
  }

  const weaningSubtitle =
    data && data.weaningDamCount > 0
      ? `${data.weanedCalfCount} sütten kesilen / ${data.weaningDamCount} anaç`
      : 'Henüz sonuçlanan kayıt yok';

  return (
    <div className="rounded border border-slate-200 bg-slate-50/50">
      <button
        type="button"
        onClick={handleToggle}
        className="flex w-full items-center justify-between px-4 py-3 text-left text-sm font-semibold text-slate-700 hover:bg-slate-100/70"
      >
        <span>Yıllık Performans Özeti (Son 12 Ay KPI)</span>
        <span className="text-xs font-normal text-slate-500">{open ? 'Gizle ▲' : 'Göster ▼'}</span>
      </button>

      {open && (
        <div className="border-t border-slate-200 bg-white p-4">
          {loading && <p className="text-sm text-slate-500">Yıllık göstergeler hesaplanıyor...</p>}
          {error && <p className="text-sm text-red-600">{error}</p>}
          {!loading && !error && data && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <StatTile
                label="Padok Doluluk Oranı"
                value={formatPercent(penOccupancyRate)}
                href="/reports/pen-occupancy"
                status={penOccupancyRate !== null && penOccupancyRate >= 100 ? 'critical' : 'neutral'}
              />
              <StatTile
                label="Ort. Buzağılama Aralığı"
                value={formatDaysValue(data.averageCalvingIntervalDays)}
                href="/reports/calving-intervals"
                status={data.averageCalvingIntervalDays !== null && data.averageCalvingIntervalDays > 400 ? 'warning' : 'neutral'}
              />
              <StatTile
                label="Yıllık Kayıp Oranı"
                value={formatPercent(data.annualLossRate)}
                href="/reports/deaths"
                status={data.annualLossRate !== null && data.annualLossRate >= 10 ? 'critical' : 'neutral'}
              />
              <StatTile
                label="Sütten Kesim Oranı (Son 12 Ay)"
                value={formatPercent(data.weaningRatePer100Cows)}
                subtitle={weaningSubtitle}
                href="/reports/calf-loss-analysis"
                status="neutral"
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
