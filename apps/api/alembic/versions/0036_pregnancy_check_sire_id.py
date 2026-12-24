"""Gebelik kontrolune opsiyonel Baba/Boga (sire_id) alani ekler.

Tohumlama kaydi girilmeden (orn. serbest asim / gebe satin alinan hayvan)
dogrudan anne uzerinden Atik veya Olu Dogum girildiginde baba bilgisinin
Dogum/Buzagilama Raporunda gosterilebilmesi icin.

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-25
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: Union[str, None] = "0035"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "pregnancy_checks",
        sa.Column("sire_id", sa.Integer(), sa.ForeignKey("sires.id"), nullable=True),
    )
    op.create_index("ix_pregnancy_checks_sire_id", "pregnancy_checks", ["sire_id"])


def downgrade() -> None:
    op.drop_index("ix_pregnancy_checks_sire_id", table_name="pregnancy_checks")
    op.drop_column("pregnancy_checks", "sire_id")
