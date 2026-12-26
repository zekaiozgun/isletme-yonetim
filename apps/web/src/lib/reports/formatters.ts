import type { ApiRecord } from '../api';
import {
  formatDateDMY as formatDate,
  formatCurrencyTRY,
  formatUsdValue,
  formatNumberTR,
  formatAgeMixed,
  formatExitAgeMixed,
} from '../format';

export { formatDate, formatAgeMixed, formatExitAgeMixed };

export function formatDays(value: unknown): string {
  if (value === null || value === undefined) return '—';
  return `${String(value)} g`;
}

export function formatGenderShort(value: unknown): string {
  if (value === 'Dişi') return 'D';
  if (value === 'Erkek') return 'E';
  return '—';
}

export function formatPercent(value: unknown): string {
  if (value === null || value === undefined) return '—';
  return `%${String(value)}`;
}

export function formatPlain(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  return String(value);
}

export function formatKg(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  return `${formatNumberTR(value)} kg`;
}

const BREEDING_REASON_BADGES: Record<string, string> = {
  candidate_new: 'İlk Toh.',
  candidate_postpartum: 'Doğum Sonrası',
  open: 'Boş',
  postpartum_waiting: 'Post Partum',
};

/** Tohumlanacak Hayvanlar raporunda ayrı Sebep ve Uyarı sütunları yerine
 * bağlamı köşeli parantezlerle Not sütununun başında birleştirir:
 * örn. "[Boş] [⚠ Atık sonrası] 2. kızgınlıkta ST yapılacak". */
export function formatBreedingCandidateNote(value: unknown, row: ApiRecord): string {
  const parts: string[] = [];
  const reasonCode = typeof row.reason_code === 'string' ? row.reason_code : '';
  const reasonBadge =
    BREEDING_REASON_BADGES[reasonCode] ??
    (typeof row.reason === 'string' && row.reason ? row.reason : null);
  if (reasonBadge) {
    parts.push(`[${reasonBadge}]`);
  }
  const prevLoss =
    typeof row.previous_pregnancy_loss === 'string' && row.previous_pregnancy_loss
      ? row.previous_pregnancy_loss
      : null;
  if (prevLoss) {
    parts.push(`[⚠ ${prevLoss} sonrası]`);
  }
  if (row.returned_from_pregnancy === true) {
    parts.push('[⚠ Önceden Gebeydi]');
  }
  const rawNote = typeof value === 'string' ? value.trim() : '';
  if (rawNote) {
    parts.push(rawNote);
  }
  return parts.length > 0 ? parts.join(' ') : '—';
}

export function breedingCandidateNoteClass(row: ApiRecord): string {
  if (row.returned_from_pregnancy === true) return 'font-medium text-red-700';
  if (typeof row.previous_pregnancy_loss === 'string' && row.previous_pregnancy_loss) {
    return 'font-medium text-amber-800';
  }
  return 'text-slate-700';
}

/** Tohumlu ve Gebe Hayvanlar raporunda ayrı Durum sütunu yerine durumu
 * ([Gebe], [Tohumlu], [Şüpheli]) ve uyarıları köşeli parantezlerle Not
 * sütununun başında birleştirir. */
export function formatBredAnimalNote(value: unknown, row: ApiRecord): string {
  const parts: string[] = [];
  const status = typeof row.check_status === 'string' && row.check_status ? row.check_status : null;
  if (status) {
    parts.push(`[${status}]`);
  }
  if (row.pregnancy_check_due === true && status === 'Tohumlu') {
    parts.push('[⚠ Kontrol Zamanı]');
  }
  const prevLoss =
    typeof row.previous_pregnancy_loss === 'string' && row.previous_pregnancy_loss
      ? row.previous_pregnancy_loss
      : null;
  if (prevLoss) {
    parts.push(`[⚠ ${prevLoss} sonrası]`);
  }
  if (row.returned_from_pregnancy === true) {
    parts.push('[⚠ Önceden Gebeydi]');
  }
  const rawNote = typeof value === 'string' ? value.trim() : '';
  if (rawNote) {
    parts.push(rawNote);
  }
  return parts.length > 0 ? parts.join(' ') : '—';
}

export function formatDaysUntilCalving(value: unknown): string {
  if (typeof value !== 'number') return '—';
  if (value < 0) return 'Gecikti';
  if (value === 0) return 'Bugün';
  return `${value} g`;
}

