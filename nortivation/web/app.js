import { createFloating } from "./floating.js";
import { createOutlook } from "./outlook.js";
import { createCoach } from "./coach.js";
import { createAssistant } from "./brief.js";
import { icon } from "./icons.js";
const $ = (s) => document.querySelector(s),
  dialog = $("#dialog");
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (ch) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        ch
      ],
  );
const days = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split(
  " ",
);
const uiText = (en, zh) => (navigator.language.startsWith("zh") ? zh : en);
const pad = (n) => String(n).padStart(2, "0");
const iso = (d) => d.toISOString().slice(0, 10);
const plus = (s, n) => iso(new Date(Date.parse(s) + n * 86400000));
const index = (s) => (new Date(s).getUTCDay() + 6) % 7;
const monday = (s) => plus(s, -index(s));
const pretty = (d, opt = { month: "short", day: "numeric" }) =>
  new Date(d).toLocaleDateString("en-US", { ...opt, timeZone: "UTC" });
const minutes = (t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3));
const hour = (n) =>
  n === 24 ? "12 AM" : (n % 12 || 12) + (n < 12 ? " AM" : " PM");
const button = (
  action,
  ico = "",
  title = "",
  cls = "",
  id = "",
  label = title,
) =>
  `<button type="button" class="${cls}" data-act="${action}" data-id="${esc(id)}" aria-label="${esc(label)}" title="${esc(label)}">${ico ? icon(ico) : ""}${title}</button>`;
const link = (url, title) =>
  `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${title} ${icon("external")}</a>`;
let s,
  view = "home",
  mode = matchMedia("(max-width: 620px)").matches ? "agenda" : "week",
  filter = "Open",
  search = "",
  selected,
  today,
  now,
  live,
  draft,
  toastId,
  plan = null;
function local(stamp = Date.now() / 1000) {
  const p = Object.fromEntries(
    new Intl.DateTimeFormat("en-CA", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      timeZone: s.zone,
      hourCycle: "h23",
    })
      .formatToParts(stamp * 1000)
      .map((v) => [v.type, v.value]),
  );
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;
}
function toast(msg) {
  (dialog.open ? dialog : document.body).append($("#toast"));
  clearTimeout(toastId);
  $("#toast").textContent = msg;
  $("#toast").classList.add("show");
  toastId = setTimeout(() => $("#toast").classList.remove("show"), 4800);
}
async function api(path, body, raw = false) {
  const opts = { headers: { "X-Nortivation": "1" } };
  if (
    path === "outlook/power-automate/close" ||
    (path === "quercus/calendar-setup" && body?.action === "close")
  )
    opts.keepalive = true;
  if (body !== undefined) {
    opts.method = "POST";
    opts.body = body instanceof Blob ? body : JSON.stringify(body);
    opts.headers["Content-Type"] =
      body instanceof Blob ? "application/octet-stream" : "application/json";
  }
  const res = await fetch("/api/" + path, opts);
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw Error(
      typeof err.detail === "string"
        ? err.detail
        : res.status === 413
          ? "Use a file smaller than 6 MB."
          : "Check all fields and dates, then try again.",
    );
  }
  return raw ? res.blob() : res.json();
}
function clock() {
  now = local();
  today = now.slice(0, 10);
}

const coach = createCoach({
  api,
  button,
  esc,
  icon,
  link,
  modal,
  pretty,
  refresh,
  state: () => s,
  toast,
  today: () => today,
  editor,
  taskForm,
  startToday: async (id) => {
    if (s.focus.active) return toast("Finish the current timer first.");
    await changeTimer("start", { task: id, week: monday(today) });
    selected = today;
    showTimer();
  },
  jump: () => {
    selected = today;
    view = "calendar";
    dialog.close();
    render();
    $("#weekShelf")?.scrollIntoView({ block: "center" });
  },
});
const mail = createOutlook({
  api,
  button,
  esc,
  icon,
  link,
  local,
  modal,
  pretty,
  refresh,
  state: () => s,
  toast,
  week: () => monday(selected),
  monday,
  hue,
  settings,
});
const assistant = createAssistant({
  mailNotes: (day, index) =>
    classNotes(day, index)
      .filter((n) => n.mail)
      .map(noticeRow)
      .join(""),
  highlights: coach.highlights,
  api,
  button,
  esc,
  icon,
  link,
  local,
  modal,
  pretty,
  refresh,
  state: () => s,
  toast,
});
const floating = createFloating({
  api,
  refresh,
  state: () => s,
  week: () => monday(today),
  selection: () => chosen,
  command: changeTimer,
  home: showTimer,
  toast,
  tick,
  icon,
  duration,
});
let refreshStarted = 0;
let refreshApplied = 0;
async function refresh(force = true) {
  const ticket = ++refreshStarted;
  const [data, mailView] = await Promise.all([
    api("state"),
    api("outlook/overview", {}).catch(() => null),
  ]);
  if (ticket < refreshApplied) return;
  refreshApplied = ticket;
  const mailChanged = mail.load(mailView);
  const changed =
    mailChanged ||
    !live ||
    data.revision !== live.revision ||
    data.floating?.generation !== live.floating?.generation ||
    data.software?.status !== live.software?.status ||
    data.syncing !== live.syncing ||
    data.courseUpdates?.scanning !== live.courseUpdates?.scanning;
  if (
    s &&
    (s.ai.active !== data.ai.active ||
      s.identity?.provider !== data.identity?.provider ||
      s.identity?.label !== data.identity?.label)
  ) {
    coach.reset();
    plan = null;
    if (dialog.open && dialog.querySelector(".coachDialog")) dialog.close();
  }
  const schoolChanged =
    data.syncing !== live?.syncing ||
    data.schoolRetryAfter !== live?.schoolRetryAfter ||
    data.courseUpdates?.scanning !== live?.courseUpdates?.scanning ||
    data.courseUpdates?.checked !== live?.courseUpdates?.checked ||
    data.courseUpdates?.limited !== live?.courseUpdates?.limited ||
    data.lastSync !== live?.lastSync ||
    data.developer?.status !== live?.developer?.status ||
    data.developer?.macSync?.generation !==
      live?.developer?.macSync?.generation ||
    data.developer?.macSync?.action !== live?.developer?.macSync?.action ||
    data.schoolSync?.generation !== live?.schoolSync?.generation ||
    data.schoolSync?.action !== live?.schoolSync?.action ||
    data.schoolSync?.kind !== live?.schoolSync?.kind ||
    data.schoolSync?.setup?.id !== live?.schoolSync?.setup?.id ||
    data.schoolSync?.setup?.active !== live?.schoolSync?.setup?.active ||
    data.schoolSync?.setup?.status !== live?.schoolSync?.setup?.status ||
    data.schoolFailure?.label !== live?.schoolFailure?.label ||
    data.error !== live?.error;
  live = data;
  if (!s) {
    s = live;
    clock();
    selected = today;
  }
  s = live;
  const panel = dialog.open && dialog.querySelector(".settings .schoolPanel");
  if (panel && schoolChanged) renderSchoolPanel(panel);
  if (panel) watchCalendar();
  const prev = now;
  clock();
  if (prev && prev.slice(0, 10) !== today && selected === prev.slice(0, 10))
    selected = today;
  if (s.floating) chosen = s.focus.active?.task ?? s.floating.selected;
  floating.sync();
  if (force || changed || schoolChanged || prev !== now) {
    if (document.activeElement?.id !== "search" || force) render();
    notify();
  }
}
function renderSchoolPanel(panel) {
  const expanded = Array.from(
    panel.querySelectorAll("details[open]"),
    (el) => el.className,
  );
  const draft = panel.querySelector("#feedForm input");
  const editing = draft && document.activeElement === draft;
  const focused = panel.contains(document.activeElement)
    ? document.activeElement.dataset.act
    : null;
  panel.outerHTML = schoolStatus();
  const next = dialog.querySelector(".schoolPanel");
  if (panel.dataset.generation === next.dataset.generation) {
    for (const details of next.querySelectorAll("details"))
      if (expanded.includes(details.className)) details.open = true;
    // Keep a partially pasted link in its original field during a status refresh.
    if (draft && !calendarRequest) {
      next.querySelector("#feedForm input")?.replaceWith(draft);
      if (editing && draft.isConnected) draft.focus({ preventScroll: true });
    }
  }
  if (focused)
    Array.from(next.querySelectorAll("button"))
      .find((item) => item.dataset.act === focused)
      ?.focus({ preventScroll: true });
}
function notify() {
  if (
    !("Notification" in window) ||
    Notification.permission !== "granted" ||
    !localStorage.desktop
  )
    return;
  const items = live.alerts.filter(
    (a) => !a.localOnly && !a.read && a.at > Number(localStorage.desktop),
  );
  if (items.length) {
    const a = items[0];
    try {
      new Notification(
        items.length > 1 ? items.length + " study alerts" : a.kind,
        { body: a.course + " · " + a.title, tag: "nortivation" },
      );
      localStorage.desktop = String(a.at);
    } catch {}
  }
}
// A semester of past feed items should not hide the next deadline.
function tasks() {
  const stamp = Date.now() / 1000;
  const priority = (t) =>
    !t.due ? [2, 0] : t.due < stamp ? [1, -t.due] : [0, t.due];
  return Object.values(s.tasks).sort((a, b) => {
    const x = priority(a),
      y = priority(b);
    return x[0] - y[0] || x[1] - y[1];
  });
}
const dueDay = (t) => (t.due ? local(t.due).slice(0, 10) : "");
const open = () => tasks().filter((t) => !t.done);
function hue(code) {
  let n = [...new Set((s.term?.meetings || []).map((m) => m.code))].indexOf(
    code,
  );
  if (n < 0) {
    const custom = s.courses
      .filter((c) => !c.imported)
      .findIndex((c) => c.name === code);
    if (custom >= 0)
      n = new Set(s.term?.meetings.map((m) => m.code) || []).size + custom;
  }
  if (n < 0) n = Array.from(code).reduce((a, c) => a + c.charCodeAt(0), 0);
  return "c" + (n % 7);
}
function classes(d) {
  const t = s.term;
  if (!t || d < t.start || d > t.end || t.skip.includes(d)) return [];
  const week =
    (Date.parse(monday(d)) - Date.parse(monday(t.start))) / 604800000;
  return t.meetings
    .map((m, i) => ({ ...m, i }))
    .filter(
      (m) =>
        m.day === index(d) && (m.repeat === 1 || m.repeat === 2 + (week % 2)),
    )
    .sort((a, b) => a.start.localeCompare(b.start));
}
let chosen = "",
  writingTimer = false;
function duration(ms) {
  const n = Math.floor(Math.max(0, ms) / 1000);
  return [Math.floor(n / 3600), Math.floor(n / 60) % 60, n % 60]
    .map(pad)
    .join(":");
}
function totalHours(minutes) {
  return Math.floor(minutes / 60) + "h " + (minutes % 60) + "m";
}
function clockValue(mins) {
  return pad(Math.floor(mins / 60)) + ":" + pad(mins % 60);
}
function taskName(item) {
  return s.tasks[item.task]?.title || item.title;
}
function spanText(start) {
  const end = plus(start, 6);
  const date = (d) =>
    pretty(d, {
      day: "numeric",
      month: "short",
      ...(start.slice(0, 4) !== end.slice(0, 4) ? { year: "numeric" } : {}),
    });
  return (
    date(start) +
    " – " +
    (end.slice(0, 7) === start.slice(0, 7)
      ? Number(end.slice(-2))
      : date(end)) +
    (end.slice(0, 4) === start.slice(0, 4) ? ", " + end.slice(0, 4) : "")
  );
}
function withinWeek(t, w) {
  return s.taskWeeks[t.id]?.includes(w) === true;
}
function importance(t) {
  return t.priority === "High" ? 1 : t.priority === "Low" ? -1 : 0;
}
function weekTasks(w) {
  return tasks()
    .filter((t) => withinWeek(t, w))
    .sort(
      (a, b) =>
        Number(a.done) - Number(b.done) || importance(b) - importance(a),
    );
}
// A displayed week is always Monday through Sunday in the campus time zone.
function semester(w) {
  return [s.term, ...s.termDates].find(
    (t) => t && monday(t.start) <= w && w <= monday(t.end),
  );
}
function weekNumber(w) {
  const t = semester(w);
  if (!t) return s.term || s.termDates.length ? "Break" : "Set term";
  const n = 1 + (Date.parse(w) - Date.parse(monday(t.start))) / 604800000;
  const suffix =
    n % 100 >= 11 && n % 100 <= 13
      ? "th"
      : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th";
  return n + suffix + " week";
}
function weekSwitch(w) {
  return `<div class="weekSwitch row" role="group" aria-label="Term week">
 ${button("todoBack", "left", "", "outline", "", "Previous to-do week")}
 ${button("termDates", "", weekNumber(w), "outline weekBadge", "", weekNumber(w) + " · Term dates")}
 ${button("todoForward", "right", "", "outline", "", "Next to-do week")}</div>`;
}
function termDates(edit = false) {
  const w = monday(selected),
    t = semester(w);
  const periods = [s.term, ...s.termDates]
    .filter(Boolean)
    .sort((a, b) => a.start.localeCompare(b.start));
  const active = s.term,
    editing = edit && t && t !== active ? t : null;
  modal(
    "Term weeks",
    `<p>${esc(spanText(w))}${t ? " · " + esc(t.name) + " · " + weekNumber(w) : ""}</p>
 ${periods.map((p) => `<button class="termJump outline" data-act="goTerm" data-id="${p.start}"><b>${esc(p.name)}</b><span>${p.start} – ${p.end}</span>${icon("arrow")}</button>`).join("")}
 <p>The week containing the first day is week 1. Each Monday starts a new week, including reading week.</p>
 ${active && t === active ? button("edit", "edit", "Edit timetable dates", "outline") : t && !editing ? button("changePeriod", "edit", "Edit term dates", "outline") : ""}
 <h3>${editing ? "Edit term dates" : periods.length ? "Add another term" : "Set your term"}</h3>
 <form id="datesForm" data-previous="${editing?.start || ""}"><label>Term name<input name="name" required maxlength="60" placeholder="e.g. Winter term" value="${editing ? esc(editing.name) : periods.length ? "" : "My term"}"></label>
 <div class="effortFields"><label>First day<input type="date" name="start" min="1971-01-01" max="2099-12-31" required value="${editing?.start || (t ? "" : selected)}"></label><label>Last day<input type="date" name="end" min="1971-01-01" max="2099-12-31" required value="${editing?.end || (t ? "" : plus(selected, 90))}"></label></div>
 <small>${active ? "Additional dates only set week numbers. Upload that term’s PDF when you need its classes." : "You can also set these dates when you upload your timetable."}</small>
 <button class="primary">Save term dates</button></form>`,
  );
}
function planDuration(n) {
  const h = Math.floor(n / 60),
    m = n % 60;
  return h && m ? h + "h " + m + "m" : m ? m + "m" : h + "h";
}
function manualBlocks(day) {
  return tasks()
    .filter((t) => t.block?.day === day)
    .map((t) => ({ ...t.block, code: t.course, task: t }));
}
function generatedBlocks(day, manual) {
  const saved = s.weekPlans[monday(day)];
  if (!saved) return [];
  const fixed = [...manual, ...classes(day)];
  return saved.slots
    .filter((b) => {
      if (b.day !== day) return false;
      const t = s.tasks[b.task];
      if (!t) return false;
      if (day + "T" + b.start <= now) return true;
      if (
        t.done ||
        !withinWeek(t, monday(day)) ||
        (t.due && local(t.due) < day + "T" + b.end)
      )
        return false;
      return !fixed.some((m) => m.start < b.end && m.end > b.start);
    })
    .map((b) => ({
      ...b,
      generated: true,
      task: s.tasks[b.task],
      code: s.tasks[b.task].course,
    }));
}
function unscheduled(w, items) {
  const spent = new Map();
  const record = (task, ms) => spent.set(task, (spent.get(task) || 0) + ms);
  for (const i of s.focus.history) record(i.task, i.duration);
  const a = s.focus.active;
  if (a?.since != null)
    record(
      a.task,
      Math.max(0, floating.elapsed() - s.floating.accumulatedElapsedMs),
    );
  const result = [];
  for (const t of weekTasks(w)) {
    if (t.done || (t.block && !t.estimatedHours)) continue;
    let left =
      Math.max(1, Math.round((t.estimatedHours || 1) * 60)) -
      Math.floor((spent.get(t.id) || 0) / 60000);
    const fixed = t.block && t.block.day < w ? [t.block] : [];
    for (const b of [...items.filter((i) => i.task.id === t.id), ...fixed]) {
      const end = b.day + "T" + b.end;
      if (end <= now || (t.due && end > local(t.due))) continue;
      left -=
        minutes(b.end) -
        minutes(b.day + "T" + b.start < now ? now.slice(-5) : b.start);
    }
    if (left > 0)
      result.push({
        id: t.id,
        title: t.title,
        minutes: left,
        late: t.due && local(t.due) <= now,
      });
  }
  return result;
}
function planCell(day, i, items, budget) {
  const used = items.reduce(
    (sum, x) => sum + minutes(x.end) - minutes(x.start),
    0,
  );
  const label = days[i].slice(0, 3);
  const content = items
    .map(
      (b) =>
        `<button type="button" data-act="task" data-id="${esc(b.task.id)}" class="slotCard ${hue(b.code)} ${b.task.done ? "finished" : ""}" title="${esc(b.code + " · " + b.task.title)}"><span>${b.start} – ${b.end}${b.generated ? "" : " · Fixed"}</span><b>${esc(b.task.title)}</b></button>`,
    )
    .join("");
  return `<div class="planDay ${today === day ? "isToday" : ""}"><div class="dayLoad">
 <div class="row between"><b>${label} ${Number(day.slice(-2))}</b><span>${planDuration(used)} / ${planDuration(budget)}</span></div>
 <div class="loadLine"><div style="width:${Math.min(100, (100 * used) / (budget || 1))}%"></div></div></div>
 <div class="planItems">${content || `<span>${day < today ? "Past day" : budget ? "No blocks planned" : "Day off"}</span>`}</div></div>`;
}
function weeklyBoard(w) {
  const saved = s.weekPlans[w],
    past = w < monday(today),
    limits = saved?.limits || s.weekLimits;
  const dates = days.map((_, i) => plus(w, i));
  const daily = dates.map(blocks),
    missing = past ? [] : unscheduled(w, daily.flat());
  const extra = missing.reduce((n, t) => n + t.minutes, 0);
  const zone = esc(s.zone.split("/").at(-1).replaceAll("_", " "));
  const hint = past
    ? saved
      ? "Saved plan · " + esc(saved.created.replace("T", " "))
      : "No saved plan for this week."
    : zone + " time · Up to 60 min focus + 15 min break";
  const action = past
    ? button("today", "calendar", "This week", "outline")
    : button("limits", "clock", "Availability", "outline") +
      button(
        "buildWeek",
        "calendar",
        saved ? "Regenerate plan" : "Generate plan",
        "primary",
      );
  const collapsed =
    localStorage.planCollapsed === "1" ||
    (!saved && localStorage.planCollapsed !== "0");
  return `<div class="planTop row between wrap">
 <div class="row wrap planTitle"><h2 class="row">${icon("plan")}Study plan</h2>
 <div class="row weekPicker">${button("planBack", "left", "", "outline", "", "Previous plan week")}
 <label>Starting<input type="date" id="planDate" aria-label="Choose any date for the study week" min="1970-01-01" max="2099-12-31" value="${w}"></label>
 ${button("planForward", "right", "", "outline", "", "Next plan week")}</div></div>
 <div class="row planButtons">${button("plan", "plan", uiText("AI planner", "AI 学习计划"), "text")}${action}<button type="button" data-act="collapsePlan" aria-label="${collapsed ? "Expand" : "Collapse"} study plan" aria-expanded="${!collapsed}" class="foldPlan">${icon("right")}</button></div></div>
 <div class="planBody" ${collapsed ? "hidden" : ""}>
 <div class="planNote row between wrap"><span>${esc(spanText(w))}${!past && saved ? " · Saved locally" : ""}</span><span>${hint}</span></div>
 ${extra ? `<div class="needsTime"><b>${planDuration(extra)} still to schedule</b><span>${missing.map((t) => `<button data-act="task" data-id="${esc(t.id)}">${esc(t.title)} · ${planDuration(t.minutes)}${t.late ? " (overdue)" : ""}</button>`).join(" ")}${missing.some((t) => t.late) ? " Review overdue deadlines." : saved ? " Adjust availability or regenerate." : ""}</span></div>` : ""}
 <div class="planGrid">${dates.map((d, i) => planCell(d, i, daily[i], limits.daily[i])).join("")}</div></div>`;
}
function availability() {
  const w = monday(selected),
    v = s.weekPlans[w]?.limits || s.weekLimits;
  modal(
    "Study availability",
    `<p>${esc(spanText(w))} · ${esc(s.zone)}</p>
 <form id="limitsForm" data-week="${w}">
 <div class="effortFields"><label>Start after<input name="start" type="time" value="${v.start}" required></label>
 <label>Finish by<input name="end" type="time" value="${v.end}" required></label></div>
 <h3>Study hours per day</h3><div class="dayBudgets">${days.map((d, i) => `<label>${d.slice(0, 3)}<input name="day${i}" type="number" required min="0" max="12" step="0.25" value="${v.daily[i] / 60}"></label>`).join("")}</div>
 <small>Use 0 for a day off. Classes and fixed tasks stay in place. Each task without an estimate gets one hour unless you already scheduled it.</small>
 <small>These hours become the default for new weeks. Other saved plans stay unchanged.</small>
 <button class="primary">${icon("calendar")}Save &amp; generate plan</button>
 ${s.weekPlans[w]?.slots.some((b) => b.day + "T" + b.start > now) ? button("clearWeek", "", "Clear upcoming study blocks", "danger", w) : ""}</form>`,
  );
}
async function makeWeek(week, limits) {
  const result = await api("week-plan", { week, limits });
  if (dialog.open) dialog.close();
  localStorage.planCollapsed = "0";
  await refresh();
  const n = result.slots.length;
  if (!n && !result.missing.length && !weekTasks(week).some((t) => !t.done)) {
    $("#weekShelf").scrollIntoView({ block: "nearest" });
    return toast("Pick a suggestion or add a task for this week first.");
  }
  toast(
    result.missing.length
      ? "Plan saved. Some tasks still need time."
      : "Plan saved for " + spanText(week),
  );
}

