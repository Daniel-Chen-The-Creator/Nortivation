// The opener owns one refresh loop. Both browser surfaces call the same
// versioned focus commands. The packaged app delegates the window to Tk.
export function createFloating({
  api,
  refresh,
  state,
  week,
  selection,
  command,
  home,
  toast,
  tick,
  icon,
  duration,
}) {
  const labels = {
    enabled: "Enable floating timer",
    autoOpen: "Auto-open when focus starts",
    alwaysOnTop: "Always on top",
    rememberPosition: "Remember window position",
    compact: "Compact mode",
    showTask: "Show current task",
    showCourse: "Show current course",
  };
  const canPip = () =>
    typeof window.documentPictureInPicture?.requestWindow === "function";
  const size = (compact) =>
    compact ? { width: 220, height: 92 } : { width: 280, height: 155 };
  const channel =
    typeof BroadcastChannel === "function"
      ? new BroadcastChannel("nortivation-focus")
      : null;
  let surface,
    opening = false,
    busy = false,
    runClock,
    signal,
    lease,
    resetUntil = 0;
  let latest,
    received = 0,
    wall = 0,
    reconciling = false,
    selecting = Promise.resolve();
  const snapshot = () => state()?.floating;
  const prefs = () => snapshot()?.prefs;
  const native = () => snapshot()?.native;
  const broadcast = () => channel?.postMessage("invalidate");
  const errorMessage = (e) =>
    toast(e.message || "Check the local planner and try again.");
  function schedule(owner = window) {
    if (runClock) runClock.owner.clearInterval(runClock.handle);
    runClock = { owner, handle: owner.setInterval(tick, 250) };
  }
  schedule();
  function elapsed() {
    if (!latest || !["running", "paused"].includes(latest.status)) return 0;
    return (
      latest.elapsedMs +
      (latest.status === "running"
        ? Math.max(0, performance.now() - received)
        : 0)
    );
  }
  function settings() {
    const p = prefs();
    if (!p) return "";
    const help = native()
      ? "The desktop app keeps a separate window open when the planner is minimized."
      : canPip()
        ? "Your browser controls placement and always-on-top behavior. Leave this tab open."
        : "In-page mode only. This browser cannot keep the timer above other apps.";
    return `<section id="floatingSettings"><div class="row between wrap"><b>Floating Timer</b><small>${native() ? "Desktop window" : canPip() ? "Picture-in-picture" : "In-page only"}</small></div>
    <p>${help}</p><div class="floatOptions">${Object.entries(labels)
      .map(([key, title]) => {
        const unavailable =
          !native() && ["alwaysOnTop", "rememberPosition"].includes(key);
        return `<label><input type="checkbox" data-floating-setting="${key}" ${p[key] ? "checked" : ""} ${unavailable || (!p.enabled && key !== "enabled") ? "disabled" : ""}>${title}${unavailable ? " (desktop only)" : ""}</label>`;
      })
      .join("")}</div></section>`;
  }
  function updateSettings() {
    const p = prefs();
    if (!p) return;
    for (const el of document.querySelectorAll("[data-floating-setting]")) {
      const key = el.dataset.floatingSetting;
      el.disabled =
        (!p.enabled && key !== "enabled") ||
        (!native() && ["alwaysOnTop", "rememberPosition"].includes(key));
      el.checked = p[key];
    }
  }
  async function save(key, value) {
    if (!Object.hasOwn(labels, key)) return;
    try {
      await api("floating/settings", { [key]: value });
      broadcast();
      await refresh();
    } finally {
      updateSettings();
    }
  }
  function select(task) {
    const request = { task, week: week() };
    selecting = selecting
      .catch(() => {})
      .then(async () => {
        await api("floating/select", request);
        broadcast();
      })
      .finally(() => refresh(false));
    return selecting;
  }
  // Only the desktop needs a server wake-up: browser tabs share invalidations
  // through BroadcastChannel. No task names or study data cross this channel.
  async function watch(controller) {
    const { signal } = controller;
    while (!signal.aborted && native()) {
      const after = snapshot().generation;
      try {
        const r = await fetch("/api/floating/watch?after=" + after, {
          signal,
          headers: { "X-Nortivation": "1" },
        });
        if (!r.ok) throw Error();
        const next = await r.json();
        if (next.generation !== snapshot().generation && !signal.aborted)
          await refresh(false);
      } catch {
        if (signal.aborted) return;
        await new Promise((resolve) => setTimeout(resolve, 2500));
      }
    }
  }
  function sync() {
    const f = snapshot();
    if (!f) return;
    if (latest?.version !== f.version) resetUntil = 0;
    received = performance.now();
    wall = Date.now();
    latest = f;
    if (native() && !signal) {
      signal = new AbortController();
      watch(signal);
    }
    if (!f.prefs.enabled || native()) close();
    updateSettings();
    if (surface) paint();
  }
  function clock(ms) {
    // Some browser monotonic clocks stop across sleep. Reconcile a clock gap
    // with the server even if the planner is hidden behind another application.
    if (
      latest?.status === "running" &&
      !reconciling &&
      Math.abs(Date.now() - wall - (performance.now() - received)) > 2000
    ) {
      reconciling = true;
      wall = Date.now() - (performance.now() - received);
      refresh(false)
        .catch(() => {})
        .finally(() => {
          reconciling = false;
        });
    }
    if (!surface) return;
    const shown = duration(ms);
    if (surface.digits.textContent !== shown)
      surface.digits.textContent = shown;
    if (resetUntil && performance.now() >= resetUntil) {
      resetUntil = 0;
      paint();
    }
  }
  function control(key, title, pic) {
    return `<button type="button" data-timer="${key}" aria-label="${title}" title="${title}">${pic ? icon(pic) : title}</button>`;
  }
  function build(pip) {
    const doc = pip?.document || document;
    if (pip) {
      doc.title = "Nortivation · Focus Timer";
      doc.documentElement.lang = "en";
      doc.documentElement.classList.add("focusPip");
      const style = doc.createElement("link");
      style.rel = "stylesheet";
      style.href = new URL("/floating.css", location.href).href;
      doc.head.append(style);
    }
    const root = doc.createElement("section");
    root.className = "floatingTimer" + (pip ? "" : " inPageTimer");
    root.setAttribute("aria-label", "Floating Focus Timer");
    root.innerHTML = `<div class="floatHead"><img src="${location.origin}/mark.svg" alt="" width="18" height="18"><b>Focus Timer</b>
    ${control("small", "Compact mode", "compact")}${control("return", "Return to planner", "external")}${control("close", "Close floating timer", "close")}</div>
    <div class="floatLabel"></div>
    <div class="floatTime"><span role="timer">00:00:00</span>${control("expand", "Expand timer", "expand")}</div>
    <div class="floatControls">${control("main", "Start")}${control("reset", "Reset")}${control("finish", "Finish")}</div>
    <div class="floatError" role="status"></div>
    ${pip ? "" : '<small class="floatLimit">In this tab only · Cannot stay above other apps</small>'}`;
    doc.body.append(root);
    const abort = new AbortController();
    surface = { root, pip, abort, digits: root.querySelector("[role=timer]") };
    root.addEventListener("click", handle, { signal: abort.signal });
    if (pip) {
      pip.addEventListener("pagehide", () => detach(root), {
        once: true,
        signal: abort.signal,
      });
      schedule(pip);
    } else {
      drag(root, abort.signal);
      toast("In-page timer only. It cannot stay above other apps.");
    }
    paint();
    root.querySelector('[data-timer="main"]').focus({ preventScroll: true });
  }
  function drag(root, signal) {
    let start;
    const clamp = (x, y) => {
      const { width, height } = root.getBoundingClientRect();
      root.style.left = Math.max(0, Math.min(innerWidth - width, x)) + "px";
      root.style.top = Math.max(0, Math.min(innerHeight - height, y)) + "px";
      root.style.bottom = root.style.right = "auto";
    };
    root.addEventListener(
      "pointerdown",
      (e) => {
        if (e.button || e.target.closest("button")) return;
        start = {
          x: e.clientX - root.offsetLeft,
          y: e.clientY - root.offsetTop,
        };
        root.setPointerCapture(e.pointerId);
      },
      { signal },
    );
    root.addEventListener(
      "pointermove",
      (e) => {
        if (start && root.hasPointerCapture(e.pointerId))
          clamp(e.clientX - start.x, e.clientY - start.y);
      },
      { signal },
    );
    root.addEventListener("lostpointercapture", () => (start = null), {
      signal,
    });
    const resize = () => {
      if (root.style.left) clamp(root.offsetLeft, root.offsetTop);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(root);
    signal.addEventListener("abort", () => observer.disconnect(), {
      once: true,
    });
    window.addEventListener("resize", resize, { signal });
  }
  function detach(root) {
    if (!surface || root !== surface.root) return;
    surface.abort.abort();
    surface = null;
    root.remove();
    resetUntil = 0;
    lease?.();
    lease = null;
    schedule();
  }
  function close() {
    if (!surface) return;
    const { root, pip } = surface;
    detach(root);
    if (pip && !pip.closed) pip.close();
  }
  function focus() {
    if (!surface) return false;
    if (surface.pip?.closed) {
      detach(surface.root);
      return false;
    }
    surface.pip?.focus();
    surface.root
      .querySelector('[data-timer="main"]')
      .focus({ preventScroll: true });
    return true;
  }
  function paint() {
    if (!surface) return;
    const { root, pip } = surface;
    const p = prefs(),
      f = snapshot(),
      active = state().focus.active;
    const compact = p.compact;
    const resize = root.classList.contains("isCompact") !== compact;
    root.classList.toggle("isCompact", compact);
    if (resize && pip) {
      const { width, height } = size(compact);
      if (
        Math.abs(pip.innerWidth - width) > 4 ||
        Math.abs(pip.innerHeight - height) > 4
      ) {
        try {
          pip.resizeBy(width - pip.innerWidth, height - pip.innerHeight);
        } catch {}
      }
    }
    const label = root.querySelector(".floatLabel");
    const task = state().tasks[active?.task ?? selection()];
    const caption = [
      p.showTask ? task?.title || active?.title : "",
      p.showCourse ? task?.course : "",
    ].filter(Boolean);
    label.textContent =
      caption.join(" · ") ||
      (!task && p.showTask
        ? "General study"
        : f.status === "running"
          ? "Studying"
          : f.status === "paused"
            ? "Paused"
            : "Focus");
    label.title = label.textContent;
    const button = (key, name, disabled = false) => {
      const el = root.querySelector('[data-timer="' + key + '"]');
      el.textContent = name;
      el.setAttribute("aria-label", name);
      el.title = name;
      el.disabled = busy || disabled;
    };
    button(
      "main",
      active ? (active.since == null ? "Resume" : "Pause") : "Start",
    );
    button("reset", resetUntil ? "Confirm" : "Reset", !active);
    button("finish", "Finish", !active);
    clock(elapsed());
  }
  async function handle(e) {
    const item = e.target.closest("[data-timer]");
    if (!item || item.disabled || !surface) return;
    const key = item.dataset.timer;
    if (key === "return") {
      window.focus();
      home();
      close();
      return;
    }
    if (key === "close") {
      close();
      return;
    }
    if (busy) return;
    const { root } = surface;
    const error = root.querySelector(".floatError");
    error.textContent = "";
    if (key === "reset" && !resetUntil) {
      resetUntil = performance.now() + 4000;
      paint();
      return;
    }
    resetUntil = 0;
    busy = true;
    paint();
    try {
      if (key === "small" || key === "expand")
        await save("compact", key === "small");
      else {
        const active = state().focus.active;
        const action =
          key === "main"
            ? active
              ? active.since == null
                ? "resume"
                : "pause"
              : "start"
            : key;
        await command(
          action,
          action === "start" ? { task: selection(), week: week() } : {},
        );
      }
    } catch (err) {
      error.textContent = err.message || "Check the planner and retry.";
    } finally {
      busy = false;
      paint();
    }
  }
  async function openBrowser() {
    if (!prefs()?.enabled || focus()) return;
    let pip;
    if (canPip()) {
      try {
        pip = await window.documentPictureInPicture.requestWindow(
          size(prefs().compact),
        );
      } catch {
        /* Permission or platform restriction: use the labelled in-page view. */
      }
    }
    if (!prefs()?.enabled || native()) {
      pip?.close();
      return;
    }
    try {
      build(pip);
    } catch (e) {
      close();
      pip?.close();
      throw e;
    }
  }
  async function open() {
    if (!prefs()?.enabled || opening || focus()) return;
    opening = true;
    try {
      if (native()) {
        await selecting.catch(() => {});
        await api("floating/open", { task: selection(), week: week() });
      } else if (navigator.locks) {
        // Keep a same-origin lease until pagehide, including a second planner tab.
        let notify;
        const ready = new Promise((yes, no) => (notify = { yes, no }));
        navigator.locks
          .request(
            "nortivation-floating-timer",
            { ifAvailable: true },
            async (lock) => {
              if (!lock) {
                channel?.postMessage("focus");
                toast("A timer window is already open in another planner tab.");
                notify.yes();
                return;
              }
              const released = new Promise((done) => (lease = done));
              try {
                await openBrowser();
                notify.yes();
                if (surface) await released;
              } finally {
                lease = null;
              }
            },
          )
          .catch(notify.no);
        await ready;
      } else await openBrowser();
    } finally {
      opening = false;
    }
  }
  function beforeStart() {
    if (!native() && prefs()?.autoOpen && !surface) open().catch(errorMessage);
  }
  function changed(started) {
    broadcast();
    if (started && native() && prefs()?.autoOpen) open().catch(errorMessage);
  }
  channel?.addEventListener("message", (e) => {
    if (e.data === "focus") focus();
    if (e.data === "invalidate") refresh(false).catch(() => {});
  });
  window.addEventListener("pagehide", () => {
    signal?.abort();
    signal = null;
    close();
    runClock.owner.clearInterval(runClock.handle);
  });
  window.addEventListener("pageshow", (e) => {
    if (e.persisted) {
      schedule();
      refresh().catch(errorMessage);
    }
  });
  return {
    settings,
    save,
    select,
    sync,
    open,
    clock,
    elapsed,
    beforeStart,
    changed,
  };
}
