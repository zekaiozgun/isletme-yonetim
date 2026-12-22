import Image from 'next/image';
import Link from 'next/link';
import { HomeQuickSearchButton } from '@/components/HomeQuickSearchButton';

interface QuickAction {
  href: string;
  label: string;
  accent?: boolean;
}

interface SectionCard {
  href: string;
  title: string;
  description: string;
  focal?: boolean;
  subLinks?: { href: string; label: string }[];
}

const QUICK_ACTIONS: QuickAction[] = [
  { href: '/animals/new', label: '+ Doğum / Yeni Hayvan', accent: true },
  { href: '/health-events/new', label: '+ Sağlık' },
  { href: '/weight-records/new', label: '+ Tartım' },
  { href: '/breeding-events/new', label: '+ Tohumlama' },
  { href: '/pen-assignments/new', label: '+ Padok' },
  { href: '/feed-purchases/new', label: '+ Yem Alımı' },
];

const SECTION_CARDS: SectionCard[] = [
  {
    href: '/dashboard',
    title: 'Günlük Özet',
    description: 'Bugün dikkat gerekenler, padok doluluk ve sürü durumu.',
    focal: true,
  },
  {
    href: '/animals',
    title: 'Hayvanlar',
    description: 'Aktif sürü listesi, küpe arama ve hayvan profilleri.',
  },
  {
    href: '/reports',
    title: 'Rapor Merkezi',
    description: 'Favori raporlar, anlık arama, PDF ve Excel/CSV çıktıları.',
  },
  {
    href: '/breeding-events',
    title: 'Üreme ve Sağlık',
    description: 'Tohumlama, gebelik kontrolü, tedavi ve aşı kayıtları.',
    subLinks: [
      { href: '/breeding-events', label: 'Tohumlama' },
      { href: '/pregnancy-checks', label: 'Gebelik' },
      { href: '/health-events', label: 'Sağlık' },
    ],
  },
  {
    href: '/pen-rations',
    title: 'Padok ve Yem',
    description: 'Padok rasyonları, yem alımları ve padok yerleşimi.',
    subLinks: [
      { href: '/pen-rations', label: 'Rasyonlar' },
      { href: '/feed-purchases', label: 'Yem Alımı' },
      { href: '/pen-assignments', label: 'Padoklar' },
    ],
  },
  {
    href: '/sales',
    title: 'Satış, Ölüm ve Giderler',
    description: 'Sürüden çıkış kayıtları ve genel işletme giderleri.',
    subLinks: [
      { href: '/sales', label: 'Satışlar' },
      { href: '/deaths', label: 'Ölümler' },
      { href: '/expenses', label: 'Genel Giderler' },
    ],
  },
];

/** Sade, anında açılan başlangıç ekranı (0 ağır rapor sorgusu).
 * Detaylı 7 raporluk günlük özet ekranı /dashboard adresinde tek tıkla açılır. */
export default function Home() {
  return (
    <div className="space-y-6">
      {/* Üst karşılama bandı + etçi damızlık boğa görseli */}
      <section className="relative overflow-hidden rounded-2xl border border-slate-200 bg-slate-50 p-5 sm:p-6">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-0 right-0 w-full select-none sm:w-2/3 lg:w-1/2"
        >
          <Image
            src="/hero-bull.webp"
            alt=""
            fill
            priority
            unoptimized
            className="object-cover object-right opacity-25 sm:opacity-85"
          />
          <div className="absolute inset-0 bg-gradient-to-r from-slate-50 via-slate-50/90 to-transparent sm:via-slate-50/55" />
        </div>

        <div className="relative z-10 max-w-xl space-y-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">İşletme Yönetim</h1>
            <p className="mt-1 text-sm text-slate-600">Sürü takibi, hızlı saha kayıtları ve raporlar.</p>
          </div>
          <HomeQuickSearchButton />
        </div>
      </section>

      {/* Hızlı kayıt düğmeleri */}
      <section>
        <h2 className="mb-2.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Hızlı Kayıt</h2>
        <div className="flex flex-wrap gap-2">
          {QUICK_ACTIONS.map((action) => (
            <Link
              key={action.href}
              href={action.href}
              className={`inline-flex min-h-[40px] items-center rounded-xl border px-3.5 py-2 text-sm font-medium shadow-2xs transition-colors ${
                action.accent
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-950 hover:bg-emerald-100 active:bg-emerald-100'
                  : 'border-slate-200 bg-white text-slate-800 hover:bg-slate-50 active:bg-slate-100'
              }`}
            >
              {action.label}
            </Link>
          ))}
        </div>
      </section>

      {/* Ana yönlendirme kartları */}
      <section>
        <h2 className="mb-2.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Bölümler</h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {SECTION_CARDS.map((card) => (
            <div
              key={card.href}
              className={`flex flex-col justify-between rounded-xl border p-4 transition-colors ${
                card.focal
                  ? 'border-emerald-200 bg-emerald-50/50 hover:border-emerald-300'
                  : 'border-slate-200 bg-white hover:border-slate-300'
              }`}
            >
              <Link href={card.href} className="block">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-base font-semibold text-slate-900">{card.title}</h3>
                  <span className="text-sm text-slate-400" aria-hidden="true">
                    →
                  </span>
                </div>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">{card.description}</p>
              </Link>

              {card.subLinks && card.subLinks.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-1.5 border-t border-slate-100 pt-2.5">
                  {card.subLinks.map((sub) => (
                    <Link
                      key={sub.href}
                      href={sub.href}
                      className="rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-200"
                    >
                      {sub.label}
                    </Link>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