function blocks(day) {
  const manual = manualBlocks(day);
  return [...manual, ...generatedBlocks(day, manual)].sort((a, b) =>
    a.start.localeCompare(b.start),
  );
}
function schedule(day) {
  return [
    ...classes(day).map((m) => ({
      ...m,
      dayKey: day,
      notes: classNotes(day, m.i),
    })),
    ...blocks(day),
  ].sort((a, b) => a.start.localeCompare(b.start));
}
function overview(w) {
  const todo = weekTasks(w),
    done = todo.filter((t) => t.done).length;
  const week = days.map((_, i) => plus(w, i));
  const countTime = (list) =>
    list.reduce((n, m) => n + minutes(m.end) - minutes(m.start), 0);
  const courses = week.flatMap(classes),
    planned = week.flatMap(blocks);
  $("#metrics").innerHTML =
    `<div>${icon("calendar")}<span>Class time</span><b>${totalHours(countTime(courses))}</b></div><div>${icon("clock")}<span>Planned tasks</span><b>${totalHours(countTime(planned))}</b></div><div>${icon("timer")}<span>Time studied</span><b id="weekTime">00:00:00</b></div><div>${icon("list")}<span>Open this week</span><b>${todo.length - done}</b></div>`;
}
function weekSuggestions(w) {
  const term = s.term,
    courseIds = new Set(s.courseUpdates?.courseIds || []);
  const end = plus(w, 6);
  return open().filter((t) => {
    if (t.source !== "Canvas" || withinWeek(t, w) || t.submitted) return false;
    const due = dueDay(t);
    if (due ? due < w || due > end : t.week !== w) return false;
    // Without a saved timetable only an explicit deadline identifies the week.
    if (!term?.meetings.length) return !!due;
    const cid = /^canvas-(\d+)-/.exec(t.id)?.[1];
    return (
      courseIds.has(Number(cid)) &&
      w <= term.end &&
      end >= term.start &&
      (!due || (term.start <= due && due <= term.end))
    );
  });
}

function weekChip(t, suggestion) {
  const deadline = t.due
    ? "Due " +
      pretty(
        dueDay(t),
        monday(dueDay(t)) === monday(selected)
          ? { weekday: "short" }
          : undefined,
      ) +
      " " +
      local(t.due).slice(-5)
    : t.block
      ? pretty(t.block.day) + " " + t.block.start
      : t.source === "Canvas"
        ? "No deadline"
        : "";
  const meta = [t.course, deadline].filter(Boolean).join(" · ");
  const text = `<span class="pickLabel"><b>${esc(t.title)}</b><small><span>${esc(t.course)}</span>${deadline ? " · " + esc(deadline) : ""}${suggestion ? " · Quercus" : ""}</small></span>`;
  const label = esc(t.title + " · " + meta);
  if (suggestion)
    return `<button type="button" class="pickChip suggested ${hue(t.course)}" data-act="pickWeek" data-id="${esc(t.id)}" title="Add to this week · ${label}" aria-label="Add to this week · ${label}">${icon("plus")}${text}</button>`;
  return `<div class="pickChip mine ${hue(t.course)} ${t.done ? "pickedDone" : ""}">
    <button type="button" data-act="toggle" data-id="${esc(t.id)}" class="pickCheck" aria-label="${t.done ? "Reopen" : "Complete"} ${esc(t.title)}" ${t.submitted ? "disabled" : ""}>${t.done ? icon("check") : ""}</button>
    <button type="button" class="pickOpen" data-act="task" data-id="${esc(t.id)}" title="${label}">${text}</button>
    ${button("unpickWeek", "close", "", "pickRemove", t.id, "Remove from this week · " + t.title)}
  </div>`;
}

const weekMarkup = new WeakMap();
function weekShelf(w) {
  const recommendations = mail.suggestions(w, weekSuggestions(w)),
    mine = weekTasks(w);
  if (!$("#weekShelf")) {
    $("#assignmentTools").insertAdjacentHTML(
      "afterbegin",
      `<section class="card" id="weekShelf" aria-label="Weekly tasks">
    <section aria-labelledby="recTitle">
      <div class="pickHead row between wrap"><h3 id="recTitle" class="row">${icon("plan")}<span id="recLabel">Quercus suggestions</span> <small id="recCount"></small></h3><span id="recWeek"></span></div>
      <div id="suggestedTasks" class="pickList"></div>
    </section>
    <section aria-labelledby="myWeekTitle">
      <div class="pickHead row between wrap"><h3 id="myWeekTitle" class="row">${icon("tasks")}My tasks <small id="myCount"></small></h3>
      </div>
      <div id="myWeekTasks" class="pickList"></div>
    </section></section>`,
    );
  }
  const shelf = $("#weekShelf");
  const newWeek = shelf.dataset.week !== w;
  shelf.dataset.week = w;
  $("#recTitle").parentElement.parentElement.hidden = !recommendations.length;
  $("#recWeek").textContent = spanText(w);
  $("#recLabel").textContent = mail.hasMail()
    ? "Study suggestions"
    : "Quercus suggestions";
  $("#recCount").textContent = recommendations.length;
  $("#myCount").textContent = mine.length;
  for (const [el, list, isSuggestion, msg] of [
    [$("#suggestedTasks"), recommendations, true, ""],
    [
      $("#myWeekTasks"),
      mine,
      false,
      uiText(
        "Use Add task to get started.",
        "点击上方的「添加」开始记录任务。",
      ),
    ],
  ]) {
    const content =
      list
        .map((t) => (t.mail ? mail.chip(t.mail) : weekChip(t, isSuggestion)))
        .join("") || `<p class="pickEmpty">${msg}</p>`;
    if (weekMarkup.get(el) !== content) {
      el.innerHTML = content;
      weekMarkup.set(el, content);
    }
    if (newWeek) el.scrollTop = 0;
  }
}

