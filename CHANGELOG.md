# Changelog

## v0.17.1 · Floating Focus Timer · unreleased

- Open an independent timer from **Today**. The desktop app uses its existing Tk runtime. Browser sessions request Document Picture-in-Picture, with an explicit in-tab fallback when unavailable or denied.
- Keep one session across windows and restarts. Closing a window preserves progress. Pause saves one interval. Reset asks for confirmation and leaves saved history alone.
- Choose compact mode, optional auto-open, task and course labels, and desktop pinning and positioning in Settings. Review saved time by course in History.
- Reconcile active elapsed time against a monotonic clock, cache saved totals and reject stale or duplicate actions. Correct a startup race where a paused Quercus connection could briefly appear to be syncing.
- Add packaged timer checks, real Chromium PiP tests and a test-only Linux x86-64 AppImage workflow.

See the [guide and screenshots](docs/floating-timer.md), [verification notes](docs/floating-verification.md), [source and license review](docs/floating-research.md) and [Linux instructions](docs/linux.md).

## v0.17.0 · Today and seasonal backgrounds · unreleased

- Start on Today with the day's schedule, course changes, weekly tasks and a Focus timer. This week keeps the timetable and task picks together. Switching views leaves active study sessions running.
- Use the four bundled illustrations for spring, summer, autumn and winter. Seasonal selection uses campus time and works offline.
- Keep advanced options in Tasks and Settings. Create a task from just a title.

For earlier published versions, see [GitHub Releases](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases).
