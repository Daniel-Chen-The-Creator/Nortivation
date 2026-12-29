// One short-lived Playwright window, separate from the user's browser profile.
// Stay out of sign-in and connector pages. The only button we may press is Upload.
"use strict";
const readline = require("node:readline");
const { setTimeout: pause } = require("node:timers/promises");
const origin = "https://make.powerautomate.com";
const startUrl = origin + "/manage/flows/import";
const importPath =
  /^\/(?:(?:[a-z]{2}-[a-z]{2})\/)?(?:(?:manage|environments\/[a-z0-9_-]{1,100})\/)?flows\/import\/?$/i;
const environmentHome =
  /^\/(?:[a-z]{2}-[a-z]{2}\/)?environments\/([a-z0-9_-]{1,100})\/(?:home|flows)\/?$/i;
const uploadLabel =
  /^(?:Upload(?: package)?|上传(?:包|程序包)?|上傳(?:套件|封裝)?)$/i;
const titleLabel =
  /^(?:Import (?:a )?package(?: \(legacy\))?|Import a flow|(?:导入(?:流|包|程序包)|匯入(?:流程|套件|封裝))\s*(?:[（(](?:旧版|舊版|传统|傳統|legacy)[）)])?)$/i;

function portalPath(url) {
  try {
    const loc = new URL(url);
    if (loc.origin === origin && !loc.username && !loc.password)
      return loc.pathname;
  } catch {}
  return "";
}

async function current(page, handle) {
  // Keep the original handle. A redirect cannot re-resolve it on a different page.
  return (
    importPath.test(portalPath(page.url())) &&
    (await handle.ownerFrame()) === page.mainFrame() &&
    (await handle.evaluate(
      (el, host) =>
        el.isConnected &&
        window.top === window &&
        location.origin === host &&
        !el.disabled &&
        el.getAttribute("aria-disabled") !== "true",
      origin,
    )) &&
    importPath.test(portalPath(page.url()))
  );
}

async function eligible(page, input) {
  if (!input || !(await current(page, input))) return false;
  return input.evaluate((el) => {
    if (
      el.tagName !== "INPUT" ||
      el.type !== "file" ||
      el.webkitdirectory ||
      el.multiple ||
      el.files.length !== 0
    )
      return false;
    if (
      el.form?.hasAttribute("action") &&
      new URL(el.form.action).origin !== location.origin
    )
      return false;
    const types = el.accept
      .toLowerCase()
      .split(",")
      .map((item) => item.trim());
    return (
      !el.accept ||
      types.some((t) =>
        [
          ".zip",
          "application/zip",
          "application/x-zip-compressed",
          "application/octet-stream",
        ].includes(t),
      )
    );
  });
}

async function uploadControl(page) {
  if (!importPath.test(portalPath(page.url()))) return null;
  const fields = await page.locator('input[type="file"]').elementHandles();
  if (fields.length > 1) return null;
  const button = page.getByRole("button", { name: uploadLabel });
  const single = (await button.count()) === 1 && (await button.isVisible());
  if (fields.length === 1) {
    if (
      !single &&
      !(await page
        .getByRole("heading", { name: titleLabel })
        .first()
        .isVisible())
    )
      return null;
    return (await eligible(page, fields[0])) ? { input: fields[0] } : null;
  }
  if (
    !single ||
    !(await page.getByRole("heading", { name: titleLabel }).first().isVisible())
  )
    return null;
  const handle = await button.elementHandle({ timeout: 1000 });
  return (await current(page, handle)) ? { button: handle } : null;
}

async function clickUpload(page, button, stopped) {
  if (
    !(await current(page, button)) ||
    !(await button.isVisible()) ||
    stopped()
  )
    return false;
  // A single-page app may reuse an Upload button for Import. Validate and click
  // the exact element in the same DOM task, without actionability retries.
  return button.evaluate(
    (el, args) => {
      const match = new RegExp(args.label, "i");
      const text = el.innerText?.replace(/\s+/g, " ").trim() || "";
      const name = (el.getAttribute("aria-label") || text).trim();
      if (
        !el.isConnected ||
        window.top !== window ||
        location.origin !== args.host ||
        !new RegExp(args.path, "i").test(location.pathname) ||
        el.disabled ||
        el.closest('a[href], [aria-disabled="true"], [inert]') ||
        (el.form && el.type !== "button") ||
        !match.test(name) ||
        (text && !match.test(text))
      )
        return false;
      el.click();
      return true;
    },
    { host: origin, path: importPath.source, label: uploadLabel.source },
  );
}

