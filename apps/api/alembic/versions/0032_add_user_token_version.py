"""users.token_version - tum acik oturumlari uzaktan sonlandirma destegi

Her kullanicinin bir token_version sayaci tutulur (varsayilan 1). Yonetici
"Oturumlari Kapat" dediginde veya kullanici sifresi degistirildiginde/hesap
pasiflestirildiginde bu sayac +1 artar; eski sayacla uretilmis tum JWT
oturumlari (kayip telefon, eski tarayici vb.) aninda gecersiz kalir.

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-20

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: Union[str, None] = "0031"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("token_version", sa.Integer(), nullable=False, server_default="1"))


def downgrade() -> None:
    op.drop_column("users", "token_version")
