"""Processing jobs: pipeline steps run one at a time in a worker thread, each as its own process.

A step is `spectra-capture <step> --scene <project> ...` (`python -m spectra_capture` from source,
spectra-capture.exe next to Spectra.exe when installed), the same command a user could type, so the
app and the command line can't drift apart. Output is kept (last 5000 lines) for the
Process panel, and progress is read from the trainer's progress bar and COLMAP/gsplat counters.
"""

from __future__ import annotations

import itertools
import os
import queue
import re
import signal
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field

from ..runtime import step_command
from .projects import PIPELINES, Project

_PCT = re.compile(r"(\d{1,3})%\|")
_FRAC = re.compile(r"\b(\d+)\s*/\s*(\d+)\b")
_ids = itertools.count(1)


@dataclass
class Job:
    project: Project
    steps: list[str]
    id: int = field(default_factory=lambda: next(_ids))
    state: str = "queued"          # queued | running | done | failed | cancelled
    current: int = -1
    progress: float = 0.0           # within the current step, 0..1 (0 when unknown)
    message: str = ""
    error: str | None = None
    created: float = field(default_factory=time.time)
    finished: float | None = None
    lines: deque = field(default_factory=lambda: deque(maxlen=5000))
    seq: int = 0
    proc: subprocess.Popen | None = None
    cancel_requested: bool = False

    def add_line(self, text: str) -> None:
        self.seq += 1
        self.lines.append((self.seq, text))
        stripped = text.strip()
        if stripped.startswith("==>"):
            self.message = stripped[3:].strip()
            self.progress = 0.0
        m = _PCT.search(text)
        if m:
            self.progress = min(1.0, int(m.group(1)) / 100)
        elif "it/s" in text or "s/it" in text:
            f = _FRAC.search(text)
            if f and int(f.group(2)) > 0:
                self.progress = min(1.0, int(f.group(1)) / int(f.group(2)))

    def snapshot(self, since: int | None = None) -> dict:
        titles = dict(PIPELINES.get(self.project.kind, PIPELINES["posed"]))
        out = {
            "id": self.id, "project": self.project.id, "state": self.state, "current": self.current,
            "steps": [{"id": s, "title": titles.get(s, s)} for s in self.steps],
            "progress": round(self.progress, 4), "message": self.message, "error": self.error,
            "created": self.created, "finished": self.finished, "seq": self.seq,
        }
        if since is not None:
            out["lines"] = [{"n": n, "text": t} for n, t in list(self.lines) if n > since][-2000:]
        return out


def kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


class JobRunner:
    def __init__(self, env=None) -> None:
        self.env = env            # optional callable -> dict of extra environment for each step
        self.jobs: dict[int, Job] = {}
        self.queue: queue.Queue[Job] = queue.Queue()
        self.lock = threading.Lock()
        self.on_change = None  # optional callback(job)
        threading.Thread(target=self._work, name="spectra-jobs", daemon=True).start()

    # ------------------------------------------------------------------ API

    def submit(self, project: Project, steps: list[str]) -> Job:
        known = {s for s, _ in PIPELINES.get(project.kind, [])}
        bad = [s for s in steps if s not in known]
        if bad:
            raise ValueError(f"unknown step(s) for a {project.kind} project: {', '.join(bad)}")
        with self.lock:
            for j in self.jobs.values():
                if j.project.id == project.id and j.state in ("queued", "running"):
                    raise RuntimeError("this project is already being processed")
            job = Job(project, steps)
            self.jobs[job.id] = job
        self.queue.put(job)
        return job

    def cancel(self, job_id: int) -> bool:
        job = self.jobs.get(job_id)
        if not job or job.state not in ("queued", "running"):
            return False
        job.cancel_requested = True
        if job.proc is not None:
            kill_tree(job.proc)
        return True

    def list(self) -> list[dict]:
        return [j.snapshot() for j in sorted(self.jobs.values(), key=lambda j: -j.id)[:50]]

    def active_for(self, project_id: str) -> Job | None:
        for j in self.jobs.values():
            if j.project.id == project_id and j.state in ("queued", "running"):
                return j
        return None

    def shutdown(self) -> None:
        for j in self.jobs.values():
            if j.proc is not None:
                kill_tree(j.proc)

    # ------------------------------------------------------------------ worker

    def _work(self) -> None:
        while True:
            job = self.queue.get()
            if job.cancel_requested:
                job.state, job.finished = "cancelled", time.time()
                continue
            job.state = "running"
            try:
                for i, step in enumerate(job.steps):
                    job.current, job.progress, job.message = i, 0.0, ""
                    rc = self._run_step(job, step)
                    if job.cancel_requested:
                        job.state = "cancelled"
                        job.add_line("-- cancelled")
                        break
                    if rc != 0:
                        job.state = "failed"
                        errs = [t for _, t in job.lines if t.lstrip().startswith("xx ")]
                        job.error = (errs[-1].strip()[3:] if errs else f"{step} exited with code {rc}")
                        break
                    job.progress = 1.0
                else:
                    job.state = "done"
            except Exception as exc:  # spawning failed etc.
                job.state, job.error = "failed", str(exc)
            job.finished = time.time()
            job.proc = None

    def _run_step(self, job: Job, step: str) -> int:
        rest = ["--scene", str(job.project.root), *job.project.step_args(step)]
        args = step_command(step, rest)
        job.add_line(f"$ spectra-capture {step} " + " ".join(rest[2:]))
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONUTF8="1", NO_COLOR="1", **(self.env() if self.env else {}))
        kw: dict = {}
        if os.name == "nt":
            kw["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kw["start_new_session"] = True
        job.proc = subprocess.Popen(args, cwd=job.project.root, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)
        assert job.proc.stdout is not None
        buf = b""
        while True:
            chunk = job.proc.stdout.read1(4096) if hasattr(job.proc.stdout, "read1") else job.proc.stdout.read(4096)
            if not chunk:
                break
            buf += chunk
            parts = re.split(rb"[\r\n]", buf)
            buf = parts.pop()
            for p in parts:
                if p.strip():
                    job.add_line(p.decode("utf-8", "replace"))
        if buf.strip():
            job.add_line(buf.decode("utf-8", "replace"))
        return job.proc.wait()
