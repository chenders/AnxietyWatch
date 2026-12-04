"""Add delta sync (historical filename retained for revision compatibility).

Revision ID: 8d7458bd88ef
Revises: 0013
Create Date: 2026-07-17 06:12:59.315923
"""
from alembic import op

revision = '8d7458bd88ef'
down_revision = '0013'
branch_labels = None
depends_on = None


# Retired provider tables are neither created nor dropped. Existing data is
# deliberately left untouched; the revision and parent remain unchanged.
def upgrade():
    op.execute("""
    CREATE TABLE IF NOT EXISTS samples (
        source        INTEGER NOT NULL,
        type          INTEGER NOT NULL,
        timestamp     DOUBLE PRECISION NOT NULL,
        value         DOUBLE PRECISION NOT NULL,
        extra         BYTEA,
        hlc_physical  BIGINT NOT NULL,
        hlc_logical   INTEGER NOT NULL,
        node_id       BYTEA NOT NULL,
        PRIMARY KEY (source, type, timestamp)
    );
    CREATE INDEX IF NOT EXISTS idx_samples_hlc ON samples(node_id, hlc_physical, hlc_logical);

    CREATE TABLE IF NOT EXISTS sample_tombstones (
        source            INTEGER NOT NULL,
        type              INTEGER NOT NULL,
        ts_start          DOUBLE PRECISION NOT NULL,
        ts_end            DOUBLE PRECISION NOT NULL,
        hlc_physical      BIGINT NOT NULL,
        hlc_logical       INTEGER NOT NULL,
        node_id           BYTEA NOT NULL,
        dropped_row_count INTEGER NOT NULL,
        reason            TEXT NOT NULL,
        PRIMARY KEY (source, type, ts_start, hlc_physical, hlc_logical, node_id)
    );
    CREATE INDEX IF NOT EXISTS idx_sample_tombstones_hlc ON sample_tombstones(node_id, hlc_physical, hlc_logical);

    CREATE TABLE IF NOT EXISTS delta_sync_log (
        table_name    TEXT NOT NULL,
        row_pk        TEXT NOT NULL,
        hlc_physical  BIGINT NOT NULL,
        hlc_logical   INTEGER NOT NULL,
        node_id       BYTEA NOT NULL,
        operation     TEXT NOT NULL,
        PRIMARY KEY (table_name, row_pk)
    );
    CREATE INDEX IF NOT EXISTS idx_delta_sync_log_hlc ON delta_sync_log(node_id, hlc_physical, hlc_logical);

    """)


def downgrade():
    op.execute("""
    DROP TABLE IF EXISTS delta_sync_log;
    DROP TABLE IF EXISTS sample_tombstones;
    DROP TABLE IF EXISTS samples;
    """)
