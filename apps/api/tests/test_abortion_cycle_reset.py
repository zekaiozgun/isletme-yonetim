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
