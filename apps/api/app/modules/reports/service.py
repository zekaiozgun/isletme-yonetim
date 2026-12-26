"""Raporlama servis katmani.

Anayasa m.5: tum hesaplamalar (yas, gun farki, beklenen dogum tarihi vb.)
istek aninda burada turetilir, hicbir yerde saklanmaz. Anayasa m.7/m.8
geregi ayri bir "dogum/calving" event tablosu yoktur - bir hayvanin
dogurup dogurmadigi, kendisine mother_id ile bagli baska bir Animal
kaydinin (buzaginin) var olup olmadigina bakilarak turetilir.

Her aktif disi hayvan, su bes durumdan TAM OLARAK BIRINE duser (cakisma
yoktur, bkz. asagidaki _classify_female):
  1) Hic tohumlanmamis + yas >= BREEDING_AGE_MONTHS  -> Tohumlanacak (ilk)
  2) Son dogumu son tohumlamasindan sonra + gun farki >= POSTPARTUM_WAIT_DAYS
     -> Tohumlanacak (dogum sonrasi)
  3) Aktif tohumlama dongusu, kontrol yok ya da SUPHELI -> Tohumlu (bekliyor)
  4) Aktif tohumlama dongusu, sonuc GEBE -> Gebe (+ Tohumlu listesinde de gorunur)
  5) Aktif tohumlama dongusu, sonuc BOS -> Tekrar Kizginlik / Bos Cikan
     (+ Tohumlanacak Hayvanlar listesinde de gorunur - tekrar tohumlanmasi gereken bir hayvan)
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased, joinedload

from app.core.date_utils import add_months, full_months_between, remaining_days_after_months, today_istanbul
from app.core.exceptions import NotFoundError
from app.core.lookup_helpers import get_lookup_by_code
from app.modules.animal import service as animal_service
from app.modules.animal.lookups import AnimalStatus, Breed, EntrySource, Gender
from app.modules.animal.models import Animal
from app.modules.breeding.lookups import PregnancyResult
from app.modules.breeding.models import BreedingEvent, PregnancyCheck
from app.modules.genetic_resource.models import SemenBatch, Sire
from app.modules.death.models import Death
from app.modules.evaluation.lookups import EvaluationDirection
from app.modules.evaluation.models import AnimalEvaluation, EvaluationReason
from app.modules.expense.models import GeneralExpense
from app.modules.feed.models import FeedItem, FeedPurchase, PenRation, RationItem
from app.modules.fx import service as fx_service
from app.modules.health.models import HealthEvent, HealthEventMedication
from app.modules.sale.lookups import SaleType
from app.modules.sale.models import Sale
from app.modules.valuation.models import GrowthValuationCheckpoint
from app.modules.weight.models import WeightRecord
from app.modules.pen.models import Pen, PenAssignment
from app.modules.reports.schemas import (
    AnimalEvaluationReportRead,
    AnimalMarketValueRead,
    AnimalProfitabilityRead,
    AnimalValuationRead,
    BredAnimalRead,
    BreedingCandidateRead,
    BreedingPerformanceRead,
    BreedingRecommendationRead,
    CalfLossAnalysisRead,
    CalvingIntervalRead,
    CalvingRead,
    DailyOverviewRead,
    DailyRationCostRead,
    DashboardSummaryRead,
    DeathLossReportRead,
    GeneralExpenseDetailRead,
    FeedConsumptionRead,
    FeedStockRunwayRead,
    FeedStockStatusRead,
    GeneticCompositionRead,
    HealthEventReportRead,
    HerdCostSummaryRead,
    HerdExitRead,
    HerdFlowReportRead,
    HerdInventoryRead,
    HerdProfitLossRead,
    HerdStatusSummaryRead,
    MixerBatchRead,
    MotherPerformanceRead,
    OffspringByMotherRead,
    OffspringBySireRead,
    PenEfficiencyRead,
    PenOccupancyRead,
    PregnancyCheckResultRead,
    SalesReportRead,
    SirePerformanceRead,
    WeightGainRead,
    WithdrawalPeriodRead,
    YoungAnimalRead,
)

FEMALE_GENDER_CODE = "DISI"
MALE_GENDER_CODE = "ERKEK"
ACTIVE_STATUS_CODE = "AKTIF"
CANCELLED_STATUS_CODE = "HATALI_GIRIS"
PREGNANCY_LOSS_RESULT_CODE = "ATIK"
STILLBIRTH_RESULT_CODE = "OLU_DOGUM"
PREGNANCY_LOSS_RESULT_CODES = (PREGNANCY_LOSS_RESULT_CODE, STILLBIRTH_RESULT_CODE)
DIFFICULT_BIRTH_TYPE_CODE = "GUC"
TWIN_BIRTH_WINDOW_DAYS = 3
MIN_VALID_CALVING_INTERVAL_DAYS = 280
ILLNESS_EVENT_TYPE_CODE = "HASTALIK_BILDIRIMI"
FEED_TON_UNIT_CODE = "TON"
FEED_GRAM_UNIT_CODE = "GR"
CULLING_DIRECTION_CODE = "SURUDEN_CIKARMA"
BREEDING_DIRECTION_CODE = "DAMIZLIK_ONERISI"
# Kullanici tarafindan SONRADAN eklenmis bir satis tipi (seed'de yok) -
# normal kesimden AYRI: zorunlu kesimin degeri saglikli bir hayvaninki gibi
# olmadigindan ekonomik kayip olarak da izlenir (bkz. list_death_losses).
FORCED_SLAUGHTER_SALE_TYPE_CODE = "ZORUNLU"


def _to_kg(quantity: Decimal, unit_code: str) -> float:
    """Yem miktarini kg'a normalize eder (ton kayitlari x1000, gram kayitlari /1000)."""
    if unit_code == FEED_TON_UNIT_CODE:
        return float(quantity) * 1000
    if unit_code == FEED_GRAM_UNIT_CODE:
        return float(quantity) / 1000
    return float(quantity)


def _blend_feed_moving_average(
    purchases: list[tuple[date, Decimal, Decimal]],
    consumed_before_purchase: list[Decimal],
) -> Decimal | None:
    """SAF hesaplama (DB erisimi yok, bkz. tests/test_feed_moving_average.py):
    purchases KRONOLOJIK sirali (tarih, kg, toplam_maliyet) uclulerinden
    HAREKETLI (perpetual) agirlikli ortalama birim maliyeti (TL/kg) dondurur.
    Iki alim arasindaki tuketim SADECE stok miktarini azaltir, o anki
    ortalamayi DEGISTIRMEZ - ortalama SADECE yeni bir alim geldiginde, o an
    STOKTA KALAN miktarla yeni alimin karistirilmasiyla guncellenir. Onceki
    (basit) 'tum-zamanlarin toplami' yontemi, TUKENMIS eski (orn. enflasyon
    oncesi ucuz) alimlari SONSUZA KADAR ortalamaya dahil ediyordu; bu artik
    SADECE o anda fiilen stokta olabilecek alimlarin agirligini tasir.

    consumed_before_purchase[i]: purchases[i]'den ONCE (bir onceki alimdan
    bu alima kadar) tuketilen kg - purchases ile AYNI uzunlukta olmali (ilk
    eleman genelde 0, ilk alimdan once tuketilecek stok yoktur).

    Stok bir alimdan once sifira/altina duserse (gec girilen alim/kotu
    veri), o alim KENDI fiyatiyla ortalamayi SIFIRDAN baslatir - karisacak
    gercek bir stok kalmamistir, eski (tukenmis) fiyatla karistirmak yanlis
    olur."""
    if not purchases:
        return None
    stock_kg = Decimal("0")
    avg_cost = Decimal("0")
    for index, (_purchase_date, kg, total_cost) in enumerate(purchases):
        consumed = consumed_before_purchase[index] if index < len(consumed_before_purchase) else Decimal("0")
        stock_kg = max(Decimal("0"), stock_kg - consumed)
        unit_cost = total_cost / kg if kg > 0 else Decimal("0")
        avg_cost = unit_cost if stock_kg <= 0 else (stock_kg * avg_cost + kg * unit_cost) / (stock_kg + kg)
        stock_kg += kg
    return avg_cost


def _feed_consumed_kg_between(db: Session, feed_item_id: int, start_exclusive: date, end_inclusive: date) -> Decimal:
    """(start_exclusive, end_inclusive] araligindaki (start_exclusive'in
    KENDISI HARIC - o gun bir onceki araliga zaten dahil edilmisti) gunlerde,
    bu yem kaleminin TUM padoklardaki toplam tuketimini kg olarak dondurur -
    bkz. list_feed_stock_status'teki ayni desenin ARALIKLI (start/end ikisi
    birden) hali."""
    if start_exclusive >= end_inclusive:
        return Decimal("0")
    range_start = start_exclusive + timedelta(days=1)
    ration_items = (
        db.scalars(
            select(RationItem)
            .join(PenRation)
            .options(joinedload(RationItem.unit), joinedload(RationItem.scope), joinedload(RationItem.ration))
            .where(
                RationItem.feed_item_id == feed_item_id,
                PenRation.start_date <= end_inclusive,
                or_(PenRation.end_date.is_(None), PenRation.end_date >= range_start),
            )
        )
        .unique()
        .all()
    )
    total_kg = 0.0
    pens_seen: dict[int, list[PenAssignment]] = {}
    for item in ration_items:
        ration = item.ration
        overlap_start = max(ration.start_date, range_start)
        overlap_end = min(ration.end_date or end_inclusive, end_inclusive)
        if overlap_start > overlap_end:
            continue
        if ration.pen_id not in pens_seen:
            pens_seen.update(_assignments_by_pen(db, {ration.pen_id}))
        headcounts = _daily_headcounts_scoped(pens_seen[ration.pen_id], overlap_start, overlap_end, item.scope.code)
        per_animal_kg = _to_kg(item.daily_quantity_per_animal, item.unit.code)
        total_kg += sum(per_animal_kg * count for count in headcounts.values())
    return Decimal(str(total_kg))


def _feed_avg_cost_per_kg(db: Session, feed_item_id: int, as_of_date: date) -> Decimal | None:
    """Bir yem kaleminin as_of_date itibariyla HAREKETLI (perpetual)
    agirlikli ortalama birim maliyeti (TL/kg) - hicbir yerde saklanmaz, HER
    cagride alim gecmisi + iki alim arasindaki tuketim yeniden gezilerek
    turetilir (bkz. _blend_feed_moving_average). Hem rasyon/tuketim
    maliyetinde hem stok degerinde kullanilir (Anayasa m.4: birim fiyat elle
    girilmez, fatura tutarindan turetilir). Maliyetli hic alim yoksa None
    doner. NOT: son alimdan as_of_date'e kadarki tuketim burada HESAPLANMAZ
    - tuketim sadece MIKTARI azaltir, birim FIYATI degistirmez (bir sonraki
    alima kadar fiyat sabit kalir), miktar zaten ayri yerde (bkz.
    list_feed_stock_status) hesaplaniyor."""
    purchases = sorted(
        db.scalars(
            select(FeedPurchase)
            .options(joinedload(FeedPurchase.unit))
            .where(
                FeedPurchase.feed_item_id == feed_item_id,
                FeedPurchase.purchase_date <= as_of_date,
                FeedPurchase.total_cost.isnot(None),
            )
        ).all(),
        key=lambda p: p.purchase_date,
    )
    if not purchases:
        return None
    purchase_tuples = [
        (p.purchase_date, Decimal(str(_to_kg(p.quantity, p.unit.code))), p.total_cost) for p in purchases
    ]
    consumed_before: list[Decimal] = []
    prev_date: date | None = None
    for purchase_date, _kg, _cost in purchase_tuples:
        consumed_before.append(
            Decimal("0") if prev_date is None else _feed_consumed_kg_between(db, feed_item_id, prev_date, purchase_date)
        )
        prev_date = purchase_date
    return _blend_feed_moving_average(purchase_tuples, consumed_before)


def _daily_headcounts(assignments: list[PenAssignment], start: date, end: date) -> dict[date, int]:
    """Onceden (bir padoga gore) cekilmis PenAssignment listesinden,
    [start, end] arasindaki her gun icin o padokta kayitli hayvan sayisini
    Python'da hesaplar (gun basina DB sorgusu atmaz)."""
    counts: dict[date, int] = {}
    day = start
    while day <= end:
        counts[day] = sum(
            1 for a in assignments if a.assigned_date <= day and (a.removed_date is None or a.removed_date >= day)
        )
        day += timedelta(days=1)
    return counts


def _daily_headcounts_scoped(assignments: list[PenAssignment], start: date, end: date, scope_code: str) -> dict[date, int]:
    """_daily_headcounts ile ayni, ama scope_code 'TUMU' degilse her gun
    icin hayvanin O GUNKU yasina (birth_date'ten turetilir, hicbir yerde
    saklanmaz) gore filtreler: 'BUZAGI' -> sadece CALF_MAX_MONTHS'tan kucuk,
    'YETISKIN' -> sadece CALF_MAX_MONTHS ve uzeri. Bir rasyon kalemi
    (RationItem.scope) anne-yavru padoklarinda buzagilarin yetiskin
    rasyonuna dahil edilmemesi (veya tam tersi, sadece buzagiya uygulanan
    bir kalem) icin buna ihtiyac duyar - dogum tarihi olmayan (cok nadir)
    hayvanlar guvenli tarafta YETISKIN sayilir."""
    if scope_code == "TUMU":
        return _daily_headcounts(assignments, start, end)
    counts: dict[date, int] = {}
    day = start
    while day <= end:
        active = [a for a in assignments if a.assigned_date <= day and (a.removed_date is None or a.removed_date >= day)]
        n = 0
        for a in active:
            animal = a.animal
            is_calf = (
                animal is not None
                and animal.birth_date is not None
                and full_months_between(animal.birth_date, day) < CALF_MAX_MONTHS
            )
            if (scope_code == "BUZAGI") == is_calf:
                n += 1
        counts[day] = n
        day += timedelta(days=1)
    return counts


def _assignments_by_pen(db: Session, pen_ids: set[int]) -> dict[int, list[PenAssignment]]:
    """Verilen padoklarin TUM PenAssignment kayitlarini (Animal
    joinedload'lu - _daily_headcounts_scoped'un hayvanin dogum tarihine
    bakabilmesi icin) tek seferde ceker."""
    assignments_by_pen: dict[int, list[PenAssignment]] = {}
    for pen_id in pen_ids:
        assignments_by_pen[pen_id] = list(
            db.scalars(
                select(PenAssignment).options(joinedload(PenAssignment.animal)).where(PenAssignment.pen_id == pen_id)
            ).all()
        )
    return assignments_by_pen


def _overlap_days_count(start_a: date, end_a: date, start_b: date, end_b: date) -> int:
    start = max(start_a, start_b)
    end = min(end_a, end_b)
    return (end - start).days + 1 if end >= start else 0


BREEDING_AGE_MONTHS = 12
POSTPARTUM_WAIT_DAYS = 45
PREGNANCY_CHECK_DUE_DAYS = 45
CALF_MAX_MONTHS = 7

CONFIRMED_PREGNANCY_RESULT_CODE = "GEBE"
PURCHASE_ENTRY_SOURCE_CODE = "SATIN_ALMA"
# Demirbas (inek/damizlik boga) amortisman parametreleri - USD bazinda
# (TL enflasyonundan etkilenmesin diye, bkz. _asset_book_value).
DEPRECIATION_USEFUL_LIFE_YEARS = 10
DEPRECIATION_RESIDUAL_RATIO = Decimal("0.5")
GESTATION_DAYS = 283

# Buyume degerleme cipalari (bkz. app/modules/valuation) - ay -> gun
# yaklasik donusumu, sadece iki cipa arasi lineer interpolasyonun GUNLUK
# granulerlikte puruzsuz olmasi icin (takvim ay uzunlugu degil, sabit bir
# yaklasiklik - full_months_between'in aksine burada kesirli gun onemli).
GROWTH_CHECKPOINT_DAYS_PER_MONTH = 30


def _latest_breeding_by_dam(db: Session) -> dict[uuid.UUID, BreedingEvent]:
    stmt = (
        select(BreedingEvent)
        .options(
            joinedload(BreedingEvent.service_method),
            joinedload(BreedingEvent.sire_animal),
            joinedload(BreedingEvent.semen_batch).joinedload(SemenBatch.sire).joinedload(Sire.animal),
        )
        .order_by(BreedingEvent.service_date)
    )
    latest: dict[uuid.UUID, BreedingEvent] = {}
    for event in db.scalars(stmt).all():
        latest[event.dam_id] = event  # siralamadan dolayi son atama en yeni olur
    return latest


def _breeding_event_sire_label(event: BreedingEvent) -> str:
    """Bir tohumlama kaydinin baba adayini TEK bir okunakli metinde
    ozetler - dogal asimda dogrudan surudeki bir hayvan (kupe no + varsa
    isim), suni tohumlamada sperma partisinin bagli oldugu boga (parti no
    + boga adi). Yontem (Dogal Asim/Suni Tohumlama) boganin/partinin
    kendisinden zaten anlasilir, ayrica bir sutuna gerek birakmaz."""
    if event.sire_animal_id is not None:
        sire_animal = event.sire_animal
        return f"{sire_animal.tag_number}{' - ' + sire_animal.name if sire_animal.name else ''}"
    assert event.semen_batch_id is not None
    batch = event.semen_batch
    return f"{batch.batch_no} ({batch.sire.display_name})"


def _returned_from_pregnancy(
    db: Session, dam_id: uuid.UUID, current_service_date: date, since: date | None
) -> bool:
    """Bu hayvanin, MEVCUT (degerlendirilen) tohumlama kaydindan ONCE - ayni
    üreme döngüsü içinde (son doğumundan bu yana) - başka bir tohumlama
    kaydında onaylanmış (GEBE) bir gebelik kontrolü var mıydı? Varsa, yeni
    tohumlama o eski onaylı gebeliğin artık geçerli olmadığını ima eder.
    Sistem SEBEBİ (düşük mü, yanlış giriş mi) TAHMİN ETMEZ (Anayasa m.4) -
    sadece bu çelişkiyi görünür kılar, gerçek sebebi kullanıcı not alanına
    kendisi kaydeder."""
    stmt = (
        select(func.count(PregnancyCheck.id))
        .select_from(PregnancyCheck)
        .join(BreedingEvent, PregnancyCheck.breeding_event_id == BreedingEvent.id)
        .join(PregnancyResult, PregnancyCheck.result_id == PregnancyResult.id)
        .where(
            BreedingEvent.dam_id == dam_id,
            BreedingEvent.service_date < current_service_date,
            PregnancyResult.code == CONFIRMED_PREGNANCY_RESULT_CODE,
        )
    )
    if since is not None:
        stmt = stmt.where(BreedingEvent.service_date > since)
    return (db.scalar(stmt) or 0) > 0


def _latest_calving_by_dam(db: Session) -> dict[uuid.UUID, date]:
    stmt = (
        select(Animal.mother_id, func.max(Animal.birth_date))
        .outerjoin(AnimalStatus, Animal.status_id == AnimalStatus.id)
        .where(
            Animal.mother_id.isnot(None),
            Animal.birth_date.isnot(None),
            or_(AnimalStatus.code.is_(None), AnimalStatus.code != CANCELLED_STATUS_CODE),
        )
        .group_by(Animal.mother_id)
    )
    return {mother_id: birth_date for mother_id, birth_date in db.execute(stmt).all()}


def _latest_loss_by_dam(db: Session) -> dict[uuid.UUID, tuple[date, str]]:
    """Her anne icin en son Atik (ATIK) veya Olu Dogum (OLU_DOGUM) gebelik
    kontrol tarihini ve tur etiketini ('Atık' | 'Ölü Doğum') dondurur."""
    dam_col = func.coalesce(PregnancyCheck.dam_id, BreedingEvent.dam_id)
    stmt = (
        select(dam_col, PregnancyCheck.check_date, PregnancyResult.code)
        .select_from(PregnancyCheck)
        .outerjoin(BreedingEvent, PregnancyCheck.breeding_event_id == BreedingEvent.id)
        .join(PregnancyResult, PregnancyCheck.result_id == PregnancyResult.id)
        .where(PregnancyResult.code.in_(PREGNANCY_LOSS_RESULT_CODES), dam_col.isnot(None))
        .order_by(PregnancyCheck.check_date.desc(), PregnancyCheck.id.desc())
    )
    latest: dict[uuid.UUID, tuple[date, str]] = {}
    for dam_id, check_date, code in db.execute(stmt).all():
        if dam_id is None or dam_id in latest:
            continue
        label = "Ölü Doğum" if code == STILLBIRTH_RESULT_CODE else "Atık"
        latest[dam_id] = (check_date, label)
    return latest


def _latest_abortion_by_dam(db: Session) -> dict[uuid.UUID, date]:
    """Her anne icin en son Atik (ATIK) veya Olu Dogum (OLU_DOGUM) gebelik kontrol tarihini dondurur."""
    return {dam_id: check_date for dam_id, (check_date, _) in _latest_loss_by_dam(db).items()}


def _latest_cycle_info_by_dam(db: Session) -> tuple[dict[uuid.UUID, date], dict[uuid.UUID, str]]:
    """Her anne için (1) mevcut üreme döngüsünü kapatan en son olay tarihini
    (son normal doğum veya son Atık / Ölü Doğum) ve (2) son döngü kapanışı
    canlı doğum yerine kayıpsa bunun etiketini ('Atık' | 'Ölü Doğum') döndürür."""
    calvings = _latest_calving_by_dam(db)
    losses = _latest_loss_by_dam(db)
    cycle_end: dict[uuid.UUID, date] = dict(calvings)
    previous_loss: dict[uuid.UUID, str] = {}
    for dam_id, (loss_date, loss_label) in losses.items():
        prev = cycle_end.get(dam_id)
        if prev is None or loss_date >= prev:
            cycle_end[dam_id] = loss_date
            previous_loss[dam_id] = loss_label
    return cycle_end, previous_loss


def _latest_cycle_end_by_dam(db: Session) -> dict[uuid.UUID, date]:
    """Her anne için mevcut üreme döngüsünü kapatan en son olay tarihini döndürür:
    son normal doğum veya son Atık / Ölü Doğum (ATIK) gebelik kontrolünden en yenisi.
    Gebelik başına tohumlama sayacı bu tarihten sonrasını yeni döngü olarak sayar."""
    return _latest_cycle_info_by_dam(db)[0]


def _service_attempt_count(db: Session, dam_id: uuid.UUID, since: date | None) -> int:
    """Bir hayvanin mevcut üreme döngüsünde (son doğum veya atık tarihinden -hiç
    yoksa sınır olmadan- bugüne kadar) kaç kez tohumlandığını sayar.
    Gebelik başına tohumlama esas alınır: atık yeni bir döngü başlatır."""
    stmt = select(func.count(BreedingEvent.id)).where(BreedingEvent.dam_id == dam_id)
    if since is not None:
        stmt = stmt.where(BreedingEvent.service_date > since)
    return db.scalar(stmt) or 0


def _bulk_service_dates_by_dam(db: Session) -> dict[uuid.UUID, list[date]]:
    """Tum tohumlama tarihlerini anne bazinda tek sorguda yukler (N+1 onler)."""
    by_dam: dict[uuid.UUID, list[date]] = {}
    for dam_id, service_date in db.execute(select(BreedingEvent.dam_id, BreedingEvent.service_date)).all():
        by_dam.setdefault(dam_id, []).append(service_date)
    return by_dam


def _bulk_confirmed_pregnancy_service_dates_by_dam(db: Session) -> dict[uuid.UUID, list[date]]:
    """GEBE onayli gebelik kontrolu olan tohumlama tarihlerini anne bazinda tek sorguda yukler."""
    stmt = (
        select(BreedingEvent.dam_id, BreedingEvent.service_date)
        .select_from(PregnancyCheck)
        .join(BreedingEvent, PregnancyCheck.breeding_event_id == BreedingEvent.id)
        .join(PregnancyResult, PregnancyCheck.result_id == PregnancyResult.id)
        .where(PregnancyResult.code == CONFIRMED_PREGNANCY_RESULT_CODE)
    )
    by_dam: dict[uuid.UUID, list[date]] = {}
    for dam_id, service_date in db.execute(stmt).all():
        by_dam.setdefault(dam_id, []).append(service_date)
    return by_dam


def _count_attempts_from_cache(service_dates: list[date], since: date | None) -> int:
    if since is None:
        return len(service_dates)
    return sum(1 for d in service_dates if d > since)


def _returned_from_pregnancy_from_cache(
    confirmed_dates: list[date], current_service_date: date, since: date | None
) -> bool:
    return any(d < current_service_date and (since is None or d > since) for d in confirmed_dates)


def _latest_check_by_event(db: Session) -> dict[int, PregnancyCheck]:
    stmt = (
        select(PregnancyCheck)
        .options(joinedload(PregnancyCheck.result))
        .where(PregnancyCheck.breeding_event_id.isnot(None))
        .order_by(PregnancyCheck.check_date)
    )
    latest: dict[int, PregnancyCheck] = {}
    for check in db.scalars(stmt).all():
        assert check.breeding_event_id is not None
        latest[check.breeding_event_id] = check
    return latest


@dataclass
class _Classification:
    kind: str  # "candidate_new" | "postpartum_waiting" | "candidate_postpartum" | "pending" | "suspicious" | "pregnant" | "open" | "none"
    breeding_event: BreedingEvent | None = None
    last_calving_date: date | None = None
    # En son gebelik kontrolunun notu (varsa) - bkz. PregnancyCheck.note.
    check_note: str | None = None


