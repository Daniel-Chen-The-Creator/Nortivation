import { mountPowerAutomate } from "./power-automate.js";
import { quickSetup } from "./flow-quick.js";

// Evidence is requested for one detail view at a time. Never persist it in the browser.
export function createOutlook({
  api,
  button,
  esc,
  icon,
  link,
  local,
  modal,
  pretty,
  refresh,
  state,
  toast,
  week,
  monday,
  hue,
  settings,
}) {
  const dialog = document.querySelector("#dialog");
  const call = (path, data = {}) => api("outlook/" + path, data);
  const btn = (action, text, cls = "outline", id = "", ico = "") =>
    button("mail-" + action, ico, text, cls, id);
  const needs = (row) => ["review", "conflict"].includes(row.state);
  const fmt = (stamp) =>
    stamp ? local(stamp).replace("T", " ") : "Not specified";
  const source = (row) =>
    [
      row.canvasId ? "Quercus" : "",
      row.provider === "Paste"
        ? "Pasted email"
        : row.provider === "OneDrive"
          ? "OneDrive"
          : "Outlook",
    ]
      .filter(Boolean)
      .join(" + ");
  const tags = {
    ready: "Ready",
    review: "Needs review",
    conflict: "Conflict",
    confirmed: "Confirmed",
    adopted: "Added",
    ignored: "Ignored",
  };
  const options = (values, selected = "") =>
    values
      .map(
        (v) =>
          `<option value="${esc(v)}" ${v === selected ? "selected" : ""}>${esc(v)}</option>`,
      )
      .join("");
  let data = { items: [], review: 0 },
    request = 0,
    filters = {};
  function load(next) {
    const changed = JSON.stringify(next) !== JSON.stringify(data);
    const previous = data;
    data = next || { items: [], review: 0, unavailable: true };
    quickDialog?.update(data.folder);
    if (changed) {
      if (
        previous.folder?.version !== data.folder?.version &&
        dialog.open &&
        dialog.querySelector("#mailFolder:not([data-saving]), #mailPicking")
      ) {
        dialog.close();
        toast("The folder connection changed. Reopen Settings to check it.");
      }
      const ids = new Set(data.items.map((row) => row.id));
      const rebound = previous.binding !== data.binding;
      if (dialog.open && dialog.querySelector(".mailInbox")) {
        dialog.querySelector(".mailInbox").outerHTML = inbox();
        const mark = dialog.querySelector("[data-act=read]");
        if (mark) mark.dataset.id = data.daily?.id || "";
      }
      if (
        dialog.open &&
        ((rebound &&
          dialog.querySelector(
            "#mailDisconnect, #mailConsent, #mailAISettings",
          )) ||
          (previous.daily?.id !== data.daily?.id &&
            dialog.querySelector("#mailDaily")))
      )
        dialog.close();
      if (rebound || previous.items.some((row) => !ids.has(row.id))) {
        request++;
        pendingExcerpt = null;
        filters = {};
        // An account can be cleared from another local tab. Retire the old
        // rows and editors, leaving any unsaved class notes in place.
        dialog.querySelector(".mailBrief")?.remove();
        if (
          dialog.open &&
          dialog.querySelector(
            "#mailResults, #mailDaily, #mailSources:not([data-saving]), #mailSummary, #mailDraft",
          )
        )
          dialog.close();
      }
    }
    const old = dialog.open && dialog.querySelector(".settings #outlookCard");
    if (old && changed) {
      const open = [...old.querySelectorAll("details[open]")].map(
        (el) => el.id,
      );
      const active =
        old.contains(document.activeElement) &&
        document.activeElement.dataset.act;
      old.outerHTML = card();
      const cardEl = dialog.querySelector("#outlookCard");
      for (const details of cardEl.querySelectorAll("details"))
        details.open = open.includes(details.id);
      if (active)
        cardEl
          .querySelector(`[data-act="${active}"]`)
          ?.focus({ preventScroll: true });
    }
    if (
      dialog.open &&
      dialog.querySelector("[data-mail-detail]") &&
      !data.items.some(
        (row) =>
          row.id ===
          dialog.querySelector("[data-mail-detail]").dataset.mailDetail,
      )
    ) {
      dialog.close();
    }
    if (
      dialog.open &&
      !data.aiEnabled &&
      dialog.querySelector("#mailSummary,#mailDraft")
    )
      dialog.close();
    watch();
    return changed;
  }
  let monitor;
  const explanations = {
    offline: "Offline or timed out. Check your connection.",
    unavailable:
      "Microsoft is temporarily unavailable. Your previous results are safe.",
    throttled: "Microsoft limited requests. Wait for the suggested retry time.",
    large:
      "A message exceeded the local size limit. Choose a narrower range or paste just the notice.",
    limit:
      "The query reached 5,000 changes. Results may be incomplete. Narrow the date range in Manage sources and rebuild.",
    loop: "Microsoft repeated a page. Rebuild in Manage sources.",
    budget:
      "More changes are waiting. The next check will continue from the last saved page.",
    expired:
      "Microsoft could not renew the Inbox cursor. Rebuild in Manage sources.",
    unsafe:
      "The response included an unexpected address. No requests were sent to it. Try syncing again later.",
    invalid:
      "An Inbox page could not be verified. Retry or rebuild in Manage sources.",
    session: "Your temporary session ended. Sign in again to continue.",
    locked:
      "Secure storage is unavailable. Unlock it and choose Sync now, or reconnect.",
    denied:
      "Microsoft or your school restricted Mail.Read. Ask your administrator about delegated access or paste a course email.",
    cancelled:
      "Sign-in was cancelled or timed out. Close the Microsoft tab and try again when ready.",
    registration:
      "Check the desktop app ID and localhost registration, then restart the planner.",
    reconnect:
      "Microsoft requires a new sign-in. Reconnect Outlook or paste a notice.",
  };
  const note = (code) =>
    explanations[code]
      ? `<p class="mailWarning">${explanations[code]}</p>`
      : "";
  function watch() {
    clearTimeout(monitor);
    const folder = data.folder;
    if (
      data.signingIn ||
      data.syncing ||
      (folder?.enabled &&
        !folder.paused &&
        !folder.issue &&
        (folder.scanning || folder.pending || !folder.checked)) ||
      (data.connected &&
        data.sourceCount &&
        !data.synced &&
        !data.paused &&
        !data.authorization &&
        !data.syncIssue &&
        !data.sourcesChanged)
    ) {
      monitor = setTimeout(async () => {
        if (!dialog.open || !dialog.querySelector("#outlookCard, #quickLocal"))
          return;
        try {
          await refresh(false);
        } catch {
          watch();
        }
      }, 1200);
    }
  }
  function returnToCard() {
    settings();
    dialog.querySelector("#outlookCard")?.scrollIntoView({ block: "center" });
    watch();
  }
  function connected() {
    const problem = data.authorization;
    const active = data.sourceCount && !data.sourcesChanged;
    const needsLogin = problem && problem !== "locked";
    const syncLabel = data.paused
      ? "Paused by you"
      : data.syncing
        ? "Syncing…"
        : data.sourcesChanged
          ? "Confirm your timetable"
          : !active
            ? "Choose sources"
            : needsLogin
              ? "Waiting for authorization"
              : data.partial
                ? "Partially synced"
                : data.syncIssue || problem
                  ? "Check needed"
                  : data.synced
                    ? "Up to date"
                    : "Waiting for first sync";
    const allowSync =
      active &&
      !data.paused &&
      !data.syncing &&
      !needsLogin &&
      !["large", "limit"].includes(data.syncIssue) &&
      !data.waiting;
    return `<p><b>${esc(data.account)}</b> · Inbox · past ${data.days} day${data.days === 1 ? "" : "s"} · ${data.sourceCount} active source${data.sourceCount === 1 ? "" : "s"}</p>
      <dl class="mailStats">
        <dt>Sync</dt><dd>${syncLabel}</dd>
        <dt>Last successful sync</dt><dd>${data.synced ? fmt(data.synced) : "Never"}</dd>
        <dt>Pending review</dt><dd>${data.review}</dd>
      </dl>
      ${note(problem)}
      ${!data.durable && !problem ? '<p class="mailWarning">Session only. Secure storage is unavailable. Reconnect when you restart Nortivation.</p>' : ""}
      ${data.sourcesChanged ? '<p class="mailWarning">Your timetable or time zone changed. Confirm the source rules again to resume.</p>' : ""}
      ${data.syncing ? "" : note(data.syncIssue)}
      ${!data.syncing && !data.paused && !problem && data.retry > Date.now() / 1000 ? `<p>Next retry · ${fmt(data.retry)}</p>` : ""}
      ${!active && !problem ? "<p>Choose exact senders and a date range before the first check. Nothing is read until you confirm.</p>" : ""}
      <div class="row wrap">
        ${needsLogin ? btn("connect", "Reconnect Outlook", "primary") : ""}
        ${allowSync ? btn("sync", "Sync now", "outline") : ""}
        ${!problem ? btn("sources", "Manage sources", active ? "outline" : "primary") : ""}
        ${data.paused || active ? btn("pause", data.paused ? "Resume" : "Pause", "text") : ""}
      </div>
      <p class="mailHint">Checks every 5 minutes while open and awake. ${data.durable ? "Your sign-in uses system secure storage." : ""}</p>`;
  }
  const folderIssues = {
    permission:
      "Allow Nortivation to read this folder in system settings, then check again.",
    limit:
      "Keep up to 2,000 email files and 10,000 entries here. Move older exports to a different folder.",
    replaced:
      "This folder changed on disk. Choose the folder again before importing.",
    missing:
      "Folder unavailable. Check OneDrive or choose its new location. We’ll retry automatically.",
    retry: "Folder check interrupted. We’ll retry automatically.",
  };
  let flowLanguage = navigator.language || "en";
  let quickDialog;
  function startQuick() {
    if (!data.folder) return;
    quickDialog?.dispose();
    modal(
      "Outlook → OneDrive",
      '<section id="quickSetup" class="mailUI"></section>',
    );
    quickDialog = quickSetup(dialog.querySelector("#quickSetup"), {
      folder: data.folder,
      language: flowLanguage,
      onLanguage(lang) {
        flowLanguage = lang;
      },
      call,
      esc,
      icon,
      refresh,
      back: returnToCard,
    });
  }
  function quickButton(primary) {
    return btn(
      "folder-quick",
      "Quick setup · 快速设置",
      primary ? "primary" : "text",
      "",
      primary ? "sync" : "",
    );
  }
  function folderPanel() {
    const f = data.folder;
    if (!f) return "";
    const more = `<details id="folderOptions"><summary>Other options · 更多选项</summary>
      <div class="flowEntry">
        ${!f.enabled ? btn("folder-pick", "Choose OneDrive folder", "outline", f.version) : f.files ? quickButton(false) : ""}
        ${btn("folder-guide", "Set up Power Automate", "text")}
        ${btn("folder-guide-zh", "中文配置", "text")}
      </div></details>`;
    const heading = `<div class="row mailFolderTitle">${icon("folder")}<b>OneDrive folder</b></div>`;
    if (!f.enabled)
      return `<div class="mailFolder">${heading}
        <p>${flowLanguage.startsWith("zh") ? "选一个学校 OneDrive 私人文件夹，再登录微软确认。助手会帮你上传设置。" : "Choose a private folder in your school OneDrive. We’ll prepare the upload. You sign in and confirm with Microsoft."}</p>
        ${quickButton(true)}${more}
      </div>`;
    const c = f.counts;
    const status = f.paused
      ? "Paused"
      : f.issue
        ? "Needs attention"
        : f.scanning || !f.checked
          ? "Checking…"
          : f.pending
            ? "Importing…"
            : "Watching";
    const stats = [
      [c.matched || 0, "with suggestions"],
      [c.duplicate, c.duplicate === 1 ? "duplicate" : "duplicates"],
      [c.filtered, "filtered out"],
      [c.empty, "without suggestions"],
      [c.large, "too large"],
      [c.invalid, "unsupported"],
      [f.skipped, "skipped"],
      [f.pending, "pending"],
    ]
      .filter(([n], i) => i === 0 || n)
      .map(([n, label]) => n + " " + label)
      .join(" · ");
    return `<div class="mailFolder">
      <div class="row between wrap">${heading}<span role="status" class="mailTag ${f.paused || f.issue ? "attention" : ""}">${status}</span></div>
      <p><b>${esc(f.name)}</b> · ${f.rules ? f.rules + (f.rules === 1 ? " source" : " sources") : "All .eml files"}</p>
      ${f.issue ? `<p class="mailWarning">${folderIssues[f.issue] || folderIssues.retry}</p>` : ""}
      ${f.unreadable ? `<p class="mailWarning">${f.unreadable} unavailable. Mark the folder “Always keep on this device” in OneDrive. We’ll retry.</p>` : ""}
      ${f.files === 0 && !f.issue && !f.unreadable && !f.paused ? "<p>Waiting for .eml files. Check the flow’s run history and OneDrive sync.</p>" : ""}
      ${f.files || f.skipped ? `<p>${f.files} email ${f.files === 1 ? "file" : "files"} · ${stats}</p>` : ""}
      <p class="mailHint">${f.checked ? "Checked " + fmt(f.checked) + " · " : ""}${f.lastImport ? "Last import " + fmt(f.lastImport) + " · " : ""}${f.paused ? "Folder checks are off." : "Checks every 20 seconds while open and awake."}</p>
      <div class="row wrap">
        ${!f.paused && !f.scanning ? btn("folder-sync", "Check now", "outline", f.version, "sync") : ""}
        ${btn(f.paused ? "folder-resume" : "folder-pause", f.paused ? "Resume folder" : "Pause folder", f.paused ? "primary" : "text", f.version)}
        ${btn("folder-manage", "Manage folder", "text", f.version)}
      </div>${!f.files ? quickButton(false) : ""}${more}
    </div>`;
  }
  function card() {
    const status = data.signingIn
      ? "Signing in…"
      : data.connected
        ? data.authorization
          ? "Authorization required"
          : "Authorized"
        : data.folder?.enabled
          ? data.folder.paused
            ? "Folder paused"
            : data.folder.issue
              ? "Check folder"
              : "Folder active"
          : "Not connected";
    return `<section id="outlookCard" class="mailUI">
      <div class="row between wrap"><b>Outlook · Course mail</b><span class="mailTag ${data.authorization || data.folder?.issue || data.folder?.paused ? "attention" : ""}" role="status">${status}</span></div>
      ${
        data.signingIn
          ? `<p>Finish signing in with Microsoft in your browser. You can close the Microsoft tab if you cancel.</p>${btn("cancel", "Cancel sign-in", "outline", data.signInId)}`
          : data.connected
            ? connected()
            : `<p>Find room changes, deadlines and preparation. Connect your Inbox directly, paste a message or use a OneDrive folder.</p>`
      }
      ${note(data.loginIssue)}
      ${data.cleanupIssue ? `<p class="mailWarning">A previous sign-in could not be removed from secure storage. Unlock it and retry cleanup. You can also revoke access in your Microsoft account.</p>${btn("cleanup", "Retry cleanup")}` : ""}
      ${
        !data.signingIn
          ? `<div class="row wrap">
       ${!data.connected ? btn("connect", "Connect Outlook", "outline") : ""}
       ${btn("paste", "Paste a course email", "text")}
       ${data.connected || data.folder?.enabled || data.items.length ? btn("review", "Review (" + data.review + ")", "text") : ""}
      </div>`
          : ""
      }
      ${folderPanel()}
      ${
        !data.signingIn &&
        (data.connected || data.folder?.enabled || data.items.length)
          ? `<details id="mailPrivacy"><summary>Privacy &amp; access</summary>
        <p>Only local suggestions and short evidence are kept. No mailbox changes. Unadopted details expire after 30 days.</p>
        <div class="row wrap">${btn("ai", "Mail summaries · " + (data.aiEnabled ? "On" : "Off"), "outline")}</div>
        <div class="row wrap">
         ${data.connected && !data.authorization ? btn("connect", "Switch account", "text") : ""}
         ${data.items.length || data.synced || data.partial || data.folder?.enabled ? btn("clear", "Clear saved mail details", "text", data.binding) : ""}
         ${data.connected ? btn("disconnect", "Disconnect", "danger") : ""}
        </div></details>`
          : ""
      }
      ${data.unavailable ? "<p>Mail tools are unavailable. Check the local server.</p>" : ""}
    </section>`;
  }
  function connect() {
    if (data.configured) {
      modal(
        "Connect Outlook",
        `<div id="mailConsent" class="mailUI mailStack">
        <div><h3>Read-only access</h3><p>Microsoft’s <b>Mail.Read</b> permission can read your mailbox. Nortivation applies your filters on this computer. Microsoft does not limit permission to your selected courses.</p></div>
        <div class="mailFacts"><b>What the planner checks</b><p>Inbox senders, subjects and dates in your selected range. Only matching senders and courses are opened for text. No attachments, replies, moves or changes to read status.</p></div>
        <p>Choose a school or work account${data.personal ? " or a personal Microsoft account" : ""}. Your school may require administrator approval. Sign in only on Microsoft’s page.</p>
        <p>${data.connected ? "Changing accounts clears old rules, links and evidence. Your chosen tasks stay." : "After signing in, confirm sources before the first check."} AI summaries stay off until you enable them.</p>
        <div class="row wrap">${btn("authorize", "Continue with Microsoft", "primary", data.binding)}${btn("card", "Cancel", "text")}</div>
        ${btn("paste", "Paste a course email", "text")}
      </div>`,
      );
      return;
    }
    modal(
      "Connect Outlook",
      `<div class="mailUI mailStack">
      <p>Use your school OneDrive to save new mail. Direct Inbox access requires a Microsoft desktop app ID.</p>
      ${data.folder ? quickButton(true) : ""}
      <details><summary>Set up an app ID</summary><p>Register a public desktop app with an <b>http://localhost</b> redirect and delegated <b>Mail.Read</b>. Save the public ID as <code>NORTIVATION_OUTLOOK_CLIENT_ID</code> in ${state().launch === "desktop" ? "~/.nortivation/.env" : "the project .env"} and restart. School approval may be required. Never enter a password or client secret here.</p></details>
      <div class="row wrap">${!data.folder?.enabled ? btn("folder-pick", "Choose OneDrive folder", "outline", data.folder?.version || "") : ""}${btn("paste", "Paste a course email", "text")}${btn("card", "Back", "text")}</div></div>`,
    );
  }
  async function folderGuide(language) {
    const panel = dialog.querySelector(".settings");
    const kit = await call("power-automate");
    if (!dialog.open || !panel?.isConnected) return;
    modal("Power Automate", '<div id="flowSetup"></div>', true);
    const folder = data.folder;
    mountPowerAutomate(dialog.querySelector("#flowSetup"), kit, {
      language,
      connected: folder?.enabled,
      onLanguage(lang) {
        flowLanguage = lang;
      },
      controls(zh) {
        const choose = zh ? "选择 OneDrive 文件夹" : "Choose OneDrive folder";
        const manage = zh ? "管理文件夹" : "Manage folder";
        const folderButton = folder
          ? btn(
              folder.enabled ? "folder-manage" : "folder-pick",
              folder.enabled ? manage : choose,
              "outline",
              folder.version,
            )
          : "";
        return `<div class="row wrap">${folderButton}${btn("card", zh ? "返回设置" : "Back to settings", "text")}</div>`;
      },
    });
  }
  function sectionList() {
    const sections = [
      ...new Set(
        state()
          .term?.meetings.map((m) => m.section)
          .filter(Boolean) || [],
      ),
    ];
    return (
      courseList() +
      `<datalist id="mailSections">${options(sections)}</datalist>`
    );
  }
  function folderEditor(version, rules, selected) {
    const active = data.folder.enabled;
    const name = selected?.name ?? data.folder.name;
    modal(
      active ? "Manage folder" : "Start OneDrive sync",
      `<form id="mailFolder" class="mailUI" data-version="${esc(version)}" data-selection="${esc(selected?.selection || "")}" autocomplete="off">
       <div class="mailFolder">
         <div class="row between wrap"><div class="row mailFolderTitle">${icon("folder")}<b id="mailFolderName">${esc(name)}</b></div>
         ${btn("folder-change", "Change folder", "text", version)}</div>
         <p>Use a private folder for course mail. Nortivation reads .eml files directly inside it, now and after restart. It never moves or deletes your files.</p>
       </div>
       <p>Every match goes to Review. Check the original before adding it to your week. The app saves folder settings, extracted details and short evidence locally.</p>
       <div><b>Optional sources</b><p>Leave this empty to check every .eml file for course notices. Adding a source limits imports to matching addresses and subjects.</p></div>
       ${sectionList()}
       <div id="mailCourseSources">${rules
         .filter((r) => r.type === "course")
         .map(sourceFields)
         .join("")}</div>
       <div id="mailOpSources">${rules
         .filter((r) => r.type === "opportunity")
         .map(sourceFields)
         .join("")}</div>
       <div class="row wrap">${btn("new-source", "Add course source", "outline", "course", "plus")}${btn("new-source", "Add opportunity source", "outline", "opportunity", "plus")}</div>
       ${active ? "<small>Changing the folder or sources replaces previous OneDrive suggestions and evidence. Chosen tasks and timer history stay. Saving starts folder checks.</small>" : ""}
       <div class="row wrap"><button class="primary">${active ? "Save and sync" : "Start folder sync"}</button>${btn("card", "Cancel", "text")}</div>
       ${active ? `<div>${btn("folder-disconnect", "Disconnect folder", "danger", version)}</div>` : ""}
      </form>`,
    );
  }
  async function pickFolder(version, form) {
    if (!form)
      modal(
        "Choose OneDrive folder",
        `<div id="mailPicking" class="mailUI mailStack"><p role="status">Select a synced folder in Nortivation’s desktop window. If the picker is behind your browser, switch to Nortivation.</p>
        ${btn("card", "Back to settings", "text")}</div>`,
      );
    const target = form || dialog.querySelector("#mailPicking");
    const submit = form?.querySelector(".primary");
    if (submit) submit.disabled = true;
    try {
      const result = await call("folder/pick", { version });
      if (!target.isConnected || !dialog.open) return;
      if (!result) return form ? undefined : returnToCard();
      if (!form) return folderEditor(version, [], result);
      form.dataset.selection = result.selection;
      form.querySelector("#mailFolderName").textContent = result.name;
    } catch (err) {
      if (!target.isConnected || !dialog.open) return;
      if (!form) returnToCard();
      throw err;
    } finally {
      if (submit) submit.disabled = false;
    }
  }
  async function folderAction(action, version, el) {
    if (action === "quick") return startQuick();
    if (action === "guide") return folderGuide(flowLanguage);
    if (action === "guide-zh") return folderGuide("zh-Hans");
    if (action === "pick") return pickFolder(version);
    if (action === "change") return pickFolder(version, el.form);
    if (action === "manage") {
      const { rules } = await call("folder/settings", { version });
      if (
        dialog.open &&
        data.folder?.version === version &&
        dialog.querySelector("#outlookCard, #flowSetup")
      )
        folderEditor(version, rules);
      return;
    }
    const remove = action === "disconnect";
    if (
      remove &&
      !confirm(
        "Stop importing and clear OneDrive suggestions and evidence? Your files, chosen tasks and timer history stay. Turn off the Power Automate flow separately.",
      )
    )
      return;
    if (remove) el.form.dataset.saving = "1";
    try {
      await call("folder/control", { version, action, confirm: remove });
      await refresh();
    } finally {
      if (remove && el.isConnected) delete el.form.dataset.saving;
    }
    if (remove && dialog.open && el.isConnected) returnToCard();
    toast(
      {
        sync: "Folder check requested.",
        pause: "Folder checks paused.",
        resume: "Folder checks resumed.",
        disconnect: "OneDrive folder disconnected.",
      }[action],
    );
  }
  async function saveFolder(form) {
    const rules = sourceRules(form);
    const { version, selection } = form.dataset;
    form.dataset.saving = "1";
    try {
      await call("folder/configure", {
        version,
        selection,
        rules,
        confirm: true,
      });
      await refresh();
    } finally {
      delete form.dataset.saving;
    }
    if (form.isConnected && dialog.open) returnToCard();
    toast("Folder sync started. Look for suggestions in Review.");
  }
  function sourceFields(rule = {}) {
    const opp = rule.type === "opportunity";
    const codes = [...new Set(state().term?.meetings.map((m) => m.code) || [])];
    const course = rule.course ?? (codes.length === 1 && !opp ? codes[0] : "");
    return `<fieldset class="mailRule">
      <legend>${opp ? "Opportunity source" : "Course source"}</legend>
      <input type="hidden" name="type" value="${opp ? "opportunity" : "course"}">
      <label>Exact sender address<input type="email" name="sender" required maxlength="254" autocomplete="off" placeholder="prof@example.org" value="${esc(rule.sender)}" spellcheck="false"></label>
      <div class="${opp ? "" : "mailColumns"}">
        <label>${opp ? "Source name" : "Course"}<input name="course" required ${opp ? "" : 'list="mailCourses"'} maxlength="60" value="${esc(course)}" placeholder="${opp ? "Faculty careers" : "ABC123"}"></label>
        ${opp ? "" : `<label>Section (optional)<input name="section" maxlength="50" list="mailSections" placeholder="TUT0101" value="${esc(rule.section)}"></label>`}
      </div>
      ${btn("remove-source", "Remove source", "text")}
    </fieldset>`;
  }
  async function sources() {
    const token = ++request;
    const binding = data.binding;
    const prefs = await call("sources", { binding });
    if (token !== request || binding !== data.binding) return;
    const courses = prefs.rules.filter((r) => r.type === "course");
    const op = prefs.rules.filter((r) => r.type === "opportunity");
    modal(
      "Manage sources",
      `<form id="mailSources" class="mailUI" data-binding="${binding}" autocomplete="off">
      <p><b>${esc(data.account)}</b> · Inbox only. Match the full sender address. Verify it with your instructor before saving.</p>
      <label>Look back<select name="days">${[1, 7, 30].map((n) => `<option value="${n}" ${prefs.days === n ? "selected" : ""}>Past ${n} day${n === 1 ? "" : "s"}</option>`).join("")}</select></label>
      ${sectionList()}
      <div id="mailCourseSources">${(prefs.rules.length ? courses : [{}]).map(sourceFields).join("")}</div>
      <div>${btn("new-source", "Add course source", "outline", "course", "plus")}</div>
      <label class="mailCheck"><input type="checkbox" name="opportunities" ${prefs.opportunities ? "checked" : ""}>Include Opportunities</label>
      <div id="mailOp" ${prefs.opportunities ? "" : "hidden"}>
        <p>Only these sources can suggest research, scholarships or jobs. They stay off your class calendar.</p>
        <div id="mailOpSources">${op.map(sourceFields).join("")}</div>
        <div>${btn("new-source", "Add opportunity source", "outline", "opportunity", "plus")}</div>
        <label>Optional keywords · separate with commas<input name="keywords" maxlength="1200" value="${esc(prefs.keywords.join(", "))}" placeholder="research, internship"></label>
      </div>
      <label class="mailCheck"><input type="checkbox" name="morning" ${prefs.morning ? "checked" : ""}>Morning brief in Notifications</label>
      <small>Once between 7 am and 1 pm in your campus time zone, after a successful check. Shown here only.</small>
      ${prefs.rules.length ? `<label class="mailCheck"><input type="checkbox" name="rebuild" ${["large", "expired", "loop", "invalid", "limit"].includes(data.syncIssue) ? "checked" : ""}>Rebuild Inbox from this range</label><small>Changes or a rebuild clear previous Outlook evidence and suggestions. Your local tasks and timer history stay.</small>` : ""}
      <small>We check sender, subject and date locally before reading any matching message. ${data.paused ? "Sync stays paused until you resume." : "Saving starts the check if there are active sources."}</small>
      <div class="row wrap"><button class="primary">Confirm sources</button>${btn("card", "Cancel", "text")}</div>
    </form>`,
    );
    const form = dialog.querySelector("#mailSources");
    form.elements.opportunities.onchange = () => {
      const enabled = form.elements.opportunities.checked;
      form.querySelector("#mailOp").hidden = !enabled;
      if (enabled && !form.querySelector("#mailOpSources .mailRule"))
        appendSource("opportunity");
      form.querySelectorAll("#mailOpSources .mailRule").forEach((row) => {
        row.disabled = !enabled;
      });
    };
    form.elements.opportunities.onchange();
  }
  function appendSource(type) {
    if (dialog.querySelectorAll(".mailRule").length >= 40)
      return toast("Use up to 40 sources.");
    const box = dialog.querySelector(
      type === "opportunity" ? "#mailOpSources" : "#mailCourseSources",
    );
    box.insertAdjacentHTML("beforeend", sourceFields({ type }));
    box.lastElementChild.querySelector("[name=sender]").focus();
  }
  function sourceRules(form) {
    const rules = [];
    for (const row of form.querySelectorAll(".mailRule")) {
      const rule = Object.fromEntries(
        [...row.querySelectorAll("input")].map((el) => [
          el.name,
          el.value.trim(),
        ]),
      );
      if (row.disabled && (!rule.sender || !rule.course)) continue;
      if (
        rule.section &&
        !/^(LEC|TUT|PRA|LAB|SEM|FLD|CLN|STU)[ -]?\d{3,4}$/i.test(rule.section)
      )
        throw Error("Use an exact section like TUT0101 or leave it blank.");
      rules.push(rule);
    }
    return rules;
  }
  async function saveSources(form) {
    const rules = sourceRules(form);
    const prefs = {
      binding: form.dataset.binding,
      rules,
      days: +form.elements.days.value,
      opportunities: form.elements.opportunities.checked,
      morning: form.elements.morning.checked,
      keywords: form.elements.keywords.value
        .split(",")
        .map((w) => w.trim())
        .filter(Boolean),
      rebuild: !!form.elements.rebuild?.checked,
    };
    if (prefs.opportunities && !rules.some((r) => r.type === "opportunity"))
      throw Error("Add a source for Opportunities or turn them off.");
    form.dataset.saving = "1";
    try {
      await call("configure", prefs);
      await refresh();
    } finally {
      delete form.dataset.saving;
    }
    if (dialog.open && form.isConnected) returnToCard();
    toast("Outlook sources saved.");
  }
  function disconnect() {
    modal(
      "Disconnect Outlook",
      `<div id="mailDisconnect" class="mailUI mailStack">
      <p>Stop access to <b>${esc(data.account)}</b> on this computer. The local sign-in, source rules, Inbox links, evidence and unadopted Outlook suggestions will be removed.</p>
      <p>Chosen tasks, timer history, OneDrive files and folder sync, and manually pasted items stay. No mailbox content changes.</p>
      <div class="mailFacts"><b>To revoke the Microsoft grant too</b><p>For a school or work account, open My Apps at Microsoft, manage this app and revoke permissions. Contact your administrator for an organization-managed grant. For a personal account, remove access under Apps and services.</p></div>
      <div class="row wrap">${btn("remove-account", "Disconnect", "danger", data.binding)}${btn("card", "Cancel", "text")}</div>
      </div>`,
    );
  }
  function courseList() {
    return `<datalist id="mailCourses">${options([...new Set([...state().courses.map((x) => x.name), ...(state().term?.meetings || []).map((x) => x.code)])])}</datalist>`;
  }
  function paste() {
    const codes = [...new Set(state().term?.meetings.map((m) => m.code) || [])];
    modal(
      "Paste a course email",
      `<form class="mailUI" id="mailPaste" autocomplete="off">
      <p>Local analysis only. Paste the new text without signatures or quoted replies. You’ll review every match. Only short evidence and extracted fields are saved.</p>
      <label>Purpose<select name="type"><option value="course">Course notice</option><option value="opportunity">Opportunity</option></select></label>
      <div class="mailColumns"><label>Course or source<input name="course" list="mailCourses" maxlength="60" placeholder="ABC123" value="${esc(codes.length === 1 ? codes[0] : "")}"></label>
      <label>Section (optional)<input name="section" maxlength="50" placeholder="TUT0101"></label></div>${courseList()}
      <label>Subject (optional)<input name="subject" maxlength="200" spellcheck="false"></label>
      <label>Sent time · ${esc(state().zone)}<input name="sent" type="datetime-local"></label>
      <label>Message<textarea name="body" required rows="6" maxlength="48000" spellcheck="false" placeholder="Paste the course announcement here…"></textarea></label>
      <div class="row wrap"><button class="primary">Find items</button>${button("settings", "", "Cancel", "text")}</div>
    </form>`,
    );
  }
  const courseItems = () =>
    data.items.filter((r) => r.kind !== "Opportunity" && r.state !== "ignored");
  function markers() {
    return courseItems()
      .filter((r) => r.links.length)
      .map((r) => ({
        ...r,
        mail: true,
        excerpt: r.title,
        review: false,
        stale: false,
      }));
  }
  function suggestions(w, canvas) {
    const schoolWeek = new Set(canvas.map((t) => t.id));
    const covered = new Set();
    const list = courseItems().filter((r) => {
      const t = state().tasks[r.task];
      if (
        r.kind !== "Assignment" ||
        t?.done ||
        state().taskWeeks[r.task]?.includes(w)
      )
        return false;
      if (r.canvasId) covered.add(r.canvasId);
      // Keep a cross-week discrepancy visible on both proposed dates.
      if (needs(r) && schoolWeek.has(r.canvasId)) return true;
      if (r.state === "adopted" && state().taskWeeks[r.task]?.length)
        return false;
      const date = r.due ? local(r.due).slice(0, 10) : r.day;
      return date ? monday(date) === w : !needs(r) || r.state === "conflict";
    });
    const matches = new Map();
    for (const r of list)
      if (r.task && (!matches.has(r.task) || needs(r))) matches.set(r.task, r);
    const unique = list.filter((r) => !r.task || matches.get(r.task) === r);
    return [
      ...canvas.filter((t) => !covered.has(t.id) && !matches.has(t.id)),
      ...unique.map((mail) => ({ mail })),
    ];
  }
  function chip(row) {
    const title = esc(row.title);
    const info = needs(row)
      ? tags[row.state]
      : row.due
        ? pretty(local(row.due).slice(0, 10)) + " " + local(row.due).slice(-5)
        : "No deadline";
    const label = needs(row) ? "Edit & confirm" : "Add to this week";
    return `<div class="pickChip suggested mailPick ${hue(row.course)}" data-version="${row.version}">
      <button type="button" class="pickOpen" data-act="mail-detail" data-id="${row.id}" aria-label="Review ${title}">
        <span class="pickLabel"><b>${title}</b><small>${esc(row.course)} · ${esc(info)}</small><small>${source(row)}</small></span>
      </button>
      ${button(needs(row) ? "mail-detail" : "mail-add", needs(row) ? "edit" : "plus", "", "mailAdd", row.id, label + " · " + row.title)}
    </div>`;
  }
  function reviewRow(row) {
    return `<button type="button" class="mailRow" data-act="mail-detail" data-id="${row.id}">
      <span><small>${esc(row.course || "Check course")} ${esc(row.section)} · ${esc(row.kind)}</small>
      <strong>${esc(row.title)}</strong>
      <small>${row.due ? fmt(row.due) : row.day ? pretty(row.day, { month: "short", day: "numeric", year: "numeric" }) : "Date unclear"} · ${source(row)}</small></span>
      <span class="mailTag ${needs(row) ? "attention" : ""}">${tags[row.state]}</span>
    </button>`;
  }
  function review(scope = "all", ids = null) {
    filters = { scope, ids };
    drawReview();
  }
  function drawReview() {
    const { scope, ids } = filters;
    const list = data.items.filter((r) => !ids || ids.includes(r.id));
    const courses = [
      ...new Set(list.map((r) => r.course).filter(Boolean)),
    ].sort();
    const kinds = [...new Set(list.map((r) => r.kind))].sort();
    modal(
      "Review course mail",
      `<div class="mailUI mailStack">
      <div class="row wrap mailTabs">${[
        ["all", "All"],
        ["needs", "Needs review (" + data.review + ")"],
        ["opportunity", "Opportunities"],
      ]
        .map(([id, title]) =>
          btn("tab", title, !ids && id === scope ? "primary" : "outline", id),
        )
        .join("")}</div>
      ${ids ? `<p>${ids.length} items found in your paste. Confirm dates and sections against the original.</p>` : ""}
      <div class="mailColumns" id="mailFilters">
        <label>Course<select name="course"><option value="">All courses</option>${options(courses, filters.course)}</select></label>
        <label>Type<select name="kind"><option value="">All types</option>${options(kinds, filters.kind)}</select></label>
        <label>Date<input type="date" name="day" value="${esc(filters.day)}"></label>
        <label>Status<select name="state"><option value="">All statuses</option>${Object.entries(
          tags,
        )
          .map(
            ([k, v]) =>
              `<option value="${k}" ${filters.state === k ? "selected" : ""}>${v}</option>`,
          )
          .join("")}</select></label></div>
      <div id="mailResults" role="region" aria-label="Mail suggestions"></div>
      <div class="row between wrap">${btn("paste", "Paste a course email", "text")}${button("settings", "settings", "Settings", "text")}</div>
    </div>`,
    );
    const draw = () => {
      const results = list.filter(
        (r) =>
          (scope !== "needs" || needs(r)) &&
          (scope !== "opportunity" || r.kind === "Opportunity") &&
          ["course", "kind", "day", "state"].every(
            (k) => !filters[k] || filters[k] === r[k],
          ),
      );
      dialog.querySelector("#mailResults").innerHTML =
        results.map(reviewRow).join("") ||
        "<p>No items match these filters.</p>";
    };
    dialog.querySelector("#mailFilters").onchange = (e) => {
      filters[e.target.name] = e.target.value;
      draw();
    };
    draw();
  }
  function editFields(r) {
    const time = r.due ? local(r.due) : "";
    return `<form id="mailEdit" data-id="${r.id}" data-version="${r.version}" autocomplete="off">
      <label>Title<input name="title" required maxlength="200" value="${esc(r.plannerTitle || r.title)}"></label>
      <div class="mailColumns"><label>Course or source<input name="course" required list="mailCourses" maxlength="60" value="${esc(r.plannerCourse || r.course)}"></label>
      <label>Section<input name="section" maxlength="50" value="${esc(r.section)}" placeholder="TUT0101"></label></div>${courseList()}
      ${
        r.editable
          ? `<label>Local deadline · ${esc(state().zone)}<input type="datetime-local" name="due" value="${time}"></label>
      ${
        r.canvasId
          ? `<label>Planner deadline<select name="choice" required>
        <option value="">Choose a source</option><option value="canvas">Keep Quercus · ${fmt(r.canvasDue)}</option><option value="local">Use the local value above</option></select></label>`
          : ""
      }`
          : `<label>Original class date<input type="date" name="day" ${state().term?.meetings.length ? "required" : ""} value="${esc(r.day)}"></label>
        <label>Change or preparation<input name="proposed" maxlength="90" value="${esc(r.proposed)}"></label>`
      }
      <small>Confirmation stays in your planner. It never changes your school account or timetable.</small>
      <div><button class="primary">Confirm</button></div>
    </form>`;
  }
  async function detail(id) {
    pendingExcerpt = null;
    const token = ++request;
    const r = await call("detail", { id });
    if (request !== token) return;
    const inWeek = state().taskWeeks[r.task]?.includes(week());
    const canAdd =
      r.editable &&
      !needs(r) &&
      r.state !== "ignored" &&
      !state().tasks[r.task]?.done &&
      !inWeek;
    modal(
      r.kind,
      `<article class="mailUI mailStack" data-mail-detail="${id}" data-version="${r.version}">
      <div><div class="row between wrap"><b>${esc(r.course || "Check course")} ${esc(r.section)}</b><span class="mailTag ${needs(r) ? "attention" : ""}">${tags[r.state]}</span></div>
      <h3>${esc(r.title)}</h3><p>${source(r)} · ${esc(r.reason)}</p></div>
      <div class="mailFacts">
        ${r.prior ? `<p><b>Originally</b> ${esc(r.prior)}</p>` : ""}
        ${r.canvasId ? `<p><b>Quercus</b> ${fmt(r.canvasDue)} · ${esc(state().zone)}</p>` : ""}
        ${r.plannerTitle && r.plannerDue !== r.due ? `<p><b>In your planner</b> ${fmt(r.plannerDue)} · ${esc(state().zone)}</p>` : ""}
        ${r.proposed ? `<p><b>Reported</b> ${esc(r.proposed)}</p>` : ""}
        ${r.materials ? `<p><b>Materials</b> ${esc(r.materials)}</p>` : ""}
        <p><b>${r.editable ? "Deadline" : "Class date"}</b> ${r.due ? fmt(r.due) + " · " + esc(state().zone) : esc(r.day || "Not specified")}</p>
        ${r.zone !== state().zone ? `<small>Original zone · ${esc(r.zone)}</small>` : ""}
      </div>
      <div class="mailEvidence"><b>Source evidence</b>${r.evidence
        .map(
          (
            e,
          ) => `<blockquote>${esc(e.quote)}<footer>${esc(e.sender || source(r))} · ${e.sent ? fmt(e.sent) + " " + esc(state().zone) : "Sent time unknown"}</footer>
        ${e.due && e.due !== r.due ? `<small>Reported deadline · ${fmt(e.due)} ${esc(state().zone)}</small>` : ""}
        ${e.link ? link(e.link, "Open in Outlook") : ""}</blockquote>`,
        )
        .join("")}</div>
      ${r.state !== "ignored" ? `<div class="row wrap">${btn("summarize", "Summarize", "text", id)}<small>${data.aiEnabled ? "Preview before sending" : "AI is off"}</small></div>` : ""}
      ${r.canvasId && state().tasks[r.canvasId]?.url ? link(state().tasks[r.canvasId].url, "Open in Quercus") : ""}
      ${canAdd ? `<div class="row wrap">${btn("add", "Add to this week", "primary", id, "plus")}<small>Week of ${pretty(week())}</small></div>` : ""}
      ${inWeek ? `<div class="row wrap">${button("task", "tasks", "Open task", "outline", r.task)}${button("unpickWeek", "", "Remove from this week", "text", r.task)}</div>` : ""}
      ${r.state !== "ignored" ? `<details ${needs(r) ? "open" : ""}><summary>Edit &amp; confirm</summary>${editFields(r)}</details>` : ""}
      <div class="row wrap">${r.state !== "ignored" ? btn("ignore", "Ignore", "text", id) : ""}${r.canUndo ? btn("undo", r.state === "ignored" ? "Undo ignore" : "Undo confirmation", "outline", id) : ""}${btn("back", "Review", "text", "", "left")}</div>
    </article>`,
    );
  }
  let pendingExcerpt;
  function aiSettings(id = "") {
    const available = state().ai.active;
    modal(
      "Mail summaries",
      `<div id="mailAISettings" class="mailUI mailStack" data-binding="${data.binding}">
      <div><b>${data.aiEnabled ? "Enabled" : "Off by default"}</b>
      <p>Local rules work without AI. You can choose one short excerpt for ChatGPT to summarize. Nothing is shared automatically.</p></div>
      <div class="mailFacts"><p>Inspect the masked text before each request. Masking can miss personal facts. Only share material you’re allowed to send. Usage counts toward your connected ChatGPT plan.</p></div>
      ${!available ? "<p>Connect your ChatGPT plan under AI planner to use summaries. Signing in alone will leave mail summaries off.</p>" : ""}
      <div class="row wrap">
        ${available ? btn(data.aiEnabled ? "ai-off" : "ai-on", data.aiEnabled ? "Turn off summaries" : "Enable summaries", "primary", id) : ""}
        ${id ? btn("detail", "Back to item", "text", id) : btn("card", "Back", "text")}
      </div>
    </div>`,
    );
  }
  async function summarize(id, version) {
    if (!data.aiEnabled) return aiSettings(id);
    const token = ++request;
    const preview = await call("summary", { id, version });
    if (token !== request || !dialog.open || !data.aiEnabled) return;
    pendingExcerpt = { id, version, receipt: preview.receipt };
    modal(
      "Check your excerpt",
      `<div class="mailUI mailStack" id="mailSummary" data-mail-detail="${id}">
      <p>This is the only text from the notice that will be sent to ChatGPT. Masked words appear as […]. Check for names or other sensitive details.</p>
      <div class="mailFacts"><b>Text to send</b><p>${esc(preview.snippet)}</p></div>
      <small>One request · expires in 5 minutes · no changes to tasks or classes</small>
      <div class="row wrap">${btn("send-summary", "Send excerpt to ChatGPT", "primary", id)}${btn("detail", "Cancel", "text", id)}</div>
      <p role="status"></p>
    </div>`,
    );
  }
  async function sendSummary(id) {
    if (!pendingExcerpt || pendingExcerpt.id !== id) return;
    const token = ++request,
      payload = pendingExcerpt;
    pendingExcerpt = null;
    dialog.querySelector("#mailSummary [role=status]").textContent =
      "Checking the draft against your excerpt…";
    try {
      const draft = await call("summary", { ...payload, send: true });
      if (token !== request || !dialog.open || !data.aiEnabled) return;
      modal(
        "Summary draft",
        `<div class="mailUI mailStack" id="mailDraft" data-mail-detail="${id}">
        <div><b>ChatGPT · Draft</b><h3>${esc(draft.summary)}</h3></div>
        <div class="mailEvidence"><b>Check against the evidence</b><blockquote>${esc(draft.quote)}</blockquote></div>
        <small>This draft is temporary. No change was made to your tasks or calendar.</small>
        <div>${btn("detail", "Back to item", "outline", id)}</div>
      </div>`,
      );
    } catch (err) {
      if (token === request && dialog.open) {
        await detail(id);
        toast(err.message);
      }
    }
  }
  async function act(action, id, el) {
    if (action.startsWith("folder-"))
      return folderAction(action.slice(7), id, el);
    if (action === "ai") return aiSettings();
    if (action === "ai-on" || action === "ai-off") {
      await call("summary-settings", {
        enabled: action === "ai-on",
        binding: el.closest("#mailAISettings").dataset.binding,
      });
      await refresh();
      if (!dialog.open || !el.isConnected) return;
      if (id) return detail(id);
      return returnToCard();
    }
    if (action === "summarize")
      return summarize(id, el.closest("[data-version]").dataset.version);
    if (action === "send-summary") return sendSummary(id);

    if (action === "daily") return daily(id);
    if (action === "card") return returnToCard();
    if (action === "authorize") {
      await call("connect", { consent: true, binding: id });
      await refresh();
      return returnToCard();
    }
    if (action === "sources") return sources();
    if (action === "new-source") return appendSource(id);
    if (action === "remove-source") return el.closest(".mailRule").remove();
    if (action === "disconnect") return disconnect();
    if (action === "remove-account") {
      await call("disconnect", { binding: id });
      await refresh();
      returnToCard();
      return toast("Outlook disconnected on this computer.");
    }
    if (["pause", "sync", "cancel", "cleanup"].includes(action)) {
      const payload =
        action === "cancel"
          ? { id }
          : action === "cleanup"
            ? {}
            : { binding: data.binding };
      if (action === "pause") payload.paused = !data.paused;
      await call(action, payload);
      await refresh();
      return;
    }

    if (action === "connect") return connect();
    if (action === "paste") return paste();
    if (action === "tab") return review(id);
    if (action === "review") return review(data.review ? "needs" : "all");
    if (action === "detail") return detail(id);
    if (action === "back") return filters.scope ? drawReview() : review();
    if (action === "clear") {
      if (
        !confirm(
          "Clear saved mail suggestions, original links and evidence? Adopted tasks, timer history and files stay. Inbox and folder checks will pause.",
        )
      )
        return;
      await call("clear", {
        binding: id,
        folderVersion: data.folder?.version || "",
      });
      await refresh();
      returnToCard();
      return toast("Mail details cleared.");
    }
    const version = el.closest("[data-version]")?.dataset.version;
    if (action === "ignore" || action === "undo") {
      await call("action", { action, id, version });
      await refresh();
      return detail(id);
    }
    if (action === "add") {
      const w = week();
      await call("action", { action, id, week: w, version });
      await refresh();
      if (dialog.open) dialog.close();
      return toast(
        "Added to the week of " + pretty(w) + ". Use × in My tasks to undo.",
      );
    }
  }
  async function submit(form, fields) {
    if (form.id === "mailFolder") return saveFolder(form);
    if (form.id === "mailSources") return saveSources(form);
    if (form.id === "mailPaste") {
      if (!fields.sent) fields.sent = null;
      const { ids } = await call("paste", fields);
      form.elements.body.value = "";
      if (!ids.length)
        return toast(
          "No clear item found. Check the date, course and wording.",
        );
      await refresh();
      if (form.isConnected && dialog.open) review("all", ids);
    }
    if (form.id === "mailEdit") {
      const { id, version } = form.dataset;
      for (const k of ["due", "day"]) if (fields[k] === "") fields[k] = null;
      await call("action", { ...fields, action: "confirm", id, version });
      await refresh();
      if (form.isConnected && dialog.open) await detail(id);
      toast("Confirmed locally.");
    }
  }
  function cleanup() {
    quickDialog?.dispose();
    quickDialog = null;
    request++;
    pendingExcerpt = null;
    clearTimeout(monitor);
    dialog.querySelector(".mailBrief")?.remove();
    if (
      dialog.querySelector(
        ".mailStack, #mailPaste, #mailSources, #mailFolder, #outlookCard, #flowSetup, #quickSetup",
      )
    ) {
      dialog.querySelector(".dialogBody")?.replaceChildren();
    }
  }
  const groupNames = {
    classes: "Today’s classes",
    soon: "Due in 72 hours",
    review: "Conflicts & review",
    opportunities: "Opportunities",
  };
  async function daily(id) {
    const brief = data.daily;
    if (!brief || brief.id !== id) return;
    const byID = new Map(data.items.map((r) => [r.id, r]));
    const groups = Object.entries(brief.groups).map(([key, ids]) => {
      const list = ids.map((id) => byID.get(id)).filter(Boolean);
      if (!list.length) return "";
      return `<section><b>${groupNames[key]}</b>${list.map(reviewRow).join("")}</section>`;
    });
    modal(
      "Course mail · Morning brief",
      `<div class="mailUI mailStack" id="mailDaily">
      <p>${pretty(brief.date, { weekday: "long", month: "short", day: "numeric" })} · ${esc(state().zone)}<br><small>As of ${fmt(brief.at)} · In this app only</small></p>
      ${groups.join("")}
      <div class="row wrap">${btn("review", "Review course mail", "outline")}${button("alerts", "left", "Notifications", "text")}</div>
      </div>`,
    );
    if (!brief.read) {
      await call("read-brief", { id: brief.id });
      await refresh(false);
    }
  }
  function inbox() {
    const brief = data.daily;
    const summary =
      brief &&
      Object.entries(brief.groups)
        .filter(([, ids]) => ids.length)
        .map(([key, ids]) => groupNames[key] + " · " + ids.length)
        .join("   /   ");
    return `<div class="mailInbox">
      ${
        brief
          ? `<button class="mailDigest" data-act="mail-daily" data-id="${brief.id}" type="button">
      <strong>${!brief.read ? "● " : ""}Course mail · Morning brief</strong>
      <small>${summary}</small></button>`
          : ""
      }
      <div class="row between wrap">${btn("review", data.review ? `Review (${data.review})` : "Review course mail", "outline", "", "bell")}${btn("paste", "Paste a course email", "text")}</div></div>`;
  }
  return {
    load,
    card,
    act,
    submit,
    cleanup,
    inbox,
    briefId: () => data.daily?.id || "",
    markers,
    suggestions,
    chip,
    reviewRow,
    count: () => data.review + (data.daily && !data.daily.read ? 1 : 0),
    hasMail: () => courseItems().length > 0,
  };
}
