'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import { groupedMainResources, groupedLookupResources, quickAccessResources } from '@/lib/resources';
import { logoutAction } from '@/lib/auth';
import { QuickAnimalSearch } from '@/components/QuickAnimalSearch';

export interface SidebarUser {
  username: string;
  fullName: string | null;
  role: 'YONETICI' | 'CALISAN';
}

function UserBadge({ user, onNavigate }: { user: SidebarUser; onNavigate?: () => void }) {
  return (
    <div className="mb-4 flex items-center justify-between gap-2 rounded-lg border border-[#24456b] bg-[#163656] px-3 py-2">
      <div className="min-w-0">
        <div className="truncate text-sm font-medium text-white">{user.fullName || user.username}</div>
        {user.role === 'YONETICI' && <div className="text-xs text-emerald-300">Yönetici</div>}
      </div>
      <div className="flex shrink-0 items-center gap-2">
        <Link
          href="/profile"
          onClick={onNavigate}
          className="text-xs font-medium text-slate-300 hover:text-white hover:underline"
        >
          Şifremi Değiştir
        </Link>
        <form action={logoutAction}>
          <button type="submit" className="text-xs font-medium text-slate-300 hover:text-white hover:underline">
            Çıkış
          </button>
        </form>
      </div>
    </div>
  );
}

function normalize(value: string): string {
  return value.toLocaleLowerCase('tr-TR');
}

function NavLink({ href, label, isActive, onNavigate, indent }: { href: string; label: string; isActive: boolean; onNavigate?: () => void; indent?: boolean }) {
  return (
    <Link
      href={href}
      onClick={onNavigate}
      className={`flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm transition-colors ${indent ? 'pl-4 text-[13px]' : ''} ${
        isActive ? 'bg-[#1e3a5f] font-semibold text-white' : 'font-medium text-slate-200 hover:bg-[#173554] hover:text-white'
      }`}
    >
      {isActive && <span className="h-4 w-0.5 shrink-0 rounded-full bg-emerald-400" />}
      <span className="truncate">{label}</span>
    </Link>
  );
}

function isPathActive(pathname: string, href: string): boolean {
  if (href === '/') return pathname === '/';
  return pathname === href || pathname.startsWith(`${href}/`);
}

