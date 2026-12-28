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
