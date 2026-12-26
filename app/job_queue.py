"""The list of orders and their status, kept in SQLite so work survives a restart."""
import json
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from typing import Callable

from models import Order, Status
from pdf_reader import PROVINCES, SkippedPage

FINISHED = (Status.DONE, Status.DUPLICATE, Status.SKIPPED, Status.USER_HANDLED)
ACTIVE = (Status.NEEDS_FIX, Status.READY, Status.SAVING, Status.CHECK)
EDITABLE = (Status.NEEDS_FIX, Status.READY)
CONFLICT = "เลขออเดอร์ซ้ำในคิวแต่ข้อมูลไม่ตรงกัน"
SENDER_ZONE = "33"  # Nakhon Nayok, where the shop sends from
CONFIRM_PROVINCE = "ยืนยันจังหวัด อาจเป็นที่อยู่ผู้ส่ง"
INTERRUPTED = "โปรแกรมหยุดระหว่างบันทึก โปรดตรวจใน ITECStock"


@dataclass
class Job:
    id: int
    order: Order
    status: Status
    reason: str
    updated_at: float


def _marks(values):
    return ",".join("?" * len(values))


def _fingerprint(order: Order) -> str:
    """Identifies what the PDF said, so later edits do not make the same file look new."""
    return json.dumps([order.code, order.type_id, order.zone_id, order.name], ensure_ascii=False)


def needs_confirmation(order: Order) -> bool:
    """The reader may have taken the sender's address instead of the customer's."""
    return order.zone_id == SENDER_ZONE and not order.province_confirmed