function NavLinks({ onNavigate, role }: { onNavigate?: () => void; role: SidebarUser['role'] }) {
  const pathname = usePathname();
  const [query, setQuery] = useState('');
  const [lookupsOpen, setLookupsOpen] = useState(false);

  const quickAccess = quickAccessResources();
  const mainGroups = groupedMainResources();
  const lookupGroups = groupedLookupResources();

  const q = normalize(query.trim());
  const matches = (label: string) => q === '' || normalize(label).includes(q);

  const filteredQuickAccess = quickAccess.filter((item) => matches(item.label));
  const filteredMainGroups = mainGroups
    .map((g) => ({ group: g.group, items: g.items.filter((item) => matches(item.title)) }))
    .filter((g) => g.items.length > 0);
  const filteredLookupGroups = lookupGroups
    .map((g) => ({ group: g.group, items: g.items.filter((item) => matches(item.title)) }))
    .filter((g) => g.items.length > 0);

  // Arama bir tanım tablosuyla eşleşiyorsa, akordeon kapalıyken sonucun
  // görünmez kalmaması için otomatik açılır.
  const shouldShowLookups = lookupsOpen || (q !== '' && filteredLookupGroups.length > 0);

  return (
    <div className="space-y-5">
      <input
        type="text"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Menüde ara..."
        className="w-full rounded-lg border border-[#24456b] bg-[#163656] px-2.5 py-1.5 text-sm text-white placeholder:text-slate-400 focus:border-emerald-400 focus:outline-none"
      />

      {filteredQuickAccess.length > 0 && (
        <div className="border-b border-[#1e3a5f] pb-5">
          <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-400">Hızlı Erişim</div>
          <ul className="space-y-0.5">
            {filteredQuickAccess.map((item) => (
              <li key={item.href}>
                <NavLink href={item.href} label={item.label} isActive={isPathActive(pathname, item.href)} onNavigate={onNavigate} />
              </li>
            ))}
          </ul>
        </div>
      )}

      {matches('Kullanıcılar Büyüme Değerleme Çıpaları Yönetim') && (role === 'YONETICI' || matches('Büyüme Değerleme Çıpaları')) && (
        <div className="border-b border-[#1e3a5f] pb-5">
          <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-400">Yönetim</div>
          <ul className="space-y-0.5">
            {role === 'YONETICI' && matches('Kullanıcılar') && (
              <li>
                <NavLink href="/users" label="Kullanıcılar" isActive={isPathActive(pathname, '/users')} onNavigate={onNavigate} />
              </li>
            )}
            {matches('Büyüme Değerleme Çıpaları') && (
              <li>
                <NavLink
                  href="/growth-valuation-checkpoints"
                  label="Büyüme Değerleme Çıpaları"
                  isActive={isPathActive(pathname, '/growth-valuation-checkpoints')}
                  onNavigate={onNavigate}
                />
              </li>
            )}
          </ul>
        </div>
      )}

      {filteredMainGroups.length > 0 && (
        <div className="border-b border-[#1e3a5f] pb-5">
          <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-400">Ana Kayıtlar</div>
          <ul className="space-y-3">
            {filteredMainGroups.map((group) => (
              <li key={group.group}>
                <div className="mb-1 text-[11px] font-medium text-slate-400">{group.group}</div>
                <ul className="space-y-0.5">
                  {group.items.map((resource) => (
                    <li key={resource.slug}>
                      <NavLink
                        href={`/${resource.slug}`}
                        label={resource.title}
                        isActive={isPathActive(pathname, `/${resource.slug}`)}
                        onNavigate={onNavigate}
                      />
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </div>
      )}

      {filteredLookupGroups.length > 0 && (
        <div>
          <button
            type="button"
            onClick={() => setLookupsOpen((v) => !v)}
            className="mb-1.5 flex w-full items-center justify-between text-xs font-semibold uppercase tracking-wide text-slate-400 hover:text-slate-200"
          >
            <span>Tanımlar</span>
            <span className={`transition-transform ${shouldShowLookups ? 'rotate-180' : ''}`}>▾</span>
          </button>
          {shouldShowLookups && (
            <ul className="space-y-3">
              {filteredLookupGroups.map((group) => (
                <li key={group.group}>
                  <div className="mb-1 text-[11px] font-medium text-slate-400">{group.group}</div>
                  <ul className="space-y-0.5">
                    {group.items.map((resource) => (
                      <li key={resource.slug}>
                        <NavLink
                          href={`/${resource.slug}`}
                          label={resource.title}
                          isActive={isPathActive(pathname, `/${resource.slug}`)}
                          onNavigate={onNavigate}
                          indent
                        />
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {q !== '' && filteredQuickAccess.length === 0 && filteredMainGroups.length === 0 && filteredLookupGroups.length === 0 && (
        <p className="px-2 text-sm text-slate-400">Sonuç bulunamadı.</p>
      )}
    </div>
  );
}

export function Sidebar({ user }: { user: SidebarUser }) {
  const pathname = usePathname();
  const [openedOnPath, setOpenedOnPath] = useState<string | null>(null);
  const [searchOpen, setSearchOpen] = useState(false);
  const open = openedOnPath === pathname;

  useEffect(() => {
    function onOpenMenu() {
      setOpenedOnPath(pathname);
    }
    window.addEventListener('isletme:open-mobile-menu', onOpenMenu);
    return () => window.removeEventListener('isletme:open-mobile-menu', onOpenMenu);
  }, [pathname]);

  useEffect(() => {
    if (!open) return;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = '';
    };
  }, [open]);

  return (
    <>
      {/* Mobil üst çubuk */}
      <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center justify-between gap-2 border-b border-[#1e3a5f] bg-[#0f2942] px-4 text-white lg:hidden print:hidden">
        <div className="flex min-w-0 items-center gap-2.5">
          <button
            type="button"
            onClick={() => setOpenedOnPath(pathname)}
            aria-label="Menüyü aç"
            aria-expanded={open}
            className="-ml-1.5 flex h-10 w-10 items-center justify-center rounded-lg text-slate-200 hover:bg-[#1e3a5f]"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" className="h-5 w-5">
              <path d="M4 6h16M4 12h16M4 18h16" />
            </svg>
          </button>
          <Link href="/" className="truncate text-base font-semibold text-white">
            İşletme Yönetim
          </Link>
        </div>
        <button
          type="button"
          onClick={() => setSearchOpen(true)}
          aria-label="Hızlı küpe ara"
          className="flex h-10 items-center gap-1.5 rounded-lg border border-emerald-300/60 bg-emerald-100 px-3 text-sm font-medium text-emerald-950 active:bg-emerald-200"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4 text-emerald-700">
            <circle cx="11" cy="11" r="8" />
            <path d="m21 21-4.3-4.3" />
          </svg>
          <span>Küpe Ara</span>
        </button>
      </header>

      {/* Mobil karartma katmanı */}
      {open && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/40 lg:hidden print:hidden"
          onClick={() => setOpenedOnPath(null)}
          aria-hidden
        />
      )}

      {/* Mobil çekmece menü */}
      <nav
        className={`fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] transform overflow-y-auto border-r border-[#1e3a5f] bg-[#0f2942] p-4 text-slate-200 transition-transform duration-200 ease-in-out lg:hidden print:hidden ${
          open ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="mb-6 flex items-center justify-between">
          <Link href="/" onClick={() => setOpenedOnPath(null)} className="text-lg font-semibold text-white">
            İşletme Yönetim
          </Link>
          <button
            type="button"
            onClick={() => setOpenedOnPath(null)}
            aria-label="Menüyü kapat"
            className="flex h-8 w-8 items-center justify-center rounded text-slate-300 hover:bg-[#1e3a5f] hover:text-white"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" className="h-5 w-5">
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </div>
        <UserBadge user={user} onNavigate={() => setOpenedOnPath(null)} />
        <NavLinks onNavigate={() => setOpenedOnPath(null)} role={user.role} />
      </nav>

      {/* Masaüstü sabit kenar çubuğu */}
      <nav className="hidden w-64 shrink-0 border-r border-[#1e3a5f] bg-[#0f2942] p-4 text-slate-200 lg:block print:hidden">
        <div className="mb-4 flex items-center justify-between gap-2">
          <Link href="/" className="text-lg font-semibold text-white">
            İşletme Yönetim
          </Link>
        </div>
        <button
          type="button"
          onClick={() => setSearchOpen(true)}
          className="mb-4 flex w-full items-center gap-2 rounded-lg border border-[#24456b] bg-[#163656] px-2.5 py-1.5 text-sm text-slate-300 transition-colors hover:border-emerald-400/70 hover:bg-[#1b4168] hover:text-white"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4 shrink-0 text-emerald-400">
            <circle cx="11" cy="11" r="8" />
            <path d="m21 21-4.3-4.3" />
          </svg>
          <span>Hızlı küpe ara...</span>
        </button>
        <UserBadge user={user} />
        <NavLinks role={user.role} />
      </nav>

      <QuickAnimalSearch open={searchOpen} onClose={() => setSearchOpen(false)} />
    </>
  );
}
