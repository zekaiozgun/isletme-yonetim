"""Gebelik kontrolunde dogrudan anne uzerinden Atik / Olu Dogum kaydi.

- pregnancy_checks.dam_id (nullable FK -> animals.id) eklenir ve mevcut
  satirlarda breeding_events.dam_id uzerinden doldurulur.
- pregnancy_checks.breeding_event_id nullable yapilir (serbest asimda
  tohumlama kaydi olmadan da atik/olu dogum girilebilsin diye).
- pregnancy_results tablosuna ATIK ("Atık / Ölü Doğum"),
  pregnancy_check_methods tablosuna GOZLEM ("Saha Gözlemi") eklenir.
- Mevcut birth_type='OLU' olan eski hayvan kayitlari (orn. atik yavru / olu
  dogum kartlari) otomatik olarak anne uzerine ATIK gebelik kontrolune tasinir
  ve eski sahte buzağı karti HATALI_GIRIS olarak isaretlenir.

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-22
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0033"
down_revision: Union[str, None] = "0032"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "pregnancy_checks",
        sa.Column("dam_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("animals.id"), nullable=True),
    )
    op.create_index("ix_pregnancy_checks_dam_id", "pregnancy_checks", ["dam_id"])

    op.execute(
        sa.text(
            """
            UPDATE pregnancy_checks pc
            SET dam_id = be.dam_id
            FROM breeding_events be
            WHERE pc.breeding_event_id = be.id AND pc.dam_id IS NULL
            """
        )
    )

    op.alter_column(
        "pregnancy_checks",
        "breeding_event_id",
        existing_type=sa.Integer(),
        nullable=True,
    )

    op.execute(
        sa.text(
            """
            INSERT INTO pregnancy_results (code, name, is_active, created_at, updated_at)
            VALUES ('ATIK', 'Atık / Ölü Doğum', true, NOW(), NOW())
            ON CONFLICT (code) DO NOTHING
            """
        )
    )
    op.execute(
        sa.text(
            """
            INSERT INTO pregnancy_check_methods (code, name, is_active, created_at, updated_at)
            VALUES ('GOZLEM', 'Saha Gözlemi', true, NOW(), NOW())
            ON CONFLICT (code) DO NOTHING
            """
        )
    )

    # Mevcut birth_type='OLU' kayitlarini anne uzerinde ATIK gebelik kontrolune tasi
    # ve sahte buzağı kartini HATALI_GIRIS olarak kapat (idempotent).
    op.execute(
        sa.text(
            """
            INSERT INTO pregnancy_checks (
                breeding_event_id,
                dam_id,
                check_date,
                method_id,
                result_id,
                note,
                created_at,
                updated_at
            )
            SELECT
                NULL,
                a.mother_id,
                a.birth_date,
                m.id,
                r.id,
                LEFT(COALESCE(NULLIF(BTRIM(a.note), ''), BTRIM(a.tag_number)), 500),
                NOW(),
                NOW()
            FROM animals a
            JOIN birth_types bt ON bt.id = a.birth_type_id
            LEFT JOIN animal_statuses st ON st.id = a.status_id
            JOIN pregnancy_check_methods m ON m.code = 'GOZLEM'
            JOIN pregnancy_results r ON r.code = 'ATIK'
            WHERE bt.code = 'OLU'
              AND a.mother_id IS NOT NULL
              AND a.birth_date IS NOT NULL
              AND COALESCE(st.code, '') <> 'HATALI_GIRIS'
              AND NOT EXISTS (
                  SELECT 1
                  FROM pregnancy_checks existing
                  WHERE existing.dam_id = a.mother_id
                    AND existing.check_date = a.birth_date
                    AND existing.result_id = r.id
              )
            """
        )
    )

    op.execute(
        sa.text(
            """
            UPDATE animals a
            SET status_id = cancelled.id,
                updated_at = NOW()
            FROM birth_types bt,
                 animal_statuses cancelled
            WHERE a.birth_type_id = bt.id
              AND bt.code = 'OLU'
              AND a.mother_id IS NOT NULL
              AND a.birth_date IS NOT NULL
              AND cancelled.code = 'HATALI_GIRIS'
              AND a.status_id IS DISTINCT FROM cancelled.id
            """
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM pregnancy_checks WHERE breeding_event_id IS NULL"))
    op.alter_column(
        "pregnancy_checks",
        "breeding_event_id",
        existing_type=sa.Integer(),
        nullable=False,
    )
    op.drop_index("ix_pregnancy_checks_dam_id", table_name="pregnancy_checks")
    op.drop_column("pregnancy_checks", "dam_id")
