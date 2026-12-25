"""Gunluk Ozet (/reports/daily-overview) birlesik servisinin testleri."""

from datetime import date
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.modules.animal.lookups import AnimalStatus, Breed, EntrySource, Gender
from app.modules.animal.models import Animal
from app.modules.reports.service import get_daily_overview


def _make_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_daily_overview_returns_core_sections_and_skips_annual_kpis_by_default() -> None:
    db = _make_session()

    active = AnimalStatus(code="AKTIF", name="Aktif")
    breed = Breed(code="ANGUS", name="Angus")
    female = Gender(code="DISI", name="Dişi")
    male = Gender(code="ERKEK", name="Erkek")
    entry_birth = EntrySource(code="DOGUM", name="Doğum")
    db.add_all([active, breed, female, male, entry_birth])
    db.flush()

    db.add(
        Animal(
            id=uuid.uuid4(),
            tag_number="TR-100",
            breed_id=breed.id,
            gender_id=female.id,
            entry_source_id=entry_birth.id,
            entry_date=date(2025, 1, 1),
            birth_date=date(2024, 1, 1),
            status_id=active.id,
        )
    )
    db.commit()

    fast = get_daily_overview(db, today=date(2026, 6, 1), include_kpis=False)
    assert fast.inventory.total_active == 1
    assert fast.inventory.female_active == 1
    assert fast.average_calving_interval_days is None
    assert fast.annual_loss_rate is None
    assert fast.weaning_rate_per_100_cows is None
    assert fast.weaned_calf_count == 0

    full = get_daily_overview(db, today=date(2026, 6, 1), include_kpis=True)
    assert full.inventory.total_active == 1
    assert full.annual_loss_rate == 0.0
