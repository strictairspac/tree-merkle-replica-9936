from sqlalchemy import JSON, BigInteger, Boolean, Column, ForeignKey, Integer, String, Table, text
from .base import metadata


runs = Table(
    "runs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("case_id", ForeignKey("cases.id"), nullable=False, index=True),
    Column("status", String(16), nullable=False, index=True),
    Column("parameter", Integer, nullable=False),
    Column("urgent", Boolean, nullable=False, server_default=text("0")),
    Column("actor", String(48), nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Column("started_at", BigInteger, nullable=True),
    Column("finished_at", BigInteger, nullable=True),
    Column("wait_reason", String(320), nullable=True),
    Column("wait_until", BigInteger, nullable=True),
    Column("quota_day", String(10), nullable=True),
    Column("quota_cost", Integer, nullable=True),
    Column("result", JSON(none_as_null=True), nullable=True),
    Column("failure", String(320), nullable=True),
    Column("digest", String(64), nullable=True),
)