function focusPicker() {
  if (s.focus.active) return;
  const w = monday(selected);
  modal(
    "Search this week",
    `<div id="focusChooser">
    <div class="focusQuery">${icon("search")}<input type="search" id="focusQuery" aria-label="Search this week's tasks" placeholder="Search tasks or courses" autocomplete="off" autofocus></div>
    <div class="row wrap between focusFilters"><small>${esc(spanText(w))}</small><small id="focusCount" role="status"></small></div>
    <div id="focusMatches" role="group" aria-label="Tasks in your week"></div>
    </div>`,
  );
  const picker = $("#focusChooser"),
    input = $("#focusQuery"),
    results = $("#focusMatches");
  const fold = (value) =>
    value
      .normalize("NFKC")
      .toLowerCase()
      .replace(/[^\p{L}\p{N}]/gu, "");
  function draw() {
    const terms = input.value.trim().split(/\s+/).map(fold).filter(Boolean);
    const items = [
      ...weekTasks(w).filter((t) => !t.done),
      { id: "", title: "General study", course: "No task" },
    ];
    const rows = items.filter((t) => {
      const key = fold(t.title + " " + t.course);
      return terms.every((part) => key.includes(part));
    });
    $("#focusCount").textContent =
      rows.length + (rows.length === 1 ? " task" : " tasks");
    results.innerHTML =
      rows
        .map(
          (
            t,
          ) => `<button type="button" data-choice="${esc(t.id)}" aria-pressed="${t.id === chosen}">
        <span><b>${esc(t.title)}</b><small>${esc(t.course)}${t.due ? " · Due " + pretty(dueDay(t)) : ""}</small></span>${icon(t.id === chosen ? "check" : "right")}</button>`,
        )
        .join("") ||
      `<p class="noFocusMatch">${items.length ? "No matching tasks this week." : "No open tasks. Add one under Study plan."}</p>`;
    results.scrollTop = 0;
  }
  picker.onclick = (e) => {
    const btn = e.target.closest("[data-choice]");
    if (!btn) return;
    const id = btn.dataset.choice,
      t = s.tasks[id];
    if (
      s.focus.active ||
      (id && (!t || t.done || !withinWeek(t, w))) ||
      w !== monday(selected)
    ) {
      dialog.close();
      return toast("Your week changed. Please choose again.");
    }
    chosen = id;
    dialog.close();
    focusPanel();
    $("#focusTask").focus({ preventScroll: true });
    floating.select(id).catch((err) => toast(err.message));
  };
  input.oninput = draw;
  picker.onkeydown = (e) => {
    if (e.isComposing || (e.target !== input && !results.contains(e.target)))
      return;
    const buttons = Array.from(results.querySelectorAll("button"));
    if (e.key === "Enter" && e.target === input) {
      e.preventDefault();
      buttons[0]?.click();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const i = buttons.indexOf(e.target);
      if (i === -1) buttons.at(e.key === "ArrowDown" ? 0 : -1)?.focus();
      else (buttons[i + (e.key === "ArrowDown" ? 1 : -1)] || input).focus();
    }
  };
  draw();
  input.focus();
}
function showTimer() {
  if (dialog.open) dialog.close();
  view = "home";
  render();
  $("#timer").scrollIntoView({ block: "nearest" });
}
function focusPanel() {
  if (view !== "home") return;
  const month = Number(today.slice(5, 7));
  $("#timer").dataset.season = [
    "winter",
    "spring",
    "summer",
    "autumn",
    "winter",
  ][Math.floor(month / 3)];
  const a = s.focus.active,
    running = a?.since != null;
  const current = weekTasks(monday(selected)).filter((t) => !t.done);
  if (a) chosen = a.task;
  else if (!current.some((t) => t.id === chosen)) chosen = "";
  const task = s.tasks[chosen];
  const label = task ? `${task.title} · ${task.course}` : "General study";
  const controls = a
    ? `<div class="currentFocus" title="${esc(label)}">${icon("timer")}<span>${esc(label)}</span></div>`
    : `<div class="chooseFocus">
      <button type="button" class="focusSearch" data-act="focusPicker" title="Search this week's tasks" aria-label="Search this week's tasks" aria-haspopup="dialog">${icon("search")}</button>
      <select id="focusTask" aria-label="Select task to time" title="${esc(label)}"><option value="">General study</option>
      ${current.map((t) => `<option value="${esc(t.id)}" ${t.id === chosen ? "selected" : ""}>${esc(t.title)} · ${esc(t.course)}</option>`).join("")}</select></div>`;
  $("#timer").className = "card" + (running ? " running" : "");
  $("#timer").innerHTML =
    `<div class="scene"></div><div class="row between"><h2 class="row">${icon("timer")}Focus timer</h2><div class="row">${button("history", "clock", "History", "historyBtn")}${s.floating?.prefs.enabled ? button("openFloating", "floating", "", "historyBtn floatToggle", "", "Open floating timer") : ""}</div></div>
    <div class="watch"><span id="digits" role="timer">00:00:00</span><span class="status">${running ? "Running · continues when you close the tab" : a ? "Paused" : current.length ? "Pick a task for " + esc(spanText(monday(selected))) : "Start now or add a task to this week"}</span></div>
    <div class="focusActions">${controls}${a ? button(running ? "pause" : "resume", running ? "pause" : "play", running ? "Pause" : "Resume", "primary") + button("finish", "check", "Finish", "outline") : button("start", "play", "Start", "primary")}</div>
    <div class="focusFooter"><span id="taskTime"></span><span>Total <b id="totalTime"></b></span></div>`;
  tick();
}
// Cache saved intervals until a transaction or a change of week invalidates them.
// Animation ticks touch only the active interval and visible counters.
let savedTime;
function totals() {
  const range = weekBounds(monday(selected));
  if (savedTime?.range === range && savedTime.history === s.focus.history)
    return savedTime;
  let total = 0,
    week = 0;
  const amounts = new Map();
  for (const i of s.focus.history) {
    total += i.duration;
    amounts.set(i.task, (amounts.get(i.task) || 0) + i.duration);
    week += overlap(i.since, i.duration, range);
  }
  savedTime = { history: s.focus.history, range, total, week, amounts };
  return savedTime;
}
function overlap(start, ms, range) {
  return Math.max(
    0,
    Math.min(start + ms, range[1]) - Math.max(start, range[0]),
  );
}
function tick() {
  if (!s) return;
  const elapsed = floating.elapsed();
  floating.clock(elapsed);
  if (!$("#digits") && !$("#weekTime") && !$("#results")) return;
  const a = s.focus.active,
    stats = totals();
  const current =
    a?.since == null
      ? 0
      : Math.max(0, elapsed - s.floating.accumulatedElapsedMs);
  const total = stats.total + current;
  const week =
    stats.week + (current ? overlap(a.since, current, stats.range) : 0);
  const spent = (id) =>
    (stats.amounts.get(id) || 0) + (a?.task === id ? current : 0);
  const picked = spent(chosen);
  const set = (node, value) => {
    if (node && node.textContent !== value) node.textContent = value;
  };
  set($("#digits"), duration(elapsed));
  set($("#weekTime"), duration(week));
  set($("#totalTime"), duration(total));
  const targetHours = s.tasks[chosen]?.estimatedHours;
  set(
    $("#taskTime"),
    (chosen ? "On task  " : "General  ") +
      duration(picked) +
      (targetHours ? " / " + targetHours + "h" : ""),
  );
  $$("[data-spent]").forEach((el) =>
    set(el, duration(spent(el.dataset.spent))),
  );
}
let bounds;
function weekBounds(w) {
  const key = w + s.zone;
  if (bounds?.key !== key) {
    const midnight = (d) => {
      const wanted = Date.parse(d + "T00:00Z");
      let candidate = wanted;
      for (let j = 0; j < 3; j++)
        candidate += wanted - Date.parse(local(candidate / 1000) + "Z");
      return candidate;
    };
    bounds = { key, values: [midnight(w), midnight(plus(w, 7))] };
  }
  return bounds.values;
}
async function changeTimer(action, payload = {}) {
  if (writingTimer) return;
  writingTimer = true;
  try {
    if (action === "start") floating.beforeStart();
    await api("focus/" + action, { version: s.focus.version, ...payload });
    if (action === "start") chosen = payload.task;
    floating.changed(action === "start");
  } finally {
    writingTimer = false;
    await refresh();
  }
}
function savedByCourse() {
  if (!s.focus.history.length) return "";
  const courses = new Map();
  for (const row of s.focus.history) {
    const course =
      row.course ||
      s.tasks[row.task]?.course ||
      (row.task ? "Other tasks" : "General study");
    courses.set(course, (courses.get(course) || 0) + row.duration);
  }
  return `<details class="courseTime"><summary>Time studied by course · saved intervals</summary>
    ${Array.from(courses)
      .sort((a, b) => b[1] - a[1])
      .map(
        ([name, ms]) =>
          `<div class="row between"><span>${esc(name)}</span><b>${duration(ms)}</b></div>`,
      )
      .join("")}
  </details>`;
}
function studyHistory() {
  modal(
    "Study history",
    `<p>Each pause or finish saves one interval. Times are shown in ${esc(s.zone)}.</p>${savedByCourse()}${s.focus.history.map((i) => `<div class="logRow"><div><b>${esc(taskName(i))}</b><small>${local(i.since / 1000).replace("T", " · ")}</small></div><b>${duration(i.duration)}</b>${button("editTime", "edit", "", "square", i.id, "Edit duration")}${button("deleteTime", "trash", "", "square", i.id, "Delete interval")}</div>`).join("") || '<p class="muted">No saved intervals yet.</p>'}`,
  );
}
function editTime(id) {
  const i = s.focus.history.find((r) => r.id === id);
  if (!i) return studyHistory();
  modal(
    "Edit study time",
    `<p>${esc(taskName(i))} · ${local(i.since / 1000).replace("T", " ")}</p><form id="editTimeForm" data-id="${i.id}"><label>Duration (HH:MM:SS)<input name="duration" pattern="[0-9]{1,3}:[0-5][0-9]:[0-5][0-9]" required value="${duration(i.duration)}"></label><button class="primary">Save time</button></form>`,
  );
}
// Keep the forms mounted so that syncing and timer clicks never erase a draft.
function effortFields(task) {
  const hours = task?.estimatedHours ?? "";
  const priority = task?.priority || "Normal";
  return `<div class="effortFields">
 <label>Estimated hours<input name="estimatedHours" type="number" inputmode="decimal" min="0.01" max="10000" step="0.01" placeholder="Optional" value="${esc(hours)}"></label>
 <label>Priority<select name="priority">${["Low", "Normal", "High"].map((p) => `<option ${priority === p ? "selected" : ""}>${p}</option>`).join("")}</select></label>
 </div><details class="coachWeight" ${task?.weight != null ? "open" : ""}><summary>Course weight (optional)</summary><label>Worth % of final mark<input name="weight" type="number" min="0" max="100" step="any" value="${esc(task?.weight)}"></label></details>`;
}
function readEffort(fields) {
  return {
    priority: fields.priority,
    weight: fields.weight ? Number(fields.weight) : null,
    estimatedHours: fields.estimatedHours
      ? Number(fields.estimatedHours)
      : null,
  };
}
function chooseCourse(name) {
  const picker = $("#assignCourse");
  picker.value = name;
  for (const b of $$(".courseName")) {
    b.setAttribute("aria-pressed", String(b.dataset.id === picker.value));
  }
}
function updateDeadlineMode() {
  const due = $("#assignDue");
  const off = due.disabled;
  $('[data-act="noDeadline"]').textContent = off
    ? "Set deadline"
    : "No deadline";
  $('[data-act="noDeadline"]').setAttribute(
    "aria-label",
    off ? "Set deadline" : "No deadline",
  );
  $('[data-act="noDeadline"]').title = off ? "Set deadline" : "No deadline";
  due.hidden = off;
  $("#noDeadlineNote").hidden = !off;
}
function setupCourses() {
  if (!$("#assignmentTools")) {
    $("#content").insertAdjacentHTML(
      "afterend",
      `<section id="assignmentTools" aria-label="Assignments and courses">
 <details class="card assignmentCard"><summary id="addHeading">${uiText("Add a course assignment", "添加课程作业")}</summary>
 <form id="assignmentForm">
 <div class="fieldGroup"><div class="row between"><label for="assignCourse">Course</label>${button("newCourse", "plus", "New course", "text")}</div><select id="assignCourse" name="course"></select></div>
 <label>Assignment name<input type="text" required id="assignTitle" name="title" maxlength="200" autocomplete="off" placeholder="e.g. Problem set 2"></label>
 <div class="fieldGroup"><div class="row between"><label for="assignDue">Deadline · <span id="assignZone"></span></label>${button("noDeadline", "", "No deadline", "text")}</div><input id="assignDue" type="datetime-local" name="due" min="1971-01-01T00:00" max="2099-12-31T23:59"><small id="noDeadlineNote" hidden>Goes in this week’s to-do list.</small></div>
 ${effortFields({ estimatedHours: 2 })}
 <button class="primary">${icon("plus")}Add assignment</button>
 </form>
 </details>
 <section class="card coursesCard" aria-labelledby="myCourses">
 <div class="row between"><h2 id="myCourses">Your courses</h2><span id="courseCount"></span></div>
 <div id="courseList"></div>
 <form id="courseForm"><input type="text" name="name" id="courseName" required maxlength="60" placeholder="Add course or project" aria-label="Course or project name" autocomplete="off"><button class="outline" title="Add course or project" aria-label="Add course or project">${icon("plus")}</button></form>
 </section></section>`,
    );
  }
  const picker = $("#assignCourse"),
    due = $("#assignDue");
  $("#assignZone").textContent = s.zone.split("/").at(-1).replaceAll("_", " ");
  if (!due.dataset.edited && due.dataset.date !== selected) {
    due.value = selected + "T23:59";
    due.dataset.date = selected;
  }
  updateDeadlineMode();
  const key = JSON.stringify(s.courses);
  if (picker.dataset.key === key) return;
  const previous = picker.value,
    initialized = picker.dataset.key != null;
  picker.dataset.key = key;
  const names = s.courses.map((c) => c.name);
  picker.innerHTML =
    names.map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("") +
    '<option value="">Personal · no course</option>';
  $("#courseCount").textContent = names.length;
  $("#courseList").innerHTML =
    s.courses
      .map((c) => {
        const n = c.name;
        return `<div class="courseTag ${hue(n)}">
  ${button("chooseCourse", "", esc(n), "courseName", n, "Use " + n)}
  ${c.imported ? "" : button("renameCourse", "edit", "", "editCourse", n, "Rename " + n)}
  ${button("removeCourse", "", "Remove", "removeCourse", n, "Remove " + n)}
  </div>`;
      })
      .join("") ||
    "<small>Upload a timetable or add a course or project here. You can also use Personal.</small>";
  chooseCourse(
    initialized && (previous === "" || names.includes(previous))
      ? previous
      : names[0] || "",
  );
}
function openAssignment(name) {
  if (dialog.open) dialog.close();
  if (name != null) chooseCourse(name);
  $(".assignmentCard").open = true;
  $(".assignmentCard").scrollIntoView({ block: "nearest" });
  $("#assignTitle").focus({ preventScroll: true });
}
async function courseAction(action, name) {
  if (action === "chooseCourse") return openAssignment(name);
  if (action === "renameCourse") {
    return modal(
      "Rename course or project",
      `<p>Personal tasks labelled ${esc(name)} will use the new name.</p><form id="renameForm" data-previous="${esc(name)}"><label>New name<input name="name" autofocus required maxlength="60" value="${esc(name)}"></label><button class="primary">Save name</button></form>`,
    );
  }
  if (
    !confirm(
      "Remove " +
        name +
        " from the course list? Classes, tasks and study time will stay.",
    )
  )
    return;
  await api("courses/remove", { name });
  await refresh();
  toast("Removed from the list. Add the same name to restore it.");
}
async function saveCourse(form, fields) {
  const rename = form.id === "renameForm";
  if (!fields.name.trim()) throw Error("Enter a course or project name.");
  const name = await api("courses/" + (rename ? "rename" : "add"), {
    name: fields.name,
    previous: form.dataset.previous,
  });
  if (rename) dialog.close();
  else form.reset();
  await refresh();
  chooseCourse(name);
  if (!rename) openAssignment(name);
  toast(rename ? "Name saved" : "Course selected. Enter an assignment name.");
}
async function submitAssignment(form, fields) {
  const title = fields.title.trim();
  if (!title) throw Error("Give your assignment a name.");
  await api("tasks", {
    title,
    course: fields.course || "Personal",
    due: fields.due || null,
    week: monday(selected),
    ...readEffort(fields),
  });
  if (fields.due) selected = fields.due.slice(0, 10);
  plan = null;
  form.elements.title.value = "";
  form.elements.due.disabled = false;
  delete form.elements.due.dataset.edited;
  delete form.elements.due.dataset.date;
  form.elements.estimatedHours.value = "2";
  form.elements.priority.value = "Normal";
  form.elements.weight.value = "";
  await refresh();
  if (matchMedia("(max-width: 940px)").matches) {
    $(".weekly").scrollIntoView({ block: "start" });
  } else $("#assignTitle").focus({ preventScroll: true });
  toast(
    fields.due
      ? "Added to the calendar and weekly to-do."
      : "Added to this week without a deadline.",
  );
}

// Today always uses the campus clock, even while a different week is bookmarked.
function todayHeading() {
  const month = Number(today.slice(5, 7));
  const day = Number(today.slice(-2));
  return `${uiText(pretty(today, { month: "long", day: "numeric" }), month + "月" + day + "日")} <span>${uiText(days[index(today)], "星期" + "一二三四五六日"[index(today)])}</span>`;
}

function homeAgenda() {
  const items = schedule(today).filter((m) => !m.task?.done);
  const time = now.slice(-5);
  const live = items.filter((m) => m.end > time);
  const past = items.filter((m) => m.end <= time);
  const rows = live
    .map((m, i) => {
      const soon = minutes(m.start) - minutes(time);
      const caption =
        soon <= 0
          ? uiText("Now", "进行中")
          : i === 0
            ? uiText("Next up", "接下来")
            : "";
      const note =
        m.notes?.find((n) => markerStyle(n) === "change") || m.notes?.[0];
      const info =
        note && !note.review && !note.stale && markerStyle(note) === "change";
      const place = info ? uiText("See update", "查看变更") : m.room;
      return `<div class="dayItem">
      <button class="dayLine ${m.task ? "personal" : hue(m.code)}" data-act="${m.task ? "task" : "meeting"}" data-id="${esc(m.task?.id ?? m.i)}" data-date="${today}">
      <span class="dayTime"><b>${m.start}</b><small>${m.end}</small></span>
      <span class="dayClass"><b>${esc(m.task?.title || m.code)}</b><small>${esc(m.task?.course || m.section || uiText("Class", "课程"))}</small></span>
      <span class="dayLocation">${place && !info ? icon("pin") : ""}${esc(place)}${badge(m.notes || [])}</span>
      </button>
      ${caption ? `<span class="nextLabel">${caption}${soon > 0 && soon < 60 ? uiText(" · in " + soon + " min", " · " + soon + " 分钟后") : ""}</span>` : ""}
      ${note ? `<button class="dayChange ${markerStyle(note)}" data-act="${note.mail ? "mail-detail" : "notice"}" data-id="${esc(note.id)}">${icon("bell")}<span>${esc(note.stale || note.review ? markerName(note) : note.excerpt || note.title || note.kind)}</span>${icon("right")}</button>` : ""}
    </div>`;
    })
    .join("");
  const setup = !s.term?.meetings.length
    ? `<div class="daySetup"><p>${uiText("See your classes and room changes here.", "添加课表后，这里会显示上课时间和教室变更。")}</p><div class="row wrap">${button("import", "upload", uiText("Import timetable", "导入课表"), "soft")}${button("edit", "edit", uiText("Enter classes", "手动添加课程"), "text")}</div></div>`
    : "";
  return `<section class="card dayCard" aria-labelledby="agendaTitle">
  <div class="row between"><h2 id="agendaTitle">${uiText("Today’s schedule", "今日安排")}</h2>${button("calendar", "right", uiText("View week", "本周课表"), "dayLink", "current")}</div>
  ${noteChips(today)}
  ${rows || setup ? "" : `<p class="dayEmpty">${past.length ? uiText("That’s everything for today.", "今天的安排已结束。") : uiText("No classes or study blocks today.", "今天没有课程或学习安排。")}</p>`}
  ${rows}${setup}
  ${past.length ? `<details id="earlier" ${$("#earlier")?.open ? "open" : ""}><summary>${uiText("Earlier today", "今天早些时候")} (${past.length})</summary>${past.map(agendaItem).join("")}</details>` : ""}</section>`;
}

function homeTasks(w) {
  const items = weekTasks(w);
  const finished = items.filter((t) => t.done);
  const pending = items
    .filter((t) => !t.done)
    .sort((a, b) => (a.due || Infinity) - (b.due || Infinity));
  const due = pending.filter((t) => t.due && dueDay(t) <= today);
  const later = pending.slice(due.length);
  const numerator = finished.length,
    total = items.length;
  const progress = total ? Math.round((100 * numerator) / total) : 0;
  const action = pending[0];
  const group = (title, list) =>
    list.length
      ? `<section class="dayGroup"><h3>${title}</h3>${list.map((t) => taskRow(t, true, t === action)).join("")}</section>`
      : "";
  const count = mail.suggestions(w, weekSuggestions(w)).length;
  const hasOverdue = due.some((t) => t.due < Date.now() / 1000);
  return `<section class="card dayCard" id="todayTasks" aria-labelledby="dayTaskTitle">
    <div class="row between wrap"><h2 id="dayTaskTitle">${uiText("This week’s tasks", "本周待办")}</h2>
    ${total ? `<span class="doneRing"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="9" pathLength="100" stroke-dasharray="${progress} 100"/></svg>${uiText(numerator + " of " + total + " done", "已完成 " + numerator + "/" + total)}</span>` : ""}</div>
    <div id="todayOpen">
    ${group(hasOverdue ? uiText("Due or overdue", "今日截止或已逾期") : uiText("Due today", "今天截止"), due)}
    ${group(uiText("Up next", "接下来"), later.slice(0, Math.max(2, 4 - due.length)))}
    ${!pending.length ? `<p class="dayEmpty">${total ? uiText("You’ve finished this week’s tasks.", "本周待办已全部完成。") : uiText("Nothing on your list yet. Use Add task to get started.", "暂无待办。点击上方的「添加」即可开始。")}</p>` : ""}
    </div>
    ${later.length > Math.max(2, 4 - due.length) ? button("calendar", "right", uiText("See remaining tasks", "查看本周剩余任务"), "dayLink", "current") : ""}
    ${count ? button("calendar", "plan", uiText("Review suggestions", "查看学习建议") + " (" + count + ")", "daySuggestion", "suggestions") : ""}
    <div class="dayFoot"><details id="doneToday" ${$("#doneToday")?.open ? "open" : ""}><summary>${uiText("Completed", "已完成")} (${numerator})</summary>${finished.map((t) => taskRow(t, true)).join("") || `<p class="dayEmpty">${uiText("No completed tasks this week.", "本周还没有完成的任务。")}</p>`}</details>
    ${button("tasks", "right", uiText("All tasks", "全部任务"), "dayLink", "all")}</div>
  </section>`;
}

function navigation() {
  const current = view === "plan" ? "tasks" : view;
  $("#nav").innerHTML = [
    ["home", uiText("Today", "今天")],
    ["calendar", uiText("This week", "本周")],
    ["tasks", uiText("Tasks", "任务")],
  ]
    .map(([v, title]) => button(v, v, title, current === v ? "active" : ""))
    .join("");
  $("#nav .active").setAttribute("aria-current", "page");
  const count = s.alerts.filter((a) => !a.read).length + mail.count();
  $("#tools").innerHTML =
    button(
      "alerts",
      "bell",
      "",
      "square " + (count ? "unread" : ""),
      "",
      uiText("Notifications", "通知"),
    ) +
    button(
      "settings",
      "settings",
      "",
      "square",
      "",
      uiText("Settings", "设置"),
    );
}

function render() {
  const home = view === "home",
    calendarView = view === "calendar";
  if (home) selected = today;
  if (calendarView) sessionStorage.weekDate = selected;
  document.body.dataset.view = view;
  navigation();
  const warning = schoolWarning();
  $("#banner").innerHTML =
    assistant.banner(s.software) +
    (view === "plan" ? coach.intro() : "") +
    warning +
    [warning ? "" : s.error, s.mailError]
      .filter(Boolean)
      .map((e) => '<div class="error">' + esc(e) + "</div>")
      .join("");
  const start = monday(selected);
  const pager = `<div class="row pager">${button("prev", "left", "", "square", "", "Previous week")}${button("next", "right", "", "square", "", "Next week")}${button("today", "", uiText("Today", "今天"), "outline")}</div>`;
  const title = home
    ? todayHeading()
    : calendarView
      ? spanText(start)
      : view === "tasks"
        ? uiText("Tasks", "任务")
        : uiText("AI planner", "AI 学习计划");
  const secondary = calendarView
    ? button("import", "upload", uiText("Import", "导入课表"), "outline")
    : view === "tasks"
      ? button("plan", "plan", uiText("AI planner", "AI 学习计划"), "outline")
      : view === "plan"
        ? button("tasks", "left", uiText("Tasks", "任务"), "outline")
        : "";
  $("#top").innerHTML =
    `<div class="row heading"><h1>${title}</h1>${calendarView ? pager : ""}</div><div class="row actions">${secondary}${button("addTask", "plus", uiText("Add task", "添加"), "primary")}</div>`;
  const content = $("#content");
  const scroll = $(".board")?.scrollLeft || 0,
    vertical = $(".board")?.scrollTop || 0;
  $(".layout").className =
    "layout " +
    (calendarView ? "dashboard" : home ? "homeLayout" : "singleView");
  $("#timer").hidden = !home;
  $("#side").innerHTML = home ? homeTasks(start) : "";
  if (home) {
    content.innerHTML = homeAgenda();
    focusPanel();
    return;
  }
  $("#timer").replaceChildren();
  if (calendarView) {
    if (!$("#metrics"))
      $("aside").insertAdjacentHTML(
        "afterend",
        '<section id="metrics" class="card" aria-label="Week summary"></section><section id="weekPlanner" aria-label="Weekly study plan" class="card"></section>',
      );
    overview(start);
    $("#weekPlanner").innerHTML = weeklyBoard(start);
    setupCourses();
    weekShelf(start);
    const weekTitle = `<div class="calTitle row between wrap"><h2 class="row">${icon("calendar")}${uiText("Weekly calendar", "本周课表")}</h2><div class="row wrap">${weekSwitch(start)}<div class="switch">${["week", "agenda"].map((m) => button(m, m === "week" ? "grid" : "list", m === "week" ? uiText("Week", "周历") : uiText("Agenda", "列表"), m === mode ? "on" : "")).join("")}</div></div></div>`;
    content.innerHTML =
      (s.term?.meetings.length ? "" : uploadArea("inlineFile")) +
      weekTitle +
      updatesStrip(start) +
      calendar(start);
    if ($(".board")) {
      $(".board").scrollLeft = scroll;
      $(".board").scrollTop = vertical;
    }
  } else {
    content.innerHTML =
      view === "tasks" ? taskPage() : coach.dashboard() + study();
    if (view === "plan") coach.hydrate();
  }
  tick();
}

