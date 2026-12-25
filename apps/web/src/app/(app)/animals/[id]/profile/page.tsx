import Link from 'next/link';
import { notFound } from 'next/navigation';
import { apiGetSafe, type ApiRecord } from '@/lib/api';
import { formatDateDMY, formatCurrencyTRY, formatUsdValue, formatNumberTR, formatAgeMixed } from '@/lib/format';
import { formatValuationStatus, formatSourceCode } from '@/lib/reports';
import { TrendLineChart, type TrendPoint } from '@/components/TrendLineChart';
import { PedigreeTree, flattenPedigreeTree } from '@/components/PedigreeTree';
import { PdfExportButton } from '@/components/PdfExportButton';
import {
  AnimalProfilePdfButton,
  type AnimalProfilePdfData,
  type PdfKeyValueBox,
  type PdfSimpleTableData,
} from '@/components/AnimalProfilePdfButton';

function findName(list: ApiRecord[], id: unknown): string | null {
  const item = list.find((i) => String(i.id) === String(id));
  return item ? String(item.name) : null;
}

function formatMedicationsText(rawMeds: unknown): string {
  const meds = Array.isArray(rawMeds) ? (rawMeds as ApiRecord[]) : [];
  if (meds.length === 0) return '—';
  return meds
    .map((m) =>
      m.dosage_amount !== null && m.dosage_amount !== undefined
        ? `${String(m.medication_name)} (${String(m.dosage_amount)}${m.dosage_unit_name ? ' ' + String(m.dosage_unit_name) : ''})`
        : String(m.medication_name)
    )
    .join(', ');
}

/** Hayvan Profili - tek bir hayvanla ilgili kimlik, soy kütüğü, kilo
 * trendi, üreme geçmişi, sağlık ve padok geçmişini TEK sayfada toplayan
 * salt-okunur bir görünüm. Hayvan Bilgisi (düzenleme) formundan bilinçli
 * olarak AYRI: o form sabit/nadiren değişen kimlik alanları içindir,
 * burası zamanla biriken/türetilen veriler içindir (kullanıcı geri
 * bildirimi - bkz. proje hafızası). Hiçbir yeni backend uç noktası
 * gerekmedi - hepsi zaten var olan hayvan-bazlı filtreleme desteğinden
 * (weight-records, health-events, pens, breeding-events) besleniyor;
 * soy kütüğü listeleri (offspring-by-mother/sire) TAM listeyi çekip
 * gerçek FK (mother_id/sire_id) ile client-side filtrelenir - metin
 * arama (q=) burada KULLANILMAZ çünkü bu hayvanın kendi küpe numarası,
 * başka bir hayvanın yavru kaydında da metinsel olarak geçebilir
 * (yanlış eşleşme riski). */
