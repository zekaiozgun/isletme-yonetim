"""Gebelik sonuclarinda Atik (ATIK) ve Olu Dogum (OLU_DOGUM) seceneklerini ayirir.

- pregnancy_results.code='ATIK' adi 'Atık' olarak sadeleştirilir.
- pregnancy_results tablosuna 'OLU_DOGUM' ('Ölü Doğum') eklenir.
- Mevcut ATIK kayitlari icinde notunda 'ölü doğum' / 'olu dogum' gecen
  kayitlar (orn. 0033 ile tasinan Buz-01Erken) OLU_DOGUM sonucuna aktarilir.

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-24
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: Union[str, None] = "0034"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        sa.text(
            """
            UPDATE pregnancy_results
            SET name = 'Atık', updated_at = NOW()
            WHERE code = 'ATIK'
            """
        )
    )
    op.execute(
        sa.text(
            """
            INSERT INTO pregnancy_results (code, name, is_active, created_at, updated_at)
            VALUES ('OLU_DOGUM', 'Ölü Doğum', true, NOW(), NOW())
            ON CONFLICT (code) DO NOTHING
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE pregnancy_checks pc
            SET result_id = sb.id,
                updated_at = NOW()
            FROM pregnancy_results atik,
                 pregnancy_results sb
            WHERE pc.result_id = atik.id
              AND atik.code = 'ATIK'
              AND sb.code = 'OLU_DOGUM'
              AND (
                  LOWER(COALESCE(pc.note, '')) LIKE '%ölü doğum%'
                  OR LOWER(COALESCE(pc.note, '')) LIKE '%olu dogum%'
              )
            """
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            """
            UPDATE pregnancy_checks pc
            SET result_id = atik.id,
                updated_at = NOW()
            FROM pregnancy_results atik,
                 pregnancy_results sb
            WHERE pc.result_id = sb.id
              AND sb.code = 'OLU_DOGUM'
              AND atik.code = 'ATIK'
            """
        )
    )
    op.execute(sa.text("DELETE FROM pregnancy_results WHERE code = 'OLU_DOGUM'"))
    op.execute(
        sa.text(
            """
            UPDATE pregnancy_results
            SET name = 'Atık / Ölü Doğum', updated_at = NOW()
            WHERE code = 'ATIK'
            """
        )
    )
