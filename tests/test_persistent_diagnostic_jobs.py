import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.storage import (
    claim_next_diagnostic_job,
    create_diagnostic_job,
    finish_diagnostic_job,
    get_active_diagnostic_job,
    get_diagnostic_job,
    initialize,
    recover_diagnostic_jobs,
    get_intraday_session_cache,
    save_intraday_session_cache,
)


class PersistentDiagnosticJobTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = str(Path(self.temp_dir.name) / "diagnostics.db")
        self.settings = SimpleNamespace(database_path=self.db)
        self.settings_patch = patch("app.storage.get_settings", return_value=self.settings)
        self.settings_patch.start()
        initialize()

    def tearDown(self):
        self.settings_patch.stop()
        self.temp_dir.cleanup()

    def test_job_state_and_result_survive_database_reopen(self):
        created = create_diagnostic_job("job-1", "وبملت", 20)
        self.assertTrue(created["created"])
        claimed = claim_next_diagnostic_job()
        self.assertEqual(claimed["job_id"], "job-1")
        self.assertEqual(get_diagnostic_job("job-1")["status"], "running")

        finish_diagnostic_job(
            "job-1",
            status="completed",
            result={"candles": {"15m": 280, "1h": 60, "4h": 20}},
        )
        saved = get_diagnostic_job("job-1")
        self.assertEqual(saved["status"], "completed")
        self.assertEqual(saved["result"]["candles"]["1h"], 60)

    def test_running_job_is_requeued_after_restart(self):
        create_diagnostic_job("job-2", "وبملت", 20)
        claim_next_diagnostic_job()
        self.assertEqual(recover_diagnostic_jobs(), 1)
        active = get_active_diagnostic_job("وبملت", 20)
        self.assertEqual(active, {"job_id": "job-2", "status": "queued"})


    def test_completed_session_candles_are_cached_and_reloaded(self):
        bars_15m = [{"time": "09:00", "open": 10, "high": 12, "low": 9, "close": 11, "volume": 50}]
        bars_1h = [{"time": "09:00", "open": 10, "high": 12, "low": 9, "close": 11, "volume": 50}]
        bars_4h = [{"time": "09:00", "open": 10, "high": 12, "low": 9, "close": 11, "volume": 50}]
        save_intraday_session_cache("12345", "20261210", bars_15m, bars_1h, bars_4h, 8)
        cached = get_intraday_session_cache("12345", "20261210")
        self.assertEqual(cached["candles_15m"], bars_15m)
        self.assertEqual(cached["candles_1h"], bars_1h)
        self.assertEqual(cached["candles_4h"], bars_4h)
        self.assertEqual(cached["trades_received"], 8)

    def test_identical_active_job_is_not_duplicated(self):
        first = create_diagnostic_job("job-3", "وبملت", 10)
        second = create_diagnostic_job("job-4", "وبملت", 10)
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(second["job_id"], "job-3")


if __name__ == "__main__":
    unittest.main()
