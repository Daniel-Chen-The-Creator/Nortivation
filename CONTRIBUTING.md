# Contributing

Start with a local environment and the test command in README. Run `ruff check .` and `ruff format .` for Python and use Prettier for web assets if available. Open a focused pull request explaining the student workflow and any data sent off-device.

For new campus formats, add an anonymized, synthetic fixture and cover time parsing, weekends, alternating labs and malformed input. Keep the review step. New LMS adapters should fetch read-only data, use school-approved authorization, preserve the last good snapshot on partial failure and avoid logging credentials.

Before submitting, try these workflows with a throwaway `NORTIVATION_HOME` and no connected accounts.

1. Check that a new planner has no tasks or classes. Switch between week and agenda. Check Monday through Sunday at desktop and mobile widths.
2. Import the example CSV, verify the alternate Saturday lab and skip a date. Refresh the page and export a calendar.
3. Add a task due tomorrow, reload and check for one reminder. Time it, reload, pause and resume. Check the history, then complete, reopen and edit the task.
4. Check the study prompt for numbered tasks only. Exercise error handling with an invalid PDF.
5. Review staged files for credentials, private links, personal schedules, screenshots and databases. Use synthetic data in issues and tests.

## Reproduce the Outlook and Quercus checks

Use a clean source checkout without a private `.env` and a disposable OS profile. Keep personal credentials, feeds and API settings out of the environment. Install `requirements-dev.txt`, Ruff and Playwright into an isolated virtual environment. Use a local Chromium installation or run `python -m playwright install chromium` before going offline. The optional `CHROMIUM` variable accepts its executable path.

On macOS or Linux, run the following in a shell with the environment activated. The test directory is separate from your usual profile. On Windows use an isolated CI worker for installer checks. A Windows installer test can uninstall an existing copy.

```sh
test_home="$(mktemp -d)"
export HOME="$test_home"
export NORTIVATION_HOME="$test_home/profile"
python -m unittest discover -s tests -v
ruff check .
ruff format --check .
for module in nortivation/web/*.js
do
  node --input-type=module --check < "$module" || exit 1
done
python checks/browser.py
```

The browser check requires a free local port 8765. Quit any earlier copy normally. The check creates disposable planners, blocks nonlocal browser requests and uses synthetic fixtures for MSAL, Graph, account storage and ChatGPT. It exercises a real local server at 1280 and 390 pixels, including a restart. Set `BROWSER_SHOTS` to an empty temporary directory only for this synthetic run. Keep screenshots and profiles out of the repository. Narrow viewport checks do not validate an iOS or Android app.

The folder scenario replaces only the native chooser with a temporary directory. It runs the real local importer without a Microsoft app ID, checks that duplicates require a single review and verifies pause, resume, exact sender filtering, folder replacement and disconnect. Never point a test at a personal OneDrive or use real messages.

For the guided upload, use the [Playwright Python](https://github.com/microsoft/playwright-python) version pinned in `desktop/requirements.txt`. The packaged application bundles the driver and its runtime. End users only need their installed Edge or Chrome and a synced folder. Source launches without the optional driver offer manual upload. In the same isolated development shell, set `CHROMIUM` to an installed Chromium or Chrome executable before running the checks below.

```sh
driver="$(python -c 'from nortivation.flow_assist import installed_driver; print(installed_driver())')"
"$driver/node" checks/flow_portal.cjs "$driver/package" "$CHROMIUM"
python -m checks.quick_setup
```

These checks use a local test portal with browser requests intercepted offline. They cover the process handoff, an untouched sign-in page, ambiguous and changed controls, one file attachment, cancellation, manual fallback and local delivery. They never create a flow or use a school account. Neither test adapter is packaged. Actual tenant permissions, connector setup and import require verification by the account holder.

For native installers use [the desktop guide](README.md#build-and-verify-the-installers) and an isolated runner for each target. The build accepts only explicit public [Outlook build settings](docs/outlook.md#select-the-registration-for-a-build-or-one-computer). The smoke check starts the installed app with a preselected temporary folder and no Python on its search path. It verifies imports, restart, deduplication and disconnect without initiating sign-in. Keep publication and updater commands out of verification runs.