function lanes(events) {
  let group = [],
    end = 0;
  for (const e of events) {
    if (minutes(e.start) >= end) group = [];
    e.lane = 0;
    while (group.some((v) => v.lane === e.lane && v.end > e.start)) e.lane++;
    group.push(e);
    end = Math.max(end, minutes(e.end));
    const total = Math.max(...group.map((v) => v.lane)) + 1;
    group.forEach((v) => (v.columns = total));
  }
  return events;
}
function notices() {
  return [...(s.courseUpdates?.markers || []), ...mail.markers()];
}
function markerStyle(n) {
  return n.stale || n.review
    ? "verify"
    : ["Class change", "Room change", "Cancelled", "Rescheduled"].includes(
          n.kind,
        )
      ? "change"
      : ["Prepare", "Quiz"].includes(n.kind)
        ? "prep"
        : "news";
}
function markerName(n) {
  if (
    !n.stale &&
    !n.review &&
    s.coach.notes[n.id]?.length &&
    !["Class change", "Quiz"].includes(n.kind)
  )
    return "AI · " + n.kind;
  return n.stale
    ? "Saved"
    : n.review
      ? "Check"
      : n.kind === "Class change"
        ? "Change"
        : n.kind === "Announcement"
          ? "Notice"
          : n.kind;
}
function markerDay(n) {
  return n.day
    ? pretty(n.day, { month: "short", day: "numeric", year: "numeric" })
    : "Date unclear";
}
function byWeek(w) {
  return notices()
    .filter((n) => n.day && monday(n.day) === w)
    .sort((a, b) => a.day.localeCompare(b.day));
}
function updatesStrip(w) {
  const info = s.courseUpdates;
  if ((!info?.on && !mail.markers().length) || !s.term?.meetings.length)
    return "";
  const week = byWeek(w),
    count = week.length,
    review = notices().filter((n) => n.review && !n.day).length;
  const highlight =
    week.find((n) => n.kind === "Class change" && !n.stale) ||
    week.find((n) => ["Prepare", "Quiz"].includes(n.kind)) ||
    week[0];
  const caption = highlight
    ? highlight.course +
      " · " +
      (highlight.kind === "Announcement" ? highlight.title : highlight.excerpt)
    : info?.scanning
      ? "Checking course material…"
      : review
        ? review + " undated notes to review"
        : info?.issues?.length
          ? "Some sources unavailable"
          : "No updates for this week";
  return `<button type="button" class="updateStrip ${highlight ? markerStyle(highlight) : "news"}" data-act="notices" data-id="${count ? "week" : "all"}">
  ${icon("bell")}<strong>Course updates <span>${count}</span></strong><span class="updatePreview">${esc(caption)}</span><b>View all ${icon("right")}</b></button>`;
}
function markerSettings() {
  const info = s.courseUpdates;
  if (!info) return "";
  if (!info.allowed)
    return "<p>Course markers need the extra Canvas read permissions listed in the setup guide.</p>";
  return `<div class="noticeControls"><div class="row wrap between"><b>Course updates</b>${button("noticePref", "", info.on ? "Turn off markers" : "Enable markers", "text", info.on ? "off" : "on")}</div>
 <p>${!info.on ? "Course notes are off. Assignments still sync." : !s.term?.meetings.length ? "Save a timetable to match course updates. Assignments still sync." : `${info.courseIds.length} of ${s.syncedCourses} courses match your timetable. Check the original before skipping a class.`}</p>
 ${
   info.on
     ? `<small>${info.scanning ? "Checking course material…" : info.limited ? "Canvas requested a pause. Showing saved notes." : info.checked ? "Last result · " + local(info.checked).replace("T", " ") : "Waiting for the next sync"}</small>
 ${info.issues.length ? `<details><summary>${info.issues.length} sources need attention</summary>${info.issues.map((x) => `<p>${esc(x)}</p>`).join("")}</details>` : ""}
 <p>New class changes and quizzes appear in Notifications. ${s.gmail || s.appleMail ? "Email includes the course, date and notice excerpt." : "Connect email above to receive these by mail."}</p>
 ${s.gmail || s.appleMail ? button("noticePref", "bell", info.mail ? "Turn off class emails" : "Email class changes and quizzes", "outline", info.mail ? "mail-off" : "mail-on") : ""}
 <div class="row wrap">${button("notices", "", "View all updates", "text", "all")}${info.hidden ? button("noticePref", "", "Restore hidden (" + info.hidden + ")", "text", "restore") : ""}</div>`
     : ""
 }</div>`;
}
function classNotes(day, i) {
  return notices()
    .filter((n) => n.links.some((x) => x.day === day && x.index === i))
    .sort(
      (a, b) =>
        ["Topic", "Prepare", "Quiz", "Class change"].indexOf(b.kind) -
        ["Topic", "Prepare", "Quiz", "Class change"].indexOf(a.kind),
    );
}
function badge(notes) {
  if (!notes.length) return "";
  const n = notes[0];
  return `<em class="courseBadge ${markerStyle(n)}">${markerName(n)}${notes.length > 1 ? " +" + (notes.length - 1) : ""}</em>`;
}
function dayNotes(day) {
  return notices().filter((n) => n.day === day && !n.links.length);
}
function noteChips(day) {
  const notes = dayNotes(day);
  if (!notes.length) return "";
  const n = notes[0];
  return `<button class="noteChip ${markerStyle(n)}" data-act="notices" data-id="${day}" title="${esc(n.course + " · " + n.title)}">${markerName(n)}${notes.length > 1 ? " +" + (notes.length - 1) : ""}</button>`;
}
function noticeRow(n) {
  if (n.mail) return mail.reviewRow(n);
  return `<button class="updateRow" data-act="notice" data-id="${n.id}"><span class="row wrap">${badge([n])}<b>${esc(n.course)}</b><small>${markerDay(n)}</small></span><strong>${esc(n.title)}</strong>${n.excerpt !== n.title ? `<span class="updateExcerpt">${esc(n.excerpt)}</span>` : ""}</button>`;
}
let lastNotices = "week";
function showNotices(scope = "week") {
  lastNotices = scope;
  const week = byWeek(monday(selected));
  const all = [...notices()].sort((a, b) =>
    (b.posted || b.day || "").localeCompare(a.posted || a.day || ""),
  );
  const list =
    scope === "all"
      ? all
      : scope === "week"
        ? week
        : scope === "review"
          ? all.filter((n) => n.review || n.stale)
          : all.filter((n) => n.day === scope);
  const info = s.courseUpdates;
  const caption =
    scope === "week"
      ? spanText(monday(selected))
      : scope === "all"
        ? "All dates"
        : scope === "review"
          ? "Check dates and sections"
          : pretty(scope);
  modal(
    "Course updates",
    `<div class="row wrap updateTabs">${[
      ["week", "This week"],
      ["all", "All"],
      ["review", "Check"],
    ]
      .map(([id, label]) =>
        button("notices", "", label, scope === id ? "primary" : "outline", id),
      )
      .join("")}</div>
 <p class="updateSummary">${esc(caption)} · ${list.length} ${list.length === 1 ? "note" : "notes"}</p>
 ${info?.issues.length || info?.limited ? `<div class="row wrap between"><small>Some sources are unavailable.</small>${button("settings", "", "See details", "text")}</div>` : ""}
 ${list.map(noticeRow).join("") || "<p>No matching notes. Your timetable stays unchanged.</p>"}`,
  );
}
function noticeDetail(n) {
  const matching = n.links
    .map((x) => {
      const m = s.term?.meetings[x.index];
      return m
        ? `<div class="matchTime">${icon("calendar")}${pretty(x.day)} · ${esc(m.section)} · ${m.start}–${m.end}</div>`
        : "";
    })
    .join("");
  const week = monday(n.day || selected);
  const title = (n.kind === "Announcement" ? n.title : n.excerpt).slice(0, 200);
  const existing = Object.values(s.tasks).find(
    (t) => t.title === title && t.course === n.course && withinWeek(t, week),
  );
  modal(
    "Course update",
    `<div class="noteDetail"><div class="row wrap">${badge([n])}<strong>${esc(n.course)}</strong></div>
 <h3>${esc(n.title)}</h3>
 <small>${esc(n.source)}${n.posted ? " · " + (n.source === "Page" ? "Updated " : "Posted ") + pretty(n.posted, { month: "short", day: "numeric", year: "numeric" }) : ""}</small>
 ${n.excerpt !== n.title ? `<blockquote>${esc(n.excerpt)}</blockquote>` : ""}
 ${matching}
 ${coach.highlights(n)}
 <p>${n.stale ? "Saved copy. Refresh failed. Check Canvas for the latest version." : esc(n.reason) + "."} Your timetable is unchanged.</p>
 ${link(n.url, "Open original on Canvas")}
 <div class="row wrap">${n.day ? button("noticeJump", "calendar", "Go to date", "outline", n.day) : ""}${button("hideNotice", "", "Hide note", "text", n.id)}</div>
 ${existing ? button("task", "tasks", "View task", "outline", existing.id) : `<form id="noticeTask" data-marker="${n.id}"><label>Add to weekly to-do · ${pretty(week)} – ${pretty(plus(week, 6))}<input name="title" value="${esc(title)}" maxlength="200" required></label><button class="primary">${icon("plus")}Add to weekly to-do</button></form>`}
 ${button("notices", "left", "Course updates", "text", lastNotices)}</div>`,
  );
}

function calendar(start) {
  const dates = days.map((_, i) => plus(start, i));
  const all = dates.map((d) => lanes(schedule(d)));
  const due = dates.map((d) =>
    open()
      .filter((t) => dueDay(t) === d)
      .sort((a, b) => importance(b) - importance(a)),
  );

  if (mode === "agenda")
    return (
      `<div class="card agenda">${dates.map((d, i) => `<section><div class="row between"><h3 class="${d === today ? "violet" : ""}">${days[i]} · ${pretty(d)}</h3>${button("slot", "plus", "", "square", d, "Add task on " + pretty(d))}</div>${noteChips(d) + all[i].map(agendaItem).join("") + due[i].map((t) => taskRow(t)).join("") || '<p class="muted">No scheduled items</p>'}</section>`).join("")}</div>` +
      footer()
    );
  const first = Math.floor(
    Math.min(480, ...all.flat().map((m) => minutes(m.start))) / 60,
  );
  const last = Math.ceil(
    Math.max(1200, ...all.flat().map((m) => minutes(m.end))) / 60,
  );
  const hours = last - first;
  const showBand = dates.some((d) => dayNotes(d).length);
  return `<div class="card board"><div class="grid ${showBand ? "withUpdates" : ""}" style="--hours:${hours}">
 <div class="corner">${icon("clock")}</div>${dates.map((d, i) => `<button class="day ${d === today ? "today" : ""} ${selected === d ? "picked" : ""}" data-act="day" data-id="${d}"><span>${days[i].slice(0, 3)}</span><strong>${Number(d.slice(-2))}</strong></button>`).join("")}
 ${showBand ? `<div class="dueLabel">Notes</div>${dates.map((d) => `<div class="dueBox noteBox">${noteChips(d)}</div>`).join("")}` : ""}
 <div class="dueLabel">Due</div>${dates.map((d, i) => `<div class="dueBox">${due[i].map((t) => `<button class="dueChip ${hue(t.course)}" data-act="task" data-id="${t.id}" title="${esc([t.course, t.title, local(t.due).slice(-5), t.priority, t.estimatedHours ? t.estimatedHours + "h est." : ""].filter(Boolean).join(" · "))}"><i></i>${t.priority === "High" ? "! " : ""}${esc(t.title)}</button>`).join("")}</div>`).join("")}
 <div class="axis">${Array.from({ length: hours }, (_, i) => `<span style="top:calc(var(--slot) * ${i})">${hour(first + i)}</span>`).join("")}</div>
 ${dates
   .map(
     (d, i) =>
       `<div class="track ${i > 4 ? "weekend" : ""} ${d === today ? "current" : ""}">${Array.from(
         { length: hours * 2 },
         (_, j) => {
           const time = clockValue(first * 60 + j * 30);
           return button(
             "slot",
             "plus",
             "",
             "slot",
             d + "T" + time,
             "Add task on " + pretty(d) + " at " + time,
           );
         },
       ).join("")}${all[i]
         .map((m) => {
           const h = minutes(m.end) - minutes(m.start);
           const name = m.task ? m.task.title : m.code,
             detail = m.task
               ? m.start + " – " + m.end
               : m.section + (m.repeat > 1 ? " · 2w" : "");
           return `<button class="event ${m.notes?.length ? "marked " + markerStyle(m.notes[0]) : ""} ${m.task ? "personal " + (m.task.done ? "finished" : "") : hue(m.code)} ${h < 60 ? "small" : ""}" data-act="${m.task ? "task" : "meeting"}" data-id="${m.task?.id || m.i}" data-date="${d}" title="${esc([m.notes?.[0]?.excerpt, name, m.section, m.room, m.start + "–" + m.end].filter(Boolean).join(" · "))}" style="top:calc(${(minutes(m.start) - first * 60) / 60} * var(--slot) + 2px);height:calc(${h / 60} * var(--slot) - 4px);min-height:19px;left:calc(${(100 * m.lane) / m.columns}% + 3px);width:calc(${100 / m.columns}% - 6px)"><b>${esc(name)}</b>${badge(m.notes || [])}<span>${esc(detail)}</span>${!m.task && h >= (m.notes?.length ? 90 : 60) ? `<span>${esc(m.room)}</span>` : ""}</button>`;
         })
         .join(
           "",
         )}${d === today && minutes(now.slice(11)) >= first * 60 && minutes(now.slice(11)) < last * 60 ? `<div class="now" style="top:calc(${(minutes(now.slice(11)) - first * 60) / 60} * var(--slot))"></div>` : ""}</div>`,
   )
   .join("")}</div></div>${footer()}`;
}
function footer() {
  return `<div class="foot row between"><span>${esc(s.term?.name || "Calendar")} · ${esc(s.zone)}</span>${s.term && (selected < s.term.start || selected > s.term.end) ? button("termStart", "calendar", "Go to term", "text") : ""}<div class="row">${button("edit", "edit", "Edit timetable", "text") + button("ics", "download", "Export .ics", "text")}</div></div>`;
}
function agendaItem(m) {
  if (m.task)
    return `<button data-act="task" data-id="${m.task.id}" class="agendaItem personal ${m.task.done ? "finished" : ""}"><b>${m.start} – ${m.end}</b> ${esc(m.task.title)}</button>`;
  return `<button data-act="meeting" data-id="${m.i}" data-date="${m.dayKey}" class="agendaItem ${hue(m.code)}">${badge(m.notes || [])}<b>${m.start} – ${m.end}</b> ${esc([m.code, m.section, m.room].join(" · "))}</button>`;
}
function taskRow(t, compact = false, first = false) {
  const d = dueDay(t),
    late = t.due && t.due < Date.now() / 1000 && !t.done;
  const label = !d
    ? ""
    : (d === today ? "Today" : d === plus(today, 1) ? "Tomorrow" : pretty(d)) +
      " · " +
      local(t.due).slice(-5);
  const running = s.focus.active?.task === t.id && s.focus.active.since != null;
  const timed = t.block
    ? pretty(t.block.day) + " · " + t.block.start + "–" + t.block.end
    : "";
  if (compact) {
    const when = late
      ? uiText("Overdue", "已逾期") + " · " + label
      : d === today
        ? local(t.due).slice(-5)
        : d === plus(today, 1)
          ? uiText("Tomorrow", "明天") + " " + local(t.due).slice(-5)
          : label || timed;
    return `<div class="taskRow ${t.done ? "finished" : ""}">
    <button class="check" type="button" data-act="toggle" data-id="${esc(t.id)}" aria-label="${t.done ? uiText("Reopen", "重新打开") : uiText("Complete", "完成")} ${esc(t.title)}" ${t.submitted ? "disabled" : ""}>${t.done ? icon("check") : ""}</button>
    <button type="button" data-act="task" data-id="${esc(t.id)}" class="taskMeta"><b>${esc(t.title)}</b><span>${esc(t.course)}${when ? ` · <small class="${late || d === today ? "hot" : ""}">${esc(when)}</small>` : ""}</span></button>
    ${first && !s.focus.active ? button("focusRow", "play", uiText("Focus", "开始专注"), "soft", t.id, uiText("Start timer for ", "开始专注 · ") + t.title) : ""}
    </div>`;
  }
  return `<div class="taskRow ${hue(t.course)} ${t.done ? "finished" : ""}"><button class="check" type="button" data-act="toggle" data-id="${t.id}" aria-label="${t.done ? "Reopen" : "Complete"} ${esc(t.title)}" ${t.submitted ? "disabled" : ""}>${t.done ? icon("check") : ""}</button><button type="button" data-act="task" data-id="${t.id}" class="taskMeta"><b>${esc(t.title)}</b><span><em>${esc(t.course)}</em><small class="${late || d === today ? "hot" : ""}">${timed}${!t.due && t.source === "Canvas" ? "No deadline" : ""}${timed && label ? " · " : ""}${late ? "Overdue · " : label ? "Due " : ""}${label}</small>${t.submissionStatus ? `<small class="rank ${t.submissionStatus === "Missing" ? "urgent" : ""}">${esc(t.submissionStatus)}</small>` : ""}${t.estimatedHours ? `<small>${esc(t.estimatedHours)}h est.</small>` : ""}${t.priority && t.priority !== "Normal" ? `<small class="rank ${t.priority === "High" ? "urgent" : ""}">${esc(t.priority)}</small>` : ""}</span></button><small data-spent="${t.id}"></small>${
    t.done
      ? ""
      : withinWeek(t, monday(selected)) || s.focus.active?.task === t.id
        ? button(
            "focusRow",
            running ? "pause" : "play",
            "",
            "focusRow",
            t.id,
            (running ? "Pause " : "Time ") + t.title,
          )
        : button(
            "pickWeek",
            "plus",
            "",
            "focusRow",
            t.id,
            "Add " + t.title + " to " + spanText(monday(selected)),
          )
  }</div>`;
}
function taskPage() {
  return `<div class="card pane"><div class="row between wrap"><div class="switch">${["Open", "Today", "Next 7 days", "Done"].map((f) => button("filter", "", f, f === filter ? "on" : "", f)).join("")}</div><input id="search" type="search" placeholder="Find a task or course" value="${esc(search)}" aria-label="Find task"></div><div id="results">${results()}</div></div>`;
}
function results() {
  return (
    tasks()
      .filter(
        (t) =>
          (t.title + " " + t.course)
            .toLowerCase()
            .includes(search.toLowerCase()) &&
          (filter === "Done"
            ? t.done
            : !t.done &&
              (filter === "Open" ||
                (filter === "Today" &&
                  [dueDay(t), t.block?.day].includes(today)) ||
                (filter === "Next 7 days" &&
                  [dueDay(t), t.block?.day].some(
                    (d) => d >= today && d < plus(today, 7),
                  )))),
      )
      .map((t) => taskRow(t))
      .join("") || '<p class="muted">No matching tasks.</p>'
  );
}
function modal(title, html, wide = false) {
  if (dialog.querySelector(".schoolPanel")) leaveCalendar();
  document.body.append($("#toast"));
  dialog.className = wide ? "large" : "";
  dialog.innerHTML = `<div class="row between dialogHead"><h2>${esc(title)}</h2>${button("close", "close", "", "square", "", "Close")}</div><div class="dialogBody">${html}</div>`;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}
