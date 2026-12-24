import type { ApiRecord } from './api';
import { formatAgeMixed, formatCurrencyTRY, formatNumberTR } from './format';

/** formatNumberTR'nin ColumnConfig.format imzasına (value, row) uyarlanmış
 * hali - kaynak liste tablolarındaki ondalık sütunlarda kullanılır. */
function formatDecimalColumn(value: unknown): string {
  return formatNumberTR(value);
}

/** Randıman (karkas/canlı ağırlık oranı, %) - sadece HER İKİ ağırlık da
 * girilmişse hesaplanır (fiilen sadece kesim satışlarında olur), diğer
 * satış tiplerinde/eksik veride "—" gösterir. Satır bazında; toplu (Satış
 * Raporu'ndaki) ortalaması için bkz. apps/api reports/service.py
 * list_sales_report. */
/** Bir sağlık olayının ilaç satırlarını ("İlaç (doz birim)") birleşik tek
 * metin olarak gösterir - bir olayda artık birden fazla ilaç girilebiliyor
 * (bkz. components/HealthEventForm.tsx), liste tablosunda tek sütunda
 * özetlenir. */
function formatHealthEventMedications(value: unknown): string {
  if (!Array.isArray(value) || value.length === 0) return '—';
  return value
    .map((med) => {
      const row = med as ApiRecord;
      const name = String(row.medication_name ?? '');
      if (row.dosage_amount === null || row.dosage_amount === undefined || row.dosage_amount === '') return name;
      const unit = row.dosage_unit_name ? ` ${String(row.dosage_unit_name)}` : '';
      return `${name} (${formatNumberTR(row.dosage_amount)}${unit})`;
    })
    .join(', ');
}

/** Hayvanlar listesinde "Boğa" rozeti - Genetik Kaynak kataloğunda bu
 * hayvana bağlı bir Sire kaydı varsa gösterilir (bkz. kullanıcı geri
 * bildirimi: "Boğa statüsündeki hayvan diğer erkek hayvanlardan
 * farklıdır"). AnimalStatus'tan (yaşam döngüsü) bağımsız bir roldür,
 * elle işaretlenmez - backend'de Animal.is_registered_sire türetilir. */
function formatSireBadge(value: unknown): string {
  return value === true ? 'Boğa' : '—';
}

function formatDressingPercentage(_value: unknown, row: ApiRecord): string {
  const live = Number(row.sale_weight_kg);
  const carcass = Number(row.carcass_weight_kg);
  if (!row.sale_weight_kg || !row.carcass_weight_kg || Number.isNaN(live) || Number.isNaN(carcass) || live <= 0) {
    return '—';
  }
  return `%${((carcass / live) * 100).toFixed(1)}`;
}

export type FieldType = 'text' | 'number' | 'decimal' | 'date' | 'select' | 'checkbox' | 'textarea' | 'password';

/** Bir <select> alanını doldurmak için API'den çekilecek liste (lookup ya da başka bir kaynağın kayıtları). */
export interface OptionSource {
  endpoint: string;
  label: (item: ApiRecord) => string;
  value?: (item: ApiRecord) => string;
}

export interface FieldConfig {
  name: string;
  label: string;
  type: FieldType;
  required?: boolean;
  options?: OptionSource;
  defaultValue?: string;
}

export interface ColumnConfig {
  key: string;
  label: string;
  /** Değer bir FK id ise, bu kaynaktan isim çözümlemek için. */
  lookup?: OptionSource;
  /** true ise değer bool olarak "Evet"/"Hayır" gösterilir. */
  boolean?: boolean;
  /** true ise değer ISO (YYYY-MM-DD) tarihten DD/MM/YYYY olarak gösterilir. */
  date?: boolean;
  /** Ham değeri (örn. age_months) görüntülenecek metne çevirir. */
  format?: (value: unknown, row: ApiRecord) => string;
}

export interface ResourceConfig {
  slug: string;
  title: string;
  singularTitle: string;
  group: string;
  listEndpoint: string;
  createEndpoint: string;
  columns: ColumnConfig[];
  fields: FieldConfig[];
  /** Bu veri girişiyle ilişkili, salt-okunur raporlara hızlı erişim linkleri (bkz. lib/reports.ts). */
  relatedReports?: { slug: string; title: string }[];
  /** Varsa, liste sayfasında "Toplu Giriş" butonuyla gösterilecek özel sayfa yolu (örn. toplu tartı girişi). */
  bulkEntryPath?: string;
  /** getRelatedLookups'a EK olarak gösterilecek tanım/referans kaynak slug'ları
   * - fields üzerinden otomatik türetilemeyen durumlar için (örn. health-events
   * artık medication_id/dosage_unit_id'yi fields'ta taşımıyor, çünkü özel
   * HealthEventForm kullanıyor - bkz. app/(app)/[resource]/new). */
  relatedLookups?: string[];
}

const label =
  (key: string) =>
  (item: ApiRecord): string =>
    String(item[key] ?? '');

