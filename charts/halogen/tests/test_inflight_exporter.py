#!/usr/bin/env python3
"""Unit tests for the Halogen in-flight token exporter."""
import importlib.util
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "files" / "inflight_exporter.py"
spec = importlib.util.spec_from_file_location("inflight_exporter", SCRIPT)
exporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exporter)


class TestInFlightExporter(unittest.TestCase):
    def test_parse_log_line_extracts_request_and_count(self):
        line = "flash_serve: req 128 generated 4336 tokens, 301.1 s"
        self.assertEqual(exporter.parse_log_line(line), (128, 4336))
        self.assertIsNone(exporter.parse_log_line("serve_api: mtp 8394 tok"))

    def test_first_observation_only_sets_baseline(self):
        tracker = exporter.TokenTracker()
        self.assertEqual(tracker.observe(128, 4336), 0)
        self.assertEqual(tracker.observe(128, 4757), 421)

    def test_render_emits_monotonic_counter_and_gauge(self):
        tracker = exporter.TokenTracker()
        tracker.observe(128, 4336)
        tracker.observe(128, 4757)
        text = tracker.render()
        self.assertIn("halogen:generated_tokens_total 421", text)
        self.assertIn("halogen:inflight_generated_tokens 4757", text)
        self.assertIn("# TYPE halogen:generated_tokens_total counter", text)
        self.assertIn("# TYPE halogen:inflight_generated_tokens gauge", text)

    def test_stale_requests_drop_out_of_the_gauge(self):
        tracker = exporter.TokenTracker()
        tracker.observe(128, 4336)
        tracker.entries[128] = (4336, time.time() - 91)
        self.assertIn("halogen:inflight_generated_tokens 0", tracker.render())

    def test_backward_count_never_produces_a_negative_delta(self):
        tracker = exporter.TokenTracker()
        tracker.observe(128, 4757)
        self.assertEqual(tracker.observe(128, 100), 0)

    def test_reset_drops_baselines_when_a_new_log_file_appears(self):
        tracker = exporter.TokenTracker()
        tracker.observe(128, 4757)
        tracker.reset()
        self.assertEqual(tracker.observe(128, 100), 0)
        self.assertEqual(tracker.observe(128, 150), 50)
        self.assertEqual(tracker.total, 50)

    def test_select_log_prefers_the_most_recently_written_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "smoke_ollama_main-aaa.log"
            new = Path(tmp) / "smoke_ollama_main-zzz.log"
            old.write_text("old")
            new.write_text("new")
            os.utime(old, (1, 1))
            os.utime(new, (2, 2))
            self.assertEqual(exporter.select_log([str(new), str(old)]), str(new))

    def test_select_log_ignores_paths_that_disappear(self):
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "smoke_ollama_main-aaa.log"
            existing.write_text("old")
            os.utime(existing, (2, 2))
            missing = str(Path(tmp) / "smoke_ollama_main-zzz.log")
            self.assertEqual(exporter.select_log([missing, str(existing)]), str(existing))

    def test_log_pattern_matches_the_pod_log_directory(self):
        self.assertEqual(
            exporter.log_pattern("/var/log/pods", "halogen-abc"),
            "/var/log/pods/*_halogen-abc_*/main/*.log",
        )

    def test_observe_waits_for_a_scrape_to_finish(self):
        tracker = exporter.TokenTracker()
        started = threading.Event()

        def hold_lock():
            with tracker.lock:
                started.set()
                time.sleep(0.2)

        holder = threading.Thread(target=hold_lock)
        holder.start()
        self.assertTrue(started.wait(1), "scrape never took the lock")
        began = time.monotonic()
        tracker.observe(128, 100)
        self.assertGreaterEqual(time.monotonic() - began, 0.1)
        holder.join(1)


if __name__ == "__main__":
    unittest.main()
