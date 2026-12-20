import Link from 'next/link';
import { apiGetSafe, type ApiRecord } from '@/lib/api';
import { groupedResources } from '@/lib/resources';
import { StatTile } from '@/components/StatTile';

function asNumber(value: unknown): number {
  return typeof value === 'number' ? value : 0;
}

function formatPercent(value: unknown): string {
  return typeof value === 'number' ? `%${value}` : '—';
}

function formatDaysValue(value: unknown): string {
  return typeof value === 'number' ? `${value} gün` : '—';
}

function formatPer100Cows(value: unknown): string {
  return typeof value === 'number' ? `${value} / 100 inek` : '—';
}

interface AttentionItem {
  key: string;
  href: string;
  label: string;
  sublabel?: string;
}

/** "Bugün Dikkat Gerekenler" içindeki tek bir bölüm - var olan raporların
 * (breeding-candidates, bred-animals, withdrawal-periods) sayı kartı
 * yerine küpe no listesi olarak gösterilmesi; hiçbiri yeni bir
 * tahmin/hesap eklemez, sadece zaten türetilen veriyi öne çıkarır. */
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

export default async function Home() {
  const groups = groupedResources();

  const [summary, inventory, herdStatusSummary, penOccupancy, breedingCandidates, bredAnimals, withdrawalPeriods] =
    await Promise.all([
      apiGetSafe<ApiRecord>('/reports/dashboard-summary', {}),
      apiGetSafe<ApiRecord>('/reports/herd-inventory', {}),
      apiGetSafe<ApiRecord[]>('/reports/herd-status-summary', []),
      apiGetSafe<ApiRecord[]>('/reports/pen-occupancy', []),
      apiGetSafe<ApiRecord[]>('/reports/breeding-candidates', []),
      apiGetSafe<ApiRecord[]>('/reports/bred-animals', []),
      apiGetSafe<ApiRecord[]>('/reports/withdrawal-periods', []),
    ]);

  const occupancyRate = typeof summary.pen_occupancy_rate === 'number' ? summary.pen_occupancy_rate : null;
  const calvingInterval = typeof summary.average_calving_interval_days === 'number' ? summary.average_calving_interval_days : null;
  const annualLossRate = typeof summary.annual_loss_rate === 'number' ? summary.annual_loss_rate : null;
  const weaningRate = typeof summary.weaning_rate_per_100_cows === 'number' ? summary.weaning_rate_per_100_cows : null;

  // "Post Partum" (henuz aksiyon gerektirmeyen, bilgi amacli) haric - bkz.
  // reports.service.get_dashboard_summary'deki ayni filtre.
  const breedingNeeded: AttentionItem[] = breedingCandidates
    .filter((c) => c.reason_code !== 'postpartum_waiting')
    .map((c) => ({
      key: String(c.animal_id),
      href: `/animals/${String(c.animal_id)}/profile`,
      label: String(c.tag_number),
      sublabel: String(c.reason ?? ''),
    }));

  const checksNeeded: AttentionItem[] = bredAnimals
    .filter((b) => b.pregnancy_check_due === true)
    .map((b) => ({
      key: String(b.animal_id),
      href: `/animals/${String(b.animal_id)}/profile`,
      label: String(b.tag_number),
      sublabel: `${String(b.days_since_service)} gün`,
    }));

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
      <h1 className="mb-1 text-2xl font-semibold text-slate-900">Dashboard</h1>
      <p className="mb-6 text-slate-500">Sürünün güncel durumu ve dikkat gerektiren kayıtlar.</p>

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

      <div className="mb-8 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        <StatTile
          label="Padok Doluluk Oranı"
          value={formatPercent(occupancyRate)}
          href="/reports/pen-occupancy"
          status={occupancyRate !== null && occupancyRate >= 100 ? 'critical' : 'neutral'}
        />
        <StatTile
          label="Ort. Buzağılama Aralığı"
          value={formatDaysValue(calvingInterval)}
          href="/reports/calving-intervals"
          status={calvingInterval !== null && calvingInterval > 400 ? 'warning' : 'neutral'}
        />
        <StatTile
          label="Yıllık Kayıp Oranı"
          value={formatPercent(annualLossRate)}
          href="/reports/deaths"
          status={annualLossRate !== null && annualLossRate >= 10 ? 'critical' : 'neutral'}
        />
        <StatTile
          label="Sütten Kesim Oranı (Son 12 Ay)"
          value={formatPer100Cows(weaningRate)}
          href="/reports/calf-loss-analysis"
          status="neutral"
        />
      </div>

      <div className="mb-8 grid grid-cols-1 gap-4 lg:grid-cols-2">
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
          <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500">Padok Doluluk</h2>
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

      <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500">Hızlı Erişim</h2>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {groups.map((group) => (
          <div key={group.group} className="rounded border border-slate-200 p-4">
            <h3 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">{group.group}</h3>
            <ul className="space-y-1">
              {group.items.map((resource) => (
                <li key={resource.slug}>
                  <Link href={`/${resource.slug}`} className="text-sm text-slate-700 hover:text-slate-900 hover:underline">
                    {resource.title}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </div>
  );
}