// --- Master Data (lookup) kaynakları ---
const breeds: OptionSource = { endpoint: '/animals/breeds', label: label('name') };
const genders: OptionSource = { endpoint: '/animals/genders', label: label('name') };
const birthTypes: OptionSource = { endpoint: '/animals/birth-types', label: label('name') };
const litterTypes: OptionSource = { endpoint: '/animals/litter-types', label: label('name') };
const hornStatuses: OptionSource = { endpoint: '/animals/horn-statuses', label: label('name') };
const sourceFarms: OptionSource = { endpoint: '/animals/source-farms', label: label('name') };
const entrySources: OptionSource = { endpoint: '/animals/entry-sources', label: label('name') };
const animalStatuses: OptionSource = { endpoint: '/animals/statuses', label: label('name') };
const deathReasons: OptionSource = { endpoint: '/animals/death-reasons', label: label('name') };
const penTypes: OptionSource = { endpoint: '/pens/pen-types', label: label('name') };
const penAssignmentReasons: OptionSource = { endpoint: '/pens/pen-assignment-reasons', label: label('name') };
const weighingMethods: OptionSource = { endpoint: '/weight-records/weighing-methods', label: label('name') };
const serviceMethods: OptionSource = { endpoint: '/breeding-events/service-methods', label: label('name') };
const pregnancyCheckMethods: OptionSource = { endpoint: '/breeding-events/pregnancy-check-methods', label: label('name') };
const pregnancyResults: OptionSource = { endpoint: '/breeding-events/pregnancy-results', label: label('name') };
const healthEventTypes: OptionSource = { endpoint: '/health-events/event-types', label: label('name') };
const diseases: OptionSource = { endpoint: '/health-events/diseases', label: label('name') };
const medicationTypes: OptionSource = { endpoint: '/health-events/medication-types', label: label('name') };
const feedTypes: OptionSource = { endpoint: '/feed/types', label: label('name') };
const feedUnits: OptionSource = { endpoint: '/feed/units', label: label('name') };
const saleTypes: OptionSource = { endpoint: '/sales/types', label: label('name') };
const disposalMethods: OptionSource = { endpoint: '/deaths/disposal-methods', label: label('name') };
const evaluationReasons: OptionSource = { endpoint: '/evaluations/reasons', label: label('name') };
const evaluationPriorities: OptionSource = { endpoint: '/evaluations/priorities', label: label('name') };
const expenseCategories: OptionSource = { endpoint: '/expenses/categories', label: label('name') };

// --- Başka kaynaklara referans (kayıt seçici) ---
const animals: OptionSource = {
  endpoint: '/animals',
  label: (a) => `${String(a.tag_number)}${a.name ? ' - ' + String(a.name) : ''}`,
};
// Dogal asim formundaki "Boga" secimi icin - HER yetiskin erkek degil,
// sadece Genetik Kaynak kataloguna bilerek Boga olarak kaydedilmis VE
// halen Aktif olan hayvanlar (bkz. kullanici geri bildirimi: "her erkek
// hayvani boga olarak kullanacagiz diye bir durum yok"; backend filtresi
// icin app/modules/animal/service.py list_animals(is_registered_sire=True)).
const registeredSires: OptionSource = {
  endpoint: '/animals?is_registered_sire=true',
  label: (a) => `${String(a.tag_number)}${a.name ? ' - ' + String(a.name) : ''}`,
};
// Boga KAYDI olustururken "Sürüdeki Hayvan" secimi icin - HENUZ boga
// olarak kayitli degil, sadece aday olabilecek (Erkek + Aktif + 9 ay ve
// uzeri) hayvanlar (bkz. kullanici geri bildirimi: bu alan da onceden
// TUM hayvanlari (disi/buzagi/satilmis dahil) gosteriyordu).
const sireCandidateAnimals: OptionSource = {
  endpoint: '/animals?is_sire_candidate=true',
  label: (a) => `${String(a.tag_number)}${a.name ? ' - ' + String(a.name) : ''}`,
};
const pens: OptionSource = { endpoint: '/pens', label: (p) => `${String(p.code)} - ${String(p.name)}` };
const sires: OptionSource = { endpoint: '/genetic-resource/sires', label: label('display_name') };
const semenBatches: OptionSource = {
  endpoint: '/genetic-resource/semen-batches',
  label: (b) => `${String(b.batch_no)} (${String(b.purchase_date)})`,
};
const buyers: OptionSource = { endpoint: '/sales/buyers', label: label('name') };
const feedItems: OptionSource = { endpoint: '/feed/items', label: label('name') };
const breedingEventLabel = (e: ApiRecord): string =>
  `${e.dam_tag_number ? String(e.dam_tag_number) : '?'} — Aşım #${String(e.id)} (${String(e.service_date)})`;

const breedingEvents: OptionSource = {
  endpoint: '/breeding-events',
  label: breedingEventLabel,
};

// Gebelik kontrolu formunda kupe no'dan arama yapabilmek icin: sadece
// tohumlanip henuz kontrol edilmemis asim kayitlari (sahada operasyonu
// kolaylastirir - bkz. pregnancy-checks.breeding_event_id).
const pendingBreedingEvents: OptionSource = {
  endpoint: '/breeding-events?pending_check=true',
  label: breedingEventLabel,
};