export default async function AnimalProfilePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;

  const animal = await apiGetSafe<ApiRecord | null>(`/animals/${id}`, null);
  if (!animal) notFound();

  const [
    genders,
    breeds,
    statuses,
    entrySources,
    weightRecords,
    healthEvents,
    healthEventTypes,
    diseases,
    penAssignments,
    pens,
    allOffspringByMother,
    allSires,
    damBreedingEvents,
    serviceMethods,
    damPregnancyChecks,
    pregnancyResults,
    evaluations,
    evaluationReasons,
    evaluationPriorities,
    valuation,
    geneticComposition,
    allDeaths,
    deathReasons,
    allSales,
    saleTypes,
    buyers,
  ] = await Promise.all([
    apiGetSafe<ApiRecord[]>('/animals/genders', []),
    apiGetSafe<ApiRecord[]>('/animals/breeds', []),
    apiGetSafe<ApiRecord[]>('/animals/statuses', []),
    apiGetSafe<ApiRecord[]>('/animals/entry-sources', []),
    apiGetSafe<ApiRecord[]>(`/weight-records/animals/${id}`, []),
    apiGetSafe<ApiRecord[]>(`/health-events/animals/${id}`, []),
    apiGetSafe<ApiRecord[]>('/health-events/event-types', []),
    apiGetSafe<ApiRecord[]>('/health-events/diseases', []),
    apiGetSafe<ApiRecord[]>(`/pens/animals/${id}/assignments`, []),
    apiGetSafe<ApiRecord[]>('/pens', []),
    apiGetSafe<ApiRecord[]>('/reports/offspring-by-mother', []),
    apiGetSafe<ApiRecord[]>('/genetic-resource/sires', []),
    apiGetSafe<ApiRecord[]>(`/breeding-events?dam_id=${id}`, []),
    apiGetSafe<ApiRecord[]>('/breeding-events/service-methods', []),
    apiGetSafe<ApiRecord[]>(`/breeding-events/pregnancy-checks?dam_id=${id}`, []),
    apiGetSafe<ApiRecord[]>('/breeding-events/pregnancy-results', []),
    apiGetSafe<ApiRecord[]>(`/evaluations/animals/${id}`, []),
    apiGetSafe<ApiRecord[]>('/evaluations/reasons', []),
    apiGetSafe<ApiRecord[]>('/evaluations/priorities', []),
    apiGetSafe<ApiRecord | null>(`/reports/animal-valuation/${id}`, null),
    apiGetSafe<{ composition_text: string | null }>(`/animals/${id}/genetic-composition`, { composition_text: null }),
    apiGetSafe<ApiRecord[]>('/deaths', []),
    apiGetSafe<ApiRecord[]>('/animals/death-reasons', []),
    apiGetSafe<ApiRecord[]>('/sales', []),
    apiGetSafe<ApiRecord[]>('/sales/types', []),
    apiGetSafe<ApiRecord[]>('/sales/buyers', []),
  ]);

  // Satış/kesim kaydı (varsa) - tip (Satış/Kesim vb.), alıcı, tutar ve
  // satışa düşülen not profilde görünür olsun.
  const saleRecord = allSales.find((s) => String(s.animal_id) === String(id)) ?? null;
  const saleTypeName = saleRecord ? findName(saleTypes, saleRecord.sale_type_id) : null;
  const buyerName = saleRecord ? findName(buyers, saleRecord.buyer_id) : null;
  const saleNote = saleRecord?.note ? String(saleRecord.note) : null;

  // Ölüm kaydı (varsa) - tarih, neden ve ölümüne düşülen not profilde
  // görünür olsun (kullanıcı geri bildirimi).
  const deathRecord = allDeaths.find((d) => String(d.animal_id) === String(id)) ?? null;

  // Soy ağacı (3 nesil: anne/baba + anneanne/dede vb.) - tek uç noktadan,
  // hiçbir yerde saklanmaz (bkz. components/PedigreeTree.tsx).
  const pedigree = await apiGetSafe<ApiRecord | null>(`/animals/${id}/pedigree?generations=3`, null);
  const pedigreeRows = flattenPedigreeTree(pedigree);

  // Bu hayvan kendisi bir boğa (Sire) olarak kayıtlıysa (sürüye ait,
  // damızlık kullanılmış olabilir), kendi yavrularını da gösterelim.
  const selfAsSire = allSires.find((s) => String(s.animal_id) === String(id));
  const offspringAsMother = allOffspringByMother.filter((o) => String(o.mother_id) === String(id));
  const offspringAsSire = selfAsSire
    ? await apiGetSafe<ApiRecord[]>('/reports/offspring-by-sire', []).then((all) =>
        all.filter((o) => String(o.sire_id) === String(selfAsSire.id))
      )
    : [];

  // Yavru listesi: doğum tarihine göre (eskiden yeniye) - hem anne hem
  // (damızlık boğaysa) baba olarak.
  const offspringList = [...offspringAsMother, ...offspringAsSire].sort((a, b) =>
    String(a.birth_date).localeCompare(String(b.birth_date))
  );

  // Anneye ait OLU_DOGUM ve ATIK kayıtları (kronolojik, yaşam boyu sayaçla
  // {AnneKüpe}-OLU-N / {AnneKüpe}-ATIK-N) ve her bir doğum/kayıp için o
  // gebelik döngüsündeki tohumlama sayısı.
  const resultCodeById = new Map(pregnancyResults.map((r) => [String(r.id), String(r.code ?? '')]));
  const damLossChecks = damPregnancyChecks
    .filter((c) => {
      const code = resultCodeById.get(String(c.result_id));
      return code === 'OLU_DOGUM' || code === 'ATIK';
    })
    .slice()
    .sort((a, b) => String(a.check_date).localeCompare(String(b.check_date)) || Number(a.id) - Number(b.id));

  let stillbirthSeq = 0;
  let abortionSeq = 0;
  const damLossItems = damLossChecks.map((c) => {
    const isStillbirth = resultCodeById.get(String(c.result_id)) === 'OLU_DOGUM';
    const seq = isStillbirth ? ++stillbirthSeq : ++abortionSeq;
    return {
      key: `loss-${String(c.id)}`,
      kind: (isStillbirth ? 'stillbirth' : 'abortion') as 'stillbirth' | 'abortion',
      eventDate: String(c.check_date),
      tagNumber: `${String(animal.tag_number)}-${isStillbirth ? 'OLU' : 'ATIK'}-${seq}`,
      statusName: isStillbirth ? 'Ölü Doğum' : 'Atık',
      note: c.note ? String(c.note) : null,
    };
  });

  // Her doğum/kayıp olayı için bir önceki doğum/kayıptan sonra (ve bu olaydan
  // önce) yapılan tohumlama sayısı. İkiz doğumlar aynı tarihi paylaştığı için
  // benzersiz tarihler üzerinden önceki sınır bulunur.
  const damEventDates = Array.from(
    new Set([
      ...offspringAsMother.map((o) => String(o.birth_date)),
      ...damLossItems.map((l) => l.eventDate),
    ])
  ).sort((a, b) => a.localeCompare(b));

  const damServiceDates = damBreedingEvents
    .map((b) => String(b.service_date))
    .filter(Boolean);

  function countServicesForCycle(eventDate: string): number | null {
    let prevDate: string | null = null;
    for (const d of damEventDates) {
      if (d < eventDate) prevDate = d;
      else break;
    }
    const count = damServiceDates.filter((sd) => sd < eventDate && (!prevDate || sd > prevDate)).length;
    return count > 0 ? count : null;
  }

  interface BirthTimelineItem {
    key: string;
    kind: 'live' | 'stillbirth' | 'abortion';
    eventDate: string;
    tagNumber: string;
    animalId?: string;
    genderName?: string;
    statusName: string;
    note?: string | null;
    serviceCount: number | null;
  }

  const motherOffspringIds = new Set(offspringAsMother.map((o) => String(o.animal_id)));
  const birthTimeline: BirthTimelineItem[] = [
    ...offspringList.map((o) => {
      const oid = String(o.animal_id);
      const eventDate = String(o.birth_date);
      return {
        key: `live-${oid}`,
        kind: 'live' as const,
        eventDate,
        tagNumber: String(o.tag_number),
        animalId: oid,
        genderName: String(o.gender_name ?? '—'),
        statusName: String(o.status_name ?? '—'),
        serviceCount: motherOffspringIds.has(oid) ? countServicesForCycle(eventDate) : null,
      };
    }),
    ...damLossItems.map((l) => ({
      ...l,
      serviceCount: countServicesForCycle(l.eventDate),
    })),
  ].sort((a, b) => a.eventDate.localeCompare(b.eventDate));

  const hasPregnancyLosses = damLossItems.length > 0;
  const birthSectionSummaryParts = [
    offspringList.length > 0 ? `${offspringList.length} canlı` : null,
    stillbirthSeq > 0 ? `${stillbirthSeq} ölü doğum` : null,
    abortionSeq > 0 ? `${abortionSeq} atık` : null,
  ].filter(Boolean);
  const birthSectionTitle = hasPregnancyLosses
    ? `Doğumlar & Kayıplar (${birthSectionSummaryParts.join(' · ')})`
    : `Yavrular (${offspringList.length})`;

  // Yavrularin olum ve saglik kayitlari (profilde + PDF'te hemen yavrunun
  // altinda gosterilmek uzere). Sadece yavru varsa tek bir /health-events
  // istegi atilir.
  const offspringIds = new Set(offspringList.map((o) => String(o.animal_id)));
  const offspringDeathMap = new Map<string, ApiRecord>();
  for (const d of allDeaths) {
    const aid = String(d.animal_id);
    if (offspringIds.has(aid)) offspringDeathMap.set(aid, d);
  }
  const offspringHealthMap = new Map<string, ApiRecord[]>();
  if (offspringList.length > 0) {
    const allHealthEvents = await apiGetSafe<ApiRecord[]>('/health-events', []);
    for (const h of allHealthEvents) {
      const aid = String(h.animal_id);
      if (!offspringIds.has(aid)) continue;
      const bucket = offspringHealthMap.get(aid) ?? [];
      bucket.push(h);
      offspringHealthMap.set(aid, bucket);
    }
    for (const bucket of offspringHealthMap.values()) {
      bucket.sort((a, b) => String(b.event_date).localeCompare(String(a.event_date)));
    }
  }

  const weightPoints: TrendPoint[] = weightRecords
    .filter((w) => typeof w.weigh_date === 'string' && typeof w.weight_kg !== 'undefined' && w.weight_kg !== null)
    .map((w) => ({ date: String(w.weigh_date), value: Number(w.weight_kg) }));
  const firstWeight = weightPoints[0];
  const lastWeight = weightPoints[weightPoints.length - 1];
  const weightChange = firstWeight && lastWeight ? lastWeight.value - firstWeight.value : null;

  const genderName = findName(genders, animal.gender_id) ?? '—';
  const breedName = findName(breeds, animal.breed_id) ?? '—';
  const statusName = findName(statuses, animal.status_id) ?? '—';
  const entrySourceName = findName(entrySources, animal.entry_source_id) ?? '—';

  const penMap = new Map(pens.map((p) => [String(p.id), `${String(p.code)} - ${String(p.name)}`]));
  const currentPenAssignment =
    penAssignments
      .filter((a) => !a.removed_date)
      .sort((a, b) => String(b.assigned_date).localeCompare(String(a.assigned_date)))[0] ?? null;
  const currentPenName = currentPenAssignment
    ? (penMap.get(String(currentPenAssignment.pen_id)) ?? `#${String(currentPenAssignment.pen_id)}`)
    : null;

  const isActiveStatus = statusName === 'Aktif';
  const isDeadStatus = statusName === 'Öldü';
  const statusDate = deathRecord?.death_date ?? saleRecord?.sale_date ?? animal.status_date;
  const deathReasonName = deathRecord ? findName(deathReasons, deathRecord.death_reason_id) : null;
  const deathNote = deathRecord?.note ? String(deathRecord.note) : null;
  const statusBannerTone = isActiveStatus
    ? 'border-emerald-300 bg-emerald-50 text-emerald-900'
    : isDeadStatus
      ? 'border-red-300 bg-red-50 text-red-900'
      : 'border-amber-300 bg-amber-50 text-amber-900';
  const statusBannerDetail = [
    statusDate ? `${formatDateDMY(statusDate)} tarihinde` : null,
    deathReasonName ? `Neden: ${deathReasonName}` : null,
    saleTypeName ? `İşlem: ${saleTypeName}` : null,
    buyerName ? `Alıcı: ${buyerName}` : null,
    saleRecord && saleRecord.total_amount !== null && saleRecord.total_amount !== undefined
      ? `Tutar: ${formatCurrencyTRY(saleRecord.total_amount)}`
      : null,
  ]
    .filter(Boolean)
    .join(' · ');
  const deltaPercent =
    valuation && valuation.entry_value_try !== null && valuation.entry_value_try !== undefined && Number(valuation.entry_value_try) !== 0
      ? ((Number(valuation.current_value_try) - Number(valuation.entry_value_try)) / Number(valuation.entry_value_try)) * 100
      : null;
  const deltaUsdPercent =
    valuation &&
    valuation.entry_value_usd !== null &&
    valuation.entry_value_usd !== undefined &&
    Number(valuation.entry_value_usd) !== 0 &&
    valuation.current_value_usd !== null &&
    valuation.current_value_usd !== undefined
      ? ((Number(valuation.current_value_usd) - Number(valuation.entry_value_usd)) / Number(valuation.entry_value_usd)) * 100
      : null;
  const isValuationFrozen = Boolean(valuation?.is_frozen);
  const valuationAsOfDate = valuation?.as_of_date ? String(valuation.as_of_date) : null;
  const currentValuationLabel =
    isValuationFrozen && valuationAsOfDate
      ? `Çıkış Tarihindeki Değer (${formatDateDMY(valuationAsOfDate)})`
      : 'Güncel Tahmini Değer';
  const usdDeltaLabel =
    deltaUsdPercent !== null
      ? ` (${deltaUsdPercent > 0 ? '+' : deltaUsdPercent < 0 ? '-' : ''}%${formatNumberTR(Math.abs(deltaUsdPercent), 1)} USD)`
      : '';

  // Sayfadaki verilerin PDF Profili için yeniden şekillendirilmesi -
  // ekranda gösterilenle AYNI veriler, backend'in genel-amaçlı çok-tablolu
  // renderer'ının beklediği düz (flat) biçimde (bkz. AnimalProfilePdfButton).
  const subtitleParts = [
    genderName,
    breedName,
    isActiveStatus ? 'AKTİF' : statusName.toLocaleUpperCase('tr-TR'),
    formatAgeMixed(animal.age_months, animal),
  ];
  const metaLineParts = [
    animal.birth_date ? `Doğum ${formatDateDMY(animal.birth_date)}` : null,
    `Giriş ${formatDateDMY(animal.entry_date)}`,
    entrySourceName,
    !isActiveStatus && statusDate ? `${statusName}: ${formatDateDMY(statusDate)}` : null,
    deathReasonName ? `Ölüm nedeni: ${deathReasonName}` : null,
    deathNote ? `Ölüm notu: ${deathNote}` : null,
    saleTypeName ? `İşlem: ${saleTypeName}${buyerName ? ` (${buyerName})` : ''}` : null,
    saleNote ? `${saleTypeName ?? 'Satış'} notu: ${saleNote}` : null,
  ].filter((p): p is string => Boolean(p));

  const pdfInfoBoxes: PdfKeyValueBox[] = [
    {
      label: 'Edinme Değeri',
      value:
        valuation && valuation.entry_value_try !== null && valuation.entry_value_try !== undefined
          ? formatCurrencyTRY(valuation.entry_value_try)
          : '—',
      sublabel: [
        valuation && valuation.entry_value_usd !== null && valuation.entry_value_usd !== undefined
          ? `≈ ${formatUsdValue(valuation.entry_value_usd)}`
          : null,
        animal.entry_date ? `${formatDateDMY(animal.entry_date)} kuru` : null,
      ]
        .filter(Boolean)
        .join(' · '),
    },
    {
      label: currentValuationLabel,
      value: valuation ? formatCurrencyTRY(valuation.current_value_try) : '—',
      sublabel: [
        valuation ? `≈ ${formatUsdValue(valuation.current_value_usd)}${usdDeltaLabel}` : null,
        isValuationFrozen && valuationAsOfDate ? `${formatDateDMY(valuationAsOfDate)} kuru (sabit)` : null,
        valuation
          ? `${formatValuationStatus(valuation.current_value_status_code)} · ${formatSourceCode(valuation.current_value_source_code)}`
          : null,
      ]
        .filter(Boolean)
        .join(' · '),
      badge:
        deltaPercent !== null
          ? `${deltaPercent > 0 ? '+' : deltaPercent < 0 ? '-' : ''}%${formatNumberTR(Math.abs(deltaPercent), 1)}`
          : undefined,
      badgeNegative: deltaPercent !== null ? deltaPercent < 0 : false,
    },
  ];

  const pdfPedigreeTable: PdfSimpleTableData | null =
    pedigreeRows.length > 1
      ? {
          title: 'Soy Kütüğü',
          columns: ['Nesil', 'İlişki', 'Küpe No / Kimlik', 'Ad', 'Irk'],
          rows: pedigreeRows.map((r) => [String(r.generation), r.relation, r.tagNumber, r.name, r.breedName]),
        }
      : null;

  const pdfTables: PdfSimpleTableData[] = [];
  if (damBreedingEvents.length > 0) {
    pdfTables.push({
      title: 'Üreme Geçmişi',
      columns: ['Tohumlama Tarihi', 'Yöntem'],
      rows: damBreedingEvents
        .slice()
        .sort((a, b) => String(b.service_date).localeCompare(String(a.service_date)))
        .map((b) => [formatDateDMY(b.service_date), findName(serviceMethods, b.service_method_id) ?? '—']),
    });
  }
  pdfTables.push({
    title: 'Padok Geçmişi',
    columns: ['Padok', 'Başlangıç', 'Bitiş'],
    rows: penAssignments
      .slice()
      .sort((a, b) => String(b.assigned_date).localeCompare(String(a.assigned_date)))
      .map((a) => [
        penMap.get(String(a.pen_id)) ?? `#${String(a.pen_id)}`,
        formatDateDMY(a.assigned_date),
        a.removed_date ? formatDateDMY(a.removed_date) : 'Halen',
      ]),
  });
  pdfTables.push({
    title: 'Sağlık Geçmişi',
    columns: ['Tarih', 'Olay Tipi', 'Hastalık/Tanı', 'İlaçlar'],
    rows: healthEvents
      .slice()
      .sort((a, b) => String(b.event_date).localeCompare(String(a.event_date)))
      .map((h) => [
        formatDateDMY(h.event_date),
        findName(healthEventTypes, h.event_type_id) ?? '—',
        findName(diseases, h.disease_id) ?? '—',
        formatMedicationsText(h.medications),
      ]),
  });
  if (birthTimeline.length > 0) {
    pdfTables.push({
      title: hasPregnancyLosses ? 'Doğumlar & Kayıplar' : 'Yavrular',
      columns: ['Tarih', 'Küpe / Kod', 'D/E', 'Statü', 'Ölüm / Sağlık / Not'],
      rows: birthTimeline.map((item) => {
        const serviceSuffix = item.serviceCount !== null ? ` (${item.serviceCount} tohumlama)` : '';
        if (item.kind !== 'live') {
          return [
            formatDateDMY(item.eventDate),
            `${item.tagNumber}${serviceSuffix}`,
            '—',
            item.statusName,
            item.note ? item.note : '—',
          ];
        }
        const oid = item.animalId!;
        const oDeath = offspringDeathMap.get(oid);
        const oHealth = offspringHealthMap.get(oid) ?? [];
        const detailParts: string[] = [];
        if (oDeath) {
          const reason = findName(deathReasons, oDeath.death_reason_id) ?? 'Belirtilmemiş';
          const deathText = `Ölüm (${formatDateDMY(oDeath.death_date)}): ${reason}${oDeath.note ? ` — ${String(oDeath.note)}` : ''}`;
          detailParts.push(deathText);
        }
        for (const h of oHealth) {
          const typeName = findName(healthEventTypes, h.event_type_id) ?? 'Sağlık';
          const diseaseName = findName(diseases, h.disease_id);
          const medsText = formatMedicationsText(h.medications);
          const segments = [
            `${formatDateDMY(h.event_date)} ${typeName}`,
            diseaseName ? `(${diseaseName})` : null,
            medsText !== '—' ? `İlaç: ${medsText}` : null,
          ].filter(Boolean);
          detailParts.push(segments.join(' '));
        }
        return [
          formatDateDMY(item.eventDate),
          `${item.tagNumber}${serviceSuffix}`,
          item.genderName ?? '—',
          item.statusName,
          detailParts.length > 0 ? detailParts.join(' ; ') : '—',
        ];
      }),
    });
  }
  pdfTables.push({
    title: 'Değerlendirme Geçmişi',
    columns: ['Tarih', 'Neden', 'Öncelik', 'Not'],
    rows: evaluations
      .slice()
      .sort((a, b) => String(b.evaluation_date).localeCompare(String(a.evaluation_date)))
      .map((e) => [
        formatDateDMY(e.evaluation_date),
        findName(evaluationReasons, e.reason_id) ?? '—',
        findName(evaluationPriorities, e.priority_id) ?? '—',
        e.note ? String(e.note) : '—',
      ]),
  });

  const pdfData: AnimalProfilePdfData = {
    title: `${String(animal.tag_number)}${animal.name ? ` — ${String(animal.name)}` : ''}`,
    subtitle: subtitleParts.join(' · '),
    metaLine: metaLineParts.join(' · '),
    geneticComposition: geneticComposition.composition_text,
    infoBoxes: pdfInfoBoxes,
    pedigreeTable: pdfPedigreeTable,
    weightPoints,
    tables: pdfTables,
  };

  return (
    <div>
      <div className="mb-4 flex items-center gap-3">
        <Link href="/animals" className="text-sm text-slate-500 hover:text-slate-800">
          ← Hayvanlar
        </Link>
      </div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-semibold text-slate-900">
          {String(animal.tag_number)}
          {animal.name ? ` — ${String(animal.name)}` : ''}
        </h1>
        <div className="flex items-center gap-2 print:hidden">
          <AnimalProfilePdfButton data={pdfData} filename={`${String(animal.tag_number)}-profil.pdf`} />
          <Link
            href={`/animals/${id}`}
            className="rounded border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Kaydı Düzenle
          </Link>
        </div>
      </div>

      {!isActiveStatus && (
        <div className={`mb-4 rounded-lg border-2 px-4 py-3 ${statusBannerTone}`}>
          <p className="text-lg font-bold tracking-wide">{statusName.toLocaleUpperCase('tr-TR')}</p>
          {statusBannerDetail && <p className="text-sm">{statusBannerDetail}</p>}
          {deathNote && (
            <p className="mt-1.5 border-t border-current/20 pt-1.5 text-sm">
              <span className="font-semibold">Ölüm notu:</span> {deathNote}
            </p>
          )}
          {saleNote && (
            <p className="mt-1.5 border-t border-current/20 pt-1.5 text-sm">
              <span className="font-semibold">{saleTypeName ?? 'Satış'} notu:</span> {saleNote}
            </p>
          )}
        </div>
      )}

      <div className="mb-2 flex flex-wrap gap-1.5">
        {isActiveStatus && <Chip tone="success">{statusName}</Chip>}
        <Chip>{genderName}</Chip>
        <Chip>{breedName}</Chip>
        <Chip>{formatAgeMixed(animal.age_months, animal)}</Chip>
        {currentPenName && <Chip tone="info">Padok: {currentPenName}</Chip>}
        {lastWeight && (
          <Chip tone="info">
            Son tartım: {formatNumberTR(lastWeight.value, Number.isInteger(lastWeight.value) ? 0 : 1)} kg ({formatDateDMY(lastWeight.date)})
          </Chip>
        )}
      </div>
      <p className="mb-4 text-xs text-slate-400">
        Doğum {animal.birth_date ? formatDateDMY(animal.birth_date) : '—'}
        {' · '}Giriş {formatDateDMY(animal.entry_date)}
        {' · '}
        {entrySourceName}
      </p>

      {isActiveStatus && (
        <div className="mb-5 flex flex-wrap gap-2 print:hidden">
          <Link
            href={`/health-events/new?animal_id=${id}`}
            className="inline-flex min-h-[38px] items-center rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 shadow-2xs hover:bg-slate-50 active:bg-slate-100"
          >
            + Sağlık
          </Link>
          <Link
            href={`/weight-records/new?animal_id=${id}`}
            className="inline-flex min-h-[38px] items-center rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 shadow-2xs hover:bg-slate-50 active:bg-slate-100"
          >
            + Tartım
          </Link>
          <Link
            href={`/pen-assignments/new?animal_id=${id}`}
            className="inline-flex min-h-[38px] items-center rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 shadow-2xs hover:bg-slate-50 active:bg-slate-100"
          >
            + Padok
          </Link>
          {genderName.toLocaleLowerCase('tr-TR').includes('dişi') && (
            <>
              <Link
                href={`/breeding-events/new?dam_id=${id}`}
                className="inline-flex min-h-[38px] items-center rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 shadow-2xs hover:bg-slate-50 active:bg-slate-100"
              >
                + Tohumlama
              </Link>
              <Link
                href={`/animals/new?mother_id=${id}`}
                className="inline-flex min-h-[38px] items-center rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-900 shadow-2xs hover:bg-emerald-100"
              >
                + Doğum (Yavru)
              </Link>
            </>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="flex flex-col gap-5">
          {(birthTimeline.length > 0 || genderName === 'Dişi' || selfAsSire) && (
            <Section title={birthSectionTitle}>
              {birthTimeline.length === 0 ? (
                <p className="text-sm text-slate-500">
                  {selfAsSire ? 'Bu hayvan bir damızlık boğa olarak kayıtlı, henüz yavrusu yok.' : 'Henüz kayıtlı yavrusu veya gebelik kaybı yok.'}
                </p>
              ) : (
                <div className="divide-y divide-slate-200 rounded border border-slate-200 bg-white">
                  {birthTimeline.map((item) => {
                    if (item.kind !== 'live') {
                      const isStillbirth = item.kind === 'stillbirth';
                      const rowTint = isStillbirth ? 'bg-amber-50/50' : 'bg-rose-50/50';
                      const tagTone = isStillbirth ? 'text-amber-950' : 'text-rose-950';
                      const badgeTone = isStillbirth
                        ? 'bg-amber-100 text-amber-900'
                        : 'bg-rose-100 text-rose-900';
                      return (
                        <div key={item.key} className={`px-3 py-2.5 text-sm ${rowTint}`}>
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                              <span className={`font-semibold ${tagTone}`}>{item.tagNumber}</span>
                              <span className="text-xs text-slate-600">{formatDateDMY(item.eventDate)}</span>
                              {item.serviceCount !== null && (
                                <span className="text-xs font-medium text-slate-600">
                                  ({item.serviceCount} tohumlama)
                                </span>
                              )}
                            </div>
                            <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${badgeTone}`}>
                              {item.statusName}
                            </span>
                          </div>
                          {item.note && <p className="mt-1 text-xs text-slate-600">{item.note}</p>}
                        </div>
                      );
                    }

                    const oid = item.animalId!;
                    const oDeath = offspringDeathMap.get(oid);
                    const oHealth = offspringHealthMap.get(oid) ?? [];
                    const oStatus = item.statusName;
                    const oStatusTone =
                      oStatus === 'Aktif'
                        ? 'bg-emerald-100 text-emerald-800'
                        : oStatus === 'Öldü'
                          ? 'bg-red-100 text-red-800'
                          : 'bg-amber-100 text-amber-800';
                    const oDeathReason = oDeath ? (findName(deathReasons, oDeath.death_reason_id) ?? 'Belirtilmemiş') : null;

                    return (
                      <div key={item.key} className="px-3 py-2.5 text-sm">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                            <Link href={`/animals/${oid}/profile`} className="font-semibold text-slate-900 hover:underline">
                              {item.tagNumber}
                            </Link>
                            <span className="text-xs text-slate-500">{formatDateDMY(item.eventDate)}</span>
                            <span className="text-xs text-slate-500">{item.genderName ?? '—'}</span>
                            {item.serviceCount !== null && (
                              <span className="text-xs font-medium text-slate-600">
                                ({item.serviceCount} tohumlama)
                              </span>
                            )}
                          </div>
                          <div className="flex items-center gap-1.5">
                            {oHealth.length > 0 && (
                              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                                {oHealth.length} sağlık
                              </span>
                            )}
                            <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${oStatusTone}`}>{oStatus}</span>
                          </div>
                        </div>

                        {oDeath && (
                          <div className="mt-2 rounded border border-red-200 bg-red-50 px-2.5 py-1.5 text-xs text-red-900">
                            <span className="font-semibold">Ölüm ({formatDateDMY(oDeath.death_date)}):</span> {oDeathReason}
                            {oDeath.note ? ` · ${String(oDeath.note)}` : ''}
                          </div>
                        )}

                        {oHealth.length > 0 && (
                          <details className="mt-2 rounded border border-slate-200 bg-slate-50/70 px-2.5 py-1.5 text-xs">
                            <summary className="cursor-pointer select-none font-medium text-slate-700 hover:text-slate-900">
                              Sağlık Uygulamaları ({oHealth.length})
                            </summary>
                            <ul className="mt-2 space-y-1.5 border-t border-slate-200 pt-2">
                              {oHealth.map((h) => {
                                const typeName = findName(healthEventTypes, h.event_type_id) ?? '—';
                                const diseaseName = findName(diseases, h.disease_id);
                                const medsText = formatMedicationsText(h.medications);
                                return (
                                  <li key={String(h.id)} className="text-slate-700">
                                    <span className="font-medium text-slate-900">{formatDateDMY(h.event_date)}</span>
                                    {' · '}
                                    <span>{typeName}</span>
                                    {diseaseName && <span className="text-slate-600"> ({diseaseName})</span>}
                                    {medsText !== '—' && <span className="text-slate-600"> — {medsText}</span>}
                                    {h.note ? <span className="text-slate-500"> · {String(h.note)}</span> : null}
                                  </li>
                                );
                              })}
                            </ul>
                          </details>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </Section>
          )}

          {damBreedingEvents.length > 0 && (
            <Section title="Üreme Geçmişi">
              <div className="overflow-x-auto rounded border border-slate-200">
                <table className="w-full text-sm">
                  <thead className="bg-slate-50">
                    <tr>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">Tohumlama Tarihi</th>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">Yöntem</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {damBreedingEvents
                      .slice()
                      .sort((a, b) => String(b.service_date).localeCompare(String(a.service_date)))
                      .map((b) => (
                        <tr key={String(b.id)}>
                          <td className="whitespace-nowrap px-3 py-2 text-slate-700">{formatDateDMY(b.service_date)}</td>
                          <td className="whitespace-nowrap px-3 py-2 text-slate-700">{findName(serviceMethods, b.service_method_id) ?? '—'}</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </Section>
          )}

          <Section title="Sağlık Geçmişi">
            {healthEvents.length === 0 ? (
              <p className="text-sm text-slate-500">Sağlık olayı kaydı yok.</p>
            ) : (
              <div className="overflow-x-auto rounded border border-slate-200">
                <table className="w-full text-sm">
                  <thead className="bg-slate-50">
                    <tr>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">Tarih</th>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">Olay Tipi</th>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">Hastalık/Tanı</th>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">İlaçlar</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {healthEvents
                      .slice()
                      .sort((a, b) => String(b.event_date).localeCompare(String(a.event_date)))
                      .map((h) => (
                        <tr key={String(h.id)}>
                          <td className="whitespace-nowrap px-3 py-2 text-slate-700">{formatDateDMY(h.event_date)}</td>
                          <td className="whitespace-nowrap px-3 py-2 text-slate-700">{findName(healthEventTypes, h.event_type_id) ?? '—'}</td>
                          <td className="whitespace-nowrap px-3 py-2 text-slate-700">{findName(diseases, h.disease_id) ?? '—'}</td>
                          <td className="px-3 py-2 text-slate-700">{formatMedicationsText(h.medications)}</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            )}
          </Section>
        </div>

        <div className="flex flex-col gap-5">
          <Section title="Kilo Trend Grafiği">
            {weightPoints.length >= 2 ? (
              <>
                <p className="mb-3 text-sm text-slate-500">
                  {formatDateDMY(firstWeight.date)}: {firstWeight.value} kg → {formatDateDMY(lastWeight.date)}: {lastWeight.value} kg
                  {weightChange !== null && (
                    <span className={weightChange < 0 ? 'font-medium text-red-600' : 'font-medium text-emerald-700'}>
                      {' '}
                      ({weightChange >= 0 ? '+' : ''}
                      {weightChange} kg)
                    </span>
                  )}
                </p>
                <TrendLineChart points={weightPoints} unit="kg" />
              </>
            ) : (
              <p className="text-sm text-slate-500">
                {weightPoints.length === 0 ? 'Henüz tartı kaydı yok.' : 'Grafik için en az 2 tartı kaydı gerekir.'}{' '}
                <Link href={`/weight-records?animal_id=${id}`} className="font-medium text-slate-700 hover:underline">
                  Tartılara git →
                </Link>
              </p>
            )}
          </Section>

          <Section title="Padok Geçmişi">
            {penAssignments.length === 0 ? (
              <p className="text-sm text-slate-500">Padok kaydı yok.</p>
            ) : (
              <div className="overflow-x-auto rounded border border-slate-200">
                <table className="w-full text-sm">
                  <thead className="bg-slate-50">
                    <tr>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">Padok</th>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">Başlangıç</th>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">Bitiş</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {penAssignments
                      .slice()
                      .sort((a, b) => String(b.assigned_date).localeCompare(String(a.assigned_date)))
                      .map((a) => (
                        <tr key={String(a.id)}>
                          <td className="whitespace-nowrap px-3 py-2 text-slate-700">{penMap.get(String(a.pen_id)) ?? `#${String(a.pen_id)}`}</td>
                          <td className="whitespace-nowrap px-3 py-2 text-slate-700">{formatDateDMY(a.assigned_date)}</td>
                          <td className="whitespace-nowrap px-3 py-2 text-slate-700">{a.removed_date ? formatDateDMY(a.removed_date) : 'Halen'}</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            )}
          </Section>

          <Section title="Değerlendirme Geçmişi">
            {evaluations.length === 0 ? (
              <p className="text-sm text-slate-500">Değerlendirme kaydı yok.</p>
            ) : (
              <div className="overflow-x-auto rounded border border-slate-200">
                <table className="w-full text-sm">
                  <thead className="bg-slate-50">
                    <tr>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">Tarih</th>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">Neden</th>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">Öncelik</th>
                      <th className="px-3 py-2 text-left font-medium text-slate-600">Not</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {evaluations
                      .slice()
                      .sort((a, b) => String(b.evaluation_date).localeCompare(String(a.evaluation_date)))
                      .map((e) => (
                        <tr key={String(e.id)}>
                          <td className="whitespace-nowrap px-3 py-2 text-slate-700">{formatDateDMY(e.evaluation_date)}</td>
                          <td className="whitespace-nowrap px-3 py-2 text-slate-700">{findName(evaluationReasons, e.reason_id) ?? '—'}</td>
                          <td className="whitespace-nowrap px-3 py-2 text-slate-700">{findName(evaluationPriorities, e.priority_id) ?? '—'}</td>
                          <td className="px-3 py-2 text-slate-700">{e.note ? String(e.note) : '—'}</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            )}
          </Section>
        </div>
      </div>

      <div className="mt-5">
        <Section title="Soy Kütüğü">
          {pedigreeRows.length > 1 && (
            <div className="mb-3 flex justify-end print:hidden">
              <PdfExportButton
                title={`${String(animal.tag_number)} — Soy Kütüğü Belgesi`}
                columns={[
                  { label: 'Nesil', width: 'narrow' },
                  { label: 'İlişki', width: 'narrow' },
                  { label: 'Küpe No / Kimlik', width: 'narrow' },
                  { label: 'Ad', width: 'narrow' },
                  { label: 'Irk', width: 'narrow' },
                ]}
                rows={pedigreeRows.map((r) => [
                  String(r.generation),
                  r.relation,
                  r.tagNumber,
                  r.name,
                  r.breedName,
                ])}
                filename={`${String(animal.tag_number)}-soy-kutugu.pdf`}
              />
            </div>
          )}
          <PedigreeTree node={pedigree} />
        </Section>
      </div>

      <div className="mt-5 rounded border border-slate-200/80 bg-slate-50/50 px-4 py-3">
        <p className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-400">Değerleme Özeti</p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <p className="text-xs text-slate-500">Edinme Değeri</p>
            <p className="text-sm font-semibold text-slate-700">
              {valuation && valuation.entry_value_try !== null && valuation.entry_value_try !== undefined
                ? formatCurrencyTRY(valuation.entry_value_try)
                : '—'}
            </p>
            <p className="text-xs text-slate-400">
              {valuation && valuation.entry_value_usd !== null && valuation.entry_value_usd !== undefined
                ? `≈ ${formatUsdValue(valuation.entry_value_usd)} · `
                : ''}
              {animal.entry_date ? `${formatDateDMY(animal.entry_date)} kuru` : ''}
            </p>
          </div>
          <div>
            <div className="flex flex-wrap items-baseline gap-2">
              <p className="text-xs text-slate-500">{currentValuationLabel}</p>
              {deltaPercent !== null && (
                <span className={`text-xs font-medium ${deltaPercent < 0 ? 'text-red-600' : 'text-emerald-700'}`}>
                  {deltaPercent > 0 ? '+' : deltaPercent < 0 ? '-' : ''}%{formatNumberTR(Math.abs(deltaPercent), 1)} TL
                </span>
              )}
            </div>
            <p className="text-sm font-semibold text-slate-700">
              {valuation ? formatCurrencyTRY(valuation.current_value_try) : '—'}
            </p>
            <p className="text-xs text-slate-400">
              {valuation ? (
                <>
                  ≈ {formatUsdValue(valuation.current_value_usd)}
                  {deltaUsdPercent !== null && (
                    <span className={`font-medium ${deltaUsdPercent < 0 ? 'text-red-600' : 'text-emerald-700'}`}>
                      {usdDeltaLabel}
                    </span>
                  )}
                  {' · '}
                </>
              ) : (
                ''
              )}
              {isValuationFrozen && valuationAsOfDate ? `${formatDateDMY(valuationAsOfDate)} kuru · ` : ''}
              {valuation
                ? `${formatValuationStatus(valuation.current_value_status_code)} · ${formatSourceCode(valuation.current_value_source_code)}`
                : ''}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

function Chip({ children, tone = 'neutral' }: { children: React.ReactNode; tone?: 'neutral' | 'success' | 'info' }) {
  const toneClass =
    tone === 'success'
      ? 'bg-emerald-50 text-emerald-700'
      : tone === 'info'
        ? 'bg-sky-50 text-sky-800'
        : 'bg-slate-100 text-slate-700';
  return <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${toneClass}`}>{children}</span>;
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded border border-slate-200 p-4">
      <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</h2>
      {children}
    </div>
  );
}
