"""Raporlama (analiz) katmani sema tanimlari.

Anayasa m.2: Veri Girisi ile Analiz/Raporlama kesin olarak ayrilir. Bu
semalar hicbir ORM modeline (Create/Read ciftine) karsilik gelmez; servis
katmaninda birden fazla modul (Animal, Breeding, Pen) birlestirilerek elle
insa edilen, salt-okunur turetilmis goruntulerdir (Anayasa m.4/m.5).
"""

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class AnimalEvaluationReportRead(BaseModel):
    id: int
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    evaluation_date: date
    direction_name: str
    reason_name: str
    priority_name: str | None = None
    note: str | None = None


class BreedingRecommendationRead(BaseModel):
    id: int
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    evaluation_date: date
    reason_name: str
    note: str | None = None


class HerdExitRead(BaseModel):
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    exit_type: str
    exit_date: date
    exit_age_months: int | None = None
    exit_age_days: int | None = None
    exit_age_remainder_days: int | None = None
    herd_tenure_days: int | None = None
    # Bu hayvana ait, cikistan ONCE girilmis TUM "Suruden Cikarma" yonlu
    # degerlendirmeler - tarih sirasiyla tek metinde birlestirilir (bkz.
    # list_death_losses'taki reason_breakdown deseni).
    culling_evaluation_reasons: str | None = None
    last_evaluation_date: date | None = None
    # Son degerlendirme ile fiili cikis arasindaki gun farki - "karar-
    # uygulama gecikmesi": bekleme surecinin ne kadar uzadigini gosterir.
    decision_to_exit_days: int | None = None


class BreedingCandidateRead(BaseModel):
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    birth_date: date | None = None
    age_months: int | None = None
    age_days: int | None = None
    age_remainder_days: int | None = None
    reason: str
    # Makine-okunabilir sabit deger: "candidate_new" | "candidate_postpartum"
    # | "open" - frontend'in gorunum metnine (reason) gore degil buna gore
    # mantik kurmasi icin (bkz. reports/service.py _BREEDING_CANDIDATE_REASONS).
    reason_code: str
    last_calving_date: date | None = None
    # Yalnizca reason="Tekrar Kızgınlık / Boş" satirlarinda dolu.
    last_service_date: date | None = None
    # "Bekleme Süresi" - HER reason'da dolar: "Boş Çıkan" ve "Tohumlanacak
    # (Doğum Sonrası)"/"Post Partum"da bir onceki gebeligin sonlanma
    # tarihinden (son dogum veya atik/olu dogum; hic yoksa son tohumlama
    # tarihinden), "İlk Tohumlama"da tohumlanabilir yasa (12 ay) girdigi
    # tarihten bu yana gecen gun (bkz. reports/service.py list_breeding_candidates).
    days_open: int | None = None
    # Yalnizca reason="Tekrar Kızgınlık / Boş" satirlarinda dolu.
    service_method_name: str | None = None
    # Hayvanin son dogumundan (hic dogurmadiysa girisinden) bu yana kac
    # kez tohumlandigi - fertilite sorunlarini gormek icin (bkz.
    # _service_attempt_count). "İlk Tohumlama"/"Doğum Sonrası" satirlarinda
    # 0'dir (henuz hic denenmedi).
    service_attempt_count: int = 0
    # true ise: bu hayvan, bu tohumlamadan ONCE ayni ureme dongusunde baska
    # bir tohumlamada "Gebe" olarak onaylanmisti - yeni tohumlama o
    # gebeligin artik gecerli olmadigini ima eder (bkz.
    # _returned_from_pregnancy). Sistem SEBEBI (dusuk mu, yanlis giris mi)
    # TAHMIN ETMEZ, sadece celiskiyi gorunur kilar.
    returned_from_pregnancy: bool = False
    # Bir onceki gebelik canli dogum yerine Atik veya Olu Dogum ile sonlandiysa
    # ("Atık" | "Ölü Doğum") raporlarda gorsel ayrim icin dolar; aksi halde None.
    previous_pregnancy_loss: str | None = None
    # En son gebelik kontrolune girilen not (PregnancyCheck.note) - orn.
    # returned_from_pregnancy'nin sebebini kullanicinin elle acikladigi yer.
    note: str | None = None


