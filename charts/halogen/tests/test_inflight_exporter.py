#!/usr/bin/env python3
"""Unit tests for the Halogen in-flight token exporter."""
import importlib.util
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from prometheus_client import CollectorRegistry, Counter, Gauge

SCRIPT = Path(__file__).resolve().parents[1] / "files" / "inflight_exporter.py"
spec = importlib.util.spec_from_file_location("inflight_exporter", SCRIPT)
exporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exporter)


def make_tracker():
    registry = CollectorRegistry()
    counter = Counter("test_generated_tokens_total", "test", registry=registry)
    gauge = Gauge("test_inflight_generated_tokens", "test", registry=registry)
    return exporter.TokenTracker(counter=counter, gauge=gauge), counter, gauge


class TestInFlightExporter(unittest.TestCase):
    def test_parse_log_line_extracts_request_and_count(self):
        line = "flash_serve: req 128 generated 4336 tokens, 301.1 s"
        self.assertEqual(exporter.parse_log_line(line), (128, 4336))
        self.assertIsNone(exporter.parse_log_line("serve_api: mtp 8394 tok"))

    def test_first_observation_only_sets_baseline(self):
        tracker, counter, gauge = make_tracker()
        tracker.observe(128, 4336)
        self.assertEqual(counter._value.get(), 0)
        tracker.observe(128, 4757)
        self.assertEqual(counter._value.get(), 421)

    def test_observe_updates_counter_and_gauge(self):
        tracker, counter, gauge = make_tracker()
        tracker.observe(128, 4336)
        tracker.observe(128, 4757)
        self.assertEqual(counter._value.get(), 421)
        self.assertEqual(gauge._value.get(), 4757)

    def test_stale_requests_drop_out_of_the_gauge(self):
        tracker, counter, gauge = make_tracker()
        tracker.observe(128, 4336)
        tracker.entries[128] = (4336, time.time() - 91)
        tracker.observe(129, 10)
        self.assertEqual(gauge._value.get(), 10)

    def test_backward_count_never_produces_a_negative_delta(self):
        tracker, counter, gauge = make_tracker()
        tracker.observe(128, 4757)
        tracker.observe(128, 100)
        self.assertEqual(counter._value.get(), 0)

    def test_reset_drops_baselines_when_a_new_log_file_appears(self):
        tracker, counter, gauge = make_tracker()
        tracker.observe(128, 4757)
        tracker.reset()
        tracker.observe(128, 100)
        tracker.observe(128, 150)
        self.assertEqual(counter._value.get(), 50)
        self.assertEqual(gauge._value.get(), 150)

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
            self.assertEqual(
                exporter.select_log([missing, str(existing)]), str(existing)
            )

    def test_log_pattern_matches_the_pod_log_directory(self):
        self.assertEqual(
            exporter.log_pattern("/var/log/pods", "halogen-abc"),
            "/var/log/pods/*_halogen-abc_*/main/*.log",
        )

    def test_observe_waits_for_a_scrape_to_finish(self):
        tracker, counter, gauge = make_tracker()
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

    def test_sigterm_exits_immediately_and_cleanly(self):
        env = {
            **os.environ,
            "POD_NAME": "halogen-test",
            "PORT": "18799",
            "LOG_DIR": "/nonexistent",
        }
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(1.5)
            self.assertIsNone(proc.poll(), "exporter exited before SIGTERM")
            started = time.monotonic()
            proc.send_signal(signal.SIGTERM)
            returncode = proc.wait(timeout=3)
            self.assertLess(time.monotonic() - started, 3)
            self.assertEqual(returncode, 0)
        finally:
            if proc.poll() is None:
                proc.kill()


if __name__ == "__main__":
    unittest.main()
