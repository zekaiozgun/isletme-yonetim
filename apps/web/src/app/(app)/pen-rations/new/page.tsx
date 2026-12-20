import Link from 'next/link';
import { apiGetSafe, type ApiRecord } from '@/lib/api';
import { getResource } from '@/lib/resources';
import { RationForm } from '@/components/RationForm';
import { RelatedLookupsBar } from '@/components/RelatedLookupsBar';

const RATION_RELATED_LOOKUPS = ['feed-items', 'feed-units']
  .map((slug) => getResource(slug))
  .filter((r): r is NonNullable<typeof r> => r !== undefined)
  .map((r) => ({ slug: r.slug, title: r.title }));

export default async function NewPenRationPage() {
  const [pens, feedItems, units, scopes, rations, occupancy] = await Promise.all([
    apiGetSafe<ApiRecord[]>('/pens', []),
    apiGetSafe<ApiRecord[]>('/feed/items', []),
    apiGetSafe<ApiRecord[]>('/feed/units', []),
    apiGetSafe<ApiRecord[]>('/feed/ration-item-scopes', []),
    apiGetSafe<ApiRecord[]>('/feed/rations', []),
    apiGetSafe<ApiRecord[]>('/reports/pen-occupancy', []),
  ]);

  const penOptions = pens
    .map((p) => ({ id: Number(p.id), label: `${String(p.code)} - ${String(p.name)}` }))
    .sort((a, b) => a.label.localeCompare(b.label, 'tr-TR'));
  const feedItemOptions = feedItems
    .map((f) => ({ id: Number(f.id), name: String(f.name) }))
    .sort((a, b) => a.name.localeCompare(b.name, 'tr-TR'));
  const unitOptions = units.map((u) => ({ id: Number(u.id), name: String(u.name) }));
  const scopeOptions = scopes.map((s) => ({
    id: Number(s.id),
    name: String(s.name),
    code: s.code ? String(s.code) : undefined,
  }));

  const activeRationsByPen: Record<
    number,
    {
      startDate: string;
      note: string;
      items: { feedItemId: string; dailyQuantityPerAnimal: string; unitId: string; scopeId: string }[];
    }
  > = {};
  for (const r of rations) {
    if (r.end_date !== null && r.end_date !== undefined) continue;
    const pid = Number(r.pen_id);
    const rItems = Array.isArray(r.items) ? (r.items as ApiRecord[]) : [];
    if (rItems.length === 0) continue;
    activeRationsByPen[pid] = {
      startDate: String(r.start_date),
      note: r.note ? String(r.note) : '',
      items: rItems.map((item) => ({
        feedItemId: String(item.feed_item_id),
        dailyQuantityPerAnimal: String(Number(item.daily_quantity_per_animal)),
        unitId: String(item.unit_id),
        scopeId: String(item.scope_id),
      })),
    };
  }

  const penCounts: Record<number, number> = {};
  for (const row of occupancy) {
    penCounts[Number(row.pen_id)] = Number(row.current_count ?? 0);
  }

  return (
    <div>
      <div className="mb-4 flex items-center gap-3">
        <Link href="/pen-rations" className="text-sm text-slate-500 hover:text-slate-800">
          ← Padok Rasyonları
        </Link>
      </div>
      <h1 className="mb-1 text-xl font-semibold text-slate-900">Yeni Padok Rasyonu</h1>
      <p className="mb-4 text-sm text-slate-500">
        Bir padok için rasyon (yem karışımı) belirleyin — miktarlar hayvan başına, günlük olarak girilir. Bu padok
        için önceden açık bir rasyon varsa, bu tarihten itibaren otomatik olarak kapanır. Anne-yavru padoklarında,
        buzağıların yetişkinlerle aynı porsiyonu yiyormuş gibi hesaplanmaması için her kalemin{' '}
        <strong>Uygulanacak Grup</strong>unu (Tüm Hayvanlar / Sadece Buzağı / Sadece Yetişkin) seçin.
      </p>
      <RelatedLookupsBar items={RATION_RELATED_LOOKUPS} />
      <RationForm
        pens={penOptions}
        feedItems={feedItemOptions}
        units={unitOptions}
        scopes={scopeOptions}
        activeRationsByPen={activeRationsByPen}
        penCounts={penCounts}
      />
    </div>
  );
}