function taskForm(t, day, time = "09:00") {
  const scheduled = !!day;
  day ||= selected;
  const active = s.focus.active,
    same = t && active?.task === t.id,
    running = same && active.since != null;
  const clockControl =
    t && !t.done && !same && !withinWeek(t, monday(selected))
      ? button(
          "pickWeek",
          "plus",
          "Add to " + spanText(monday(selected)),
          "soft",
          t.id,
        )
      : t && !t.done
        ? button(
            "focusRow",
            running ? "pause" : "play",
            running ? "Pause timer" : same ? "Resume timer" : "Start timer",
            "soft",
            t.id,
          )
        : "";
  if (t && t.source !== "local") {
    modal(
      t.title,
      `<p>${esc(t.course)} · ${esc(t.source)}</p><p>${t.due ? local(t.due).replace("T", " ") + " · " + s.zone : "No deadline"}</p>${t.url ? link(t.url, "Open assignment") : ""}<p>${t.submissionStatus ? "Quercus / Canvas · " + esc(t.submissionStatus) + "<br>" : ""}${t.submitted ? "Completion synced from Canvas." : "Checking this task only updates Nortivation."}</p><div class="row wrap">${clockControl}${t.submitted ? "" : button("toggle", "check", t.done ? "Reopen" : "Mark complete", "primary", t.id)}</div>
 ${!t.done ? `<form id="localEffort" data-id="${esc(t.id)}"><h3>Plan your study time</h3>${effortFields(t)}<p>Saved on this computer. Your school assignment stays unchanged.</p><button class="outline">Save estimate &amp; priority</button></form>` : ""}`,
    );
    return;
  }
  const block = t?.block || {
    day,
    start: time,
    end: clockValue(Math.min(1439, minutes(time) + 60)),
  };
  const checked = t ? !!t.block : scheduled;
  modal(
    t ? "Edit task" : "Add a task",
    `<form id="taskForm" data-id="${t?.id || ""}"><label>Task name<input name="title" required maxlength="200" autofocus placeholder="e.g. Finish problem set 3" value="${esc(t?.title)}"></label>
 ${!t && !checked ? `<details class="taskOptions"><summary>${uiText("Course, deadline and schedule", "课程、截止日期与日程")}</summary>` : ""}
 <label>Course or category<input name="course" list="courses" maxlength="60" value="${esc(t?.course)}" placeholder="Personal"><datalist id="courses">${s.courses
   .map((x) => x.name)
   .map((c) => `<option value="${esc(c)}">`)
   .join("")}</datalist></label>
 ${effortFields(t)}
 <label class="row"><input type="checkbox" id="book" ${checked ? "checked" : ""}>Show on calendar</label>
 <fieldset id="schedule" ${checked ? "" : "hidden disabled"}><label>Date<input type="date" name="day" required value="${block.day}"></label><label>Start<input type="time" name="start" required value="${block.start}"></label><label>End<input type="time" name="end" required value="${block.end}"></label></fieldset>
 <label>Deadline (optional) · ${esc(s.zone)}<input name="due" type="datetime-local" value="${t?.due ? local(t.due) : ""}"></label>
 ${!t && !checked ? "</details>" : ""}
 <div class="row between wrap">${clockControl}${t ? button("delete", "trash", "Delete", "danger", t.id) : "<span></span>"}<button class="primary">Save task</button></div></form>`,
  );
}
const downloadURL =
  "https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest";
function schoolBlocked(d) {
  return (
    ["Paused", "Rejected", "Expired", "Session ended"].includes(d?.status) ||
    (!d && s.schoolSync?.action === "resume")
  );
}
let changingSchoolSync = "";
const schoolChoice = () => (s.developer ? s.developer.macSync : s.schoolSync);
const schoolText = uiText;
function savedSchoolControls(choice, waiting, error) {
  const t = schoolText;
  const personal = !!s.developer;
  if (changingSchoolSync) {
    return `<div class="savedSchool busy" role="status">${icon("sync")}<span>${
      changingSchoolSync === "resume"
        ? personal
          ? t(
              "Checking Quercus… Allow Keychain access if asked.",
              "正在连接 Quercus… 如有提示，请允许访问钥匙串。",
            )
          : t("Checking your connection…", "正在检查连接…")
        : t("Pausing sync…", "正在暂停同步…")
    }</span></div>`;
  }
  if (choice.action === "resume") {
    return `<div class="savedSchool">
      <b>${personal ? t("Your connection is saved on this Mac", "这台 Mac 已保存你的连接") : t("Your connection and tasks are saved", "已保留连接和任务")}</b>
      <p id="resumeInfo">${personal ? t("Use my saved Quercus test account from Keychain. Remember this choice after updates.", "使用钥匙串中本人的 Quercus 测试账号。应用更新后也会记住这个选择。") : t("Resume automatic sync on this computer, including after updates.", "在这台电脑上恢复自动同步，应用更新后继续生效。")}</p>
      <button type="button" class="primary" data-act="resumeQuercus" data-id="${choice.generation}" aria-describedby="resumeInfo">${icon("sync")}Resume sync · 恢复同步</button>
    </div>`;
  }
  const healthy =
    !error &&
    !s.syncing &&
    !waiting &&
    !!s.lastSync &&
    (!personal || s.developer.status === "Connected");
  const signIn =
    choice.kind === "oauth" &&
    s.schoolFailure?.label === "Authorization needed";
  const label = healthy
    ? t("Automatic sync is on", "已开启自动同步")
    : s.syncing
      ? t("Checking Quercus…", "正在同步 Quercus…")
      : waiting || s.schoolFailure?.transient
        ? t("Will retry automatically", "稍后会自动重试")
        : s.developer?.status === "Rechecking" || (!s.lastSync && !error)
          ? t("Checking your connection…", "正在检查连接…")
          : t("Sync needs your attention", "还需一步才能同步");
  return `<div class="savedSchool${healthy ? " active" : ""}">
    <b class="row">${icon(healthy ? "check" : "sync")}${label}</b>
    ${error && !s.syncing ? `<p role="status">${esc(error)}</p>` : ""}
    <div class="row wrap">
      ${!waiting && !s.syncing ? (signIn && s.canCanvas ? button("connect", "", "Sign in again · 重新登录", "primary", "canvas") : button("sync", "sync", t("Sync now", "立即同步"), "outline")) : ""}
      ${button("pauseQuercus", "pause", "Pause sync · 暂停同步", "text", String(choice.generation))}
    </div>
  </div>`;
}
function redrawSchool() {
  const panel = dialog.open && dialog.querySelector(".settings .schoolPanel");
  if (panel) renderSchoolPanel(panel);
}
async function changeSchoolSync(action, id) {
  const choice = schoolChoice();
  if (changingSchoolSync || calendarRequest) return;
  if (choice?.action !== action || String(choice.generation) !== id) {
    await refresh();
    return toast(
      schoolText(
        "The connection changed. Check it again.",
        "连接已变化，请重新核对。",
      ),
    );
  }
  changingSchoolSync = action;
  redrawSchool();
  let result;
  try {
    result = await api("quercus/saved-sync", {
      action,
      generation: choice.generation,
      confirm: true,
    });
  } finally {
    changingSchoolSync = "";
    try {
      await refresh();
    } finally {
      redrawSchool();
    }
  }
  const next = schoolChoice();
  if (result.status === "busy")
    return toast(
      schoolText(
        "Sync in progress. Try again shortly.",
        "正在同步，请稍后再试。",
      ),
    );
  if (next?.generation !== choice.generation + 1) return;
  if (
    result.status === "synced" &&
    !s.error &&
    s.lastSync &&
    next.action === "pause" &&
    (!s.developer || s.developer.status === "Connected")
  )
    toast(
      schoolText(
        "Quercus synced. Automatic sync is on.",
        "Quercus 同步成功，已开启自动同步。",
      ),
    );
  else if (result.status === "paused")
    toast(
      schoolText(
        "Sync paused. Your connection and tasks are saved.",
        "已暂停同步，连接和任务均已保留。",
      ),
    );
  else if (result.status === "waiting")
    toast(
      schoolText(
        "Sync will resume when the school allows another check.",
        "学校允许再次检查时会自动同步。",
      ),
    );
  else if (s.error && !dialog.querySelector(".schoolPanel")) toast(s.error);
}
// Only a window opened by this tab is closed automatically. Another tab may
// observe its progress, or choose Cancel explicitly.
let calendarRequest, calendarOwner, calendarTimer;
const calendarAPI = (body) => api("quercus/calendar-setup", body);
function leaveCalendar() {
  clearTimeout(calendarTimer);
  dialog.querySelector("#feedForm")?.reset();
  if (calendarRequest) calendarRequest.left = true;
  if (calendarOwner) {
    calendarAPI({ action: "close", id: calendarOwner }).catch(() => {});
    calendarOwner = null;
  }
}
window.addEventListener("pagehide", leaveCalendar);
function watchCalendar() {
  clearTimeout(calendarTimer);
  const job = s.schoolSync?.setup;
  if (!job?.active || job.id !== calendarOwner) calendarOwner = null;
  if (!job?.active || !dialog.open || !dialog.querySelector(".schoolPanel"))
    return;
  calendarTimer = setTimeout(() => refresh(false).catch(watchCalendar), 1200);
}
async function calendarAction(action, id, url) {
  if (calendarRequest || changingSchoolSync) return;
  const choice = s.schoolSync;
  if (
    !choice ||
    String(action === "close" ? choice.setup?.id : choice.generation) !== id
  ) {
    await refresh();
    return toast(
      schoolText(
        "Check the current connection and try again.",
        "连接已变化，请核对后重试。",
      ),
    );
  }
  const request = (calendarRequest = { action });
  const consent = { generation: choice.generation, confirm: true };
  redrawSchool();
  try {
    if (action === "start") {
      const job = await calendarAPI({ action, ...consent });
      if (job.active) {
        if (request.left) await calendarAPI({ action: "close", id: job.id });
        else calendarOwner = job.id;
      }
    } else if (action === "close") {
      await calendarAPI({ action, id });
      calendarOwner = null;
    } else {
      await api("feed", { url, ...consent });
    }
  } finally {
    calendarRequest = null;
    try {
      await refresh();
    } finally {
      redrawSchool();
    }
  }
}
function calendarProgress(job) {
  const t = schoolText;
  const status = calendarRequest?.action || job?.status;
  const message =
    {
      close: t("Closing the sign-in window…", "正在关闭登录窗口…"),
      remove: t("Removing the calendar…", "正在移除日历…"),
      checking: t("Checking your calendar…", "正在验证日历…"),
      signin: t(
        "Sign in to your school in the separate window. Keep Settings open. Your calendar will sync automatically.",
        "请在独立窗口登录学校账号，保持设置打开。登录后将自动同步日历。",
      ),
    }[status] || t("Opening your school sign-in…", "正在打开学校登录页…");
  return `<div class="savedSchool" role="status"><b class="row">${icon("sync")}${message}</b>
    ${!calendarRequest && job?.active ? button("cancelCalendar", "", t("Cancel", "取消"), "outline", job.id) : ""}
  </div>`;
}
function calendarOptions(choice) {
  const t = schoolText;
  const { assist, generation, setup } = choice;
  const retry = choice.kind === "calendar";
  const problem = {
    unavailable: t(
      "No compatible browser found. Use your usual browser below.",
      "未找到兼容的浏览器。请用下面的入口在常用浏览器中连接。",
    ),
    manual: t(
      "We couldn't find the calendar link. Paste it below.",
      "未能自动找到日历链接，请在下方粘贴。",
    ),
    expired: t(
      "Sign-in timed out. Try again or use the link below.",
      "登录已超时，请重试或使用下方链接。",
    ),
    failed: t(
      "Could not verify the calendar. Check your connection and try again.",
      "无法验证日历，请检查网络后重试。",
    ),
    busy: t(
      "Another sync is in progress. Try again shortly.",
      "有同步正在进行，请稍后重试。",
    ),
    discarded: t(
      "Your connection changed. Check Settings before trying again.",
      "连接已变化，请核对设置后重试。",
    ),
    locked: t(
      "Unlock your computer’s secure storage, then try again.",
      "请解锁本机的安全存储后重试。",
    ),
    changed: t(
      "This is a different calendar. Sign in to the original school account. Your saved tasks are safe.",
      "日历不同，请使用原来的学校账号登录。已保存的任务仍会保留。",
    ),
    waiting: t(
      "The school has requested a delay. Try again later.",
      "学校要求等待，请稍后重试。",
    ),
  }[setup?.status];
  const fallback = !assist || ["unavailable", "manual"].includes(setup?.status);
  const manual = `<details class="calendarManual" ${fallback ? "open" : ""}>
      <summary>${t("Use a calendar link", "使用日历链接")}</summary>
      <ol><li>${link(s.canvasHost + "/calendar", t("Open your school calendar", "打开学校日历"))}</li>
      <li>${t("Choose Calendar Feed and copy your private .ics link.", "点 Calendar Feed，复制私密的 .ics 链接。")}</li></ol>
      <form id="feedForm" data-id="${generation}" autocomplete="off">
        <label>${t("Paste your private link", "粘贴私密链接")}
          <input name="url" type="password" maxlength="4096" required spellcheck="false" autocomplete="off" placeholder="${esc(s.canvasHost)}/…ics">
        </label>
        <button type="submit" class="${fallback ? "primary" : "outline"}">${t("Connect calendar", "连接日历")}</button>
      </form>
    </details>`;
  return `<div class="savedSchool">
    <b>${retry ? t("Reconnect your calendar", "重新连接日历") : t("Sync your school calendar", "同步学校日历")}</b>
    <p id="calendarConsent">${fallback ? t("Nortivation saves your private link on this computer and syncs dated items automatically.", "Nortivation 会在本机保存私密日历链接，自动同步带日期的事项。") : t("After you sign in, Nortivation finds your private calendar link, saves it on this computer and syncs dated items automatically.", "你登录后，Nortivation 会自动获取私密日历链接，保存在本机，并同步带日期的事项。")} ${t("Submission status and announcements require school approval.", "提交状态和公告需学校授权。")}</p>
    ${problem ? `<p role="status" class="syncProblem">${problem}</p>` : ""}
    ${assist && !fallback ? `<button type="button" class="primary" data-act="setupCalendar" data-id="${generation}" aria-describedby="calendarConsent">${icon("calendar")}${t("Sign in &amp; sync calendar", "登录并同步日历")}</button>` : ""}
    ${manual}
  </div>`;
}
function schoolControls(choice, waiting, error) {
  const t = schoolText;
  if (calendarRequest || choice.setup?.active)
    return calendarProgress(choice.setup);
  if (choice.kind === "none") {
    if (!s.canCanvas) return calendarOptions(choice);
    return `<div class="savedSchool">
      <b>${t("Connect your school account", "连接学校账号")}</b>
      <p>${t("Sign in at your school to sync courses, assignments and submission status automatically.", "登录学校账号后，将自动同步课程、作业和提交状态。")}</p>
      ${button("connect", "", t("Sign in with your school", "使用学校账号登录"), "primary", "canvas")}
    </div>
    <details class="calendarAlternative" ${choice.setup ? "open" : ""}><summary>${t("Sync calendar only", "仅同步日历")}</summary>${calendarOptions(choice)}</details>`;
  }
  const repair =
    choice.kind === "calendar" &&
    choice.action === "pause" &&
    error &&
    !s.schoolFailure?.transient &&
    !s.syncing &&
    !waiting;
  return (
    savedSchoolControls(choice, waiting, error) +
    (repair ? calendarOptions(choice) : "")
  );
}
function standardSchoolStatus(choice, waiting, retryAfter) {
  const t = schoolText;
  const blocked = choice.action === "resume";
  const calendar = choice.kind === "calendar";
  const connected = choice.kind !== "none";
  const setup = calendarRequest || choice.setup?.active;
  const error = blocked || changingSchoolSync ? "" : s.error;
  const status =
    (changingSchoolSync === "pause" && "Pausing…") ||
    (changingSchoolSync === "resume" && "Syncing…") ||
    (setup && "Connecting…") ||
    (blocked && "Paused") ||
    (s.syncing && "Syncing…") ||
    s.schoolFailure?.label ||
    (waiting && "Waiting to retry") ||
    (error && "Sync issue") ||
    (!connected && "Not connected") ||
    (!s.lastSync && "Checking…") ||
    (calendar ? "Calendar feed active" : "Connected");
  const rows = Object.values(s.tasks).filter(
    (task) => task.source === (calendar ? "Feed" : "Canvas"),
  );
  const remove = calendar
    ? s.customFeed
      ? button(
          "removeFeed",
          "",
          t("Remove calendar", "移除日历"),
          "outline",
          String(choice.generation),
        )
      : ""
    : button(
        "disconnect",
        "",
        t("Disconnect", "断开连接"),
        "outline",
        "canvas",
      );
  const activity =
    connected && !blocked && !error && !waiting && !setup && s.lastSync
      ? t(`Checks every ${s.poll}s while open`, `运行时每 ${s.poll} 秒检查一次`)
      : "";
  return `<section class="schoolPanel" data-generation="${choice.generation}">
   <div class="row wrap between"><b>Quercus / Canvas</b><span role="status" class="connectionState ${error || blocked ? "attention" : ""}">${esc(status)}</span></div>
   <p>${esc(s.canvasHost)}${activity ? " · " + esc(activity) : ""}</p>
   ${schoolControls(choice, waiting, error)}
   ${
     connected && s.lastSync
       ? `<div class="syncCounts">
      ${calendar ? "" : `<span><b>${s.syncedCourses}</b> ${t("Courses", "门课程")}</span>`}
      <span><b>${rows.length}</b> ${calendar ? t("Calendar items", "条日历事项") : t("Assignments", "项作业")}</span>
      <span><b>${rows.filter((row) => !row.done).length}</b> ${t("Open", "项未完成")}</span>
    </div><p>${t("Last successful sync", "上次成功同步")} · ${local(s.lastSync).replace("T", " ")}</p>`
       : ""
   }
   ${waiting ? `<p>${t("Retry after", "下次可重试时间")} ${local(retryAfter).replace("T", " ")} · ${esc(s.zone)}</p>` : ""}
   ${
     !setup && connected
       ? `<details class="schoolManage">
     <summary>${t("Manage connection", "管理连接")} · v${esc(s.software?.current)}</summary>
     ${calendar ? `<p>${t("Calendar sync includes dated items only. Submission status and course announcements need school approval.", "日历只同步有日期的事项。提交状态和课程公告需要学校授权。")}</p>` : ""}
     ${calendar && s.canCanvas && !blocked && !waiting ? button("connect", "", t("Sign in with your school", "使用学校账号登录"), "outline", "canvas") : ""}
     ${remove ? `<p>${t("Pausing keeps saved tasks. Disconnecting removes the synced items.", "暂停会保留任务。断开连接会移除已同步的事项。")}</p>${remove}` : ""}
   </details>`
       : ""
   }
   ${choice.kind === "oauth" ? markerSettings() : ""}
  </section>`;
}
function schoolStatus() {
  const d = s.developer;
  const choice = d?.macSync;
  const managed = ["resume", "pause"].includes(choice?.action);
  const rows = Object.values(s.tasks).filter((t) => t.source === "Canvas");
  const blocked = schoolBlocked(d);
  const failure = s.schoolFailure;
  const desktop = s.launch ? s.launch === "desktop" : s.software?.desktop;
  const retryAfter = s.schoolRetryAfter || failure?.retryAfter;
  const waiting = retryAfter > Date.now() / 1000;
  if (!d && s.schoolSync)
    return standardSchoolStatus(s.schoolSync, waiting, retryAfter);
  const status =
    (changingSchoolSync === "resume" && "Syncing…") ||
    (changingSchoolSync === "pause" && "Pausing…") ||
    (!blocked && s.syncing && "Syncing…") ||
    (!blocked &&
      waiting &&
      (!failure || d?.status === "Rechecking") &&
      "Waiting to retry") ||
    (!blocked && d?.status !== "Rechecking" && failure?.label) ||
    (s.error && d?.status === "Connected" && "Sync issue") ||
    d?.status ||
    (s.canvas
      ? "Connected via OAuth"
      : s.feed
        ? "Calendar feed active"
        : "Not connected");
  const expiry = d?.expires ? local(d.expires).replace("T", " ") : "";
  const action = d?.enabled && (!s.canvas || d.status);
  const startup = desktop
    ? "Choose Quit in the desktop window. Check ~/.nortivation/.env and reopen the app."
    : "Stop the server with Control+C or stop its login job. Check the project .env and restart.";
  const reason = {
    disabled: schoolText(
      "Personal testing is explicitly off. Check your Mac startup settings before resuming.",
      "Mac 启动设置中已明确关闭个人测试。请先检查设置。",
    ),
    unsafe: schoolText(
      "Your Mac settings or planner file could not be verified. Check file permissions.",
      "无法确认本机配置或数据文件的安全性，请检查文件权限。",
    ),
    restart: schoolText(
      "Your settings changed. Quit the app and open it again.",
      "本机配置已变化，请完全退出再打开应用。",
    ),
    school: schoolText(
      "This saved account belongs to a different school or server. Check your Quercus address.",
      "学校或服务器与保存的连接不匹配，请核对 Quercus 地址。",
    ),
  }[choice?.action];
  const hint =
    managed && d.status === "Paused"
      ? ""
      : reason ||
        {
          Paused:
            "Personal testing is off or the school has changed. Only the author testing their own Quercus account should set NORTIVATION_QUERCUS_DEV=1. Leave your saved connection in place.",
          Rechecking:
            "Waiting for a fresh sync. Saved tasks are still available.",
          "Keychain unavailable": schoolText(
            "Unlock your Mac Keychain, then choose Sync now. Allow Nortivation access if asked. If the saved entry is gone, renew the original connection.",
            "请解锁 Mac 钥匙串，再点「立即同步」。如有提示，请允许访问。若已删除钥匙串中的记录，需要重新连接。",
          ),
          "Account mismatch": schoolText(
            "The Keychain account has changed. Restore the original account before retrying.",
            "钥匙串中的账号已更换。请恢复原账号后再试，已保存的任务会保留。",
          ),
          "Session ended":
            "The temporary session ended. Connect again to resume.",
          Rejected:
            "Quercus rejected this credential (HTTP 401). Check your access.",
          Expired: "Your recorded expiry has passed.",
        }[d?.status];
  const replacement =
    d?.status === "Rejected" || d?.status === "Expired"
      ? d.enabled
        ? " Replace your credential to resume."
        : " Use the original test setup to renew personal access."
      : "";
  const error =
    managed && (d.status === "Paused" || changingSchoolSync)
      ? ""
      : hint || s.error;
  const activity =
    changingSchoolSync === "resume" || (!blocked && s.syncing)
      ? schoolText("Syncing…", "同步中…")
      : blocked
        ? schoolText(
            "Sync stopped · saved tasks kept",
            "同步已暂停，任务已保留",
          )
        : managed && (error || waiting)
          ? schoolText("Saved tasks kept", "任务已保留")
          : schoolText(
              `Normally checks every ${s.poll}s`,
              `通常每 ${s.poll} 秒检查一次`,
            );
  const disconnect = button(
    "disconnect",
    "",
    "Disconnect",
    "outline",
    "canvas",
  );
  return `<section class="schoolPanel" data-generation="${choice?.generation ?? ""}">
 <div class="row wrap between"><b>Quercus / Canvas</b><span role="status" class="connectionState ${error || blocked ? "attention" : ""}">${esc(status)}</span></div>
 <p>${esc(s.canvasHost)} · ${esc(activity)}</p>
 ${managed ? savedSchoolControls(choice, waiting, error) : ""}
 ${s.canvas ? `<div class="syncCounts"><span><b>${s.syncedCourses}</b> Courses</span><span><b>${rows.length}</b> Assignments</span><span><b>${rows.filter((t) => !t.done).length}</b> Open</span></div>` : ""}
 ${s.lastSync ? `<p>Last successful sync · ${local(s.lastSync).replace("T", " ")}</p>` : ""}
 ${expiry ? `<p>Access expiry · ${expiry} (${esc(s.zone)})<br>${d.remember ? "Mac Keychain" : "Temporary session"} · Reminders at 72h and 24h.</p>` : ""}
 ${error && !managed ? `<p role="status" class="syncProblem">${esc(error + replacement)}</p>` : ""}
 ${
   managed
     ? ""
     : `<div class="row wrap">
 ${action ? button("testQuercus", "", d.status ? "Replace token" : "Connect test account", "primary") : ""}
 ${(s.canvas || s.feed) && !blocked && !waiting && !s.syncing ? button("sync", "sync", "Sync now", "outline") : ""}
 ${s.canvas ? disconnect : s.canCanvas ? button("connect", "", "Connect Quercus / Canvas", "primary", "canvas") : ""}
 </div>`
 }
 ${action ? "<p>Developer testing only · Your own Quercus account.</p>" : !s.canvas && !s.canCanvas ? "<p>Use the private calendar feed below. Full API access needs a school-approved OAuth key.</p>" : ""}
 ${waiting ? `<p>Retry after ${local(retryAfter).replace("T", " ")} · ${esc(s.zone)}</p>` : ""}
 <details ${blocked && !managed ? "open" : ""}><summary>Running the ${desktop ? "desktop app" : "source version"} · v${esc(s.software?.current)}</summary>${managed ? `<p>${schoolText("Pausing keeps your tasks. Disconnecting removes synced Canvas tasks and the saved connection.", "暂停会保留任务，断开连接会移除已同步的 Canvas 任务和已保存的连接。")}</p>${disconnect}` : `<p>${startup} Refreshing the page cannot reload settings. Port 8765 can only serve one copy.</p>`}</details>
 ${d?.restored ? "<p>Using your Mac’s saved test connection. New credentials require the original developer setup.</p>" : ""}
 ${markerSettings()}</section>`;
}

