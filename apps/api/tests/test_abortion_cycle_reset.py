"""Atık (ATIK) kaydı sonrası tohumlama deneme sayacının sıfırlanması testleri."""

from datetime import date
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.modules.animal.lookups import AnimalStatus, Breed, EntrySource, Gender
from app.modules.animal.models import Animal
from app.modules.breeding.lookups import PregnancyCheckMethod, PregnancyResult, ServiceMethod
from app.modules.breeding.models import BreedingEvent, PregnancyCheck
from app.modules.reports.service import list_bred_animals, list_breeding_candidates


def _make_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_abortion_resets_service_attempt_count_to_new_cycle() -> None:
    """1. tohumlamada gebe kalıp sonra ATIK yapan inek tekrar tohumlandığında
    yeni döngünün 1. tohumlaması olarak sayılır (2. tohumlama sayılmaz)."""
    db = _make_session()

    active = AnimalStatus(code="AKTIF", name="Aktif")
    breed = Breed(code="ANGUS", name="Angus")
    female = Gender(code="DISI", name="Dişi")
    male = Gender(code="ERKEK", name="Erkek")
    entry_source = EntrySource(code="SATIN_ALMA", name="Satın Alma")
    natural = ServiceMethod(code="DOGAL", name="Doğal Aşım")
    gebe = PregnancyResult(code="GEBE", name="Gebe")
    atik = PregnancyResult(code="ATIK", name="Atık / Ölü Doğum")
    ultrason = PregnancyCheckMethod(code="ULTRASON", name="Ultrason")
    gozlem = PregnancyCheckMethod(code="GOZLEM", name="Saha Gözlemi")
    db.add_all([active, breed, female, male, entry_source, natural, gebe, atik, ultrason, gozlem])
    db.flush()

    dam = Animal(
        id=uuid.uuid4(),
        tag_number="6422/8383",
        breed_id=breed.id,
        gender_id=female.id,
        entry_source_id=entry_source.id,
        entry_date=date(2024, 1, 1),
        birth_date=date(2022, 1, 1),
        status_id=active.id,
    )
    bull = Animal(
        id=uuid.uuid4(),
        tag_number="BOGA-1",
        breed_id=breed.id,
        gender_id=male.id,
        entry_source_id=entry_source.id,
        entry_date=date(2024, 1, 1),
        birth_date=date(2021, 1, 1),
        status_id=active.id,
    )
    db.add_all([dam, bull])
    db.flush()

    # 1. tohumlama -> gebe -> 20.12.2026'da atik
    first_breed = BreedingEvent(
        dam_id=dam.id,
        service_date=date(2026, 7, 1),
        service_method_id=natural.id,
        sire_animal_id=bull.id,
    )
    db.add(first_breed)
    db.flush()

    db.add(
        PregnancyCheck(
            breeding_event_id=first_breed.id,
            dam_id=dam.id,
            check_date=date(2026, 8, 15),
            method_id=ultrason.id,
            result_id=gebe.id,
        )
    )
    db.add(
        PregnancyCheck(
            breeding_event_id=None,
            dam_id=dam.id,
            check_date=date(2026, 12, 20),
            method_id=gozlem.id,
            result_id=atik.id,
            note="6422/8383 yavru attı",
        )
    )
    db.commit()

    # Atiktan 50 gun sonra tohumlama adaylarinda yeni dongu = 0 deneme
    candidates = list_breeding_candidates(db, today=date(2027, 2, 10))
    dam_candidate = next(c for c in candidates if c.animal_id == dam.id)
    assert dam_candidate.reason_code == "candidate_postpartum"
    assert dam_candidate.service_attempt_count == 0
    assert dam_candidate.previous_pregnancy_loss == "Atık"

    # Atik sonrasi tekrar tohumlandiginda 1. tohumlama sayilmali (2 degil)
    db.add(
        BreedingEvent(
            dam_id=dam.id,
            service_date=date(2027, 2, 15),
            service_method_id=natural.id,
            sire_animal_id=bull.id,
        )
    )
    db.commit()

    bred = list_bred_animals(db, today=date(2027, 2, 20))
    dam_bred = next(b for b in bred if b.animal_id == dam.id)
    assert dam_bred.service_attempt_count == 1
    assert dam_bred.returned_from_pregnancy is False
    assert dam_bred.previous_pregnancy_loss == "Atık"