async function deliver(page, control, buffer, stopped = () => false) {
  let input = control.input;
  if (control.button) {
    if (stopped()) return false;
    const waiting = page
      .waitForEvent("filechooser", { timeout: 4500 })
      .catch(() => null);
    if (!(await clickUpload(page, control.button, stopped))) return false;
    const chooser = await waiting;
    if (!chooser || stopped()) return false;
    if (chooser.page() !== page || chooser.isMultiple()) return false;
    input = chooser.element();
  }
  if (stopped() || !(await eligible(page, input)) || stopped()) return false;
  await input.setInputFiles(
    {
      name: "Nortivation-Outlook-OneDrive-Custom.zip",
      mimeType: "application/zip",
      buffer,
    },
    { timeout: 6000 },
  );
  // This is a handoff, not proof of import. Never click Import, Save or consent.
  return true;
}

async function assist(page, obtain, progress, stopped) {
  let routed = false;
  let misses = 0;
  progress("signin");
  try {
    await page.goto(startUrl, { waitUntil: "commit", timeout: 24000 });
  } catch {
    if (page.isClosed() || stopped()) return;
  }
  while (!stopped() && !page.isClosed()) {
    const path = portalPath(page.url());
    const home = path.match(environmentHome);
    if (home && !routed) {
      // Some sign-in redirects land on the active environment's home page.
      routed = true;
      await page.goto(origin + "/environments/" + home[1] + "/flows/import", {
        waitUntil: "commit",
        timeout: 20000,
      });
    } else if (importPath.test(path)) {
      let control;
      try {
        control = await uploadControl(page);
      } catch {
        /* navigation in progress */
      }
      if (control && !stopped()) {
        const buffer = await obtain();
        if (!buffer || stopped()) return;
        try {
          const sent = await deliver(page, control, buffer, stopped);
          progress(sent ? "review" : "manual");
        } finally {
          buffer.fill(0);
        }
        return;
      }
      if (++misses === 40) progress("navigate");
    } else if (path && ++misses === 40) {
      progress("navigate");
    }
    await pause(600);
  }
}

async function main() {
  const { chromium } = require(process.argv[2]);
  if (process.argv[3] === "probe") {
    if (chromium.name() !== "chromium") throw new Error();
    process.stdout.write("ready\n");
    return;
  }
  let browser;
  let done = false;
  let receive = null;
  const reader = readline.createInterface({
    input: process.stdin,
    terminal: false,
  });
  const progress = (state) => {
    if (!done) process.stdout.write(state + "\n");
  };
  const stop = () => {
    done = true;
    if (receive) receive(null);
    receive = null;
  };
  reader.on("close", stop);
  reader.on("line", (line) => {
    if (line === "cancel") return stop();
    if (
      done ||
      !receive ||
      !/^[A-Za-z0-9+/]+=*$/.test(line) ||
      line.length > 60000
    )
      return stop();
    receive(Buffer.from(line, "base64"));
    receive = null;
  });
  process.stdout.on("error", stop);
  const expire = setTimeout(
    () => {
      progress("expired");
      stop();
    },
    15 * 60 * 1000,
  );
  const obtain = () =>
    new Promise((resolve) => {
      receive = resolve;
      progress("ready");
    });
  try {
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
        /* Try the other installed browser. Never download a browser. */
      }
    }
    if (!browser) return progress("unavailable");
    const context = await browser.newContext({
      acceptDownloads: false,
      viewport: null,
    });
    const page = await context.newPage();
    page.setDefaultTimeout(2000);
    if (done) return;
    try {
      await assist(page, obtain, progress, () => done);
    } catch {
      progress("manual");
    }
    // Leave the window alone while the user chooses connections and confirms.
    while (!done && browser.isConnected() && !page.isClosed()) await pause(500);
  } finally {
    clearTimeout(expire);
    reader.close();
    if (browser) await browser.close();
  }
}

module.exports = { portalPath, assist, deliver, uploadControl };
if (require.main === module)
  main().then(
    () => process.exit(0),
    () => process.exit(1),
  );
