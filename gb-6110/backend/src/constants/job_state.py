from enum import StrEnum


class JobState(StrEnum):
    QUEUED = "queued"
    WAITING = "waiting"
    DONE = "done"
    FAILED = "failed"
