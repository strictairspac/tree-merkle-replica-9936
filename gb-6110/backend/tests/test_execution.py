from datetime import datetime, timedelta
from itertools import chain, repeat
from threading import Thread
from time import time as real_time

import pytest

from src.constants.job_state import JobState
from src.services import execution, quota
from src.services.execution import service_one

from helpers import (
    DC_PAYLOAD, WINDOW_COST, XH_PAYLOAD, add_policy, enqueue, force_due,
    ledger_rows, make_case, run_row, used,
)


def test_normal_run_charges_per_expanded_window():
    add_policy(allowance=8, reserve=3)
    run_id = enqueue(make_case())
    assert service_one() is True
    row = run_row(run_id)
    assert row["status"] == JobState.DONE
    assert row["quota_cost"] == WINDOW_COST
    assert row["quota_day"] == quota.today()
    detail = row["result"]["quota"]
    assert detail["district"] == "西河片区"
    assert detail["cost"] == WINDOW_COST and detail["charged"] is True
    assert detail["used"] == 3 and detail["remaining"] == 2  # 普通上限为 8-3=5
    assert used() == 3
    assert [entry["run_id"] for entry in ledger_rows()] == [run_id]


def test_normal_batch_waits_for_next_day_when_short():
    add_policy(allowance=6, reserve=3)  # 普通批次当日可用 3 份
    case_id = make_case()
    first = enqueue(case_id)
    service_one()
    assert used() == 3
    second = enqueue(case_id)
    service_one()
    row = run_row(second)
    assert row["status"] == JobState.WAITING
    assert "西河片区" in row["wait_reason"] and "次日" in row["wait_reason"]
    assert "需 3 份、剩 0 份" in row["wait_reason"]
    assert abs(row["wait_until"] - quota.next_midnight(int(real_time()))) <= 2
    assert used() == 3  # 等待中的批次不扣额
    assert len(ledger_rows()) == 1
    assert run_row(first)["status"] == JobState.DONE


def test_urgent_run_uses_reserved_quota():
    add_policy(allowance=6, reserve=3)  # 普通上限 3，急查上限 6
    case_id = make_case()
    normal_first = enqueue(case_id)
    normal_second = enqueue(case_id)
    urgent = enqueue(case_id, urgent=True)
    service_one()
    service_one()
    service_one()
    assert run_row(normal_first)["status"] == JobState.DONE
    assert run_row(normal_second)["status"] == JobState.WAITING  # 普通份额已用完
    urgent_row = run_row(urgent)
    assert urgent_row["status"] == JobState.DONE  # 急查动用预留份额开跑
    assert urgent_row["result"]["quota"]["urgent"] is True
    assert used() == 6
    # 总额度也已扣满，急查同样要等次日
    urgent_late = enqueue(case_id, urgent=True)
    service_one()
    late_row = run_row(urgent_late)
    assert late_row["status"] == JobState.WAITING
    assert "急查" in late_row["wait_reason"]
    assert service_one() is False  # 没有可领取的批次


def test_other_districts_keep_running():
    add_policy("西河片区", allowance=3, reserve=0)
    add_policy("东城片区", allowance=8, reserve=3)
    west = make_case("西河片区")
    east = make_case("东城片区")
    service_one_run = enqueue(west)
    service_one()
    blocked = enqueue(west)
    service_one()
    other = enqueue(east)
    service_one()
    assert run_row(service_one_run)["status"] == JobState.DONE
    assert run_row(blocked)["status"] == JobState.WAITING  # 西河额度用尽
    assert run_row(other)["status"] == JobState.DONE  # 东城照常点验
    assert used("西河片区") == 3 and used("东城片区") == 3


