from datetime import datetime, timedelta, timezone
from time import time

from sqlalchemy import insert, select, update
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from src.models.quota import district_policy, quota_ledger, quota_usage

# 业务口径使用东八区，额度按当地自然日结算、零点重置。
LOCAL_TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")

# 未配置额度的片区按默认口径结算。
DEFAULT_POLICY = {"daily_allowance": 16, "urgent_reserve": 4}


def local_day(ts):
    return datetime.fromtimestamp(ts, LOCAL_TZ).date().isoformat()


def today():
    return local_day(int(time()))


def next_midnight(ts):
    moment = datetime.fromtimestamp(ts, LOCAL_TZ) + timedelta(days=1)
    return int(moment.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())


def policy_for(db, district):
    row = db.execute(
        select(district_policy).where(district_policy.c.district == district)
    ).mappings().first()
    if row is None:
        return {"district": district, **DEFAULT_POLICY}
    return dict(row)


def allowance_for(policy, urgent):
    # 普通批次只能用总额度扣除急查预留后的部分，急查可以用满总额度。
    if urgent:
        return policy["daily_allowance"]
    return policy["daily_allowance"] - policy["urgent_reserve"]


def usage_of(db, district, day):
    return db.scalar(select(quota_usage.c.used).where(
        quota_usage.c.district == district, quota_usage.c.day == day)) or 0


def _insert_ignore(db, values):
    name = db.dialect.name
    if name == "postgresql":
        statement = pg_insert(quota_usage).values(**values).on_conflict_do_nothing()
    elif name == "mysql":
        statement = mysql_insert(quota_usage).values(**values).on_duplicate_key_update(
            district=quota_usage.c.district)
    else:
        statement = sqlite_insert(quota_usage).values(**values).on_conflict_do_nothing()
    db.execute(statement)


def deduct(db, *, run_id, district, day, cost, urgent, now):
    """为批次扣减片区当日额度，返回扣额明细；额度不足返回 None 且不改动任何数据。

    扣减是一条带上限条件的 UPDATE，与出单在同一事务提交：两批同时提交
    也不会把同一份额度扣成负数。台账按 run_id 唯一，重跑不会重复扣额。
    """
    policy = policy_for(db, district)
    cap = allowance_for(policy, urgent)
    detail = {
        "district": district, "day": day, "cost": cost, "urgent": urgent,
        "allowance": policy["daily_allowance"], "reserve": policy["urgent_reserve"],
    }
    if cost <= 0:
        used = usage_of(db, district, day)
        return {**detail, "used": used, "remaining": max(cap - used, 0), "charged": False}
    _insert_ignore(db, {"district": district, "day": day, "used": 0, "updated_at": now})
    charge = db.execute(update(quota_usage).where(
        quota_usage.c.district == district,
        quota_usage.c.day == day,
        quota_usage.c.used + cost <= cap,
    ).values(used=quota_usage.c.used + cost, updated_at=now))
    if charge.rowcount != 1:
        return None
    db.execute(insert(quota_ledger).values(
        run_id=run_id, district=district, day=day, cost=cost, created_at=now))
    used = usage_of(db, district, day)
    return {**detail, "used": used, "remaining": cap - used, "charged": True}


def list_policies(db):
    rows = db.execute(select(district_policy).order_by(district_policy.c.district)).mappings()
    return [dict(row) for row in rows]


def set_policy(db, district, data, actor):
    values = {
        "daily_allowance": data.daily_allowance,
        "urgent_reserve": data.urgent_reserve,
        "updated_by": actor,
        "updated_at": int(time()),
    }
    name = db.dialect.name
    if name == "postgresql":
        statement = pg_insert(district_policy).values(district=district, **values)
        statement = statement.on_conflict_do_update(index_elements=["district"], set_=values)
    elif name == "mysql":
        statement = mysql_insert(district_policy).values(
            district=district, **values).on_duplicate_key_update(**values)
    else:
        statement = sqlite_insert(district_policy).values(district=district, **values)
        statement = statement.on_conflict_do_update(index_elements=["district"], set_=values)
    db.execute(statement)
    return policy_for(db, district)


def usage_view(db, day):
    policies = {row["district"]: dict(row)
                for row in db.execute(select(district_policy)).mappings()}
    usage = {row["district"]: row["used"] for row in db.execute(
        select(quota_usage).where(quota_usage.c.day == day)).mappings()}
    view = []
    for district in sorted(set(policies) | set(usage)):
        policy = policies.get(district) or {"district": district, **DEFAULT_POLICY}
        used = usage.get(district, 0)
        view.append({
            "district": district, "day": day,
            "allowance": policy["daily_allowance"], "reserve": policy["urgent_reserve"],
            "used": used,
            "normal_available": max(policy["daily_allowance"] - policy["urgent_reserve"] - used, 0),
            "urgent_available": max(policy["daily_allowance"] - used, 0),
        })
    return view