function developerForm() {
  if (!s.developer?.enabled) return;
  modal(
    "Quercus · Developer test",
    `<form id="quercusTest" autocomplete="off">
 <p>For your own local testing only. The connection checks your account and reads courses, assignments and submissions from <b>q.utoronto.ca</b>. Calendar notes also use announcements, modules and pages. You can turn these off in Settings.</p>
 <label>Personal access token<input name="token" type="password" autocomplete="off" spellcheck="false" autocapitalize="none" maxlength="2048" required placeholder="Private test credential"></label>
 <label>Expiration date and time · ${esc(s.zone)}<input name="expires" type="datetime-local" required min="${local(Date.now() / 1000 + 60)}" max="${local(Date.now() / 1000 + 30 * 86400)}"></label>
 <small>Match the expiry in Quercus, converted to this time zone. The field sets local reminders only.</small>
 ${s.developer.keychain ? `<label class="rememberDev"><input name="remember" type="checkbox" ${s.developer.remember ? "checked" : ""}>Remember in my Mac Keychain</label>` : ""}
 <small>Temporary by default. Restarting Nortivation ends a temporary connection. Replacing a credential here does not revoke it in Quercus.</small>
 ${s.feed && !s.canvas ? "<p>After successful verification, API items will replace the calendar feed checklist. Personal tasks stay.</p>" : ""}
 <div role="status" id="testStatus"></div><div class="row wrap"><button class="primary">${icon("sync")}Test &amp; connect</button>${button("settings", "", "Back", "outline")}</div></form>`,
  );
}
async function testSchool(f, fields) {
  const info = $("#testStatus");
  info.textContent = "Checking your account and reading coursework…";
  f.elements.token.value = "";
  try {
    const summary = await api("dev/quercus", {
      ...fields,
      remember: fields.remember === "on",
    });
    await refresh();
    if (dialog.open && f.isConnected) settings();
    toast(
      `Connected · ${summary.courses} courses · ${summary.assignments} assignments`,
    );
  } catch (err) {
    info.textContent = err.message;
    if (!f.isConnected) toast(err.message);
  } finally {
    delete fields.token;
  }
}
function schoolWarning() {
  const d = s.developer;
  if (!d && s.schoolSync && (s.error || schoolBlocked(d))) {
    const issue = schoolBlocked(d)
      ? schoolText(
          "Quercus sync paused. Saved tasks kept.",
          "Quercus 已暂停同步，任务已保留。",
        )
      : esc(s.error);
    return `<div class="error row wrap between"><span>${issue}</span>${button("settings", "settings", schoolText("Review connection", "查看连接"), "outline", "quercus")}</div>`;
  }
  if (!d?.status || d.status === "Rechecking") return "";
  const remaining = d.expires - Date.now() / 1000;
  if (d.status === "Connected" && remaining > 72 * 3600) return "";
  const msg =
    d.status === "Connected"
      ? `Quercus access expires ${local(d.expires).replace("T", " ")} · ${esc(s.zone)}`
      : `Quercus · ${esc(d.status)}. Saved tasks kept.`;
  return `<div class="error row wrap between"><span>${msg}</span>${button("settings", "settings", schoolText("Review connection", "查看连接"), "outline", "quercus")}</div>`;
}

