import re
from pathlib import Path


MIGRATIONS_DIR = Path(__file__).parents[2] / "migrations"
CREATE_TABLE_RE = re.compile(
    r"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?"
    r"schoolpay\.([a-z_][a-z0-9_]*)\b",
    re.IGNORECASE,
)
SERVICE_ROLE_GRANT_RE = re.compile(
    r"\bGRANT\s+[^;]+?\bON\s+(?:TABLE\s+)?([^;]+?)\s+TO\s+service_role\b",
    re.IGNORECASE | re.DOTALL,
)
TABLE_NAME_RE = re.compile(r"\bschoolpay\.([a-z_][a-z0-9_]*)\b", re.IGNORECASE)


def _migration_files_from_042():
    return sorted(
        path
        for path in MIGRATIONS_DIR.glob("*.sql")
        if path.name[:3].isdigit() and int(path.name[:3]) >= 42
    )


def _tables_created(sql):
    return set(CREATE_TABLE_RE.findall(sql))


def _service_role_table_grants(sql):
    tables = set()
    for target_list in SERVICE_ROLE_GRANT_RE.findall(sql):
        tables.update(TABLE_NAME_RE.findall(target_list))
    return tables


def test_every_new_table_has_a_service_role_grant_in_same_or_later_migration():
    migration_data = [(path, path.read_text()) for path in _migration_files_from_042()]
    grant_tables_by_migration = [
        _service_role_table_grants(sql) for _, sql in migration_data
    ]

    missing = []
    for index, (path, sql) in enumerate(migration_data):
        later_grants = set().union(*grant_tables_by_migration[index:])
        for table in sorted(_tables_created(sql)):
            if table not in later_grants:
                missing.append(f"{path.name}: schoolpay.{table}")

    assert not missing, "Missing service_role grants: " + ", ".join(missing)