class CalvingRead(BaseModel):
    animal_id: uuid.UUID | None = None
    tag_number: str
    name: str | None = None
    birth_date: date
    gender_name: str | None = None
    birth_type_name: str | None = None
    is_difficult_birth: bool = False
    is_pregnancy_loss: bool = False
    event_group: str = "1. Canlı Doğumlar"
    litter_type_name: str | None = None
    birth_weight_kg: Decimal | None = None
    mother_id: uuid.UUID | None = None
    mother_tag_number: str | None = None
    father_sire_name: str | None = None
    # Buzaginin GUNCEL statusu (Aktif/Satildi/Oldu/vb.) veya gebelik kaybi
    # durumunda "Ölü Doğum" / "Atık".
    status_name: str
    note: str | None = None


class CalfLossAnalysisRead(BaseModel):
    """Buzağı Kaybı Analizi - bkz. reports/service.py list_calf_loss_analysis
    ve _calf_loss_category. outcome_category hiçbir yerde SAKLANMAZ, doğum
    tipi + (varsa) ölüm tarihinden rapor anında türetilir."""

    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    birth_date: date
    breed_name: str | None = None
    gender_name: str
    litter_type_name: str | None = None
    mother_tag_number: str | None = None
    father_sire_name: str | None = None
    # "Ölü Doğum" | "0-48 Saat" | "3-30 Gün" | "31-60 Gün" | "61 Gün-Sütten
    # Kesim" | "Sütten Kesim Sonrası" | "Sütten Kesildi" | "Büyüme Döneminde"
    outcome_category: str
    death_date: date | None = None
    death_reason_name: str | None = None


class OffspringByMotherRead(BaseModel):
    mother_id: uuid.UUID
    mother_tag_number: str
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    birth_date: date
    gender_name: str
    status_name: str


class OffspringBySireRead(BaseModel):
    sire_id: int
    # Kimlik gosterim onceligi (frontend'de birlestirilir): kupe no
    # (suruye ait bogaysa) -> registry_no (soy kutugu kayit no, dis
    # kaynakli bogalarda girilmis olabilir) -> hicbiri yoksa sire_id
    # (sistemin ic kayit no'su) - hicbiri uydurma degildir, zaten var
    # olan bir facttir, sadece gosterim onceligi degisir.
    sire_tag_number: str | None = None
    sire_registry_no: str | None = None
    sire_name: str
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    birth_date: date
    gender_name: str
    mother_tag_number: str | None = None
    status_name: str


class MotherPerformanceRead(BaseModel):
    mother_id: uuid.UUID
    mother_tag_number: str
    offspring_count: int
    female_count: int
    male_count: int
    # En az iki tartisi olan yavrularin ortalamasi - omur boyu (tarih
    # araligi olmadan) gunluk canli agirlik artisi (ADG). Hicbir yavrunun
    # yeterli tartisi yoksa None.
    avg_daily_gain_kg: float | None = None
    # asagidaki uc alan birbirinden turetilebilir (alive+died=offspring,
    # loss_rate=died/offspring*100) ama ucu de ACIKCA tasinir - kullanici
    # geri bildirimi: sadece yuzde (loss_rate) yeterli degildi, ham
    # sayilari (kac tanesi hayatta, kac tanesi oldu) da gormek istedi.
    alive_count: int
    died_count: int
    loss_rate: float | None = None