def test_concurrent_batches_never_overdraw():
    add_policy(allowance=12, reserve=0)
    case_id = make_case()
    run_ids = [enqueue(case_id) for _ in range(6)]

    def work():
        for _ in range(60):
            try:
                if not service_one():
                    return
            except Exception:
                continue  # 与 worker 一致：冲突批次留待下一轮重试

    threads = [Thread(target=work) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    states = [run_row(run_id)["status"] for run_id in run_ids]
    done = states.count(JobState.DONE)
    waiting = states.count(JobState.WAITING)
    assert done == 4 and waiting == 2  # 12 份额度恰够 4 批，每批 3 份
    assert used() == 12 == WINDOW_COST * done  # 扣额与出单批次数严格一致，没有透支
    assert len(ledger_rows()) == done
    assert {entry["run_id"] for entry in ledger_rows()} == {
        run_id for run_id in run_ids if run_row(run_id)["status"] == JobState.DONE}


def test_recovered_run_is_not_charged_twice(monkeypatch):
    add_policy(allowance=8, reserve=3)
    run_id = enqueue(make_case())
    original_finish = execution.finish
    attempts = []

    def flaky_finish(db, rid, output):
        attempts.append(rid)
        if len(attempts) == 1:
            raise RuntimeError("模拟出单前进程中断")
        return original_finish(db, rid, output)

    monkeypatch.setattr(execution, "finish", flaky_finish)
    with pytest.raises(RuntimeError):
        service_one()
    # 中断回滚：扣额与出单都不落库，批次仍在队列里
    assert run_row(run_id)["status"] == JobState.QUEUED
    assert used() == 0 and ledger_rows() == []
    service_one()  # 恢复后重跑
    row = run_row(run_id)
    assert row["status"] == JobState.DONE and row["quota_cost"] == WINDOW_COST
    assert used() == WINDOW_COST  # 只扣一次
    assert len(ledger_rows()) == 1


def test_cross_midnight_bills_start_day(monkeypatch):
    add_policy(allowance=8, reserve=3)
    run_id = enqueue(make_case())
    start = datetime(2026, 11, 24, 23, 59, 40, tzinfo=quota.LOCAL_TZ).timestamp()
    # 领取与开跑在 23:59:40，扣额与出单落在次日 00:00:20
    ticks = chain([start, start], repeat(start + 40))
    monkeypatch.setattr(execution, "time", lambda: next(ticks))
    service_one()
    row = run_row(run_id)
    assert row["status"] == JobState.DONE
    assert row["quota_day"] == "2026-11-24"  # 跨零点完成仍算开跑那天
    assert used(day="2026-11-24") == WINDOW_COST
    assert used(day="2026-11-25") == 0


def test_waiting_run_retries_after_quota_reset(monkeypatch):
    add_policy(allowance=3, reserve=0)
    case_id = make_case()
    first = enqueue(case_id)
    service_one()
    assert used() == 3  # 当日额度被第一批用满
    second = enqueue(case_id)
    service_one()
    assert run_row(second)["status"] == JobState.WAITING
    # 次日零点：等待批次到点自动重跑，用新一天的额度开跑
    tomorrow = datetime.now(quota.LOCAL_TZ) + timedelta(days=1)
    tomorrow = tomorrow.replace(hour=0, minute=0, second=5, microsecond=0)
    monkeypatch.setattr(execution, "time", lambda: tomorrow.timestamp())
    service_one()
    row = run_row(second)
    assert row["status"] == JobState.DONE
    assert row["wait_reason"] is None
    assert row["quota_day"] == tomorrow.date().isoformat()
    assert used(day=quota.local_day(int(tomorrow.timestamp()))) == WINDOW_COST
    assert run_row(first)["status"] == JobState.DONE


def test_consistent_snapshot_costs_nothing():
    add_policy("东城片区", allowance=8, reserve=3)
    run_id = enqueue(make_case("东城片区", payload=DC_PAYLOAD))
    service_one()
    row = run_row(run_id)
    assert row["status"] == JobState.DONE
    assert row["quota_cost"] == 0
    assert row["result"]["quota"]["charged"] is False
    assert used("东城片区") == 0
    assert ledger_rows() == []
