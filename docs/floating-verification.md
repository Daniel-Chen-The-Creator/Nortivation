# v0.17.1 · Engineering and verification notes

This branch stacks on [v0.17.0](https://github.com/Daniel-Chen-The-Creator/Nortivation/pull/20). [PR #21](https://github.com/Daniel-Chen-The-Creator/Nortivation/pull/21) records platform jobs and their exact commits. Both changes remain separate from public Releases.

## Baseline and data path

The baseline inspected was v0.16.1 on main, followed by the Today changes at `5db53c7`. The v0.17.1 branch started from that commit with no pending tracked edits. The browser client uses local HTML, CSS and JavaScript modules. Both `run.py` and the PyInstaller desktop controller serve the FastAPI application through Uvicorn on loopback. The desktop controller runs Tk on the main thread and the HTTP server on a worker thread. There is no second embedded browser stack. Windows uses Inno Setup, macOS uses platform-specific DMG builds and Linux has a separate test-only [AppImage job](linux.md).

The planner keeps one local SQLite snapshot in `planner.sqlite3`. The old `focus.active`, `focus.history`, version and interval IDs remain authoritative. An optional `floating` object holds preferences, selection, pause/update timestamps and completion identity. Existing profiles need no destructive conversion. Missing metadata uses defaults. Position is stored separately in `focus-position.json`. Two fixed sizes are restored by the persisted compact setting.

1. `app.apply_focus` validates commands under the existing single-writer SQLite transaction. Start generates a new session ID. Pause and Finish append at most one positive-duration interval for a running segment. Resume preserves the same ID. Reset never deletes history. A stale version produces a conflict followed by a refresh.
2. `floating.py` projects session, task, course, status, start of the current segment, sum of saved segments in that session, pause time, update time and preferences. Opening the timer changes no focus version. A completed timer displays zero while saved totals remain. The API emits no account credentials.
3. A committed generation wakes local desktop watchers. The GUI checks an in-memory flag on the controller's existing event loop. Pending HTTP watches wait on an event with a timeout, without reading SQLite per tick. The browser updates each pair of displays from one repaint loop and uses an origin-scoped lock when available. Other tabs receive only invalidation or focus signals. Closing a view releases listeners and its lock. Multiple independent profiles, browsers or origins cannot share a browser window lock. The database still rejects stale commands.
4. The running interval uses a persisted wall timestamp. The server compares changes against a monotonic sample including suspend where the OS supports it. A two-second divergence rebases the live segment. Repaints interpolate elapsed time. Tabs refresh on visibility and on clock discrepancies. Sleep still counts as before. Changing the system clock while the server is stopped cannot be distinguished from real elapsed time across restart. Negative live durations are clamped. Correct unexpected intervals in History.
5. Existing task totals, planner estimates and daily/weekly insights use the same intervals. History groups saved intervals by course. New entries retain their course label. Older entries resolve through their task if available. A removed task with no recorded course appears under Other tasks. The timer adds no cloud storage, AI calls, external fonts, telemetry or permissive desktop command bridge.

## Reproducible checks

Use a clean checkout with desktop requirements, a local Chromium/Chrome executable and no other planner on port 8765. Tests use disposable profiles and synthetic data. Run the browser checks separately so only one server owns the port.

```sh
python -m unittest discover -s tests -v
python -m checks.browser
python -m checks.quick_setup
python -m checks.quercus_resume
python -m checks.school_settings
python -m checks.floating_browser --background 125 --screenshots /tmp/nortivation-views
python -m checks.native_floating
```

The last two checks require a display. Use a disposable graphical session on Linux. Bare Xvfb skips the window-manager assertions. Pair Xvfb with a window manager like Openbox for stacking and minimization. `desktop/check.py` runs the installed application with a private profile and without Python on PATH. The installer jobs verify that a mapped Tk window in both modes keeps the same session ID and that closing it preserves the timer. A failed or skipped job is never evidence of a working package.

| Acceptance area | Observed evidence |
| --- | --- |
| 1–3, 5–11, 16–19 | Headed Chromium opened an independent PiP document. The selection, clicks in both windows, same-origin duplicates, second tab, compact/expand, return, close, reload, auto-open, unavailable and denied APIs were exercised. Full content was 280×155. Chromium clamped 220×92 to 240×92. |
| 4, 8–10, 19 | On Linux X11/Openbox, an independent Mousepad process took focus with the controller minimized. The native timer remained above it in the stacking order. Real pointer input dragged, compacted, paused, resumed, closed and reopened the window. The screenshot uses seeded example time and sample notes. |
| 12, 14–15 | Restarted the server and a packaged AppImage against temporary databases. Clicked the real Tk controls with the planner open, then with its tab closed. Simultaneous Finish created one interval. Concurrent browser/native writes, history edits, reset and rollback have dedicated tests. |
| 13, 20 | 125 seconds in a background tab produced a 125-second change on the visible PiP clock. Eight hours of sleep, large clock jumps and monitor removal were simulated. No physical suspend, unplug, or overnight endurance run was performed. |
| 21–26 | Unit and browser suites exercise calendar, tasks, planning, Quercus, Outlook, Power Automate, History and Settings offline. School and Microsoft identities, external mail delivery and live model calls are outside fixture coverage. |
| 27 | [Desktop installers](../.github/workflows/desktop.yml) and [Linux AppImage](../.github/workflows/linux.yml) run on the pull request. Use the latest matching successful job artifacts. These are unsigned test builds. No release or updater rollout runs on a PR. |

## Platform boundaries

macOS uses Quartz display coordinates with conservative allowances for the menu bar and bottom Dock. Custom Dock positions, full-screen Spaces and multi-display behavior need hands-on checks. Aqua can clear the topmost bit on mapping a borderless window. The controller reapplies the preference when mapped. Windows uses monitor work areas. Secure desktops, high DPI changes and exclusive full screen need separate checks. Linux uses the X11 virtual desktop. Wayland, nonrectangular display layouts, workspaces and compositor policies may limit positioning or pinning. PiP placement and window chrome always belong to the browser. Safari and Firefox were not validated as system-level PiP hosts.

## Third-party notices

The [research report](floating-research.md) identifies the five leads, alternatives, code locations and license gaps. No code or artwork was copied from those timer projects. The native renderer reuses bundled Pillow, Python/Tk and the app mark. `desktop/build.py` collects the project, Inter and Python licenses and packaged wheel notices in `ThirdPartyNotices.txt`. The Linux runtime carries [additional notices](../desktop/appimage-notices.txt). No Electron or Tauri dependency was added.