function settings(showSchool = false) {
  const first =
    showSchool === true ||
    (!s.developer && s.schoolSync) ||
    s.developer?.macSync?.action === "resume";
  const zones = [
    "St_Johns",
    "Halifax",
    "Moncton",
    "Glace_Bay",
    "Goose_Bay",
    "Blanc-Sablon",
    "Toronto",
    "Iqaluit",
    "Winnipeg",
    "Regina",
    "Edmonton",
    "Dawson_Creek",
    "Vancouver",
    "Whitehorse",
    "Dawson",
    "Inuvik",
    "Rankin_Inlet",
    "Cambridge_Bay",
    "Swift_Current",
    "Creston",
    "Fort_Nelson",
    "Atikokan",
    "Resolute",
  ].map((x) => "America/" + x);
  modal(
    "Settings",
    `<div class="settings">${first ? schoolStatus() : ""}<label>Campus time zone<select id="zone">${zones.map((z) => `<option ${z === s.zone ? "selected" : ""}>${z}</option>`).join("")}</select></label>
 <div class="row wrap">${button("account", "", s.identity ? uiText("My account", "我的账户") : uiText("Sign in", "登录"), "outline")}</div>
 ${floating.settings()}
 ${assistant.updateSummary(s.software)}
 ${reminderSettings()}
 ${first ? "" : schoolStatus()}
 ${mail.card()}
 ${!s.canvas && s.developer && s.schoolSync ? `<section>${s.customFeed ? button("removeFeed", "", "Remove feed", "outline", String(s.schoolSync.generation)) : calendarOptions({ ...s.schoolSync, assist: false })}</section>` : ""}
 ${coach.status()}
 <section><b>Share Nortivation</b><p>Send a friend the public app. Their download starts with an empty planner. Your data stays on this computer.</p><div class="row wrap">${button("share", "", "Copy download link", "outline")}${link(downloadURL, "Mac &amp; Windows downloads")}${link("https://github.com/Daniel-Chen-The-Creator/Nortivation/archive/refs/heads/main.zip", "Source ZIP")}</div></section>
 <section><b>Timetable & data</b><p>Local storage · one active term. Save a calendar snapshot before replacing your timetable.</p><div class="row wrap">${button("edit", "edit", "Edit classes", "outline")}${button("import", "upload", "Import", "outline")}${button("ics", "download", "Export .ics", "outline")}</div></section></div>`,
  );
  watchCalendar();
}
function uploadArea(id) {
  return `<label class="drop" for="${id}"><span class="uploadIcon">${icon("upload")}</span><div><strong>Upload your timetable PDF</strong><span>Drop an ACORN PDF here or click to browse. Review classes before saving.</span></div><b>Choose file</b><input type="file" accept=".pdf,.csv" id="${id}" aria-label="Choose timetable PDF or CSV"></label>`;
}
function upload() {
  modal(
    "Upload timetable",
    uploadArea("file") +
      `<p>On ACORN, open Timetable & Exams and print one term’s weekly view to PDF. Choose a text-based file under 6 MB. Your file stays on this computer.</p><div class="row between"><a href="/template.csv" download>CSV template</a>${button("edit", "plus", "Enter manually", "outline")}</div><p>Different school or layout?</p>${button("coach-tool", "plan", "Review a timetable with AI", "soft", "timetable")}`,
  );
}
async function importFile(f) {
  if (f.size > 6000000) throw Error("Please choose a file under 6 MB.");
  if (!/\.(csv|pdf)$/i.test(f.name)) throw Error("Choose a PDF or CSV file.");
  modal(
    "Reading timetable",
    '<p role="status">Finding your classes and meeting times…</p>',
  );
  const spinner = $(".dialogBody");
  try {
    const data = await api(
      "preview/" + (/\.pdf$/i.test(f.name) ? "pdf" : "csv"),
      f,
    );
    if (dialog.open && spinner.isConnected)
      editor({
        ...defaults(data.name),
        meetings: data.meetings,
        warnings: data.warnings || [],
      });
  } catch (err) {
    if (dialog.open && spinner.isConnected) {
      upload();
      toast(err.message);
    }
  }
}
for (const kind of ["dragover", "dragleave", "drop"]) {
  document.addEventListener(kind, (e) => {
    if (!e.dataTransfer.types.includes("Files")) return;
    e.preventDefault();
    const drop = e.target.closest(".drop");
    if (!drop) return;
    drop.classList.toggle("dragging", kind === "dragover");
    if (kind === "drop") {
      if (e.dataTransfer.files.length !== 1)
        return toast("Choose one file at a time.");
      if (drop.htmlFor === "googleFile")
        return googleFile(e.dataTransfer.files[0]);
      importFile(e.dataTransfer.files[0]).catch((err) => toast(err.message));
    }
  });
}
function desktopOn() {
  return (
    "Notification" in window &&
    Notification.permission === "granted" &&
    !!localStorage.desktop
  );
}
function reminderSettings() {
  const on = desktopOn(),
    email = s.gmail || s.appleMail;
  const mac = s.canApple && !s.canGmail;
  return `<section class="reminders">
  <div class="row between wrap"><b>Study reminders</b><span class="notifyBadge">72h before due</span></div>
  <p>Get notified about new work and deadline changes, too.</p>
  <div class="channel">
    <div class="row wrap between"><strong>Desktop alerts</strong>
      ${button("desktop", on ? "check" : "bell", on ? "Turn off" : "Enable alerts", on ? "outline" : "primary")}
    </div>
    <small>${on ? "On · Keep this tab open." : "No account needed. Keep this tab open."}</small>
  </div>
  <div class="channel">
    ${
      email
        ? `<strong>Email via ${s.appleMail ? "Apple Mail" : "Gmail"}</strong>
        <p>${esc(email)}</p>
        <div class="row wrap">${button("mailTest", "", "Send test email", "outline")}${button("disconnect", "", "Disconnect", "text", s.appleMail ? "apple" : "gmail")}</div>
        <small role="status" id="mailStatus">${esc(s.mailError || "Keep Nortivation running. You can close this tab.")}</small>`
        : `<strong>Email reminders</strong>
       <p>${mac ? "Use an account already in Mail, including Gmail. Allow your Mac to control Mail when asked." : s.canGmail ? "Allow Google to send reminders to your own address. No inbox access." : "Send reminders to your own Gmail address."}</p>
       <div class="row wrap">
       ${mac ? button("appleList", "", "Use Apple Mail", "outline") : ""}
       ${s.canGmail ? button("connect", "", "Connect Gmail", "outline", "gmail") : button("googleSetup", "", mac ? "Google setup" : "Set up Gmail", mac ? "text" : "outline", "gmail")}
       ${s.canApple && !mac ? button("appleList", "", "Use Apple Mail", "text") : ""}
       </div>`
    }
  </div>
  ${s.localGoogle && !s.gmail ? `<details><summary>Google settings</summary>${button("resetGoogle", "", "Forget imported Google file", "text")}</details>` : ""}
  </section>`;
}
async function appleList() {
  modal(
    "Email with Apple Mail",
    `<div id="mailChooser" role="status"><p>Looking for your accounts…</p><p>Allow macOS to control Mail if asked. Nortivation checks account addresses without reading your inbox.</p></div>`,
  );
  const chooser = $("#mailChooser");
  let addresses = [],
    error = "";
  try {
    addresses = await api("mail/accounts", {});
  } catch (err) {
    error = err.message;
  }
  if (!dialog.open || !chooser.isConnected) return;
  if (!addresses.length) {
    chooser.innerHTML = `<p>${esc(error || "Open Mail → Add Account on your Mac. Sign in to your email there, then try again.")}</p><div class="row wrap">${button("appleList", "sync", "Try again", "primary")}${button("settings", "", "Back", "outline")}</div>`;
    return;
  }
  chooser.innerHTML = `<form id="appleForm">
    <label>Send reminders to yourself<select name="address" required>
      ${addresses.length > 1 ? '<option value="">Choose your account</option>' : ""}
      ${addresses.map((x) => `<option value="${esc(x)}">${esc(x)}</option>`).join("")}
    </select></label>
    <p>Mail will send course names, task titles and due dates to this same address. Keep your Mac awake and Nortivation running.</p>
    <div class="row wrap"><button class="primary">Enable email reminders</button>${button("settings", "", "Back", "outline")}</div>
  </form>`;
}
function account() {
  const identity = s.identity;
  modal(
    identity ? "My account" : "Sign in",
    `<p>${identity ? "Signed in with " + esc(identity.provider) + " · " + esc(identity.label) : "Your planner works without an account."}</p>
    ${identity ? coach.status() : ""}<div class="loginButtons">${
      identity
        ? button("logout", "", "Sign out", "outline")
        : button("coach-connect", "", "Continue with ChatGPT", "chatButton") +
          button(
            s.canGmail ? "login" : "googleSetup",
            "",
            s.canGmail ? "Continue with Google" : "Google sign-in",
            "outline",
            "google",
          )
    }</div>
    <p>Your data stays in one local planner. Switching accounts does not separate your timetable or notes.</p>
    ${button("settings", "bell", "Manage reminders", "text")}`,
  );
}
function setupGoogle(purpose) {
  const mail = purpose === "gmail";
  modal(
    mail ? "Connect Gmail" : "Google sign-in",
    `<div class="googleImport">
    <p>${mail ? "Allow Gmail to send you reminders. Nortivation won’t read your inbox." : "Use Google to verify your email. This won’t turn on email reminders."}</p>
    <label class="drop" for="googleFile">${icon("upload")}<strong>Choose Google file</strong>
      <span>Drop your Google client JSON here to continue</span>
      <input id="googleFile" type="file" data-purpose="${mail ? "gmail" : "google"}" accept=".json,application/json">
    </label>
    <small>One-time setup. Your client details stay on this computer.</small>
    <div id="googleProblem" role="alert"></div>
    <details><summary>Where do I get the file?</summary>
    <ol>
      <li>Open ${link("https://console.cloud.google.com/auth/clients", "Google Cloud")}. Select your project. If prompted, complete the setup and add your email as a test user.</li>
      <li>Choose <b>Create client → Desktop app</b>. Name it Nortivation and download the JSON file. No redirect addresses to type.</li>
      ${mail ? `<li>${link("https://console.cloud.google.com/apis/library/gmail.googleapis.com", "Enable Gmail API")} in the same project.</li>` : ""}
    </ol></details>
    <div class="row wrap">${button(mail ? "settings" : "account", "left", "Back", "text")}${mail && s.canApple ? button("appleList", "", "Use Apple Mail instead", "text") : mail ? button("settings", "", "Use desktop alerts", "text") : ""}</div></div>`,
  );
}
async function startGoogle(purpose) {
  const data = await api(
    purpose === "gmail" ? "connect/gmail" : "login/google",
    {},
  );
  sessionStorage.googlePurpose = purpose;
  location.assign(data.url);
}
async function googleFile(file) {
  const input = $("#googleFile"),
    problem = $("#googleProblem");
  if (!input || input.disabled) return;
  const purpose = input.dataset.purpose;
  input.value = "";
  input.disabled = true;
  problem.textContent = "";
  try {
    let json;
    if (file.size <= 64000) {
      try {
        json = JSON.parse(await file.text());
      } catch {}
    }
    if (!input.isConnected || !dialog.open) return;
    const obj = json?.installed || json?.web;
    if (!obj?.client_id || !obj.client_secret)
      throw Error(
        "Choose the original Desktop app or Web application JSON from Google Cloud.",
      );
    const callback = location.origin + "/callback/" + purpose;
    if (
      !json.installed &&
      Array.isArray(obj.redirect_uris) &&
      !obj.redirect_uris.includes(callback)
    )
      throw Error(
        "For this web client, add " +
          callback +
          " in Google Cloud and download the updated file. Or choose a Desktop app client.",
      );
    await api("google-client", {
      client_id: obj.client_id,
      client_secret: obj.client_secret,
      desktop: !!json.installed,
    });
    await refresh();
    if (!dialog.open || !input.isConnected) return;
    await startGoogle(purpose);
  } catch (err) {
    problem.textContent = err.message;
    input.disabled = false;
  }
}

function defaults(name) {
  const match = /(\d{4}) (Winter|Fall|Spring|Summer)/i.exec(name);
  const start = match
    ? match[1] +
      { winter: "-01-01", spring: "-05-01", summer: "-05-01", fall: "-09-01" }[
        match[2].toLowerCase()
      ]
    : monday(today);
  const end = match
    ? match[1] +
      { winter: "-04-30", spring: "-06-30", summer: "-08-31", fall: "-12-31" }[
        match[2].toLowerCase()
      ]
    : plus(start, 90);
  return { name: name || "My timetable", start, end, skip: [], meetings: [] };
}
const blankRow = () => ({
  code: "",
  section: "",
  room: "",
  start: "09:00",
  end: "10:00",
  day: index(selected),
  repeat: 1,
});
function meetingRow(m) {
  return `<div class="meetRow"><input required aria-label="Course" maxlength="40" value="${esc(m.code)}" name="code" placeholder="Course">
 <input aria-label="Section" maxlength="50" name="section" value="${esc(m.section)}" placeholder="Section">
 <select aria-label="Day" name="day">${days.map((d, i) => `<option value="${i}" ${i === m.day ? "selected" : ""}>${d.slice(0, 3)}</option>`).join("")}</select>
 <input aria-label="Starts" type="time" required name="start" value="${m.start}"><input aria-label="Ends" type="time" required name="end" value="${m.end}">
 <input aria-label="Room" maxlength="90" name="room" value="${esc(m.room)}" placeholder="Room">
 <select name="repeat" required aria-label="Weeks" class="${!m.repeat ? "choose" : ""}">${["Pick week", "Weekly", "Weeks 1, 3…", "Weeks 2, 4…"].map((r, i) => `<option value="${i || ""}" ${m.repeat === i ? "selected" : ""} ${!i ? "disabled" : ""}>${r}</option>`).join("")}</select>${button("remove", "close", "", "square", "", "Remove meeting")}</div>`;
}
function editor(data, focus) {
  draft = data || structuredClone(s.term ? s.term : defaults(""));
  if (!draft.meetings.length) draft.meetings.push(blankRow());
  modal(
    data ? "Review " + draft.meetings.length + " classes" : "Edit timetable",
    `<form id="termForm"><div class="termFields">
 <label>Term<input name="name" maxlength="60" required value="${esc(draft.name)}"></label>
 <label>First day<input name="first" required type="date" value="${draft.start}"></label><label>Last day<input name="last" required type="date" value="${draft.end}"></label></div>
 <p>${data ? "Dates are estimates. Confirm against your faculty calendar. " : ""}Week 1 starts on the Monday of the first week. Skipped dates do not shift odd/even weeks.</p>
 <label>No classes on (optional, separate dates with commas)<input name="skip" value="${esc(draft.skip.join(", "))}" placeholder="YYYY-MM-DD, YYYY-MM-DD"></label>
 ${draft.warnings?.map((w) => `<p class="error">${esc(w)}</p>`).join("") || ""}
 ${draft.meetings.some((m) => !m.repeat) ? '<p id="alternating" class="error">Alternating weeks detected. Choose when each highlighted lab first meets, in week 1 or week 2.</p>' : ""}
 <div class="scrollRows"><div class="meetRow labels"><b>Course</b><b>Section</b><b>Day</b><b>Start</b><b>End</b><b>Room</b><b>Weeks</b></div><div id="rows">${draft.meetings.map(meetingRow).join("")}</div></div>
 <div class="row between wrap">${button("more", "plus", "Add class", "outline")}<span id="total">${draft.meetings.length} meetings</span><button class="primary">${data && live.term ? "Replace timetable" : "Save timetable"}</button></div></form>`,
    true,
  );
  if (data && $(".choose")) $(".choose").scrollIntoView({ block: "center" });
  if (focus != null) {
    const row = $$("#rows .meetRow")[focus];
    row.scrollIntoView({ block: "center" });
    row.querySelector("input").focus();
  }
}
const $$ = (q) => Array.from(document.querySelectorAll(q));
function alerts() {
  modal(
    "Notifications",
    `<div class="row between">${button("settings", "settings", "Settings", "text")}${button("read", "check", "Mark all read", "text", mail.briefId())}</div>${mail.inbox()}${s.alerts.map((a) => `<div class="notice"><b class="${a.read ? "" : "violet"}">${esc(a.kind)}</b><p>${esc(a.course)} · ${esc(a.title)}</p><small>${local(a.at).replace("T", " ")}${a.due ? (a.task === "quercus-access" ? " · Expires " : " · Due ") + local(a.due).replace("T", " ") : ""}</small>${a.courseNotice && notices().some((n) => n.id === a.courseNotice) ? button("notice", "", "Check original notice", "text", a.courseNotice) : ""}</div>`).join("") || "<p>New items, date changes and 72-hour reminders appear here.</p>"}`,
  );
}
function planningTasks() {
  return open()
    .filter((t) => {
      if (t.privateStudy) return false;
      if (t.source !== "Canvas" || !s.term?.meetings.length) return true;
      const d = dueDay(t);
      return (
        s.courseUpdates?.courseIds?.some((cid) =>
          t.id.startsWith("canvas-" + cid + "-"),
        ) &&
        (!d || (s.term.start <= d && d <= s.term.end))
      );
    })
    .slice(0, 20);
}
function study() {
  const items = planningTasks();
  return `<div class="card pane study" style="margin-top:18px"><h2>Plan the next seven days</h2><p>Balance your next 20 tasks with scheduled classes. Check the suggested times against your syllabus.</p>
 ${
   !items.length
     ? "<p>Add an open task to start planning.</p>"
     : `<label>Daily study budget<select id="budget">${[30, 60, 90, 120, 180, 240].map((n) => `<option value="${n}" ${n === 120 ? "selected" : ""}>${n} minutes</option>`).join("")}</select></label>
 <p>${s.ai.active ? "Use your ChatGPT plan to review the next seven days." : s.codex ? "Generate a plan with Codex signed in to ChatGPT, or copy the prompt." : "Copy your schedule and paste it into ChatGPT to make a plan."} The prompt includes numbered deadlines, busy times, the current time and your daily budget. Task names stay here.</p>
 <div class="row wrap">${s.ai.active || s.codex ? button("generate", "plan", "Ask ChatGPT", "primary") : ""}${button("copy", "external", "Copy prompt for ChatGPT", "outline")}</div>
 <p id="planStatus" role="status">${!s.codex && !s.ai.active ? "Connect a plan from Settings to ask ChatGPT directly." : ""}</p>
 ${plan ? `<h3>Suggested schedule</h3><pre>${esc(plan.plan)}</pre><h3>Task key at generation</h3><ol>${plan.titles.map((t) => `<li>${esc(t)}</li>`).join("")}</ol>` : ""}
 <h3>Current task key</h3>${items.map((t, i) => `<p><b>#${i + 1}</b> · ${esc(t.title)} · ${t.due ? local(t.due).replace("T", " ") : "No deadline"}</p>`).join("")}`
 }</div>`;
}
function promptText() {
  const busy = days.flatMap((_, i) => {
    let d = plus(today, i);
    return schedule(d)
      .filter((m) => !m.task?.privateStudy)
      .map((m) => d + " " + m.start + "–" + m.end);
  });
  return `Create a realistic seven-day study plan starting ${now} with at most ${$("#budget").value} minutes per day. Use 25-minute blocks, avoid the busy times, prioritize deadlines and flag overdue or infeasible tasks. Busy times: ${busy.join(", ")}. Task deadlines:\n${planningTasks()
    .map((t, i) => "#" + (i + 1) + " " + (t.due ? local(t.due) : "unscheduled"))
    .join("\n")}`;
}

