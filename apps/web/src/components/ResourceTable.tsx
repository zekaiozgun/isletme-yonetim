import Link from 'next/link';
import { apiGetSafe, type ApiRecord } from '@/lib/api';
import type { ColumnConfig, ResourceConfig } from '@/lib/resources';
import { formatDateDMY, toFilenameSafe } from '@/lib/format';
import { TableSearch } from '@/components/TableSearch';
import { CsvExportButton } from '@/components/CsvExportButton';

async function buildLookupMaps(columns: ColumnConfig[]): Promise<Map<string, Map<string, string>>> {
  const maps = new Map<string, Map<string, string>>();
  const uniqueSources = new Map<string, NonNullable<ColumnConfig['lookup']>>();
  for (const column of columns) {
    if (column.lookup && !uniqueSources.has(column.lookup.endpoint)) {
      uniqueSources.set(column.lookup.endpoint, column.lookup);
    }
  }

  await Promise.all(
    Array.from(uniqueSources.values()).map(async (source) => {
      const items = await apiGetSafe<ApiRecord[]>(source.endpoint, []);
      const map = new Map<string, string>();
      for (const item of items) {
        const value = source.value ? source.value(item) : String(item.id);
        map.set(value, source.label(item));
      }
      maps.set(source.endpoint, map);
    })
  );

  return maps;
}

function formatCell(row: ApiRecord, column: ColumnConfig, lookupMaps: Map<string, Map<string, string>>): string {
  const raw = row[column.key];

  if (column.format) return column.format(raw, row);

  if (raw === null || raw === undefined || raw === '') return '—';

  if (column.boolean) return raw ? 'Evet' : 'Hayır';

  if (column.date) return formatDateDMY(raw);

  if (column.lookup) {
    const map = lookupMaps.get(column.lookup.endpoint);
    const resolved = map?.get(String(raw));
    return resolved ?? `#${String(raw)}`;
  }

  return String(raw);
}