def _classify_female(
    animal: Animal,
    last_breed: BreedingEvent | None,
    last_calving: date | None,
    latest_check_by_event: dict[int, PregnancyCheck],
    today: date,
    last_abortion: date | None = None,
) -> _Classification:
    last_end_date = max((d for d in (last_calving, last_abortion) if d is not None), default=None)

    if last_breed is None:
        if last_end_date is None:
            age_months = full_months_between(animal.birth_date, today) if animal.birth_date else None
            if age_months is not None and age_months >= BREEDING_AGE_MONTHS:
                return _Classification(kind="candidate_new")
            return _Classification(kind="none")
        # Hic tohumlama kaydi girilmeden dogurmus veya atik yapmis - yine de
        # dogum/atik sonrasi dinlenme suresini uygula.
        days_since_end = (today - last_end_date).days
        if days_since_end >= POSTPARTUM_WAIT_DAYS:
            return _Classification(kind="candidate_postpartum", last_calving_date=last_end_date)
        return _Classification(kind="postpartum_waiting", last_calving_date=last_end_date)

    if last_end_date is not None and last_end_date > last_breed.service_date:
        days_since_end = (today - last_end_date).days
        if days_since_end >= POSTPARTUM_WAIT_DAYS:
            return _Classification(kind="candidate_postpartum", last_calving_date=last_end_date)
        return _Classification(kind="postpartum_waiting", last_calving_date=last_end_date)

    check = latest_check_by_event.get(last_breed.id)
    if check is None:
        return _Classification(kind="pending", breeding_event=last_breed)
    result_code = check.result.code
    if result_code == "GEBE":
        return _Classification(kind="pregnant", breeding_event=last_breed, check_note=check.note)
    if result_code == "BOS":
        return _Classification(kind="open", breeding_event=last_breed, check_note=check.note)
    if result_code in PREGNANCY_LOSS_RESULT_CODES:
        days_since_loss = (today - check.check_date).days
        if days_since_loss >= POSTPARTUM_WAIT_DAYS:
            return _Classification(kind="candidate_postpartum", last_calving_date=check.check_date, check_note=check.note)
        return _Classification(kind="postpartum_waiting", last_calving_date=check.check_date, check_note=check.note)
    return _Classification(kind="suspicious", breeding_event=last_breed, check_note=check.note)


def _active_females(db: Session) -> list[Animal]:
    female_id = get_lookup_by_code(db, Gender, FEMALE_GENDER_CODE).id
    active_id = get_lookup_by_code(db, AnimalStatus, ACTIVE_STATUS_CODE).id
    stmt = select(Animal).where(Animal.gender_id == female_id, Animal.status_id == active_id)
    return list(db.scalars(stmt.order_by(Animal.tag_number)).all())


def _classify_all_active_females(db: Session, today: date) -> list[tuple[Animal, _Classification]]:
    last_breeding = _latest_breeding_by_dam(db)
    last_calving = _latest_calving_by_dam(db)
    last_abortion = _latest_abortion_by_dam(db)
    latest_checks = _latest_check_by_event(db)
    results: list[tuple[Animal, _Classification]] = []
    for animal in _active_females(db):
        classification = _classify_female(
            animal,
            last_breeding.get(animal.id),
            last_calving.get(animal.id),
            latest_checks,
            today,
            last_abortion=last_abortion.get(animal.id),
        )
        results.append((animal, classification))
    return results


_BREEDING_CANDIDATE_REASONS = {
    "candidate_new": "İlk Tohumlama",
    "candidate_postpartum": "Tohumlanacak",
    "open": "Tekrar Kızgınlık / Boş",
    # Dogum sonrasi bekleme suresini (POSTPARTUM_WAIT_DAYS) henuz
    # tamamlamamis, dolayisiyla henuz tohumlanmaya hazir OLMAYAN hayvanlar -
    # sadece bilgi amacli gorunur (aksiyon gerektirmez), bu yuzden dashboard
    # ozetindeki breeding_candidate_count'a dahil edilmez (bkz. get_dashboard_summary).
    "postpartum_waiting": "Post Partum",
}
_BREEDING_CANDIDATE_REASON_ORDER = {"candidate_new": 0, "candidate_postpartum": 1, "open": 2, "postpartum_waiting": 3}


def list_breeding_candidates(
    db: Session,
    today: date | None = None,
    *,
    _classified: list[tuple[Animal, _Classification]] | None = None,
    _cycle_end_by_dam: dict[uuid.UUID, date] | None = None,
    _previous_loss_by_dam: dict[uuid.UUID, str] | None = None,
    _service_dates_by_dam: dict[uuid.UUID, list[date]] | None = None,
    _confirmed_dates_by_dam: dict[uuid.UUID, list[date]] | None = None,
) -> list[BreedingCandidateRead]:
    """"Tekrar Kızgınlık / Boş Çıkanlar" burada AYRI bir rapor değildir -
    dört aday türünden biri (reason="Tekrar Kızgınlık / Boş") olarak bu
    listenin içindedir; eskiden ayrı bir rapor olarak da sunuluyordu ama
    bu listenin birebir alt kümesi olduğundan (aynı hayvanlar, aynı sebep)
    tek rapora birleştirildi - o rapora özgü days_open/service_method_name
    alanları sadece bu reason'da dolar.

    Doğum yapan TÜM hayvanlar bu listede görünür - doğum sonrası bekleme
    süresini (POSTPARTUM_WAIT_DAYS, 45 gün) henüz tamamlamamışlar
    reason="Post Partum" ile (henüz aksiyon gerektirmez, bilgi amaçlıdır),
    tamamlamış olanlar reason="Tohumlanacak" ile görünür (bkz. _classify_female).

    days_open ("Bekleme Süresi"), HER reason'da doldurulur: "Boş Çıkan" ve
    "Tohumlanacak (Doğum Sonrası)"/"Post Partum"da bir önceki gebeliğin
    sonlanma tarihinden (son doğum veya atık/ölü doğum; hiç yoksa son
    tohumlama tarihinden), "İlk Tohumlama"da tohumlanabilir yaşa
    (BREEDING_AGE_MONTHS) girdiği tarihten bu yana geçen gün."""
    today = today or today_istanbul()
    if _cycle_end_by_dam is None or _previous_loss_by_dam is None:
        fetched_cycle_end, fetched_prev_loss = _latest_cycle_info_by_dam(db)
        last_cycle_end_by_dam = _cycle_end_by_dam if _cycle_end_by_dam is not None else fetched_cycle_end
        previous_loss_by_dam = _previous_loss_by_dam if _previous_loss_by_dam is not None else fetched_prev_loss
    else:
        last_cycle_end_by_dam = _cycle_end_by_dam
        previous_loss_by_dam = _previous_loss_by_dam
    classified = _classified if _classified is not None else _classify_all_active_females(db, today)
    service_dates_by_dam = (
        _service_dates_by_dam if _service_dates_by_dam is not None else _bulk_service_dates_by_dam(db)
    )
    confirmed_dates_by_dam = (
        _confirmed_dates_by_dam
        if _confirmed_dates_by_dam is not None
        else _bulk_confirmed_pregnancy_service_dates_by_dam(db)
    )
    entries: list[tuple[int, BreedingCandidateRead]] = []
    for animal, classification in classified:
        if classification.kind not in _BREEDING_CANDIDATE_REASONS:
            continue
        last_service_date = None
        service_method_name = None
        returned_from_pregnancy = False
        since = last_cycle_end_by_dam.get(animal.id)
        if classification.kind == "open":
            assert classification.breeding_event is not None
            last_service_date = classification.breeding_event.service_date
            service_method_name = classification.breeding_event.service_method.name
            returned_from_pregnancy = _returned_from_pregnancy_from_cache(
                confirmed_dates_by_dam.get(animal.id, []), last_service_date, since
            )

        anchor_calving_date = classification.last_calving_date
        if classification.kind == "open":
            assert last_service_date is not None
            if since is not None:
                anchor_calving_date = since
                days_open = (today - since).days
            else:
                days_open = (today - last_service_date).days
        elif classification.kind in ("candidate_postpartum", "postpartum_waiting"):
            assert classification.last_calving_date is not None
            days_open = (today - classification.last_calving_date).days
        elif classification.kind == "candidate_new" and animal.birth_date is not None:
            days_open = (today - add_months(animal.birth_date, BREEDING_AGE_MONTHS)).days
        else:
            days_open = None

        attempt_count = _count_attempts_from_cache(service_dates_by_dam.get(animal.id, []), since)
        candidate_age_months = full_months_between(animal.birth_date, today) if animal.birth_date else None
        row = BreedingCandidateRead(
            animal_id=animal.id,
            tag_number=animal.tag_number,
            name=animal.name,
            birth_date=animal.birth_date,
            age_months=candidate_age_months,
            age_days=(today - animal.birth_date).days if animal.birth_date else None,
            age_remainder_days=(
                remaining_days_after_months(animal.birth_date, today, candidate_age_months)
                if animal.birth_date and candidate_age_months is not None
                else None
            ),
            reason=_BREEDING_CANDIDATE_REASONS[classification.kind],
            reason_code=classification.kind,
            last_calving_date=anchor_calving_date,
            last_service_date=last_service_date,
            days_open=days_open,
            service_method_name=service_method_name,
            service_attempt_count=attempt_count,
            returned_from_pregnancy=returned_from_pregnancy,
            previous_pregnancy_loss=previous_loss_by_dam.get(animal.id),
            note=classification.check_note,
        )
        entries.append((_BREEDING_CANDIDATE_REASON_ORDER[classification.kind], row))

    def sort_key(entry: tuple[int, BreedingCandidateRead]) -> tuple[int, object]:
        order, row = entry
        # Her grup icinde en uzun süredir bekleyen üstte: "Boş Çıkan"da en
        # uzun açık süre, "Tohumlanacak"/"Post Partum"da en eski son doğum
        # tarihi (en cok gun once dogurmus), "İlk Tohumlama"da en yaşlı
        # (en yuksek yas) hayvan.
        if row.days_open is not None:
            return (order, -row.days_open)
        if row.last_calving_date is not None:
            return (order, row.last_calving_date)
        if row.age_months is not None:
            return (order, -row.age_months)
        return (order, row.tag_number)

    entries.sort(key=sort_key)
    return [row for _, row in entries]


def list_bred_animals(
    db: Session,
    today: date | None = None,
    *,
    _classified: list[tuple[Animal, _Classification]] | None = None,
    _cycle_end_by_dam: dict[uuid.UUID, date] | None = None,
    _previous_loss_by_dam: dict[uuid.UUID, str] | None = None,
    _service_dates_by_dam: dict[uuid.UUID, list[date]] | None = None,
    _confirmed_dates_by_dam: dict[uuid.UUID, list[date]] | None = None,
) -> list[BredAnimalRead]:
    today = today or today_istanbul()
    if _cycle_end_by_dam is None or _previous_loss_by_dam is None:
        fetched_cycle_end, fetched_prev_loss = _latest_cycle_info_by_dam(db)
        last_cycle_end_by_dam = _cycle_end_by_dam if _cycle_end_by_dam is not None else fetched_cycle_end
        previous_loss_by_dam = _previous_loss_by_dam if _previous_loss_by_dam is not None else fetched_prev_loss
    else:
        last_cycle_end_by_dam = _cycle_end_by_dam
        previous_loss_by_dam = _previous_loss_by_dam
    classified = _classified if _classified is not None else _classify_all_active_females(db, today)
    service_dates_by_dam = (
        _service_dates_by_dam if _service_dates_by_dam is not None else _bulk_service_dates_by_dam(db)
    )
    confirmed_dates_by_dam = (
        _confirmed_dates_by_dam
        if _confirmed_dates_by_dam is not None
        else _bulk_confirmed_pregnancy_service_dates_by_dam(db)
    )
    rows: list[BredAnimalRead] = []
    for animal, classification in classified:
        if classification.kind not in ("pending", "suspicious", "pregnant"):
            continue
        event = classification.breeding_event
        assert event is not None
        days_since_service = (today - event.service_date).days
        if classification.kind == "pending":
            check_status = "Tohumlu"
            check_due = days_since_service >= PREGNANCY_CHECK_DUE_DAYS
        elif classification.kind == "suspicious":
            check_status = "Şüpheli"
            check_due = True
        else:
            check_status = "Gebe"
            check_due = False
        # Kontrol sonucu ne olursa olsun (henuz onaylanmamis olsa bile)
        # servis tarihinden turetilen bir projeksiyon - Gebe disindaki
        # satirlarda "tahmini" niteliktedir.
        expected_calving = event.service_date + timedelta(days=GESTATION_DAYS)
        since = last_cycle_end_by_dam.get(animal.id)
        rows.append(
            BredAnimalRead(
                breeding_event_id=event.id,
                animal_id=animal.id,
                tag_number=animal.tag_number,
                name=animal.name,
                service_date=event.service_date,
                sire_label=_breeding_event_sire_label(event),
                days_since_service=days_since_service,
                check_status=check_status,
                pregnancy_check_due=check_due,
                expected_calving_date=expected_calving,
                days_until_calving=(expected_calving - today).days,
                service_attempt_count=_count_attempts_from_cache(service_dates_by_dam.get(animal.id, []), since),
                returned_from_pregnancy=_returned_from_pregnancy_from_cache(
                    confirmed_dates_by_dam.get(animal.id, []), event.service_date, since
                ),
                previous_pregnancy_loss=previous_loss_by_dam.get(animal.id),
                # En son gebelik kontrolunun notu varsa (Gebe/Supheli
                # satirlar) o gosterilir - kontrol henuz yapilmamis
                # ("Tohumlu") satirlarda classification.check_note HER ZAMAN
                # None olur (kontrol yok ki notu olsun), o durumda tohumlama
                # kaydinin kendi notuna (BreedingEvent.note) dusulur.
                note=classification.check_note or event.note,
            )
        )

    def sort_key(row: BredAnimalRead) -> tuple[int, object]:
        if row.pregnancy_check_due and row.check_status != "Gebe":
            return (0, -row.days_since_service)
        if row.check_status == "Tohumlu":
            return (1, row.service_date)
        if row.check_status == "Gebe":
            return (2, row.service_date)
        return (3, row.service_date)

    rows.sort(key=sort_key)
    return rows



def list_active_withdrawal_periods(db: Session, today: date | None = None) -> list[WithdrawalPeriodRead]:
    """Su anda ilac arinma suresi devam eden (satisa/kesime henuz hazir
    olmayan) aktif hayvanlar. withdrawal_end_date DB'de saklanmaz, her
    saglik olayinda event_date + medication.withdrawal_period_days olarak
    hesaplanir (bkz. app.modules.health.service.calculate_withdrawal_end_date
    - ayni formul, burada raporlama icin toplu calistirilir)."""
    today = today or today_istanbul()
    active_id = get_lookup_by_code(db, AnimalStatus, ACTIVE_STATUS_CODE).id
    stmt = (
        select(HealthEventMedication)
        .join(HealthEvent, HealthEventMedication.health_event_id == HealthEvent.id)
        .join(Animal, HealthEvent.animal_id == Animal.id)
        .options(
            joinedload(HealthEventMedication.medication),
            joinedload(HealthEventMedication.health_event).joinedload(HealthEvent.animal),
        )
        .where(Animal.status_id == active_id)
    )
    rows: list[WithdrawalPeriodRead] = []
    for med_row in db.scalars(stmt).all():
        medication = med_row.medication
        event = med_row.health_event
        if medication.withdrawal_period_days <= 0:
            continue
        withdrawal_end = event.event_date + timedelta(days=medication.withdrawal_period_days)
        if withdrawal_end < today:
            continue
        rows.append(
            WithdrawalPeriodRead(
                animal_id=event.animal_id,
                tag_number=event.animal.tag_number,
                medication_name=medication.name,
                event_date=event.event_date,
                withdrawal_end_date=withdrawal_end,
                days_remaining=(withdrawal_end - today).days,
            )
        )
    rows.sort(key=lambda r: r.days_remaining)
    return rows


def list_calvings(db: Session, start_date: date, end_date: date) -> list[CalvingRead]:
    """Belirtilen tarih araligindaki tum dogum performansi:
    1. Canli Dogumlar (Animal.birth_date uzerinden)
    2. Olu Dogumlar (PregnancyCheck result=OLU_DOGUM — otomatik kod: {Anne}-OLU-{N})
    3. Atiklar (PregnancyCheck result=ATIK — otomatik kod: {Anne}-ATIK-{N})
    Anne bazli sayac (N) annenin tum gecmisi uzerinden kronolojik hesaplanir."""
    stmt = (
        select(Animal)
        .outerjoin(AnimalStatus, Animal.status_id == AnimalStatus.id)
        .options(
            joinedload(Animal.gender),
            joinedload(Animal.birth_type),
            joinedload(Animal.litter_type),
            joinedload(Animal.mother),
            joinedload(Animal.father_sire).joinedload(Sire.animal),
            joinedload(Animal.status),
        )
        .where(
            Animal.birth_date.isnot(None),
            Animal.birth_date >= start_date,
            Animal.birth_date <= end_date,
            or_(AnimalStatus.code.is_(None), AnimalStatus.code != CANCELLED_STATUS_CODE),
        )
        .order_by(Animal.birth_date, Animal.tag_number)
    )
    live_rows: list[CalvingRead] = []
    for animal in db.scalars(stmt).all():
        assert animal.birth_date is not None
        live_rows.append(
            CalvingRead(
                animal_id=animal.id,
                tag_number=animal.tag_number,
                name=animal.name,
                birth_date=animal.birth_date,
                gender_name=animal.gender.name,
                birth_type_name=animal.birth_type.name if animal.birth_type else None,
                is_difficult_birth=bool(animal.birth_type and animal.birth_type.code == DIFFICULT_BIRTH_TYPE_CODE),
                is_pregnancy_loss=False,
                event_group="1. Canlı Doğumlar",
                litter_type_name=animal.litter_type.name if animal.litter_type else None,
                birth_weight_kg=animal.birth_weight_kg,
                mother_id=animal.mother_id,
                mother_tag_number=animal.mother.tag_number if animal.mother else None,
                father_sire_name=animal.father_sire.display_name if animal.father_sire else None,
                status_name=animal.status.name,
                note=animal.note,
            )
        )

    # Tum gecmisteki OLU_DOGUM ve ATIK kayitlarini kronolojik okuyarak
    # anne bazinda yasam boyu sayac ({Anne}-OLU-1, {Anne}-ATIK-2 vb.) uret.
    loss_stmt = (
        select(PregnancyCheck)
        .join(PregnancyResult, PregnancyCheck.result_id == PregnancyResult.id)
        .options(
            joinedload(PregnancyCheck.result),
            joinedload(PregnancyCheck.dam),
            joinedload(PregnancyCheck.sire).joinedload(Sire.animal),
            joinedload(PregnancyCheck.breeding_event).joinedload(BreedingEvent.dam),
            joinedload(PregnancyCheck.breeding_event).joinedload(BreedingEvent.sire_animal),
            joinedload(PregnancyCheck.breeding_event)
            .joinedload(BreedingEvent.semen_batch)
            .joinedload(SemenBatch.sire)
            .joinedload(Sire.animal),
        )
        .where(PregnancyResult.code.in_(PREGNANCY_LOSS_RESULT_CODES))
        .order_by(PregnancyCheck.check_date, PregnancyCheck.id)
    )
    all_losses = list(db.scalars(loss_stmt).all())

    # breeding_event_id ve sire_id bos olan kayitlarda babayi bulabilmek icin
    # ilgili annelerin tohumlama gecmisini tek sorguda cek.
    loss_dam_ids: set[uuid.UUID] = set()
    for check in all_losses:
        dam = check.dam or (check.breeding_event.dam if check.breeding_event is not None else None)
        if (
            dam is not None
            and check.breeding_event is None
            and check.sire_id is None
            and start_date <= check.check_date <= end_date
        ):
            loss_dam_ids.add(dam.id)

    breeds_by_dam: dict[uuid.UUID, list[BreedingEvent]] = {}
    if loss_dam_ids:
        breed_stmt = (
            select(BreedingEvent)
            .options(
                joinedload(BreedingEvent.sire_animal),
                joinedload(BreedingEvent.semen_batch).joinedload(SemenBatch.sire).joinedload(Sire.animal),
            )
            .where(BreedingEvent.dam_id.in_(loss_dam_ids))
            .order_by(BreedingEvent.service_date.desc())
        )
        for ev in db.scalars(breed_stmt).all():
            breeds_by_dam.setdefault(ev.dam_id, []).append(ev)

    stillbirth_rows: list[CalvingRead] = []
    abortion_rows: list[CalvingRead] = []
    per_dam_seq: dict[tuple[uuid.UUID, str], int] = {}

    for check in all_losses:
        dam = check.dam or (check.breeding_event.dam if check.breeding_event is not None else None)
        if dam is None:
            continue
        code = check.result.code
        seq_key = (dam.id, code)
        seq = per_dam_seq.get(seq_key, 0) + 1
        per_dam_seq[seq_key] = seq

        if not (start_date <= check.check_date <= end_date):
            continue

        father_label: str | None = None
        if check.breeding_event is not None:
            father_label = _breeding_event_sire_label(check.breeding_event)
        elif check.sire is not None:
            father_label = check.sire.display_name
        else:
            for ev in breeds_by_dam.get(dam.id, []):
                gap = (check.check_date - ev.service_date).days
                if 0 < gap <= 320:
                    father_label = _breeding_event_sire_label(ev)
                    break

        is_stillbirth = code == STILLBIRTH_RESULT_CODE
        auto_tag = f"{dam.tag_number}-{'OLU' if is_stillbirth else 'ATIK'}-{seq}"
        label = "Ölü Doğum" if is_stillbirth else "Atık"
        row = CalvingRead(
            animal_id=None,
            tag_number=auto_tag,
            name=None,
            birth_date=check.check_date,
            gender_name=None,
            birth_type_name=label,
            is_difficult_birth=False,
            is_pregnancy_loss=True,
            event_group="2. Ölü Doğumlar" if is_stillbirth else "3. Atıklar",
            litter_type_name=None,
            birth_weight_kg=None,
            mother_id=dam.id,
            mother_tag_number=dam.tag_number,
            father_sire_name=father_label,
            status_name=label,
            note=check.note,
        )
        if is_stillbirth:
            stillbirth_rows.append(row)
        else:
            abortion_rows.append(row)

    return live_rows + stillbirth_rows + abortion_rows


# --- Buzağı Kaybı Analizi ---
#
# Amaç sadece gecmis dogumlari listelemek degil, kayiplarin hayatin HANGI
# evresinde yogunlastigini olcmek (kullanici geri bildirimi). "Kayip
# kategorisi" (zaman dilimi) ile "kayip nedeni" (Death.death_reason_id,
# zaten var olan ayri bir alan) BILINCLI olarak ayri tutulur - kategori
# hicbir yerde SAKLANMAZ, dogum tipi + (varsa) olum tarihinden rapor
# aninda turetilir (Anayasa m.4/m.5), tipki _death_age_group gibi.

STILLBIRTH_TYPE_CODE = "OLU"


def _calf_loss_category(animal: Animal, death: Death | None, today: date) -> str:
    """Bir buzaginin dogum-sonrasi kaderini zaman dilimine gore siniflandirir.
    Olu dogumlar (birth_type=OLU) ayri bir Death kaydi GEREKTIRMEZ - dogumda
    zaten yakalanir, bu yuzden Death olmadan da doğru siniflanir. Sutten
    kesim siniri, rasyon/degerleme modullerinde zaten kullanilan
    CALF_MAX_MONTHS sabitiyle (add_months uzerinden) tutarli tutulur - ayri
    bir 'sutten kesim yasi' degeri icat edilmez."""
    if animal.birth_type is not None and animal.birth_type.code == STILLBIRTH_TYPE_CODE:
        return "Ölü Doğum"
    if animal.birth_date is None:
        return "Bilinmiyor"
    weaning_date = add_months(animal.birth_date, CALF_MAX_MONTHS)
    if death is not None:
        age_days = (death.death_date - animal.birth_date).days
        if age_days <= 2:
            return "0-48 Saat"
        if age_days <= 30:
            return "3-30 Gün"
        if age_days <= 60:
            return "31-60 Gün"
        if death.death_date <= weaning_date:
            return "61 Gün-Sütten Kesim"
        return "Sütten Kesim Sonrası"
    return "Sütten Kesildi" if today >= weaning_date else "Büyüme Döneminde"


def list_calf_loss_analysis(
    db: Session, start_date: date, end_date: date, today: date | None = None
) -> list[CalfLossAnalysisRead]:
    """Belirtilen tarih araliginda (birth_date) dogan TUM buzagilari,
    dogum-sonrasi kaderine gore (bkz. _calf_loss_category) siniflandirir -
    irk/cinsiyet/ikiz/anne/boga kirilimiyla (list_calvings ile ayni desen)
    hangi grupta kaybin yogunlastigini karsilastirmaya izin verir."""
    today = today or today_istanbul()
    stmt = (
        select(Animal)
        .outerjoin(AnimalStatus, Animal.status_id == AnimalStatus.id)
        .options(
            joinedload(Animal.breed),
            joinedload(Animal.gender),
            joinedload(Animal.birth_type),
            joinedload(Animal.litter_type),
            joinedload(Animal.mother),
            joinedload(Animal.father_sire).joinedload(Sire.animal),
        )
        .where(
            Animal.birth_date.isnot(None),
            Animal.birth_date >= start_date,
            Animal.birth_date <= end_date,
            or_(AnimalStatus.code.is_(None), AnimalStatus.code != CANCELLED_STATUS_CODE),
        )
        .order_by(Animal.birth_date, Animal.tag_number)
    )
    animals = list(db.scalars(stmt).all())

    # Tek seferde bulk-preload (N+1 onlenir) - bkz. dosya genelindeki
    # _CostContext/_AssetContext deseni.
    deaths_by_animal: dict[uuid.UUID, Death] = {}
    animal_ids = [a.id for a in animals]
    if animal_ids:
        death_stmt = select(Death).options(joinedload(Death.death_reason)).where(Death.animal_id.in_(animal_ids))
        deaths_by_animal = {d.animal_id: d for d in db.scalars(death_stmt).all()}

    rows: list[CalfLossAnalysisRead] = []
    for animal in animals:
        assert animal.birth_date is not None
        death = deaths_by_animal.get(animal.id)
        rows.append(
            CalfLossAnalysisRead(
                animal_id=animal.id,
                tag_number=animal.tag_number,
                name=animal.name,
                birth_date=animal.birth_date,
                breed_name=animal.breed.name if animal.breed else None,
                gender_name=animal.gender.name,
                litter_type_name=animal.litter_type.name if animal.litter_type else None,
                mother_tag_number=animal.mother.tag_number if animal.mother else None,
                father_sire_name=animal.father_sire.display_name if animal.father_sire else None,
                outcome_category=_calf_loss_category(animal, death, today),
                death_date=death.death_date if death else None,
                death_reason_name=death.death_reason.name if death else None,
            )
        )
    return rows