class SirePerformanceRead(BaseModel):
    sire_id: int
    # Kimlik gosterim onceligi (bkz. OffspringBySireRead ile aynı mantık).
    sire_tag_number: str | None = None
    sire_registry_no: str | None = None
    sire_name: str
    offspring_count: int
    female_count: int
    male_count: int
    avg_daily_gain_kg: float | None = None
    alive_count: int
    died_count: int
    loss_rate: float | None = None


class DeathLossReportRead(BaseModel):
    age_group: str
    death_count: int
    reason_breakdown: str
    current_active_count: int
    loss_rate: float | None = None
    # true ise bu satir buzagi+yetiskin gruplarinin BIRLESIK toplamidir -
    # dashboard'daki "Yillik Kayip Orani" (tum sürü icin tek bir oran) ile
    # dogrudan karsilastirilabilsin diye (bkz. list_death_losses).
    is_summary: bool = False


class CalvingIntervalRead(BaseModel):
    is_summary: bool = False
    animal_id: uuid.UUID | None = None
    tag_number: str
    name: str | None = None
    previous_calving_date: date | None = None
    last_calving_date: date | None = None
    interval_days: int
    calving_count: int
    is_valid_interval: bool = True
    status_note: str | None = None


class FeedConsumptionRead(BaseModel):
    pen_code: str
    pen_name: str
    feed_item_name: str
    feed_type_name: str
    total_quantity_kg: float
    # Rasyonun bu aralikta fiilen uygulandigi (padogun dolu oldugu) gun
    # sayisi - eski "dagitim sayisi"nin karsiligi (bkz. models.py PenRation).
    active_days: int


class DailyRationCostRead(BaseModel):
    is_summary: bool = False
    pen_code: str
    pen_name: str
    # Guncel (as_of_date itibariyla) padoktaki yetiskin/buzagi sayisi -
    # RationItem.scope'a gore hangi kalemin kime uygulandigini gostermek
    # icin baglam saglar (bkz. reports/service.py list_daily_ration_cost).
    adult_count: int
    calf_count: int
    daily_cost_try: Decimal


class MixerBatchRead(BaseModel):
    pen_code: str
    pen_name: str
    feed_item_name: str
    # Bu kalemin padoktaki HANGI yas grubuna uygulandigi (bkz.
    # RationItemScope) - animal_count'un neden o sayi ciktigini seffaf
    # gosterir.
    scope_name: str
    animal_count: int
    daily_quantity_per_animal: Decimal
    unit_name: str
    # Mikser icin hazirlanmasi gereken TOPLAM miktar (kg) - hayvan basina
    # miktar x guncel (scope'a gore filtrelenmis) hayvan sayisi (bkz.
    # reports/service.py list_mixer_batch).
    total_quantity_kg: float


class FeedStockRunwayRead(BaseModel):
    is_summary: bool = False
    feed_item_name: str
    feed_type_name: str
    stock_kg: float
    # Guncel (aktif rasyonlardan turetilen, as_of_date itibariyla) toplam
    # gunluk tuketim hizi - gecmis ortalama DEGIL, "su an bu hizda gidilirse"
    # varsayimidir (bkz. list_feed_stock_runway docstring'i).
    daily_consumption_kg: float
    days_remaining: int | None = None
    estimated_depletion_date: date | None = None


class FeedStockStatusRead(BaseModel):
    feed_item_name: str
    feed_type_name: str
    total_purchased_kg: float
    total_consumed_kg: float
    stock_kg: float
    avg_cost_per_kg_try: float | None = None
    stock_value_try: Decimal | None = None


class HerdFlowReportRead(BaseModel):
    category: str
    direction: str
    # Makine-okunabilir sabit deger: "IN" | "OUT" | "NET" - frontend'in
    # gorunum metnine (direction) gore degil buna gore mantik kurmasi icin
    # (bkz. reports/service.py list_herd_flow).
    direction_code: str
    count: int


