# Outlook course mail

## Data flow

```text
Connect → MSAL desktop public client → OS-protected account cache or memory
                                    ↓ silent Mail.Read for that account
Inbox delta metadata → exact source + time rules → GET matching message
                                                             ↓
Paste a course email (always unverified) → clean text → local extraction
                                                             ↓
                                      occurrence and assignment matching
                                                             ↓
                private SQLite records → Review → explicit adoption + week pick
                         ↓                     ↘         ↓
               read-only class badges       evidence   existing tasks & focus
```

Canvas and calendar feeds keep their own connection, snapshot and schedule. Nortivation never writes to Outlook. The UI can open a validated original link only after a local detail request. The normal planner snapshot excludes email evidence, Graph addresses, cursors and authentication material. Only adopted tasks enter the task collection. The application never infers a cancellation from an absent message.

## Try a notice without an account

Open **Settings → Outlook · Course mail → Paste a course email**. Choose a course or source. Enter the original sent time in campus time and paste only the new text. Choose **Find items**. Every pasted item requires review, even when the text contains a familiar name, address or link. Signatures and quoted replies may be hard to separate. Leave them out.

For a reproducible test, use a disposable profile with the campus time zone set to America/Toronto. Save a term covering January 2027, with ABC123 TUT0101 on Thursdays in SS 101 and TUT0201 on Fridays. Choose January 11, 2027 at 09:00 as the sent time and use this fictional notice.

> ABC123 TUT0101 on Jan 14 moves to BA 1200. Problem Set 2 is now due Jan 15 at 5 pm Toronto time.

1. In **Review**, inspect the room and select **Confirm**. Check the single Thursday class on January 14. Its original room remains SS 101. Friday's second tutorial has no change.
2. Confirm the problem set with a local deadline of January 15 at 17:00. In the week beginning January 11, check **Study suggestions** below **Study plan**. An unselected item does not appear in the timer.
3. Choose **Add to this week**, then open **My tasks** and both task pickers in **Focus timer**. Time the task and finish. Use the × in **My tasks** to remove just this week's selection. Reopen the planner. Verify the task and history remain.
4. Try a notice with no sent time or with an ambiguous section. Use **Notifications → Review** to edit, ignore or undo. Pasting works without Microsoft, a course feed or an AI account. A class marker requires a matching saved occurrence. A dated task can be reviewed without a timetable.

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

A matching Canvas assignment keeps its school identity and submission status. A disagreement shows both dates and requires a choice. **Keep Quercus** uses the school deadline. **Use the local value above** changes only your planner. **Undo confirmation** leaves later direct task edits alone. A separate weekly choice determines whether the task is shown in that week's timer, even if the actual deadline falls in another week. Local task reminders remain in the app. Existing school reminders use the official Canvas title and date.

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

Changing the rules, range or timetable and confirming a rebuild removes old Inbox evidence and unadopted suggestions. Chosen tasks and history stay. **Privacy & access → Clear saved mail details** also removes pasted items and pauses Inbox checks. It keeps the local connection. **Disconnect** removes the sign-in, rules, private links, cursor and Inbox evidence. It preserves pasted items, adopted tasks and study history. If secure storage was locked, choose **Retry cleanup** after unlocking it. Switching accounts uses separate rules, credentials and cursors.

To revoke Microsoft's grant, use [My Apps](https://myapps.microsoft.com/) for a school or work account, open the application's menu, choose **Manage your application** and revoke permissions. Ask the administrator about centrally managed grants. For a personal account use [Apps and services](https://account.live.com/consent/Manage). Revoking at Microsoft and disconnecting on this computer serve different purposes.

## Implementation references

- [MSAL desktop authorization](https://learn.microsoft.com/en-us/entra/msal/python/getting-started/acquiring-tokens), [delegated Mail.Read](https://learn.microsoft.com/en-us/graph/permissions-reference#mailread) and [tenant consent policies](https://learn.microsoft.com/en-us/entra/identity/enterprise-apps/configure-user-consent)
- [Message delta](https://learn.microsoft.com/en-us/graph/api/message-delta?view=graph-rest-1.0), [getting a message](https://learn.microsoft.com/en-us/graph/api/message-get?view=graph-rest-1.0) and [immutable identifiers](https://learn.microsoft.com/en-us/graph/outlook-immutable-id)
- [Throttling](https://learn.microsoft.com/en-us/graph/throttling), [delta recovery](https://learn.microsoft.com/en-us/graph/delta-query-overview) and [Canvas OAuth](https://developerdocs.instructure.com/services/canvas/oauth2/file.oauth)
