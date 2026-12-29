"""
Antrean pekerjaan sederhana di dalam proses (in-process) untuk tugas yang lama,
seperti upscale dan unduhan Telegram. Request upload/mulai langsung selesai
(HTTP 202), lalu browser memantau progres lewat endpoint status.

Catatan: status job disimpan di memori. Cocok untuk satu proses server
(python run.py atau gunicorn dengan 1 worker).
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from ..utils.file_utils import merge_results


class Job:
    def __init__(
        self,
        job_id: str,
        entries: list | None,
        output_dir,
        total: int,
        auto_progress: bool = True,
    ):
        self.id = job_id
        self.entries = entries          # list file upload (None untuk job non-upload seperti Telegram)
        self.output_dir = output_dir
        self.total = total              # jumlah item/langkah yang ditampilkan ke UI
        self.done = 0
        self.auto_progress = auto_progress
        self.tasks_total = 0            # jumlah callable tugas yang benar-benar disubmit
        self.tasks_done = 0
        self.processed = []
        self.state = "running"          # running | done
        self.created = time.time()
        self.started_at = time.perf_counter()
        self.finished = None
        self.elapsed_seconds: float | None = None

    def to_dict(self) -> dict:
        """Representasi ringkas status job untuk endpoint polling."""
        return {
            "job_id": self.id,
            "state": self.state,
            "done": self.done,
            "total": self.total,
            "elapsed_seconds": self.elapsed_seconds,
        }

    def final_results(self) -> list:
        """Hasil akhir sesuai urutan upload, atau list hasil langsung bila entries=None."""
        if self.entries is None:
            return [r for r in self.processed if r is not None]
        return merge_results(self.entries, self.processed)


class JobManager:
    def __init__(self, max_workers: int = 2, max_queue: int = 30):
        self.max_workers = max(1, max_workers)
        self.max_queue = max(1, max_queue)
        self._executor = ThreadPoolExecutor(
            max_workers=self.max_workers, thread_name_prefix="omni-job"
        )
        self._jobs = {}
        self._lock = threading.Lock()
        self.pending = 0                # tugas yang belum selesai (semua job)

    def has_room(self, count: int) -> bool:
        with self._lock:
            return self.pending + count <= self.max_queue

    def get(self, job_id: str):
        with self._lock:
            return self._jobs.get(job_id)

    def active_job_ids(self) -> set[str]:
        """Kembalikan ID job yang masih running/antre agar tidak ikut terhapus cleanup."""
        with self._lock:
            return {job_id for job_id, job in self._jobs.items() if job.state != "done"}

    def update_progress(self, job: Job, done: int | None = None, total: int | None = None) -> None:
        """Update progres job secara thread-safe (dipakai oleh job 1-task seperti Telegram)."""
        with self._lock:
            if total is not None:
                job.total = max(0, int(total))
            if done is not None:
                job.done = max(0, int(done))

    def submit(self, job: Job, tasks: list, on_finish=None) -> None:
        """
        tasks: list of (nama_file, fungsi_tanpa_argumen -> dict hasil).
        on_finish dipanggil sekali setelah semua tugas job ini selesai.
        """
        with self._lock:
            job.tasks_total = len(tasks)
            job.tasks_done = 0
            job.processed = [None] * len(tasks)
            self._jobs[job.id] = job
            self.pending += len(tasks)

        if not tasks:
            self._finish(job, on_finish)
            return

        for index, (name, func) in enumerate(tasks):
            self._executor.submit(self._run_task, job, index, name, func, on_finish)

    def _run_task(self, job: Job, index: int, name: str, func, on_finish) -> None:
        try:
            result = func()
        except Exception:  # noqa: BLE001 - satu tugas gagal tidak boleh mematikan antrean
            result = {"name": name, "status": "failed", "error": "Terjadi kesalahan saat memproses tugas."}

        is_last = False
        with self._lock:
            job.processed[index] = result
            job.tasks_done += 1
            if job.auto_progress:
                job.done += 1
            self.pending = max(0, self.pending - 1)
            is_last = job.tasks_done >= job.tasks_total

        if is_last:
            self._finish(job, on_finish)

    def _finish(self, job: Job, on_finish) -> None:
        if on_finish:
            try:
                on_finish()
            except Exception:  # noqa: BLE001
                pass
        with self._lock:
            raw_elapsed = max(0.0, time.perf_counter() - job.started_at)
            rounded_elapsed = round(raw_elapsed, 2)
            job.elapsed_seconds = 0.01 if raw_elapsed > 0 and rounded_elapsed == 0.0 else rounded_elapsed
            job.finished = time.time()
            job.state = "done"   # state diubah terakhir: saat 'done', semua file sudah siap

    def purge(self, max_age_minutes: int) -> None:
        """Hapus job selesai yang lebih lama dari batas retensi."""
        cutoff = time.time() - max_age_minutes * 60
        with self._lock:
            expired = [
                job_id for job_id, job in self._jobs.items()
                if job.finished is not None and job.finished < cutoff
            ]
            for job_id in expired:
                del self._jobs[job_id]

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=False)
