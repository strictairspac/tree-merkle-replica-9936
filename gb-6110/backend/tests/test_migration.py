from sqlalchemy import create_engine, inspect, text

from migrations.v001_workbench import upgrade as upgrade_v1
from migrations.v002_quota import upgrade as upgrade_v2

# v001 时期的旧表结构，用来验证 v002 对已有库的增量补列。
OLD_CASES = ("CREATE TABLE cases (id INTEGER PRIMARY KEY AUTOINCREMENT, "
             "code VARCHAR(48) UNIQUE NOT NULL, title VARCHAR(120) NOT NULL, "
             "description VARCHAR(420) NOT NULL, payload JSON NOT NULL, "
             "created_by VARCHAR(48) NOT NULL)")
OLD_RUNS = ("CREATE TABLE runs (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "case_id INTEGER NOT NULL REFERENCES cases(id), status VARCHAR(16) NOT NULL, "
            "parameter INTEGER NOT NULL, actor VARCHAR(48) NOT NULL, "
            "created_at BIGINT NOT NULL, finished_at BIGINT, result JSON, "
            "failure VARCHAR(320), digest VARCHAR(64))")


def column_names(db, table):
    return {column["name"] for column in inspect(db).get_columns(table)}


def test_upgrade_extends_existing_database(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/existing.db")
    with engine.begin() as db:
        db.execute(text(OLD_CASES))
        db.execute(text(OLD_RUNS))
        db.execute(text("INSERT INTO cases (code, title, description, payload, created_by) "
                        "VALUES ('OLD-1', '旧资料', '', '{}', 'seed')"))
        upgrade_v1(db)
        upgrade_v2(db)
        upgrade_v2(db)  # 重复执行保持幂等
    with engine.connect() as db:
        assert {"urgent", "started_at", "wait_reason", "wait_until", "quota_day", "quota_cost"} \
            <= column_names(db, "runs")
        assert "district" in column_names(db, "cases")
        for table in ("district_policy", "quota_usage", "quota_ledger"):
            assert inspect(db).has_table(table)
        # 旧行补默认值，不影响已有数据
        row = db.execute(text("SELECT district FROM cases WHERE code = 'OLD-1'")).one()
        assert row[0] == "未分区"
        db.execute(text("INSERT INTO runs (case_id, status, parameter, actor, created_at) "
                        "VALUES (1, 'queued', 16, 'tester', 1)"))
        db.commit()
        run = db.execute(text("SELECT urgent, wait_reason, quota_cost FROM runs")).one()
        assert run == (0, None, None)


def test_upgrade_on_fresh_database(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/fresh.db")
    with engine.begin() as db:
        upgrade_v1(db)
        upgrade_v2(db)
    with engine.connect() as db:
        assert "urgent" in column_names(db, "runs")
        assert inspect(db).has_table("quota_ledger")
