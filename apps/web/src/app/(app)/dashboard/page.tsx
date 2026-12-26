import Link from 'next/link';
import { apiGetSafe, type ApiRecord } from '@/lib/api';
import { AnnualKpisPanel } from '@/components/AnnualKpisPanel';

function asNumber(value: unknown): number {
  return typeof value === 'number' ? value : 0;
}

interface AttentionItem {
  key: string;
  href: string;
  label: string;
  sublabel?: string;
}

function AttentionSection({
  title,
  href,
  items,
  emptyMessage,
}: {
  title: string;
  href: string;
  items: AttentionItem[];
  emptyMessage: string;
}) {
  const visible = items.slice(0, 6);
  const remaining = items.length - visible.length;
  return (
    <div className="rounded border border-slate-200 p-4">
      <div className="mb-2 flex items-center justify-between">
        <h3 className="text-sm font-semibold text-slate-700">{title}</h3>
        <span
          className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
            items.length > 0 ? 'bg-amber-100 text-amber-800' : 'bg-slate-100 text-slate-500'
          }`}
        >
          {items.length}
        </span>
      </div>
      {items.length === 0 ? (
        <p className="text-sm text-slate-400">{emptyMessage}</p>
      ) : (
        <ul className="space-y-0.5 text-sm">
          {visible.map((item) => (
            <li key={item.key}>
              <Link
                href={item.href}
                className="-mx-1.5 flex min-h-[36px] items-center justify-between gap-2 rounded px-1.5 py-1 hover:bg-slate-50 active:bg-slate-100 sm:min-h-0"
              >
                <span className="font-medium text-slate-800 underline-offset-2 hover:underline">{item.label}</span>
                {item.sublabel && <span className="text-right text-slate-500">{item.sublabel}</span>}
              </Link>
            </li>
          ))}
        </ul>
      )}
      {remaining > 0 && <p className="mt-1 text-xs text-slate-400">+{remaining} tane daha</p>}
      <Link href={href} className="mt-2 inline-block text-xs font-medium text-slate-600 hover:underline">
        Tüm listeyi gör →
      </Link>
    </div>
  );
}

function formatDaysUntil(value: unknown): string {
  if (typeof value !== 'number') return '—';
  if (value < 0) return 'Gecikti';
  if (value === 0) return 'Bugün';
  return `${value} gün`;
}

interface DailyOverviewResponse {
  inventory?: ApiRecord;
  herd_status_summary?: ApiRecord[];
  pen_occupancy?: ApiRecord[];
  breeding_candidates?: ApiRecord[];
  bred_animals?: ApiRecord[];
  withdrawal_periods?: ApiRecord[];
  pen_occupancy_rate?: number | null;
}

export default async function DashboardPage() {
  // 7 ayrı ağır API isteği (ve mükerrer sorgular) yerine tek birleşik
  // /reports/daily-overview isteği; ağır yıllık KPI'lar alttaki katlanabilir
  // panelde yalnızca kullanıcı açtığında yüklenir.
  const overview = await apiGetSafe<DailyOverviewResponse>('/reports/daily-overview', {});

  const inventory = overview.inventory ?? {};
  const herdStatusSummary = overview.herd_status_summary ?? [];
  const penOccupancy = overview.pen_occupancy ?? [];
  const breedingCandidates = overview.breeding_candidates ?? [];
  const bredAnimals = overview.bred_animals ?? [];
  const withdrawalPeriods = overview.withdrawal_periods ?? [];
  const occupancyRate = typeof overview.pen_occupancy_rate === 'number' ? overview.pen_occupancy_rate : null;

  const breedingNeeded: AttentionItem[] = breedingCandidates
    .filter((c) => c.reason_code !== 'postpartum_waiting')
    .map((c) => {
      const prevLoss =
        typeof c.previous_pregnancy_loss === 'string' && c.previous_pregnancy_loss
          ? ` · ⚠ ${c.previous_pregnancy_loss} sonrası`
          : '';
      return {
        key: String(c.animal_id),
        href: `/animals/${String(c.animal_id)}/profile`,
        label: String(c.tag_number),
        sublabel: `${String(c.reason ?? '')}${prevLoss}`,
      };
    });

  const checksNeeded: AttentionItem[] = bredAnimals
    .filter((b) => b.pregnancy_check_due === true)
    .map((b) => {
      const prevLoss =
        typeof b.previous_pregnancy_loss === 'string' && b.previous_pregnancy_loss
          ? ` · ⚠ ${b.previous_pregnancy_loss} sonrası`
          : '';
      return {
        key: String(b.animal_id),
        href: `/animals/${String(b.animal_id)}/profile`,
        label: String(b.tag_number),
        sublabel: `${String(b.days_since_service)} gün${prevLoss}`,
      };
    });

  const upcomingCalvings: AttentionItem[] = bredAnimals
    .filter((b) => b.check_status === 'Gebe' && typeof b.days_until_calving === 'number' && b.days_until_calving <= 14)
    .map((b) => ({
      key: String(b.animal_id),
      href: `/animals/${String(b.animal_id)}/profile`,
      label: String(b.tag_number),
      sublabel: formatDaysUntil(b.days_until_calving),
    }));

  const withdrawalsActive: AttentionItem[] = withdrawalPeriods.map((w) => ({
    key: `${String(w.animal_id)}-${String(w.event_date)}`,
    href: `/animals/${String(w.animal_id)}/profile`,
    label: String(w.tag_number),
    sublabel: `${String(w.medication_name)} — ${String(w.days_remaining)} gün`,
  }));

  return (
    <div>
      <div className="mb-3">
        <Link href="/" className="text-sm text-slate-500 hover:text-slate-800">
          ← Ana Sayfa
        </Link>
      </div>
      <h1 className="mb-1 text-2xl font-semibold text-slate-900">Günlük Özet</h1>
      <p className="mb-6 text-slate-500">Sürünün güncel durumu ve bugün dikkat gerektiren kayıtlar.</p>

      <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500">Bugün Dikkat Gerekenler</h2>
      <div className="mb-8 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <AttentionSection
          title="Tohumlama Gerekenler"
          href="/reports/breeding-candidates"
          items={breedingNeeded}
          emptyMessage="Şu an tohumlama bekleyen hayvan yok."
        />
        <AttentionSection
          title="Gebelik Kontrolü Gereken"
          href="/reports/bred-animals"
          items={checksNeeded}
          emptyMessage="Şu an kontrol gereken hayvan yok."
        />
        <AttentionSection
          title="Yaklaşan Doğumlar (14 gün)"
          href="/reports/bred-animals"
          items={upcomingCalvings}
          emptyMessage="Önümüzdeki 14 günde beklenen doğum yok."
        />
        <AttentionSection
          title="İlaç Arınma Süresi Devam Edenler"
          href="/reports/withdrawal-periods"
          items={withdrawalsActive}
          emptyMessage="Arınma süresi devam eden hayvan yok."
        />
      </div>

      <div className="mb-6 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded border border-slate-200 p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Sürü Durum Özeti</h2>
            <span className="text-xs text-slate-500">
              Dişi: <span className="font-medium text-slate-700">{asNumber(inventory.female_active)}</span>
              {' · '}
              Erkek: <span className="font-medium text-slate-700">{asNumber(inventory.male_active)}</span>
            </span>
          </div>
          {herdStatusSummary.length === 0 ? (
            <p className="text-sm text-slate-500">Veri yok.</p>
          ) : (
            <table className="w-full text-sm">
              <tbody>
                {herdStatusSummary.map((row, index) => {
                  const isTotal = row.is_total === true;
                  const isSub = row.level === 1;
                  return (
                    <tr key={index} className={isTotal ? 'border-t border-slate-200' : ''}>
                      <td
                        className={`py-1 pr-2 ${
                          isSub ? 'pl-4 text-slate-500' : isTotal ? 'font-semibold text-slate-900' : 'text-slate-700'
                        }`}
                      >
                        {String(row.category)}
                      </td>
                      <td className={`py-1 text-right tabular-nums ${isTotal ? 'font-semibold text-slate-900' : 'text-slate-700'}`}>
                        {asNumber(row.count)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
          <Link href="/reports/herd-status-summary" className="mt-2 inline-block text-xs font-medium text-slate-600 hover:underline">
            Tüm detayları gör →
          </Link>
        </div>

        <div className="rounded border border-slate-200 p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Padok Doluluk</h2>
            {occupancyRate !== null && (
              <span
                className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                  occupancyRate >= 100
                    ? 'bg-red-100 text-red-800'
                    : occupancyRate >= 85
                      ? 'bg-amber-100 text-amber-800'
                      : 'bg-slate-100 text-slate-700'
                }`}
              >
                Toplam %{occupancyRate}
              </span>
            )}
          </div>
          {penOccupancy.length === 0 ? (
            <p className="text-sm text-slate-500">Henüz padok kaydı yok.</p>
          ) : (
            <div className="space-y-2.5">
              {penOccupancy.slice(0, 6).map((pen) => {
                const rate = typeof pen.occupancy_rate === 'number' ? pen.occupancy_rate : null;
                const fillWidth = rate !== null ? Math.min(rate, 100) : 0;
                const fillColor = rate !== null && rate >= 100 ? 'bg-red-500' : rate !== null && rate >= 85 ? 'bg-amber-500' : 'bg-slate-600';
                return (
                  <div key={String(pen.pen_id)} className="text-sm">
                    <div className="mb-1 flex items-center justify-between">
                      <span className="text-slate-700">
                        {String(pen.code)} — {String(pen.name)}
                      </span>
                      <span className="text-slate-500">
                        {String(pen.current_count)}/{pen.capacity !== null && pen.capacity !== undefined ? String(pen.capacity) : '—'}
                      </span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                      <div className={`h-full rounded-full ${fillColor}`} style={{ width: `${fillWidth}%` }} />
                    </div>
                  </div>
                );
              })}
              <Link href="/reports/pen-occupancy" className="mt-1 inline-block text-xs font-medium text-slate-600 hover:underline">
                Tüm padokları gör →
              </Link>
            </div>
          )}
        </div>
      </div>

      <AnnualKpisPanel penOccupancyRate={occupancyRate} />
    </div>
  );
}
