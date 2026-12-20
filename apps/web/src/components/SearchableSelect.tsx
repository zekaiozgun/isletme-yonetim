'use client';

import { useEffect, useMemo, useRef, useState } from 'react';

export interface SearchableOption {
  value: string;
  label: string;
}

interface SearchableSelectProps {
  id?: string;
  name?: string;
  options: SearchableOption[];
  value?: string;
  defaultValue?: string;
  onChange?: (value: string) => void;
  required?: boolean;
  disabled?: boolean;
  placeholder?: string;
  searchPlaceholder?: string;
  allowEmpty?: boolean;
  emptyLabel?: string;
}

export function SearchableSelect({
  id,
  name,
  options,
  value,
  defaultValue = '',
  onChange,
  required = false,
  disabled = false,
  placeholder = 'Seçiniz...',
  searchPlaceholder = 'Küpe son 4 hane veya isim ara...',
  allowEmpty = false,
  emptyLabel = 'Seçimi temizle',
}: SearchableSelectProps) {
  const isControlled = value !== undefined;
  const [internalValue, setInternalValue] = useState(defaultValue);
  const currentValue = isControlled ? value : internalValue;

  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const containerRef = useRef<HTMLDivElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);

  const selectedOption = useMemo(
    () => options.find((opt) => opt.value === currentValue) ?? null,
    [options, currentValue]
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLocaleLowerCase('tr-TR');
    if (!q) return options.slice(0, 60);

    const scored: { score: number; opt: SearchableOption }[] = [];
    for (const opt of options) {
      const labelLower = opt.label.toLocaleLowerCase('tr-TR');
      const tagPart = labelLower.split(' - ')[0] ?? labelLower;
      if (tagPart === q) {
        scored.push({ score: 100, opt });
      } else if (tagPart.endsWith(q)) {
        scored.push({ score: 90, opt });
      } else if (tagPart.includes(q)) {
        scored.push({ score: 75, opt });
      } else if (labelLower.includes(q)) {
        scored.push({ score: 60, opt });
      }
    }
    scored.sort((a, b) => b.score - a.score || a.opt.label.localeCompare(b.opt.label, 'tr-TR'));
    return scored.slice(0, 60).map((s) => s.opt);
  }, [options, query]);

  useEffect(() => {
    if (!open) return;
    const timer = setTimeout(() => searchInputRef.current?.focus(), 40);
    function onPointerDown(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
        setQuery('');
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setOpen(false);
        setQuery('');
      }
    }
    document.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  function selectValue(next: string) {
    if (!isControlled) setInternalValue(next);
    onChange?.(next);
    setOpen(false);
    setQuery('');
  }

  return (
    <div ref={containerRef} className="relative">
      {name && (
        <input
          type="text"
          name={name}
          value={currentValue}
          required={required}
          disabled={disabled}
          readOnly
          tabIndex={-1}
          aria-hidden
          className="pointer-events-none absolute inset-x-0 bottom-0 h-0 opacity-0"
        />
      )}

      <button
        id={id}
        type="button"
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex min-h-[44px] w-full items-center justify-between gap-2 rounded border border-slate-300 bg-white px-3 py-2 text-left text-base text-slate-900 focus:border-slate-500 focus:outline-none disabled:bg-slate-100 disabled:text-slate-500 sm:min-h-0 sm:py-1.5 sm:text-sm"
      >
        <span className={`truncate ${selectedOption ? 'text-slate-900' : 'text-slate-400'}`}>
          {selectedOption ? selectedOption.label : placeholder}
        </span>
        <svg
          viewBox="0 0 20 20"
          fill="currentColor"
          className={`h-4 w-4 shrink-0 text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`}
        >
          <path
            fillRule="evenodd"
            d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
            clipRule="evenodd"
          />
        </svg>
      </button>

      {open && !disabled && (
        <div className="absolute left-0 right-0 z-30 mt-1 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-lg">
          <div className="border-b border-slate-200 p-2">
            <input
              ref={searchInputRef}
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={searchPlaceholder}
              className="min-h-[40px] w-full rounded border border-slate-300 px-2.5 py-1.5 text-base text-slate-900 placeholder:text-slate-400 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:text-sm"
            />
          </div>
          <ul className="max-h-60 overflow-y-auto py-1">
            {allowEmpty && currentValue !== '' && (
              <li>
                <button
                  type="button"
                  onClick={() => selectValue('')}
                  className="w-full px-3 py-2 text-left text-xs font-medium text-slate-500 hover:bg-slate-50"
                >
                  {emptyLabel}
                </button>
              </li>
            )}
            {filtered.length === 0 ? (
              <li className="px-3 py-3 text-center text-xs text-slate-400">Eşleşen kayıt yok.</li>
            ) : (
              filtered.map((opt) => {
                const isSelected = opt.value === currentValue;
                return (
                  <li key={opt.value}>
                    <button
                      type="button"
                      onClick={() => selectValue(opt.value)}
                      className={`flex min-h-[40px] w-full items-center justify-between px-3 py-2 text-left text-sm sm:min-h-0 sm:py-1.5 ${
                        isSelected ? 'bg-slate-100 font-semibold text-slate-900' : 'text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <span className="truncate">{opt.label}</span>
                      {isSelected && <span className="ml-2 text-xs text-slate-500">✓</span>}
                    </button>
                  </li>
                );
              })
            )}
          </ul>
        </div>
      )}
    </div>
  );
}
