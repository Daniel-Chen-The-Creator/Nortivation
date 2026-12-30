# Outlook course mail

## Data flow

```text
Microsoft sign-in → Inbox metadata → filtered matching mail ──┐
OneDrive folder → local .eml → optional sender filters ──────┼→ local extraction
Paste a course email ────────────────────────────────────────┘         ↓
                                                   class and assignment matching
                                                                      ↓
                            private SQLite records → Review → explicit week pick
                                     ↓                 ↓              ↓
                            read-only class badges   evidence   tasks and focus
```

Canvas and calendar feeds keep their own connection, snapshot and schedule. Nortivation never writes to Outlook. The UI can open a validated original link only after a local detail request. The normal planner snapshot excludes email evidence, Graph addresses, cursors and authentication material. Only adopted tasks enter the task collection. The application never infers a cancellation from an absent message.

## OneDrive folder sync

The desktop app can watch a folder without a Python installation, a helper script, an application ID or a Graph grant to Nortivation. Your school controls access to [Power Automate](https://make.powerautomate.com/), the [Office 365 Outlook connector](https://learn.microsoft.com/en-us/connectors/office365/) and [OneDrive for Business](https://learn.microsoft.com/en-us/connectors/onedriveforbusiness/). Use this route only for permitted messages on an approved computer.

### Quick setup

1. Open **Settings → Outlook · Course mail → Quick setup · 快速设置** in desktop v0.16.0. Choose or create an unshared subfolder in a school OneDrive synced to this computer. Keep its files available offline. A single recognized work or school drive is the starting location for the picker. You still choose the folder. If the drive is unknown, enter its path from the top of OneDrive, such as `/Courses/Mail`. Never enter your computer's full path.
2. Pick a mail scope. Specific senders takes up to 40 complete addresses. All senders includes private mail. Select **Continue to Microsoft**. This starts local checks for existing and future `.eml` files and opens a separate Edge or Chrome window. Existing connections keep their folder, filters, pause setting and suggestions. If you have a working cloud flow, skip importing again.
3. Sign in yourself and complete any school verification in that window. The helper looks for the supported **Upload** control on Microsoft's Power Automate package import page. It attaches the configured ZIP once. On a different landing page, go to **My flows → Import → Import Package (Legacy)**. If prompted, bind Office 365 Outlook and OneDrive for Business to the same school account and select **Save** for each. Verify **Create as new**, click **Import** and check that the flow is on.
4. Look for a successful run in Power Automate when eligible mail arrives. The helper reports file handoff and the local file count separately. Only Microsoft can confirm the import. Look under **Notifications → Review** for suggestions. If you close the setup dialog, the assistant window closes too. Its maximum lifetime is 15 minutes. Local checks continue until paused or disconnected.

For an unsupported browser or changed portal, select **Switch to manual upload** while waiting, then save the prepared ZIP and use the manual route below. The helper makes no attempt to override school restrictions. Microsoft [documents the required Environment Maker role and third-party cookie requirements](https://learn.microsoft.com/en-us/power-automate/export-import-flow-non-solution). If the environment blocks Legacy flows, ask IT about the approved route or use **Paste a course email** where permitted.

### Import the flow

For manual setup, go to **Settings → Outlook · Course mail → Other options → Set up Power Automate**. In v0.15.0 the tool is directly on the card. Switch between **English** and **中文** at any time. Create a private folder in your school OneDrive, enter its cloud path and try your own school address first. Click **Download flow ZIP**. The custom ZIP contains your filter and cloud path. Keep it private. **Save offline tool (.html)** gives you a clean bilingual form in the selected language.

In Power Automate upload the custom ZIP without extracting it under **My flows → Import → Import Package (Legacy)**. Select **Create as new** and bind Office 365 Outlook and OneDrive for Business to the same school account. For schools that require Solutions, expand **Original templates · Legacy & Solutions** and use the Solutions ZIP in a suitable Dataverse environment. Enter the required folder path. Check the trigger and switch the flow on if needed, then [connect the folder](#connect-once-on-this-computer). Import one flow only. Existing OneDrive connections keep working after a desktop update.

See [import instructions and standalone downloads](../integrations/power-automate/README.md) if you have an earlier desktop version or need to check school permissions.

The two general ZIPs have no sender filter. They save full copies of new Inbox messages that Outlook reports as having no attachments. A local Nortivation sender filter acts after these files have been saved. Limit senders in the cloud flow if you need to limit what gets copied. Turn the flow off in Power Automate to stop the copies.

### Save selected new mail automatically

Use these steps if you prefer to build the flow yourself. Skip them if you imported a template.

1. Create a private **Nortivation-Inbox** folder in your school OneDrive. Sync it to this computer. In Finder or File Explorer, mark it **Always keep on this device**. Keep unrelated and sensitive files out of this folder.
2. In Power Automate, sign in to the school account and create an **Automated cloud flow**. Select **Office 365 Outlook → When a new email arrives (V3)**. Set **Folder** to Inbox or the actual destination used by your mail rules. In **From**, select exact instructor addresses separated by semicolons. For an initial test, restrict it to your own address and a harmless test message.
3. **Export email** creates a full copy, including recipients and attachments. To skip messages with attachments, add a **Condition** and continue only when **Has Attachments** is false. The trigger’s **Include Attachments** switch alone cannot strip attachments from a later export.
4. In that branch, add **Office 365 Outlook → Export email (V2)**. Use the trigger’s **Message Id** value. *Internet Message Id* is a different field.
5. Add **OneDrive for Business → Create file**. Choose **/Nortivation-Inbox**. In the expression editor for **File Name** use `concat(guid(), '.eml')`. For **File Content**, select the binary **Body** output from **Export email (V2)**. The trigger’s Body contains only the message text or HTML.
6. Save and test. Look for a successful run in the flow history and an actual `.eml` file on this computer. Update the sender filter after testing. There is no external forwarding address. This flow processes new arrivals only. If permitted, download previous messages from Outlook as `.eml` and place them in the same folder.

### Connect once on this computer

If you used Quick setup, the folder is already connected. Otherwise open **Settings → Outlook · Course mail → Other options → Choose OneDrive folder**. In the system picker select **Nortivation-Inbox**. Check the folder name and click **Start folder sync**. The picker does not read messages until you confirm. You can use any private local folder for a manual test. Try a fictional message with subject `[ABC123] Assignment 1` and body `Assignment 1 is due tomorrow at 5 pm Toronto time.`

With no source rules the importer treats every eligible file as a potential course notice and looks for a single course code in the subject. If you add sources, only messages matching one exact address and compatible subject hints qualify. Add a separate opportunity source for jobs and scholarships. A sender address in a file is unverified. Check each result in **Notifications → Review** against the original before confirming. No task, class change or deadline is applied by the folder watcher.

Checks start at confirmation and restart, then run about every 20 seconds while the desktop program is open and awake. New or changing files can take another check. Delivery time also depends on Power Automate and OneDrive. **Check now** requests a check on this computer only. **Pause folder** survives a restart. **Resume folder** catches up on files still present.

### Troubleshoot folder imports

| What you see | What to check |
| --- | --- |
| Waiting for files | Check the exact Outlook folder and From filter, flow run history, Create file destination and OneDrive sync. Only top-level .eml files are eligible. |
| Unavailable files or missing folder | Check local access and offline availability. The app retries. If you moved or replaced the directory use **Manage folder → Change folder** and confirm again. |
| Filtered out or unsupported | Check the full sender and optional section. Conflicting or ambiguous headers, protected mail, malformed exports and .msg files may be skipped. Renaming .msg to .eml cannot convert it. |
| No suggestions | The parser looks for course changes, deadlines and supported opportunities. Check the original wording, date and course code. Paste just the notice to review a different interpretation. |
| Too large or too many | Keep each export at or below 8 MB and the body at or below 48,000 characters. Keep up to 2,000 .eml files and 10,000 total entries. Archive older files outside this folder according to policy. |

The app never writes to the folder. It saves the local directory identity, optional rules, content fingerprints, extracted fields and short evidence in the planner. Duplicate exports are skipped. Counts describe the current files, not the number of tasks. Removing an export does not retract an existing suggestion. Changing the folder or its rules replaces previous folder evidence and scans again. **Manage folder → Disconnect folder** removes folder settings, fingerprints and related evidence while keeping chosen tasks and timer history. Stop the cloud flow separately in Power Automate and manage stored exports under your school’s retention policy.

## Try a notice without an account

Open **Settings → Outlook · Course mail → Paste a course email**. Choose a course or source. Enter the original sent time in campus time and paste only the new text. Choose **Find items**. Every pasted item requires review, even when the text contains a familiar name, address or link. Signatures and quoted replies may be hard to separate. Leave them out.

For a reproducible test, use a disposable profile with the campus time zone set to America/Toronto. Save a term covering January 2027, with ABC123 TUT0101 on Thursdays in SS 101 and TUT0201 on Fridays. Choose January 11, 2027 at 09:00 as the sent time and use this fictional notice.

> ABC123 TUT0101 on Jan 14 moves to BA 1200. Problem Set 2 is now due Jan 15 at 5 pm Toronto time.

1. In **Review**, inspect the room and select **Confirm**. Check the single Thursday class on January 14. Its original room remains SS 101. Friday's second tutorial has no change.
2. Confirm the problem set with a local deadline of January 15 at 17:00. Open **This week** and go to the week beginning January 11. Find **Study suggestions** beside the calendar, or below it on narrow screens. Choose **Add to this week** and check **My tasks**.
3. **Today → Focus timer** lists open tasks picked for the current campus week. If January 11 belongs to a different week, first return to the current week in **This week**, then find the problem set in **Tasks** and use **+** to pick it for this week too. Its deadline stays January 15.
4. Return to **Today** and check both the timer dropdown and search. Time the task and finish. Under **This week → My tasks**, use **×** to remove only the current week's pick. Reopen the planner and verify the task and timer history remain.
5. Try a notice with no sent time or with an ambiguous section. Use **Notifications → Review** to edit, ignore or undo. Pasting works without Microsoft, a course feed or an AI account. A class marker requires a matching saved occurrence. A dated task can be reviewed without a timetable.

## Register a desktop public client once

These steps are for a publisher or developer authorized to register an application. A student using a configured build can go straight to [Connect an account](#connect-an-account). School policies vary. The project has no assurance of University of Toronto approval.

1. In the [Microsoft Entra admin center](https://entra.microsoft.com/), open **Identity → Applications → App registrations → New registration**. Use a descriptive name. For the default organizations authority, choose **Accounts in any organizational directory**. To offer personal Outlook.com as well, select the multitenant option that also supports personal Microsoft accounts. Use an account type accepted by your institution.
2. In **Authentication → Add a platform → Mobile and desktop applications**, register exactly `http://localhost` as a redirect URI. MSAL selects an ephemeral port and verifies the loopback response. The planner continues to use `http://127.0.0.1:8765`. Its other OAuth callbacks stay unchanged.
3. In **API permissions**, remove the default Microsoft Graph `User.Read` grant if present. Add only **Microsoft Graph → Delegated permissions → Mail.Read**. Leave application permissions, shared mailboxes, calendar, sending and write grants out. MSAL manages identity and offline access scopes. Use the authorization code flow with PKCE. No client secret, password flow, implicit grant or tenant-wide application permission is needed.
4. Copy only the **Application (client) ID** from **Overview**. Have the publisher complete any required verification and obtain the organization's permission before distribution. If the tenant restricts consent, ask the appropriate administrator or use local paste.

### Select the registration for a build or one computer

| Where | Public ID | Allow registered personal accounts |
| --- | --- | --- |
| Build environment when running `desktop/build.py` | `NORTIVATION_BUILD_OUTLOOK_CLIENT_ID` | `NORTIVATION_BUILD_OUTLOOK_PERSONAL=1` |
| Local process or private settings | `NORTIVATION_OUTLOOK_CLIENT_ID` | `NORTIVATION_OUTLOOK_PERSONAL=1` |

Use the second column only for the application GUID. Leave the personal option unset for school and work accounts. Set it to 1 only for a registration that supports personal Microsoft accounts. Build-time settings are read from the build process environment. Only the validated public ID and a boolean enter the generated registration resource. A default build has no client ID. Never bundle a developer's settings.

The source launcher reads the checkout's `.env`. A desktop installation reads `~/.nortivation/.env`, including when an older database is still in `~/.northweek`. Existing process variables take precedence. A local client ID setting overrides the bundled registration. An explicitly empty ID disables it. Remove the local Outlook settings to use the bundle again. Quit the app or stop the source server and restart after a change. Outlook works independently of the Quercus testing flag.

## Connect an account

1. Choose **Settings → Outlook · Course mail → Connect Outlook**. Read the scope explanation. Delegated `Mail.Read` gives the application read access to the signed-in user's mailbox. Nortivation limits its own reads to Inbox metadata and matched messages on this computer. Microsoft does not enforce the course filters.
2. Choose **Continue with Microsoft**, sign in on Microsoft's page and inspect the permission prompt. A successful sign-in alone does not start the first mailbox check.
3. Choose **Manage sources**. Select the past 1, 7 or 30 days. Seven is the default. Bind a full teacher or TA email address to a course and, where relevant, the exact section. Prefer the course code from the saved timetable. If two rules could match a sender, a course or section in the subject can narrow the choice. Ambiguous source matches are skipped. Display names and domain suffixes never establish trust.
4. Optionally turn on **Include Opportunities**. Add a separate faculty, lab, scholarship or recruiting address. Comma-separated keywords narrow matches. Review these under **Opportunities**. They do not become class markers, applications or outgoing messages.
5. Choose **Confirm sources**. Wait for **Last successful sync** to advance. Nortivation checks about every five minutes while running and awake. **Sync now** requests a check. **Pause** survives restart. **Resume** asks for one catch-up check. The planner uses no public callback or always-on cloud service.

## Review before making a change

Open a class badge for its original occurrence and reported change, or use **Notifications → Review**. Filter by course, kind, date or status. **Open in Outlook** appears only when a verified Graph link is available and can be decrypted. A removed message, moved item or expired link does not delete an adopted task. A badge never reschedules or deletes the underlying class. Check the original before acting on a change.

A matching Canvas assignment keeps its school identity and submission status. A disagreement shows both dates and requires a choice. **Keep Quercus** uses the school deadline. **Use the local value above** changes only your planner. **Undo confirmation** leaves later direct task edits alone. Picking an open task for the current campus week makes it available in **Today → Focus timer**, even if the deadline falls in another week. Local task reminders remain in the app. Existing school reminders use the official Canvas title and date.

The optional morning brief appears in **Notifications** at most once per account per campus date, from 07:00 until 13:00 exclusive. It groups today's class changes, deadlines in the next 72 hours, items needing review and opportunities. A connected Inbox waits for a complete successful check during the window. The planner does not deliver a backlog of individual messages when it wakes.

**Mail summaries** are off by default. A connected ChatGPT plan and a separate opt-in are required. On one item choose **Summarize**, read the masked excerpt and choose **Send excerpt to ChatGPT** only if it is safe to share. The preview expires after five minutes and is valid once. A draft must be backed by the displayed text. It cannot change a class or task. Cancellation, failures and rejected drafts leave the local result intact. Model usage can count against plan limits.

## Recovery and removal

| What you see | What to do |
| --- | --- |
| Missing app ID or school restriction | Use **Paste a course email**. Check registration and tenant policy with the publisher. |
| Authorization required | Reconnect explicitly. No background sign-in window will open. A cancelled account switch leaves the previous connection in place. |
| Session only or locked storage | Unlock the OS store and retry. A memory-only sign-in ends on restart. Reconnect to establish a new protected cache. |
| Partially synced, offline or rate limited | Saved pages are resumable. Leave the app open. Respect the displayed retry time. The timestamp advances only after the last page succeeds. |
| Timetable or zone changed | Verify the new term and confirm **Manage sources** again. Old class matches stay out of the calendar. |
| Expired cursor, oversized message, repeated page or 5,000 results | A stale cursor gets one bounded rebuild. For a persistent problem, narrow the date range and choose **Rebuild Inbox from this range**. Use paste for a very long notice. |

Changing the Inbox rules, range or timetable and confirming a rebuild removes old Inbox evidence and unadopted suggestions. Chosen tasks and history stay. **Privacy & access → Clear saved mail details** also removes pasted and folder evidence and pauses Inbox and folder checks. It keeps the connections. Resuming a folder check processes the files there again. **Disconnect** removes the direct Inbox sign-in, rules, private links, cursor and Inbox evidence. It preserves the independent OneDrive folder, pasted items, adopted tasks and study history. If secure storage was locked, choose **Retry cleanup** after unlocking it. Switching accounts uses separate rules, credentials and cursors.

To revoke Microsoft's grant, use [My Apps](https://myapps.microsoft.com/) for a school or work account, open the application's menu, choose **Manage your application** and revoke permissions. Ask the administrator about centrally managed grants. For a personal account use [Apps and services](https://account.live.com/consent/Manage). Revoking at Microsoft and disconnecting on this computer serve different purposes.

## Implementation references

- [MSAL desktop authorization](https://learn.microsoft.com/en-us/entra/msal/python/getting-started/acquiring-tokens), [delegated Mail.Read](https://learn.microsoft.com/en-us/graph/permissions-reference#mailread) and [tenant consent policies](https://learn.microsoft.com/en-us/entra/identity/enterprise-apps/configure-user-consent)
- [Message delta](https://learn.microsoft.com/en-us/graph/api/message-delta?view=graph-rest-1.0), [getting a message](https://learn.microsoft.com/en-us/graph/api/message-get?view=graph-rest-1.0) and [immutable identifiers](https://learn.microsoft.com/en-us/graph/outlook-immutable-id)
- [Throttling](https://learn.microsoft.com/en-us/graph/throttling), [delta recovery](https://learn.microsoft.com/en-us/graph/delta-query-overview) and [Canvas OAuth](https://developerdocs.instructure.com/services/canvas/oauth2/file.oauth)
