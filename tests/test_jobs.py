import os
import time

from app.services.job_service import Job, JobManager
from app.utils.file_utils import cleanup_old_jobs


def _wait_until_done(job: Job, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if job.state == "done":
            return True
        time.sleep(0.02)
    return False


def test_job_manager_completes_standard_tasks(tmp_path):
    manager = JobManager(max_workers=2, max_queue=10)
    try:
        entries = [
            {"original_name": "a.png", "path": tmp_path / "a.png", "error": None},
            {"original_name": "b.txt", "path": None, "error": "Unsupported"},
        ]
        job = Job("1" * 32, entries=entries, output_dir=tmp_path, total=1, auto_progress=True)
        assert job.to_dict()["elapsed_seconds"] is None
        assert job.to_dict()["state"] == "running"
        assert job.id in manager.active_job_ids() or manager.get(job.id) is None

        manager.submit(
            job,
            [("a.png", lambda: {"name": "a.png", "status": "success", "output": "a.jpg"})],
        )
        assert _wait_until_done(job)
        assert job.done == 1
        assert job.id not in manager.active_job_ids()
        assert isinstance(job.elapsed_seconds, float)
        assert job.elapsed_seconds > 0
        job_dict = job.to_dict()
        assert job_dict["state"] == "done"
        assert job_dict["elapsed_seconds"] == job.elapsed_seconds

        final = job.final_results()
        assert len(final) == 2
        assert final[0]["status"] == "success"
        assert final[1]["status"] == "failed"
    finally:
        manager.shutdown()


def test_job_manager_telegram_style_variable_count_finishes_cleanly(tmp_path):
    """Job must reach 'done' even when fewer messages than 'limit' are processed."""
    manager = JobManager(max_workers=1, max_queue=5)
    try:
        limit = 50
        job = Job("2" * 32, entries=None, output_dir=tmp_path, total=limit, auto_progress=False)

        def fake_telegram_task():
            # Simulate a channel with only 3 messages when user requested 50
            manager.update_progress(job, done=1, total=limit)
            manager.update_progress(job, done=3, total=3)
            return {
                "name": "telegram_download.zip",
                "status": "success",
                "output": "telegram_download.zip",
                "badge": "3 file",
            }

        manager.submit(job, [("telegram", fake_telegram_task)])
        assert _wait_until_done(job)
        assert job.state == "done"
        assert job.done == 3
        assert job.total == 3
        assert isinstance(job.elapsed_seconds, float)
        assert job.elapsed_seconds > 0
        assert job.to_dict()["elapsed_seconds"] == job.elapsed_seconds
        final = job.final_results()
        assert len(final) == 1
        assert final[0]["name"] == "telegram_download.zip"
    finally:
        manager.shutdown()


def test_cleanup_old_jobs_skips_active_job_ids(tmp_path):
    out_root = tmp_path / "outputs"
    out_root.mkdir()

    active_id = "a" * 32
    stale_id = "b" * 32
    fresh_id = "c" * 32

    for jid in (active_id, stale_id, fresh_id):
        d = out_root / jid
        d.mkdir()
        f = d / "file.bin"
        f.write_bytes(b"data")

    old_ts = time.time() - 7200  # 2 hours ago
    for jid in (active_id, stale_id):
        d = out_root / jid
        os.utime(d / "file.bin", (old_ts, old_ts))
        os.utime(d, (old_ts, old_ts))

    cleanup_old_jobs([out_root], max_age_minutes=60, active_job_ids={active_id})

    assert (out_root / active_id).exists(), "Active job directory must not be deleted"
    assert not (out_root / stale_id).exists(), "Expired inactive job directory must be deleted"
    assert (out_root / fresh_id).exists(), "Fresh job directory must be kept"
