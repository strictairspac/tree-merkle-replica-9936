from sqlalchemy import inspect, text
from sqlalchemy.schema import CreateColumn

from src.models import cases as cases_model  # noqa: F401  注册表结构
from src.models import quota as quota_model  # noqa: F401
from src.models import runs as runs_model
from src.models.base import metadata

# 版本 2 新增的列，均为可空或带默认值，可安全补加到已有库。
NEW_COLUMNS = (
    (runs_model.runs, ("urgent", "started_at", "wait_reason", "wait_until", "quota_day", "quota_cost")),
    (cases_model.cases, ("district",)),
)


def _add_missing(connection, table, names):
    existing = {column["name"] for column in inspect(connection).get_columns(table.name)}
    for name in names:
        if name not in existing:
            column = str(CreateColumn(table.c[name]).compile(dialect=connection.dialect))
            connection.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {column}"))


def upgrade(connection):
    # 增量且幂等：create_all 只建缺失的新表，列按缺失补加。
    metadata.create_all(connection)
    for table, names in NEW_COLUMNS:
        _add_missing(connection, table, names)
