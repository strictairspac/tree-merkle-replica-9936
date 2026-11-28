from sqlalchemy import JSON, Column, Integer, String, Table, text
from .base import metadata


cases = Table(
    "cases", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("code", String(48), unique=True, nullable=False),
    Column("title", String(120), nullable=False),
    Column("district", String(64), nullable=False, server_default=text("'未分区'")),
    Column("description", String(420), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("created_by", String(48), nullable=False),
)
