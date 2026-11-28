import json
from time import time

from sqlalchemy import func, select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from migrations.v001_workbench import upgrade as upgrade_v1
from migrations.v002_quota import upgrade as upgrade_v2
from src.config.resources import engine
from src.config.settings import DEMO_PASSWORD
from src.constants.roles import Role
from src.domain.scenario import FIXTURES
from src.models.cases import cases
from src.models.quota import district_policy
from src.models.users import users
from src.utils.passwords import hash_password

# 演示片区的每日点验额度：总额度与其中专供急查的预留份数。
DEFAULT_POLICIES = [
    {"district": "西河片区", "daily_allowance": 8, "urgent_reserve": 3},
    {"district": "东城片区", "daily_allowance": 8, "urgent_reserve": 3},
    {"district": "未分区", "daily_allowance": 16, "urgent_reserve": 4},
]


def insert_new(db, table, key, values):
    if db.dialect.name == "postgresql":
        stmt = pg_insert(table).values(**values).on_conflict_do_nothing(index_elements=[key])
    elif db.dialect.name == "mysql":
        stmt = mysql_insert(table).values(**values).on_duplicate_key_update(**{key: table.c[key]})
    else:
        stmt = sqlite_insert(table).values(**values).on_conflict_do_nothing(index_elements=[key])
    db.execute(stmt)


def setup_schema():
    with engine.begin() as db:
        upgrade_v1(db)
        upgrade_v2(db)


def seed():
    with engine.begin() as db:
        existing = set(db.execute(select(users.c.username)).scalars())
        for role in Role:
            if role.value not in existing:
                insert_new(db, users, "username", {
                    "username": role.value, "role": role.value, "password_hash": hash_password(DEMO_PASSWORD),
                })
        for fixture in FIXTURES:
            insert_new(db, cases, "code", {**fixture, "created_by": "seed"})
        for policy in DEFAULT_POLICIES:
            insert_new(db, district_policy, "district",
                       {**policy, "updated_by": "seed", "updated_at": int(time())})
        return {table.name: db.scalar(select(func.count()).select_from(table))
                for table in (users, cases, district_policy)}


if __name__ == "__main__":
    setup_schema()
    print(json.dumps(seed(), sort_keys=True))
