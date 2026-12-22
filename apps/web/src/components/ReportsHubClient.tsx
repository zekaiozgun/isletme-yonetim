'use client';

import { useMemo, useState, useSyncExternalStore } from 'react';
import Link from 'next/link';

export interface ReportHubItem {
  slug: string;
  title: string;
  description: string;
  group: string;
  kind: 'anlik' | 'tarihli' | 'durumlu';
}

export interface ReportHubGroup {
  group: string;
  items: ReportHubItem[];
}

const STORAGE_KEY = 'isletme-favorite-reports-v1';
const EMPTY_FAVORITES: string[] = [];
const listeners = new Set<() => void>();
let cachedRaw: string | null = null;
let cachedParsed: string[] = EMPTY_FAVORITES;

function readFavoritesSnapshot(): string[] {
  if (typeof window === 'undefined') return EMPTY_FAVORITES;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw === cachedRaw) return cachedParsed;
    cachedRaw = raw;
    if (!raw) {
      cachedParsed = EMPTY_FAVORITES;
      return cachedParsed;
    }
    const parsed = JSON.parse(raw);
    cachedParsed = Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === 'string') : EMPTY_FAVORITES;
    return cachedParsed;
  } catch {
    return EMPTY_FAVORITES;
  }
}

function getServerSnapshot(): string[] {
  return EMPTY_FAVORITES;
}

function subscribeFavorites(callback: () => void): () => void {
  listeners.add(callback);
  const onStorage = (event: StorageEvent) => {
    if (event.key === STORAGE_KEY) callback();
  };
  window.addEventListener('storage', onStorage);
  return () => {
    listeners.delete(callback);
    window.removeEventListener('storage', onStorage);
  };
}

function toggleFavoriteSlug(slug: string) {
  const current = readFavoritesSnapshot();
  const next = current.includes(slug) ? current.filter((s) => s !== slug) : [...current, slug];
  try {
    const raw = JSON.stringify(next);
    window.localStorage.setItem(STORAGE_KEY, raw);
    cachedRaw = raw;
    cachedParsed = next;
  } catch {
    // localStorage dolu/kapaliysa sessizce gec
  }
  for (const listener of listeners) listener();
}

function groupAccentClass(group: string): string {
  const g = group.toLocaleLowerCase('tr-TR');
  if (g.includes('üreme') || g.includes('tohum')) return 'border-l-rose-400';
  if (g.includes('sağlık')) return 'border-l-emerald-500';
  if (g.includes('yem') || g.includes('padok')) return 'border-l-amber-500';
  if (g.includes('mali') || g.includes('finans')) return 'border-l-sky-500';
  if (g.includes('sürü') || g.includes('genetik') || g.includes('büyüme')) return 'border-l-indigo-500';
  return 'border-l-slate-400';
}

function kindLabel(kind: ReportHubItem['kind']): { text: string; className: string } {
  if (kind === 'tarihli') return { text: 'Tarihli', className: 'bg-sky-50 text-sky-700' };
  if (kind === 'durumlu') return { text: 'Filtreli', className: 'bg-indigo-50 text-indigo-700' };
  return { text: 'Anlık', className: 'bg-emerald-50 text-emerald-700' };
}