def test_open_cow_days_open_starts_from_last_calving_or_abortion_and_clears_loss_on_live_birth() -> None:
    """Boş çıkan ineklerde Bekleme Süresi (days_open) her zaman bir önceki
    gebeliğin sonlanma tarihinden (doğum veya atık) başlar; canlı doğum
    sonrasında previous_pregnancy_loss temizlenir. Hiç doğum/atık yapmamış
    düvede son tohumlama tarihine düşülür."""
    db = _make_session()

    active = AnimalStatus(code="AKTIF", name="Aktif")
    breed = Breed(code="ANGUS", name="Angus")
    female = Gender(code="DISI", name="Dişi")
    male = Gender(code="ERKEK", name="Erkek")
    entry_source = EntrySource(code="SATIN_ALMA", name="Satın Alma")
    birth_source = EntrySource(code="DOGUM", name="Doğum")
    natural = ServiceMethod(code="DOGAL", name="Doğal Aşım")
    bos = PregnancyResult(code="BOS", name="Boş")
    atik = PregnancyResult(code="ATIK", name="Atık")
    ultrason = PregnancyCheckMethod(code="ULTRASON", name="Ultrason")
    gozlem = PregnancyCheckMethod(code="GOZLEM", name="Saha Gözlemi")
    db.add_all(
        [active, breed, female, male, entry_source, birth_source, natural, bos, atik, ultrason, gozlem]
    )
    db.flush()

    bull = Animal(
        id=uuid.uuid4(),
        tag_number="BOGA-2",
        breed_id=breed.id,
        gender_id=male.id,
        entry_source_id=entry_source.id,
        entry_date=date(2024, 1, 1),
        birth_date=date(2021, 1, 1),
        status_id=active.id,
    )
    cow_after_abortion = Animal(
        id=uuid.uuid4(),
        tag_number="INEK-ATIK",
        breed_id=breed.id,
        gender_id=female.id,
        entry_source_id=entry_source.id,
        entry_date=date(2024, 1, 1),
        birth_date=date(2022, 1, 1),
        status_id=active.id,
    )
    cow_after_live_birth = Animal(
        id=uuid.uuid4(),
        tag_number="INEK-CANLI",
        breed_id=breed.id,
        gender_id=female.id,
        entry_source_id=entry_source.id,
        entry_date=date(2024, 1, 1),
        birth_date=date(2022, 1, 1),
        status_id=active.id,
    )
    heifer = Animal(
        id=uuid.uuid4(),
        tag_number="DUVE-1",
        breed_id=breed.id,
        gender_id=female.id,
        entry_source_id=entry_source.id,
        entry_date=date(2025, 1, 1),
        birth_date=date(2025, 1, 1),
        status_id=active.id,
    )
    db.add_all([bull, cow_after_abortion, cow_after_live_birth, heifer])
    db.flush()

    # 1) Atik sonrasi tohumlanip Bos cikan inek
    db.add(
        PregnancyCheck(
            breeding_event_id=None,
            dam_id=cow_after_abortion.id,
            check_date=date(2026, 10, 1),
            method_id=gozlem.id,
            result_id=atik.id,
        )
    )
    ev_abort = BreedingEvent(
        dam_id=cow_after_abortion.id,
        service_date=date(2026, 12, 1),
        service_method_id=natural.id,
        sire_animal_id=bull.id,
    )
    db.add(ev_abort)
    db.flush()
    db.add(
        PregnancyCheck(
            breeding_event_id=ev_abort.id,
            dam_id=cow_after_abortion.id,
            check_date=date(2027, 1, 10),
            method_id=ultrason.id,
            result_id=bos.id,
        )
    )

    # 2) Eskiden atik yapmis ama sonrasinda canli dogurup tekrar tohumlaninca Bos cikan inek
    db.add(
        PregnancyCheck(
            breeding_event_id=None,
            dam_id=cow_after_live_birth.id,
            check_date=date(2025, 5, 1),
            method_id=gozlem.id,
            result_id=atik.id,
        )
    )
    calf = Animal(
        id=uuid.uuid4(),
        tag_number="BUZAGI-1",
        breed_id=breed.id,
        gender_id=male.id,
        entry_source_id=birth_source.id,
        entry_date=date(2026, 11, 1),
        birth_date=date(2026, 11, 1),
        mother_id=cow_after_live_birth.id,
        status_id=active.id,
    )
    db.add(calf)
    ev_live = BreedingEvent(
        dam_id=cow_after_live_birth.id,
        service_date=date(2026, 12, 20),
        service_method_id=natural.id,
        sire_animal_id=bull.id,
    )
    db.add(ev_live)
    db.flush()
    db.add(
        PregnancyCheck(
            breeding_event_id=ev_live.id,
            dam_id=cow_after_live_birth.id,
            check_date=date(2027, 1, 25),
            method_id=ultrason.id,
            result_id=bos.id,
        )
    )

    # 3) Hic dogum/atik yapmamis duve -> tohumlanip Bos cikiyor
    ev_heifer = BreedingEvent(
        dam_id=heifer.id,
        service_date=date(2026, 12, 20),
        service_method_id=natural.id,
        sire_animal_id=bull.id,
    )
    db.add(ev_heifer)
    db.flush()
    db.add(
        PregnancyCheck(
            breeding_event_id=ev_heifer.id,
            dam_id=heifer.id,
            check_date=date(2027, 1, 25),
            method_id=ultrason.id,
            result_id=bos.id,
        )
    )
    db.commit()

    today = date(2027, 2, 1)
    by_tag = {c.tag_number: c for c in list_breeding_candidates(db, today=today)}

    c_abort = by_tag["INEK-ATIK"]
    assert c_abort.reason_code == "open"
    assert c_abort.last_calving_date == date(2026, 10, 1)
    assert c_abort.days_open == (today - date(2026, 10, 1)).days
    assert c_abort.previous_pregnancy_loss == "Atık"

    c_live = by_tag["INEK-CANLI"]
    assert c_live.reason_code == "open"
    assert c_live.last_calving_date == date(2026, 11, 1)
    assert c_live.days_open == (today - date(2026, 11, 1)).days
    assert c_live.previous_pregnancy_loss is None

    c_heifer = by_tag["DUVE-1"]
    assert c_heifer.reason_code == "open"
    assert c_heifer.last_calving_date is None
    assert c_heifer.days_open == (today - date(2026, 12, 20)).days
    assert c_heifer.previous_pregnancy_loss is None
