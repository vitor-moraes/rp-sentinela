"""awards and award_items: structured supplier and item data from EDITAL DE ADJUDICAÇÃO

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE awards (
            id                  bigserial PRIMARY KEY,
            act_id              bigint NOT NULL REFERENCES acts (id) ON DELETE CASCADE,
            edition_id          text NOT NULL REFERENCES editions (cespro_id) ON DELETE CASCADE,
            seq                 integer NOT NULL,
            modality            text,
            tender_number       text,
            process_number      text,
            object              text,
            buyer               text,
            act_date            date,
            price_registration  boolean NOT NULL,
            supplier_name       text NOT NULL,
            cnpj                char(14) NOT NULL,
            total               numeric(14,2),
            totals_match        boolean NOT NULL,
            UNIQUE (act_id, seq)
        )
        """
    )
    op.execute("CREATE INDEX awards_cnpj_idx ON awards (cnpj)")
    op.execute("CREATE INDEX awards_edition_id_idx ON awards (edition_id)")

    op.execute(
        """
        CREATE TABLE award_items (
            id          bigserial PRIMARY KEY,
            award_id    bigint NOT NULL REFERENCES awards (id) ON DELETE CASCADE,
            seq         integer NOT NULL,
            lot         integer NOT NULL,
            item        integer NOT NULL,
            quantity    numeric(18,4) NOT NULL,
            brand       text,
            unit_price  numeric(18,4) NOT NULL,
            total       numeric(14,2) NOT NULL,
            UNIQUE (award_id, seq)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS award_items")
    op.execute("DROP TABLE IF EXISTS awards")