export async function ResourceTable({ resource, rows }: { resource: ResourceConfig; rows: ApiRecord[] }) {
  const lookupMaps = await buildLookupMaps(resource.columns);

  if (rows.length === 0) {
    return <p className="text-sm text-slate-500">Henüz kayıt yok.</p>;
  }

  const csvHeaders = ['#', ...resource.columns.map((c) => c.label)];
  const tableRows = rows.map((row, index) => ({
    row,
    index,
    cellValues: resource.columns.map((column) => formatCell(row, column, lookupMaps)),
  }));
  const csvRows = tableRows.map(({ index, cellValues }) => [String(index + 1), ...cellValues]);

  const statusColIndex = resource.columns.findIndex((c) => c.key === 'status_id');

  return (
    <TableSearch
      placeholder={`${resource.title} içinde ara...`}
      actions={<CsvExportButton headers={csvHeaders} rows={csvRows} filename={`${toFilenameSafe(resource.title)}.csv`} />}
    >
      {/* Mobil kart görünümü (< 768px): yatay kaydırmasız, tek bakışta okunabilir */}
      <div className="space-y-2.5 md:hidden">
        {tableRows.map(({ row, index, cellValues }) => {
          const searchText = cellValues.join(' ').toLocaleLowerCase('tr-TR');
          const primaryValue = cellValues[0] ?? `#${index + 1}`;
          const statusValue = statusColIndex >= 0 ? cellValues[statusColIndex] : null;
          const detailColumns = resource.columns
            .map((column, colIdx) => ({ label: column.label, value: cellValues[colIdx], colIdx }))
            .filter((item) => item.colIdx !== 0 && item.colIdx !== statusColIndex && item.value && item.value !== '—')
            .slice(0, 6);

          const statusTone =
            statusValue === 'Aktif'
              ? 'bg-emerald-100 text-emerald-800'
              : statusValue === 'Öldü'
                ? 'bg-red-100 text-red-800'
                : 'bg-amber-100 text-amber-800';

          return (
            <div
              key={String(row.id)}
              data-search-card={searchText}
              className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs"
            >
              <div className="mb-2 flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <span className="mr-1.5 text-xs text-slate-400">#{index + 1}</span>
                  <span className="text-base font-semibold text-slate-900">{primaryValue}</span>
                </div>
                {statusValue && statusValue !== '—' && (
                  <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs font-medium ${statusTone}`}>
                    {statusValue}
                  </span>
                )}
              </div>

              {detailColumns.length > 0 && (
                <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-xs">
                  {detailColumns.map((item) => (
                    <div key={item.colIdx} className="min-w-0">
                      <dt className="text-slate-400">{item.label}</dt>
                      <dd className="truncate font-medium text-slate-700">{item.value}</dd>
                    </div>
                  ))}
                </dl>
              )}

              <div className="mt-3 flex items-center gap-2 border-t border-slate-100 pt-2.5">
                {resource.slug === 'animals' && (
                  <Link
                    href={`/animals/${row.id}/profile`}
                    className="flex min-h-[38px] flex-1 items-center justify-center rounded-lg bg-slate-900 px-3 text-xs font-medium text-white active:bg-slate-700"
                  >
                    Profil
                  </Link>
                )}
                <Link
                  href={`/${resource.slug}/${row.id}`}
                  className="flex min-h-[38px] flex-1 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 px-3 text-xs font-medium text-slate-700 active:bg-slate-100"
                >
                  Düzenle
                </Link>
              </div>
            </div>
          );
        })}
      </div>

      {/* Masaüstü tablo görünümü (>= 768px) */}
      <div className="hidden overflow-x-auto rounded border border-slate-200 md:block">
        <table className="min-w-full divide-y divide-slate-200 text-sm">
          <thead className="bg-slate-50">
            <tr>
              <th className="w-[1%] px-[0.5ch] py-1.5 text-left font-medium text-slate-600">#</th>
              {resource.columns.map((column) => (
                <th key={column.key} className="w-[1%] whitespace-nowrap px-[0.5ch] py-1.5 text-left font-medium text-slate-600">
                  {column.label}
                </th>
              ))}
              {/* sticky: geniş tablolarda (çok sütunlu kaynaklar) yatay kaydırma
                  gerekse bile İşlemler her zaman sağ kenarda görünür kalır -
                  kullanıcı Profil/Düzenle'ye ulaşmak için kaydırmak zorunda
                  kalmasın diye (bkz. kullanıcı geri bildirimi). */}
              <th className="sticky right-0 w-[1%] whitespace-nowrap border-l border-slate-200 bg-slate-50 px-[0.5ch] py-1.5 text-left font-medium text-slate-600">
                İşlemler
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {tableRows.map(({ row, index, cellValues }) => {
              const searchText = cellValues.join(' ').toLocaleLowerCase('tr-TR');
              return (
                <tr key={String(row.id)} data-search={searchText}>
                  <td className="w-[1%] whitespace-nowrap px-[0.5ch] py-1.5 text-slate-500">{index + 1}</td>
                  {resource.columns.map((column, columnIndex) => (
                    <td key={column.key} className="w-[1%] whitespace-nowrap px-[0.5ch] py-1.5 text-slate-700">
                      {cellValues[columnIndex]}
                    </td>
                  ))}
                  <td className="sticky right-0 w-[1%] whitespace-nowrap border-l border-slate-200 bg-white px-[0.5ch] py-1.5">
                    <div className="flex items-center gap-2">
                      {resource.slug === 'animals' && (
                        <Link href={`/animals/${row.id}/profile`} className="text-sm text-slate-600 hover:text-slate-900 hover:underline">
                          Profil
                        </Link>
                      )}
                      <Link href={`/${resource.slug}/${row.id}`} className="text-sm text-slate-600 hover:text-slate-900 hover:underline">
                        Düzenle
                      </Link>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </TableSearch>
  );
}
