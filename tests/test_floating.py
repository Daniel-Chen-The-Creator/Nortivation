"""Offline timer: SQLite is authoritative, including across process restarts."""

import asyncio
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from nortivation import app, connections, floating, releases, store

WEEK = "2027-01-11"
PICK = {"week": WEEK, "task": ""}


class FloatingTimer(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "HOME", home))
        self.enterContext(patch.object(floating, "_events", floating._Events()))
        self.now = int(datetime(2027, 1, 12, tzinfo=timezone.utc).timestamp() * 1000)
        self.up = 8700
        self.enterContext(patch.object(floating, "_uptime", lambda: self.up))
        self.enterContext(
            patch.object(store.time, "time_ns", lambda: self.now * 1_000_000)
        )
        self.client = TestClient(
            app.app,
            base_url=connections.ORIGIN,
            headers={"X-Nortivation": "1", "Origin": connections.ORIGIN},
        )
        self.addCleanup(self.client.close)

    def advance(self, ms):
        self.now += ms
        self.up += ms

    def state(self):
        return self.client.get("/api/state").raise_for_status().json()

    def post(self, path, data, status=200):
        result = self.client.post("/api/" + path, json=data)
        self.assertEqual(result.status_code, status, result.text)
        if status == 200:
            self.assertIs(result.json(), True)

    def task(self, name="Exercise"):
        self.client.post(
            "/api/tasks", json={"title": name, "course": "ABC101", "week": WEEK}
        ).raise_for_status()
        return next(k for k, t in self.state()["tasks"].items() if t["title"] == name)

    def test_native_and_web_use_one_clock_and_reset_keeps_saved_history(self):
        key = self.task()
        original = self.state()["focus"]
        floating.enable_native()
        self.post("floating/open", dict(PICK, task=key))
        snap, show = floating.poll_native()
        self.assertTrue(show)
        self.assertEqual(snap["courseId"], "ABC101")
        self.assertEqual(snap["title"], "Exercise")
        self.assertEqual(snap["selected"], key)
        self.assertEqual(self.state()["focus"], original)
        floating.native_action("start", 0, selected_id=key)
        self.advance(4000)
        running = self.state()["floating"]
        self.assertEqual(running["status"], "running")
        self.assertEqual(running["elapsedMs"], 4000)
        self.assertEqual(running["startedAt"], self.now - 4000)
        self.assertEqual(
            floating.poll_native(), (dict(running, uptimeMs=self.up), False)
        )
        self.post("focus/pause", {"version": 1})
        self.advance(9000)
        paused = self.state()["floating"]
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(paused["pausedAt"], self.now - 9000)
        self.assertEqual(paused["elapsedMs"], 4000)
        self.assertEqual(paused["accumulatedElapsedMs"], 4000)
        self.post("focus/pause", {"version": 2}, 409)
        floating.native_action("resume", 2)
        self.advance(5000)
        resumed = self.state()["floating"]
        self.assertEqual(resumed["elapsedMs"], 9000)
        self.assertEqual(resumed["sessionId"], running["sessionId"])
        self.post("focus/reset", {"version": 3})
        state = self.state()
        self.assertEqual(state["floating"]["status"], "idle")
        self.assertEqual(state["floating"]["elapsedMs"], 0)
        self.assertIsNone(state["focus"]["active"])
        (saved,) = state["focus"]["history"]
        self.assertEqual(saved["course"], "ABC101")
        self.assertEqual(saved["duration"], 4000)
        self.assertEqual(saved["task"], key)
        floating.native_action("start", 4)
        self.advance(3300)
        floating.native_action("pause", 5)
        floating.native_action("reset", 6)
        self.assertEqual(
            [i["duration"] for i in self.state()["focus"]["history"]], [3300, 4000]
        )

    def test_completion_edit_delete_and_finish_while_paused(self):
        self.post("focus/start", {"version": 0})
        self.advance(4000)
        self.post("focus/pause", {"version": 1})
        self.advance(20_000)
        self.post("focus/finish", {"version": 2})
        state = self.state()
        self.assertEqual(state["floating"]["status"], "completed")
        self.assertEqual(state["floating"]["elapsedMs"], 4000)
        (interval,) = state["focus"]["history"]
        self.post(
            "focus/edit", {"version": 3, "record": interval["id"], "duration": 123}
        )
        self.assertEqual(self.state()["floating"]["elapsedMs"], 123)
        self.post("focus/delete", {"version": 4, "record": interval["id"]})
        self.assertEqual(self.state()["floating"]["elapsedMs"], 0)
        self.post("floating/select", PICK)
        self.assertEqual(self.state()["floating"]["status"], "idle")
        self.post("focus/start", {"version": 5})
        self.advance(1500)
        self.post("focus/finish", {"version": 6})
        self.post("focus/reset", {"version": 7})
        self.assertEqual(self.state()["focus"]["history"][0]["duration"], 1500)

    def test_concurrent_native_and_browser_finish_once(self):
        floating.enable_native()
        self.post("focus/start", {"version": 0})
        self.advance(12345)
        barrier = threading.Barrier(2)

        def native():
            barrier.wait(5)
            try:
                floating.native_action("finish", 1)
            except HTTPException as exc:
                return exc.status_code
            return 200

        with ThreadPoolExecutor(max_workers=1) as worker:
            result = worker.submit(native)
            barrier.wait(5)
            web = self.client.post("/api/focus/finish", json={"version": 1})
            self.assertEqual(sorted((web.status_code, result.result(5))), [200, 409])
        state = self.state()
        self.assertEqual(state["focus"]["version"], 2)
        self.assertEqual(state["floating"]["status"], "completed")
        self.assertEqual([i["duration"] for i in state["focus"]["history"]], [12345])

    def test_sleep_clock_jumps_restart_and_old_records(self):
        with store.db() as s:
            s["focus"]["history"] = [{"seconds": 20}]
        self.post("focus/start", {"version": 0})
        self.advance(8 * 3600_000)
        elapsed = self.state()["floating"]["elapsedMs"]
        self.assertEqual(elapsed, 8 * 3600_000)
        self.now += 5 * 3600_000
        self.advance(3000)
        self.assertEqual(self.state()["floating"]["elapsedMs"], elapsed + 3000)
        self.now -= 12 * 3600_000
        self.advance(1000)
        corrected = self.state()
        self.assertEqual(corrected["floating"]["elapsedMs"], elapsed + 4000)
        self.assertEqual(
            corrected["focus"]["active"]["since"], self.now - elapsed - 4000
        )
        # Reopen with no monotonic baseline (including time spent offline).
        floating._events = floating._Events()
        self.up = 0
        self.now += 8000
        self.assertEqual(self.state()["floating"]["elapsedMs"], elapsed + 12_000)
        self.post("focus/finish", {"version": 1})
        rows = self.state()["focus"]["history"]
        self.assertEqual(rows[0]["duration"], elapsed + 12_000)
        self.assertEqual(rows[1], {"seconds": 20})
        floating._events = floating._Events()
        self.assertEqual(self.state()["floating"]["status"], "completed")
        self.assertEqual(self.state()["floating"]["elapsedMs"], elapsed + 12_000)

    def test_sleep_during_clock_read_and_busy_gui_publisher(self):
        floating.enable_native()
        self.post("focus/start", {"version": 0})
        before = self.up
        self.advance(3600_000)
        # Simulate the system sleeping after the first clock read.
        with patch.object(
            floating, "_uptime", side_effect=[before, self.up, self.up, self.up]
        ):
            self.assertEqual(self.state()["floating"]["elapsedMs"], 3600_000)
        with floating._events.lock:
            self.assertEqual(floating.poll_native(), (None, False))
        self.assertEqual(floating.poll_native()[0]["elapsedMs"], 3600_000)

    def test_clock_jump_before_native_delivery_never_reaches_tk(self):
        floating.enable_native()
        self.post("focus/start", {"version": 0})
        self.advance(6000)
        self.now += 8 * 3600_000
        native, _ = floating.poll_native()
        self.assertEqual(native["uptimeMs"], floating.uptime_ms())
        self.assertEqual(native["elapsedMs"], 6000)
        self.assertEqual(native["serverNow"], self.now)
        web = self.state()["floating"]
        self.assertNotIn("uptimeMs", web)
        self.assertEqual(web["elapsedMs"], native["elapsedMs"])
        self.advance(1500)
        self.now -= 10 * 3600_000
        self.assertEqual(floating.poll_native()[0]["elapsedMs"], 7500)
        self.post("focus/finish", {"version": 1})
        self.assertEqual(self.state()["focus"]["history"][0]["duration"], 7500)

    def test_legacy_future_start_uses_nonnegative_elapsed(self):
        with store.db() as s:
            s["focus"]["active"] = dict(
                session="old", since=self.now + 60_000, task="", title="Read"
            )
        floating._events = floating._Events()
        state = self.state()
        self.assertEqual(state["floating"]["elapsedMs"], 0)
        self.assertEqual(state["focus"]["active"]["since"], self.now)
        self.advance(1600)
        self.post("focus/pause", {"version": 0})
        self.assertEqual(self.state()["floating"]["elapsedMs"], 1600)

    def test_task_completion_notifies_after_commit_and_never_on_rollback(self):
        key = self.task()
        floating.enable_native()
        self.post("focus/start", dict(PICK, task=key, version=0))
        before = floating.poll_native()[0]
        self.advance(2400)
        with self.assertRaises(RuntimeError), store.db() as s:
            floating.request_open(s)
            app.apply_focus(s, "pause", app.FocusChange(version=1))
            self.assertEqual(floating.poll_native(), (None, False))
            raise RuntimeError("rollback")
        self.assertEqual(self.state()["floating"]["generation"], before["generation"])
        self.assertEqual(floating.poll_native(), (None, False))
        self.client.post(f"/api/tasks/{key}/done").raise_for_status()
        after, show = floating.poll_native()
        self.assertFalse(show)
        self.assertEqual(after["selected"], "")
        self.assertEqual(after["status"], "completed")
        self.assertEqual(after["elapsedMs"], 2400)
        self.assertEqual(dict(self.state()["floating"], uptimeMs=self.up), after)
        self.assertIsNone(self.state()["focus"]["active"])
        self.post("floating/select", dict(PICK, task=key), 409)

    def test_selection_expiry_and_open_conflicts(self):
        key = self.task()
        chosen = dict(PICK, task=key)
        self.post("floating/open", chosen, 409)
        floating.enable_native()
        self.post("floating/select", dict(chosen, week="2027-01-18"), 409)
        self.post("floating/select", dict(chosen, week="2027-02-33"), 422)
        self.post("floating/select", chosen)
        with self.assertRaises(HTTPException):
            floating.native_action("start", 0, selected_id="")
        self.advance(7 * 86400_000)
        with self.assertRaises(HTTPException):
            floating.native_action("start", 0, selected_id=key)
        self.assertEqual(self.state()["floating"]["selected"], "")
        self.post("floating/select", chosen)
        with store.db() as s:
            s["tasks"][key]["week"] = "2027-01-18"
        with self.assertRaises(HTTPException):
            floating.native_action("start", 0, selected_id=key)
        self.post("floating/open", chosen, 409)
        self.assertEqual(self.state()["floating"]["selected"], "")
        self.assertFalse(floating.poll_native()[1])
        self.post("focus/start", {"version": 0})
        self.post("floating/select", PICK, 409)
        self.post("floating/open", chosen)
        self.assertTrue(floating.poll_native()[1])
        self.assertEqual(self.state()["floating"]["taskId"], "")

    def test_settings_validate_and_persist_without_mutating_focus(self):
        initial = self.state()
        self.assertFalse(initial["floating"]["native"])
        self.assertEqual(initial["floating"]["prefs"], floating.DEFAULTS)
        for invalid in (
            {"title": True},
            {"compact": 1},
            {"compact": "true"},
            {"compact": None},
            {},
        ):
            self.post("floating/settings", invalid, 422)
        self.post("floating/settings", {"compact": True, "showTask": False})
        floating.settings({"alwaysOnTop": False})
        floating._events = floating._Events()
        floating.enable_native()
        restored = self.state()
        self.assertEqual(restored["focus"], initial["focus"])
        self.assertEqual(
            restored["floating"]["prefs"],
            dict(floating.DEFAULTS, compact=True, showTask=False, alwaysOnTop=False),
        )
        self.post("floating/open", PICK)
        self.assertTrue(floating.poll_native()[1])
        self.post("floating/open", PICK)
        self.assertTrue(floating.poll_native()[1])
        self.post("floating/settings", {"enabled": False})
        self.post("floating/open", PICK, 409)
        with self.assertRaises(HTTPException):
            floating.native_action("start", 0)
        self.post("focus/start", {"version": 0})

    def test_update_guard_and_local_origin(self):
        floating.enable_native()
        with patch.object(releases, "public", return_value={"status": "installing"}):
            with self.assertRaises(HTTPException):
                floating.native_action("start", 0)
            with self.assertRaises(HTTPException):
                floating.settings({"compact": True})
            self.post("focus/start", {"version": 0}, 409)
        result = self.client.post(
            "/api/floating/open", json=PICK, headers={"origin": "https://example.org"}
        )
        self.assertEqual(result.status_code, 403)
        self.assertIsNone(self.state()["focus"]["active"])

    def test_watch_no_database_polling_no_generation_on_ticks(self):
        floating.enable_native()
        self.post("focus/start", {"version": 0})
        gen = self.state()["floating"]["generation"]
        path = f"/api/floating/watch?after={gen}"
        self.advance(60_000)
        self.task()
        self.assertEqual(self.state()["floating"]["generation"], gen)
        self.assertEqual(floating.poll_native()[0]["elapsedMs"], 60_000)
        with (
            patch.object(store.sqlite3, "connect", side_effect=AssertionError("read")),
            patch.object(floating, "WATCH_TIMEOUT", 0.02),
        ):
            self.assertEqual(floating.poll_native(), (None, False))
            self.assertEqual(self.client.get(path).json(), {"generation": gen})
        self.assertFalse(floating._events.listeners)
        self.post("focus/pause", {"version": 1})
        self.assertEqual(self.client.get(path).json(), {"generation": gen + 1})

    def test_async_watch_wakes_all_views_and_releases_disconnected_clients(self):
        events = floating._events
        self.state()

        class Request:
            def __init__(self):
                self.waiting = asyncio.Event()
                self.left = asyncio.Event()

            async def receive(self):
                self.waiting.set()
                await self.left.wait()
                return {"type": "http.disconnect"}

        async def run():
            before = events.generation
            requests = [Request() for _ in range(4)]
            watchers = [
                asyncio.create_task(floating.watch(before, r)) for r in requests
            ]
            await asyncio.gather(*(r.waiting.wait() for r in requests))
            self.assertEqual(len(events.listeners), 4)
            watchers[0].cancel()
            requests[1].left.set()
            with self.assertRaises(asyncio.CancelledError):
                await watchers[0]
            self.assertEqual((await watchers[1])["generation"], before)
            self.assertEqual(len(events.listeners), 2)
            await asyncio.to_thread(floating.settings, {"compact": True})
            self.assertEqual(
                await asyncio.gather(*watchers[2:]), [{"generation": before + 1}] * 2
            )
            self.assertFalse(events.listeners)
            request = Request()
            pending = asyncio.create_task(floating.watch(events.generation, request))
            await request.waiting.wait()
            floating.shutdown()
            self.assertEqual((await pending)["generation"], before + 2)
            self.assertFalse(events.listeners)

        asyncio.run(asyncio.wait_for(run(), timeout=5))