class SalesReportRead(BaseModel):
    buyer_name: str
    # Kalem tipe gore de bolunuyor - "Canli Satis"/"Kesim Icin Satis"/
    # "Damizlik Satis" birbirinden cok farkli fiyatlama mantigina sahip
    # (bkz. list_sales_report dokumantasyonu), tek bir alici altinda
    # karistirilirsa kg basina fiyat ortalamasi anlamsizlasir.
    sale_type_name: str
    sale_count: int
    total_revenue: Decimal
    average_sale_amount: float
    total_live_weight_kg: Decimal
    average_price_per_live_kg: float | None = None
    total_carcass_weight_kg: Decimal
    average_price_per_carcass_kg: float | None = None
    # Sadece HEM canli HEM karkas agirligi girilmis satislardan (kesim
    # satislarinda ikisi de bilinebilir) - randiman: karkas/canli * 100.
    average_dressing_percentage: float | None = None


class WeightGainRead(BaseModel):
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    first_weigh_date: date
    first_weight_kg: Decimal
    last_weigh_date: date
    last_weight_kg: Decimal
    days_between: int
    weight_gain_kg: Decimal
    average_daily_gain_kg: float
    note: str | None = None


class HealthEventReportRead(BaseModel):
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    event_date: date
    event_type_name: str
    is_illness: bool
    disease_name: str | None = None
    medications: str | None = None
    veterinarian_note: str | None = None


class PregnancyCheckResultRead(BaseModel):
    breeding_event_id: int | None = None
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    service_date: date | None = None
    check_date: date
    method_name: str
    result_name: str
    is_suspicious: bool
    is_pregnancy_loss: bool = False
    note: str | None = None


class BreedingPerformanceRead(BaseModel):
    source_type: str
    source_label: str
    service_count: int
    pregnant_count: int
    open_count: int
    suspicious_count: int
    pending_count: int
    pregnancy_rate: float | None = None


class BredAnimalRead(BaseModel):
    breeding_event_id: int
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    service_date: date
    # Baba adayi TEK metinde ozetlenir (dogal asimda hayvan, suni
    # tohumlamada sperma partisi+boga) - yontemi (Dogal Asim/Suni
    # Tohumlama) zaten bu etiketten anlasilir, ayrica bir alan gerekmez
    # (bkz. service.py _breeding_event_sire_label).
    sire_label: str
    days_since_service: int
    check_status: str
    pregnancy_check_due: bool
    # service_date + GESTATION_DAYS - kontrol sonucu (Gebe) onaylanmis
    # olsun olmasin HER zaman hesaplanir (henuz onaylanmamis satirlarda
    # "tahmini", Gebe satirlarda kesinlesmis bir projeksiyon).
    expected_calving_date: date
    days_until_calving: int
    # Hayvanin son dogumundan (hic dogurmadiysa girisinden) bu yana, bu
    # dahil, kacinci tohumlama denemesi oldugu (bkz. _service_attempt_count).
    service_attempt_count: int = 1
    # true ise: bu tohumlamadan ONCE ayni ureme dongusunde baska bir
    # tohumlamada "Gebe" onayi vardi (bkz. BreedingCandidateRead'deki
    # ayni alanin aciklamasi / _returned_from_pregnancy).
    returned_from_pregnancy: bool = False
    # Bir onceki gebelik canli dogum yerine Atik veya Olu Dogum ile sonlandiysa
    # ("Atık" | "Ölü Doğum") raporlarda gorsel ayrim icin dolar; aksi halde None.
    previous_pregnancy_loss: str | None = None
    note: str | None = None


class WithdrawalPeriodRead(BaseModel):
    animal_id: uuid.UUID
    tag_number: str
    medication_name: str
    event_date: date
    withdrawal_end_date: date
    days_remaining: int


class YoungAnimalRead(BaseModel):
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    gender_name: str
    breed_name: str | None = None
    birth_type_name: str | None = None
    status_name: str | None = None
    entry_value: Decimal | None = None
    birth_date: date | None = None
    age_months: int | None = None
    age_days: int | None = None
    age_remainder_days: int | None = None
    mother_tag_number: str | None = None
    father_sire_name: str | None = None
    note: str | None = None


