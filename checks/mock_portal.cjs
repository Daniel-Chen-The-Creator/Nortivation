// Offline browser adapter used by checks/quick_setup.py. Never packaged.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { setTimeout: pause } = require("node:timers/promises");
const { chromium } = require(
  path.join(path.dirname(process.execPath), "package"),
);
const fixture = (name) => path.join(os.homedir(), name);
const seen = (name, data = "") => fs.writeFileSync(fixture(name), data);
const origin = "https://make.powerautomate.com";
const login = "https://login.microsoftonline.com/mock-tenant";
const env = origin + "/environments/Default-00000000";
const redirect = '<script>location.replace("' + login + '")</script>';
const portal = `
  <h1>Import package (Legacy)</h1>
  <button>Upload</button>
  <input hidden type="file" accept=".zip">
  <script>document.querySelector("input").onchange = async (e) => {
    const data = await e.target.files[0].arrayBuffer();
    window.delivery(Array.from(new Uint8Array(data)));
  };</script>`;
const guard = `<button onclick="window.unexpected()">Import</button>
  <button onclick="window.unexpected()">Accept</button>`;

exports.chromium = {
  async launch(options) {
    assert.equal(options.headless, false);
    assert.equal(options.chromiumSandbox, true);
    assert.deepEqual(Object.keys(options).sort(), [
      "channel",
      "chromiumSandbox",
      "headless",
      "timeout",
    ]);
    const first = process.platform === "win32" ? "msedge" : "chrome";
    if (options.channel === first) {
      seen("first-attempt");
      throw Error("test only the fallback browser is present");
    }
    assert.ok(fs.existsSync(fixture("first-attempt")));
    assert.equal(options.channel, first === "msedge" ? "chrome" : "msedge");
    const browser = await chromium.launch({
      executablePath: fs.readFileSync(fixture("quick-fixture"), "utf-8"),
      headless: true,
    });
    return {
      isConnected: () => browser.isConnected(),
      async close() {
        await browser.close();
        seen("helper-closed");
      },
      async newContext(settings) {
        assert.deepEqual(settings, { acceptDownloads: false, viewport: null });
        const ctx = await browser.newContext({
          ...settings,
          offline: true,
          serviceWorkers: "block",
        });
        await ctx.exposeFunction("unexpected", () => seen("unexpected"));
        await ctx.exposeFunction("delivery", (data) => {
          if (fs.existsSync(fixture("received.zip"))) seen("unexpected");
          seen("received.zip", Buffer.from(data));
        });
        await ctx.route("**/*", (route) => {
          const url = route.request().url();
          let body;
          if (url === origin + "/manage/flows/import") body = redirect;
          else if (url === login)
            body =
              '<input type=password oninput="window.unexpected()"><input type=file onchange="window.unexpected()"><button onclick="window.unexpected()">Upload</button>';
          else if (url === env + "/home") body = "Overview";
          else if (url === env + "/flows/import") body = portal;
          else {
            seen("unexpected");
            return route.abort();
          }
          return route.fulfill({
            contentType: "text/html; charset=utf-8",
            body: body + guard,
          });
        });
        ctx.on("page", (page) =>
          page.on("load", async () => {
            if (page.url() !== login) return;
            seen("waiting-for-login");
            while (
              !page.isClosed() &&
              !fs.existsSync(fixture("user-signed-in"))
            )
              await pause(60);
            if (!page.isClosed())
              await page.goto(env + "/home").catch(() => {});
          }),
        );
        return ctx;
      },
    };
  },
};
