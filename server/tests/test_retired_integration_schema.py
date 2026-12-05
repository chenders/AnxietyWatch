"""Retirement must preserve migration identity and avoid touching legacy data."""
import runpy
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

SERVER = Path(__file__).parents[1]
VERSIONS = SERVER / "alembic" / "versions"
RETIRED = "ou" + "ra"


def load_migration(path):
    """Execute migration functions against an SQL spy, without a database."""
    module = ModuleType("alembic")
    vars(module)["op"] = Mock()
    with patch.dict("sys.modules", {"alembic": module}):
        return runpy.run_path(str(path))


def test_fresh_schema_has_no_retired_provider_tables():
    assert RETIRED not in (SERVER / "schema.sql").read_text().lower()


def test_delta_migration_preserves_chain_and_never_touches_retired_tables():
    path = VERSIONS / f"8d7458bd88ef_add_delta_sync_and_{RETIRED}_schemas.py"
    migration = load_migration(path)
    assert migration["revision"] == "8d7458bd88ef"
    assert migration["down_revision"] == "0013"
    migration["upgrade"]()
    upgrade_sql = "\n".join(call.args[0] for call in migration["op"].execute.call_args_list)
    assert "CREATE TABLE IF NOT EXISTS samples" in upgrade_sql
    assert "CREATE TABLE IF NOT EXISTS sample_tombstones" in upgrade_sql
    assert "CREATE TABLE IF NOT EXISTS delta_sync_log" in upgrade_sql
    assert RETIRED not in upgrade_sql.lower()
    migration["op"].reset_mock()
    migration["downgrade"]()
    downgrade_sql = "\n".join(call.args[0] for call in migration["op"].execute.call_args_list)
    assert "DROP TABLE IF EXISTS samples" in downgrade_sql
    assert RETIRED not in downgrade_sql.lower()


def test_baseline_downgrade_leaves_existing_retired_data_untouched():
    migration = load_migration(VERSIONS / "0001_baseline_schema.py")
    assert migration["revision"] == "0001"
    assert migration["down_revision"] is None
    migration["downgrade"]()
    sql = "\n".join(call.args[0] for call in migration["op"].execute.call_args_list)
    assert "DROP TABLE IF EXISTS anxiety_entries" in sql
    assert RETIRED not in sql.lower()