class JobQueue:
    """Safe to use from several threads: one connection guarded by a lock."""

    def __init__(self, db_path: str, clock: Callable[[], float] = time.time):
        self._lock, self._clock = threading.RLock(), clock
        self._db = sqlite3.connect(db_path, check_same_thread=False)
        with self._lock, self._db:
            self._db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL, order_json TEXT NOT NULL,
                fingerprint TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL, updated_at REAL NOT NULL)""")
            self._db.execute("CREATE INDEX IF NOT EXISTS jobs_code ON jobs (code)")
            self._db.execute("UPDATE jobs SET status = ?, reason = ?, updated_at = ? WHERE status = ?",
                             (Status.CHECK, INTERRUPTED, self._clock(), Status.SAVING))
            for job in self.jobs(Status.READY):  # an older version may have had fewer checks
                if self._problem(job):
                    self._recheck(job)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # --- reading ---
    def jobs(self, status: Status | None = None) -> list[Job]:
        return self._select("status = ?" if status else "1", (status,) if status else ())

    def recent(self, since: float) -> list[Job]:
        """Everything unfinished, plus jobs finished after `since`."""
        return self._select(f"status NOT IN ({_marks(FINISHED)}) OR updated_at >= ?", (*FINISHED, since))

    def get(self, job_id: int) -> Job:
        found = self._select("id = ?", (job_id,))
        if not found:
            raise KeyError(job_id)
        return found[0]

    def next_ready(self, skip_comset: bool) -> Job | None:
        return next((j for j in self.jobs(Status.READY) if not (skip_comset and j.order.is_comset)), None)

    def _select(self, where, values) -> list[Job]:
        with self._lock:
            rows = self._db.execute(
                f"SELECT id, order_json, status, reason, updated_at FROM jobs WHERE {where} ORDER BY id",
                values).fetchall()
        return [Job(i, Order(**json.loads(o)), Status(s), r, t) for i, o, s, r, t in rows]

    # --- adding ---
    def add(self, orders: list[Order]) -> int:
        """Adds new orders and returns how many. Orders already read before are ignored."""
        added = 0
        with self._lock, self._db:
            for order in orders:
                mark = _fingerprint(order)
                if self._db.execute("SELECT 1 FROM jobs WHERE fingerprint = ? AND status != ?",
                                    (mark, Status.SKIPPED)).fetchone():
                    continue
                self._insert(order, mark, Status.READY, "")
                self._recheck_code(order.code)
                added += 1
        return added

    def add_skipped(self, pages: list[SkippedPage]) -> None:
        with self._lock, self._db:
            for p in pages:
                mark = json.dumps(["page", p.file_name, p.page, p.reason], ensure_ascii=False)
                if not self._db.execute("SELECT 1 FROM jobs WHERE fingerprint = ?", (mark,)).fetchone():
                    self._insert(Order("-", "-", "0", "-", "-", "-", file_name=p.file_name, page=p.page),
                                 mark, Status.SKIPPED, p.reason)

    def _insert(self, order, mark, status, reason):
        self._db.execute("INSERT INTO jobs (code, order_json, fingerprint, status, reason, updated_at) "
                         "VALUES (?, ?, ?, ?, ?, ?)",
                         (order.code, json.dumps(asdict(order), ensure_ascii=False), mark, status, reason,
                          self._clock()))

    # --- changing ---
    def update(self, job_id: int, *, name: str | None = None, zone_id: str | None = None) -> None:
        with self._lock, self._db:
            job = self.get(job_id)
            if job.status not in EDITABLE:
                raise ValueError(f"แก้รายการที่สถานะ '{job.status}' ไม่ได้")
            if name is not None:
                job.order.name = name.strip()
            if zone_id is not None:
                job.order.zone_id, job.order.province = zone_id, PROVINCES.get(zone_id, "ไม่พบจังหวัด")
                job.order.province_confirmed = True
            self._db.execute("UPDATE jobs SET order_json = ? WHERE id = ?",
                             (json.dumps(asdict(job.order), ensure_ascii=False), job_id))
            self._recheck(job)

    def confirm_province(self, job_id: int) -> None:
        self.update(job_id, zone_id=self.get(job_id).order.zone_id)

    def set_status(self, job_id: int, status: Status, reason: str = "") -> None:
        with self._lock, self._db:
            job = self.get(job_id)
            self._write_status(job_id, status, reason)
            if status in FINISHED:
                self._recheck_code(job.order.code)

    def move(self, job_id: int, allowed: tuple[Status, ...], status: Status, reason: str = "") -> bool:
        """Like set_status, but only if the job is still in one of the `allowed` states."""
        with self._lock, self._db:
            job = self.get(job_id)
            if job.status not in allowed:
                return False
            self._write_status(job_id, status, reason)
            self._recheck_code(job.order.code)
            return True

    def begin_saving(self, job_id: int, order: Order) -> bool:
        """Marks the job as being saved, unless it was edited or removed since `order` was read."""
        with self._lock, self._db:
            job = self.get(job_id)
            if job.status not in (Status.READY, Status.SAVING) or job.order != order:
                return False
            self._write_status(job_id, Status.SAVING, "")
            return True

    def purge(self, days: int = 30) -> int:
        with self._lock, self._db:
            return self._db.execute(
                f"DELETE FROM jobs WHERE updated_at < ? AND status IN ({_marks(FINISHED)})",
                (self._clock() - days * 86400, *FINISHED)).rowcount

    def _write_status(self, job_id, status, reason):
        self._db.execute("UPDATE jobs SET status = ?, reason = ?, updated_at = ? WHERE id = ?",
                         (status, reason, self._clock(), job_id))

    # --- sorting into READY and NEEDS_FIX ---
    def _recheck_code(self, code):
        """Conflicts involve several jobs, so adding or finishing one can change the others."""
        for job in self._select("code = ?", (code,)):
            if job.status is Status.READY or (job.status is Status.NEEDS_FIX and job.reason == CONFLICT):
                self._recheck(job)

    def _recheck(self, job):
        problem = self._problem(job)
        self._write_status(job.id, Status.NEEDS_FIX if problem else Status.READY, problem)

    def _problem(self, job) -> str:
        if job.order.name.strip() in ("", "ไม่พบชื่อ"):
            return "ไม่พบชื่อ"
        if job.order.zone_id in ("0", "1") or job.order.zone_id not in PROVINCES:
            return "ไม่พบจังหวัด"
        if self._db.execute(f"SELECT 1 FROM jobs WHERE code = ? AND id != ? AND status IN ({_marks(ACTIVE)})",
                            (job.order.code, job.id, *ACTIVE)).fetchone():
            return CONFLICT
        if needs_confirmation(job.order):
            return CONFIRM_PROVINCE
        return ""
