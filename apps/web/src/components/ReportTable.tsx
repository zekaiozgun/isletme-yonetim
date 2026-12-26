import Link from 'next/link';
import type { ApiRecord } from '@/lib/api';
import type { ReportConfig } from '@/lib/reports';
import { toFilenameSafe } from '@/lib/format';
import { TableSearch } from '@/components/TableSearch';
import { CsvExportButton } from '@/components/CsvExportButton';
import { PdfExportButton } from '@/components/PdfExportButton';

function formatCell(row: ApiRecord, column: ReportConfig['columns'][number]): string {
  const raw = row[column.key];
  if (column.format) return column.format(raw, row);
  if (raw === null || raw === undefined || raw === '') return '—';
  return String(raw);
}

// A4 baskıya uygun mizanpaj: tablo container'in tam genisligini kaplar
// (w-full), ama dar/varsayilan sutunlar "w-[1%]" hilesiyle sadece
// icerigi kadar yer kaplar (table-layout:auto'da width:1% pratikte
// "mumkun oldugunca kucul" anlamina gelir) - boyle bosta kalan TUM alan
// otomatik olarak "wide" (serbest metin, orn. Not) sutununa gider,
// hicbir JS/olcum gerekmeden. Wide sutun artik kesilmiyor, tasarsa
// birden fazla satira SARILIYOR (tam metin her zaman gorunur).
function widthClass(width: ReportConfig['columns'][number]['width']): string {
  if (width === 'narrow') return 'whitespace-nowrap px-1.5 py-1.5 w-[1%]';
  if (width === 'wide') return 'whitespace-normal break-words px-2 py-1.5 w-full';
  return 'whitespace-nowrap px-1.5 py-1.5 w-[1%]';
}

// Başlıklar - veri hücrelerinin aksine - tek satıra sığmıyorsa iki satıra
// SARILIR (nowrap yok) - böylece uzun bir etiket (örn. "Tohumlama Tarihi")
// altındaki kısa değerleri (örn. "29/04/2026") gereksiz yere
// genişletmez, sütun asıl içeriğe göre dar kalabilir.
function headerClass(width: ReportConfig['columns'][number]['width']): string {
  if (width === 'wide') return 'px-2 py-1.5 leading-tight w-full';
  return 'px-1.5 py-1.5 leading-tight w-[1%]';
}

// report.groupSummaryKey belirtilen sutunun degerine gore kayit sayisini
// gruplar (orn. statu bazinda kac buzagi) - arama kutusundan bagimsiz,
// her zaman TAM veri setinin toplamini gosterir.
function countsFor(rows: ApiRecord[], groupKey: string): [string, number][] {
  const counts = new Map<string, number>();
  for (const row of rows) {
    const raw = row[groupKey];
    const value = raw === null || raw === undefined || raw === '' ? '—' : String(raw);
    counts.set(value, (counts.get(value) ?? 0) + 1);
  }
  return Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
}

// report.sumSummaryKey belirtilen sayisal sutunun TUM satirlar uzerinden
// toplamini dondurur (gruplamiyor, tek bir sayidir).
function sumFor(rows: ApiRecord[], key: string): number {
  let total = 0;
  for (const row of rows) {
    const raw = row[key];
    const n = typeof raw === 'number' ? raw : Number(raw);
    if (Number.isFinite(n)) total += n;
  }
  return total;
}

