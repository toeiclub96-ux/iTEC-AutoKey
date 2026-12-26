"""Works through the queue on a background thread."""
import os
import threading
import time
from collections import Counter
from typing import Callable

from itec_driver import ItecDriver, ItecNotReady, Outcome
from job_queue import JobQueue
from models import Status
from winapi import ItecNotResponding

STATUS_OF = {Outcome.SAVED: Status.DONE, Outcome.DUPLICATE: Status.DUPLICATE,
             Outcome.MISMATCH: Status.NEEDS_FIX, Outcome.UNKNOWN_POPUP: Status.CHECK}


class _OrderChanged(Exception):
    """The user edited or removed the order while it was being typed."""


class Runner:
    """Reports ("job", {"id", "status"}), then one of ("finished", {}) or ("stopped", {"reason"}).

    Events arrive on the runner's own thread.
    """

    def __init__(self, queue: JobQueue, driver: ItecDriver, on_event: Callable[[str, dict], None]):
        self._queue, self._driver, self._on_event = queue, driver, on_event
        self._stop, self._thread = threading.Event(), None
        self._handled, self._seconds = [], 0.0

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, skip_comset: bool, skip_duplicate: bool) -> None:
        if self.running:
            raise RuntimeError("กำลังทำงานอยู่แล้ว")
        self._stop.clear()
        self._handled, self._seconds = [], 0.0
        self._thread = threading.Thread(target=self._run, args=(skip_comset, skip_duplicate), daemon=True)
        self._thread.start()

    def stop_after_current(self) -> None:
        self._stop.set()

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    def join(self, timeout: float | None = None) -> bool:
        if self._thread:
            self._thread.join(timeout)
        return not self.running

    def _run(self, skip_comset, skip_duplicate):
        started = time.monotonic()
        try:
            reason = self._work(skip_comset, skip_duplicate)
        except Exception as e:
            reason = f"เกิดข้อผิดพลาด: {e!r}"
        self._seconds = time.monotonic() - started
        self._on_event(*(("stopped", {"reason": reason}) if reason else ("finished", {})))

    def _work(self, skip_comset, skip_duplicate) -> str:
        """Returns why it stopped, or "" when nothing is left."""
        while True:
            if self._stop.is_set():
                return "หยุดตามคำสั่ง"
            job = self._queue.next_ready(skip_comset)
            if job is None:
                return ""

            def before_save():
                if not self._queue.begin_saving(job.id, job.order):
                    raise _OrderChanged
            try:
                result = self._driver.enter(job.order, before_save)
            except _OrderChanged:
                continue
            except Exception as e:
                known = isinstance(e, (ItecNotReady, ItecNotResponding))
                reason = str(e) if known else f"เกิดข้อผิดพลาด: {e!r}"
                if self._queue.get(job.id).status is Status.SAVING:
                    self._finish(job, Status.CHECK, f"ไม่แน่ใจว่าบันทึกแล้วหรือไม่: {reason}")
                return reason
            self._finish(job, STATUS_OF[result.outcome], result.detail)
            if result.outcome is Outcome.UNKNOWN_POPUP:
                return result.detail
            if result.outcome is Outcome.DUPLICATE and not skip_duplicate:
                return f"พบออเดอร์ซ้ำ {job.order.code}"

    def _finish(self, job, status, reason):
        self._queue.set_status(job.id, status, reason)
        self._handled.append(job.id)
        self._on_event("job", {"id": job.id, "status": status})

    def write_summary(self, folder: str) -> str:
        """Writes the report of the last run and returns its path."""
        handled = [self._queue.get(i) for i in dict.fromkeys(self._handled)]
        waiting = [j for j in self._queue.jobs() if j.status in (Status.NEEDS_FIX, Status.READY)
                   and j.id not in self._handled]
        counts = Counter(j.status for j in handled)
        minutes, seconds = divmod(int(self._seconds), 60)

        def line(job):
            o, why = job.order, f" ({job.reason})" if job.reason else ""
            return f"ออเดอร์ {o.file_name} p.{o.page} = {job.status}{why} // {o.code} ({o.platform}) {o.name}"
        rows = ["=" * 38, f"รายงานสรุปผล {time.strftime('%Y-%m-%d %H:%M:%S')}", "=" * 38,
                *(f"{status}: {count}" for status, count in counts.items()), "", *map(line, handled)]
        if waiting:
            rows += ["", f"ยังไม่ได้คีย์: {len(waiting)}", *map(line, waiting)]
        rows += ["", f"ใช้เวลาทั้งหมด: {minutes} นาที {seconds} วินาที"]
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"log_สรุปผล_{time.strftime('%Y%m%d_%H%M%S')}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(rows) + "\n")
        return path