const mainResources: ResourceConfig[] = [
  {
    slug: 'animals',
    title: 'Hayvanlar',
    singularTitle: 'Hayvan',
    group: 'Hayvanlar',
    listEndpoint: '/animals',
    createEndpoint: '/animals',
    columns: [
      { key: 'tag_number', label: 'Küpe No' },
      { key: 'breed_id', label: 'Irk', lookup: breeds },
      { key: 'gender_id', label: 'Cinsiyet', lookup: genders },
      { key: 'is_registered_sire', label: 'Boğa', format: formatSireBadge },
      { key: 'age_months', label: 'Yaş', format: formatAgeMixed },
      { key: 'mother_id', label: 'Anne', lookup: animals },
      { key: 'father_sire_id', label: 'Baba (Boğa)', lookup: sires },
      { key: 'birth_date', label: 'Doğum Tarihi', date: true },
      { key: 'status_id', label: 'Statü', lookup: animalStatuses },
      { key: 'entry_value', label: 'Giriş Değeri (TL)', format: formatCurrencyTRY },
      { key: 'name', label: 'İsim' },
    ],
    fields: [
      { name: 'tag_number', label: 'Küpe No', type: 'text', required: true },
      { name: 'rfid', label: 'RFID', type: 'text' },
      { name: 'name', label: 'İsim', type: 'text' },
      { name: 'birth_date', label: 'Doğum Tarihi', type: 'date' },
      { name: 'birth_type_id', label: 'Doğum Şekli', type: 'select', options: birthTypes },
      { name: 'birth_weight_kg', label: 'Doğum Ağırlığı (kg)', type: 'decimal' },
      { name: 'litter_type_id', label: 'Doğum Tipi', type: 'select', options: litterTypes },
      { name: 'mother_id', label: 'Anne', type: 'select', options: animals },
      { name: 'father_sire_id', label: 'Baba (Boğa)', type: 'select', options: sires },
      { name: 'breed_id', label: 'Irk', type: 'select', options: breeds },
      { name: 'gender_id', label: 'Cinsiyet', type: 'select', options: genders, required: true },
      { name: 'horn_status_id', label: 'Boynuz Durumu', type: 'select', options: hornStatuses },
      { name: 'entry_date', label: 'İşletmeye Giriş Tarihi', type: 'date', required: true },
      { name: 'source_farm_id', label: 'Geldiği İşletme', type: 'select', options: sourceFarms },
      { name: 'entry_source_id', label: 'Giriş Kaynağı', type: 'select', options: entrySources, required: true },
      {
        name: 'entry_value',
        label: 'Giriş Değeri (TL) — satın alma tutarı ya da doğumda biçilen tahmini değer',
        type: 'decimal',
      },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
    relatedReports: [
      { slug: 'active-animals', title: 'Aktif Hayvanlar' },
      { slug: 'calves', title: 'Buzağı Listesi (0-7 Ay)' },
      { slug: 'heifers-steers', title: 'Düve ve Dana Listesi (7-12 Ay)' },
      { slug: 'offspring-by-mother', title: 'Anne Bazında Yavru Listesi' },
      { slug: 'offspring-by-sire', title: 'Baba Bazında Yavru Listesi' },
      { slug: 'parent-performance', title: 'Anne ve Baba Bazında Verimlilik Sıralaması' },
      { slug: 'genetic-composition', title: 'Genetik Karma Raporu' },
    ],
  },
  {
    slug: 'pens',
    title: 'Padoklar',
    singularTitle: 'Padok',
    group: 'Padoklar',
    listEndpoint: '/pens',
    createEndpoint: '/pens',
    columns: [
      { key: 'code', label: 'Kod' },
      { key: 'name', label: 'Ad' },
      { key: 'pen_type_id', label: 'Tip', lookup: penTypes },
      { key: 'capacity', label: 'Kapasite' },
    ],
    fields: [
      { name: 'code', label: 'Kod', type: 'text', required: true },
      { name: 'name', label: 'Ad', type: 'text', required: true },
      { name: 'pen_type_id', label: 'Tip', type: 'select', options: penTypes, required: true },
      { name: 'capacity', label: 'Kapasite', type: 'number' },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
    relatedReports: [{ slug: 'pen-occupancy', title: 'Padok Doluluk Durumu' }],
  },
  {
    slug: 'pen-assignments',
    title: 'Padok Atamaları',
    singularTitle: 'Padok Ataması',
    group: 'Padoklar',
    listEndpoint: '/pens/assignments',
    createEndpoint: '/pens/assignments',
    bulkEntryPath: '/pen-assignments/bulk',
    columns: [
      { key: 'animal_id', label: 'Hayvan', lookup: animals },
      { key: 'pen_id', label: 'Padok', lookup: pens },
      { key: 'assigned_date', label: 'Atama Tarihi', date: true },
      { key: 'removed_date', label: 'Çıkış Tarihi', date: true },
      { key: 'reason_id', label: 'Neden', lookup: penAssignmentReasons },
    ],
    fields: [
      { name: 'animal_id', label: 'Hayvan', type: 'select', options: animals, required: true },
      { name: 'pen_id', label: 'Padok', type: 'select', options: pens, required: true },
      { name: 'assigned_date', label: 'Atama Tarihi', type: 'date', required: true },
      { name: 'reason_id', label: 'Neden', type: 'select', options: penAssignmentReasons, required: true },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
  },
  {
    slug: 'sires',
    title: 'Boğalar',
    singularTitle: 'Boğa',
    group: 'Genetik Kaynak',
    listEndpoint: '/genetic-resource/sires',
    createEndpoint: '/genetic-resource/sires',
    columns: [
      { key: 'display_name', label: 'Ad' },
      { key: 'registry_no', label: 'Tescil No' },
      { key: 'breed_id', label: 'Irk', lookup: breeds },
      { key: 'is_external', label: 'Dış Kaynak', boolean: true },
      { key: 'is_placeholder', label: 'Yer Tutucu', boolean: true },
    ],
    fields: [
      {
        name: 'name',
        label: 'Ad (sürüden bir hayvan seçtiyseniz boş bırakabilirsiniz - hayvanın kendi adı kullanılır)',
        type: 'text',
      },
      { name: 'registry_no', label: 'Tescil No', type: 'text' },
      { name: 'breed_id', label: 'Irk', type: 'select', options: breeds, required: true },
      { name: 'animal_id', label: 'Sürüdeki Hayvan (varsa)', type: 'select', options: sireCandidateAnimals },
      { name: 'is_external', label: 'Dış Kaynak (İşletme Dışı)', type: 'checkbox' },
      {
        name: 'is_placeholder',
        label: 'Yer Tutucu (gerçek bir boğa değil: menşei bilinmeyen/satın alınan hayvanların babası yerine konan kayıt - akrabalık uyarısında ortak ata sayılmaz)',
        type: 'checkbox',
      },
      { name: 'known_sire_registry_no', label: 'Dış Kaynaklıysa: Bilinen Babasının Kimlik/Tescil No', type: 'text' },
      { name: 'known_sire_name', label: 'Dış Kaynaklıysa: Bilinen Babasının Adı', type: 'text' },
      { name: 'known_dam_registry_no', label: 'Dış Kaynaklıysa: Bilinen Annesinin Kimlik/Tescil No', type: 'text' },
      { name: 'known_dam_name', label: 'Dış Kaynaklıysa: Bilinen Annesinin Adı', type: 'text' },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
  },
  {
    slug: 'semen-batches',
    title: 'Sperma Stokları',
    singularTitle: 'Sperma Partisi',
    group: 'Genetik Kaynak',
    listEndpoint: '/genetic-resource/semen-batches',
    createEndpoint: '/genetic-resource/semen-batches',
    columns: [
      { key: 'sire_id', label: 'Boğa', lookup: sires },
      { key: 'batch_no', label: 'Parti No' },
      { key: 'purchase_date', label: 'Alım Tarihi', date: true },
      { key: 'straw_count', label: 'Straw Adedi' },
    ],
    fields: [
      { name: 'sire_id', label: 'Boğa', type: 'select', options: sires, required: true },
      { name: 'batch_no', label: 'Parti No', type: 'text', required: true },
      { name: 'supplier_farm_id', label: 'Tedarikçi İşletme', type: 'select', options: sourceFarms },
      { name: 'purchase_date', label: 'Alım Tarihi', type: 'date', required: true },
      { name: 'straw_count', label: 'Straw Adedi', type: 'number', required: true },
      { name: 'storage_location', label: 'Depolama Konumu', type: 'text' },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
  },
  {
    slug: 'weight-records',
    title: 'Tartılar',
    singularTitle: 'Tartı Kaydı',
    group: 'Tartı',
    listEndpoint: '/weight-records',
    createEndpoint: '/weight-records',
    bulkEntryPath: '/weight-records/bulk',
    columns: [
      { key: 'animal_id', label: 'Hayvan', lookup: animals },
      { key: 'weigh_date', label: 'Tarih', date: true },
      { key: 'weight_kg', label: 'Ağırlık (kg)', format: formatDecimalColumn },
      { key: 'weighing_method_id', label: 'Yöntem', lookup: weighingMethods },
    ],
    fields: [
      { name: 'animal_id', label: 'Hayvan', type: 'select', options: animals, required: true },
      { name: 'weigh_date', label: 'Tarih', type: 'date', required: true },
      { name: 'weight_kg', label: 'Ağırlık (kg)', type: 'decimal', required: true },
      { name: 'weighing_method_id', label: 'Tartı Yöntemi', type: 'select', options: weighingMethods, required: true },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
  },
  {
    slug: 'breeding-events',
    title: 'Aşım Kayıtları',
    singularTitle: 'Aşım Kaydı',
    group: 'Üreme',
    listEndpoint: '/breeding-events',
    createEndpoint: '/breeding-events',
    columns: [
      { key: 'dam_id', label: 'Anne Adayı', lookup: animals },
      { key: 'service_method_id', label: 'Yöntem', lookup: serviceMethods },
      { key: 'service_date', label: 'Tarih', date: true },
    ],
    fields: [
      { name: 'dam_id', label: 'Anne Adayı', type: 'select', options: animals, required: true },
      { name: 'service_method_id', label: 'Aşım Yöntemi', type: 'select', options: serviceMethods, required: true },
      { name: 'service_date', label: 'Tarih', type: 'date', required: true },
      { name: 'sire_animal_id', label: 'Boğa (Doğal Aşım — sürüden)', type: 'select', options: registeredSires },
      { name: 'semen_batch_id', label: 'Sperma Partisi (Suni Tohumlama)', type: 'select', options: semenBatches },
      { name: 'note', label: 'Not (Doğal Aşım ise Boğa, Suni Tohumlama ise Sperma Partisi seçin — sadece biri)', type: 'textarea' },
    ],
    relatedReports: [
      { slug: 'breeding-candidates', title: 'Tohumlanacak Hayvanlar' },
      { slug: 'bred-animals', title: 'Tohumlu ve Gebe Hayvanlar' },
    ],
  },
  {
    slug: 'pregnancy-checks',
    title: 'Gebelik Kontrolleri',
    singularTitle: 'Gebelik Kontrolü',
    group: 'Üreme',
    listEndpoint: '/breeding-events/pregnancy-checks',
    createEndpoint: '/breeding-events/pregnancy-checks',
    bulkEntryPath: '/pregnancy-checks/bulk',
    columns: [
      { key: 'dam_id', label: 'Hayvan', lookup: animals },
      { key: 'breeding_event_id', label: 'Aşım Kaydı', lookup: breedingEvents },
      { key: 'check_date', label: 'Kontrol Tarihi', date: true },
      { key: 'method_id', label: 'Yöntem', lookup: pregnancyCheckMethods },
      { key: 'result_id', label: 'Sonuç', lookup: pregnancyResults },
    ],
    fields: [
      { name: 'breeding_event_id', label: 'Aşım Kaydı (Tohumlanmış, Kontrol Bekleyen — varsa)', type: 'select', options: pendingBreedingEvents },
      { name: 'dam_id', label: 'Hayvan / Anne (Tohumlama kaydı yoksa doğrudan seçin)', type: 'select', options: animals },
      { name: 'sire_id', label: 'Baba / Boğa (Tohumlama kaydı yoksa — opsiyonel)', type: 'select', options: sires },
      { name: 'check_date', label: 'Kontrol / Atık Tarihi', type: 'date', required: true },
      { name: 'method_id', label: 'Kontrol Yöntemi', type: 'select', options: pregnancyCheckMethods, required: true },
      { name: 'result_id', label: 'Sonuç', type: 'select', options: pregnancyResults, required: true },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
    relatedReports: [
      { slug: 'pregnancy-check-results', title: 'Gebelik Kontrol Sonuçları ve Kayıplar' },
      { slug: 'bred-animals', title: 'Tohumlu ve Gebe Hayvanlar' },
    ],
  },
  {
    slug: 'health-events',
    title: 'Sağlık Olayları',
    singularTitle: 'Sağlık Olayı',
    group: 'Sağlık',
    listEndpoint: '/health-events',
    createEndpoint: '/health-events',
    bulkEntryPath: '/health-events/bulk',
    // 'diseases' zaten disease_id alanindan otomatik turetiliyor; medications
    // ve dosage-units artik fields'ta yok (ozel HealthEventForm kullaniyor),
    // bu yuzden burada EKlenmesi gerekiyor.
    relatedLookups: ['medications', 'dosage-units'],
    columns: [
      { key: 'animal_id', label: 'Hayvan', lookup: animals },
      { key: 'event_type_id', label: 'Tip', lookup: healthEventTypes },
      { key: 'event_date', label: 'Tarih', date: true },
      { key: 'medications', label: 'İlaçlar', format: formatHealthEventMedications },
      { key: 'cost', label: 'Maliyet (TL)', format: formatCurrencyTRY },
    ],
    // NOT: bu kaynagin girisi/duzenlemesi genel ResourceForm ile DEGIL,
    // ozel HealthEventForm bilesenle yapilir (bir olayda birden fazla ilac
    // girilebilmesi icin - bkz. components/HealthEventForm.tsx,
    // app/(app)/[resource]/new ve [resource]/[id] sayfalarindaki
    // 'health-events' ozel durumu). Asagidaki fields sadece liste/filtre
    // amaciyla var, forma beslenmiyor.
    fields: [
      { name: 'animal_id', label: 'Hayvan', type: 'select', options: animals, required: true },
      { name: 'event_type_id', label: 'Olay Tipi', type: 'select', options: healthEventTypes, required: true },
      { name: 'event_date', label: 'Tarih', type: 'date', required: true },
      { name: 'disease_id', label: 'Hastalık/Tanı', type: 'select', options: diseases },
      { name: 'veterinarian_note', label: 'Veteriner Notu', type: 'textarea' },
      { name: 'cost', label: 'Maliyet (TL)', type: 'decimal' },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
    relatedReports: [{ slug: 'withdrawal-periods', title: 'İlaç Arınma Süresi Devam Edenler' }],
  },
  {
    slug: 'medications',
    title: 'İlaçlar',
    singularTitle: 'İlaç',
    group: 'Sağlık',
    listEndpoint: '/health-events/medications',
    createEndpoint: '/health-events/medications',
    columns: [
      { key: 'name', label: 'Ad' },
      { key: 'active_ingredient', label: 'Etken Madde' },
      { key: 'medication_type_id', label: 'Tip', lookup: medicationTypes },
      { key: 'withdrawal_period_days', label: 'Arınma Süresi (gün)' },
    ],
    fields: [
      { name: 'name', label: 'Ad', type: 'text', required: true },
      { name: 'active_ingredient', label: 'Etken Madde', type: 'text' },
      { name: 'medication_type_id', label: 'Tip', type: 'select', options: medicationTypes, required: true },
      { name: 'withdrawal_period_days', label: 'Arınma Süresi (gün)', type: 'number', defaultValue: '0' },
    ],
  },
  {
    slug: 'feed-items',
    title: 'Yem Ürünleri',
    singularTitle: 'Yem Ürünü',
    group: 'Yem',
    listEndpoint: '/feed/items',
    createEndpoint: '/feed/items',
    columns: [
      { key: 'name', label: 'Ad' },
      { key: 'feed_type_id', label: 'Tip', lookup: feedTypes },
      { key: 'default_unit_id', label: 'Birim', lookup: feedUnits },
    ],
    fields: [
      { name: 'name', label: 'Ad', type: 'text', required: true },
      { name: 'feed_type_id', label: 'Yem Tipi', type: 'select', options: feedTypes, required: true },
      { name: 'default_unit_id', label: 'Birim', type: 'select', options: feedUnits, required: true },
    ],
  },
  {
    slug: 'feed-purchases',
    title: 'Yem Alımları',
    singularTitle: 'Yem Alımı',
    group: 'Yem',
    listEndpoint: '/feed/purchases',
    createEndpoint: '/feed/purchases',
    columns: [
      { key: 'feed_item_id', label: 'Yem Ürünü', lookup: feedItems },
      { key: 'purchase_date', label: 'Tarih', date: true },
      { key: 'quantity', label: 'Miktar', format: formatDecimalColumn },
      { key: 'total_cost', label: 'Toplam Maliyet (TL)', format: formatCurrencyTRY },
    ],
    fields: [
      { name: 'feed_item_id', label: 'Yem Ürünü', type: 'select', options: feedItems, required: true },
      { name: 'purchase_date', label: 'Tarih', type: 'date', required: true },
      { name: 'quantity', label: 'Miktar', type: 'decimal', required: true },
      { name: 'unit_id', label: 'Birim', type: 'select', options: feedUnits, required: true },
      { name: 'total_cost', label: 'Toplam Maliyet (TL)', type: 'decimal' },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
    relatedReports: [{ slug: 'feed-stock-status', title: 'Yem Stok Durumu' }],
  },
  {
    slug: 'buyers',
    title: 'Alıcılar',
    singularTitle: 'Alıcı',
    group: 'Satış',
    listEndpoint: '/sales/buyers',
    createEndpoint: '/sales/buyers',
    columns: [
      { key: 'name', label: 'Ad' },
      { key: 'phone', label: 'Telefon' },
      { key: 'tax_no', label: 'Vergi No' },
    ],
    fields: [
      { name: 'name', label: 'Ad', type: 'text', required: true },
      { name: 'phone', label: 'Telefon', type: 'text' },
      { name: 'tax_no', label: 'Vergi No', type: 'text' },
      { name: 'address', label: 'Adres', type: 'textarea' },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
  },
  {
    slug: 'sales',
    title: 'Satışlar',
    singularTitle: 'Satış',
    group: 'Satış',
    listEndpoint: '/sales',
    createEndpoint: '/sales',
    bulkEntryPath: '/sales/bulk',
    columns: [
      { key: 'animal_id', label: 'Hayvan', lookup: animals },
      { key: 'sale_date', label: 'Tarih', date: true },
      { key: 'buyer_id', label: 'Alıcı', lookup: buyers },
      { key: 'sale_type_id', label: 'Tip', lookup: saleTypes },
      { key: 'total_amount', label: 'Tutar (TL)', format: formatCurrencyTRY },
      { key: 'carcass_weight_kg', label: 'Randıman', format: formatDressingPercentage },
    ],
    fields: [
      { name: 'animal_id', label: 'Hayvan', type: 'select', options: animals, required: true },
      { name: 'sale_date', label: 'Tarih', type: 'date', required: true },
      { name: 'buyer_id', label: 'Alıcı', type: 'select', options: buyers, required: true },
      { name: 'sale_type_id', label: 'Satış Tipi', type: 'select', options: saleTypes, required: true },
      { name: 'sale_weight_kg', label: 'Canlı Ağırlık (kg)', type: 'decimal' },
      {
        name: 'carcass_weight_kg',
        label: 'Karkas Ağırlığı (kg) — sadece kesim satışlarında geçerli',
        type: 'decimal',
      },
      { name: 'total_amount', label: 'Toplam Tutar', type: 'decimal', required: true },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
  },
  {
    slug: 'deaths',
    title: 'Ölümler',
    singularTitle: 'Ölüm Kaydı',
    group: 'Ölüm',
    listEndpoint: '/deaths',
    createEndpoint: '/deaths',
    columns: [
      { key: 'animal_id', label: 'Hayvan', lookup: animals },
      { key: 'death_date', label: 'Tarih', date: true },
      { key: 'death_reason_id', label: 'Neden', lookup: deathReasons },
      { key: 'disposal_method_id', label: 'İmha Yöntemi', lookup: disposalMethods },
    ],
    fields: [
      { name: 'animal_id', label: 'Hayvan', type: 'select', options: animals, required: true },
      { name: 'death_date', label: 'Tarih', type: 'date', required: true },
      { name: 'death_reason_id', label: 'Ölüm Nedeni', type: 'select', options: deathReasons, required: true },
      { name: 'disposal_method_id', label: 'İmha Yöntemi', type: 'select', options: disposalMethods, required: true },
      { name: 'necropsy_performed', label: 'Otopsi Yapıldı mı', type: 'checkbox' },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
  },
  {
    slug: 'animal-evaluations',
    title: 'Hayvan Değerlendirmeleri',
    singularTitle: 'Değerlendirme Kaydı',
    group: 'Değerlendirme',
    listEndpoint: '/evaluations',
    createEndpoint: '/evaluations',
    columns: [
      { key: 'animal_id', label: 'Hayvan', lookup: animals },
      { key: 'evaluation_date', label: 'Tarih', date: true },
      { key: 'reason_id', label: 'Neden', lookup: evaluationReasons },
      { key: 'priority_id', label: 'Öncelik', lookup: evaluationPriorities },
    ],
    fields: [
      { name: 'animal_id', label: 'Hayvan', type: 'select', options: animals, required: true },
      { name: 'evaluation_date', label: 'Değerlendirme Tarihi', type: 'date', required: true },
      {
        name: 'reason_id',
        label: 'Neden (Sürüden Çıkarma ya da Damızlık Önerisi nedenleri tek listede)',
        type: 'select',
        options: evaluationReasons,
        required: true,
      },
      {
        name: 'priority_id',
        label: 'Öncelik — sadece Sürüden Çıkarma nedenlerinde geçerli',
        type: 'select',
        options: evaluationPriorities,
      },
      { name: 'note', label: 'Not', type: 'textarea' },
    ],
    relatedReports: [
      { slug: 'animal-evaluations', title: 'Hayvan Değerlendirmeleri Raporu' },
      { slug: 'herd-exits', title: 'Sürüden Çıkış Raporu' },
      { slug: 'breeding-recommendations', title: 'Damızlık Önerileri' },
    ],
  },
  {
    slug: 'general-expenses',
    title: 'Genel Giderler',
    singularTitle: 'Genel Gider',
    group: 'Genel Giderler',
    listEndpoint: '/expenses',
    createEndpoint: '/expenses',
    columns: [
      { key: 'expense_date', label: 'Tarih', date: true },
      { key: 'category_id', label: 'Kategori', lookup: expenseCategories },
      { key: 'amount', label: 'Tutar (TL)', format: formatCurrencyTRY },
      { key: 'note', label: 'Açıklama' },
    ],
    fields: [
      { name: 'expense_date', label: 'Tarih', type: 'date', required: true },
      { name: 'category_id', label: 'Kategori', type: 'select', options: expenseCategories, required: true },
      { name: 'amount', label: 'Tutar (TL)', type: 'decimal', required: true },
      { name: 'note', label: 'Açıklama', type: 'textarea' },
    ],
    relatedReports: [{ slug: 'monthly-expenses', title: 'Aylık Harcama Raporu' }],
  },
];

// --- Master Data (lookup) tablolarinin tam CRUD kaynaklari ---
// Hepsi ayni sekle sahip (code, name, is_active) oldugu icin elle 23 kez
// tekrar yazmak yerine kucuk bir tanim listesinden uretiliyor.
interface LookupResourceDef {
  slug: string;
  title: string;
  singularTitle: string;
  group: string;
  endpoint: string;
}

const lookupDefs: LookupResourceDef[] = [
  { slug: 'breeds', title: 'Irklar', singularTitle: 'Irk', group: 'Hayvanlar', endpoint: '/animals/breeds' },
  { slug: 'genders', title: 'Cinsiyetler', singularTitle: 'Cinsiyet', group: 'Hayvanlar', endpoint: '/animals/genders' },
  { slug: 'birth-types', title: 'Doğum Şekilleri', singularTitle: 'Doğum Şekli', group: 'Hayvanlar', endpoint: '/animals/birth-types' },
  { slug: 'litter-types', title: 'Doğum Tipleri', singularTitle: 'Doğum Tipi', group: 'Hayvanlar', endpoint: '/animals/litter-types' },
  { slug: 'horn-statuses', title: 'Boynuz Durumları', singularTitle: 'Boynuz Durumu', group: 'Hayvanlar', endpoint: '/animals/horn-statuses' },
  { slug: 'source-farms', title: 'Kaynak İşletmeler', singularTitle: 'Kaynak İşletme', group: 'Hayvanlar', endpoint: '/animals/source-farms' },
  { slug: 'entry-sources', title: 'Giriş Kaynakları', singularTitle: 'Giriş Kaynağı', group: 'Hayvanlar', endpoint: '/animals/entry-sources' },
  { slug: 'animal-statuses', title: 'Hayvan Statüleri', singularTitle: 'Statü', group: 'Hayvanlar', endpoint: '/animals/statuses' },
  { slug: 'death-reasons', title: 'Ölüm Nedenleri', singularTitle: 'Ölüm Nedeni', group: 'Hayvanlar', endpoint: '/animals/death-reasons' },
  { slug: 'pen-types', title: 'Padok Tipleri', singularTitle: 'Padok Tipi', group: 'Padoklar', endpoint: '/pens/pen-types' },
  { slug: 'pen-assignment-reasons', title: 'Padok Değişim Nedenleri', singularTitle: 'Değişim Nedeni', group: 'Padoklar', endpoint: '/pens/pen-assignment-reasons' },
  { slug: 'weighing-methods', title: 'Tartı Yöntemleri', singularTitle: 'Tartı Yöntemi', group: 'Tartı', endpoint: '/weight-records/weighing-methods' },
  { slug: 'service-methods', title: 'Aşım Yöntemleri', singularTitle: 'Aşım Yöntemi', group: 'Üreme', endpoint: '/breeding-events/service-methods' },
  { slug: 'pregnancy-check-methods', title: 'Gebelik Kontrol Yöntemleri', singularTitle: 'Kontrol Yöntemi', group: 'Üreme', endpoint: '/breeding-events/pregnancy-check-methods' },
  { slug: 'pregnancy-results', title: 'Gebelik Sonuçları', singularTitle: 'Sonuç', group: 'Üreme', endpoint: '/breeding-events/pregnancy-results' },
  { slug: 'health-event-types', title: 'Sağlık Olayı Tipleri', singularTitle: 'Olay Tipi', group: 'Sağlık', endpoint: '/health-events/event-types' },
  { slug: 'diseases', title: 'Hastalıklar', singularTitle: 'Hastalık', group: 'Sağlık', endpoint: '/health-events/diseases' },
  { slug: 'medication-types', title: 'İlaç Tipleri', singularTitle: 'İlaç Tipi', group: 'Sağlık', endpoint: '/health-events/medication-types' },
  { slug: 'dosage-units', title: 'Doz Birimleri', singularTitle: 'Doz Birimi', group: 'Sağlık', endpoint: '/health-events/dosage-units' },
  { slug: 'feed-types', title: 'Yem Tipleri', singularTitle: 'Yem Tipi', group: 'Yem', endpoint: '/feed/types' },
  { slug: 'feed-units', title: 'Yem Birimleri', singularTitle: 'Yem Birimi', group: 'Yem', endpoint: '/feed/units' },
  { slug: 'sale-types', title: 'Satış Tipleri', singularTitle: 'Satış Tipi', group: 'Satış', endpoint: '/sales/types' },
  { slug: 'disposal-methods', title: 'İmha Yöntemleri', singularTitle: 'İmha Yöntemi', group: 'Ölüm', endpoint: '/deaths/disposal-methods' },
  { slug: 'expense-categories', title: 'Gider Kategorileri', singularTitle: 'Gider Kategorisi', group: 'Genel Giderler', endpoint: '/expenses/categories' },
];

const lookupResources: ResourceConfig[] = lookupDefs.map((def) => ({
  slug: def.slug,
  title: def.title,
  singularTitle: def.singularTitle,
  group: def.group,
  listEndpoint: def.endpoint,
  createEndpoint: def.endpoint,
  columns: [
    { key: 'code', label: 'Kod' },
    { key: 'name', label: 'Ad' },
    { key: 'is_active', label: 'Aktif', boolean: true },
  ],
  fields: [
    { name: 'code', label: 'Kod', type: 'text', required: true },
    { name: 'name', label: 'Ad', type: 'text', required: true },
    { name: 'is_active', label: 'Aktif', type: 'checkbox', defaultValue: 'true' },
  ],
}));

export const resources: ResourceConfig[] = [...mainResources, ...lookupResources];

export function getResource(slug: string): ResourceConfig | undefined {
  return resources.find((r) => r.slug === slug);
}

/** Bu kaynağın veri girişi için ÖNCE var olması gereken tanım/referans
 * kayıtları (örn. Sağlık Olayı girmeden önce Hastalıklar/İlaçlar dolu
 * olmalı) - kullanıcı "bu bilgiyi nereden bulacağım" diye vakit
 * kaybetmesin diye giriş formunun üstünde hızlı link olarak gösterilir.
 * Çoğu alan zaten `type: 'select'` + `options.endpoint` taşıdığından bu
 * OTOMATİK türetilir (yeni bir kaynak eklendiğinde elle güncellenmesi
 * gerekmez); `relatedLookups` sadece fields'tan türetilemeyen özel form
 * durumları için bir EKtir, birincil kaynak değildir.
 *
 * 'animals' HARİÇ tutulur: neredeyse her formda bir animal_id alanı var,
 * bu da onu "tanım" değil uygulamanın ANA konusu yapar - zaten Hızlı
 * Erişim'de her zaman bir tık uzakta, her formda tekrar önermek gürültü
 * olurdu. */
const RELATED_LOOKUPS_EXCLUDED_SLUGS = new Set(['animals']);

export function getRelatedLookups(resource: ResourceConfig): { slug: string; title: string }[] {
  const matches = new Map<string, string>();
  for (const field of resource.fields) {
    if (field.type !== 'select' || !field.options) continue;
    const target = resources.find(
      (r) => r.listEndpoint === field.options!.endpoint && r.slug !== resource.slug && !RELATED_LOOKUPS_EXCLUDED_SLUGS.has(r.slug)
    );
    if (target) matches.set(target.slug, target.title);
  }
  for (const slug of resource.relatedLookups ?? []) {
    const target = resources.find((r) => r.slug === slug);
    if (target) matches.set(target.slug, target.title);
  }
  return Array.from(matches, ([slug, title]) => ({ slug, title }));
}

function groupBy(list: ResourceConfig[]): { group: string; items: ResourceConfig[] }[] {
  const groups: { group: string; items: ResourceConfig[] }[] = [];
  for (const resource of list) {
    let bucket = groups.find((g) => g.group === resource.group);
    if (!bucket) {
      bucket = { group: resource.group, items: [] };
      groups.push(bucket);
    }
    bucket.items.push(resource);
  }
  return groups;
}

export function groupedResources(): { group: string; items: ResourceConfig[] }[] {
  return groupBy(resources);
}

/** Sidebar'ın "Ana Kayıtlar" bölümü için - sadece asıl veri kayıt ekranları
 * (Hayvanlar, Aşım Kayıtları vb.), tanım/lookup tabloları HARİÇ. */
export function groupedMainResources(): { group: string; items: ResourceConfig[] }[] {
  return groupBy(mainResources);
}

/** Sidebar'ın kapalı başlayan "Tanımlar" akordeonu için - sadece kod/ad/aktif
 * şeklindeki lookup tabloları (Irklar, Doz Birimleri vb.), grup başına. */
export function groupedLookupResources(): { group: string; items: ResourceConfig[] }[] {
  return groupBy(lookupResources);
}

/** Sahada en sık kullanılan veri giriş ekranlarına (+ raporlar hub'ına) menüde üstte, tek listede hızlı erişim. */
interface QuickAccessDef {
  href: string;
  label: string;
  /** Verilirse, bu resource kaydı yoksa öğe listeden düşer (link kopmasın diye). */
  resourceSlug?: string;
}

const quickAccessDefs: QuickAccessDef[] = [
  { href: '/', label: 'Ana Sayfa' },
  { href: '/dashboard', label: 'Günlük Özet' },
  { href: '/animals', label: 'Hayvanlar', resourceSlug: 'animals' },
  { href: '/breeding-events', label: 'Aşım/Tohumlama Kayıtları', resourceSlug: 'breeding-events' },
  { href: '/pregnancy-checks', label: 'Gebelik Kontrolleri', resourceSlug: 'pregnancy-checks' },
  { href: '/weight-records', label: 'Tartılar', resourceSlug: 'weight-records' },
  { href: '/pen-assignments', label: 'Padok Atamaları', resourceSlug: 'pen-assignments' },
  { href: '/pen-rations', label: 'Padok Rasyonları' },
  { href: '/health-events', label: 'Sağlık Olayları', resourceSlug: 'health-events' },
  { href: '/animal-evaluations', label: 'Hayvan Değerlendirmeleri', resourceSlug: 'animal-evaluations' },
  { href: '/reports', label: 'Raporlar' },
];

export function quickAccessResources(): { href: string; label: string }[] {
  return quickAccessDefs.filter((item) => !item.resourceSlug || getResource(item.resourceSlug) !== undefined);
}
