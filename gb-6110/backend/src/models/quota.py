from sqlalchemy import BigInteger, Column, ForeignKey, Integer, String, Table
from .base import metadata


# 每个片区的每日点验额度：总额度 + 其中专供急查的预留份数。
district_policy = Table(
    "district_policy", metadata,
    Column("district", String(64), primary_key=True),
    Column("daily_allowance", Integer, nullable=False),
    Column("urgent_reserve", Integer, nullable=False),
    Column("updated_by", String(48), nullable=False),
    Column("updated_at", BigInteger, nullable=False),
)

# 片区 × 自然日的已扣份数，扣减用带上限条件的 UPDATE 完成，并发不会扣成负数。
quota_usage = Table(
    "quota_usage", metadata,
    Column("district", String(64), primary_key=True),
    Column("day", String(10), primary_key=True),
    Column("used", Integer, nullable=False, default=0),
    Column("updated_at", BigInteger, nullable=False),
)

# 扣额台账：run_id 唯一，中断恢复后重跑同一批次不会重复扣额。
quota_ledger = Table(
    "quota_ledger", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", ForeignKey("runs.id"), unique=True, nullable=False),
    Column("district", String(64), nullable=False),
    Column("day", String(10), nullable=False),
    Column("cost", Integer, nullable=False),
    Column("created_at", BigInteger, nullable=False),
)
