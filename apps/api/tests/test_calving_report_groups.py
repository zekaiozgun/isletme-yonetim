"""Doğum/Buzağılama Raporunda 3 gruplu yapı (Canlı -> Ölü Doğum -> Atık)
ve anne bazlı otomatik sayaç ({Anne}-OLU-N / {Anne}-ATIK-N) testleri."""

from datetime import date
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.modules.animal.lookups import AnimalStatus, BirthType, Breed, EntrySource, Gender
from app.modules.animal.models import Animal
from app.modules.breeding.lookups import PregnancyCheckMethod, PregnancyResult, ServiceMethod
from app.modules.breeding.models import BreedingEvent, PregnancyCheck
from app.modules.genetic_resource.models import Sire
from app.modules.reports.service import list_bred_animals, list_calvings


def _make_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_calving_report_groups_and_lifetime_mother_counters() -> None:
    db = _make_session()

    active = AnimalStatus(code="AKTIF", name="Aktif")
    breed = Breed(code="ANGUS", name="Angus")
    female = Gender(code="DISI", name="Dişi")
    male = Gender(code="ERKEK", name="Erkek")
    entry_birth = EntrySource(code="DOGUM", name="Doğum")
    normal_birth = BirthType(code="NORMAL", name="Normal")
    natural = ServiceMethod(code="DOGAL", name="Doğal Aşım")
    atik = PregnancyResult(code="ATIK", name="Atık")
    olu_dogum = PregnancyResult(code="OLU_DOGUM", name="Ölü Doğum")
    gozlem = PregnancyCheckMethod(code="GOZLEM", name="Saha Gözlemi")
    db.add_all([active, breed, female, male, entry_birth, normal_birth, natural, atik, olu_dogum, gozlem])
    db.flush()

    dam_a = Animal(
        id=uuid.uuid4(),
        tag_number="6422/8383",
        breed_id=breed.id,
        gender_id=female.id,
        entry_source_id=entry_birth.id,
        entry_date=date(2023, 1, 1),
        birth_date=date(2022, 1, 1),
        status_id=active.id,
    )
    dam_b = Animal(
        id=uuid.uuid4(),
        tag_number="4677",
        breed_id=breed.id,
        gender_id=female.id,
        entry_source_id=entry_birth.id,
        entry_date=date(2023, 1, 1),
        birth_date=date(2022, 1, 1),
        status_id=active.id,
    )
    bull = Animal(
        id=uuid.uuid4(),
        tag_number="BOGA-99",
        breed_id=breed.id,
        gender_id=male.id,
        entry_source_id=entry_birth.id,
        entry_date=date(2023, 1, 1),
        birth_date=date(2021, 1, 1),
        status_id=active.id,
    )
    live_calf = Animal(
        id=uuid.uuid4(),
        tag_number="BUZ-101",
        breed_id=breed.id,
        gender_id=female.id,
        entry_source_id=entry_birth.id,
        birth_type_id=normal_birth.id,
        mother_id=dam_b.id,
        entry_date=date(2026, 5, 10),
        birth_date=date(2026, 5, 10),
        status_id=active.id,
    )
    db.add_all([dam_a, dam_b, bull, live_calf])
    db.flush()

    # dam_a 2025'te 1. atigi yapmis (rapor araligi disinda), 2026'da 2. atigi yapmis
    db.add(
        BreedingEvent(
            dam_id=dam_a.id,
            service_date=date(2026, 6, 1),
            service_method_id=natural.id,
            sire_animal_id=bull.id,
        )
    )
    db.add_all(
        [
            PregnancyCheck(
                breeding_event_id=None,
                dam_id=dam_a.id,
                check_date=date(2025, 11, 1),
                method_id=gozlem.id,
                result_id=atik.id,
                note="İlk atık",
            ),
            PregnancyCheck(
                breeding_event_id=None,
                dam_id=dam_a.id,
                check_date=date(2026, 12, 20),
                method_id=gozlem.id,
                result_id=atik.id,
                note="İkinci atık",
            ),
            PregnancyCheck(
                breeding_event_id=None,
                dam_id=dam_b.id,
                check_date=date(2026, 6, 13),
                method_id=gozlem.id,
                result_id=olu_dogum.id,
                note="Ölü doğum olan hereford",
            ),
        ]
    )
    db.commit()

    rows = list_calvings(db, date(2026, 1, 1), date(2026, 12, 31))
    assert [r.event_group for r in rows] == [
        "1. Canlı Doğumlar",
        "2. Ölü Doğumlar",
        "3. Atıklar",
    ]
    assert rows[0].tag_number == "BUZ-101"
    assert rows[1].tag_number == "4677-OLU-1"
    assert rows[1].is_pregnancy_loss is True
    # 2025'teki ilk atik rapor araligi disinda olsa bile yasam boyu sayac 2 olmali!
    assert rows[2].tag_number == "6422/8383-ATIK-2"
    assert rows[2].father_sire_name == "BOGA-99"
    assert rows[2].is_pregnancy_loss is True

    # OLU_DOGUM da ATIK gibi yeni donguyu sifirlamali (sonraki tohumlama = 1)
    db.add(
        BreedingEvent(
            dam_id=dam_b.id,
            service_date=date(2026, 8, 10),
            service_method_id=natural.id,
            sire_animal_id=bull.id,
        )
    )
    db.commit()
    bred = list_bred_animals(db, today=date(2026, 8, 20))
    dam_b_bred = next(b for b in bred if b.animal_id == dam_b.id)
    assert dam_b_bred.service_attempt_count == 1


