"""Satilan, kesilen veya olen hayvanlarin tekil profil degerlemesinin
(hem TL hem USD) cikis tarihinde donduruldugunu dogrulayan testler."""

from datetime import date
from decimal import Decimal
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.modules.animal.lookups import AnimalStatus, Breed, DeathReason, EntrySource, Gender
from app.modules.animal.models import Animal
from app.modules.death.models import Death
from app.modules.fx.models import ExchangeRate
from app.modules.reports.service import get_animal_valuation
from app.modules.sale.lookups import SaleType
from app.modules.sale.models import Buyer, Sale
from app.modules.valuation.models import GrowthValuationCheckpoint


def _make_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_sold_and_dead_animal_valuation_freezes_try_and_usd_at_exit_date() -> None:
    db = _make_session()

    active = AnimalStatus(code="AKTIF", name="Aktif")
    sold_status = AnimalStatus(code="SATILDI", name="Satıldı")
    dead_status = AnimalStatus(code="OLDU", name="Öldü")
    breed = Breed(code="ANGUS", name="Angus")
    male = Gender(code="ERKEK", name="Erkek")
    entry_birth = EntrySource(code="DOGUM", name="Doğum")
    sale_type = SaleType(code="SATIS", name="Satış")
    buyer = Buyer(name="Alıcı A")
    death_reason = DeathReason(code="HASTALIK", name="Hastalık")
    db.add_all([active, sold_status, dead_status, breed, male, entry_birth, sale_type, buyer, death_reason])
    db.flush()

    # Yas bazli buyume cipalari (3 ay -> 30.000 TL, 6 ay -> 60.000 TL, 12 ay -> 120.000 TL)
    db.add_all(
        [
            GrowthValuationCheckpoint(
                gender_id=male.id, age_category_code="AGE_3", effective_date=date(2026, 1, 1), unit_value_try=Decimal("30000")
            ),
            GrowthValuationCheckpoint(
                gender_id=male.id, age_category_code="AGE_6", effective_date=date(2026, 1, 1), unit_value_try=Decimal("60000")
            ),
            GrowthValuationCheckpoint(
                gender_id=male.id, age_category_code="AGE_12", effective_date=date(2026, 1, 1), unit_value_try=Decimal("120000")
            ),
            ExchangeRate(rate_date=date(2026, 1, 1), usd_try_selling=Decimal("30.0000")),
            ExchangeRate(rate_date=date(2026, 7, 1), usd_try_selling=Decimal("35.0000")),
            ExchangeRate(rate_date=date(2026, 12, 25), usd_try_selling=Decimal("50.0000")),
        ]
    )

    sold_animal = Animal(
        id=uuid.uuid4(),
        tag_number="SAT-1",
        breed_id=breed.id,
        gender_id=male.id,
        entry_source_id=entry_birth.id,
        entry_date=date(2026, 1, 1),
        birth_date=date(2026, 1, 1),
        entry_value=Decimal("20000"),
        status_id=sold_status.id,
    )
    dead_animal = Animal(
        id=uuid.uuid4(),
        tag_number="OLU-1",
        breed_id=breed.id,
        gender_id=male.id,
        entry_source_id=entry_birth.id,
        entry_date=date(2026, 1, 1),
        birth_date=date(2026, 1, 1),
        entry_value=Decimal("20000"),
        status_id=dead_status.id,
    )
    db.add_all([sold_animal, dead_animal])
    db.flush()

    db.add(
        Sale(
            animal_id=sold_animal.id,
            sale_type_id=sale_type.id,
            buyer_id=buyer.id,
            sale_date=date(2026, 7, 1),
            total_amount=Decimal("65000"),
        )
    )
    db.add(
        Death(
            animal_id=dead_animal.id,
            death_date=date(2026, 7, 1),
            death_reason_id=death_reason.id,
        )
    )
    db.commit()

    val_on_exit = get_animal_valuation(db, sold_animal.id, as_of_date=date(2026, 7, 1))
    val_months_later = get_animal_valuation(db, sold_animal.id, as_of_date=date(2026, 12, 25))
    assert val_on_exit is not None and val_months_later is not None
    assert val_months_later.is_frozen is True
    assert val_months_later.frozen_reason == "Satış/Kesim"
    assert val_months_later.as_of_date == date(2026, 7, 1)
    assert val_months_later.current_value_try == val_on_exit.current_value_try
    assert val_months_later.current_value_usd == val_on_exit.current_value_usd

    dead_val_later = get_animal_valuation(db, dead_animal.id, as_of_date=date(2026, 12, 25))
    assert dead_val_later is not None
    assert dead_val_later.is_frozen is True
    assert dead_val_later.frozen_reason == "Ölüm"
    assert dead_val_later.as_of_date == date(2026, 7, 1)
    assert dead_val_later.current_value_try == val_on_exit.current_value_try
    assert dead_val_later.current_value_usd == val_on_exit.current_value_usd