function ReportCard({
  report,
  isFavorite,
  onToggleFavorite,
}: {
  report: ReportHubItem;
  isFavorite: boolean;
  onToggleFavorite: (slug: string) => void;
}) {
  const badge = kindLabel(report.kind);
  return (
    <div
      className={`group relative rounded-lg border border-slate-200 border-l-4 ${groupAccentClass(report.group)} bg-white transition hover:border-slate-300 hover:shadow-sm`}
    >
      <Link href={`/reports/${report.slug}`} className="block p-4 pr-11">
        <div className="mb-1 flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-semibold text-slate-900 group-hover:text-slate-700">{report.title}</h3>
          <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${badge.className}`}>{badge.text}</span>
        </div>
        <p className="text-sm leading-snug text-slate-500">{report.description}</p>
      </Link>
      <button
        type="button"
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          onToggleFavorite(report.slug);
        }}
        aria-label={isFavorite ? `${report.title} raporunu favorilerden çıkar` : `${report.title} raporunu favorilere ekle`}
        title={isFavorite ? 'Favorilerden çıkar' : 'Sık kullanılanlara ekle'}
        className={`absolute right-2 top-2 flex h-9 w-9 items-center justify-center rounded-md text-lg transition ${
          isFavorite ? 'text-amber-500 hover:bg-amber-50' : 'text-slate-300 hover:bg-slate-100 hover:text-amber-500'
        }`}
      >
        {isFavorite ? '★' : '☆'}
      </button>
    </div>
  );
}

export function ReportsHubClient({ groups }: { groups: ReportHubGroup[] }) {
  const [query, setQuery] = useState('');
  const [selectedGroup, setSelectedGroup] = useState<string>('Tümü');
  const favoriteSlugs = useSyncExternalStore(subscribeFavorites, readFavoritesSnapshot, getServerSnapshot);

  const allItems = useMemo(() => groups.flatMap((g) => g.items), [groups]);
  const favoriteSet = useMemo(() => new Set(favoriteSlugs), [favoriteSlugs]);

  const normalizedQuery = query.trim().toLocaleLowerCase('tr-TR');

  const matchesQuery = (item: ReportHubItem) => {
    if (!normalizedQuery) return true;
    return (
      item.title.toLocaleLowerCase('tr-TR').includes(normalizedQuery) ||
      item.description.toLocaleLowerCase('tr-TR').includes(normalizedQuery) ||
      item.group.toLocaleLowerCase('tr-TR').includes(normalizedQuery)
    );
  };

  const favoriteItems = useMemo(
    () => allItems.filter((item) => favoriteSet.has(item.slug) && matchesQuery(item)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [allItems, favoriteSet, normalizedQuery]
  );

  const filteredGroups = useMemo(() => {
    return groups
      .filter((g) => selectedGroup === 'Tümü' || g.group === selectedGroup)
      .map((g) => ({
        group: g.group,
        items: g.items.filter(matchesQuery),
      }))
      .filter((g) => g.items.length > 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [groups, selectedGroup, normalizedQuery]);

  return (
    <div>
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Rapor Merkezi</h1>
          <p className="text-sm text-slate-500">
            Tüm anlık ve tarihli raporlar tek yerde — sık baktıklarınızı yıldızla en üste sabitleyebilirsiniz.
          </p>
        </div>
        <div className="relative w-full sm:w-72">
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Rapor ara (örn. mikser, doğum, kâr)..."
            className="min-h-[44px] w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-base text-slate-900 placeholder:text-slate-400 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:py-1.5 sm:text-sm"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery('')}
              aria-label="Aramayı temizle"
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded px-1.5 py-0.5 text-xs text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            >
              ✕
            </button>
          )}
        </div>
      </div>

      {/* Kategori filtre çipleri */}
      <div className="mb-6 flex gap-2 overflow-x-auto pb-1 sm:flex-wrap sm:overflow-visible">
        <button
          type="button"
          onClick={() => setSelectedGroup('Tümü')}
          className={`shrink-0 rounded-full px-3 py-1.5 text-xs font-medium transition ${
            selectedGroup === 'Tümü'
              ? 'bg-[#0f2942] text-white'
              : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
          }`}
        >
          Tümü ({allItems.length})
        </button>
        {groups.map((g) => (
          <button
            key={g.group}
            type="button"
            onClick={() => setSelectedGroup(g.group)}
            className={`shrink-0 rounded-full px-3 py-1.5 text-xs font-medium transition ${
              selectedGroup === g.group
                ? 'bg-[#0f2942] text-white'
                : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
            }`}
          >
            {g.group} ({g.items.length})
          </button>
        ))}
      </div>

      {/* Sık Kullanılanlar */}
      {selectedGroup === 'Tümü' && favoriteItems.length > 0 && (
        <div className="mb-8 rounded-xl border border-amber-200 bg-amber-50/40 p-4">
          <h2 className="mb-3 flex items-center gap-1.5 text-sm font-semibold uppercase tracking-wide text-amber-800">
            <span>★</span> Sık Kullandıklarım
          </h2>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {favoriteItems.map((report) => (
              <ReportCard
                key={report.slug}
                report={report}
                isFavorite={true}
                onToggleFavorite={toggleFavoriteSlug}
              />
            ))}
          </div>
        </div>
      )}

      {/* Gruplanmış tüm raporlar */}
      {filteredGroups.length === 0 ? (
        <p className="rounded-lg border border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-500">
          &quot;{query}&quot; aramasıyla eşleşen rapor bulunamadı.
        </p>
      ) : (
        <div className="space-y-8">
          {filteredGroups.map((group) => (
            <div key={group.group}>
              <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500">{group.group}</h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {group.items.map((report) => (
                  <ReportCard
                    key={report.slug}
                    report={report}
                    isFavorite={favoriteSet.has(report.slug)}
                    onToggleFavorite={toggleFavoriteSlug}
                  />
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