function GroupSummary({
  rows,
  groupKey,
  sumKey,
}: {
  rows: ApiRecord[];
  groupKey?: string | { key: string; label: string }[];
  sumKey?: { key: string; label: string; format: (value: number) => string };
}) {
  // Tek sutun (string): eski davranis - tek satir, ayri bir etiket yok,
  // toplam sutunu (varsa) da ayni satira eklenir.
  if (typeof groupKey === 'string' || (groupKey === undefined && sumKey)) {
    const entries = groupKey ? countsFor(rows, groupKey) : [];
    return (
      <div className="mb-3 flex flex-wrap items-center gap-2 text-sm print:mb-2">
        <span className="rounded-full bg-[#0f2942] px-3 py-1 font-medium text-white">Toplam: {rows.length}</span>
        {entries.map(([value, count]) => (
          <span key={value} className="rounded-full bg-slate-100 px-3 py-1 text-slate-700">
            {value}: {count}
          </span>
        ))}
        {sumKey && (
          <span className="rounded-full bg-slate-100 px-3 py-1 text-slate-700">
            {sumKey.label}: {sumKey.format(sumFor(rows, sumKey.key))}
          </span>
        )}
      </div>
    );
  }
  // Birden fazla kirilim (+ opsiyonel toplam satiri): her biri kendi
  // etiketiyle ayri bir satirda, "Toplam" sadece ilk satirda gosterilir.
  const groupRows = groupKey ?? [];
  return (
    <div className="mb-3 flex flex-col gap-1.5 text-sm print:mb-2">
      {groupRows.map(({ key, label }, index) => (
        <div key={key} className="flex flex-wrap items-center gap-2">
          {index === 0 && (
            <span className="rounded-full bg-[#0f2942] px-3 py-1 font-medium text-white">Toplam: {rows.length}</span>
          )}
          <span className="w-20 shrink-0 text-xs font-medium uppercase tracking-wide text-slate-400">{label}</span>
          {countsFor(rows, key).map(([value, count]) => (
            <span key={value} className="rounded-full bg-slate-100 px-3 py-1 text-slate-700">
              {value}: {count}
            </span>
          ))}
        </div>
      ))}
      {sumKey && (
        <div className="flex flex-wrap items-center gap-2">
          {groupRows.length === 0 && (
            <span className="rounded-full bg-[#0f2942] px-3 py-1 font-medium text-white">Toplam: {rows.length}</span>
          )}
          <span className="w-20 shrink-0 text-xs font-medium uppercase tracking-wide text-slate-400">{sumKey.label}</span>
          <span className="rounded-full bg-slate-100 px-3 py-1 text-slate-700">{sumKey.format(sumFor(rows, sumKey.key))}</span>
        </div>
      )}
    </div>
  );
}

