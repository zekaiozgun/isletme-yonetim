import Image from 'next/image';
import Link from 'next/link';
import { HerdAssistantCard } from '@/components/HerdAssistantCard';
import { HomeQuickSearchButton } from '@/components/HomeQuickSearchButton';

interface QuickAction {
  href: string;
  label: string;
  tone?: 'primary' | 'soft' | 'neutral';
}

interface SectionCard {
  href: string;
  title: string;
  description: string;
  cardClass: string;
  subLinks?: { href: string; label: string }[];
}

const QUICK_ACTIONS: QuickAction[] = [
  { href: '/animals/new', label: '+ Doğum / Yeni Hayvan', tone: 'primary' },
  { href: '/health-events/new', label: '+ Sağlık', tone: 'soft' },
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
    cardClass: 'border-emerald-300 border-l-4 border-l-emerald-600 bg-emerald-50/80 hover:border-emerald-400',
  },
  {
    href: '/animals',
    title: 'Hayvanlar',
    description: 'Aktif sürü listesi, küpe arama ve hayvan profilleri.',
    cardClass: 'border-[#dce4ef] border-l-4 border-l-blue-700 bg-white hover:border-[#b9cce0]',
  },
  {
    href: '/reports',
    title: 'Rapor Merkezi',
    description: 'Favori raporlar, anlık arama, PDF ve Excel/CSV çıktıları.',
    cardClass: 'border-[#dce4ef] border-l-4 border-l-violet-700 bg-white hover:border-[#b9cce0]',
  },
  {
    href: '/breeding-events',
    title: 'Üreme ve Sağlık',
    description: 'Tohumlama, gebelik kontrolü, tedavi ve aşı kayıtları.',
    cardClass: 'border-[#dce4ef] border-l-4 border-l-rose-700 bg-white hover:border-[#b9cce0]',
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
    cardClass: 'border-[#dce4ef] border-l-4 border-l-teal-700 bg-white hover:border-[#b9cce0]',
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
    cardClass: 'border-[#dce4ef] border-l-4 border-l-amber-700 bg-white hover:border-[#b9cce0]',
    subLinks: [
      { href: '/sales', label: 'Satışlar' },
      { href: '/deaths', label: 'Ölümler' },
      { href: '/general-expenses', label: 'Genel Giderler' },
    ],
  },
];

/** Sade, anında açılan başlangıç ekranı (0 ağır rapor sorgusu).
 * Detaylı 7 raporluk günlük özet ekranı /dashboard adresinde tek tıkla açılır. */
export default function Home() {
  return (
    <div className="space-y-6">
      {/* Üst karşılama bandı + etçi damızlık boğa görseli */}
      <section className="relative overflow-hidden rounded-2xl border border-[#cbd9ea] bg-[#eaf1f8] p-5 sm:min-h-[168px] sm:p-6">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-1 right-1 w-full select-none sm:inset-y-1.5 sm:right-3 sm:w-1/2 lg:w-[44%]"
        >
          <Image
            src="/hero-bull.webp"
            alt=""
            fill
            priority
            unoptimized
            className="object-contain object-right opacity-30 mix-blend-multiply sm:opacity-95"
          />
          <div className="absolute inset-0 bg-gradient-to-r from-[#eaf1f8] via-[#eaf1f8]/55 to-transparent sm:via-[#eaf1f8]/25" />
        </div>

        <div className="relative z-10 max-w-2xl space-y-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">İşletme Yönetim</h1>
            <p className="mt-1 text-sm text-slate-600">Sürü takibi, hızlı saha kayıtları ve raporlar.</p>
          </div>
          <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center">
            <HomeQuickSearchButton />
            <HerdAssistantCard />
          </div>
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
                action.tone === 'primary'
                  ? 'border-emerald-600 bg-emerald-600 text-white hover:bg-emerald-700 active:bg-emerald-700'
                  : action.tone === 'soft'
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-900 hover:bg-emerald-100 active:bg-emerald-100'
                    : 'border-[#dce4ef] bg-white text-slate-800 hover:border-[#b9cce0] hover:bg-slate-50 active:bg-slate-100'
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
              className={`flex flex-col justify-between rounded-xl border p-4 shadow-2xs transition-colors ${card.cardClass}`}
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
                      className="rounded-lg bg-slate-100/90 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-200"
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