def list_offspring_by_mother(db: Session, q: str | None = None) -> list[OffspringByMotherRead]:
    """Anne bazinda yavru (soy) listesi - mother_id dolu olan TUM hayvanlar,
    guncel durumlari ne olursa olsun (satilmis/olmus yavrular da dahildir,
    cunku bu bir soy kaydidir, aktif suru listesi degildir). Anne kupe
    numarasina, sonra dogum tarihine gore siralanir - boylece ayni anneden
    gelen yavrular listede ardisik gorunur.

    q verilirse (anne kupe no / yavru kupe no / yavru adi icinde,
    buyuk-kucuk harf duyarsiz) sunucu tarafinda filtrelenir - bu rapor bir
    soy kaydi oldugundan (asla kucuulmez, sadece buyur) TUM satirlari
    onceden indirip istemcide gizlemek yerine SADECE eslesenler donulur
    (Faz 5: sunucu tarafli arama)."""
    mother_alias = aliased(Animal)
    stmt = (
        select(Animal)
        .join(mother_alias, Animal.mother_id == mother_alias.id)
        .options(joinedload(Animal.mother), joinedload(Animal.gender), joinedload(Animal.status))
        .where(Animal.mother_id.isnot(None), Animal.birth_date.isnot(None))
    )
    if q:
        needle = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                mother_alias.tag_number.ilike(needle),
                Animal.tag_number.ilike(needle),
                Animal.name.ilike(needle),
            )
        )
    stmt = stmt.order_by(mother_alias.tag_number, Animal.birth_date)
    rows: list[OffspringByMotherRead] = []
    for animal in db.scalars(stmt).all():
        assert animal.mother is not None and animal.birth_date is not None
        rows.append(
            OffspringByMotherRead(
                mother_id=animal.mother_id,
                mother_tag_number=animal.mother.tag_number,
                animal_id=animal.id,
                tag_number=animal.tag_number,
                name=animal.name,
                birth_date=animal.birth_date,
                gender_name=animal.gender.name,
                status_name=animal.status.name,
            )
        )
    return rows


def list_offspring_by_sire(db: Session, q: str | None = None) -> list[OffspringBySireRead]:
    """Baba bazinda yavru (soy) listesi - father_sire_id dolu olan TUM
    hayvanlar, guncel durumlari ne olursa olsun. Baba kimligi sire_id ile
    birlikte hem kupe no (suruye aitse) hem soy kutugu kayit no (girilmisse)
    olarak dondurulur - gosterim onceligi frontend'de belirlenir (bkz.
    OffspringBySireRead). Boga adina, sonra dogum tarihine gore siralanir.

    q verilirse SADECE boga kimligi (boga adi / boga kupe no / boga kayit
    no) icinde, buyuk-kucuk harf duyarsiz, sunucu tarafinda filtrelenir
    (Faz 5: sunucu tarafli arama) - yavrunun kendi kupe no'su kasitli
    olarak DAHIL DEGILDIR: bu rapor "Baba Bazinda" oldugu icin, yavru kupe
    no'suna gore eslesme, babasi tamamen farkli olan ama kupe/adi arama
    terimine denk gelen alakasiz bir yavruyu sonuclara karistirirdi (bkz.
    list_offspring_by_mother docstring'i - o raporda "Anne Bazinda" oldugu
    icin yavru kupe no'su/adi orada anlamli, burada degil)."""
    sire_animal_alias = aliased(Animal)
    stmt = (
        select(Animal)
        .join(Sire, Animal.father_sire_id == Sire.id)
        .outerjoin(sire_animal_alias, Sire.animal_id == sire_animal_alias.id)
        .options(
            joinedload(Animal.father_sire).joinedload(Sire.animal),
            joinedload(Animal.mother),
            joinedload(Animal.gender),
            joinedload(Animal.status),
        )
        .where(Animal.father_sire_id.isnot(None), Animal.birth_date.isnot(None))
    )
    if q:
        needle = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Sire.name.ilike(needle),
                Sire.registry_no.ilike(needle),
                sire_animal_alias.tag_number.ilike(needle),
                sire_animal_alias.name.ilike(needle),
            )
        )
    # Sire.name suruye ait bogalarda bos olabilir (bkz. models.py
    # display_name) - siralama icin dolu olan ilk degere (kupe no yedek
    # olarak) dusulur, aksi halde herd-linked bogalar hep listenin bir
    # ucuna yigilirdi.
    stmt = stmt.order_by(func.coalesce(Sire.name, sire_animal_alias.tag_number), Animal.birth_date)
    rows: list[OffspringBySireRead] = []
    for animal in db.scalars(stmt).all():
        sire = animal.father_sire
        assert sire is not None and animal.birth_date is not None
        rows.append(
            OffspringBySireRead(
                sire_id=sire.id,
                sire_tag_number=sire.animal.tag_number if sire.animal else None,
                sire_registry_no=sire.registry_no,
                sire_name=sire.display_name,
                animal_id=animal.id,
                tag_number=animal.tag_number,
                name=animal.name,
                birth_date=animal.birth_date,
                gender_name=animal.gender.name,
                mother_tag_number=animal.mother.tag_number if animal.mother else None,
                status_name=animal.status.name,
            )
        )
    return rows


def _lifetime_daily_gain_by_animal(db: Session) -> dict[uuid.UUID, float]:
    """En az iki tartisi olan HER hayvan icin, ilk-son tarti arasindaki
    (tarih araligi olmadan tum zaman) ortalama gunluk canli agirlik
    artisini (ADG) hesaplar - Agirlik Artisi Raporu'ndaki (list_weight_gains)
    ayni mantigin, tarih araligi kisiti olmayan hali."""
    stmt = select(WeightRecord).order_by(WeightRecord.animal_id, WeightRecord.weigh_date)
    by_animal: dict[uuid.UUID, list[WeightRecord]] = {}
    for record in db.scalars(stmt).all():
        by_animal.setdefault(record.animal_id, []).append(record)
    result: dict[uuid.UUID, float] = {}
    for animal_id, records in by_animal.items():
        if len(records) < 2:
            continue
        first, last = records[0], records[-1]
        days = (last.weigh_date - first.weigh_date).days
        if days <= 0:
            continue
        result[animal_id] = float(last.weight_kg - first.weight_kg) / days
    return result


def list_mother_performance(db: Session) -> list[MotherPerformanceRead]:
    """Anne bazinda yavru verimlilik siralamasi - her annenin TUM
    yavrularini (satilmis/olmus/hala aktif) iki metrikte gruplar:
    avg_daily_gain_kg (omur boyu ADG ortalamasi, tarti verisi olan
    yavrularda) ve loss_rate (TUM yavrularin yuzde kaci oldu). Varsayilan
    siralama avg_daily_gain_kg'a gore azalandir (veri yoksa en sona
    duser) - frontend'de tiklanarak degistirilebilir. Sadece en az bir
    yavrusu olan anneler listelenir."""
    gain_by_animal = _lifetime_daily_gain_by_animal(db)
    dead_ids = set(db.scalars(select(Death.animal_id)).all())
    female_id = get_lookup_by_code(db, Gender, FEMALE_GENDER_CODE).id

    mother_alias = aliased(Animal)
    stmt = (
        select(Animal)
        .join(mother_alias, Animal.mother_id == mother_alias.id)
        .options(joinedload(Animal.mother), joinedload(Animal.gender))
        .where(Animal.mother_id.isnot(None))
    )
    by_mother: dict[uuid.UUID, list[Animal]] = {}
    mother_tag: dict[uuid.UUID, str] = {}
    for animal in db.scalars(stmt).all():
        assert animal.mother_id is not None
        by_mother.setdefault(animal.mother_id, []).append(animal)
        mother_tag[animal.mother_id] = animal.mother.tag_number

    rows: list[MotherPerformanceRead] = []
    for mother_id, offspring in by_mother.items():
        gains = [gain_by_animal[a.id] for a in offspring if a.id in gain_by_animal]
        died_count = sum(1 for a in offspring if a.id in dead_ids)
        female_count = sum(1 for a in offspring if a.gender_id == female_id)
        rows.append(
            MotherPerformanceRead(
                mother_id=mother_id,
                mother_tag_number=mother_tag[mother_id],
                offspring_count=len(offspring),
                female_count=female_count,
                male_count=len(offspring) - female_count,
                avg_daily_gain_kg=round(sum(gains) / len(gains), 3) if gains else None,
                alive_count=len(offspring) - died_count,
                died_count=died_count,
                loss_rate=round(died_count / len(offspring) * 100, 1),
            )
        )
    rows.sort(key=lambda r: (r.avg_daily_gain_kg is None, -(r.avg_daily_gain_kg or 0)))
    return rows


def list_sire_performance(db: Session) -> list[SirePerformanceRead]:
    """Baba bazinda yavru verimlilik siralamasi - list_mother_performance
    ile ayni iki metrik, boga bazinda gruplanir. Kimlik gosterimi
    OffspringBySireRead ile ayni onceliktedir (kupe no -> registry_no ->
    sire_id)."""
    gain_by_animal = _lifetime_daily_gain_by_animal(db)
    dead_ids = set(db.scalars(select(Death.animal_id)).all())
    female_id = get_lookup_by_code(db, Gender, FEMALE_GENDER_CODE).id

    stmt = (
        select(Animal)
        .join(Sire, Animal.father_sire_id == Sire.id)
        .options(joinedload(Animal.father_sire).joinedload(Sire.animal), joinedload(Animal.gender))
        .where(Animal.father_sire_id.isnot(None))
    )
    by_sire: dict[int, list[Animal]] = {}
    sire_by_id: dict[int, Sire] = {}
    for animal in db.scalars(stmt).all():
        assert animal.father_sire_id is not None and animal.father_sire is not None
        by_sire.setdefault(animal.father_sire_id, []).append(animal)
        sire_by_id[animal.father_sire_id] = animal.father_sire

    rows: list[SirePerformanceRead] = []
    for sire_id, offspring in by_sire.items():
        sire = sire_by_id[sire_id]
        gains = [gain_by_animal[a.id] for a in offspring if a.id in gain_by_animal]
        died_count = sum(1 for a in offspring if a.id in dead_ids)
        female_count = sum(1 for a in offspring if a.gender_id == female_id)
        rows.append(
            SirePerformanceRead(
                sire_id=sire.id,
                sire_tag_number=sire.animal.tag_number if sire.animal else None,
                sire_registry_no=sire.registry_no,
                sire_name=sire.display_name,
                offspring_count=len(offspring),
                female_count=female_count,
                male_count=len(offspring) - female_count,
                avg_daily_gain_kg=round(sum(gains) / len(gains), 3) if gains else None,
                alive_count=len(offspring) - died_count,
                died_count=died_count,
                loss_rate=round(died_count / len(offspring) * 100, 1),
            )
        )
    rows.sort(key=lambda r: (r.avg_daily_gain_kg is None, -(r.avg_daily_gain_kg or 0)))
    return rows


def _collapse_twin_dates(raw_dates: list[date], window_days: int = TWIN_BIRTH_WINDOW_DAYS) -> list[date]:
    """Ayni doguma ait ikiz/ucuz kayitlarini (gece yarisi ertesi gune sarkanlar
    dahil, varsayilan <=3 gun fark) tek bir dogum olayi olarak birlestirir."""
    if not raw_dates:
        return []
    ordered = sorted(raw_dates)
    events: list[date] = [ordered[0]]
    for dt in ordered[1:]:
        if (dt - events[-1]).days > window_days:
            events.append(dt)
    return events


def _build_calving_interval_rows(
    calving_dates_by_dam: dict[uuid.UUID, list[date]],
    dam_meta: dict[uuid.UUID, tuple[str, str | None]],
) -> list[CalvingIntervalRead]:
    """SAF hesaplama (DB erisimi yok, bkz. tests/test_calving_intervals.py):
    Her anne icin son iki dogum olayi arasindaki gun farkini hesaplar.
    Biyolojik olarak imkansiz (<280 gun — atik/abort veya hatali kayit) araliklar
    raporda uyari olarak isaretlenir ancak Suru Ortalamasi hesabina KATILMAZ."""
    dam_rows: list[CalvingIntervalRead] = []
    for dam_id, raw_dates in calving_dates_by_dam.items():
        events = _collapse_twin_dates(raw_dates)
        if len(events) < 2:
            continue
        previous_calving, last_calving = events[-2], events[-1]
        interval_days = (last_calving - previous_calving).days
        is_valid = interval_days >= MIN_VALID_CALVING_INTERVAL_DAYS
        if not is_valid:
            status_note = f"Geçersiz (<{MIN_VALID_CALVING_INTERVAL_DAYS} gün — atık / kayıt kontrolü)"
        elif interval_days > 400:
            status_note = "Uzun (>400 gün)"
        else:
            status_note = "Normal"
        tag_number, name = dam_meta.get(dam_id, ("—", None))
        dam_rows.append(
            CalvingIntervalRead(
                animal_id=dam_id,
                tag_number=tag_number,
                name=name,
                previous_calving_date=previous_calving,
                last_calving_date=last_calving,
                interval_days=interval_days,
                calving_count=len(events),
                is_valid_interval=is_valid,
                status_note=status_note,
            )
        )
    dam_rows.sort(key=lambda r: (not r.is_valid_interval, -r.interval_days))

    if not dam_rows:
        return []

    valid_rows = [r for r in dam_rows if r.is_valid_interval]
    if not valid_rows:
        return dam_rows

    average_interval = round(sum(r.interval_days for r in valid_rows) / len(valid_rows))
    excluded_count = len(dam_rows) - len(valid_rows)
    summary_note = (
        f"{len(valid_rows)} geçerli inek ({excluded_count} geçersiz kayıt hariç)"
        if excluded_count > 0
        else f"{len(valid_rows)} geçerli inek"
    )
    summary_row = CalvingIntervalRead(
        is_summary=True,
        tag_number="Sürü Ortalaması",
        interval_days=average_interval,
        calving_count=len(valid_rows),
        is_valid_interval=True,
        status_note=summary_note,
    )
    return [summary_row, *dam_rows]


def list_calving_intervals(db: Session) -> list[CalvingIntervalRead]:
    """Her inek icin gecmisteki TUM dogumlarini (Animal.mother_id + birth_date)
    tarihe gore siralayip son iki dogum arasindaki gun farkini (yavrulama
    araligi) hesaplar. HATALI_GIRIS iptalleri haric tutulur; 3 gun icindeki
    ikiz dogumlar tek dogum sayilir; biyolojik olarak imkansiz (<280 gun)
    araliklar raporda uyari olarak gosterilir ama Suru Ortalamasina katilmaz."""
    stmt = (
        select(Animal.mother_id, Animal.birth_date)
        .outerjoin(AnimalStatus, Animal.status_id == AnimalStatus.id)
        .where(
            Animal.mother_id.isnot(None),
            Animal.birth_date.isnot(None),
            or_(AnimalStatus.code.is_(None), AnimalStatus.code != CANCELLED_STATUS_CODE),
        )
        .order_by(Animal.mother_id, Animal.birth_date)
    )
    calving_dates_by_dam: dict[uuid.UUID, list[date]] = {}
    for mother_id, birth_date in db.execute(stmt).all():
        calving_dates_by_dam.setdefault(mother_id, []).append(birth_date)

    dam_ids = list(calving_dates_by_dam.keys())
    dams = {a.id: a for a in db.scalars(select(Animal).where(Animal.id.in_(dam_ids))).all()} if dam_ids else {}
    dam_meta = {dam_id: (dam.tag_number, dam.name) for dam_id, dam in dams.items()}
    return _build_calving_interval_rows(calving_dates_by_dam, dam_meta)


@dataclass
class _PerformanceBucket:
    source_type: str
    source_label: str
    service_count: int = 0
    pregnant_count: int = 0
    open_count: int = 0
    suspicious_count: int = 0
    pending_count: int = 0


def list_breeding_performance(db: Session, start_date: date, end_date: date) -> list[BreedingPerformanceRead]:
    """Belirtilen tarih araliginda yapilan asimlar; boga (dogal asim) ya da
    sperma partisi (suni tohumlama/embriyo) bazinda gebe kalma orani."""
    stmt = (
        select(BreedingEvent)
        .options(
            joinedload(BreedingEvent.service_method),
            joinedload(BreedingEvent.sire_animal),
            joinedload(BreedingEvent.semen_batch).joinedload(SemenBatch.sire).joinedload(Sire.animal),
        )
        .where(BreedingEvent.service_date >= start_date, BreedingEvent.service_date <= end_date)
    )
    events = list(db.scalars(stmt).all())
    latest_checks = _latest_check_by_event(db)

    buckets: dict[str, _PerformanceBucket] = {}
    for event in events:
        key = f"sire:{event.sire_animal_id}" if event.sire_animal_id is not None else f"batch:{event.semen_batch_id}"
        label = _breeding_event_sire_label(event)

        bucket = buckets.get(key)
        if bucket is None:
            bucket = _PerformanceBucket(source_type=event.service_method.name, source_label=label)
            buckets[key] = bucket

        bucket.service_count += 1
        check = latest_checks.get(event.id)
        if check is None:
            bucket.pending_count += 1
        elif check.result.code == "GEBE":
            bucket.pregnant_count += 1
        elif check.result.code in ("BOS", *PREGNANCY_LOSS_RESULT_CODES):
            bucket.open_count += 1
        else:
            bucket.suspicious_count += 1

    rows: list[BreedingPerformanceRead] = []
    for bucket in buckets.values():
        checked_total = bucket.pregnant_count + bucket.open_count
        rate = round(bucket.pregnant_count / checked_total * 100, 1) if checked_total > 0 else None
        rows.append(
            BreedingPerformanceRead(
                source_type=bucket.source_type,
                source_label=bucket.source_label,
                service_count=bucket.service_count,
                pregnant_count=bucket.pregnant_count,
                open_count=bucket.open_count,
                suspicious_count=bucket.suspicious_count,
                pending_count=bucket.pending_count,
                pregnancy_rate=rate,
            )
        )
    rows.sort(key=lambda r: (r.pregnancy_rate is None, -(r.pregnancy_rate or 0), -r.service_count))
    return rows


def list_pregnancy_check_results(db: Session, start_date: date, end_date: date) -> list[PregnancyCheckResultRead]:
    """Belirtilen tarih araliginda (check_date) yapilan tum gebelik kontrolleri ve
    dogrudan anne uzerinden bildirilen Atik / Olu Dogum (gebelik kaybi) kayitlari."""
    stmt = (
        select(PregnancyCheck)
        .options(
            joinedload(PregnancyCheck.method),
            joinedload(PregnancyCheck.result),
            joinedload(PregnancyCheck.dam),
            joinedload(PregnancyCheck.breeding_event).joinedload(BreedingEvent.dam),
        )
        .where(PregnancyCheck.check_date >= start_date, PregnancyCheck.check_date <= end_date)
        .order_by(PregnancyCheck.check_date, PregnancyCheck.id)
    )
    rows: list[PregnancyCheckResultRead] = []
    for check in db.scalars(stmt).all():
        event = check.breeding_event
        dam = check.dam or (event.dam if event is not None else None)
        if dam is None:
            continue
        rows.append(
            PregnancyCheckResultRead(
                breeding_event_id=event.id if event is not None else None,
                animal_id=dam.id,
                tag_number=dam.tag_number,
                name=dam.name,
                service_date=event.service_date if event is not None else None,
                check_date=check.check_date,
                method_name=check.method.name,
                result_name=check.result.name,
                is_suspicious=check.result.code == "SUPHELI",
                is_pregnancy_loss=check.result.code in PREGNANCY_LOSS_RESULT_CODES,
                note=check.note,
            )
        )
    return rows


def list_health_events(db: Session, start_date: date, end_date: date) -> list[HealthEventReportRead]:
    """Belirtilen tarih araliginda (event_date) kaydedilen tum saglik olaylari -
    hastalik dagilimi ve ilac kullanim sikligi bu listeden turetilir."""
    stmt = (
        select(HealthEvent)
        .options(
            joinedload(HealthEvent.animal),
            joinedload(HealthEvent.event_type),
            joinedload(HealthEvent.disease),
            joinedload(HealthEvent.medications).joinedload(HealthEventMedication.medication),
            joinedload(HealthEvent.medications).joinedload(HealthEventMedication.dosage_unit),
        )
        .where(HealthEvent.event_date >= start_date, HealthEvent.event_date <= end_date)
        .order_by(HealthEvent.event_date, HealthEvent.animal_id)
    )
    rows: list[HealthEventReportRead] = []
    for event in db.scalars(stmt).unique().all():
        medications = ", ".join(
            f"{med.medication_name} ({formatted})" if (formatted := _format_dosage(med)) else med.medication_name
            for med in event.medications
        )
        rows.append(
            HealthEventReportRead(
                animal_id=event.animal_id,
                tag_number=event.animal.tag_number,
                name=event.animal.name,
                event_date=event.event_date,
                event_type_name=event.event_type.name,
                is_illness=event.event_type.code == ILLNESS_EVENT_TYPE_CODE or event.disease_id is not None,
                disease_name=event.disease.name if event.disease else None,
                medications=medications or None,
                veterinarian_note=event.veterinarian_note,
            )
        )
    return rows


def _format_dosage(med: HealthEventMedication) -> str | None:
    if med.dosage_amount is None:
        return None
    unit = f" {med.dosage_unit_name}" if med.dosage_unit_name else ""
    return f"{med.dosage_amount}{unit}"


def list_weight_gains(db: Session, start_date: date, end_date: date) -> list[WeightGainRead]:
    """Belirtilen tarih araliginda en az iki tartisi olan hayvanlar icin, aralikta
    ilk ve son tarti arasindaki gunluk ortalama canli agirlik artisini (ADG)
    hesaplar. Anayasa m.5: ADG hicbir yerde saklanmaz, iki weight_records
    kaydindan burada turetilir."""
    stmt = (
        select(WeightRecord)
        .options(joinedload(WeightRecord.animal))
        .where(WeightRecord.weigh_date >= start_date, WeightRecord.weigh_date <= end_date)
        .order_by(WeightRecord.animal_id, WeightRecord.weigh_date)
    )
    by_animal: dict[uuid.UUID, list[WeightRecord]] = {}
    for record in db.scalars(stmt).all():
        by_animal.setdefault(record.animal_id, []).append(record)

    rows: list[WeightGainRead] = []
    for records in by_animal.values():
        if len(records) < 2:
            continue
        first, last = records[0], records[-1]
        days = (last.weigh_date - first.weigh_date).days
        if days <= 0:
            continue
        gain = last.weight_kg - first.weight_kg
        rows.append(
            WeightGainRead(
                animal_id=first.animal_id,
                tag_number=first.animal.tag_number,
                name=first.animal.name,
                first_weigh_date=first.weigh_date,
                first_weight_kg=first.weight_kg,
                last_weigh_date=last.weigh_date,
                last_weight_kg=last.weight_kg,
                days_between=days,
                weight_gain_kg=gain,
                average_daily_gain_kg=round(float(gain) / days, 3),
                note=last.note,
            )
        )
    rows.sort(key=lambda r: r.average_daily_gain_kg)
    return rows


@dataclass
class _SalesBucket:
    buyer_name: str
    sale_type_name: str
    sale_type_code: str
    sale_count: int = 0
    total_revenue: Decimal = field(default_factory=lambda: Decimal("0"))
    total_live_weight_kg: Decimal = field(default_factory=lambda: Decimal("0"))
    # Sadece canli agirligi GIRILMIS satislarin geliri - kg basina fiyati
    # bulunurken paydadaki agirlikla PAYDAKI GELIR AYNI ALT KUMEDEN gelsin
    # diye ayrica tutulur (bkz. fonksiyon dokumantasyonu).
    live_weight_revenue: Decimal = field(default_factory=lambda: Decimal("0"))
    total_carcass_weight_kg: Decimal = field(default_factory=lambda: Decimal("0"))
    carcass_weight_revenue: Decimal = field(default_factory=lambda: Decimal("0"))
    dressing_percentage_sum: float = 0.0
    dressing_percentage_count: int = 0


# Kg-bazli fiyatlanan satis tipleri (Damizlik haric - o soy/genetik degerine
# gore satilir, kg fiyati kavrami yok). Zorunlu Kesim ("ZORUNLU"), dusuk
# deger sebebiyle Kesim'den AYRI bir satis tipi olarak tanimlansa da
# (bkz. kullanici geri bildirimi - zorunlu kesimin degeri saglikli bir
# hayvaninki gibi olmuyor), fiziksel olarak yine kesim satisidir; fiyatlama
# MEKANIZMASI (canli/karkas kg, randiman) aynidir.
WEIGHT_PRICED_SALE_TYPE_CODES = ("CANLI", "KESIM", FORCED_SLAUGHTER_SALE_TYPE_CODE)
CARCASS_PRICED_SALE_TYPE_CODES = ("KESIM", FORCED_SLAUGHTER_SALE_TYPE_CODE)