def test_pregnancy_check_direct_sire_id_populates_father_without_breeding_event() -> None:
    db = _make_session()

    active = AnimalStatus(code="AKTIF", name="Aktif")
    breed = Breed(code="HEREFORD", name="Hereford")
    female = Gender(code="DISI", name="Dişi")
    entry_birth = EntrySource(code="DOGUM", name="Doğum")
    atik = PregnancyResult(code="ATIK", name="Atık")
    gozlem = PregnancyCheckMethod(code="GOZLEM", name="Saha Gözlemi")
    db.add_all([active, breed, female, entry_birth, atik, gozlem])
    db.flush()

    dam = Animal(
        id=uuid.uuid4(),
        tag_number="3001",
        breed_id=breed.id,
        gender_id=female.id,
        entry_source_id=entry_birth.id,
        entry_date=date(2023, 1, 1),
        birth_date=date(2022, 1, 1),
        status_id=active.id,
    )
    ext_sire = Sire(name="HEREFORD-42", breed_id=breed.id, is_external=True)
    db.add_all([dam, ext_sire])
    db.flush()

    # Hic tohumlama (BreedingEvent) yok; baba dogrudan PregnancyCheck.sire_id uzerinden girilmis
    db.add(
        PregnancyCheck(
            breeding_event_id=None,
            dam_id=dam.id,
            sire_id=ext_sire.id,
            check_date=date(2026, 7, 15),
            method_id=gozlem.id,
            result_id=atik.id,
            note="Tohumlama kayıtsız atık",
        )
    )
    db.commit()

    rows = list_calvings(db, date(2026, 1, 1), date(2026, 12, 31))
    assert len(rows) == 1
    assert rows[0].event_group == "3. Atıklar"
    assert rows[0].tag_number == "3001-ATIK-1"
    assert rows[0].father_sire_name == "HEREFORD-42"


def test_pregnancy_check_schema_rejects_sire_id_when_breeding_event_selected() -> None:
    import pytest
    from pydantic import ValidationError

    from app.modules.breeding.schemas import PregnancyCheckCreate

    with pytest.raises(ValidationError):
        PregnancyCheckCreate(
            breeding_event_id=1,
            sire_id=2,
            check_date=date(2026, 7, 15),
            method_id=1,
            result_id=1,
        )


