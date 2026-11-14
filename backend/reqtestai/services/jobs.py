"""后台任务管理：LLM 流水线耗时较长，接口立即返回 job_id，前端轮询进度。"""

from __future__ import annotations

import asyncio
import traceback
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

Progress = Callable[[float, str], None]


class Job(BaseModel):
    id: str
    project_id: int
    kind: str
    status: str = "pending"  # pending/running/succeeded/failed
    progress: float = 0.0
    message: str = ""
    logs: list[str] = Field(default_factory=list)
    error: str = ""
    result: dict[str, Any] | None = None
    created_at: datetime = Field(default_factory=datetime.now)
    finished_at: datetime | None = None


class JobConflict(RuntimeError):
    pass


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._tasks: dict[str, asyncio.Task] = {}

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def list(self, project_id: int | None = None) -> list[Job]:
        jobs = [j for j in self._jobs.values() if project_id is None or j.project_id == project_id]
        return sorted(jobs, key=lambda j: j.created_at, reverse=True)

    def running_for(self, project_id: int) -> Job | None:
        return next((j for j in self._jobs.values()
                     if j.project_id == project_id and j.status in ("pending", "running")), None)

    def submit(self, project_id: int, kind: str,
               work: Callable[[Progress], Awaitable[dict[str, Any] | None]]) -> Job:
        if (running := self.running_for(project_id)) is not None:
            raise JobConflict(f"项目已有正在执行的任务（{running.kind}），请等待其完成")
        job = Job(id=uuid.uuid4().hex[:12], project_id=project_id, kind=kind)
        self._jobs[job.id] = job

        def progress(pct: float, msg: str) -> None:
            job.progress = round(min(max(pct, job.progress), 100), 1)
            job.message = msg
            job.logs.append(f"[{datetime.now():%H:%M:%S}] {msg}")

        async def runner() -> None:
            job.status = "running"
            try:
                job.result = await work(progress) or {}
                job.status, job.progress = "succeeded", 100
            except Exception as exc:  # 记录错误供前端展示
                job.status = "failed"
                job.error = f"{type(exc).__name__}: {exc}"
                job.logs.append(traceback.format_exc(limit=3))
            finally:
                job.finished_at = datetime.now()

        self._tasks[job.id] = asyncio.get_running_loop().create_task(runner())
        return job

    async def wait(self, job_id: str) -> Job:
        """测试辅助：等待任务结束。"""
        task = self._tasks.get(job_id)
        if task is not None:
            await task
        return self._jobs[job_id]


jobs = JobManager()