async function act(b) {
  const { act: a, id } = b.dataset,
    t = s.tasks[id];
  if (a.startsWith("mail-")) return mail.act(a.slice(5), id, b);
  if (a.startsWith("coach-")) return coach.act(a.slice(6), id, b);
  if (a.startsWith("brief-")) return assistant.act(a.slice(6), id);
  if (["home", "calendar", "tasks", "plan"].includes(a)) {
    if (dialog.open) dialog.close();
    if (a === "calendar") {
      const stored = sessionStorage.weekDate;
      selected =
        !id &&
        /^\d{4}-\d\d-\d\d$/.test(stored) &&
        stored >= "1970-01-01" &&
        stored <= "2099-12-31" &&
        Number.isFinite(Date.parse(stored)) &&
        iso(new Date(stored)) === stored
          ? stored
          : today;
    } else selected = today;
    if (a === "tasks" && id === "all") {
      filter = "Open";
      search = "";
    }
    view = a;
    render();
    if (id === "suggestions")
      $("#weekShelf").scrollIntoView({ block: "center" });
    else window.scrollTo(0, 0);
    return;
  }
  if (["chooseCourse", "renameCourse", "removeCourse"].includes(a))
    return courseAction(a, id);
  if (a === "termDates" || a === "changePeriod")
    return termDates(a === "changePeriod");
  if (a === "goTerm") {
    view = "calendar";
    selected = id;
    dialog.close();
    return render();
  }
  if (a === "collapsePlan") {
    const body = $(".planBody");
    body.hidden = !body.hidden;
    localStorage.planCollapsed = body.hidden ? "1" : "0";
    b.setAttribute("aria-expanded", String(!body.hidden));
    b.setAttribute(
      "aria-label",
      (body.hidden ? "Expand" : "Collapse") + " study plan",
    );
    return;
  }
  if (a === "buildWeek") {
    const w = monday(selected);
    if (!weekTasks(w).some((t) => !t.done) && !s.weekPlans[w]) {
      $("#weekShelf").scrollIntoView({ block: "nearest" });
      return toast("Pick a suggestion or add a task for this week first.");
    }
    return makeWeek(w);
  }
  if (a === "clearWeek") {
    if (
      !confirm(
        "Remove upcoming generated blocks for this week? Fixed times, tasks and study history will stay.",
      )
    )
      return;
    await api("week-plan", { week: id, clear: true });
    dialog.close();
    await refresh();
    return toast("Upcoming study blocks cleared.");
  }
  if (a === "limits") return availability();
  if (a === "newCourse") {
    $(".coursesCard").scrollIntoView({ block: "nearest" });
    return $("#courseName").focus({ preventScroll: true });
  }
  if (a === "noDeadline") {
    const due = $("#assignDue");
    due.disabled = !due.disabled;
    updateDeadlineMode();
    if (!due.disabled) due.focus();
    return;
  }
  if (a === "close") return dialog.close();
  if (a === "settings") return settings(id === "quercus");
  if (a === "resumeQuercus") return changeSchoolSync("resume", id);
  if (a === "pauseQuercus") return changeSchoolSync("pause", id);
  if (a === "setupCalendar") return calendarAction("start", id);
  if (a === "cancelCalendar") return calendarAction("close", id);
  if (a === "testQuercus") return developerForm();
  if (a === "alerts") return alerts();
  if (a === "read") {
    await api("read", { brief: id });
    await refresh();
    return alerts();
  }
  if (a === "share") {
    try {
      await navigator.clipboard.writeText(downloadURL);
      toast("Download link copied. Paste it to share the app.");
    } catch {
      modal(
        "Share Nortivation",
        `<p>Copy this public download link.</p><input aria-label="Download link" readonly value="${downloadURL}">`,
      );
    }
    return;
  }
  if (a === "account") return account();
  if (a === "logout") {
    const outcome = await api("signout", {});
    coach.reset();
    plan = null;
    await refresh();
    dialog.close();
    return toast(
      outcome.revoked
        ? "Signed out. Your local planner stays on this device."
        : "Signed out locally. Check Login connections in ChatGPT to revoke access.",
    );
  }
  if (a === "login" && id === "google") return startGoogle(id);
  if (a === "appleList") return appleList();
  if (a === "mailTest") {
    const msg = $("#mailStatus");
    msg.textContent = "Requesting a test email…";
    try {
      await api("mail/test", {});
      msg.textContent = "Test requested. Check your inbox or Sent folder.";
    } catch (err) {
      msg.textContent = err.message;
    }
    return;
  }
  if (a === "resetGoogle") {
    if (
      !confirm(
        "Remove this local Google configuration? Your planner and signed-in profile will stay.",
      )
    )
      return;
    await api("google-client/remove", {});
    await refresh();
    return settings();
  }
  if (a === "login") {
    location.assign((await api("login/" + id, {})).url);
    return;
  }
  if (a === "googleSetup") return setupGoogle(id);
  if (a === "slot") {
    const [day, time] = id.split("T");
    return taskForm(null, day, time);
  }
  if (a === "focusPicker") return focusPicker();
  if ((a === "pickWeek" || a === "focusRow") && b.closest("dialog") && t) {
    const form = b.closest("#taskForm") || dialog.querySelector("#localEffort");
    if (form) {
      const fields = Object.fromEntries(new FormData(form));
      const changed =
        form.id === "taskForm" &&
        (fields.title !== t.title ||
          fields.course !== t.course ||
          (fields.day || "") !== (t.block?.day || "") ||
          fields.start !== t.block?.start ||
          fields.end !== t.block?.end ||
          fields.due !== (t.due ? local(t.due) : ""));
      if (
        changed ||
        readEffort(fields).estimatedHours !== (t.estimatedHours ?? null) ||
        fields.priority !== (t.priority || "Normal")
      )
        return toast("Save your changes first.");
    }
  }
  if (a === "pickWeek" || a === "unpickWeek") {
    const week = monday(selected),
      adding = a === "pickWeek";
    if (!t) return toast("This task is no longer available.");
    await api("week-choice", { task: id, week, selected: adding });
    if (b.closest("dialog") && dialog.open) dialog.close();
    await refresh();
    return toast(
      adding
        ? "Added to " + spanText(week)
        : "Removed from this week. The task is still in Tasks.",
    );
  }
  if (a === "showTimer") return showTimer();
  if (a === "openFloating") return floating.open();
  if (a === "history") return studyHistory();
  if (a === "editTime") return editTime(id);
  if (a === "deleteTime") {
    if (confirm("Delete this study interval and subtract its time?")) {
      await changeTimer("delete", { record: id });
      studyHistory();
    }
    return;
  }
  if (a === "start")
    return changeTimer("start", { task: chosen, week: monday(selected) });
  if (["pause", "resume", "finish"].includes(a)) {
    await changeTimer(a);
    if (a === "finish") toast("Time saved in History");
    return;
  }
  if (a === "focusRow") {
    if (s.focus.active?.task !== id && (!t || !withinWeek(t, monday(selected))))
      return toast("Add the task to this week first.");
    const current = s.focus.active;
    if (
      current &&
      current.task !== id &&
      !confirm("Save the current timer and switch to " + t.title + "?")
    )
      return;
    dialog.close();
    if (current?.task === id) {
      await changeTimer(current.since == null ? "resume" : "pause");
      return showTimer();
    }
    if (current) {
      await changeTimer("finish");
    }
    await changeTimer("start", { task: id, week: monday(selected) });
    showTimer();
    toast(uiText("Timing ", "正在计时 · ") + t.title);
    return;
  }
  if (a === "import") return upload();
  if (a === "edit") return editor();
  if (a === "more") {
    $("#rows").insertAdjacentHTML("beforeend", meetingRow(blankRow()));
    $("#rows").lastElementChild.querySelector("input").focus();
  }
  if (a === "remove") b.closest(".meetRow").remove();
  if (a === "more" || a === "remove") {
    if (!$(".choose")) $("#alternating")?.remove();
    $("#total").textContent = $("#rows").children.length + " meetings";
    return;
  }
  if (a === "addTask") {
    return taskForm(null, b.closest("dialog") ? selected : undefined);
  }
  if (a === "task") return taskForm(t);
  if (a === "notices") return showNotices(id);
  if (a === "notice") {
    const n = notices().find((n) => n.id === id);
    return n ? noticeDetail(n) : showNotices();
  }
  if (a === "noticeJump") {
    selected = id;
    view = "calendar";
    dialog.close();
    render();
    $(".calTitle").scrollIntoView({ block: "start" });
    return;
  }
  if (a === "noticePref" || a === "hideNotice") {
    await api(
      "course-updates",
      a === "hideNotice" ? { action: "hide", marker: id } : { action: id },
    );
    await refresh();
    if (a === "noticePref") return settings();
    dialog.close();
    return toast("Hidden. Restore hidden notes in Settings.");
  }
  if (a === "meeting") return assistant.open(b.dataset.date, Number(id));
  if (a === "editOne") return editor(null, Number(id));
  if (a === "day") {
    selected = id;
    modal(
      pretty(id, { weekday: "long", month: "long", day: "numeric" }),
      `${dayNotes(id).map(noticeRow).join("")}<h3>Schedule</h3>${schedule(id).map(agendaItem).join("") || "<p>No events scheduled</p>"}<h3>Due</h3>${
        open()
          .filter((t) => dueDay(t) === id)
          .map((t) => taskRow(t))
          .join("") || "<p>No deadlines</p>"
      }${button("addTask", "plus", "Add task", "primary")}`,
    );
  }
  if (a === "filter") filter = id;
  if (a === "week" || a === "agenda") mode = a;
  if (
    [
      "prev",
      "next",
      "todoBack",
      "todoForward",
      "planBack",
      "planForward",
    ].includes(a)
  ) {
    const next = plus(selected, a === "prev" || a.endsWith("Back") ? -7 : 7);
    if (next < "1970-01-01" || next > "2099-12-31")
      return toast("Select a week between 1970 and 2099.");
    selected = next;
  }
  if (a === "today") selected = today;
  if (a === "termStart") selected = s.term.start;

  if (a === "toggle" || a === "delete") {
    if (
      a === "delete" &&
      !confirm("Delete this personal task? Its study history will stay.")
    )
      return;
    plan = null;
    {
      await api(
        "tasks/" +
          id +
          "/" +
          (a === "delete" ? "delete" : t.done ? "open" : "done"),
        {},
      );
      await refresh();
    }
    dialog.close();
  }
  if (a === "sync") {
    if ((!s.canvas && !s.feed) || schoolBlocked(s.developer)) return settings();
    b.classList.add("spin");
    try {
      const result = await api("sync", {});
      await refresh();
      toast(
        result.status === "busy" || s.syncing
          ? "Sync in progress"
          : s.error ||
              (result.status === "synced"
                ? "Sync completed"
                : "Check the connection in Settings."),
      );
    } finally {
      b.classList.remove("spin");
    }
    return;
  }
  if (a === "desktop") {
    if (!("Notification" in window))
      return toast("Desktop alerts are unavailable in this browser.");
    if (localStorage.desktop && Notification.permission === "granted")
      delete localStorage.desktop;
    else if ((await Notification.requestPermission()) === "granted")
      localStorage.desktop = String(Date.now() / 1000);
    else throw Error("Allow notifications in your browser settings.");
    return settings();
  }
  if (a === "removeFeed") {
    if (
      !confirm(
        schoolText(
          "Remove this calendar and its synced tasks? A separately configured calendar may resume. To keep your tasks, choose Pause sync instead.",
          "确定移除日历和已同步的任务吗？单独配置的日历可能恢复同步。想保留任务请使用「暂停同步」。",
        ),
      )
    )
      return;
    return calendarAction("remove", id, "");
  }
  if (a === "connect" && id === "gmail") return startGoogle(id);
  if (a === "connect") {
    if (
      id === "canvas" &&
      !s.canvas &&
      s.feed &&
      !confirm(
        schoolText(
          "After a successful school sign-in and sync, replace the calendar checklist with Canvas assignments? Your personal tasks will stay.",
          "学校登录并同步成功后，是否用 Canvas 作业替换日历订阅事项？个人任务会保留。",
        ),
      )
    )
      return;
    const { url } = await api("connect/" + id, {});
    if (id === "canvas") sessionStorage.schoolSignIn = "1";
    location.href = url;
    return;
  }
  if (a === "disconnect") {
    if (
      !confirm(
        id === "canvas"
          ? schoolText(
              "Remove synced tasks and disconnect Canvas? A configured calendar feed will resume.",
              "确定移除已同步的任务并断开 Canvas 连接吗？已配置的日历订阅会恢复同步。",
            )
          : id === "apple"
            ? "Stop future Apple Mail reminders?"
            : "Stop Gmail alerts and forget the local token?",
      )
    )
      return;
    await api("disconnect/" + id, {});
    await refresh();
    return settings();
  }
  if (a === "ics") {
    const url = URL.createObjectURL(await api("export", undefined, true));
    const l = document.createElement("a");
    l.download = "nortivation.ics";
    l.href = url;
    l.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    return;
  }
  if (a === "copy") {
    await navigator.clipboard.writeText(promptText());
    return modal(
      "Prompt copied",
      `<p>Paste the numbered schedule in a new ChatGPT conversation. Match task numbers to the key on this page.</p>${link("https://chatgpt.com/", "Open ChatGPT")}`,
    );
  }
  if (a === "generate") {
    $("#planStatus").textContent = "Building your plan…";
    try {
      plan = await api("plan", {
        minutes: Number($("#budget").value),
        direct: s.ai.active,
      });
    } finally {
      if ($("#planStatus")) $("#planStatus").textContent = "";
    }
  }
  render();
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]");
  if (!b || b.disabled) return;
  b.disabled = true;
  try {
    await act(b);
  } catch (err) {
    b.classList.remove("spin");
    toast(err.message);
  } finally {
    b.disabled = false;
  }
});
document.addEventListener("input", (e) => {
  if (e.target.id === "assignDue") e.target.dataset.edited = "1";
  if (e.target.id === "search") {
    search = e.target.value;
    $("#results").innerHTML = results();
  }
});
document.addEventListener("change", async (e) => {
  const el = e.target;
  try {
    if (el.dataset.floatingSetting) {
      el.disabled = true;
      await floating.save(el.dataset.floatingSetting, el.checked);
      return;
    }
    if (el.id === "focusTask") {
      chosen = el.value;
      el.title = el.selectedOptions[0].textContent;
      tick();
      await floating.select(chosen);
      return;
    }
    if (el.id === "planDate") {
      if (!el.value || !el.validity.valid) return;
      selected = el.value;
      return render();
    }
    if (el.id === "assignCourse") chooseCourse(el.value);
    if (el.id === "assignDue") el.dataset.edited = "1";
    if (el.id === "zone") {
      await api("zone", { zone: el.value });

      await refresh();
      toast("Time zone saved");
    }
    if (el.name === "repeat") {
      el.classList.remove("choose");
      if (!$(".choose")) $("#alternating")?.remove();
    }
    if (el.id === "book")
      $("#schedule").disabled = $("#schedule").hidden = !el.checked;
    if (el.name === "start" && el.form?.id === "taskForm" && el.value) {
      el.form.elements.end.value = clockValue(
        Math.min(1439, minutes(el.value) + 60),
      );
    }
    if (["file", "inlineFile"].includes(el.id) && el.files[0]) {
      const file = el.files[0];
      el.value = "";
      await importFile(file);
    }
    if (el.id === "googleFile" && el.files[0]) await googleFile(el.files[0]);
  } catch (err) {
    toast(err.message);
  }
});
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target,
    fields = Object.fromEntries(new FormData(f));
  const b = e.submitter;
  if (b) b.disabled = true;
  try {
    if (f.id.startsWith("mail")) return await mail.submit(f, fields);
    if (f.id === "noticeTask") {
      const n = notices().find((n) => n.id === f.dataset.marker);
      if (!n) throw Error("This note changed. Reopen the calendar.");
      const week = monday(n.day || selected);
      await api("tasks", { title: fields.title, course: n.course, week });
      selected = week;
      view = "calendar";
      dialog.close();
      await refresh();
      return toast("Added to weekly to-do. Edit the task to set a deadline.");
    }
    if (f.id === "appleForm") {
      await api("mail/apple", fields);
      await refresh();
      if (dialog.open && f.isConnected) settings();
      return toast("Email reminders enabled. Send a test to check delivery.");
    }
    if (f.id === "localEffort") {
      await api(
        "effort/" + encodeURIComponent(f.dataset.id),
        readEffort(fields),
      );
      dialog.close();
      await refresh();
      return toast("Saved locally. Generate a plan to use your changes.");
    }
    if (f.id === "quercusTest") {
      await testSchool(f, fields);
      return;
    }
    if (f.id === "datesForm") {
      await api("term-dates", {
        ...fields,
        previous: f.dataset.previous || null,
      });
      selected = fields.start;
      dialog.close();
      await refresh();
      return toast("Term saved. This is your first week.");
    }
    if (f.id === "limitsForm") {
      const limits = {
        start: fields.start,
        end: fields.end,
        daily: days.map((d, i) => Number(fields["day" + i]) * 60),
      };
      await makeWeek(f.dataset.week, limits);
      return;
    }
    if (f.id === "assignmentForm") {
      await submitAssignment(f, fields);
      return;
    }
    if (["courseForm", "renameForm"].includes(f.id)) {
      await saveCourse(f, fields);
      return;
    }
    if (f.id === "editTimeForm") {
      const [h, m, sec] = fields.duration.split(":").map(Number);
      await changeTimer("edit", {
        record: f.dataset.id,
        duration: (h * 3600 + m * 60 + sec) * 1000,
      });
      return studyHistory();
    }
    if (f.id === "feedForm") {
      const url = fields.url.trim();
      f.reset();
      if (!url)
        return toast(
          schoolText(
            "Paste your private calendar link.",
            "请粘贴私密日历链接。",
          ),
        );
      await calendarAction("checking", f.dataset.id, url);
      return;
    }
    if (f.id === "termForm") {
      if (fields.first > fields.last)
        throw Error("The last day must be on or after the first day.");
      const meetings = $$("#rows .meetRow").map((row) =>
        Object.fromEntries(
          Array.from(row.querySelectorAll("input,select")).map((el) => [
            el.name,
            el.tagName === "SELECT" ? Number(el.value) : el.value.trim(),
          ]),
        ),
      );
      const { name, first: start, last: end } = fields;
      const skip = fields.skip
        .split(",")
        .map((d) => d.trim())
        .filter(Boolean);
      if (skip.some((d) => !/^\d{4}-\d\d-\d\d$/.test(d)))
        throw Error("Use YYYY-MM-DD for skipped dates, separated by commas.");
      if (meetings.some((m) => m.end <= m.start))
        throw Error("End time must be later than start time.");
      if (!meetings.length && !confirm("Clear all meetings?")) return;
      if (
        live.term &&
        draft.warnings &&
        !confirm("Replace the current timetable? Tasks will stay.")
      )
        return;
      await api("term", { name, start, end, skip, meetings });
      selected = today >= start && today <= end ? today : start;
      if ($("#assignCourse") && !$("#assignTitle").value)
        delete $("#assignCourse").dataset.key;
      view = "calendar";
    } else {
      if (!fields.title.trim()) throw Error("Give your task a name.");
      Object.assign(fields, readEffort(fields));
      fields.due = fields.due || null;
      if (fields.start && fields.end <= fields.start)
        throw Error("Choose a later end time.");
      fields.block = fields.day
        ? { day: fields.day, start: fields.start, end: fields.end }
        : null;
      fields.week = s.tasks[f.dataset.id]?.week || monday(selected);
      for (const key of ["day", "start", "end"]) delete fields[key];
      await api("tasks" + (f.dataset.id ? "/" + f.dataset.id : ""), fields);
      if (view === "calendar") {
        if (fields.block) selected = fields.block.day;
        else if (fields.due) selected = fields.due.slice(0, 10);
      }
      filter = "Open";
      search = "";
    }
    plan = null;
    dialog.close();
    await refresh();
    toast(
      f.id === "termForm"
        ? "Timetable saved. Click any free time to add a task."
        : "Task saved",
    );
    if (f.id === "termForm" && view === "calendar")
      $(".calTitle").scrollIntoView({ block: "start" });
  } catch (err) {
    toast(err.message);
  } finally {
    if (b) b.disabled = false;
  }
});
dialog.addEventListener("close", () => {
  // The browser queues close events. A sign-in can already have reopened Settings.
  if (dialog.open) return;
  leaveCalendar();
  if ($("#quercusTest")) $("#quercusTest").reset();
  mail.cleanup();
  document.body.append($("#toast"));
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refresh(false).catch(() => {});
});
refresh()
  .then(() => {
    if (location.hash) {
      const purpose = sessionStorage.googlePurpose;
      delete sessionStorage.googlePurpose;
      const connected = location.hash === "#connected";
      if (sessionStorage.aiLogin) {
        delete sessionStorage.aiLogin;
        history.replaceState(null, "", "/");
        if (connected && s.ai.active) {
          view = "plan";
          render();
          if (s.ai.welcome) coach.welcome();
          return;
        }
        account();
        return toast(
          connected
            ? "Signed in without plan access. Check your ChatGPT permissions."
            : "Authorization did not finish. You can still study offline.",
        );
      }
      if (sessionStorage.schoolSignIn) {
        delete sessionStorage.schoolSignIn;
        history.replaceState(null, "", "/");
        settings(true);
        if (!connected || !s.canvas)
          toast(
            schoolText(
              "Sign-in did not finish. Please try again.",
              "登录未完成，请重试。",
            ),
          );
        return;
      }
      if (purpose === "gmail") settings();
      if (purpose === "google" && !connected) account();
      toast(
        connected
          ? purpose === "gmail" && s.gmail
            ? "Gmail connected. Try a test email."
            : "Account connected"
          : purpose === "gmail"
            ? "Gmail was not connected. Allow sending and check the Gmail API, then retry."
            : "Sign-in cancelled or unsuccessful. Please try again.",
      );
      history.replaceState(null, "", "/");
    }
  })
  .catch(() => toast("Start your local Nortivation server and reload."));
setInterval(
  () =>
    refresh(false).catch(() =>
      toast("Local server unavailable. Reconnecting…"),
    ),
  15000,
);
