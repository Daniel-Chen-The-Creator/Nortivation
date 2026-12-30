// Temporary, user-approved calendar handoff. No login form, cookies or browser
// profile are read. Only Canvas's visible Calendar Feed dialog supplies a link.
"use strict";
const readline = require("node:readline");
const { setTimeout: pause } = require("node:timers/promises");
const origin = "https://q.utoronto.ca";
const startUrl = origin + "/calendar";
const feedPattern =
  /^https:\/\/q\.utoronto\.ca\/feeds\/calendars\/[a-zA-Z0-9_-]+\.ics$/;

function calendarPage(url) {
  try {
    const loc = new URL(url);
    return (
      loc.origin === origin &&
      !loc.username &&
      !loc.password &&
      /^\/calendar\/?$/.test(loc.pathname)
    );
  } catch {
    return false;
  }
}

async function inspect(page, allowOpen) {
  if (!calendarPage(page.url())) return null;
  // Check and operate on this exact document together. Never let a locator
  // retry against a sign-in page, another course or an embedded frame.
  const result = await page.evaluate(
    ({ origin, allowOpen, pattern }) => {
      const loc = new URL(window.location.href);
      if (
        window.top !== window ||
        loc.origin !== origin ||
        loc.username ||
        loc.password ||
        !/^\/calendar\/?$/.test(loc.pathname)
      )
        return null;
      const unique = (parent, selector) => {
        const nodes = parent.querySelectorAll(selector);
        return nodes.length === 1 ? nodes[0] : null;
      };
      const visible = (el) =>
        el?.isConnected &&
        el.getClientRects().length &&
        el.offsetWidth &&
        el.offsetHeight &&
        (!el.checkVisibility || el.checkVisibility({ checkOpacity: true })) &&
        getComputedStyle(el).visibility === "visible" &&
        !el.closest('[hidden], [inert], [aria-hidden="true"]');
      const box = unique(document, "div#calendar_feed_box");
      const opener = unique(
        document,
        "#calendar-feed button#calendar-feed-button",
      );
      if (!box || !opener) return null;
      if (!visible(box)) {
        if (
          !allowOpen ||
          document.readyState !== "complete" ||
          !visible(opener) ||
          opener.disabled ||
          opener.form ||
          opener.closest('a[href], [aria-disabled="true"]')
        )
          return null;
        opener.click();
        return "opening";
      }
      const field = unique(box, "input#calendar-feed-url-input");
      const link = unique(box, "a[href]");
      if (
        !visible(field) ||
        !visible(link) ||
        field.type !== "text" ||
        field.form ||
        field.disabled
      )
        return null;
      const url = field.value;
      if (
        url.length > 4096 ||
        !new RegExp(pattern).test(url) ||
        url !== field.defaultValue ||
        url !== link.getAttribute("href")
      )
        return null;
      return url;
    },
    { origin, allowOpen, pattern: feedPattern.source },
  );
  if (!calendarPage(page.url())) return null;
  if (result === "opening") return result;
  return typeof result === "string" &&
    result.length <= 4096 &&
    feedPattern.test(result)
    ? result
    : null;
}

async function assist(page, stopped) {
  try {
    await page.goto(startUrl, { waitUntil: "commit", timeout: 25000 });
  } catch {
    return page.isClosed() ? "closed" : "manual";
  }
  let opened = false;
  let attempts = 0;
  let routed = false;
  let homeVisits = 0;
  while (!stopped() && !page.isClosed()) {
    const current = page.url();
    if (calendarPage(current)) {
      let result = null;
      try {
        result = await inspect(page, !opened);
      } catch {
        // The login redirect can replace the document between checks.
      }
      if (stopped() || page.isClosed()) return "closed";
      if (result === "opening") opened = true;
      else if (result && calendarPage(page.url())) return "feed " + result;
      if (++attempts >= 40) return "manual";
    } else {
      opened = false;
      attempts = 0;
      // Some school sign-ins return to the dashboard instead of Calendar.
      // Give that redirect time to settle and return to Calendar at most once.
      if (!routed && [origin + "/", origin + "/dashboard"].includes(current)) {
        if (++homeVisits >= 6) {
          routed = true;
          await page.goto(startUrl, { waitUntil: "commit", timeout: 25000 });
        }
      } else homeVisits = 0;
    }
    await pause(500);
  }
  return "closed";
}

async function main() {
  const { chromium } = require(process.argv[2]);
  if (process.argv[3] === "probe") {
    if (chromium.name() !== "chromium") throw new Error();
    process.stdout.write("ready\n");
    return;
  }
  if (process.stdin.isTTY || process.stdout.isTTY) return;
  const reader = readline.createInterface({
    input: process.stdin,
    terminal: false,
  });
  let done = false;
  let browser;
  const stop = () => {
    if (done) return;
    done = true;
    // Interrupt a slow navigation when Nortivation closes the control pipe.
    if (browser) browser.close().catch(() => {});
  };
  const send = (value) => {
    if (!done) process.stdout.write(value + "\n");
  };
  reader.on("close", stop);
  process.stdout.on("error", stop);
  const expire = setTimeout(
    () => {
      send("expired");
      stop();
    },
    15 * 60 * 1000,
  );
  try {
    const command = await new Promise((resolve) => {
      reader.once("line", resolve);
      reader.once("close", () => resolve(null));
    });
    if (command !== "start" || done) return;
    for (const channel of process.platform === "win32"
      ? ["msedge", "chrome"]
      : ["chrome", "msedge"]) {
      if (done) return;
      try {
        browser = await chromium.launch({
          channel,
          headless: false,
          chromiumSandbox: true,
          timeout: 12000,
        });
        break;
      } catch {
        // Only try the other local browser. Never download a browser.
      }
    }
    if (!browser) return send("unavailable");
    if (done) return;
    const context = await browser.newContext({
      acceptDownloads: false,
      viewport: null,
    });
    const page = await context.newPage();
    if (done) return;
    send("signin");
    try {
      send(await assist(page, () => done));
    } catch {
      send("manual");
    }
  } finally {
    clearTimeout(expire);
    reader.removeListener("close", stop);
    reader.close();
    if (browser) await browser.close();
  }
}

module.exports = { calendarPage, inspect, assist };
if (require.main === module)
  main().then(
    () => process.exit(0),
    () => process.exit(1),
  );
