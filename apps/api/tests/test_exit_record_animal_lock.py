import uuid
from datetime import date
from types import SimpleNamespace

import pytest

from app.core.exceptions import DomainError
from app.modules.death import service as death_service
from app.modules.death.schemas import DeathCreate
from app.modules.sale import service as sale_service
from app.modules.sale.schemas import SaleCreate


class _FakeDb:
    def __init__(self, record):
        self.record = record

    def get(self, *_args, **_kwargs):
        return self.record


def test_death_animal_cannot_be_changed():
    record = SimpleNamespace(animal_id=uuid.uuid4())
    data = DeathCreate(animal_id=uuid.uuid4(), death_date=date(2026, 1, 1), death_reason_id=1, disposal_method_id=1)

    with pytest.raises(DomainError):
        death_service.update_death(_FakeDb(record), 1, data)


def test_sale_animal_cannot_be_changed():
    record = SimpleNamespace(animal_id=uuid.uuid4())
    data = SaleCreate(animal_id=uuid.uuid4(), sale_date=date(2026, 1, 1), buyer_id=1, sale_type_id=1, total_amount=1)

    with pytest.raises(DomainError):
        sale_service.update_sale(_FakeDb(record), 1, data)