/** Tohumlu ve Gebe Hayvanlar raporunda dikkat gerektiren satırlarda
 * (kontrol zamanı gelmiş ya da önceden gebeydi çelişkisi var) Not
 * hücresini kırmızı, bir önceki gebeliği atık/ölü doğum olanlarda
 * kehribar tonda vurgular. */
export function bredAnimalNoteClass(row: ApiRecord): string {
  const needsAttention = row.pregnancy_check_due === true || row.returned_from_pregnancy === true;
  if (needsAttention) return 'font-medium text-red-700';
  if (typeof row.previous_pregnancy_loss === 'string' && row.previous_pregnancy_loss) {
    return 'font-medium text-amber-800';
  }
  return 'text-slate-700';
}

/** Anne (value) ve Baba (row.father_sire_name) küpe/isim bilgisini tek
 * sütunda "anne / baba" olarak gösterir - iki ayrı sütuna göre hem yer
 * kazandırır hem de eksik tarafı ("1234 / —") tek bakışta fark ettirir. */
export function formatParentage(value: unknown, row: ApiRecord): string {
  const mother = typeof value === 'string' && value ? value : null;
  const father = typeof row.father_sire_name === 'string' && row.father_sire_name ? row.father_sire_name : null;
  if (!mother && !father) return '—';
  return `${mother ?? '—'} / ${father ?? '—'}`;
}

/** Baba Bazında Yavru Listesi raporunda boğa kimliğini gösterir - öncelik
 * sırası: küpe no (sürüye ait bir boğaysa) -> soy kütüğü kayıt no (dış
 * kaynaklı boğalarda girilmiş olabilir) -> hiçbiri yoksa sistemin kendi
 * iç kayıt no'su (sire_id). Hiçbiri uydurma değildir, zaten var olan bir
 * facttir - sadece hangisinin gösterileceği değişir (bkz. backend
 * OffspringBySireRead). Her durumda boğa adıyla birlikte gösterilir.
 */
export function formatSireIdentity(value: unknown, row: ApiRecord): string {
  const name = typeof row.sire_name === 'string' && row.sire_name ? row.sire_name : '—';
  if (typeof row.sire_tag_number === 'string' && row.sire_tag_number) {
    return `${row.sire_tag_number} — ${name}`;
  }
  if (typeof row.sire_registry_no === 'string' && row.sire_registry_no) {
    return `Kayıt No ${row.sire_registry_no} — ${name}`;
  }
  return `Kayıt No ${String(value)} — ${name}`;
}

export function formatQuantityWithUnit(value: unknown, row: ApiRecord): string {
  if (value === null || value === undefined || value === '') return '—';
  const unit = row.unit_name;
  return unit ? `${formatNumberTR(value)} ${String(unit)}` : formatNumberTR(value);
}

export function formatKgPerDay(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  return `${formatNumberTR(value, 3)} kg/gün`;
}

export const formatCurrency = formatCurrencyTRY;

export const formatUsd = formatUsdValue;

/** Sürü Durum Özeti raporunda "Doğurgan Yaştaki Dişi" altındaki üreme
 * alt-durumu satırlarını (level=1) girintiyle gösterir - bu satırların
 * toplamı üstteki ara toplama tam eşit olduğu için görsel olarak da
 * o satıra bağlı bir kırılım gibi okunsun diye. */
export function formatHerdStatusCategory(value: unknown, row: ApiRecord): string {
  const label = typeof value === 'string' ? value : '—';
  return row.level === 1 ? `— ${label}` : label;
}

export function herdStatusRowClass(row: ApiRecord): string {
  return row.is_total === true ? 'font-semibold text-slate-900' : 'text-slate-700';
}

export function formatSourceCode(value: unknown): string {
  if (value === 'market_estimate') return 'Piyasa Tahmini';
  if (value === 'cost_basis') return 'Maliyet Bazlı';
  if (value === 'mixed') return 'Karışık';
  return '—';
}

export function formatValuationStatus(value: unknown): string {
  if (value === 'GEBE') return 'Gebe';
  if (value === 'BOS') return 'Boş';
  if (value === 'BUYUME') return 'Büyüme';
  if (value === 'OLGUN') return 'Olgun';
  return '—';
}
