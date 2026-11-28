from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import insert, select, update

from src.config.resources import engine
from src.domain.fixtures import FIXTURES
from src.models.cases import cases
from src.models.quota import quota_ledger
from src.models.runs import runs
from src.services import quota
from src.services import runs as run_service

# 演示资料 ST-XH-1124：参数 16 时差异树号落在 3 个叶区间，展开成本为 3 份。
XH_PAYLOAD = FIXTURES[0]["payload"]
# 演示资料 ST-DC-1124：两侧根摘要一致，展开成本为 0 份。
DC_PAYLOAD = FIXTURES[1]["payload"]
WINDOW_COST = 3


def add_policy(district="西河片区", allowance=8, reserve=3):
    data = SimpleNamespace(daily_allowance=allowance, urgent_reserve=reserve)
    with engine.begin() as db:
        quota.set_policy(db, district, data, "test")


def make_case(district="西河片区", payload=None):
    with engine.begin() as db:
        change = db.execute(insert(cases).values(
            code=f"T-{uuid4().hex[:10]}", title=f"{district}点验样本", district=district,
            description="", payload=XH_PAYLOAD if payload is None else payload, created_by="test"))
        return change.inserted_primary_key[0]


def enqueue(case_id, urgent=False, parameter=16):
    with engine.begin() as db:
        return run_service.enqueue(db, case_id, parameter, urgent, "tester")["id"]


def run_row(run_id):
    with engine.connect() as db:
        return dict(db.execute(select(runs).where(runs.c.id == run_id)).mappings().one())


def used(district="西河片区", day=None):
    with engine.connect() as db:
        return quota.usage_of(db, district, day or quota.today())


def ledger_rows():
    with engine.connect() as db:
        return [dict(row) for row in db.execute(select(quota_ledger)).mappings()]


def force_due(run_id):
    with engine.begin() as db:
        db.execute(update(runs).where(runs.c.id == run_id).values(wait_until=0))
