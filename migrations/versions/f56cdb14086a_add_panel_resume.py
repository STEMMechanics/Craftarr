"""Persist the opt-in panel-owned startup policy."""

import sqlalchemy as sa
from alembic import op

revision = "f56cdb14086a"
down_revision = "b7e5d8214c39"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("servers", sa.Column("resume_on_panel_start", sa.Boolean(),
                                       nullable=False, server_default=sa.false()))
    op.add_column("servers", sa.Column("panel_should_run", sa.Boolean(),
                                       nullable=False, server_default=sa.false()))


def downgrade():
    with op.batch_alter_table("servers") as batch:
        batch.drop_column("panel_should_run")
        batch.drop_column("resume_on_panel_start")
