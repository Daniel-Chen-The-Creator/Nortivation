# Nortivation

**[Install Nortivation for Mac or Windows](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest)** · [Source ZIP](https://github.com/Daniel-Chen-The-Creator/Nortivation/archive/refs/heads/main.zip) · [中文指南](README.zh-CN.md)

A personal, local-first student planner for Canadian campuses. Import a weekly ACORN timetable, see classes Monday through Sunday, and track coursework from Quercus or another Canvas installation.

Nortivation runs on one trusted computer with one student profile and one active term. It includes an English web interface, week and agenda views, a deadline strip, local checklists, a task stopwatch with editable study history, calendar export and optional study planning. No hosted backend, analytics, account or JavaScript build step is required for the core planner.

**v0.17.1 test branch** · Use **Today → Focus timer → Open floating timer** beside History. Start, pause or finish from either window. Closing the window keeps the timer running. The [illustrated guide](docs/floating-timer.md) covers desktop, browser and compact modes. [Linux test package](docs/linux.md) · [Changes](CHANGELOG.md). The release links below point to the latest public build.

## Install the desktop app

Python and the runtime libraries are included. No Terminal, Git or VS Code is required to run the installed app. Choose one file from [Releases](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest).

| Your computer | Installer | Install |
| --- | --- | --- |
| Mac with an Apple M-series chip | [Apple Silicon DMG](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest/download/Nortivation-macOS-Apple-Silicon.dmg) | Open the disk image and drag Nortivation to Applications. |
| Mac with an Intel processor | [Intel DMG](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest/download/Nortivation-macOS-Intel.dmg) | Open the disk image and drag Nortivation to Applications. |
| Windows x64 | [Windows Setup EXE](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest/download/Nortivation-Windows-x64-Setup.exe) | Run Setup for your user account. Open Nortivation from Start. |

On Mac, check **Apple menu → About This Mac** for the chip. These builds have no Apple Developer ID notarization or Windows publisher certificate. Your system may warn or block the app. Check the release and its SHA256SUMS.txt before installing. You can also use the source instructions below.

1. Quit any previous Nortivation server, including the optional Mac login job, before switching versions. The app uses the same local profile as the original launcher. If you used a project-specific `.env`, review it and put only the settings you need in `~/.nortivation/.env` before opening the desktop app. Never distribute that file.
2. Open **Nortivation**. [Your planner](http://127.0.0.1:8765) opens in your default browser on **Today**. Choose **Import** to add your first timetable, or choose **Add task** and enter a title. You can start without an account.
3. Minimize the control window to keep reminders on while the computer is awake. **Open planner** restores the page. **Quit** or closing the control window stops the local service. Closing the browser tab alone keeps it running.
4. To uninstall, quit the app. Remove the Mac app from Applications or uninstall Nortivation in Windows Settings. Your local profile stays on your computer.

## Upgrade and check for updates

If you have v0.10.0, quit it and install the latest version once using the table above. Back up your private profile before manually replacing the app. Desktop versions from v0.11.0 onward check the public GitHub release on startup and every 12 hours. Open **Settings → Desktop updates** to check now. Review the release notes, save your work, pause your timer and select **Install and restart** to approve that version. No update is installed without your confirmation.

Use a writable Applications folder on macOS or the default per-user Windows installation. For read-only, customized or unsupported locations, follow **All releases** to install manually. The source ZIP does not self-update.

Before an in-app upgrade, Nortivation verifies the platform download against the GitHub asset digest and SHA256SUMS.txt. It stops the server, creates a private SQLite snapshot in the profile's `backups` directory, then tests the new app with a disposable profile. If installation or this startup test fails it attempts to restore the previous app. Interruptions such as power loss may require manual recovery. Keep the profile, backups and previous bundle until you have verified your data.

## Using a class card

1. Open **This week** and select a class in **Week** or **Agenda**. The card shows this occurrence's time and original room, matching course notices and up to six open deadlines from that date through the following 14 days. Open the source before acting on a move, cancellation or quiz. Uncertain dates and sections remain in **Course updates → Check**.
2. Open **Add notes or analyze course material**. Write and save notes locally. **Use class notices** adds matched excerpts. **Get syllabus** requests available syllabus text for your matching Canvas course. **Add PDF** reads up to 40 pages of selectable text locally from a file up to 6 MB. Check the suggested week and edit down to the relevant text. You can paste an outline or a weekly reading list.
3. **Preview AI request** shows the outgoing text, class date and week. Check the excerpt and remove personal or restricted material before sending to a connected ChatGPT plan or an optional Codex CLI. You can also copy the request. Verify every quote and date before **Append to notes → Save notes**. AI cannot cancel a class.

## Run from the source ZIP

Use Python 3.11–3.13 and a current browser. Extract the project to a private, stable folder. Double-click `start.cmd` on Windows or `Nortivation.command` on macOS if your copy is executable. If your Mac cannot open the launcher, open Terminal, type `cd ` with a space, drag the extracted folder into Terminal, press Return, then type `sh start.sh`. First launch requires internet access to install Python packages. The browser opens when the local server is ready in an interactive terminal. Use the commands below to start it from the project folder.

| System | Command |
| --- | --- |
| macOS or Linux | `sh start.sh` |
| Windows with Python launcher | `.\start.cmd` |

The first launch creates `.venv` and installs the dependencies. Open [http://127.0.0.1:8765](http://127.0.0.1:8765) on this computer. Keep the server running for reminders. Stop with Ctrl+C. Use this exact address, including the IP and port. Launchers reuse the environment on later runs.

Manual setup on Unix works as follows. On Windows use `.venv\Scripts\python.exe` in place of `.venv/bin/python`.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py
```

## Upgrading to Nortivation

Stop the running server before upgrading. For an existing HTTPS clone of this project on the main branch, run these commands from the project folder.

```sh
git remote set-url origin https://github.com/Daniel-Chen-The-Creator/Nortivation.git
git pull --ff-only
sh start.sh
```

Keep your current folder or use a fresh ZIP in a separate directory. Keep any private `.env` settings on your computer. A new installation uses `~/.nortivation`. When no new database exists, Nortivation opens a previous `~/.northweek/planner.sqlite3` in place. If you configured a different data directory, `NORTIVATION_HOME` takes priority over `NORTHWEEK_HOME`. No databases are combined or moved. Existing Mac Keychain entries continue to work under their previous service name until replaced.

On a Mac with login startup enabled, remove the old job with `python3 mac_background.py remove` before moving folders. After a successful start, stop the foreground process and reinstall the job with `python3 mac_background.py install`. Refresh any open tabs after updating.

## Your first week

Use **Today** for the day's schedule and timer, **This week** to plan a week, and **Tasks** to search and filter your full list. Existing local data survives an update. To update a Git clone, stop the old server, run `git pull --ff-only` and restart the launcher.

- **Import** appears on **Today** until you save a timetable. You can always import from **This week** or **Settings → Timetable & data**. Check the draft's dates and alternating labs before saving.
- In **This week → Your courses**, select an imported course or add a name like “Robotics” with **+**. The pencil renames a custom course or project. **Remove** hides it from this list and keeps the classes, tasks and study history. Add the same name to restore it.
- On **This week**, expand **Add an assignment** for course work. Choose a course or **Personal · no course**, enter a name and review the deadline, effort and priority. Select **No deadline** to keep it undated, then click **Add assignment**.
- **Add task** requires only a title. You can add details later. To schedule a study block, select an empty time in **This week** or choose **+** beside a day in **Agenda**. The study block and deadline can fall on different days.
- On **This week**, find **My tasks** and suggestions beside the calendar, or below it on narrow screens. Choose a **Quercus suggestions** card or enter a goal in **My tasks**. Manual goals and calendar bookings already count as picks. To include another task, select the week first, then choose **+** beside the task in **Tasks**.
- Hover over a card in **My tasks** and click **×** to remove it from this week. Keyboard users can tab to the button. On touchscreens it stays visible. Upcoming auto-generated blocks for that task in this week are cleared. The original task, deadlines, alerts, fixed calendar times, other weeks and study records stay intact. A running timer continues until you pause or finish it.
- **Focus timer** appears only on **Today**, where it stays visible even before you start a session. Its built-in backgrounds change automatically by month in your campus time zone, even offline. Spring runs March–May, summer June–August, autumn September–November and winter December–February. Switching to **This week** hides the timer while it keeps running. Return to **Today** to see the elapsed time.
  - The arrow lists open tasks picked for the current week in your campus time zone. Browsing another week leaves that list unchanged. Use the magnifying glass to search by task or course and press Enter to choose the first result. Choose a task or **General study**, then press play. The clock includes time with the tab closed or the computer asleep. Pause before leaving. **Finish** ends the session. **History** lets you edit or delete saved intervals. Marking a task complete ends its active timer.
- To refresh school data, open **Settings → Quercus / Canvas → Sync now**. If the connection is paused, select **Resume sync**.
- **Settings → Sign in** is optional. One student uses one local database. Signing in verifies an identity on that computer. It does not lock the app, separate users, sync devices or authorize email or model usage.

Select the campus time zone in Settings before importing. The default is Toronto. Class times follow campus wall time. Deadlines represent instants and convert when you change zones.

## Plan a week on the calendar

1. Open **This week** and use the arrows to move between Monday–Sunday weeks. You can also expand **Study plan** below the calendar and select a date under **Starting**. Click the week number or **Set term** to enter semester dates or jump to a saved term. The week containing the first teaching day is week 1. Reading weeks count. Only the active timetable supplies recurring classes. Nortivation remembers earlier term dates when you import a later timetable.
2. Choose work in **My tasks** and open **Study plan**. It starts collapsed when there is no saved plan. Click **Generate plan**. This runs locally without a sign-in. It schedules the open tasks you picked for this week, using deadlines first and priority to break ties. It deducts tracked study time and upcoming fixed blocks. An unscheduled goal without an estimate gets an hour.
3. **Availability** sets a daily study window and separate limits for Monday through Sunday. Defaults are 08:00–22:00 and two hours a day. Set zero hours for a day off. Sessions last up to 60 minutes with a 15-minute gap before the next generated session. The planner skips classes, fixed tasks and past times. If work cannot fit, review the highlighted tasks, change availability or adjust deadlines.
4. Select a block to open its task. Return to **Today** to time work on a current-week task. **Regenerate plan** recalculates upcoming blocks for this week. **Availability → Clear upcoming study blocks** keeps your tasks, fixed times and history. Past weeks show saved plans when available. The app cannot reconstruct weeks you never planned. The arrow on the right folds the card.

Planned time includes fixed and generated blocks. For optional ChatGPT advice about the next seven days, open **AI planner** from **Tasks** or **This week → Study plan**.

## Import a term

1. Export the ACORN weekly timetable to a text-based PDF using your browser's print feature. Use one term per file, with English weekday headings and selectable course text. Uploads are limited to 6 MB and 8 PDF pages. Only open trusted documents.
2. Choose **This week → Import → Choose file**. Review the parsed rows. The parser groups text by weekday and course coordinates. ACORN times from 1 to 7 without AM/PM are interpreted as afternoon or evening. Verify late classes, overlaps, rooms and sections. Scans, other universities' PDFs, exam lists and unusual layouts may need manual entry.
3. Confirm official teaching dates. The suggested dates are broad month boundaries. Enter holidays and reading days using comma-separated dates such as `2027-02-15, 2027-02-16`. Week 1 begins on the Monday containing your first date. Pick weeks 1, 3… or 2, 4… for alternating classes. Skipped days do not renumber weeks.
4. Save and switch weeks to check the result. Use **Settings → Timetable & data → Edit classes** to edit the timetable. Click a weekday header for that day's classes and tasks. **Export .ics** creates a snapshot of class occurrences and open dated tasks. Import snapshots into a separate calendar to avoid duplicates. Export before replacing a term. Personal tasks survive replacement.

For other schools, use **Enter manually** or edit [examples/timetable.csv](examples/timetable.csv). Use UTF-8, the supplied headers, full English weekday names, 24-hour `HH:MM` and repeat values `1` for weekly, `2` for odd weeks, `3` for even weeks. Maximum 250 meetings. A day cannot span midnight.

## Connect coursework

**Mac and Windows, v0.16.1 and later** · Open **Settings → Quercus / Canvas**. No extra scripts, extensions or Python are required.

- **Paused** — Select **Resume sync · 恢复同步** once. Allow Keychain access on a Mac if prompted. Wait for **Last successful sync** to advance. **Pause sync** keeps your tasks. Both choices survive normal updates on this computer.
- **First connection** — Choose **Sign in & sync calendar**. Sign in at your school in the separate Chrome or Edge window. Keep Settings open. On a recognized Quercus calendar page the helper opens Calendar Feed and saves your private link on this computer after verifying the calendar. Click **Cancel** or close Settings to stop setup. The helper times out after 15 minutes.
- **Another browser or a changed school page** — Choose **Use a calendar link**, open the school calendar, copy the private link from **Calendar Feed** and paste it into the password-style field. Select **Connect calendar**. Use only your own direct HTTPS .ics link. Treat it like a password. [U of T calendar guide](https://instructech.utm.utoronto.ca/instructor/quercus/communicate/calendar)
- **School-approved sign-in** — If offered, **Sign in with your school** connects the full API. Existing calendar users can find this under **Manage connection**. A different account cannot silently replace your saved connection. To change calendars intentionally, remove the old one first. Removal clears its synced checklist.
- Nortivation checks while the desktop program runs. When a school rejects access, follow the prompt to renew it. Temporary network failures retry automatically. Keep the app open and check the timestamp, even if an older checklist is visible.

For another Canvas school, copy `.env.example` to `.env`, set `CANVAS_BASE` to the school's HTTPS origin, and restart. For a different LMS, `CALENDAR_FEED` accepts a trusted direct HTTPS iCalendar URL in the local file. No redirect following, session cookies or interactive login are used for feeds. Avoid third-party short URLs. The form takes precedence over the environment feed.

Feed events become dated checklist entries using DTSTART. All-day items use 23:59 campus time. Meetings and exams may also appear. Recurring RRULE events, VTODO, undated work, submission status and items outside the school's feed window are unavailable. Removing an event from the source drops it from the synced checklist on the next successful refresh.

**Full Canvas API** requires a scoped OAuth developer key and the institution's approval of the loopback callback. See [Canvas OAuth](https://developerdocs.instructure.com/services/canvas/oauth2/file.oauth), [developer keys](https://developerdocs.instructure.com/services/canvas/oauth2/file.developer_keys) and [assignments](https://developerdocs.instructure.com/services/canvas/resources/assignments). Availability depends on the school. Never distribute a shared client secret or ask students for personal access tokens.

- Configure the redirect URI `http://127.0.0.1:8765/callback/canvas`.
- Request `url:GET|/api/v1/courses` and `url:GET|/api/v1/courses/:course_id/assignments`.
- Set `CANVAS_CLIENT_ID` and `CANVAS_CLIENT_SECRET` locally. Restart and choose **Settings → Quercus / Canvas → Sign in with your school**.
- API mode takes precedence over a feed. It fetches active student courses and their visible published assignments with pagination and submission information. Marking an item complete in Nortivation only changes the local record. The app never uploads work or edits Canvas. Disconnect removes the cached remote checklist and resumes any configured feed.

### Check a sync

In **Settings → Quercus / Canvas**, check the last successful sync, course count, assignment count and open items. Use **Sync now** after a change. Active courses appear in **Your courses** even if the instructor has not published an assignment.

**This week → Quercus suggestions** lists synced Canvas assignments. With a timetable saved, suggestions are limited to matching courses and term dates. The list shows open work due in the selected week and matching undated work for the week of the last sync. Without a timetable only dated work is suggested. An .ics feed cannot provide assignment status. See **Tasks** for the full list. Deadlines and reminders remain active even if you skip a suggestion. Your picks stay with the week you chose when the same account syncs again.

Open a synced task to see the submission state reported by Canvas. Missing data shows as **Unknown**. Use **Save estimate & priority** to customize local planning, then generate a study plan. Local estimates and check marks survive refreshes while the item remains in the same account. They never submit work to school. Check **Tasks → Done** for completed records.

### Recover a personal Quercus development connection on a Mac

Only the author testing their own account on `https://q.utoronto.ca` should enable this. Everyone else can use a school-approved OAuth connection or the private feed. See [security boundaries](SECURITY.md#quercus-developer-testing).

For an eligible test account already saved in Mac Keychain, first try **Resume sync** in the installed app. It rechecks the same account without enabling new token entry. **Pause sync** removes this permission. Disconnecting removes cached Canvas tasks. An explicitly disabled setting, an expired or revoked credential, a changed school or a temporary session cannot be resumed this way.

For the original developer setup or a source launch, use these steps.

1. Check **Settings → Quercus / Canvas → Running the…**. Only one server can use port 8765. Choose **Quit** in the desktop controller, stop a source server with Control+C, or run `python3 mac_background.py remove` in the old project if you installed its login job. Refreshing a browser tab leaves the server running.
2. For persistent personal testing, put the single non-secret line `NORTIVATION_QUERCUS_DEV=1` in your own `~/.nortivation/.env` on the Mac. Keep the directory private and the file owner-only (mode 600). Leave tokens in Keychain. Review any explicit shell or project setting, including the legacy flag. A source launch with neither flag and the default profile can resume only the existing remembered account. New credentials need the explicitly enabled launch configuration.
3. Reopen the installed app from Applications, confirm the running mode, and check **Last successful sync** advances. Unlock Keychain before **Sync now** if prompted. A temporary session ends at restart. Replace expired or rejected credentials in your original test setup. HTTP 403 needs a permissions check. For 429 or offline errors, wait for the retry. Prior tasks stay available. To opt out, pause the saved connection if enabled, explicitly set the flag to 0 in all launch settings and restart. Disconnecting removes cached Canvas tasks. Adopted course-mail tasks keep their local history.

## Course updates on your calendar

1. Save the timetable for the current term with the correct dates, sections and alternating weeks. With an eligible Canvas API connection, open **Settings → Quercus / Canvas → Sync now**. This also requests a background check of course material. A calendar feed alone cannot supply these notes.
2. In **This week**, open **Course updates** or select a marked class in **Week** or **Agenda**. **Change** suggests a schedule change. **Topic** shows class content. **Prepare** highlights actions such as bringing a lab kit. General announcements appear on their posting date. A dated note without a matching class can appear in the **Notes** row.
3. Open **All** for other weeks or **Check** for uncertain or saved results. Use **Open original on Canvas** to confirm the date and section before skipping a class. To create a local goal, edit the suggested title and add it to the week. The original timetable, generated study blocks and exports stay unchanged by markers. Class emails are a separate opt-in.
4. Use **Hide note** to dismiss a result. In Settings you can restore hidden notes, see unavailable sources or turn off markers while keeping assignment sync. Replacing the timetable or changing the campus zone clears the note cache and hidden list for a fresh match.

Nortivation checks visible [announcements](https://developerdocs.instructure.com/services/canvas/resources/announcements) from the past 28 days on the normal sync cycle. [Module](https://developerdocs.instructure.com/services/canvas/resources/modules) and item titles and [page](https://developerdocs.instructure.com/services/canvas/resources/pages) text refresh about every 15 minutes by default. Rate limits, permissions, sleep and network problems can delay or prevent checks. Saved copies lose their class badges until refreshed. Successful checks replace the corresponding results, including edits and removals. Each course source is limited to 350 documents and 120 notes per scan. Long documents and complex tables may be incomplete.

Local English rules look for dates, weekdays, week numbers and class labels such as LEC, TUT and PRA. Week 1 starts on the Monday containing the first teaching day. Announcement phrases such as “this week” use the post date in campus time. An explicit “No tutorial this week” or “None” in a dated tutorial column can flag a change. A blank cell or missing item never cancels a class. Files, images, external tools and unpublished content are outside this check. Wording and section matching can be wrong. Keep official notifications enabled.

**For administrators** — The normal OAuth connection only requests courses and assignments. After approval, enable the following additional read scopes, put `CANVAS_COURSE_UPDATES=1` in the local `.env`, restart and authorize Canvas again. A prior grant does not gain permissions automatically. Personal developer testing on Quercus includes these checks by default while enabled, subject to account permissions.

- `url:GET|/api/v1/announcements`
- `url:GET|/api/v1/courses/:course_id/modules`
- `url:GET|/api/v1/courses/:course_id/modules/:module_id/items`
- `url:GET|/api/v1/courses/:course_id/pages`

## Outlook course mail

**Quick setup since desktop v0.16.0** uses your school OneDrive. No separate Python, Node, scripts or Microsoft app registration are required. If you already have a working flow, keep it.

1. Open **Settings → Outlook · Course mail → Quick setup · 快速设置**. Choose or create an unshared folder inside your synced school OneDrive. Keep the files available offline.
2. Choose which new Inbox messages to save and select **Continue to Microsoft**. With a recognized OneDrive folder you can skip typing a path. Local checks begin here and include existing `.eml` files. Existing folder filters and pause settings stay in place.
3. Sign in with your school account in the separate Edge or Chrome window. On a recognized Power Automate import page the assistant attaches your setup file. If prompted, connect Office 365 Outlook and OneDrive for Business with the same school account. Keep **Create as new**, click **Import** once and verify the flow is on.

The flow saves full copies of new mail that Outlook marks as having no attachments. Choosing all senders includes personal mail. Your school must allow the flow, both connectors and local storage. Check **Notifications → Review** for suggestions. The app checks the folder about every 20 seconds while running and awake. To stop cloud copies, switch off the flow in Power Automate.

For manual setup, expand **Other options** in the OneDrive section. **Set up Power Automate** includes the bilingual configuration tool and both ZIP formats. **Choose OneDrive folder** lets you monitor a folder without opening Microsoft. See the [setup and troubleshooting guide](docs/outlook.md#onedrive-folder-sync) or [standalone downloads](integrations/power-automate/README.md).

For a single notice, choose **Paste a course email** for local review without a Microsoft registration, a school connection or AI. Enter the course, section and original sent time. Paste only the new text. Choose **Find items** and check each suggestion. A dated task can be reviewed before a timetable is available.

For a configured desktop client, choose **Connect Outlook → Continue with Microsoft**. Read the permission screen first. Delegated `Mail.Read` covers your mailbox. Nortivation applies filters locally. In **Manage sources**, confirm exact sender addresses, courses, optional sections and the last 1, 7 or 30 days of Inbox items. The default is seven days. Optionally add separate **Opportunities** senders and keywords. School consent policies apply. See the [publisher setup and connection guide](docs/outlook.md).

- Check the last successful sync in Settings. Direct Inbox sync runs about every five minutes while open and awake. **Pause** persists across restarts. **Resume** catches up. The optional morning brief appears in Notifications once per account during the campus morning window after a successful check.
- Open a dated class badge or use **Notifications → Review** to compare short evidence and any conflicting dates. The original timetable stays intact. **Open in Outlook** uses a validated Microsoft link when available.
- In **This week → Study suggestions**, choose **Add to this week**. The task appears in **My tasks** for the selected week. Picks for the current campus week are available in **Today → Focus timer**. The × in **My tasks** removes that week's selection and preserves the task, deadline and timer history. For conflicting Quercus deadlines, choose the source explicitly.
- **Privacy & access** lets you clear saved details, disconnect or opt in to a one-item ChatGPT summary with a masked preview and separate confirmation. No automatic forwarding or mailbox changes. Keep your profile and backups private. See [Outlook data handling](SECURITY.md#outlook-course-mail).

Use the desktop or source app on the computer running the planner. Its loopback address is local to that computer. A narrow browser view does not give a phone access to the service.

## How alerts work

The first successful sync establishes a baseline. After that, newly visible items and changed deadlines generate alerts. Every open dated item also triggers a reminder inside the final 72 hours, including on first import or recovery if still due. Each task, alert type and due timestamp is deduplicated locally. Check **Tasks → Today** for work due today. Earlier deadlines remain in Open until completed or removed by the source.

Nortivation polls every 60 seconds by default after a sync completes. Set `SYNC_SECONDS` higher to match school policy. Failed syncs retain the previous data and back off. The page refreshes every 15 seconds. A local polling app cannot guarantee delivery at the exact publication instant. Feeds may be cached. Keep native school notifications enabled for urgent updates. Check LMS deadlines directly.

- The bell stores the latest 150 alerts. Desktop notifications require permission and an open page. A supported browser may group or delay them.
- Optional email through Apple Mail or Gmail works while the server is awake even with the tab closed. Pending mail is batched and retried for up to a day while still relevant. An interrupted delivery can cause a duplicate. Reconnecting email starts a fresh queue.
- Sleep, shutdown, network failure and expired grants can delay alerts. The scheduler checks for still-upcoming deadlines on restart. It cannot recover all missed publications.
- Optional macOS login startup is available after a successful interactive run. Put the project in a stable path such as `~/Projects/Nortivation`. Stop the foreground server, then run `python3 mac_background.py install`. Remove with `python3 mac_background.py remove` before moving the folder, changing setup or returning to foreground use. This creates a per-user LaunchAgent. It does not wake the Mac. Run only one instance.

## Turn on reminders

Open **Settings → Study reminders**. Choose desktop alerts, email or both. These are independent of signing in. No Google setup is needed for the first two options.

- **Enable alerts** and allow browser notifications. Keep the tab open to receive them. You can always check the bell.
- **Use Apple Mail** on a Mac. If needed, first open **Mail → Add Account** and sign in there, including with Gmail. Allow macOS to control Mail, select your own address, then choose **Enable email reminders**. The app lists primary addresses of enabled Mail accounts. It sends to the selected address through Mail and never reads your inbox. No email password is entered into Nortivation.
- **Connect Gmail** uses the Gmail API instead. See [Google setup](#google-setup) for a new installation.

Use **Send test email** to request a single generic message. Check Inbox, Sent and the Mail outbox. A successful handoff does not guarantee delivery. Keep the Mac awake and the server running. If a Mac permission was denied, check **System Settings → Privacy & Security → Automation** for the app launching Nortivation. A background launcher can have different permissions. [Apple account setup](https://support.apple.com/en-ca/guide/mail/mail35803/mac) · [Automation permissions](https://support.apple.com/en-ca/guide/mac-help/mchl07817563/mac)

Only one email method is active. Disconnect it before switching. New alerts start after you enable email. This setting never resends your entire task history.

## Optional sign-in

Open **Settings → Sign in** to choose an account.

- **Continue with ChatGPT** offers plan access through the [official open-source flow](https://developers.openai.com/siwc/token-sharing-open-source). Use **Sign in only** for identity without AI access. Both use a loopback callback. Your installation ID and account registration stay on the device.

- **Google sign-in** verifies your email only. On a configured device, **Continue with Google** opens Google directly. See [Google setup](#google-setup) for first use.
- **Settings → My account → Sign out** clears the local identity, stops background AI and removes the local plan tokens. Check connected apps in ChatGPT if remote revocation fails. Gmail, Canvas, the local Codex CLI and their grants are independent. See [SECURITY.md](SECURITY.md) for storage and removal. Share only the public download link. Never distribute your configured folder or personal data directory.

## Google setup

Skip this section for desktop alerts or Apple Mail. Nortivation ships without Google credentials. If your computer already has a client, use **Continue with Google** for identity or **Connect Gmail** for email.

1. For personal use, open [Google Cloud](https://console.cloud.google.com/auth/clients), select your project, set up its audience and add your email as a test user if needed. For API email alerts, [enable Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com) in the same project.
2. Choose **Create client → Desktop app**, name it Nortivation and download the client JSON. Keep it outside the repository. Desktop clients use a loopback redirect and require no manual redirect entries.
3. Choose **Settings → Sign in → Google sign-in** or **Settings → Study reminders → Set up Gmail** (on Mac, **Google setup**). Select or drop the file once. Authorization opens for your chosen action. The app requests Gmail send access only for Gmail reminders. A testing grant may expire or an administrator may restrict it.
4. To change the imported file, disconnect Gmail and use **Settings → Google settings → Forget imported Google file**. Revoke existing permissions separately in your Google account.

Previously configured web clients and local `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` in `.env` still work. Web clients need `http://127.0.0.1:8765/callback/google` for login and `http://127.0.0.1:8765/callback/gmail` for email. Restart after editing environment settings. Do not distribute private credentials.

[Desktop OAuth](https://developers.google.com/identity/protocols/oauth2/native-app) · [Gmail sending](https://developers.google.com/workspace/gmail/api/guides/sending)

## Study plan with your ChatGPT account

Open **AI planner** from **Tasks** or **This week → Study plan**. Start with a weekly task or explore the study tools. The original calendar, weekly task picks, focus timer and local plan generator work without an account.

1. Choose **Connect ChatGPT → Continue with ChatGPT** to request plan access. Complete the permission screen on OpenAI. Account, plan, rollout and workspace restrictions apply. The app uses your eligible allowance or permitted credits. It has no access to your ChatGPT conversations. Use **Manage usage** to check limits.
2. For **Ask about my week**, inspect the week checkbox and the preview. This mode can include up to 20 task names, due dates and busy times. The last three exchanges stay in this tab and are included in follow-ups. **Clear chat** removes that context. Including saved study preferences is optional.
3. **Notes & flashcards**, **Practice quiz** and **Mistake review** accept pasted text or an excerpt from a text PDF. Read the preview before sending. Check the answers, save a set on your device and mark cards as learned. Reopen or delete it from **Saved decks**.
4. **Syllabus** shows draft assessments with evidence. Verify every weight and date. Review and save each task individually, then **Review last syllabus** to continue in this tab. An inferred date starts at 11:59 pm until edited. **Other timetable** opens the normal timetable editor for review. Neither tool saves an AI draft automatically.
5. The separate seven-day schedule prompt uses time blocks and numbered deadlines. Titles are mapped locally. You can copy the prompt or use an eligible plan. If you already use the [Codex CLI](https://developers.openai.com/codex/cli/), sign in with your own account and restart Nortivation where it can find the CLI for the optional manual fallback.

### Study tools that work offline

The next-task suggestion considers this week's choices, deadlines, priority, optional assessment weight, study time and grade targets. Set an estimate to override the usual duration. In **Exam plan**, preview a 7, 14 or 30 day sequence before adding it. Past stages are skipped. Repeating the same selection keeps existing tasks.

**Edit grades** models results for the saved term. Enter your weighted mark so far, percent graded, expected average on the rest, target and credits. The forecast uses an illustrative [U of T undergraduate scale](https://engineering.calendar.utoronto.ca/sites/default/files/PDFs/Engineering-2026-2027.pdf#page=139) with credit weighting. Check your own faculty rules, required exam minimums and rounding. Grades remain local.

### Autopilot is optional

Each switch starts off. Keep the device awake and Nortivation running.

- **Review Quercus updates with ChatGPT** requires plan access, Canvas course updates and a matching timetable. It sends cleaned excerpts and dates from eligible updates for the coming 14 days and recent announcements. The first check may include existing matches. Set 1–8 automatic requests per campus day, initially 3, with at most 8 excerpts each. Only enable it for material you may share. Manual requests are separate. Verify suggestions and cited text before acting. They cannot select a weekly task, submit work, or cancel a meeting.
- **Use estimated effort** uses focus history or task type when generating a plan. **Adjust study blocks automatically** updates future generated blocks in an existing current-week plan, preserving manual bookings and elapsed blocks. Active timers defer adjustment.
- Morning, evening and Sunday reports appear locally once per window (07:00–13:00, 19:00–midnight, Sunday 17:00–midnight campus time). Email requires a separate checkbox and an existing mail connection. No AI request is made for these reports.

## Storage and development

Read [SECURITY.md](SECURITY.md) before distributing changes. This repository is suitable for a local installation, not an internet-facing multi-user service. GitHub Pages cannot run its Python backend.

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
```

The public planner supports OAuth and feeds. [Canvas requires OAuth for multi-user API clients](https://developerdocs.instructure.com/services/canvas/oauth2/file.oauth). Never solicit personal tokens from students. A separate developer-only test path is off by default and restricted to the developer’s own account on the official Quercus host. See [developer testing boundaries](SECURITY.md#quercus-developer-testing).

Tests use a synthetic PDF, a temporary database and mock integrations. No live accounts are required. Keep test fixtures anonymous. See [CONTRIBUTING.md](CONTRIBUTING.md).

| Path | Responsibility |
| --- | --- |
| `run.py` and `nortivation/app.py` | Loopback HTTP service, validation, OAuth callbacks and worker |
| `nortivation/timetable.py` | ACORN text coordinates, CSV, recurrence and .ics export |
| `nortivation/store.py` | SQLite transactions, sync reconciliation and notification queue |
| `nortivation/updates.py` | Course material sync and local timetable matching |
| `nortivation/connections.py` | Canvas, Gmail and iCalendar adapters |
| `nortivation/startup.py` and `retry.py` | Launch-specific settings and server retry deadlines |
| `nortivation/outlook.py` and `mail_*.py` | Local review, MSAL, protected storage, Graph delta, extraction and opt-in summaries |
| `nortivation/tasks.py` | Transactional task edits and weekly choices |
| `nortivation/planner.py` | Local scheduling, numbered prompts and optional Codex invocation |
| `nortivation/web/` | Browser interface, icons, vector illustration and self-hosted font |

MIT for original code. Inter is included under the [SIL Open Font License](nortivation/web/Inter-LICENSE.txt). Nortivation is an independent project without university or vendor affiliation.

## Build and verify the installers

Use Python 3.12 with Tk in a clean virtual environment on each target architecture. Windows also needs Inno Setup 6. macOS uses the system disk image and signing tools.

On an **Intel Mac** building from source, install the Xcode Command Line Tools, Rust and Homebrew OpenSSL 3. Run the following step in the build environment to keep the extension independent of Python’s own OpenSSL library. End users of the DMG can skip this step.

```sh
OPENSSL_DIR="$(brew --prefix openssl@3)" OPENSSL_STATIC=1 python -m pip install --no-cache-dir --no-binary cryptography cryptography
```

For a configured Outlook build, set the [public application settings](docs/outlook.md#select-the-registration-for-a-build-or-one-computer) in the build environment. The default build offers local paste and a setup guide. Run these commands from the project root on a disposable machine.

```sh
python -m pip install -r desktop/requirements.txt
python desktop/build.py
python desktop/check.py
```

The build writes to `dist/` and `release/`. Run the installer test only on a disposable machine or CI runner. It actually installs and uninstalls the Windows package. On Mac it mounts the DMG, copies the app, ejects the image and checks the copy. It uses a temporary test profile and synthetic PDF. On Linux these commands only test the frozen local server.

For a release, update the version in `desktop/launcher.py`, `nortivation/releases.py` and `.github/workflows/desktop.yml` together. Use **Actions → Desktop installers → Run workflow** on main. Publishing is off by default. A release requires an explicit publish selection and three passing native builds.