export function ReportTable({
  report,
  rows,
  serverQuery,
  period,
}: {
  report: ReportConfig;
  rows: ApiRecord[];
  /** Raporun kapsadığı dönem/tarih (bkz. lib/format.ts buildReportPeriod) -
   * PDF'te başlığın altında basılır ve indirilen dosya adına eklenir. */
  period?: { label: string; fileSuffix: string };
  /** report.serverSearch true ise mevcut arama sorgusu (bkz. TableSearch) -
   * verilirse, 0 satır dönse bile arama kutusu (sorguyu değiştirebilsin
   * diye) HER ZAMAN gösterilir; verilmezse (client-side arama) 0 satırda
   * eskisi gibi tek bir "kayıt yok" mesajıyla erken çıkılır. */
  serverQuery?: string;
}) {
  if (rows.length === 0 && serverQuery === undefined) {
    return <p className="text-sm text-slate-500">Bu raporda şu anda gösterilecek kayıt yok.</p>;
  }

  const csvHeaders = ['#', ...report.columns.map((c) => c.label)];
  const csvRows = rows.map((row, index) => [
    String(index + 1),
    ...report.columns.map((column) => formatCell(row, column)),
  ]);
  const pdfColumns = [{ label: '#', width: 'narrow' as const }, ...report.columns.map((c) => ({ label: c.label, width: c.width }))];
  const highlightedRows = rows
    .map((row, index) => (report.rowHighlight?.(row) ? index : -1))
    .filter((index) => index !== -1);
  // 'wide' (serbest metin/Not) sütunu yoksa tablo konteynerin tamamını
  // doldurmaya ZORLANMAZ - aksi halde tarayıcı, sıkışık (w-[1%]) sütunları
  // eşit oranda gereksiz yere geriyor ve değerler arasında çirkin boşluklar
  // oluşuyor. Bir "Not" benzeri sütun varsa o fazla alanı doğal olarak
  // yutar, tablo da w-full kalabilir.
  const hasWideColumn = report.columns.some((c) => c.width === 'wide');
  const baseFilename = period ? `${toFilenameSafe(report.title)} ${period.fileSuffix}` : toFilenameSafe(report.title);

  return (
    <>
      {(report.groupSummaryKey || report.sumSummaryKey) && (
        <GroupSummary rows={rows} groupKey={report.groupSummaryKey} sumKey={report.sumSummaryKey} />
      )}
      <TableSearch
        placeholder={`${report.title} içinde ara...`}
        serverQuery={serverQuery}
        actions={
          <>
            <PdfExportButton
              title={report.title}
              period={period?.label}
              description={report.description}
              columns={pdfColumns}
              rows={csvRows}
              highlightedRows={highlightedRows}
              filename={`${baseFilename}.pdf`}
            />
            <CsvExportButton headers={csvHeaders} rows={csvRows} filename={`${baseFilename}.csv`} />
          </>
        }
      >
        {rows.length === 0 ? (
          <p className="text-sm text-slate-500">Aramanızla eşleşen kayıt yok.</p>
        ) : (
          <>
            {/* Mobil kart görünümü (< 768px, baskıda gizli) */}
            <div className="space-y-2.5 md:hidden print:hidden">
              {rows.map((row, index) => {
                const highlighted = report.rowHighlight?.(row) ?? false;
                const cellValues = report.columns.map((column) => formatCell(row, column));
                const searchText = cellValues.join(' ').toLocaleLowerCase('tr-TR');
                const primaryValue = cellValues[0] ?? `#${index + 1}`;
                const animalId = typeof row.animal_id === 'string' ? row.animal_id : null;
                const detailItems = report.columns
                  .map((column, colIdx) => ({
                    key: column.key,
                    label: column.label,
                    value: cellValues[colIdx],
                    wide: column.width === 'wide',
                    extraClass: column.cellClassName?.(row),
                    colIdx,
                  }))
                  .filter((item) => item.colIdx !== 0 && item.value && item.value !== '—');

                return (
                  <div
                    key={String(row.animal_id ?? row.pen_id ?? row.breeding_event_id ?? index)}
                    data-search-card={searchText}
                    className={`rounded-xl border p-3.5 shadow-2xs ${
                      highlighted ? 'border-amber-300 bg-amber-50' : 'border-slate-200 bg-white'
                    }`}
                  >
                    <div className="mb-2 flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <span className="mr-1.5 text-xs text-slate-400">#{index + 1}</span>
                        <span className={`text-base font-semibold ${highlighted ? 'text-amber-950' : 'text-slate-900'}`}>
                          {primaryValue}
                        </span>
                      </div>
                      {animalId && (
                        <Link
                          href={`/animals/${animalId}/profile`}
                          className="shrink-0 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 active:bg-slate-100"
                        >
                          Profil →
                        </Link>
                      )}
                    </div>

                    {detailItems.length > 0 && (
                      <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-xs">
                        {detailItems.map((item) => (
                          <div key={item.key} className={item.wide ? 'col-span-2 min-w-0' : 'min-w-0'}>
                            <dt className="text-slate-400">{item.label}</dt>
                            <dd
                              className={`break-words font-medium ${
                                item.extraClass ?? (highlighted ? 'text-amber-950' : 'text-slate-700')
                              }`}
                            >
                              {item.value}
                            </dd>
                          </div>
                        ))}
                      </dl>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Masaüstü ve A4 baskı tablo görünümü */}
            <div className="hidden overflow-x-auto rounded border border-slate-200 md:block print:block print:overflow-visible print:rounded-none print:border-none">
              <table
                className={`${hasWideColumn ? 'w-full' : 'w-auto'} divide-y divide-slate-200 text-sm print:text-[10px]`}
              >
                <thead className="bg-slate-50 print:bg-transparent">
                  <tr className="divide-x divide-slate-200">
                    <th className="w-[1%] whitespace-nowrap px-1 py-1.5 text-left font-medium leading-tight text-slate-600">#</th>
                    {report.columns.map((column) => (
                      <th
                        key={column.key}
                        className={`text-left font-medium text-slate-600 ${headerClass(column.width)}`}
                      >
                        {column.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {rows.map((row, index) => {
                    const highlighted = report.rowHighlight?.(row) ?? false;
                    const cellValues = report.columns.map((column) => formatCell(row, column));
                    const searchText = cellValues.join(' ').toLocaleLowerCase('tr-TR');
                    const rowBg = highlighted ? 'bg-amber-50' : index % 2 === 1 ? 'bg-slate-50/70' : undefined;
                    return (
                      <tr
                        key={String(row.animal_id ?? row.pen_id ?? row.breeding_event_id ?? index)}
                        data-search={searchText}
                        className={`divide-x divide-slate-100 ${rowBg ?? ''}`}
                      >
                        <td
                          className={`w-[1%] whitespace-nowrap px-1 py-1.5 ${highlighted ? 'font-medium text-amber-900' : 'text-slate-500'}`}
                        >
                          {index + 1}
                        </td>
                        {report.columns.map((column, columnIndex) => {
                          const cellExtra = column.cellClassName?.(row);
                          const textClass = cellExtra ?? (highlighted ? 'font-medium text-amber-900' : 'text-slate-700');
                          return (
                            <td key={column.key} className={`${widthClass(column.width)} ${textClass}`}>
                              {cellValues[columnIndex]}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </TableSearch>
    </>
  );
}
