'use client';

import Link from 'next/link';
import { FormEvent, ReactNode, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';

interface SuggestedLink {
  label: string;
  href: string;
}

interface Message {
  role: 'user' | 'assistant';
  text: string;
  links?: SuggestedLink[];
}

const EXAMPLE_PROMPTS = [
  'Genel sürü özeti nedir?',
  'Doğumu yaklaşan gebeler hangileri?',
  'Son 30 gün sağlık ve ilaç durumu',
  'Yem stokları kaç gün yeter?',
];

function renderInline(content: string) {
  const parts = content.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, pIdx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={pIdx} className="font-semibold text-slate-900">
          {part.slice(2, -2)}
        </strong>
      );
    }
    return <span key={pIdx}>{part}</span>;
  });
}

function parseTableCells(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  return trimmed.split('|').map((cell) => cell.trim());
}

function isTableSeparator(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes('|') || !trimmed.includes('-')) return false;
  return parseTableCells(trimmed).every((cell) => /^:?-{2,}:?$/.test(cell));
}

function renderFormattedText(text: string) {
  const lines = text.split('\n');
  const nodes: ReactNode[] = [];

  let i = 0;
  while (i < lines.length) {
    const line = lines[i].trim();

    // Markdown tablosu algila: baslik satiri + ayirici satir (|---|---|) + veri satirlari
    if (line.includes('|') && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const headers = parseTableCells(line);
      const bodyRows: string[][] = [];
      i += 2;
      while (i < lines.length) {
        const rowLine = lines[i].trim();
        if (!rowLine || !rowLine.includes('|')) break;
        const cells = parseTableCells(rowLine);
        while (cells.length < headers.length) cells.push('');
        bodyRows.push(cells.slice(0, headers.length));
        i += 1;
      }
      nodes.push(
        <div key={`tbl-${i}`} className="my-2 overflow-x-auto rounded-lg border border-[#cbd9ea] bg-white">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="bg-[#0f2942] text-white">
                {headers.map((h, hIdx) => (
                  <th
                    key={hIdx}
                    className="h-9 min-w-[100px] border border-[#1d3f61] px-2.5 py-2 align-middle font-semibold whitespace-nowrap"
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {bodyRows.map((row, rIdx) => (
                <tr
                  key={rIdx}
                  className="odd:bg-white even:bg-[#f6f9fc] transition-colors hover:bg-emerald-50/70"
                >
                  {row.map((cell, cIdx) => (
                    <td
                      key={cIdx}
                      className="h-9 min-w-[100px] border border-[#cbd9ea] px-2.5 py-2 align-middle text-slate-800"
                    >
                      {renderInline(cell || '—')}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    if (!line) {
      nodes.push(<div key={i} className="h-1" />);
      i += 1;
      continue;
    }

    if (line.startsWith('### ') || line.startsWith('## ')) {
      const headingText = line.replace(/^#{2,3}\s+/, '');
      nodes.push(
        <h3 key={i} className="pt-1 text-sm font-semibold text-[#0f2942]">
          {renderInline(headingText)}
        </h3>
      );
      i += 1;
      continue;
    }

    const isBullet = line.startsWith('- ') || line.startsWith('* ');
    const content = isBullet ? line.slice(2) : line;
    const rendered = renderInline(content);

    if (isBullet) {
      nodes.push(
        <div key={i} className="flex items-start gap-2 pl-1">
          <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-600" />
          <div className="min-w-0 flex-1">{rendered}</div>
        </div>
      );
    } else {
      nodes.push(
        <p key={i} className="break-words">
          {rendered}
        </p>
      );
    }
    i += 1;
  }

  return <div className="space-y-1.5 text-sm leading-relaxed text-slate-800">{nodes}</div>;
}

/**
 * Ana sayfa üst bandında yer alan, tıklandığında yan çekmece / mobil alt panel
 * olarak açılan salt okunur Sürü Asistanı bileşeni.
 * Sayfa içeriğini aşağı itmez; yalnızca kullanıcı soru sorduğunda /api/ai/ask çağrısı yapar.
 */
export function HerdAssistantCard() {
  const [open, setOpen] = useState(false);
  const [question, setQuestion] = useState('');
  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') setOpen(false);
    }
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  async function submitQuestion(text: string) {
    const clean = text.trim();
    if (!clean || loading) return;

    const history = messages.slice(-4).map((m) => ({ role: m.role, text: m.text }));
    setMessages((prev) => [...prev, { role: 'user', text: clean }]);
    setQuestion('');
    setError(null);
    setLoading(true);

    try {
      const res = await fetch('/api/ai/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: clean, history }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg =
          typeof data?.detail === 'string'
            ? data.detail
            : Array.isArray(data?.detail) && data.detail[0]?.msg
              ? String(data.detail[0].msg)
              : `Yanıt alınamadı (HTTP ${res.status}). Lütfen tekrar deneyin.`;
        setError(msg);
        return;
      }
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          text: typeof data?.answer === 'string' ? data.answer : 'Yanıt oluşturulamadı.',
          links: Array.isArray(data?.links) ? data.links : [],
        },
      ]);
    } catch {
      setError('Bağlantı kurulamadı. İnternet bağlantınızı kontrol edip tekrar deneyin.');
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void submitQuestion(question);
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-expanded={open}
        aria-haspopup="dialog"
        className="inline-flex min-h-[44px] shrink-0 items-center justify-center gap-2 rounded-xl bg-[#0f2942] px-4 py-2.5 text-sm font-medium text-white shadow-2xs transition-colors hover:bg-[#163a5c] active:bg-[#0b1f33] print:hidden"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="h-4 w-4 shrink-0 text-emerald-400"
        >
          <path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z" />
        </svg>
        <span>Sürü Asistanı</span>
        {messages.length > 0 && (
          <span
            className="h-2 w-2 rounded-full bg-emerald-400"
            title="Açık sohbet geçmişi var"
          />
        )}
      </button>

      {open &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            className="fixed inset-0 z-[100] flex items-end justify-end bg-slate-900/45 backdrop-blur-[1px] sm:items-stretch print:hidden"
            onClick={() => setOpen(false)}
            role="dialog"
            aria-modal="true"
            aria-label="Sürü Asistanı"
          >
            <div
              className="flex h-[92dvh] w-full flex-col overflow-hidden rounded-t-2xl border-t border-[#cbd9ea] bg-white shadow-2xl sm:h-full sm:max-w-2xl sm:rounded-none sm:rounded-l-2xl sm:border-t-0 sm:border-l"
              onClick={(e) => e.stopPropagation()}
            >
            {/* Üst başlık */}
            <div className="flex items-center justify-between gap-2 border-b border-[#e5ecf5] bg-[#f8fafd] px-4 py-3.5 sm:px-5">
              <div className="flex min-w-0 items-center gap-2.5">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#0f2942] text-emerald-400">
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    className="h-4 w-4"
                  >
                    <path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z" />
                  </svg>
                </span>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-sm font-semibold text-slate-900">Sürü Asistanı</h2>
                    <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-800 ring-1 ring-emerald-200/80">
                      Salt okunur · Kapalı veri
                    </span>
                  </div>
                  <p className="truncate text-xs text-slate-500">
                    İşletme kayıtlarından cevap, özet rapor ve akrabalık kontrolü
                  </p>
                </div>
              </div>

              <div className="flex shrink-0 items-center gap-1">
                {messages.length > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      setMessages([]);
                      setError(null);
                    }}
                    className="rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-500 hover:bg-slate-200/70 hover:text-slate-800"
                  >
                    Temizle
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label="Sürü Asistanını kapat"
                  className="flex h-8 w-8 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-200/70 hover:text-slate-900"
                >
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    className="h-4 w-4"
                  >
                    <path d="M18 6 6 18" />
                    <path d="m6 6 12 12" />
                  </svg>
                </button>
              </div>
            </div>

            {/* Orta sohbet alanı */}
            <div className="flex-1 overflow-y-auto bg-[#f8fafd] p-4 sm:p-5">
              {messages.length === 0 ? (
                <div className="space-y-3">
                  <p className="text-xs leading-relaxed text-slate-600">
                    Sürünüzdeki hayvanlar, doğumu yaklaşan gebeler, sağlık/ilaç kayıtları, yem stokları veya tohumlama öncesi 4 kuşak akrabalık kontrolü hakkında soru sorabilirsiniz.
                  </p>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {EXAMPLE_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        disabled={loading}
                        onClick={() => void submitQuestion(prompt)}
                        className="rounded-xl border border-[#dce4ef] bg-white px-3 py-2.5 text-left text-xs font-medium text-slate-700 shadow-2xs transition-colors hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-900 disabled:opacity-50"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="space-y-3">
                  {messages.map((msg, idx) => (
                    <div key={idx} className={msg.role === 'user' ? 'flex justify-end' : 'flex justify-start'}>
                      <div
                        className={
                          msg.role === 'user'
                            ? 'max-w-[85%] rounded-xl bg-[#0f2942] px-3.5 py-2 text-sm text-white'
                            : 'w-full rounded-xl border border-[#dce4ef] bg-white px-3.5 py-2.5 shadow-2xs'
                        }
                      >
                        {msg.role === 'user' ? (
                          <p className="break-words">{msg.text}</p>
                        ) : (
                          renderFormattedText(msg.text)
                        )}
                        {msg.links && msg.links.length > 0 && (
                          <div className="mt-2.5 flex flex-wrap gap-1.5 border-t border-slate-100 pt-2">
                            {msg.links.map((link) => (
                              <Link
                                key={link.href}
                                href={link.href}
                                onClick={() => setOpen(false)}
                                className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-800 ring-1 ring-emerald-200/80 transition-colors hover:bg-emerald-100"
                              >
                                <span>{link.label}</span>
                                <span aria-hidden="true">→</span>
                              </Link>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  ))}
                  {loading && (
                    <div className="flex items-center gap-2 text-xs text-slate-500">
                      <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-600" />
                      <span>Kayıtlar inceleniyor...</span>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Alt soru giriş alanı */}
            <div className="border-t border-[#e5ecf5] bg-white px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:px-5">
              {error && (
                <div className="mb-2.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                  {error}
                </div>
              )}
              <form onSubmit={handleSubmit} className="flex gap-2">
                <input
                  type="text"
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  disabled={loading}
                  placeholder="Örn: 1452 için hangi boğalar akraba değil?"
                  className="min-h-[42px] flex-1 rounded-xl border border-[#cbd9ea] bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-emerald-500 focus:outline-none disabled:bg-slate-50"
                />
                <button
                  type="submit"
                  disabled={loading || question.trim().length < 2}
                  className="min-h-[42px] shrink-0 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-emerald-700 disabled:opacity-50"
                >
                  {loading ? 'Soruluyor...' : 'Sor'}
                </button>
              </form>
            </div>
          </div>
        </div>,
          document.body
        )}
    </>
  );
}
