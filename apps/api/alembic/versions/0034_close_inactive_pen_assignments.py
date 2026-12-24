"""Pasif (satilan, olen, kesilen veya hatali giris iptali yapilan) hayvanlarin
acik kalmis padok atamalarini geriye donuk kapatir.

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-24
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: Union[str, None] = "0033"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Suruden cikmis (status_id != AKTIF) hayvanlarda removed_date IS NULL
    # kalmis padok atamalarini hayvanin cikis tarihiyle (status_date, yoksa
    # bugunun tarihi) ve en az assigned_date olacak sekilde kapat.
    op.execute(
        sa.text(
            """
            UPDATE pen_assignments AS pa
            SET removed_date = GREATEST(
                pa.assigned_date,
                COALESCE(a.status_date, CURRENT_DATE)
            )
            FROM animals AS a
            JOIN animal_statuses AS s ON s.id = a.status_id
            WHERE pa.animal_id = a.id
              AND pa.removed_date IS NULL
              AND s.code <> 'AKTIF'
            """
        )
    )


def downgrade() -> None:
    # Veri temizligi geri alinmaz (pasif hayvanin padok atamasini tekrar acmak
    # doluluk ve yem maliyeti tutarsizligina yol acar).
    pass
