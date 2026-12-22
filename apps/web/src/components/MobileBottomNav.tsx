'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';

interface QuickAction {
  href: string;
  label: string;
  sublabel: string;
  accent?: boolean;
}

const PRIMARY_ACTIONS: QuickAction[] = [
  { href: '/animals/new', label: 'Doğum / Yeni Hayvan', sublabel: 'Buzağı veya yeni giriş', accent: true },
  { href: '/health-events/new', label: 'Sağlık Uygulaması', sublabel: 'Tekil tedavi / aşı kaydı' },
  { href: '/health-events/bulk', label: 'Toplu Sağlık', sublabel: 'Birden fazla hayvana' },
  { href: '/feed-purchases/new', label: 'Yem Alımı', sublabel: 'Yeni yem stok girişi' },
  { href: '/pen-rations', label: 'Rasyon Değişimi', sublabel: 'Padok rasyonlarını düzenle' },
  { href: '/weight-records/new', label: 'Tartım Kaydı', sublabel: 'Canlı ağırlık girişi' },
];

const SECONDARY_ACTIONS: { href: string; label: string }[] = [
  { href: '/breeding-events/new', label: 'Tohumlama' },
  { href: '/pregnancy-checks/bulk', label: 'Toplu Gebelik Kontrolü' },
  { href: '/pen-assignments/bulk', label: 'Toplu Padok Değişimi' },
];

export function MobileBottomNav() {
  const pathname = usePathname();
  const [openedOnPath, setOpenedOnPath] = useState<string | null>(null);
  const sheetOpen = openedOnPath === pathname;

  useEffect(() => {
    if (!sheetOpen) return;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = '';
    };
  }, [sheetOpen]);

  function closeSheet() {
    setOpenedOnPath(null);
  }

  function toggleSheet() {
    setOpenedOnPath((prev) => (prev === pathname ? null : pathname));
  }

  function openDrawerMenu() {
    closeSheet();
    window.dispatchEvent(new CustomEvent('isletme:open-mobile-menu'));
  }

  const isHome = pathname === '/';
  const isAnimals = pathname === '/animals' || pathname.startsWith('/animals/');
  const isReports = pathname === '/reports' || pathname.startsWith('/reports/');

  return (
    <>
      {sheetOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/45 lg:hidden print:hidden"
          onClick={closeSheet}
          aria-hidden
        />
      )}

      {/* Alttan açılan hızlı işlem çekmecesi (+ Ekle) */}
      <div
        className={`fixed inset-x-0 bottom-0 z-50 rounded-t-2xl border-t border-slate-200 bg-white px-4 pt-3 pb-[calc(1rem+env(safe-area-inset-bottom))] shadow-2xl transition-transform duration-200 ease-out lg:hidden print:hidden ${
          sheetOpen ? 'translate-y-0' : 'pointer-events-none translate-y-full'
        }`}
        aria-hidden={!sheetOpen}
      >
        <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-slate-300" />
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-900">Hızlı Kayıt</h2>
          <button
            type="button"
            onClick={closeSheet}
            className="rounded px-2 py-1 text-xs font-medium text-slate-500 hover:bg-slate-100"
          >
            Kapat
          </button>
        </div>

        <div className="grid grid-cols-2 gap-2.5">
          {PRIMARY_ACTIONS.map((action) => (
            <Link
              key={action.href}
              href={action.href}
              onClick={closeSheet}
              className={`flex min-h-[60px] flex-col justify-center rounded-xl border px-3 py-2.5 transition-colors ${
                action.accent
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-950 active:bg-emerald-100'
                  : 'border-slate-200 bg-slate-50 text-slate-900 active:bg-slate-100'
              }`}
            >
              <span className="text-sm font-semibold leading-tight">{action.label}</span>
              <span className="mt-0.5 text-[11px] text-slate-500">{action.sublabel}</span>
            </Link>
          ))}
        </div>

        <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-3">
          {SECONDARY_ACTIONS.map((action) => (
            <Link
              key={action.href}
              href={action.href}
              onClick={closeSheet}
              className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 active:bg-slate-100"
            >
              + {action.label}
            </Link>
          ))}
        </div>
      </div>

      {/* Sabit alt gezinme çubuğu */}
      <nav
        aria-label="Mobil alt menü"
        className="fixed inset-x-0 bottom-0 z-30 border-t border-[#dce4ef] bg-white/95 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden print:hidden"
      >
        <div className="grid h-16 grid-cols-5 items-center">
          <Link
            href="/"
            className={`flex flex-col items-center justify-center gap-0.5 py-1 text-[11px] font-medium ${
              isHome ? 'text-emerald-600' : 'text-slate-500'
            }`}
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={isHome ? '2.2' : '1.8'} strokeLinecap="round" strokeLinejoin="round" className="h-5 w-5">
              <path d="M3 10.5 12 3l9 7.5" />
              <path d="M5 9.5V20h14V9.5" />
            </svg>
            <span>Ana Sayfa</span>
          </Link>

          <Link
            href="/animals"
            className={`flex flex-col items-center justify-center gap-0.5 py-1 text-[11px] font-medium ${
              isAnimals ? 'text-emerald-600' : 'text-slate-500'
            }`}
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={isAnimals ? '2.2' : '1.8'} strokeLinecap="round" strokeLinejoin="round" className="h-5 w-5">
              <path d="M4 6h16M4 12h16M4 18h10" />
            </svg>
            <span>Hayvanlar</span>
          </Link>

          <button
            type="button"
            onClick={toggleSheet}
            aria-label="Hızlı kayıt ekle"
            aria-expanded={sheetOpen}
            className="flex flex-col items-center justify-center"
          >
            <span className="flex h-11 w-11 items-center justify-center rounded-full bg-emerald-600 text-white shadow-md shadow-emerald-900/20 active:scale-95 active:bg-emerald-700">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" className={`h-6 w-6 transition-transform ${sheetOpen ? 'rotate-45' : ''}`}>
                <path d="M12 5v14M5 12h14" />
              </svg>
            </span>
          </button>

          <Link
            href="/reports"
            className={`flex flex-col items-center justify-center gap-0.5 py-1 text-[11px] font-medium ${
              isReports ? 'text-emerald-600' : 'text-slate-500'
            }`}
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={isReports ? '2.2' : '1.8'} strokeLinecap="round" strokeLinejoin="round" className="h-5 w-5">
              <path d="M3 3v18h18" />
              <path d="M7 15l4-4 3 3 5-6" />
            </svg>
            <span>Raporlar</span>
          </Link>

          <button
            type="button"
            onClick={openDrawerMenu}
            className="flex flex-col items-center justify-center gap-0.5 py-1 text-[11px] font-medium text-slate-500 active:text-emerald-600"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" className="h-5 w-5">
              <path d="M4 7h16M4 12h16M4 17h16" />
            </svg>
            <span>Menü</span>
          </button>
        </div>
      </nav>
    </>
  );
}
