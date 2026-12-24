"""Satış, ölüm ve hatalı giriş iptalinde açık padok atamalarının kapanması testleri."""

from datetime import date
from decimal import Decimal
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.modules.animal.lookups import AnimalStatus, Breed, DeathReason, EntrySource, Gender
from app.modules.animal.models import Animal
from app.modules.animal.service import cancel_animal_entry
from app.modules.death.lookups import DisposalMethod
from app.modules.death.schemas import DeathCreate
from app.modules.death.service import create_death
from app.modules.fx import service as fx_service
from app.modules.pen.lookups import PenAssignmentReason, PenType
from app.modules.pen.models import Pen, PenAssignment
from app.modules.pen.service import close_open_assignment, get_current_assignment
from app.modules.reports.service import list_pen_occupancy
from app.modules.sale.lookups import SaleType
from app.modules.sale.models import Buyer
from app.modules.sale.schemas import SaleCreate
from app.modules.sale.service import create_sale


def _make_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _seed_basics(db: Session) -> dict[str, int]:
    active = AnimalStatus(code="AKTIF", name="Aktif")
    sold = AnimalStatus(code="SATILDI", name="Satıldı")
    dead = AnimalStatus(code="OLDU", name="Öldü")
    cancelled = AnimalStatus(code="HATALI_GIRIS", name="Hatalı Giriş")
    breed = Breed(code="ANGUS", name="Angus")
    gender = Gender(code="DISI", name="Dişi")
    entry_source = EntrySource(code="DOGUM", name="Doğum")
    pen_type = PenType(code="ANAC", name="Anaç")
    pen_reason = PenAssignmentReason(code="ILK_YERLESIM", name="İlk Yerleşim")
    sale_type = SaleType(code="CANLI", name="Canlı Satış")
    death_reason = DeathReason(code="HASTALIK", name="Hastalık")
    disposal = DisposalMethod(code="GOMME", name="Gömme")
    db.add_all(
        [
            active,
            sold,
            dead,
            cancelled,
            breed,
            gender,
            entry_source,
            pen_type,
            pen_reason,
            sale_type,
            death_reason,
            disposal,
        ]
    )
    db.flush()

    pen = Pen(code="P1", name="Padok 1", pen_type_id=pen_type.id, capacity=10)
    buyer = Buyer(name="Test Alıcı")
    db.add_all([pen, buyer])
    db.commit()
    return {
        "active": active.id,
        "breed": breed.id,
        "gender": gender.id,
        "entry_source": entry_source.id,
        "pen": pen.id,
        "pen_reason": pen_reason.id,
        "buyer": buyer.id,
        "sale_type": sale_type.id,
        "death_reason": death_reason.id,
        "disposal": disposal.id,
    }


def _create_animal_in_pen(db: Session, ids: dict[str, int], tag: str, assigned_date: date) -> Animal:
    animal = Animal(
        id=uuid.uuid4(),
        tag_number=tag,
        breed_id=ids["breed"],
        gender_id=ids["gender"],
        entry_source_id=ids["entry_source"],
        entry_date=date(2025, 1, 1),
        birth_date=date(2025, 1, 1),
        status_id=ids["active"],
    )
    db.add(animal)
    db.flush()
    db.add(
        PenAssignment(
            animal_id=animal.id,
            pen_id=ids["pen"],
            assigned_date=assigned_date,
            reason_id=ids["pen_reason"],
        )
    )
    db.commit()
    return animal


def test_create_sale_closes_open_pen_assignment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fx_service, "warm_rate_on_entry", lambda *_a, **_kw: None)
    db = _make_session()
    ids = _seed_basics(db)
    animal = _create_animal_in_pen(db, ids, "TR-SALE-1", date(2026, 1, 10))

    create_sale(
        db,
        SaleCreate(
            animal_id=animal.id,
            buyer_id=ids["buyer"],
            sale_date=date(2026, 5, 15),
            sale_type_id=ids["sale_type"],
            total_amount=Decimal("75000.00"),
        ),
    )

    assert get_current_assignment(db, animal.id) is None
    assignment = db.query(PenAssignment).filter_by(animal_id=animal.id).one()
    assert assignment.removed_date == date(2026, 5, 15)
    assert list_pen_occupancy(db)[0].current_count == 0


def test_create_death_closes_open_pen_assignment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fx_service, "warm_rate_on_entry", lambda *_a, **_kw: None)
    db = _make_session()
    ids = _seed_basics(db)
    animal = _create_animal_in_pen(db, ids, "TR-DEATH-1", date(2026, 2, 1))

    create_death(
        db,
        DeathCreate(
            animal_id=animal.id,
            death_date=date(2026, 6, 20),
            death_reason_id=ids["death_reason"],
            disposal_method_id=ids["disposal"],
        ),
    )

    assert get_current_assignment(db, animal.id) is None
    assignment = db.query(PenAssignment).filter_by(animal_id=animal.id).one()
    assert assignment.removed_date == date(2026, 6, 20)
    assert list_pen_occupancy(db)[0].current_count == 0


def test_cancel_animal_entry_closes_open_pen_assignment() -> None:
    db = _make_session()
    ids = _seed_basics(db)
    animal = _create_animal_in_pen(db, ids, "TR-CANCEL-1", date(2026, 3, 1))

    cancel_animal_entry(db, animal.id, note="Mükerrer kayıt")

    assert get_current_assignment(db, animal.id) is None
    assignment = db.query(PenAssignment).filter_by(animal_id=animal.id).one()
    assert assignment.removed_date is not None
    assert assignment.removed_date >= date(2026, 3, 1)
    assert list_pen_occupancy(db)[0].current_count == 0


def test_close_open_assignment_never_sets_removed_before_assigned() -> None:
    db = _make_session()
    ids = _seed_basics(db)
    animal = _create_animal_in_pen(db, ids, "TR-DATE-1", date(2026, 6, 10))

    closed = close_open_assignment(db, animal.id, date(2026, 6, 1))
    assert closed is not None
    assert closed.removed_date == date(2026, 6, 10)