def list_sales_report(db: Session, start_date: date, end_date: date) -> list[SalesReportRead]:
    """Belirtilen tarih araliginda (sale_date) yapilan satislar, ALICI+SATIS
    TIPI ikilisine gore gruplanip ozetlenir.

    Iki bilincli tasarim karari:

    1. Sadece aliciya gore degil, satis tipine (Canli/Kesim/Damizlik) gore de
       gruplanir - bunlar birbirinden tamamen farkli fiyatlama mantigina
       sahiptir (Canli ve Kesim kg basina fiyatlanir, Damizlik genelde
       soy/genetik degerine gore - agirlik onemsizdir). Ayni aliciyi tek
       kovada toplamak bu farkli mantiklari karistirip anlamsiz bir "kg
       basina ortalama fiyat" uretirdi.

    2. "kg basina ortalama fiyat", SADECE o agirlik turu GIRILMIS satislarin
       gelirinden hesaplanir (butun kovanin toplam gelirinden degil) - aksi
       halde agirligi girilmemis bir satisin geliri paydaya (agirliga)
       katkida bulunmadan payda (gelire) karisir, fiyat olması gerekenden
       yuksek cikar. Ayni sebeple canli/karkas agirlik icin gelir ayri ayri
       tutulur (bir kesim satisinda ikisi de girilmis olabilir ama SADECE
       biri girilmis satislar da vardir).

    Randiman (karkas/canli agirlik orani), sadece HER IKI agirligin da
    girildigi satislardan (fiilen sadece kesim satislarinda olur) ortalanir -
    surunun besi verimliligini gostermesi icin.

    3. Kg-basina fiyat/randiman metrikleri, satis tipine gore ANLAMLI OLUP
       OLMADIGINA bakilarak bastirilir (deger girilmis olsa bile None
       donulur) - kullanicinin bilgi amacli girdigi bir agirlik, yanlis
       bir "bu tip agirlik bazli fiyatlanir" izlenimi yaratmasin diye:
       - CANLI: sadece canli kg fiyati anlamli (karkas/randiman bastirilir).
       - KESIM / ZORUNLU (Zorunlu Kesim): hepsi anlamli, bastirma yok - ikisi
         de fiziksel olarak kesim satisidir (bkz. WEIGHT_PRICED_SALE_TYPE_CODES/
         CARCASS_PRICED_SALE_TYPE_CODES).
       - DAMIZLIK: hicbiri anlamli degil (soy/genetik degerine gore satilir,
         kg fiyati kavrami yok) - hepsi bastirilir.
       Ham agirlik TOPLAMLARI (total_live_weight_kg/total_carcass_weight_kg)
       bu kuraldan ETKILENMEZ - onlar sadece bilgi amaclidir, fiyatlama
       iddiasi tasimaz.
    """
    stmt = (
        select(Sale)
        .options(joinedload(Sale.buyer), joinedload(Sale.sale_type))
        .where(Sale.sale_date >= start_date, Sale.sale_date <= end_date)
    )
    buckets: dict[tuple[int, int], _SalesBucket] = {}
    for sale in db.scalars(stmt).all():
        key = (sale.buyer_id, sale.sale_type_id)
        bucket = buckets.get(key)
        if bucket is None:
            bucket = _SalesBucket(
                buyer_name=sale.buyer.name,
                sale_type_name=sale.sale_type.name,
                sale_type_code=sale.sale_type.code,
            )
            buckets[key] = bucket
        bucket.sale_count += 1
        bucket.total_revenue += sale.total_amount
        if sale.sale_weight_kg:
            bucket.total_live_weight_kg += sale.sale_weight_kg
            bucket.live_weight_revenue += sale.total_amount
        if sale.carcass_weight_kg:
            bucket.total_carcass_weight_kg += sale.carcass_weight_kg
            bucket.carcass_weight_revenue += sale.total_amount
        if sale.sale_weight_kg and sale.carcass_weight_kg:
            bucket.dressing_percentage_sum += float(sale.carcass_weight_kg) / float(sale.sale_weight_kg) * 100
            bucket.dressing_percentage_count += 1

    rows: list[SalesReportRead] = []
    for bucket in buckets.values():
        # bkz. fonksiyon dokumantasyonundaki 3. madde - satis tipine gore
        # hangi fiyat/randiman metriginin anlamli oldugu.
        live_price_applicable = bucket.sale_type_code in WEIGHT_PRICED_SALE_TYPE_CODES
        carcass_price_applicable = bucket.sale_type_code in CARCASS_PRICED_SALE_TYPE_CODES
        dressing_applicable = bucket.sale_type_code in CARCASS_PRICED_SALE_TYPE_CODES

        rows.append(
            SalesReportRead(
                buyer_name=bucket.buyer_name,
                sale_type_name=bucket.sale_type_name,
                sale_count=bucket.sale_count,
                total_revenue=bucket.total_revenue,
                average_sale_amount=round(float(bucket.total_revenue) / bucket.sale_count, 2),
                total_live_weight_kg=bucket.total_live_weight_kg,
                average_price_per_live_kg=(
                    round(float(bucket.live_weight_revenue) / float(bucket.total_live_weight_kg), 2)
                    if live_price_applicable and bucket.total_live_weight_kg > 0
                    else None
                ),
                total_carcass_weight_kg=bucket.total_carcass_weight_kg,
                average_price_per_carcass_kg=(
                    round(float(bucket.carcass_weight_revenue) / float(bucket.total_carcass_weight_kg), 2)
                    if carcass_price_applicable and bucket.total_carcass_weight_kg > 0
                    else None
                ),
                average_dressing_percentage=(
                    round(bucket.dressing_percentage_sum / bucket.dressing_percentage_count, 1)
                    if dressing_applicable and bucket.dressing_percentage_count > 0
                    else None
                ),
            )
        )
    rows.sort(key=lambda r: -r.total_revenue)
    return rows


@dataclass
class _FeedBucket:
    pen_code: str
    pen_name: str
    feed_item_name: str
    feed_type_name: str
    total_quantity_kg: float = 0.0
    active_days: int = 0


def _rations_overlapping(db: Session, start_date: date, end_date: date) -> list[PenRation]:
    stmt = (
        select(PenRation)
        .options(
            joinedload(PenRation.pen),
            joinedload(PenRation.items).joinedload(RationItem.feed_item).joinedload(FeedItem.feed_type),
            joinedload(PenRation.items).joinedload(RationItem.unit),
            joinedload(PenRation.items).joinedload(RationItem.scope),
        )
        .where(PenRation.start_date <= end_date, (PenRation.end_date.is_(None)) | (PenRation.end_date >= start_date))
    )
    return list(db.scalars(stmt).unique().all())


def list_feed_consumption(db: Session, start_date: date, end_date: date) -> list[FeedConsumptionRead]:
    """[start_date, end_date] ile kesisen rasyon donemlerinden, padok + yem
    urunu bazinda toplam tuketimi turetir - gunluk dagitim kaydi YOKTUR
    (bkz. app/modules/feed/models.py). Miktar, o gunku FIILI hayvan
    sayisiyla (pen_assignments) carpilarak hesaplanir, hicbir yerde
    saklanmaz (Anayasa m.4/m.5)."""
    rations = _rations_overlapping(db, start_date, end_date)
    if not rations:
        return []

    assignments_by_pen = _assignments_by_pen(db, {r.pen_id for r in rations})

    buckets: dict[tuple[int, int], _FeedBucket] = {}
    for ration in rations:
        overlap_start = max(ration.start_date, start_date)
        overlap_end = min(ration.end_date or end_date, end_date)
        if overlap_start > overlap_end:
            continue
        for item in ration.items:
            headcounts = _daily_headcounts_scoped(
                assignments_by_pen[ration.pen_id], overlap_start, overlap_end, item.scope.code
            )
            active_days = sum(1 for count in headcounts.values() if count > 0)
            key = (ration.pen_id, item.feed_item_id)
            bucket = buckets.get(key)
            if bucket is None:
                bucket = _FeedBucket(
                    pen_code=ration.pen.code,
                    pen_name=ration.pen.name,
                    feed_item_name=item.feed_item.name,
                    feed_type_name=item.feed_item.feed_type.name,
                )
                buckets[key] = bucket
            per_animal_kg = _to_kg(item.daily_quantity_per_animal, item.unit.code)
            bucket.total_quantity_kg += sum(per_animal_kg * count for count in headcounts.values())
            bucket.active_days += active_days

    rows = [
        FeedConsumptionRead(
            pen_code=b.pen_code,
            pen_name=b.pen_name,
            feed_item_name=b.feed_item_name,
            feed_type_name=b.feed_type_name,
            total_quantity_kg=round(b.total_quantity_kg, 2),
            active_days=b.active_days,
        )
        for b in buckets.values()
    ]
    rows.sort(key=lambda r: -r.total_quantity_kg)
    return rows


def _compute_non_negative_stock_kg(
    purchases_by_date: dict[date, float],
    consumed_by_date: dict[date, float],
) -> float:
    """SAF hesaplama (DB erisimi yok, bkz. tests/test_feed_stock.py):
    Alim ve gunluk tuketimleri kronolojik sirayla isler. Yem tukendiginde
    stok 0'da durur, asla eksiye gecmez; sonradan gelen yeni alim eski
    teorik acikla eritilmeden 0'dan baslayarak stoga eklenir."""
    stock_kg = 0.0
    for dt in sorted(set(purchases_by_date) | set(consumed_by_date)):
        stock_kg += purchases_by_date.get(dt, 0.0)
        stock_kg = max(0.0, stock_kg - consumed_by_date.get(dt, 0.0))
    return stock_kg


def list_feed_stock_status(db: Session, as_of_date: date | None = None) -> list[FeedStockStatusRead]:
    """Her yem urunu icin kronolojik (eksiye dusmeyen) mevcut stok ve
    agirlikli ortalama maliyetle hesaplanan stok degeri (TL). Yem tukendiginde
    stok 0 kg'da durur, eksi bakiye olusmaz (Anayasa m.5)."""
    as_of_date = as_of_date or today_istanbul()
    rows: list[FeedStockStatusRead] = []

    for feed_item in db.scalars(
        select(FeedItem).options(joinedload(FeedItem.feed_type)).order_by(FeedItem.name)
    ).all():
        purchases = db.scalars(
            select(FeedPurchase)
            .options(joinedload(FeedPurchase.unit))
            .where(FeedPurchase.feed_item_id == feed_item.id, FeedPurchase.purchase_date <= as_of_date)
        ).all()
        purchases_by_date: dict[date, float] = {}
        total_purchased_kg = 0.0
        for p in purchases:
            kg = _to_kg(p.quantity, p.unit.code)
            total_purchased_kg += kg
            purchases_by_date[p.purchase_date] = purchases_by_date.get(p.purchase_date, 0.0) + kg

        ration_items = db.scalars(
            select(RationItem)
            .join(PenRation)
            .options(
                joinedload(RationItem.unit),
                joinedload(RationItem.scope),
                joinedload(RationItem.ration),
            )
            .where(RationItem.feed_item_id == feed_item.id, PenRation.start_date <= as_of_date)
        ).unique().all()

        consumed_by_date: dict[date, float] = {}
        total_consumed_kg = 0.0
        pens_seen: dict[int, list[PenAssignment]] = {}
        for item in ration_items:
            ration = item.ration
            overlap_end = min(ration.end_date or as_of_date, as_of_date)
            if ration.start_date > overlap_end:
                continue
            if ration.pen_id not in pens_seen:
                pens_seen.update(_assignments_by_pen(db, {ration.pen_id}))
            headcounts = _daily_headcounts_scoped(pens_seen[ration.pen_id], ration.start_date, overlap_end, item.scope.code)
            per_animal_kg = _to_kg(item.daily_quantity_per_animal, item.unit.code)
            for dt, count in headcounts.items():
                day_kg = per_animal_kg * count
                if day_kg > 0:
                    total_consumed_kg += day_kg
                    consumed_by_date[dt] = consumed_by_date.get(dt, 0.0) + day_kg

        if total_purchased_kg == 0 and total_consumed_kg == 0:
            continue

        stock_kg = _compute_non_negative_stock_kg(purchases_by_date, consumed_by_date)
        avg_cost = _feed_avg_cost_per_kg(db, feed_item.id, as_of_date)
        stock_value_try = (Decimal(str(stock_kg)) * avg_cost) if avg_cost is not None else None

        rows.append(
            FeedStockStatusRead(
                feed_item_name=feed_item.name,
                feed_type_name=feed_item.feed_type.name,
                total_purchased_kg=round(total_purchased_kg, 2),
                total_consumed_kg=round(total_consumed_kg, 2),
                stock_kg=round(stock_kg, 2),
                avg_cost_per_kg_try=round(float(avg_cost), 2) if avg_cost is not None else None,
                stock_value_try=_round_money(stock_value_try) if stock_value_try is not None else None,
            )
        )
    rows.sort(key=lambda r: r.feed_item_name)
    return rows


def list_daily_ration_cost(db: Session, as_of_date: date | None = None) -> list[DailyRationCostRead]:
    """as_of_date itibariyla HER padoktaki AKTIF rasyonun gunluk maliyetini
    (TL) padok bazinda listeler - hayvan basina DEGIL PADOK TOPLAMI olarak,
    cunku bir kalem sadece buzagiya/yetiskine uygulanabildiginden (bkz.
    RationItemScope) tek bir 'hayvan basi' ortalamasi yaniltici olurdu.
    Yetiskin/buzagi sayilari sadece baglam icin gosterilir. Anayasa m.4/m.5:
    hicbir yerde saklanmaz, o anki rasyon + pen_assignments + agirlikli
    ortalama yem alim fiyatindan turetilir."""
    as_of_date = as_of_date or today_istanbul()
    rations = _rations_overlapping(db, as_of_date, as_of_date)
    if not rations:
        return []
    assignments_by_pen = _assignments_by_pen(db, {r.pen_id for r in rations})

    rows: list[DailyRationCostRead] = []
    total_cost = Decimal("0")
    for ration in rations:
        headcounts_by_scope = {
            code: _daily_headcounts_scoped(assignments_by_pen[ration.pen_id], as_of_date, as_of_date, code)[as_of_date]
            for code in ("TUMU", "BUZAGI", "YETISKIN")
        }
        pen_cost = Decimal("0")
        for item in ration.items:
            headcount = headcounts_by_scope[item.scope.code]
            per_animal_kg = _to_kg(item.daily_quantity_per_animal, item.unit.code)
            avg_cost = _feed_avg_cost_per_kg(db, item.feed_item_id, as_of_date)
            if avg_cost is None:
                continue
            pen_cost += Decimal(str(per_animal_kg * headcount)) * avg_cost
        rows.append(
            DailyRationCostRead(
                pen_code=ration.pen.code,
                pen_name=ration.pen.name,
                adult_count=headcounts_by_scope["YETISKIN"],
                calf_count=headcounts_by_scope["BUZAGI"],
                daily_cost_try=_round_money(pen_cost),
            )
        )
        total_cost += pen_cost
    rows.sort(key=lambda r: -r.daily_cost_try)
    rows.append(
        DailyRationCostRead(
            is_summary=True,
            pen_code="",
            pen_name="Sürü Toplamı",
            adult_count=sum(r.adult_count for r in rows),
            calf_count=sum(r.calf_count for r in rows),
            daily_cost_try=_round_money(total_cost),
        )
    )
    return rows