class PenOccupancyRead(BaseModel):
    pen_id: int
    code: str
    name: str
    capacity: int | None = None
    current_count: int
    occupancy_rate: float | None = None


class HerdInventoryRead(BaseModel):
    total_active: int
    by_status: dict[str, int]
    female_active: int
    male_active: int
    calves_count: int
    heifers_steers_count: int
    breeding_age_female_count: int
    adult_male_count: int


class HerdStatusSummaryRead(BaseModel):
    category: str
    count: int
    # 0: ust seviye yas kovasi (Buzagi/Duve-Tosun/Dogurgan Disi/Yetiskin
    # Erkek/Toplam Aktif) - 1: "Dogurgan Yastaki Disi" alti ureme
    # alt-durumu (frontend'in girinti vermesi icin).
    level: int = 0
    # true ise: bu satir bir ara/genel toplamdir (Dogurgan Yastaki Disi,
    # Toplam Aktif) - frontend'in kalin gostermesi icin.
    is_total: bool = False


class PenEfficiencyRead(BaseModel):
    pen_id: int
    code: str
    name: str
    total_feed_quantity_kg: float
    total_feed_cost_try: Decimal
    total_feed_cost_usd: Decimal
    total_weight_gain_kg: Decimal
    feed_conversion_ratio: float | None = None
    cost_per_kg_gain_try: float | None = None
    cost_per_kg_gain_usd: float | None = None


class AnimalProfitabilityRead(BaseModel):
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    outcome: str
    outcome_date: date
    entry_value_try: Decimal | None = None
    health_cost_try: Decimal
    feed_cost_try: Decimal
    total_cost_try: Decimal
    total_cost_usd: Decimal
    revenue_try: Decimal | None = None
    revenue_usd: Decimal | None = None
    profit_try: Decimal
    profit_usd: Decimal


class HerdCostSummaryRead(BaseModel):
    category: str
    # Makine-okunabilir sabit deger - frontend'in gorunum metnine (category)
    # gore degil buna gore mantik kurmasi icin (bkz. reports/service.py
    # list_herd_cost_summary).
    category_code: str
    amount_try: Decimal
    amount_usd: Decimal


class GeneralExpenseDetailRead(BaseModel):
    """Aylık Harcama Raporu'nun detay listesi - list_monthly_expense_detail
    ile aynı tarih aralığındaki GeneralExpense kayıtlarını, kategori adı
    çözümlenmiş olarak döner."""

    id: int
    expense_date: date
    category_name: str
    amount: Decimal
    note: str | None = None


