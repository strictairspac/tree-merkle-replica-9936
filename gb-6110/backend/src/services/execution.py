import logging
from time import time

from sqlalchemy import and_, or_, select, update

from src.config.resources import engine
from src.constants.job_state import JobState
from src.domain import scenario
from src.models.cases import cases
from src.models.runs import runs
from src.services import quota
from src.services.audit import record
from src.utils.serial import content_digest

logger = logging.getLogger(__name__)

# 每展开一个存在差异的树号区间扣一份片区当日额度。
COST_METRIC = "差异区间"


def claim(db):
    # 普通批次与到点重试的等待批次都按提交顺序领取；行锁保证同批不会被两个 worker 同时领取。
    statement = (
        select(runs)
        .where(or_(
            runs.c.status == JobState.QUEUED,
            and_(runs.c.status == JobState.WAITING, runs.c.wait_until <= int(time())),
        ))
        .order_by(runs.c.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    return db.execute(statement).mappings().first()


def service_one():
    try:
        with engine.begin() as db:
            task = claim(db)
            if task is None:
                return False
            # 开跑时间决定额度结算日：跨零点完成仍算开跑那天。
            started = int(time())
            db.execute(update(runs).where(runs.c.id == task["id"]).values(
                started_at=started, wait_reason=None, wait_until=None))
            source = db.execute(
                select(cases.c.payload, cases.c.district).where(cases.c.id == task["case_id"])
            ).first()
            try:
                result = scenario.run(source.payload, task["parameter"], db)
            except Exception as exc:
                # Let the failed database transaction roll back before persisting the error.
                raise JobFailure(task["id"], exc) from exc
            cost = int(result["metrics"].get(COST_METRIC, 0))
            day = quota.local_day(started)
            deduction = quota.deduct(
                db, run_id=task["id"], district=source.district, day=day,
                cost=cost, urgent=task["urgent"], now=int(time()))
            if deduction is None:
                park(db, task, source.district, day, cost)
                return True
            # 扣额与出单在同一事务生效，中断回滚则两者都不落库。
            result["quota"] = deduction
            finish(db, task["id"], {
                "status": JobState.DONE, "result": result, "digest": content_digest(result),
                "quota_day": day, "quota_cost": cost,
            })
            return True
    except StaleClaim:
        # 批次已被其他 worker 完结，本次状态写入整体回滚，继续处理下一批。
        return True


class StaleClaim(Exception):
    """领取依据已过期：批次在本地事务提交前被其他 worker 完结。"""


def park(db, task, district, day, cost):
    # 额度不足的批次挂起到次日零点，其他片区、其他批次照常点验。
    policy = quota.policy_for(db, district)
    cap = quota.allowance_for(policy, task["urgent"])
    remaining = max(cap - quota.usage_of(db, district, day), 0)
    kind = "急查" if task["urgent"] else "普通批次"
    reason = (f"{district}当日{kind}可用额度不足：需 {cost} 份、剩 {remaining} 份，"
              "次日 00:00 额度重置后自动重跑")
    change = db.execute(update(runs).where(
        runs.c.id == task["id"], runs.c.status.in_((JobState.QUEUED, JobState.WAITING))
    ).values(status=JobState.WAITING, wait_reason=reason, wait_until=quota.next_midnight(int(time()))))
    if change.rowcount != 1:
        raise StaleClaim(task["id"])
    record(db, "wait", "worker", "run", task["id"])


class JobFailure(Exception):
    def __init__(self, run_id, cause):
        super().__init__(str(cause))
        self.run_id = run_id
        self.cause = cause


def fail(job_failure):
    try:
        with engine.begin() as db:
            run_id = job_failure.run_id
            statement = select(runs.c.status).where(runs.c.id == run_id).with_for_update()
            if db.scalar(statement) not in (JobState.QUEUED, JobState.WAITING):
                return
            cause = job_failure.cause
            if isinstance(cause, (ValueError, TypeError, KeyError, OverflowError)):
                reason = str(cause) or "输入资料或批次参数不符合要求"
            else:
                reason = "处理失败，请检查 worker 日志"
            finish(db, run_id, {"status": JobState.FAILED, "failure": reason[:320]})
    except StaleClaim:
        pass


def finish(db, run_id, output):
    change = db.execute(update(runs).where(
        runs.c.id == run_id, runs.c.status.in_((JobState.QUEUED, JobState.WAITING))
    ).values(**output, finished_at=int(time())))
    if change.rowcount != 1:
        raise StaleClaim(run_id)
    record(db, str(output["status"]), "worker", "run", run_id)