def list_feed_stock_runway(db: Session, as_of_date: date | None = None) -> list[FeedStockRunwayRead]:
    """Her yem urunu icin, mevcut stogun (bkz. list_feed_stock_status)
    GUNCEL (as_of_date itibariyla AKTIF tum rasyonlardan turetilen) toplam
    gunluk tuketim HIZIYLA kac gune yetecegini tahmin eder - GECMIS
    ortalama tuketim DEGIL, 'su anki rasyonlar/hayvan sayisiyla devam
    edilirse' varsayimidir; rasyonlar veya hayvan sayisi degisirse tahmin
    de degisir, hicbir yerde saklanmaz (Anayasa m.4/m.5)."""
    as_of_date = as_of_date or today_istanbul()
    stock_by_item = {row.feed_item_name: row for row in list_feed_stock_status(db, as_of_date)}
    if not stock_by_item:
        return []

    rations = _rations_overlapping(db, as_of_date, as_of_date)
    assignments_by_pen = _assignments_by_pen(db, {r.pen_id for r in rations})

    daily_consumption_by_item: dict[str, float] = {}
    for ration in rations:
        for item in ration.items:
            headcount = _daily_headcounts_scoped(
                assignments_by_pen[ration.pen_id], as_of_date, as_of_date, item.scope.code
            )[as_of_date]
            per_animal_kg = _to_kg(item.daily_quantity_per_animal, item.unit.code)
            daily_consumption_by_item[item.feed_item.name] = (
                daily_consumption_by_item.get(item.feed_item.name, 0.0) + per_animal_kg * headcount
            )

    rows: list[FeedStockRunwayRead] = []
    for feed_item_name, stock_row in stock_by_item.items():
        daily_kg = daily_consumption_by_item.get(feed_item_name, 0.0)
        days_remaining: int | None = None
        depletion_date: date | None = None
        if daily_kg > 0:
            days_remaining = int(stock_row.stock_kg // daily_kg) if stock_row.stock_kg > 0 else 0
            depletion_date = as_of_date + timedelta(days=days_remaining)
        rows.append(
            FeedStockRunwayRead(
                feed_item_name=feed_item_name,
                feed_type_name=stock_row.feed_type_name,
                stock_kg=stock_row.stock_kg,
                daily_consumption_kg=round(daily_kg, 2),
                days_remaining=days_remaining,
                estimated_depletion_date=depletion_date,
            )
        )
    rows.sort(key=lambda r: (r.days_remaining is None, r.days_remaining))
    return rows


def list_mixer_batch(db: Session, as_of_date: date | None = None) -> list[MixerBatchRead]:
    """as_of_date itibariyla HER padoktaki AKTIF rasyonun HER kaleminden,
    padoktaki GUNCEL (RationItem.scope'a gore filtrelenmis) hayvan sayisina
    gore mikser icin hazirlanmasi gereken toplam miktari (kg) hesaplar -
    'karma yem receteesi'. Uygulanacak Grup ve Hayvan Sayisi sutunlari
    sonucun NEDEN o sayi ciktigini seffaf gosterir (bkz.
    list_daily_ration_cost ile ayni turetme mantigi). Hayvan sayisi
    degistikce (satis/olum/dogum/padok degisimi) bir sonraki
    goruntulemede otomatik guncellenir - hicbir yerde saklanmaz (Anayasa
    m.4/m.5)."""
    as_of_date = as_of_date or today_istanbul()
    rations = _rations_overlapping(db, as_of_date, as_of_date)
    if not rations:
        return []
    assignments_by_pen = _assignments_by_pen(db, {r.pen_id for r in rations})

    rows: list[MixerBatchRead] = []
    for ration in rations:
        for item in ration.items:
            headcount = _daily_headcounts_scoped(
                assignments_by_pen[ration.pen_id], as_of_date, as_of_date, item.scope.code
            )[as_of_date]
            per_animal_kg = _to_kg(item.daily_quantity_per_animal, item.unit.code)
            rows.append(
                MixerBatchRead(
                    pen_code=ration.pen.code,
                    pen_name=ration.pen.name,
                    feed_item_name=item.feed_item.name,
                    scope_name=item.scope.name,
                    animal_count=headcount,
                    daily_quantity_per_animal=item.daily_quantity_per_animal,
                    unit_name=item.unit.name,
                    total_quantity_kg=round(per_animal_kg * headcount, 2),
                )
            )
    rows.sort(key=lambda r: (r.pen_code, r.feed_item_name))
    return rows


def list_herd_flow(db: Session, start_date: date, end_date: date) -> list[HerdFlowReportRead]:
    """Belirtilen tarih araliginda surunun giris (entry_date, kaynagina gore
    kirilim) ve cikis (satis + olum) hareketlerini ozetler, net degisimi
    hesaplar. Anayasa m.4/m.5: hicbir "hareket" tablosu yok, uc ayri modulun
    (Animal.entry_date, Sale, Death) tarih alanlarindan burada turetilir."""
    entry_stmt = (
        select(EntrySource.name, func.count(Animal.id))
        .join(EntrySource, Animal.entry_source_id == EntrySource.id)
        .where(Animal.entry_date >= start_date, Animal.entry_date <= end_date)
        .group_by(EntrySource.name)
    )
    entry_counts = db.execute(entry_stmt).all()

    sale_count = db.scalar(
        select(func.count()).select_from(Sale).where(Sale.sale_date >= start_date, Sale.sale_date <= end_date)
    ) or 0
    death_count = db.scalar(
        select(func.count()).select_from(Death).where(Death.death_date >= start_date, Death.death_date <= end_date)
    ) or 0

    rows: list[HerdFlowReportRead] = []
    total_in = 0
    for name, count in entry_counts:
        rows.append(HerdFlowReportRead(category=f"Giriş - {name}", direction="Giriş", direction_code="IN", count=count))
        total_in += count

    rows.append(HerdFlowReportRead(category="Çıkış - Satış", direction="Çıkış", direction_code="OUT", count=sale_count))
    rows.append(HerdFlowReportRead(category="Çıkış - Ölüm", direction="Çıkış", direction_code="OUT", count=death_count))
    total_out = sale_count + death_count

    rows.append(
        HerdFlowReportRead(category="Net Değişim", direction="Net", direction_code="NET", count=total_in - total_out)
    )
    return rows


def _death_age_group(animal: Animal, at_date: date) -> str:
    if animal.birth_date is None:
        return "Yetişkin (7+ Ay)"
    age_months = full_months_between(animal.birth_date, at_date)
    return "Buzağı (0-7 Ay)" if age_months < CALF_MAX_MONTHS else "Yetişkin (7+ Ay)"


def list_death_losses(db: Session, start_date: date, end_date: date, today: date | None = None) -> list[DeathLossReportRead]:
    """Belirtilen tarih araliginda (death_date) olen hayvanlari, olum aninda ki
    yasina gore buzagi/yetiskin diye ikiye ayirip neden dagilimi ve kayip
    oranini (o kategorideki mevcut aktif hayvan sayisina oranla) hesaplar.

    Zorunlu Kesim (bkz. FORCED_SLAUGHTER_SALE_TYPE_CODE) satislari da AYNI
    yas kirilimiyla, ama ayri satirlarda/oranlarda eklenir - kullanici geri
    bildirimi: zorunlu kesim biyolojik olum degildir (bir miktar satis geliri
    getirir), bu yuzden olum sayisi/oranina KARISTIRILMAZ; ekonomik kayip
    olarak ayrica izlenebilsin diye kendi sayisi/orani vardir. "Neden
    Dagilimi" icin DeathReason gibi yapilandirilmis bir alan olmadigindan
    (bkz. tasarim karari) satisin serbest metin Not alani kullanilir."""
    today = today or today_istanbul()
    stmt = (
        select(Death)
        .options(joinedload(Death.animal), joinedload(Death.death_reason))
        .where(Death.death_date >= start_date, Death.death_date <= end_date)
    )
    groups = ("Buzağı (0-7 Ay)", "Yetişkin (7+ Ay)")
    death_counts: dict[str, int] = {g: 0 for g in groups}
    reason_counts: dict[str, dict[str, int]] = {g: {} for g in groups}
    for death in db.scalars(stmt).all():
        group = _death_age_group(death.animal, death.death_date)
        death_counts[group] += 1
        reason_name = death.death_reason.name
        reason_counts[group][reason_name] = reason_counts[group].get(reason_name, 0) + 1

    # FORCED_SLAUGHTER_SALE_TYPE_CODE, kullanicinin SONRADAN eklemis olabilecegi
    # ozel bir satis tipidir (seed'de yok) - henuz eklenmemis bir kurulumda
    # (orn. yerel gelistirme veritabani) rapor CRASH OLMAMALI, sadece bu
    # kategori 0 ile gorunmelidir.
    forced_counts: dict[str, int] = {g: 0 for g in groups}
    forced_notes: dict[str, list[str]] = {g: [] for g in groups}
    try:
        forced_slaughter_type_id = get_lookup_by_code(db, SaleType, FORCED_SLAUGHTER_SALE_TYPE_CODE).id
    except NotFoundError:
        forced_slaughter_type_id = None
    if forced_slaughter_type_id is not None:
        forced_stmt = (
            select(Sale)
            .options(joinedload(Sale.animal))
            .where(
                Sale.sale_type_id == forced_slaughter_type_id,
                Sale.sale_date >= start_date,
                Sale.sale_date <= end_date,
            )
        )
        for sale in db.scalars(forced_stmt).all():
            group = _death_age_group(sale.animal, sale.sale_date)
            forced_counts[group] += 1
            if sale.note:
                forced_notes[group].append(sale.note)

    active_counts: dict[str, int] = {g: 0 for g in groups}
    for animal, age_months in _active_animals_with_age(db, today):
        key = "Buzağı (0-7 Ay)" if age_months < CALF_MAX_MONTHS else "Yetişkin (7+ Ay)"
        active_counts[key] += 1

    rows: list[DeathLossReportRead] = []
    for group in groups:
        dcount = death_counts[group]
        acount = active_counts[group]
        breakdown = ", ".join(
            f"{name} ({count})" for name, count in sorted(reason_counts[group].items(), key=lambda kv: -kv[1])
        )
        rate = round(dcount / (dcount + acount) * 100, 1) if (dcount + acount) > 0 else None
        rows.append(
            DeathLossReportRead(
                age_group=group,
                death_count=dcount,
                reason_breakdown=breakdown,
                current_active_count=acount,
                loss_rate=rate,
            )
        )

    # Iki grubun BIRLESIK toplami - dashboard'daki "Yillik Kayip Orani"
    # tek bir suru-geneli oran verdigi icin (bkz. get_dashboard_summary),
    # buradaki ayri buzagi/yetiskin satirlarindan dogrudan karsilastirma
    # yapilamiyordu. Bu satir aynı hesabi (toplam olum / toplam olum+aktif)
    # burada da gosterip iki rakamin neden farkli oldugunu gorunur kilar.
    total_dcount = sum(death_counts.values())
    total_acount = sum(active_counts.values())
    total_reason_counts: dict[str, int] = {}
    for group_reasons in reason_counts.values():
        for name, count in group_reasons.items():
            total_reason_counts[name] = total_reason_counts.get(name, 0) + count
    total_breakdown = ", ".join(
        f"{name} ({count})" for name, count in sorted(total_reason_counts.items(), key=lambda kv: -kv[1])
    )
    total_rate = round(total_dcount / (total_dcount + total_acount) * 100, 1) if (total_dcount + total_acount) > 0 else None
    rows.append(
        DeathLossReportRead(
            age_group="Toplam",
            death_count=total_dcount,
            reason_breakdown=total_breakdown,
            current_active_count=total_acount,
            loss_rate=total_rate,
            is_summary=True,
        )
    )

    # Zorunlu Kesim - olum satirlariyla AYNI yas kirilimi, AYRI sayac/oran
    # (bkz. fonksiyon dokumantasyonu - olum oranina karistirilmaz).
    for group in groups:
        fcount = forced_counts[group]
        acount = active_counts[group]
        breakdown = ", ".join(forced_notes[group])
        rate = round(fcount / (fcount + acount) * 100, 1) if (fcount + acount) > 0 else None
        rows.append(
            DeathLossReportRead(
                age_group=f"{group} - Zorunlu Kesim",
                death_count=fcount,
                reason_breakdown=breakdown,
                current_active_count=acount,
                loss_rate=rate,
            )
        )

    total_fcount = sum(forced_counts.values())
    total_forced_breakdown = ", ".join(note for notes in forced_notes.values() for note in notes)
    total_forced_rate = (
        round(total_fcount / (total_fcount + total_acount) * 100, 1) if (total_fcount + total_acount) > 0 else None
    )
    rows.append(
        DeathLossReportRead(
            age_group="Toplam - Zorunlu Kesim",
            death_count=total_fcount,
            reason_breakdown=total_forced_breakdown,
            current_active_count=total_acount,
            loss_rate=total_forced_rate,
            is_summary=True,
        )
    )
    return rows


def _active_animals_with_age(db: Session, today: date) -> list[tuple[Animal, int]]:
    active_id = get_lookup_by_code(db, AnimalStatus, ACTIVE_STATUS_CODE).id
    stmt = (
        select(Animal)
        .options(
            joinedload(Animal.gender),
            joinedload(Animal.mother),
            joinedload(Animal.father_sire).joinedload(Sire.animal),
            joinedload(Animal.breed),
            joinedload(Animal.birth_type),
        )
        .where(Animal.status_id == active_id, Animal.birth_date.isnot(None))
        .order_by(Animal.birth_date)
    )
    return [(a, full_months_between(a.birth_date, today)) for a in db.scalars(stmt).all()]


def list_animals_by_status(db: Session, status_ids: list[int] | None = None, today: date | None = None) -> list[YoungAnimalRead]:
    """Hayvanlari (istege bagli) durum (AnimalStatus) filtresine gore
    listeler - status_ids bos/None ise HERHANGI BIR durumdaki tum
    hayvanlar doner (calves/heifers-steers'in aksine yas araligina gore
    filtrelemez). Yas gibi turetilmis alanlar (bkz. full_months_between)
    hicbir yerde saklanmaz, yalnizca burada hesaplanir."""
    today = today or today_istanbul()
    stmt = (
        select(Animal)
        .options(
            joinedload(Animal.gender),
            joinedload(Animal.mother),
            joinedload(Animal.father_sire).joinedload(Sire.animal),
            joinedload(Animal.breed),
            joinedload(Animal.status),
        )
        .order_by(Animal.birth_date, Animal.tag_number)
    )
    if status_ids:
        stmt = stmt.where(Animal.status_id.in_(status_ids))
    rows: list[YoungAnimalRead] = []
    for animal in db.scalars(stmt).all():
        age_months = full_months_between(animal.birth_date, today) if animal.birth_date else None
        rows.append(
            YoungAnimalRead(
                animal_id=animal.id,
                tag_number=animal.tag_number,
                name=animal.name,
                gender_name=animal.gender.name,
                breed_name=animal.breed.name if animal.breed else None,
                status_name=animal.status.name,
                entry_value=animal.entry_value,
                birth_date=animal.birth_date,
                age_months=age_months,
                age_days=(today - animal.birth_date).days if animal.birth_date else None,
                age_remainder_days=(
                    remaining_days_after_months(animal.birth_date, today, age_months)
                    if animal.birth_date and age_months is not None
                    else None
                ),
                mother_tag_number=animal.mother.tag_number if animal.mother else None,
                father_sire_name=animal.father_sire.display_name if animal.father_sire else None,
                note=animal.note,
            )
        )
    return rows


def list_calves(db: Session, today: date | None = None) -> list[YoungAnimalRead]:
    today = today or today_istanbul()
    rows: list[YoungAnimalRead] = []
    for animal, age_months in _active_animals_with_age(db, today):
        if not (0 <= age_months < CALF_MAX_MONTHS):
            continue
        rows.append(_to_young_animal_read(animal, age_months, today))
    return rows


def list_heifers_and_steers(db: Session, today: date | None = None) -> list[YoungAnimalRead]:
    today = today or today_istanbul()
    rows: list[YoungAnimalRead] = []
    for animal, age_months in _active_animals_with_age(db, today):
        if not (CALF_MAX_MONTHS <= age_months < BREEDING_AGE_MONTHS):
            continue
        rows.append(_to_young_animal_read(animal, age_months, today))
    return rows


def _to_young_animal_read(animal: Animal, age_months: int, today: date) -> YoungAnimalRead:
    return YoungAnimalRead(
        animal_id=animal.id,
        tag_number=animal.tag_number,
        name=animal.name,
        gender_name=animal.gender.name,
        breed_name=animal.breed.name if animal.breed else None,
        birth_type_name=animal.birth_type.name if animal.birth_type else None,
        birth_date=animal.birth_date,
        age_months=age_months,
        age_days=(today - animal.birth_date).days if animal.birth_date else None,
        age_remainder_days=(
            remaining_days_after_months(animal.birth_date, today, age_months) if animal.birth_date else None
        ),
        mother_tag_number=animal.mother.tag_number if animal.mother else None,
        father_sire_name=animal.father_sire.display_name if animal.father_sire else None,
        note=animal.note,
    )


def _format_percent_share(value: Decimal) -> str:
    """"25.00" -> "25", "12.50" -> "12.5" - DEFAULT_PEDIGREE_GENERATIONS
    derinliginde her pay hep 2 ondalikta TAM ifade edilebilir (100'un
    art arda 2'ye bolunmesi - 6.25'ten daha ince kesir cikmaz), o yuzden
    burada yuvarlama degil sadece gereksiz sifirlarin temizlenmesi var."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text


def _genetic_composition_text(db: Session, animal_id: uuid.UUID, breed_names: dict[int, str]) -> str:
    """Bir hayvanin soy agacindan (bkz. animal/service.py
    get_animal_genetic_composition) turetilen irk karmasini tek bir
    okunur metinde ozetler - orn. "Angus %25, Hereford %25, Şarole %50,
    Belirsiz %25". list_genetic_composition (tum suru) ve hayvan profili
    PDF'i (tek hayvan) arasinda ORTAK - tek bir yerde tanimli."""
    composition = animal_service.get_animal_genetic_composition(db, animal_id)
    known_total = sum(composition.values(), Decimal("0"))
    parts = sorted(composition.items(), key=lambda item: -item[1])
    text_parts = [f"{breed_names.get(breed_id, '?')} %{_format_percent_share(share)}" for breed_id, share in parts]
    if known_total < Decimal("100"):
        text_parts.append(f"Belirsiz %{_format_percent_share(Decimal('100') - known_total)}")
    return ", ".join(text_parts)


def get_animal_genetic_composition_text(db: Session, animal_id: uuid.UUID) -> str | None:
    """Tek bir hayvan icin _genetic_composition_text - Hayvan Profili gibi
    tek-hayvanlik sayfalar/PDF'ler icin (bkz. reports/router.py). Hayvan
    yoksa None doner."""
    animal = db.get(Animal, animal_id)
    if animal is None:
        return None
    breed_names = {breed.id: breed.name for breed in db.scalars(select(Breed)).all()}
    return _genetic_composition_text(db, animal_id, breed_names)


def list_genetic_composition(db: Session) -> list[GeneticCompositionRead]:
    """Aktif surudeki her hayvanin soy agacindan (bkz. animal/service.py
    get_animal_genetic_composition) turetilen irk karmasini tek bir
    okunur metin sutununda ozetler - orn. "Angus %25, Hereford %25,
    Şarole %50, Belirsiz %25". crossbreed_ratio gibi elle girilen/
    saklanan bir alan YOKTUR (bkz. kullanici geri bildirimi) - hepsi
    istek aninda mother_id/father_sire_id zincirinden hesaplanir
    (Anayasa m.4/m.5)."""
    active_id = get_lookup_by_code(db, AnimalStatus, ACTIVE_STATUS_CODE).id
    animals = db.scalars(
        select(Animal).where(Animal.status_id == active_id).order_by(Animal.birth_date, Animal.tag_number)
    ).all()
    breed_names = {breed.id: breed.name for breed in db.scalars(select(Breed)).all()}

    rows: list[GeneticCompositionRead] = []
    for animal in animals:
        rows.append(
            GeneticCompositionRead(
                animal_id=animal.id,
                tag_number=animal.tag_number,
                birth_date=animal.birth_date,
                composition_text=_genetic_composition_text(db, animal.id, breed_names),
            )
        )
    return rows


def list_pen_occupancy(db: Session) -> list[PenOccupancyRead]:
    active_id = get_lookup_by_code(db, AnimalStatus, ACTIVE_STATUS_CODE).id
    counts_stmt = (
        select(PenAssignment.pen_id, func.count(PenAssignment.id))
        .join(Animal, PenAssignment.animal_id == Animal.id)
        .where(PenAssignment.removed_date.is_(None), Animal.status_id == active_id)
        .group_by(PenAssignment.pen_id)
    )
    counts = dict(db.execute(counts_stmt).all())
    rows: list[PenOccupancyRead] = []
    for pen in db.scalars(select(Pen).order_by(Pen.code)).all():
        current_count = counts.get(pen.id, 0)
        occupancy_rate = round(current_count / pen.capacity * 100, 1) if pen.capacity else None
        rows.append(
            PenOccupancyRead(
                pen_id=pen.id,
                code=pen.code,
                name=pen.name,
                capacity=pen.capacity,
                current_count=current_count,
                occupancy_rate=occupancy_rate,
            )
        )
    return rows


def get_herd_inventory(db: Session, today: date | None = None) -> HerdInventoryRead:
    today = today or today_istanbul()
    female_id = get_lookup_by_code(db, Gender, FEMALE_GENDER_CODE).id
    male_id = get_lookup_by_code(db, Gender, MALE_GENDER_CODE).id
    active_id = get_lookup_by_code(db, AnimalStatus, ACTIVE_STATUS_CODE).id

    status_counts_stmt = (
        select(AnimalStatus.code, func.count(Animal.id))
        .join(AnimalStatus, Animal.status_id == AnimalStatus.id)
        .group_by(AnimalStatus.code)
    )
    by_status = dict(db.execute(status_counts_stmt).all())

    gender_counts_stmt = (
        select(Animal.gender_id, func.count(Animal.id)).where(Animal.status_id == active_id).group_by(Animal.gender_id)
    )
    gender_counts = dict(db.execute(gender_counts_stmt).all())

    # Yas kovalarina (buzagi/duve-dana/yetiskin) sadece dogum tarihi girilmis
    # aktif hayvanlar dahil olur - satin alinip dogum tarihi bilinmeyen
    # hayvanlar bu kovalara giremez ama genel cinsiyet toplamlarina girer.
    active_with_age = _active_animals_with_age(db, today)
    calves_count = sum(1 for _, m in active_with_age if 0 <= m < CALF_MAX_MONTHS)
    heifers_steers_count = sum(1 for _, m in active_with_age if CALF_MAX_MONTHS <= m < BREEDING_AGE_MONTHS)
    breeding_age_female_count = sum(1 for a, m in active_with_age if a.gender_id == female_id and m >= BREEDING_AGE_MONTHS)
    adult_male_count = sum(1 for a, m in active_with_age if a.gender_id == male_id and m >= BREEDING_AGE_MONTHS)

    return HerdInventoryRead(
        total_active=by_status.get(ACTIVE_STATUS_CODE, 0),
        by_status=by_status,
        female_active=gender_counts.get(female_id, 0),
        male_active=gender_counts.get(male_id, 0),
        calves_count=calves_count,
        heifers_steers_count=heifers_steers_count,
        breeding_age_female_count=breeding_age_female_count,
        adult_male_count=adult_male_count,
    )


def list_herd_status_summary(db: Session, today: date | None = None) -> list[HerdStatusSummaryRead]:
    """Surunun guncel durumunun tek tabloda ozeti - Aktif Hayvanlar
    raporundaki yas kovalarini (Buzagi/Duve-Tosun/Yetiskin Erkek) ile
    Tohumlanacak Hayvanlar + Tohumlu ve Gebe Hayvanlar raporlarindaki
    ureme alt-durumlarini BIRLESTIRIR.

    "Dogurgan Yasta Disi" ara toplami, altindaki 7 ureme alt-durumunun
    toplamina TAM OLARAK esittir: her aktif disi _classify_female'de bu 7
    durumdan (candidate_new, postpartum_waiting, candidate_postpartum,
    open, pending, suspicious, pregnant) birine ya da "none"a duser;
    "none" sadece 12 aydan kucuk ya da dogum tarihi bilinmeyen disilerde
    olusur ve zaten dogurgan yas kovasina hic girmez (bkz. dosya basi
    docstring, get_herd_inventory). Yeni bir hesap eklemez, sadece
    get_herd_inventory + list_breeding_candidates + list_bred_animals
    sonuclarini yeniden duzenler.
    """
    today = today or today_istanbul()
    inventory = get_herd_inventory(db, today)
    classified = _classify_all_active_females(db, today)
    cycle_end_by_dam = _latest_cycle_end_by_dam(db)
    service_dates_by_dam = _bulk_service_dates_by_dam(db)
    confirmed_dates_by_dam = _bulk_confirmed_pregnancy_service_dates_by_dam(db)
    candidates = list_breeding_candidates(
        db,
        today,
        _classified=classified,
        _cycle_end_by_dam=cycle_end_by_dam,
        _service_dates_by_dam=service_dates_by_dam,
        _confirmed_dates_by_dam=confirmed_dates_by_dam,
    )
    bred = list_bred_animals(
        db,
        today,
        _classified=classified,
        _cycle_end_by_dam=cycle_end_by_dam,
        _service_dates_by_dam=service_dates_by_dam,
        _confirmed_dates_by_dam=confirmed_dates_by_dam,
    )
    return _build_herd_status_summary(inventory, candidates, bred)


def _build_herd_status_summary(
    inventory: HerdInventoryRead,
    candidates: list[BreedingCandidateRead],
    bred: list[BredAnimalRead],
) -> list[HerdStatusSummaryRead]:
    candidate_counts = {"candidate_new": 0, "postpartum_waiting": 0, "candidate_postpartum": 0, "open": 0}
    for c in candidates:
        if c.reason_code in candidate_counts:
            candidate_counts[c.reason_code] += 1

    bred_counts = {"Tohumlu": 0, "Şüpheli": 0, "Gebe": 0}
    for b in bred:
        if b.check_status in bred_counts:
            bred_counts[b.check_status] += 1

    return [
        HerdStatusSummaryRead(category="Buzağı", count=inventory.calves_count),
        HerdStatusSummaryRead(category="Düve/Tosun", count=inventory.heifers_steers_count),
        HerdStatusSummaryRead(
            category="Doğurgan Yaştaki Dişi (Toplam)", count=inventory.breeding_age_female_count, is_total=True
        ),
        HerdStatusSummaryRead(
            category="Tohumlanacak (İlk Tohumlama)", count=candidate_counts["candidate_new"], level=1
        ),
        HerdStatusSummaryRead(
            category="Post Partum (Bekliyor)", count=candidate_counts["postpartum_waiting"], level=1
        ),
        HerdStatusSummaryRead(
            category="Tohumlanacak (Doğum Sonrası)", count=candidate_counts["candidate_postpartum"], level=1
        ),
        HerdStatusSummaryRead(category="Tekrar Kızgınlık / Boş", count=candidate_counts["open"], level=1),
        HerdStatusSummaryRead(category="Tohumlu (Kontrol Bekliyor)", count=bred_counts["Tohumlu"], level=1),
        HerdStatusSummaryRead(
            category="Şüpheli (Tekrar Kontrol Gerekli)", count=bred_counts["Şüpheli"], level=1
        ),
        HerdStatusSummaryRead(category="Gebe", count=bred_counts["Gebe"], level=1),
        HerdStatusSummaryRead(category="Yetişkin Erkek", count=inventory.adult_male_count),
        HerdStatusSummaryRead(category="Toplam Aktif", count=inventory.total_active, is_total=True),
    ]


def get_dashboard_summary(db: Session, today: date | None = None) -> DashboardSummaryRead:
    today = today or today_istanbul()
    inventory = get_herd_inventory(db, today)
    bred_animals = list_bred_animals(db, today)
    pen_occupancy = list_pen_occupancy(db)

    capacities = [p for p in pen_occupancy if p.capacity]
    pen_occupancy_rate = (
        round(sum(p.current_count for p in capacities) / sum(p.capacity for p in capacities) * 100, 1)
        if capacities
        else None
    )

    calving_intervals = list_calving_intervals(db)
    summary_interval = next((r for r in calving_intervals if r.is_summary), None)
    average_calving_interval = summary_interval.interval_days if summary_interval else None

    # is_summary=True satiri (Toplam) zaten buzagi+yetiskin toplami oldugu
    # icin disarida birakiliyor - yoksa cift sayim olurdu.
    yearly_losses = [r for r in list_death_losses(db, today - timedelta(days=365), today, today) if not r.is_summary]
    total_deaths = sum(r.death_count for r in yearly_losses)
    total_active_for_loss = sum(r.current_active_count for r in yearly_losses)
    annual_loss_rate = (
        round(total_deaths / (total_deaths + total_active_for_loss) * 100, 1)
        if (total_deaths + total_active_for_loss) > 0
        else None
    )

    breeding_candidates = list_breeding_candidates(db, today)

    # "Büyüme Döneminde" (henüz sütten kesim yaşına gelmemiş, kaderi
    # kesinleşmemiş) satırlar HARİÇ - yoksa yakın zamanda doğan, henüz
    # kaybedilmemiş ama sütten de kesilmemiş buzağılar oranı yapay
    # düşürürdü. Payda tekil dam (anne) sayısıdır (bkz. modül geneli
    # docstring) - "100 ineğe karşılık kaç buzağı sütten kesiliyor".
    resolved_calf_losses = [
        r for r in list_calf_loss_analysis(db, today - timedelta(days=365), today, today) if r.outcome_category != "Büyüme Döneminde"
    ]
    weaned_count = sum(1 for r in resolved_calf_losses if r.outcome_category == "Sütten Kesildi")
    dam_count = len({r.mother_tag_number for r in resolved_calf_losses if r.mother_tag_number is not None})
    weaning_rate_per_100_cows = round(weaned_count / dam_count * 100, 1) if dam_count > 0 else None

    return DashboardSummaryRead(
        active_animal_count=inventory.total_active,
        # "Post Partum" (henuz dogum sonrasi bekleme suresini tamamlamamis,
        # bilgi amacli) haric - bu sayac SADECE gercekten aksiyon gerektiren
        # (tohumlanmaya hazir) hayvanlari yansitir.
        breeding_candidate_count=sum(1 for c in breeding_candidates if c.reason_code != "postpartum_waiting"),
        pregnancy_check_due_count=sum(1 for b in bred_animals if b.pregnancy_check_due),
        pregnant_count=sum(1 for b in bred_animals if b.check_status == "Gebe"),
        repeat_breeder_count=sum(1 for c in breeding_candidates if c.reason == "Tekrar Kızgınlık / Boş"),
        calves_count=inventory.calves_count,
        heifers_steers_count=inventory.heifers_steers_count,
        pen_occupancy_rate=pen_occupancy_rate,
        average_calving_interval_days=average_calving_interval,
        annual_loss_rate=annual_loss_rate,
        weaning_rate_per_100_cows=weaning_rate_per_100_cows,
        weaned_calf_count=weaned_count,
        weaning_dam_count=dam_count,
    )


def get_daily_overview(db: Session, today: date | None = None, include_kpis: bool = False) -> DailyOverviewRead:
    """Gunluk Ozet (/dashboard) sayfasi icin tek birlesik servis.
    Her alt raporu yalnizca 1 kez hesaplar (eski 7 paralel istekteki
    mukerrer sorgulari ortadan kaldirir). Yillik agir KPI'lar sadece
    include_kpis=True istendiginde hesaplanir."""
    today = today or today_istanbul()
    inventory = get_herd_inventory(db, today)
    classified = _classify_all_active_females(db, today)
    cycle_end_by_dam, previous_loss_by_dam = _latest_cycle_info_by_dam(db)
    service_dates_by_dam = _bulk_service_dates_by_dam(db)
    confirmed_dates_by_dam = _bulk_confirmed_pregnancy_service_dates_by_dam(db)
    breeding_candidates = list_breeding_candidates(
        db,
        today,
        _classified=classified,
        _cycle_end_by_dam=cycle_end_by_dam,
        _previous_loss_by_dam=previous_loss_by_dam,
        _service_dates_by_dam=service_dates_by_dam,
        _confirmed_dates_by_dam=confirmed_dates_by_dam,
    )
    bred_animals = list_bred_animals(
        db,
        today,
        _classified=classified,
        _cycle_end_by_dam=cycle_end_by_dam,
        _previous_loss_by_dam=previous_loss_by_dam,
        _service_dates_by_dam=service_dates_by_dam,
        _confirmed_dates_by_dam=confirmed_dates_by_dam,
    )
    herd_status_summary = _build_herd_status_summary(inventory, breeding_candidates, bred_animals)
    pen_occupancy = list_pen_occupancy(db)
    withdrawal_periods = list_active_withdrawal_periods(db, today)

    capacities = [p for p in pen_occupancy if p.capacity]
    pen_occupancy_rate = (
        round(sum(p.current_count for p in capacities) / sum(p.capacity for p in capacities) * 100, 1)
        if capacities
        else None
    )

    average_calving_interval: float | None = None
    annual_loss_rate: float | None = None
    weaning_rate_per_100_cows: float | None = None
    weaned_count = 0
    dam_count = 0

    if include_kpis:
        calving_intervals = list_calving_intervals(db)
        summary_interval = next((r for r in calving_intervals if r.is_summary), None)
        average_calving_interval = summary_interval.interval_days if summary_interval else None

        yearly_losses = [
            r for r in list_death_losses(db, today - timedelta(days=365), today, today) if not r.is_summary
        ]
        total_deaths = sum(r.death_count for r in yearly_losses)
        total_active_for_loss = sum(r.current_active_count for r in yearly_losses)
        annual_loss_rate = (
            round(total_deaths / (total_deaths + total_active_for_loss) * 100, 1)
            if (total_deaths + total_active_for_loss) > 0
            else None
        )

        resolved_calf_losses = [
            r
            for r in list_calf_loss_analysis(db, today - timedelta(days=365), today, today)
            if r.outcome_category != "Büyüme Döneminde"
        ]
        weaned_count = sum(1 for r in resolved_calf_losses if r.outcome_category == "Sütten Kesildi")
        dam_count = len({r.mother_tag_number for r in resolved_calf_losses if r.mother_tag_number is not None})
        weaning_rate_per_100_cows = round(weaned_count / dam_count * 100, 1) if dam_count > 0 else None

    return DailyOverviewRead(
        inventory=inventory,
        herd_status_summary=herd_status_summary,
        pen_occupancy=pen_occupancy,
        breeding_candidates=breeding_candidates,
        bred_animals=bred_animals,
        withdrawal_periods=withdrawal_periods,
        pen_occupancy_rate=pen_occupancy_rate,
        average_calving_interval_days=average_calving_interval,
        annual_loss_rate=annual_loss_rate,
        weaning_rate_per_100_cows=weaning_rate_per_100_cows,
        weaned_calf_count=weaned_count,
        weaning_dam_count=dam_count,
    )


# --- Maliyet / Verimlilik / Kârlılık ---
#
# Bu bolumdeki raporlar, TL tutarlarin yaninda TCMB'nin gunluk kur XML
# servisinden (bkz. app/modules/fx) turetilen USD karsiliklarini da
# dondurur. Her TL tutari KENDI GERCEK TARIHINDEKI kurla cevrilir (bugunun
# kuruyla degil) - boylece tarihsel maliyet hic degistirilmeden, yuksek TL
# enflasyonuna ragmen donemler arasi karsilastirilabilir hale gelir. Kur
# bulunamazsa (ag hatasi) o kalem USD toplamina 0 katkida bulunur - rapor
# yine de TL rakamlariyla eksiksiz kalir (Anayasa m.4/m.5: hicbir USD
# degeri saklanmaz, her istek burada yeniden hesaplanir).

_MONEY_QUANTIZE = Decimal("0.01")


def _round_money(value: Decimal) -> Decimal:
    return value.quantize(_MONEY_QUANTIZE)


def _try_to_usd(db: Session, try_amount: Decimal, on_date: date) -> Decimal:
    if try_amount == 0:
        return Decimal("0")
    rate = fx_service.get_cached_usd_try_rate(db, on_date)
    if not rate:
        return Decimal("0")
    return try_amount / rate


@dataclass
class _PenEfficiencyBucket:
    code: str
    name: str
    total_feed_quantity_kg: float = 0.0
    total_feed_cost_try: Decimal = field(default_factory=lambda: Decimal("0"))
    total_feed_cost_usd: Decimal = field(default_factory=lambda: Decimal("0"))
    total_weight_gain_kg: Decimal = field(default_factory=lambda: Decimal("0"))


def list_pen_efficiency(db: Session, start_date: date, end_date: date) -> list[PenEfficiencyRead]:
    """Padok bazinda yem donusum orani (FCR) ve kg canli agirlik basina
    maliyet. Toplam yem (miktar + maliyet, TL/USD), [start_date, end_date]
    ile kesisen rasyon donemlerinden (bkz. list_feed_consumption ile ayni
    turetme mantigi); toplam kilo artisi ise pen_assignments araliklariyla
    KESISEN weight_records ciftlerinden (ilk/son tarti farki) turetilir -
    bir hayvan donem icinde padok degistirse bile kilosu dogru padoga
    yazilir (Anayasa m.4/m.5: hicbir yerde saklanmaz)."""
    buckets: dict[int, _PenEfficiencyBucket] = {}

    rations = _rations_overlapping(db, start_date, end_date)
    assignments_by_pen = _assignments_by_pen(db, {r.pen_id for r in rations})

    for ration in rations:
        overlap_start = max(ration.start_date, start_date)
        overlap_end = min(ration.end_date or end_date, end_date)
        if overlap_start > overlap_end:
            continue
        bucket = buckets.get(ration.pen_id)
        if bucket is None:
            bucket = _PenEfficiencyBucket(code=ration.pen.code, name=ration.pen.name)
            buckets[ration.pen_id] = bucket
        for item in ration.items:
            headcounts = _daily_headcounts_scoped(
                assignments_by_pen[ration.pen_id], overlap_start, overlap_end, item.scope.code
            )
            per_animal_kg = _to_kg(item.daily_quantity_per_animal, item.unit.code)
            total_kg = sum(per_animal_kg * count for count in headcounts.values())
            bucket.total_feed_quantity_kg += total_kg
            avg_cost = _feed_avg_cost_per_kg(db, item.feed_item_id, end_date)
            if avg_cost is not None:
                cost_try = Decimal(str(total_kg)) * avg_cost
                bucket.total_feed_cost_try += cost_try
                bucket.total_feed_cost_usd += _try_to_usd(db, cost_try, end_date)

    assignment_stmt = select(PenAssignment).where(
        PenAssignment.assigned_date <= end_date,
        (PenAssignment.removed_date.is_(None)) | (PenAssignment.removed_date >= start_date),
    )
    for assignment in db.scalars(assignment_stmt).all():
        window_start = max(assignment.assigned_date, start_date)
        window_end = min(assignment.removed_date or end_date, end_date)
        if window_start > window_end:
            continue
        weight_stmt = (
            select(WeightRecord)
            .where(
                WeightRecord.animal_id == assignment.animal_id,
                WeightRecord.weigh_date >= window_start,
                WeightRecord.weigh_date <= window_end,
            )
            .order_by(WeightRecord.weigh_date)
        )
        records = list(db.scalars(weight_stmt).all())
        if len(records) < 2:
            continue
        bucket = buckets.get(assignment.pen_id)
        if bucket is None:
            pen = db.get(Pen, assignment.pen_id)
            if pen is None:
                continue
            bucket = _PenEfficiencyBucket(code=pen.code, name=pen.name)
            buckets[assignment.pen_id] = bucket
        bucket.total_weight_gain_kg += records[-1].weight_kg - records[0].weight_kg

    rows: list[PenEfficiencyRead] = []
    for pen_id, bucket in buckets.items():
        gain = float(bucket.total_weight_gain_kg)
        fcr = round(bucket.total_feed_quantity_kg / gain, 2) if gain > 0 else None
        cost_per_kg_try = round(float(bucket.total_feed_cost_try) / gain, 2) if gain > 0 else None
        cost_per_kg_usd = round(float(bucket.total_feed_cost_usd) / gain, 2) if gain > 0 else None
        rows.append(
            PenEfficiencyRead(
                pen_id=pen_id,
                code=bucket.code,
                name=bucket.name,
                total_feed_quantity_kg=round(bucket.total_feed_quantity_kg, 2),
                total_feed_cost_try=_round_money(bucket.total_feed_cost_try),
                total_feed_cost_usd=_round_money(bucket.total_feed_cost_usd),
                total_weight_gain_kg=bucket.total_weight_gain_kg,
                feed_conversion_ratio=fcr,
                cost_per_kg_gain_try=cost_per_kg_try,
                cost_per_kg_gain_usd=cost_per_kg_usd,
            )
        )
    rows.sort(key=lambda r: r.code)
    return rows


@dataclass
class _CostContext:
    """Hayvan Kârlılık Raporu gibi SÜRÜDEKİ birçok hayvanı gezen
    raporların, her hayvan için ayrı ayrı sağlık/yem sorgusu atmasını
    (N+1 deseni) önlemek için gerekli ham veriyi TEK seferde önceden
    yükler. _health_cost_try_usd/_feed_cost_share_for_animal ile
    MATEMATİKSEL OLARAK AYNI sonucu üretir (aynı filtreler, aynı
    ağırlıklı ortalama) - sadece hayvan başına ayrı sorgu yerine
    hafızadaki listelerden okur (bkz. _build_cost_context)."""

    health_events_by_animal: dict[uuid.UUID, list[HealthEvent]]
    assignments_by_animal: dict[uuid.UUID, list[PenAssignment]]
    rations_by_pen: dict[int, list[PenRation]]
    purchases_by_feed_item: dict[int, list[FeedPurchase]]
    # _daily_headcounts_scoped icin - assignments_by_animal'dan FARKLI bir
    # gruplama (padok bazli), bkz. _feed_consumed_kg_between_ctx.
    assignments_by_pen: dict[int, list[PenAssignment]] = field(default_factory=dict)
    # SADECE bu context'in (yani TEK bir rapor isteginin) omru boyunca
    # yasayan bir onbellek - Anayasa m.4/m.5'i ihlal etmez (kalici
    # saklanmaz), _feed_avg_cost_per_kg_ctx'in ayni (feed_item_id,
    # as_of_date) cifti icin COK hayvan/tarih gezen raporlarda tekrar tekrar
    # cagrilmasi durumunda hareketli ortalamayi yeniden hesaplamamak icin.
    feed_avg_cost_cache: dict[tuple[int, date], Decimal | None] = field(default_factory=dict)


def _build_cost_context(db: Session) -> _CostContext:
    health_events_by_animal: dict[uuid.UUID, list[HealthEvent]] = {}
    for he in db.scalars(select(HealthEvent).where(HealthEvent.cost.isnot(None))).all():
        health_events_by_animal.setdefault(he.animal_id, []).append(he)

    assignments_by_animal: dict[uuid.UUID, list[PenAssignment]] = {}
    for assignment in db.scalars(select(PenAssignment)).all():
        assignments_by_animal.setdefault(assignment.animal_id, []).append(assignment)

    rations_by_pen: dict[int, list[PenRation]] = {}
    rations = (
        db.scalars(
            select(PenRation).options(
                joinedload(PenRation.items).joinedload(RationItem.unit),
                joinedload(PenRation.items).joinedload(RationItem.scope),
            )
        )
        .unique()
        .all()
    )
    for ration in rations:
        rations_by_pen.setdefault(ration.pen_id, []).append(ration)

    purchases_by_feed_item: dict[int, list[FeedPurchase]] = {}
    purchases = db.scalars(
        select(FeedPurchase).options(joinedload(FeedPurchase.unit)).where(FeedPurchase.total_cost.isnot(None))
    ).all()
    for purchase in purchases:
        purchases_by_feed_item.setdefault(purchase.feed_item_id, []).append(purchase)

    assignments_by_pen = _assignments_by_pen(db, set(rations_by_pen.keys()))

    return _CostContext(
        health_events_by_animal, assignments_by_animal, rations_by_pen, purchases_by_feed_item, assignments_by_pen
    )


def _feed_consumed_kg_between_ctx(
    ctx: _CostContext, feed_item_id: int, start_exclusive: date, end_inclusive: date
) -> Decimal:
    """_feed_consumed_kg_between ile ayni hesap, sadece ctx'teki onceden
    yuklenmis rations_by_pen/assignments_by_pen'den okur (DB sorgusu yok)."""
    if start_exclusive >= end_inclusive:
        return Decimal("0")
    range_start = start_exclusive + timedelta(days=1)
    total_kg = 0.0
    for pen_id, rations in ctx.rations_by_pen.items():
        assignments = ctx.assignments_by_pen.get(pen_id, [])
        for ration in rations:
            overlap_start = max(ration.start_date, range_start)
            overlap_end = min(ration.end_date or end_inclusive, end_inclusive)
            if overlap_start > overlap_end:
                continue
            for item in ration.items:
                if item.feed_item_id != feed_item_id:
                    continue
                headcounts = _daily_headcounts_scoped(assignments, overlap_start, overlap_end, item.scope.code)
                per_animal_kg = _to_kg(item.daily_quantity_per_animal, item.unit.code)
                total_kg += sum(per_animal_kg * count for count in headcounts.values())
    return Decimal(str(total_kg))


def _feed_avg_cost_per_kg_ctx(ctx: _CostContext, feed_item_id: int, as_of_date: date) -> Decimal | None:
    """_feed_avg_cost_per_kg ile MATEMATIKSEL OLARAK AYNI (hareketli
    agirlikli ortalama, bkz. _blend_feed_moving_average) - sadece onceden
    yuklenmis _CostContext'ten okur (N+1 sorgu deseninden kacinir) ve ayni
    (feed_item_id, as_of_date) cifti tekrar istenirse (Hayvan Kârlılık
    Raporu gibi COK hayvan/tarih gezen raporlarda sik rastlanir) sonucu
    ctx.feed_avg_cost_cache'ten dondurur, yeniden hesaplamaz."""
    cache_key = (feed_item_id, as_of_date)
    if cache_key in ctx.feed_avg_cost_cache:
        return ctx.feed_avg_cost_cache[cache_key]

    purchases = sorted(
        (p for p in ctx.purchases_by_feed_item.get(feed_item_id, []) if p.purchase_date <= as_of_date),
        key=lambda p: p.purchase_date,
    )
    if not purchases:
        ctx.feed_avg_cost_cache[cache_key] = None
        return None

    purchase_tuples = [
        (p.purchase_date, Decimal(str(_to_kg(p.quantity, p.unit.code))), p.total_cost) for p in purchases
    ]
    consumed_before: list[Decimal] = []
    prev_date: date | None = None
    for purchase_date, _kg, _cost in purchase_tuples:
        consumed_before.append(
            Decimal("0")
            if prev_date is None
            else _feed_consumed_kg_between_ctx(ctx, feed_item_id, prev_date, purchase_date)
        )
        prev_date = purchase_date
    result = _blend_feed_moving_average(purchase_tuples, consumed_before)
    ctx.feed_avg_cost_cache[cache_key] = result
    return result


def _health_cost_try_usd_ctx(
    db: Session, ctx: _CostContext, animal_id: uuid.UUID, as_of_date: date, convert_usd: bool = True
) -> tuple[Decimal, Decimal]:
    events = [he for he in ctx.health_events_by_animal.get(animal_id, []) if he.event_date <= as_of_date]
    total_try = sum((he.cost for he in events), Decimal("0"))
    total_usd = (
        sum((_try_to_usd(db, he.cost, he.event_date) for he in events), Decimal("0"))
        if convert_usd
        else Decimal("0")
    )
    return total_try, total_usd


def _scoped_days(overlap_start: date, overlap_end: date, scope_code: str, birth_date: date | None) -> int:
    """[overlap_start, overlap_end] araligindan, rasyon kaleminin scope'una
    (bkz. RationItemScope) gore hayvanin O GUNLERDE uygun yas grubunda
    oldugu gun sayisini dondurur. 'TUMU' icin tum aralik sayilir. Dogum
    tarihi bilinmiyorsa (nadir) YETISKIN sayilir - _daily_headcounts_scoped
    ile ayni guvenli varsayim."""
    total_days = (overlap_end - overlap_start).days + 1
    if scope_code == "TUMU":
        return total_days
    if birth_date is None:
        return total_days if scope_code == "YETISKIN" else 0
    transition_date = add_months(birth_date, CALF_MAX_MONTHS)
    if scope_code == "BUZAGI":
        effective_end = min(overlap_end, transition_date - timedelta(days=1))
        return (effective_end - overlap_start).days + 1 if effective_end >= overlap_start else 0
    effective_start = max(overlap_start, transition_date)
    return (overlap_end - effective_start).days + 1 if overlap_end >= effective_start else 0


def _feed_cost_share_for_animal_ctx(
    db: Session, ctx: _CostContext, animal: Animal, outcome_date: date, convert_usd: bool = True
) -> tuple[Decimal, Decimal]:
    total_try = Decimal("0")
    total_usd = Decimal("0")
    for assignment in ctx.assignments_by_animal.get(animal.id, []):
        window_end = min(assignment.removed_date or outcome_date, outcome_date)
        if assignment.assigned_date > window_end:
            continue
        for ration in ctx.rations_by_pen.get(assignment.pen_id, []):
            overlap_start = max(assignment.assigned_date, ration.start_date)
            overlap_end = min(window_end, ration.end_date or window_end)
            if overlap_end < overlap_start:
                continue
            for item in ration.items:
                days = _scoped_days(overlap_start, overlap_end, item.scope.code, animal.birth_date)
                if days <= 0:
                    continue
                kg = Decimal(str(_to_kg(item.daily_quantity_per_animal, item.unit.code) * days))
                avg_cost = _feed_avg_cost_per_kg_ctx(ctx, item.feed_item_id, outcome_date)
                if avg_cost is None:
                    continue
                cost_try = kg * avg_cost
                total_try += cost_try
                if convert_usd:
                    total_usd += _try_to_usd(db, cost_try, outcome_date)
    return total_try, total_usd


def _feed_cost_share_for_animal_in_range_ctx(
    db: Session, ctx: _CostContext, animal: Animal, range_start: date, range_end: date
) -> tuple[Decimal, Decimal]:
    """_feed_cost_share_for_animal_ctx ile AYNI mantik, tek farkla: hayvanin
    TUM gecmisi yerine [range_start, range_end] ile SINIRLI bir pencerede
    yedigi yemin maliyetini dondurur - Doğum Kârı hesabinda annenin GEBELIK
    penceresindeki (tohumlama -> dogum) yem payini izole etmek icin (bkz.
    get_herd_profit_loss)."""
    total_try = Decimal("0")
    total_usd = Decimal("0")
    for assignment in ctx.assignments_by_animal.get(animal.id, []):
        window_start = max(assignment.assigned_date, range_start)
        window_end = min(assignment.removed_date or range_end, range_end)
        if window_start > window_end:
            continue
        for ration in ctx.rations_by_pen.get(assignment.pen_id, []):
            overlap_start = max(window_start, ration.start_date)
            overlap_end = min(window_end, ration.end_date or window_end)
            if overlap_end < overlap_start:
                continue
            for item in ration.items:
                days = _scoped_days(overlap_start, overlap_end, item.scope.code, animal.birth_date)
                if days <= 0:
                    continue
                kg = Decimal(str(_to_kg(item.daily_quantity_per_animal, item.unit.code) * days))
                avg_cost = _feed_avg_cost_per_kg_ctx(ctx, item.feed_item_id, range_end)
                if avg_cost is None:
                    continue
                cost_try = kg * avg_cost
                total_try += cost_try
                total_usd += _try_to_usd(db, cost_try, range_end)
    return total_try, total_usd


def _accumulated_cost_try_usd_ctx(
    db: Session, ctx: _CostContext, animal: Animal, as_of_date: date, convert_usd: bool = True
) -> tuple[Decimal, Decimal]:
    """Bir hayvanin girisinden as_of_date'e kadar biriken toplam maliyetini
    (giris degeri + saglik + gun agirlikli yem payi) TL ve USD olarak
    dondurur - "malzeme/stok" durumundaki bir hayvanin defter degeridir
    (bkz. _asset_book_value_ctx). _build_profitability_row'un (Hayvan
    Kârlılık Raporu) ustundeki mantigin ayni - toplu _CostContext uzerinden
    calisan sunumu (bkz. _health_cost_try_usd_ctx/_feed_cost_share_for_animal_ctx).

    convert_usd=False ise hicbir alt-fact kendi tarihinde TCMB'ye sorulmaz
    (USD 0 doner, sadece TL toplanir) - _asset_book_value_ctx gibi
    SURUDEKI TUM hayvanlari tek istekte gezen caller'lar bunu kullanip
    USD'yi TEK bir as_of_date kuruyla toplu hesaplar (performans/timeout
    riskini onlemek icin)."""
    health_cost_try, health_cost_usd = _health_cost_try_usd_ctx(db, ctx, animal.id, as_of_date, convert_usd)
    feed_cost_try, feed_cost_usd = _feed_cost_share_for_animal_ctx(db, ctx, animal, as_of_date, convert_usd)
    entry_value_try = animal.entry_value or Decimal("0")
    entry_value_usd = (_try_to_usd(db, entry_value_try, animal.entry_date)) if convert_usd else Decimal("0")
    total_try = entry_value_try + health_cost_try + feed_cost_try
    total_usd = entry_value_usd + health_cost_usd + feed_cost_usd
    return total_try, total_usd


def _build_profitability_row(
    db: Session,
    ctx: _CostContext,
    animal: Animal,
    outcome: str,
    outcome_date: date,
    revenue_try: Decimal | None,
) -> AnimalProfitabilityRead:
    health_cost_try, health_cost_usd = _health_cost_try_usd_ctx(db, ctx, animal.id, outcome_date)
    feed_cost_try, feed_cost_usd = _feed_cost_share_for_animal_ctx(db, ctx, animal, outcome_date)

    entry_value_try = animal.entry_value or Decimal("0")
    entry_value_usd = _try_to_usd(db, entry_value_try, animal.entry_date)

    total_cost_try = entry_value_try + health_cost_try + feed_cost_try
    total_cost_usd = entry_value_usd + health_cost_usd + feed_cost_usd

    revenue_usd = _try_to_usd(db, revenue_try, outcome_date) if revenue_try is not None else None

    profit_try = (revenue_try or Decimal("0")) - total_cost_try
    profit_usd = (revenue_usd or Decimal("0")) - total_cost_usd

    return AnimalProfitabilityRead(
        animal_id=animal.id,
        tag_number=animal.tag_number,
        name=animal.name,
        outcome=outcome,
        outcome_date=outcome_date,
        entry_value_try=animal.entry_value,
        health_cost_try=_round_money(health_cost_try),
        feed_cost_try=_round_money(feed_cost_try),
        total_cost_try=_round_money(total_cost_try),
        total_cost_usd=_round_money(total_cost_usd),
        revenue_try=revenue_try,
        revenue_usd=_round_money(revenue_usd) if revenue_usd is not None else None,
        profit_try=_round_money(profit_try),
        profit_usd=_round_money(profit_usd),
        note=animal.note,
    )


def list_animal_profitability(db: Session, start_date: date, end_date: date) -> list[AnimalProfitabilityRead]:
    """Belirtilen tarih araliginda SATILAN veya OLEN (yani 'kapanmis')
    hayvanlarin YASAM BOYU maliyetini (sadece rapor araligindaki degil,
    girisinden cikisina kadar biriken giris degeri + saglik + yem payi) o
    donemde gerceklesen gelirle (satildiysa) karsilastirir - gelir/maliyet
    eslestirmesi standart muhasebe mantigidir. entry_value, satin alinan
    hayvanlarda odenen tutar, ISLETMEDE DOGANLARDA ise kullanicinin dogum
    aninda bictigi tahmini deger olabilir (biyolojik varlik muhasebesi -
    dogan bir buzagi da bir degerle isletmeye giren bir 'urun'dur; olurse
    bu deger dogrudan zarar yazilir). Aktif hayvanlar bu raporda YOKTUR,
    karliligi henuz gerceklesmedi (Anayasa m.4/m.5).

    PERFORMANS: alt-maliyet verisi (sağlık, padok atamaları, rasyonlar,
    yem alımları) rapordaki HER hayvan için ayrı ayrı değil, TEK seferde
    _build_cost_context ile önceden yüklenir (bkz. _CostContext) - N+1
    sorgu deseninden kaçınır, sürü büyüdükçe rapor süresi orantısız
    artmaz."""
    ctx = _build_cost_context(db)
    rows: list[AnimalProfitabilityRead] = []

    sale_stmt = select(Sale).options(joinedload(Sale.animal)).where(
        Sale.sale_date >= start_date, Sale.sale_date <= end_date
    )
    for sale in db.scalars(sale_stmt).all():
        rows.append(_build_profitability_row(db, ctx, sale.animal, "Satıldı", sale.sale_date, sale.total_amount))

    death_stmt = select(Death).options(joinedload(Death.animal)).where(
        Death.death_date >= start_date, Death.death_date <= end_date
    )
    for death in db.scalars(death_stmt).all():
        rows.append(_build_profitability_row(db, ctx, death.animal, "Öldü", death.death_date, None))

    rows.sort(key=lambda r: r.profit_try)
    return rows


def _feed_cost_for_period(db: Session, start_date: date, end_date: date) -> tuple[Decimal, Decimal]:
    """SURUDEKI TUM hayvanlarin, [start_date, end_date] araliginda dagitilan
    rasyonlara gore TOPLAM yem maliyeti (TL, USD - end_date'teki TCMB
    kuruyla). list_herd_cost_summary ve get_herd_profit_loss arasinda
    ORTAK - tek bir yerde tanimli."""
    feed_try = feed_usd = Decimal("0")
    rations = _rations_overlapping(db, start_date, end_date)
    assignments_by_pen_for_cost = _assignments_by_pen(db, {r.pen_id for r in rations})
    for ration in rations:
        overlap_start = max(ration.start_date, start_date)
        overlap_end = min(ration.end_date or end_date, end_date)
        if overlap_start > overlap_end:
            continue
        for item in ration.items:
            headcounts = _daily_headcounts_scoped(
                assignments_by_pen_for_cost[ration.pen_id], overlap_start, overlap_end, item.scope.code
            )
            per_animal_kg = _to_kg(item.daily_quantity_per_animal, item.unit.code)
            total_kg = sum(per_animal_kg * count for count in headcounts.values())
            avg_cost = _feed_avg_cost_per_kg(db, item.feed_item_id, end_date)
            if avg_cost is None:
                continue
            cost_try = Decimal(str(total_kg)) * avg_cost
            feed_try += cost_try
            feed_usd += _try_to_usd(db, cost_try, end_date)
    return feed_try, feed_usd


def _health_cost_for_period(db: Session, start_date: date, end_date: date) -> tuple[Decimal, Decimal]:
    """SURUDEKI TUM hayvanlarin [start_date, end_date] araliginda kayitli
    saglik/tedavi maliyeti (TL, USD - her olayin kendi tarihindeki kurla)."""
    health_try = health_usd = Decimal("0")
    health_stmt = select(HealthEvent).where(
        HealthEvent.event_date >= start_date, HealthEvent.event_date <= end_date, HealthEvent.cost.isnot(None)
    )
    for he in db.scalars(health_stmt).all():
        health_try += he.cost
        health_usd += _try_to_usd(db, he.cost, he.event_date)
    return health_try, health_usd


def _general_expense_cost_for_period(db: Session, start_date: date, end_date: date) -> tuple[Decimal, Decimal]:
    """SURUDEKI TUM hayvanlardan bagimsiz, [start_date, end_date] araliginda
    kaydedilen genel isletme giderlerinin (yakit, iscilik/yevmiye, usta/
    bakim-onarim, diger) TOPLAMI (TL, USD - her kaydin kendi tarihindeki
    TCMB kuruyla) - Yem/Saglik maliyetleriyle AYNI seviyede ucuncu bir
    nakit maliyet kalemi (bkz. list_herd_cost_summary/get_herd_profit_loss)."""
    expense_try = expense_usd = Decimal("0")
    stmt = select(GeneralExpense).where(
        GeneralExpense.expense_date >= start_date, GeneralExpense.expense_date <= end_date
    )
    for expense in db.scalars(stmt).all():
        expense_try += expense.amount
        expense_usd += _try_to_usd(db, expense.amount, expense.expense_date)
    return expense_try, expense_usd


def list_monthly_expense_summary(db: Session, start_date: date, end_date: date) -> list[HerdCostSummaryRead]:
    """'Aylık Harcama Raporu' - [start_date, end_date] araliginda GERCEKLESEN
    TUM nakit isletme giderlerini (Yem + Saglik/Ilac + kategori bazinda
    Genel Giderler) TL/USD olarak tek bir listede ozetler. list_herd_cost_summary'
    den FARKLI: burada satis geliri, hayvan alim bedeli gibi gelir/sermaye
    kalemleri YOKTUR - saf "bu donem ne kadar harcadik" sorusuna cevap
    verir (bkz. kullanici geri bildirimi)."""

    def row(category: str, category_code: str, try_amount: Decimal, usd_amount: Decimal) -> HerdCostSummaryRead:
        return HerdCostSummaryRead(
            category=category,
            category_code=category_code,
            amount_try=_round_money(try_amount),
            amount_usd=_round_money(usd_amount),
        )

    feed_try, feed_usd = _feed_cost_for_period(db, start_date, end_date)
    health_try, health_usd = _health_cost_for_period(db, start_date, end_date)

    category_stmt = (
        select(GeneralExpense)
        .options(joinedload(GeneralExpense.category))
        .where(GeneralExpense.expense_date >= start_date, GeneralExpense.expense_date <= end_date)
    )
    by_category_try: dict[str, Decimal] = {}
    by_category_usd: dict[str, Decimal] = {}
    for expense in db.scalars(category_stmt).all():
        name = expense.category.name
        usd = _try_to_usd(db, expense.amount, expense.expense_date)
        by_category_try[name] = by_category_try.get(name, Decimal("0")) + expense.amount
        by_category_usd[name] = by_category_usd.get(name, Decimal("0")) + usd

    general_expense_try = sum(by_category_try.values(), Decimal("0"))
    general_expense_usd = sum(by_category_usd.values(), Decimal("0"))
    grand_total_try = feed_try + health_try + general_expense_try
    grand_total_usd = feed_usd + health_usd + general_expense_usd

    rows = [
        row("Yem Maliyeti", "FEED", feed_try, feed_usd),
        row("Sağlık/İlaç Maliyeti", "HEALTH", health_try, health_usd),
    ]
    for name in sorted(by_category_try):
        rows.append(row(name, "EXPENSE_CATEGORY", by_category_try[name], by_category_usd[name]))
    rows.append(row("Genel Giderler Toplamı", "GENERAL_EXPENSE_TOTAL", general_expense_try, general_expense_usd))
    rows.append(row("GENEL TOPLAM", "GRAND_TOTAL", grand_total_try, grand_total_usd))
    return rows


def list_monthly_expense_detail(db: Session, start_date: date, end_date: date) -> list[GeneralExpenseDetailRead]:
    """list_monthly_expense_summary'nin 'Genel Giderler' kalemini olusturan
    HAM kayitlarin kendisi - rapor sayfasinda ozetin altinda ayrica gosterilir."""
    stmt = (
        select(GeneralExpense)
        .options(joinedload(GeneralExpense.category))
        .where(GeneralExpense.expense_date >= start_date, GeneralExpense.expense_date <= end_date)
        .order_by(GeneralExpense.expense_date.desc())
    )
    return [
        GeneralExpenseDetailRead(
            id=expense.id,
            expense_date=expense.expense_date,
            category_name=expense.category.name,
            amount=expense.amount,
            note=expense.note,
        )
        for expense in db.scalars(stmt).all()
    ]


def list_herd_cost_summary(db: Session, start_date: date, end_date: date) -> list[HerdCostSummaryRead]:
    """Belirtilen tarih araliginda GERCEKLESEN (dagitilan/kaydedilen/satilan)
    tum NAKIT maliyet ve gelir kalemlerini TL ve USD olarak ozetler -
    donemsel genel bakis/planlama icindir (Hayvan Kârlılık Raporu'ndaki
    'yasam boyu' eslestirmesinden farkli olarak, burada sadece SECILEN
    DONEMDE olusan tutarlar toplanir).

    "Giriş Değeri" SADECE Satın Alma ile giren hayvanlari kapsar - bir
    buzaginin dogumda kaydedilen degeri gercek bir NAKIT cikisi degildir,
    maliyete yazilirsa (bkz. eski hali) her basarili dogum "Net" rakamini
    hicbir karsilik olmadan asagi ceker (bu raporun kendi aciklamasi -
    "yem, saglik VE ALIM maliyeti" - zaten hep sadece alimi kastediyordu,
    bkz. financial.ts). Dogumun suru degerine kattigi gercek katki, bu
    raporun degil Suru Kar/Zarar Raporu'nun (piyasa degeri koprusu,
    births_value) isidir - ikisini karistirmamak icin burada TAMAMEN
    disaridadir (ne maliyet ne gelir olarak sayilir).

    "Net" (satin alma dahil) yaninda ayrica "Operasyonel Net" de doner:
    satin alma bir SERMAYE/demirbas hareketidir (bkz. kullanici geri
    bildirimi + proje karari: sigir icin amortisman uygulanmiyor, suru
    surekli yenileniyor) - yem/saglik gibi TEKRARLANAN bir isletme gideri
    degildir, ozellikle suru artik kurulduktan sonraki donemlerde disaridan
    alim ya HIC olmayacak ya da cok az olacaktir. "Net", satin alma dahil
    TAM resmi korur; "Operasyonel Net" ise sadece TEKRARLANAN nakit
    kalemlerini (satis geliri - yem - saglik) kiyaslayarak donemler arasi
    KARSILASTIRILABILIR bir gosterge sunar - bir donemde buyuk bir suru
    alimi olmasi, o donemin operasyonel performansini yapay sekilde
    kotu gostermesin diye."""
    feed_try, feed_usd = _feed_cost_for_period(db, start_date, end_date)
    health_try, health_usd = _health_cost_for_period(db, start_date, end_date)
    general_expense_try, general_expense_usd = _general_expense_cost_for_period(db, start_date, end_date)

    entry_value_try = entry_value_usd = Decimal("0")
    entry_value_stmt = select(Animal).options(joinedload(Animal.entry_source)).where(
        Animal.entry_date >= start_date, Animal.entry_date <= end_date, Animal.entry_value.isnot(None)
    )
    for animal in db.scalars(entry_value_stmt).all():
        if animal.entry_source.code != PURCHASE_ENTRY_SOURCE_CODE:
            continue
        entry_value_try += animal.entry_value
        entry_value_usd += _try_to_usd(db, animal.entry_value, animal.entry_date)

    revenue_try = revenue_usd = Decimal("0")
    sale_stmt = select(Sale).where(Sale.sale_date >= start_date, Sale.sale_date <= end_date)
    for sale in db.scalars(sale_stmt).all():
        revenue_try += sale.total_amount
        revenue_usd += _try_to_usd(db, sale.total_amount, sale.sale_date)

    total_cost_try = feed_try + health_try + general_expense_try + entry_value_try
    total_cost_usd = feed_usd + health_usd + general_expense_usd + entry_value_usd

    def row(category: str, category_code: str, try_amount: Decimal, usd_amount: Decimal) -> HerdCostSummaryRead:
        return HerdCostSummaryRead(
            category=category,
            category_code=category_code,
            amount_try=_round_money(try_amount),
            amount_usd=_round_money(usd_amount),
        )

    operational_cost_try = feed_try + health_try + general_expense_try
    operational_cost_usd = feed_usd + health_usd + general_expense_usd

    return [
        row("Yem Maliyeti", "FEED", feed_try, feed_usd),
        row("Sağlık/Tedavi Maliyeti", "HEALTH", health_try, health_usd),
        row("Genel İşletme Giderleri", "GENERAL_EXPENSE", general_expense_try, general_expense_usd),
        row("Giriş Değeri (Satın Alma)", "ENTRY_VALUE", entry_value_try, entry_value_usd),
        row("Toplam Maliyet", "TOTAL_COST", total_cost_try, total_cost_usd),
        row("Satış Geliri", "REVENUE", revenue_try, revenue_usd),
        row("Net (Gelir - Maliyet)", "NET", revenue_try - total_cost_try, revenue_usd - total_cost_usd),
        row(
            "Operasyonel Net (Satın Alma Hariç)",
            "OPERATIONAL_NET",
            revenue_try - operational_cost_try,
            revenue_usd - operational_cost_usd,
        ),
    ]


# --- Demirbaş (amortisman) / Malzeme sınıflandırması ---
#
# Biyolojik varlık muhasebesi (IAS 41 pratiği): inek/damızlık boğa bir
# DURAN VARLIK (demirbaş) gibi amortismana tabidir; büyümekte olan bir
# buzağı ise bir STOK/MALZEME gibi sadece maliyet biriktirir (bkz.
# _accumulated_cost_try_usd_ctx). Sınıflandırma hiçbir yerde SAKLANMAZ -
# PregnancyCheck/BreedingEvent gecmisinden her istek aninda turetilir
# (Anayasa m.4/m.5).


@dataclass
class _AssetContext:
    """list_herd_animal_market_values'un SÜRÜDEKİ TÜM hayvanları tek
    istekte gezmesi sırasında, her hayvan için ayrı ayrı "ilk onaylı
    gebelik tarihi" / "ilk damızlık kullanım tarihi" / "güncel gebelik
    durumu" sorgusu atmasını (N+1 deseni) önlemek için gerekli ham veriyi
    TEK seferde önceden yükler - bkz. _build_asset_context. Orijinal
    tek-hayvanlık sorgularla (bkz. eski _first_confirmed_pregnancy_date/
    _bull_transition_date/_is_currently_pregnant) MATEMATİKSEL OLARAK AYNI
    sonucu üretir, sadece hafızadaki sözlüklerden okur."""

    first_confirmed_pregnancy_by_dam: dict[uuid.UUID, date]
    earliest_sire_service_by_animal: dict[uuid.UUID, date]
    latest_breeding_event_by_dam: dict[uuid.UUID, BreedingEvent]
    latest_pregnancy_check_by_event: dict[int, PregnancyCheck]
    last_calving_by_dam: dict[uuid.UUID, date]


def _build_asset_context(db: Session) -> _AssetContext:
    first_confirmed_pregnancy_by_dam: dict[uuid.UUID, date] = dict(
        db.execute(
            select(BreedingEvent.dam_id, func.min(PregnancyCheck.check_date))
            .select_from(PregnancyCheck)
            .join(BreedingEvent, PregnancyCheck.breeding_event_id == BreedingEvent.id)
            .join(PregnancyResult, PregnancyCheck.result_id == PregnancyResult.id)
            .where(PregnancyResult.code == CONFIRMED_PREGNANCY_RESULT_CODE)
            .group_by(BreedingEvent.dam_id)
        ).all()
    )

    earliest_sire_service_by_animal: dict[uuid.UUID, date] = dict(
        db.execute(
            select(BreedingEvent.sire_animal_id, func.min(BreedingEvent.service_date))
            .where(BreedingEvent.sire_animal_id.isnot(None))
            .group_by(BreedingEvent.sire_animal_id)
        ).all()
    )

    latest_breeding_event_by_dam: dict[uuid.UUID, BreedingEvent] = {}
    for event in db.scalars(select(BreedingEvent).order_by(BreedingEvent.service_date)).all():
        latest_breeding_event_by_dam[event.dam_id] = event

    latest_pregnancy_check_by_event: dict[int, PregnancyCheck] = {}
    for check in db.scalars(
        select(PregnancyCheck).options(joinedload(PregnancyCheck.result)).order_by(PregnancyCheck.check_date)
    ).all():
        latest_pregnancy_check_by_event[check.breeding_event_id] = check

    return _AssetContext(
        first_confirmed_pregnancy_by_dam,
        earliest_sire_service_by_animal,
        latest_breeding_event_by_dam,
        latest_pregnancy_check_by_event,
        _latest_calving_by_dam(db),
    )


def _asset_transition_date_ctx(
    ctx: _AssetContext,
    animal: Animal,
    growth_checkpoints_by_gender: dict[str, dict[int, Decimal]],
) -> date | None:
    """Bir hayvanin 'malzeme'den 'demirbasa' gectigi an. Disi: iki
    tetikleyiciden HANGISI ONCE gerceklesirse: (a) TUM gecmisindeki EN
    ERKEN onayli ('GEBE') gebelik kontrolu tarihi - bir kez gebe kaldiysa
    (o dongu daha sonra bos/kaybedilmis olsa bile) bir daha malzemeye
    donmez; (b) buyume cipalarinin (AGE_3/6/9/12) kapsadigi son yasi
    (dogum tarihinden itibaren) doldurdugu tarih - hic gebe kalmamis olsa
    bile, buyume egrisinin tanimli oldugu son noktadan sonra artik 'genc/
    buyuyen' sayilamaz; olgun-disi Gebe/Bos cipasindan (guncel duruma
    gore) degerlenir. Bu ikinci tetikleyici olmadan, satin alinan VE hic
    gebe kalmamis olgun bir disi (orn. 30 aylik) sonsuza kadar 'Buyume'
    kovasinda (giris degerinde sabit) kalirdi - gercek uretimde
    gozlemlenen bir tutarsizlik. Erkek: satin alindiysa giristen itibaren
    (Satin Alma = zaten boga olarak alindigi varsayilir); suruden
    dogduysa, ilk kez bir Tohumlama kaydinda dogal asim bogasi
    (sire_animal_id) olarak kullanildigi tarih - buyume cipasi bitince
    otomatik olgunlasma YOK (olgun erkek icin piyasa cipasi zaten yok,
    bkz. _market_value_estimate_try_ctx)."""
    if animal.gender.code == FEMALE_GENDER_CODE:
        confirmed_pregnancy_date = ctx.first_confirmed_pregnancy_by_dam.get(animal.id)
        growth_curve_exhausted_date = None
        checkpoints = growth_checkpoints_by_gender.get(FEMALE_GENDER_CODE)
        if checkpoints and animal.birth_date is not None:
            max_checkpoint_days = max(
                age_months * GROWTH_CHECKPOINT_DAYS_PER_MONTH for age_months in checkpoints
            )
            growth_curve_exhausted_date = animal.birth_date + timedelta(days=max_checkpoint_days)
        candidates = [d for d in (confirmed_pregnancy_date, growth_curve_exhausted_date) if d is not None]
        return min(candidates) if candidates else None
    if animal.gender.code == MALE_GENDER_CODE:
        if animal.entry_source.code == PURCHASE_ENTRY_SOURCE_CODE:
            return animal.entry_date
        return ctx.earliest_sire_service_by_animal.get(animal.id)
    return None


def _asset_book_value_ctx(
    db: Session,
    cost_ctx: _CostContext,
    asset_ctx: _AssetContext,
    animal: Animal,
    as_of_date: date,
    growth_checkpoints_by_gender: dict[str, dict[int, Decimal]],
    as_of_rate: Decimal | None = None,
) -> tuple[Decimal, Decimal, str]:
    """Bir hayvanin as_of_date'teki defter degerini (TL, USD) ve durumunu
    ("Demirbaş" | "Malzeme") dondurur.

    Malzeme: _accumulated_cost_try_usd_ctx (giris degeri + saglik + yem
    payi), TEK bir as_of_date kuruyla USD'ye cevrilir.

    Demirbaş: transition anindaki malzeme maliyeti (USD'ye o gunun TCMB
    kuruyla cevrilir) acilis degeri olur; %50 hurda deger, 10 yil faydali
    omur ile duz-hat (straight-line) amortisman USD uzerinden islenir;
    TL karsiligi as_of_date'teki (aciliftaki degil) GUNCEL kurla verilir -
    "bu hayvan bugun TL olarak ne degerde" sorusuna cevap versin diye.

    PERFORMANS: Hayvan Kârlılık Raporu'nun aksine (orada her fact kendi
    tarihindeki kurla cevrilir - bkz. _accumulated_cost_try_usd_ctx
    docstring), bu fonksiyon SURUDEKI TUM hayvanlar icin tek istekte
    cagrildigindan (bkz. list_herd_animal_market_values) alt-fact'lerin USD
    donusumu KAPATILIR (convert_usd=False) ve yerine TEK bir as_of_date
    kuru kullanilir - aksi halde her hayvanin her giris/saglik/yem tarihi
    icin ayri bir TCMB sorgusu tetiklenip rapor onlarca-yuzlerce ag
    cagrisiyla zaman asimina ugrar (gercek bir prodüksiyon hatasi olarak
    gözlemlendi). as_of_rate caller tarafindan onceden cekilip tum
    hayvanlar icin yeniden kullanilir (verilmezse burada tek seferlik
    cekilir). cost_ctx/asset_ctx caller (list_herd_animal_market_values)
    tarafindan SURU GENELINDE TEK seferde onceden yuklenir - hayvan basina
    ayri sorgu atmaz (N+1 sorgu deseninden kacinir, bkz. _CostContext/
    _AssetContext)."""
    if as_of_rate is None:
        as_of_rate = fx_service.get_cached_usd_try_rate(db, as_of_date)

    transition_date = _asset_transition_date_ctx(asset_ctx, animal, growth_checkpoints_by_gender)
    if transition_date is None or as_of_date < transition_date:
        total_try, _ = _accumulated_cost_try_usd_ctx(db, cost_ctx, animal, as_of_date, convert_usd=False)
        total_usd = total_try / as_of_rate if as_of_rate else Decimal("0")
        return _round_money(total_try), _round_money(total_usd), "Malzeme"

    acquisition_try, _ = _accumulated_cost_try_usd_ctx(db, cost_ctx, animal, transition_date, convert_usd=False)
    transition_rate = fx_service.get_cached_usd_try_rate(db, transition_date)
    acquisition_usd = acquisition_try / transition_rate if transition_rate else Decimal("0")

    residual_usd = acquisition_usd * DEPRECIATION_RESIDUAL_RATIO
    depreciable_usd = acquisition_usd - residual_usd
    years_elapsed = Decimal((as_of_date - transition_date).days) / Decimal("365")
    accumulated_depreciation_usd = min(
        depreciable_usd * years_elapsed / DEPRECIATION_USEFUL_LIFE_YEARS, depreciable_usd
    )
    book_value_usd = acquisition_usd - accumulated_depreciation_usd
    book_value_try = book_value_usd * as_of_rate if as_of_rate else Decimal("0")

    return _round_money(book_value_try), _round_money(book_value_usd), "Demirbaş"


def _animals_alive_at(db: Session, as_of_date: date) -> list[Animal]:
    """as_of_date'te (o tarihte) yasayan hayvanlar. Animal.status_id sadece
    GUNCEL durumu tutar (Anayasa m.8 - anlik yansima), gecmis bir tarihteki
    durumu degil - bu yuzden dogrudan Sale/Death tablolarinin tarihlerine
    bakilir: entry_date <= as_of_date VE o tarihe kadar satilmamis/olmemis."""
    sold_ids = set(
        db.scalars(select(Sale.animal_id).where(Sale.sale_date <= as_of_date)).all()
    )
    dead_ids = set(
        db.scalars(select(Death.animal_id).where(Death.death_date <= as_of_date)).all()
    )
    closed_ids = sold_ids | dead_ids
    stmt = select(Animal).options(joinedload(Animal.gender), joinedload(Animal.entry_source)).where(
        Animal.entry_date <= as_of_date
    )
    return [a for a in db.scalars(stmt).all() if a.id not in closed_ids]


# --- Tahmini Piyasa Değeri (büyüme çıpaları) ---
#
# _asset_book_value (yukarida) SAF MALIYET muhasebesidir. Burasi ona
# PARALEL, ayri bir gosterge:
#   - Malzeme durumundaki (henuz Demirbasa gecmemis) genc hayvanlar icin,
#     kullanicinin GrowthValuationCheckpoint olarak TL cinsinden girdigi
#     yas-bazli piyasa fiyatlari (AGE_3/6/9/12) arasinda lineer
#     interpolasyon yapilir.
#   - Demirbasa gecmis (olgun) bir DISI icin, GUNCEL ureme durumuna
#     (Gebe/Bos) gore GEBE/BOS cipasi kullanilir.
# Ikisinde de sistem bir oran/egri TAHMIN ETMEZ (Anayasa m.4) - sadece
# kullanicinin girdigi TL degerleri arasinda toplar/aralar; USD karsiligi
# rapor uretilirken as_of_date'teki TCMB kuruyla turetilir (Anayasa m.5 -
# tipki entry_value/saglik/yem maliyetleri gibi). Cipa girilmemisse
# (veya erkek icin Demirbas donemindeyse - erkek/boga icin olgun-donem
# piyasa cipasi yoktur), mevcut maliyet-bazli _asset_book_value'ya geri
# duser (kaynagi source_code alaninda acikca belirtilir).

_AGE_CATEGORY_TO_MONTHS = {"AGE_3": 3, "AGE_6": 6, "AGE_9": 9, "AGE_12": 12}
_MATURE_FEMALE_STATUS_CODES = ("GEBE", "BOS")


def _checkpoint_maps(db: Session) -> tuple[dict[str, dict[int, Decimal]], dict[str, dict[str, Decimal]]]:
    """(buyume_cipalari, olgun_disi_cipalari) dondurur - ikisi de
    gender_code anahtarlidir. buyume_cipalari: {age_months: value_try};
    olgun_disi_cipalari: {"GEBE"|"BOS": value_try} (bkz. modul docstring'i)."""
    stmt = select(GrowthValuationCheckpoint).options(joinedload(GrowthValuationCheckpoint.gender))
    growth: dict[str, dict[int, Decimal]] = {}
    mature: dict[str, dict[str, Decimal]] = {}
    for checkpoint in db.scalars(stmt).all():
        gender_code = checkpoint.gender.code
        if checkpoint.category_code in _AGE_CATEGORY_TO_MONTHS:
            growth.setdefault(gender_code, {})[_AGE_CATEGORY_TO_MONTHS[checkpoint.category_code]] = checkpoint.value_try
        elif checkpoint.category_code in _MATURE_FEMALE_STATUS_CODES:
            mature.setdefault(gender_code, {})[checkpoint.category_code] = checkpoint.value_try
    return growth, mature


def _interpolate_market_value_try(
    entry_value_try: Decimal, checkpoints: dict[int, Decimal], age_days: int, age_at_entry_days: int = 0
) -> Decimal:
    """(age_at_entry_days, entry_value_try) noktasini - hayvanin GERCEKTEN
    gozlemlendigi tek nokta budur, satin alinan bir hayvan icin dogumdan
    itibaren degil GIRISTEN itibaren bilinir - ve age_at_entry_days'ten
    SONRAKI yas cipalarini (kucukten buyuge) gezip age_days'e (dogum
    tarihinden itibaren) karsilik gelen TL degerini lineer interpolasyonla
    dondurur. age_at_entry_days'ten ONCEKI cipalar (hayvan zaten o yasi
    gecmisken satin alinmissa) yok sayilir - aksi halde kronolojik olarak
    gecmiste kalan bir cipa 'sonraki nokta' sanilip egri carpitilir. Son
    doldurulan cipadan (varsa) sonra deger sabit tutulur; hic uygun cipa
    yoksa (orn. buyume donemini zaten tamamlamis satin alinmis bir hayvan)
    entry_value_try'de sabit kalir - ileriye tahmin yapilmaz (bkz. modul
    docstring'i)."""
    points = sorted(
        (age_months * GROWTH_CHECKPOINT_DAYS_PER_MONTH, value)
        for age_months, value in checkpoints.items()
        if age_months * GROWTH_CHECKPOINT_DAYS_PER_MONTH > age_at_entry_days
    )
    prev_days, prev_value = age_at_entry_days, entry_value_try
    for days, value in points:
        if age_days <= days:
            if days == prev_days:
                return value
            ratio = Decimal(age_days - prev_days) / Decimal(days - prev_days)
            return prev_value + (value - prev_value) * ratio
        prev_days, prev_value = days, value
    return prev_value


def _is_currently_pregnant_ctx(asset_ctx: _AssetContext, animal_id: uuid.UUID) -> bool:
    """Hayvanin en son tohumlama dongusunde onaylanmis (GEBE) bir gebelik
    kontrolu var mi - bkz. _classify_female'deki ayni kontrolun sadelestirilmis
    hali. ONEMLI: dogum, onayli bir GEBE kontrolunu GECERSIZ KILAR - bir
    inek dogurduktan sonra (yeniden tohumlanip yeni bir onay gelene kadar)
    artik gebe SAYILMAZ, en son kontrolu hala 'GEBE' gorunse bile (bkz.
    _classify_female'deki ayni override, satir ~323) - bu kontrol
    olmadan, doguran ama henuz yeniden tohumlanmamis bir inek Tahmini
    Piyasa Degeri tablosunda SONSUZA KADAR 'Gebe' gorunurdu (gercek
    uretimde gozlemlenen hata). NOT: zaman serisi raporlarinda GECMIS
    tarihler icin de bu GUNCEL durum kullanilir (kasitli basitlestirme) -
    o tarihte gercekten gebe/acik olup olmadigini yeniden insa etmek ayri
    bir tarihsel siniflandirma gerektirir; bkz. _market_value_estimate_try_ctx
    caller'i."""
    latest_event = asset_ctx.latest_breeding_event_by_dam.get(animal_id)
    if latest_event is None:
        return False
    last_calving = asset_ctx.last_calving_by_dam.get(animal_id)
    if last_calving is not None and last_calving > latest_event.service_date:
        return False
    latest_check = asset_ctx.latest_pregnancy_check_by_event.get(latest_event.id)
    return latest_check is not None and latest_check.result.code == CONFIRMED_PREGNANCY_RESULT_CODE


def _valuation_status_code_ctx(
    asset_ctx: _AssetContext,
    animal: Animal,
    as_of_date: date,
    growth_checkpoints_by_gender: dict[str, dict[int, Decimal]],
) -> str:
    """Hayvanin Tahmini Piyasa Degeri tablosundaki degerleme kovasini
    (source_code'dan BAGIMSIZ - cipa girilmemis/cost_basis'e dusmus
    satirlarda da anlamli kalsin diye) aciklar: 'BUYUME' (henuz Demirbasa
    gecmemis - buyume egrisinden degerleniyor), 'GEBE'/'BOS' (olgun disi -
    guncel tohumlama dongusu durumu), 'OLGUN' (olgun erkek/boga - gebelik
    kavrami yok). Ayni transition_date/_is_currently_pregnant_ctx mantigini
    kullanir (bkz. _market_value_estimate_try_ctx/_asset_book_value_ctx) -
    duplike sorgu atmaz, sadece asset_ctx'teki onceden yuklenmis sozlukleri
    okur."""
    transition_date = _asset_transition_date_ctx(asset_ctx, animal, growth_checkpoints_by_gender)
    if transition_date is None or as_of_date < transition_date:
        return "BUYUME"
    if animal.gender.code == FEMALE_GENDER_CODE:
        return "GEBE" if _is_currently_pregnant_ctx(asset_ctx, animal.id) else "BOS"
    return "OLGUN"


def _market_value_estimate_try_ctx(
    asset_ctx: _AssetContext,
    animal: Animal,
    as_of_date: date,
    growth_checkpoints_by_gender: dict[str, dict[int, Decimal]],
    mature_checkpoints_by_gender: dict[str, dict[str, Decimal]],
) -> Decimal | None:
    """Bir hayvanin buyume cipalarina (veya olgun disi icin Gebe/Bos
    cipasina) gore tahmini piyasa degeri (TL); cipa girilmemisse VEYA
    (erkek + Demirbas donemi gibi) uygulanamaz bir durumsa None doner
    (caller maliyet-bazli degere geri duser)."""
    transition_date = _asset_transition_date_ctx(asset_ctx, animal, growth_checkpoints_by_gender)
    if transition_date is not None and as_of_date >= transition_date:
        if animal.gender.code != FEMALE_GENDER_CODE:
            return None
        mature_checkpoints = mature_checkpoints_by_gender.get(FEMALE_GENDER_CODE)
        if not mature_checkpoints:
            return None
        status_code = "GEBE" if _is_currently_pregnant_ctx(asset_ctx, animal.id) else "BOS"
        return mature_checkpoints.get(status_code)

    checkpoints = growth_checkpoints_by_gender.get(animal.gender.code)
    if not checkpoints:
        return None
    # Buyume egrisi hayvanin YASINA (dogum tarihinden itibaren) dayanir -
    # giris tarihinden itibaren DEGIL. Suru icinde dogan bir hayvan icin
    # ikisi zaten ayni gundur, ama satin alinan (SATIN_ALMA) bir hayvan
    # cogunlukla dogumdan cok sonra girer - giris tarihini kullanmak,
    # zaten olgun satin alinmis bir hayvani sanki yeni dogmus gibi
    # buyume saatini sifirlardi (gercek uretimde gozlemlenen hata).
    if animal.birth_date is not None:
        age_days = (as_of_date - animal.birth_date).days
        age_at_entry_days = (animal.entry_date - animal.birth_date).days
    else:
        age_days = (as_of_date - animal.entry_date).days
        age_at_entry_days = 0
    if age_days < 0:
        return None
    entry_value_try = animal.entry_value or Decimal("0")
    return _interpolate_market_value_try(entry_value_try, checkpoints, age_days, age_at_entry_days)


def _estimated_market_value_usd_try_ctx(
    db: Session,
    cost_ctx: _CostContext,
    asset_ctx: _AssetContext,
    animal: Animal,
    as_of_date: date,
    growth_checkpoints_by_gender: dict[str, dict[int, Decimal]],
    mature_checkpoints_by_gender: dict[str, dict[str, Decimal]],
    as_of_rate: Decimal | None,
) -> tuple[Decimal, Decimal, str]:
    """'Tahmini Piyasa Değeri' göstergesi (TL, USD, kaynak). Çıpa
    üzerinden hesaplanabiliyorsa onu (TL, kullanıcının girdiği gibi - USD
    karşılığı as_of_date'teki TCMB kuruyla TEK seferde türetilir), aksi
    halde mevcut maliyet-bazlı _asset_book_value_ctx'i kullanır -
    source_code hangisinin kullanıldığını açıkça belirtir."""
    if as_of_rate is None:
        as_of_rate = fx_service.get_cached_usd_try_rate(db, as_of_date)

    market_try = _market_value_estimate_try_ctx(
        asset_ctx, animal, as_of_date, growth_checkpoints_by_gender, mature_checkpoints_by_gender
    )
    if market_try is not None:
        market_usd = market_try / as_of_rate if as_of_rate else Decimal("0")
        return _round_money(market_try), _round_money(market_usd), "market_estimate"

    book_try, book_usd, _ = _asset_book_value_ctx(
        db, cost_ctx, asset_ctx, animal, as_of_date, growth_checkpoints_by_gender, as_of_rate
    )
    return book_try, book_usd, "cost_basis"


def list_herd_animal_market_values(db: Session, as_of_date: date) -> list[AnimalMarketValueRead]:
    """as_of_date itibariyla YAŞAYAN tüm hayvanların 'Tahmini Piyasa
    Değeri'ni TEK TEK listeler (bkz. _estimated_market_value_usd_try_ctx) -
    hayvan hayvan bir döküm verir. Alım/satım öncesi birden fazla hayvanı bir
    arada değerlendirmek için (kullanıcı arayüzünde istediği satırları
    seçip toplamını görebilir - bu seçim/toplam client-side yapılır,
    burada sadece tam liste döner).

    PERFORMANS: transition tarihi/güncel gebelik durumu/sağlık/yem gibi
    alt-maliyet verisi rapordaki HER hayvan için ayrı ayrı değil, TEK
    seferde _build_cost_context + _build_asset_context ile önceden
    yüklenir (bkz. _CostContext/_AssetContext) - N+1 sorgu deseninden
    kaçınır, sürü büyüdükçe rapor süresi orantısız artmaz."""
    growth_checkpoints_by_gender, mature_checkpoints_by_gender = _checkpoint_maps(db)
    rate = fx_service.get_cached_usd_try_rate(db, as_of_date)
    cost_ctx = _build_cost_context(db)
    asset_ctx = _build_asset_context(db)
    # _animals_alive_at hicbir siraya gore donmez (bkz. tanimi) - "Yas (ay)"
    # (age_months) TAM AY'a yuvarlandigindan tek basina siralama anahtari
    # olarak kullanilirsa, ayni ay kovasina dusen (orn. ayni gun dogan
    # ikizler + o ay icinde baska bir anneden dogan bir buzagi) hayvanlar
    # arasinda kararsiz/rastgele bir sira ortaya cikar - ikizler yan yana
    # gorunmez (gercek kullanicidan gelen rapor). Gercek dogum tarihine
    # (gun hassasiyetinde) ve esitlik durumunda kupe numarasina gore
    # ONCEDEN siralanmis bir girdi listesi kullanarak bunu onluyoruz -
    # ayni gun doganlar HER ZAMAN yan yana, kararli bir sirada durur.
    animals = sorted(
        _animals_alive_at(db, as_of_date),
        key=lambda a: (a.birth_date is None, a.birth_date or date.max, a.tag_number),
    )
    rows: list[AnimalMarketValueRead] = []
    for animal in animals:
        amount_try, amount_usd, source_code = _estimated_market_value_usd_try_ctx(
            db, cost_ctx, asset_ctx, animal, as_of_date, growth_checkpoints_by_gender, mature_checkpoints_by_gender, rate
        )
        status_code = _valuation_status_code_ctx(asset_ctx, animal, as_of_date, growth_checkpoints_by_gender)
        age_months = full_months_between(animal.birth_date, as_of_date) if animal.birth_date else None
        age_days = (as_of_date - animal.birth_date).days if animal.birth_date else None
        age_remainder_days = (
            remaining_days_after_months(animal.birth_date, as_of_date, age_months)
            if animal.birth_date and age_months is not None
            else None
        )
        # AnimalValuationRead.entry_value_usd ile AYNI mantik (bkz.
        # get_animal_valuation) - GUNCEL degil, animal.entry_date'teki
        # TCMB kuruyla sabit bir referans noktasi.
        entry_value_usd = (
            _round_money(_try_to_usd(db, animal.entry_value, animal.entry_date))
            if animal.entry_value is not None
            else None
        )
        rows.append(
            AnimalMarketValueRead(
                animal_id=animal.id,
                tag_number=animal.tag_number,
                name=animal.name,
                gender_name=animal.gender.name,
                age_months=age_months,
                age_days=age_days,
                age_remainder_days=age_remainder_days,
                amount_try=amount_try,
                amount_usd=amount_usd,
                entry_value_try=animal.entry_value,
                entry_value_usd=entry_value_usd,
                is_purchase=animal.entry_source.code == PURCHASE_ENTRY_SOURCE_CODE,
                source_code=source_code,
                status_code=status_code,
            )
        )
    return rows


def get_herd_profit_loss(db: Session, start_date: date, end_date: date) -> HerdProfitLossRead:
    """'Sürü Kâr/Zarar Raporu': [start_date, end_date] araliginda surunun
    OZKAYNAK degisimini iki katmanda ozetler.

    1) Piyasa Degeri Koprusu (tamami PIYASA DEGERI ile): Donem Basi ->
       +Dogumla Giren +Satin Alimla Giren ±Mevcut Hayvanlarin Deger
       Degisimi -Olum Kaybi -Satilan Hayvanlarin Degeri -> Donem Sonu.
       Matematiksel olarak KAPANIR: Donem Sonu - Donem Basi = butun ara
       kalemlerin toplami (bkz. asagidaki hesap, revaluation_try/usd HER
       end_date'te YASAYAN hayvan icin kendi REFERANS noktasindan -
       hayatta kalanlarda donem basi degeri, donem icinde girenlerde giris
       degeri - bugune kadarki degisimi topluyor, bu yuzden girenlerin
       KENDI buyume/degisimi de dogru sekilde bu satira dahil oluyor).

    2) Ekonomik Sonuc (KARISIK bazlar): +Satis Geliri -Satin Alma Bedeli
       -Yem Maliyeti -Sağlık Maliyeti -Genel İşletme Giderleri (yakıt,
       işçilik/yevmiye, usta/bakım-onarım vb. - bkz. expense modülü)
       ±(1)'in net degisimi = Net Ekonomik Kar/Zarar - nakit akislarini
       piyasa degeri koprusuyle birlestirip TEK bir "sermaye degisti mi"
       cevabi verir.

    Dogum Kari kirilimi: her DOGUM girisi icin, dogan hayvanin PIYASA
    (giris) degeri ile annesinin GEBELIK penceresindeki (dogum -
    GESTATION_DAYS -> dogum) yem payi (ikiz ise esit bolunmus) arasindaki
    fark - "ucuz girdiyi (yem) degerli cikitya (buzagi) cevirmenin"
    olcusu. Bu, births_value_try/usd toplaminin bir ALT KIRILIMIDIR,
    AYRICA cikarilan bir maliyet DEGILDIR (cift sayimdan kacinmak icin -
    annenin yem maliyeti zaten genel Yem Maliyeti toplaminin icinde)."""
    growth_checkpoints_by_gender, mature_checkpoints_by_gender = _checkpoint_maps(db)
    cost_ctx = _build_cost_context(db)
    asset_ctx = _build_asset_context(db)
    start_rate = fx_service.get_cached_usd_try_rate(db, start_date)
    end_rate = fx_service.get_cached_usd_try_rate(db, end_date)

    def market_value(animal: Animal, as_of: date, rate: Decimal | None) -> tuple[Decimal, Decimal]:
        try_amount, usd_amount, _ = _estimated_market_value_usd_try_ctx(
            db, cost_ctx, asset_ctx, animal, as_of, growth_checkpoints_by_gender, mature_checkpoints_by_gender, rate
        )
        return try_amount, usd_amount

    animals_start = {a.id: a for a in _animals_alive_at(db, start_date)}
    animals_end = {a.id: a for a in _animals_alive_at(db, end_date)}

    opening_try = opening_usd = Decimal("0")
    start_value_by_id: dict[uuid.UUID, tuple[Decimal, Decimal]] = {}
    for animal in animals_start.values():
        v = market_value(animal, start_date, start_rate)
        start_value_by_id[animal.id] = v
        opening_try += v[0]
        opening_usd += v[1]

    closing_try = closing_usd = Decimal("0")
    end_value_by_id: dict[uuid.UUID, tuple[Decimal, Decimal]] = {}
    for animal in animals_end.values():
        v = market_value(animal, end_date, end_rate)
        end_value_by_id[animal.id] = v
        closing_try += v[0]
        closing_usd += v[1]

    entrants_stmt = (
        select(Animal)
        .options(joinedload(Animal.entry_source), joinedload(Animal.gender))
        .where(Animal.entry_date > start_date, Animal.entry_date <= end_date)
    )
    entrants = list(db.scalars(entrants_stmt).all())
    births = [a for a in entrants if a.entry_source.code != PURCHASE_ENTRY_SOURCE_CODE]
    purchases = [a for a in entrants if a.entry_source.code == PURCHASE_ENTRY_SOURCE_CODE]
    entry_reference_by_id: dict[uuid.UUID, tuple[Decimal, Decimal]] = {}

    births_value_try = births_value_usd = Decimal("0")
    births_cost_try = births_cost_usd = Decimal("0")
    # Ikiz/uclu doguma iliskin anne yem payini esit bolebilmek icin, ayni
    # anne+dogum tarihine sahip dogumlari onceden grupluyoruz.
    litter_size_by_mother_birth: dict[tuple[uuid.UUID, date], int] = {}
    for a in births:
        if a.mother_id is not None and a.birth_date is not None:
            key = (a.mother_id, a.birth_date)
            litter_size_by_mother_birth[key] = litter_size_by_mother_birth.get(key, 0) + 1
    for a in births:
        if a.entry_value is None:
            continue
        entry_usd = _try_to_usd(db, a.entry_value, a.entry_date)
        entry_reference_by_id[a.id] = (a.entry_value, entry_usd)
        births_value_try += a.entry_value
        births_value_usd += entry_usd
        if a.mother_id is not None and a.birth_date is not None:
            mother = db.get(Animal, a.mother_id)
            if mother is not None:
                gestation_start = a.birth_date - timedelta(days=GESTATION_DAYS)
                cost_try, cost_usd = _feed_cost_share_for_animal_in_range_ctx(
                    db, cost_ctx, mother, gestation_start, a.birth_date
                )
                litter_size = litter_size_by_mother_birth[(a.mother_id, a.birth_date)]
                births_cost_try += cost_try / litter_size
                births_cost_usd += cost_usd / litter_size

    purchases_value_try = purchases_value_usd = Decimal("0")
    for a in purchases:
        if a.entry_value is None:
            continue
        entry_usd = _try_to_usd(db, a.entry_value, a.entry_date)
        entry_reference_by_id[a.id] = (a.entry_value, entry_usd)
        purchases_value_try += a.entry_value
        purchases_value_usd += entry_usd

    # Mevcut hayvanlarin (donem sonunda yasayan) deger degisimi: hayatta
    # kalanlarda "donem basi -> donem sonu", donem icinde girenlerde
    # "giris -> donem sonu" - boylece Donem Sonu = Donem Basi + Girenler +
    # bu satir - Cikanlar denklemi HER ZAMAN kapanir.
    revaluation_try = revaluation_usd = Decimal("0")
    for animal_id, end_value in end_value_by_id.items():
        reference = start_value_by_id.get(animal_id) or entry_reference_by_id.get(animal_id)
        if reference is None:
            continue
        revaluation_try += end_value[0] - reference[0]
        revaluation_usd += end_value[1] - reference[1]

    death_loss_try = death_loss_usd = Decimal("0")
    death_stmt = select(Death).where(Death.death_date > start_date, Death.death_date <= end_date)
    death_count = 0
    for death in db.scalars(death_stmt).all():
        animal = db.get(Animal, death.animal_id)
        if animal is None:
            continue
        death_count += 1
        death_rate = fx_service.get_cached_usd_try_rate(db, death.death_date)
        v = market_value(animal, death.death_date, death_rate)
        death_loss_try += v[0]
        death_loss_usd += v[1]

    sold_value_try = sold_value_usd = Decimal("0")
    sale_revenue_try = sale_revenue_usd = Decimal("0")
    sale_stmt = select(Sale).where(Sale.sale_date > start_date, Sale.sale_date <= end_date)
    sold_count = 0
    for sale in db.scalars(sale_stmt).all():
        sale_revenue_try += sale.total_amount
        sale_revenue_usd += _try_to_usd(db, sale.total_amount, sale.sale_date)
        animal = db.get(Animal, sale.animal_id)
        if animal is None:
            continue
        sold_count += 1
        sale_rate = fx_service.get_cached_usd_try_rate(db, sale.sale_date)
        v = market_value(animal, sale.sale_date, sale_rate)
        sold_value_try += v[0]
        sold_value_usd += v[1]

    feed_try, feed_usd = _feed_cost_for_period(db, start_date, end_date)
    health_try, health_usd = _health_cost_for_period(db, start_date, end_date)
    general_expense_try, general_expense_usd = _general_expense_cost_for_period(db, start_date, end_date)

    value_bridge_net_try = closing_try - opening_try
    value_bridge_net_usd = closing_usd - opening_usd

    net_result_try = (
        sale_revenue_try - purchases_value_try - feed_try - health_try - general_expense_try + value_bridge_net_try
    )
    net_result_usd = (
        sale_revenue_usd - purchases_value_usd - feed_usd - health_usd - general_expense_usd + value_bridge_net_usd
    )

    return HerdProfitLossRead(
        start_date=start_date,
        end_date=end_date,
        opening_value_try=_round_money(opening_try),
        opening_value_usd=_round_money(opening_usd),
        births_value_try=_round_money(births_value_try),
        births_value_usd=_round_money(births_value_usd),
        births_cost_try=_round_money(births_cost_try),
        births_cost_usd=_round_money(births_cost_usd),
        births_profit_try=_round_money(births_value_try - births_cost_try),
        births_profit_usd=_round_money(births_value_usd - births_cost_usd),
        births_count=len(births),
        purchases_value_try=_round_money(purchases_value_try),
        purchases_value_usd=_round_money(purchases_value_usd),
        purchases_count=len(purchases),
        revaluation_try=_round_money(revaluation_try),
        revaluation_usd=_round_money(revaluation_usd),
        death_loss_try=_round_money(death_loss_try),
        death_loss_usd=_round_money(death_loss_usd),
        death_count=death_count,
        sold_value_try=_round_money(sold_value_try),
        sold_value_usd=_round_money(sold_value_usd),
        sold_count=sold_count,
        closing_value_try=_round_money(closing_try),
        closing_value_usd=_round_money(closing_usd),
        value_bridge_net_try=_round_money(value_bridge_net_try),
        value_bridge_net_usd=_round_money(value_bridge_net_usd),
        sale_revenue_try=_round_money(sale_revenue_try),
        sale_revenue_usd=_round_money(sale_revenue_usd),
        purchase_cost_try=_round_money(purchases_value_try),
        purchase_cost_usd=_round_money(purchases_value_usd),
        feed_cost_try=_round_money(feed_try),
        feed_cost_usd=_round_money(feed_usd),
        health_cost_try=_round_money(health_try),
        health_cost_usd=_round_money(health_usd),
        general_expense_try=_round_money(general_expense_try),
        general_expense_usd=_round_money(general_expense_usd),
        net_result_try=_round_money(net_result_try),
        net_result_usd=_round_money(net_result_usd),
    )


def get_animal_valuation(db: Session, animal_id: uuid.UUID, as_of_date: date | None = None) -> AnimalValuationRead | None:
    """Hayvan Profili sayfasi icin: bir hayvanin edinme (giris) degerini
    (TL + o TARIHTEKI TCMB kuruyla USD karsiligi - sabit bir referans
    noktasi) ve GUNCEL tahmini piyasa degerini (TL + USD,
    list_herd_animal_market_values ile AYNI mantik) tek seferde dondurur
    - "ne kadara aldik, bugun ne degerde" karsilastirmasi icin. Hayvan
    bulunamazsa None doner. Tek hayvan icin cagrildigindan, bulk context
    olusturmanin (SURU genelinde saglik/yem/tohumlama verisi) getirdigi
    fazladan sorgu maliyeti onemsizdir - kod tekrari yerine
    list_herd_animal_market_values'un AYNI, zaten test edilmis
    yapi taslarini (bkz. _CostContext/_AssetContext) yeniden kullanir."""
    requested_date = as_of_date or today_istanbul()
    animal = db.get(Animal, animal_id)
    if animal is None:
        return None

    # Hayvan satildi/kesildi veya olduyse, cikis tarihinden sonraki fiyat/kur
    # artislarina tabi olmaz: hem TL hem USD degeri cikis gununde dondurulur.
    sale = db.scalar(select(Sale).where(Sale.animal_id == animal_id).order_by(Sale.sale_date).limit(1))
    death = db.scalar(select(Death).where(Death.animal_id == animal_id).order_by(Death.death_date).limit(1))
    exit_candidates: list[tuple[date, str]] = []
    if sale is not None:
        exit_candidates.append((sale.sale_date, "Satış/Kesim"))
    if death is not None:
        exit_candidates.append((death.death_date, "Ölüm"))

    effective_date = requested_date
    is_frozen = False
    frozen_reason: str | None = None
    if exit_candidates:
        exit_date, exit_label = min(exit_candidates, key=lambda x: x[0])
        if requested_date >= exit_date:
            effective_date = exit_date
            is_frozen = True
            frozen_reason = exit_label

    entry_value_usd = (
        _round_money(_try_to_usd(db, animal.entry_value, animal.entry_date))
        if animal.entry_value is not None
        else None
    )

    growth_checkpoints_by_gender, mature_checkpoints_by_gender = _checkpoint_maps(db)
    rate = fx_service.get_cached_usd_try_rate(db, effective_date)
    cost_ctx = _build_cost_context(db)
    asset_ctx = _build_asset_context(db)
    current_try, current_usd, source_code = _estimated_market_value_usd_try_ctx(
        db, cost_ctx, asset_ctx, animal, effective_date, growth_checkpoints_by_gender, mature_checkpoints_by_gender, rate
    )
    status_code = _valuation_status_code_ctx(asset_ctx, animal, effective_date, growth_checkpoints_by_gender)

    return AnimalValuationRead(
        entry_value_try=animal.entry_value,
        entry_value_usd=entry_value_usd,
        current_value_try=current_try,
        current_value_usd=current_usd,
        current_value_source_code=source_code,
        current_value_status_code=status_code,
        as_of_date=effective_date,
        is_frozen=is_frozen,
        frozen_reason=frozen_reason,
    )


def list_animal_evaluations_report(db: Session, start_date: date, end_date: date) -> list[AnimalEvaluationReportRead]:
    """Aralikta girilmis TUM hayvan degerlendirmelerini (Suruden Cikarma +
    Damizlik Onerisi, tek sürü degerlendirmesi felsefesinin iki kutbu)
    hayvan bazinda listeler."""
    stmt = (
        select(AnimalEvaluation)
        .options(
            joinedload(AnimalEvaluation.animal),
            joinedload(AnimalEvaluation.reason).joinedload(EvaluationReason.direction),
            joinedload(AnimalEvaluation.priority),
        )
        .where(AnimalEvaluation.evaluation_date >= start_date, AnimalEvaluation.evaluation_date <= end_date)
        .order_by(AnimalEvaluation.evaluation_date.desc())
    )
    rows: list[AnimalEvaluationReportRead] = []
    for ev in db.scalars(stmt).all():
        rows.append(
            AnimalEvaluationReportRead(
                id=ev.id,
                animal_id=ev.animal_id,
                tag_number=ev.animal.tag_number,
                name=ev.animal.name,
                evaluation_date=ev.evaluation_date,
                direction_name=ev.reason.direction.name,
                reason_name=ev.reason.name,
                priority_name=ev.priority.name if ev.priority else None,
                note=ev.note,
            )
        )
    return rows


def list_breeding_recommendations(db: Session) -> list[BreedingRecommendationRead]:
    """Halen AKTIF olan hayvanlardan 'Damizlik Onerisi' yonunde
    isaretlenmis degerlendirmeleri listeler - Tohumlama Adaylari raporunun
    aksine otomatik/kural bazli degil, insan degerlendirmesine dayali bir
    izleme listesidir."""
    active_id = get_lookup_by_code(db, AnimalStatus, ACTIVE_STATUS_CODE).id
    breeding_direction_id = get_lookup_by_code(db, EvaluationDirection, BREEDING_DIRECTION_CODE).id
    active_animal_ids = set(db.scalars(select(Animal.id).where(Animal.status_id == active_id)).all())
    breeding_reason_ids = set(
        db.scalars(select(EvaluationReason.id).where(EvaluationReason.direction_id == breeding_direction_id)).all()
    )
    stmt = (
        select(AnimalEvaluation)
        .options(joinedload(AnimalEvaluation.animal), joinedload(AnimalEvaluation.reason))
        .where(
            AnimalEvaluation.reason_id.in_(breeding_reason_ids),
            AnimalEvaluation.animal_id.in_(active_animal_ids),
        )
        .order_by(AnimalEvaluation.evaluation_date.desc())
    )
    rows: list[BreedingRecommendationRead] = []
    for ev in db.scalars(stmt).all():
        rows.append(
            BreedingRecommendationRead(
                id=ev.id,
                animal_id=ev.animal_id,
                tag_number=ev.animal.tag_number,
                name=ev.animal.name,
                evaluation_date=ev.evaluation_date,
                reason_name=ev.reason.name,
                note=ev.note,
            )
        )
    return rows


def list_herd_exits(db: Session, start_date: date, end_date: date) -> list[HerdExitRead]:
    """Aralikta gerceklesen SATIS ve OLUM cikislarini hayvan bazinda
    birlestirir; her satirda surude kalma suresini (dogum/giris -> cikis)
    ve varsa o hayvana ait, cikistan onceki TUM 'Suruden Cikarma' yonlu
    degerlendirmeleri (tarih sirasiyla tek metinde) gosterir - subjektif
    degerlendirme notunu fiili cikis olayiyla yan yana koyar.

    exit_type, satislarda sabit "Satış" DEGIL, satisin GERCEK tipidir
    (Canlı Satış/Kesim İçin Satış/Damızlık Satış/Zorunlu Kesim) - kullanici
    geri bildirimi: Zorunlu Kesim, ekonomik olarak normal bir satistan
    farkli (dusuk deger) oldugu icin sabit "Satış" etiketinin altinda
    gorunmemeli, diger satis tipleri gibi kendi adiyla ayirt edilebilmeli."""
    culling_direction_id = get_lookup_by_code(db, EvaluationDirection, CULLING_DIRECTION_CODE).id
    culling_reason_ids = set(
        db.scalars(select(EvaluationReason.id).where(EvaluationReason.direction_id == culling_direction_id)).all()
    )

    sales = db.scalars(
        select(Sale)
        .options(joinedload(Sale.animal), joinedload(Sale.sale_type))
        .where(Sale.sale_date >= start_date, Sale.sale_date <= end_date)
    ).all()
    deaths = db.scalars(
        select(Death)
        .options(joinedload(Death.animal))
        .where(Death.death_date >= start_date, Death.death_date <= end_date)
    ).all()

    exits: list[tuple[Animal, str, date]] = [
        (s.animal, s.sale_type.name, s.sale_date) for s in sales if s.animal is not None
    ]
    exits += [(d.animal, "Ölüm", d.death_date) for d in deaths if d.animal is not None]

    rows: list[HerdExitRead] = []
    for animal, exit_type, exit_date in exits:
        # Suruye giris tarihi (dogumla ise dogum tarihiyle ayni, satin alma
        # ise gercek giris tarihi) - dogum tarihi DEGIL: satin alinan bir
        # hayvanda "surude kalma suresi", o hayvanin YASI degil, bu
        # ISLETMEDE gecirdigi sure olmali (bkz. kullanici geri bildirimi).
        tenure_days = (exit_date - animal.entry_date).days
        exit_age_months = full_months_between(animal.birth_date, exit_date) if animal.birth_date else None
        exit_age_days = (exit_date - animal.birth_date).days if animal.birth_date else None
        exit_age_remainder_days = (
            remaining_days_after_months(animal.birth_date, exit_date, exit_age_months)
            if animal.birth_date and exit_age_months is not None
            else None
        )

        culling_evals = db.scalars(
            select(AnimalEvaluation)
            .options(joinedload(AnimalEvaluation.reason))
            .where(
                AnimalEvaluation.animal_id == animal.id,
                AnimalEvaluation.reason_id.in_(culling_reason_ids),
                AnimalEvaluation.evaluation_date <= exit_date,
            )
            .order_by(AnimalEvaluation.evaluation_date)
        ).all()
        reasons_text = (
            ", ".join(f"{ev.reason.name} ({ev.evaluation_date.strftime('%d.%m.%Y')})" for ev in culling_evals)
            if culling_evals
            else None
        )
        last_eval_date = culling_evals[-1].evaluation_date if culling_evals else None
        decision_lag = (exit_date - last_eval_date).days if last_eval_date else None

        rows.append(
            HerdExitRead(
                animal_id=animal.id,
                tag_number=animal.tag_number,
                name=animal.name,
                exit_type=exit_type,
                exit_date=exit_date,
                exit_age_months=exit_age_months,
                exit_age_days=exit_age_days,
                exit_age_remainder_days=exit_age_remainder_days,
                herd_tenure_days=tenure_days,
                culling_evaluation_reasons=reasons_text,
                last_evaluation_date=last_eval_date,
                decision_to_exit_days=decision_lag,
            )
        )
    rows.sort(key=lambda r: r.exit_date, reverse=True)
    return rows