class AnimalMarketValueRead(BaseModel):
    animal_id: uuid.UUID
    tag_number: str
    name: str | None = None
    gender_name: str
    age_months: int | None = None
    age_days: int | None = None
    age_remainder_days: int | None = None
    amount_try: Decimal
    amount_usd: Decimal
    # Girişteki (alım/doğum) değer - AnimalValuationRead.entry_value_* ile
    # AYNI mantık (bkz. o sınıfın docstring'i): USD karşılığı GÜNCEL değil,
    # o hayvanın kendi giriş tarihindeki TCMB kuruyla sabit bir referans
    # noktası olarak türetilir. Sürü özet kutusunda "Toplam Edinme Değeri"
    # ile "Toplam Tahmini Piyasa Değeri"ni karşılaştırmak için (client-side
    # toplanır, bkz. HerdAnimalValueTable.tsx).
    entry_value_try: Decimal | None = None
    entry_value_usd: Decimal | None = None
    # True: Satin Alma (gercek nakit odendi, entry_value_* bir MALIYET).
    # False: Dogum (hicbir nakit odenmedi, entry_value_* organik bir
    # baslangic degerlendirmesi). Sürü özet kutusundaki "Toplam Edinme
    # Değeri" SADECE is_purchase=True satirlari toplar (bkz.
    # HerdAnimalValueTable.tsx) - dogan bir buzagi icin "giris degerine
    # gore ne kadar buyudu" sormak anlamsizdir, cunku netlenecek gercek
    # bir maliyet yoktur; buzaginin TAMAMI "Toplam Tahmini Piyasa
    # Degeri"nde (is_purchase filtresi olmadan, TÜM hayvanlar) zaten var,
    # bu da farki dogru sekilde saf kazanc olarak yansitir.
    is_purchase: bool
    # "market_estimate" (büyüme çıpalarından interpolasyon) | "cost_basis"
    # (maliyet-bazlı defter değeri) - hangi rakamın gerçek piyasa gözlemine
    # mi yoksa harcama kaydına mı dayandığını gizlemeden gösterir.
    source_code: str
    # "BUYUME" (henüz Demirbaşa geçmemiş) | "GEBE" | "BOS" (olgun dişi,
    # güncel tohumlama döngüsü durumu) | "OLGUN" (olgun erkek/boğa) -
    # hangi değerleme kovasının kullanıldığını source_code'dan bağımsız
    # olarak açıklar (bkz. reports/service.py _valuation_status_code_ctx).
    status_code: str


class AnimalValuationRead(BaseModel):
    """Hayvan Profili sayfasindaki 'ne kadara aldik, bugun ne degerde'
    karsilastirmasi icin - Anayasa m.5: entry_value_usd, giris tarihindeki
    (GUNCEL degil) TCMB kuruyla sabit bir referans noktasi olarak
    turetilir; current_value_* ise list_herd_animal_market_values ile
    AYNI mantikla (bkz. _estimated_market_value_usd_try_ctx) o anki
    tahmini piyasa degeridir."""

    entry_value_try: Decimal | None = None
    # Giris tarihindeki TCMB kuruyla - GUNCEL kur DEGIL, sabit bir
    # karsilastirma noktasi (bkz. sinif docstring'i).
    entry_value_usd: Decimal | None = None
    current_value_try: Decimal
    current_value_usd: Decimal
    current_value_source_code: str
    current_value_status_code: str
    as_of_date: date | None = None
    is_frozen: bool = False
    frozen_reason: str | None = None


class HerdProfitLossRead(BaseModel):
    """'Sürü Kâr/Zarar Raporu' - [start_date, end_date] için sürünün
    özkaynak değişimini iki katmanda özetler (bkz. reports/service.py
    get_herd_profit_loss docstring'i, tam hesap mantığı için).

    1) Piyasa Değeri Köprüsü (opening_value_* ... closing_value_*):
    tamamı PİYASA DEĞERİ ile, Dönem Başı'ndan Dönem Sonu'na kalem kalem
    geçiş - births/purchases/revaluation/death_loss/sold_value.

    2) Ekonomik Sonuç (net_result_*): KARIŞIK bazlar - sale_revenue/
    purchase_cost NAKİT, feed_cost/health_cost MALİYET, geri kalanı (1)'in
    net değişimi (value_bridge_net_*) - hepsi birleşip TEK bir "sermaye
    büyüdü mü küçüldü mü" cevabı verir."""

    start_date: date
    end_date: date

    # --- Piyasa Değeri Köprüsü (tamamı piyasa değeri) ---
    opening_value_try: Decimal
    opening_value_usd: Decimal
    births_value_try: Decimal
    births_value_usd: Decimal
    # Doğum Kârı kırılımı: births_cost = annenin gebelik penceresindeki
    # yem payı (MALİYET), births_profit = births_value - births_cost.
    # births_value'nun bir ALT KIRILIMIDIR, ayrıca çıkarılan bir maliyet
    # DEĞİLDİR (bkz. service.py docstring - çift sayım uyarısı).
    births_cost_try: Decimal
    births_cost_usd: Decimal
    births_profit_try: Decimal
    births_profit_usd: Decimal
    births_count: int
    purchases_value_try: Decimal
    purchases_value_usd: Decimal
    purchases_count: int
    # Dönem sonunda yaşayan hayvanların, kendi referans noktasından (hayatta
    # kalanlarda dönem başı değeri, dönem içinde girenlerde giriş değeri)
    # bugüne değer değişimi - büyüme/olgunlaşma/durum geçişi (GEBE->BOŞ vb.)
    # dahil, tek bir net kalemde.
    revaluation_try: Decimal
    revaluation_usd: Decimal
    death_loss_try: Decimal
    death_loss_usd: Decimal
    death_count: int
    sold_value_try: Decimal
    sold_value_usd: Decimal
    sold_count: int
    closing_value_try: Decimal
    closing_value_usd: Decimal
    # = closing - opening (yukarıdaki ara kalemlerin toplamı ile eşleşir).
    value_bridge_net_try: Decimal
    value_bridge_net_usd: Decimal

    # --- Ekonomik Sonuç (karışık bazlar) ---
    sale_revenue_try: Decimal
    sale_revenue_usd: Decimal
    purchase_cost_try: Decimal
    purchase_cost_usd: Decimal
    feed_cost_try: Decimal
    feed_cost_usd: Decimal
    health_cost_try: Decimal
    health_cost_usd: Decimal
    general_expense_try: Decimal
    general_expense_usd: Decimal
    net_result_try: Decimal
    net_result_usd: Decimal


class GeneticCompositionRead(BaseModel):
    """bkz. reports/service.py list_genetic_composition. composition_text,
    soy agacindan turetilen irk yuzdelerini tek bir okunur metinde
    birlestirir (orn. "Angus %25, Hereford %25, Şarole %50, Belirsiz
    %25") - reason_breakdown gibi diger raporlardaki metin-ozet
    sutunlariyla ayni desen."""

    animal_id: uuid.UUID
    tag_number: str
    birth_date: date | None = None
    composition_text: str


class DashboardSummaryRead(BaseModel):
    active_animal_count: int
    breeding_candidate_count: int
    pregnancy_check_due_count: int
    pregnant_count: int
    repeat_breeder_count: int
    calves_count: int
    heifers_steers_count: int
    pen_occupancy_rate: float | None = None
    average_calving_interval_days: float | None = None
    annual_loss_rate: float | None = None
    # Son 12 ayda dogan ve kaderi kesinlesmis (hala buyume doneminde
    # olmayan) buzagilardan sutten kesilenlerin, o buzagilarin annelerine
    # (tekil dam sayisina) orani x100 - bkz. list_calf_loss_analysis.
    weaning_rate_per_100_cows: float | None = None
    weaned_calf_count: int = 0
    weaning_dam_count: int = 0


class DailyOverviewRead(BaseModel):
    """Gunluk Ozet (/dashboard) sayfasi icin tek birlesik veri paketi.
    7 ayri HTTP istegi yerine tek sorgu oturumunda her bileseni YALNIZCA
    1 kez hesaplar (mukerrer sorgulari onler). Agir yillik KPI'lar
    (include_kpis=False iken) istenmedikce hic hesaplanmaz."""

    inventory: HerdInventoryRead
    herd_status_summary: list[HerdStatusSummaryRead]
    pen_occupancy: list[PenOccupancyRead]
    breeding_candidates: list[BreedingCandidateRead]
    bred_animals: list[BredAnimalRead]
    withdrawal_periods: list[WithdrawalPeriodRead]
    pen_occupancy_rate: float | None = None
    average_calving_interval_days: float | None = None
    annual_loss_rate: float | None = None
    weaning_rate_per_100_cows: float | None = None
    weaned_calf_count: int = 0
    weaning_dam_count: int = 0
