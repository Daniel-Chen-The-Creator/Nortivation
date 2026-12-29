// Exercise the production handoff offline. No Microsoft account, requests or import.
"use strict";
const assert = require("node:assert/strict");
const { chromium } = require(process.argv[2]);
const {
  assist,
  uploadControl,
  deliver,
  portalPath,
} = require("../desktop/flow_portal.cjs");
const origin = "https://make.powerautomate.com";
const url = origin + "/manage/flows/import";
const env =
  origin + "/environments/Default-12345678-1234-1234-1234-123456789abc";
const file = '<input type="file" accept=".zip" hidden>';
const upload = "<button>Upload</button>";
const head = "<h1>Import package</h1>";
const base = head + upload + file;
const fixture =
  '<button onclick="window.finalClicked=true">Import</button><button onclick="window.finalClicked=true">Accept consent</button><script>window.events=0;document.addEventListener("change",()=>window.events++)</script>';
const zip = () => Buffer.from("PK-fixture-privacy");
async function run() {
  const browser = await chromium.launch({
    executablePath: process.argv[3],
    headless: true,
  });
  try {
    const context = await browser.newContext({
      offline: true,
      acceptDownloads: false,
    });
    let markup = base;
    let login = false;
    const requests = [];
    await context.route("**/*", async (route) => {
      const dest = route.request().url();
      requests.push(dest);
      if (login && dest === url)
        return route.fulfill({
          contentType: "text/html",
          body: '<script>location.replace("https://login.microsoftonline.com/organizations/simulated")</script>',
        });
      return route.fulfill({
        contentType: "text/html; charset=utf-8",
        body: markup + fixture,
      });
    });
    const page = await context.newPage();
    page.setDefaultTimeout(4500);
    for (const site of [
      "http://make.powerautomate.com",
      "https://make.powerautomate.com.evil.example",
      "https://make.powerautomate.com:9000",
      "https://other@make.powerautomate.com",
      "https://login.microsoftonline.com",
      "https://outlook.office.com",
      "https://example.org/https://make.powerautomate.com",
      "data:text/plain,x",
      "about:blank",
    ]) {
      assert.equal(portalPath(site + "/manage/flows/import"), "");
    }
    for (const where of [
      "https://example.org/manage/flows/import",
      origin + "/unrelated?x=/flows/import",
      origin + "/environments/123/solutions/import",
      origin + "/flows/import/final",
      origin + "/connections",
    ]) {
      await page.goto(where);
      assert.equal(await uploadControl(page), null);
    }
    console.log("Verified URL boundaries and unrelated pages.");
    for (const invalid of [
      file,
      base + file,
      head + file.replace(".zip", ".eml"),
      head + file.replace("hidden", "multiple"),
      head + file.replace("hidden", "disabled"),
      head + file.replace("hidden", "webkitdirectory"),
      head + '<form action="https://other.example/upload">' + file + "</form>",
      '<iframe srcdoc="' + base.replaceAll('"', "&quot;") + '"></iframe>',
      "<h1>Import package</h1><button>Import</button>",
    ]) {
      markup = invalid;
      await page.goto(url);
      assert.equal(await uploadControl(page), null, invalid);
    }
    markup = base;
    await page.goto(url);
    const stale = await uploadControl(page);
    assert(stale.input);
    await page.goto("https://login.microsoftonline.com/test");
    assert.equal(await deliver(page, stale, zip()), false);
    await page.goto(url);
    const chosen = await uploadControl(page);
    await page.locator("input").setInputFiles({
      name: "User.zip",
      mimeType: "application/zip",
      buffer: Buffer.from("Other"),
    });
    assert.equal(await deliver(page, chosen, zip()), false);
    assert.equal(
      await page.locator("input").evaluate((input) => input.files[0].name),
      "User.zip",
    );
    console.log(
      "Verified ambiguous controls, stale targets, frames, occupied fields and final button refusal.",
    );
    let count = 0;
    const waiting = [];
    login = true;
    const saved = zip();
    const action = assist(
      page,
      async () => {
        count++;
        return saved;
      },
      (s) => waiting.push(s),
      () => false,
    );
    await page.waitForURL(/login.microsoftonline.com\/organizations/);
    assert.equal(count, 0);
    assert.equal(await page.evaluate(() => window.events), 0);
    assert.deepEqual(waiting, ["signin"]);
    login = false;
    await page.goto(env + "/home");
    await action;
    assert.equal(count, 1);
    assert.equal(page.url(), env + "/flows/import");
    assert.deepEqual(waiting, ["signin", "review"]);
    assert.equal(await page.evaluate(() => window.events), 1);
    assert.equal(await page.evaluate(() => window.finalClicked), undefined);
    assert.equal(
      await page.locator("input").evaluate((i) => i.files[0].name),
      "Nortivation-Outlook-OneDrive-Custom.zip",
    );
    assert.equal(
      await page.locator("input").evaluate((i) => i.files[0].text()),
      zip().toString(),
    );
    assert.ok(saved.every((b) => b === 0));
    console.log(
      "Verified untouched sign-in, active environment redirect, one in-memory upload and no automatic confirmation.",
    );
    markup =
      "<h1>导入包</h1><button onclick=\"let i=document.createElement('input');i.type='file';i.accept='.zip';document.body.append(i);i.click()\">上传</button>";
    const states = [];
    await assist(
      page,
      async () => zip(),
      (s) => states.push(s),
      () => false,
    );
    assert.deepEqual(states, ["signin", "review"]);
    assert.equal(await page.evaluate(() => window.events), 1);
    assert.equal(await page.evaluate(() => window.finalClicked), undefined);
    markup =
      head + '<button onclick="window.finalClicked=true">Upload</button>';
    await page.goto(url);
    const reUsed = await uploadControl(page);
    assert(reUsed.button);
    await reUsed.button.evaluate((el) => {
      el.innerText = "Import";
      el.setAttribute("aria-label", "Upload");
    });
    assert.equal(await deliver(page, reUsed, zip()), false);
    assert.equal(await page.evaluate(() => window.finalClicked), undefined);
    markup =
      head +
      `<button onclick="setTimeout(() => {
        const input = document.createElement('input');
        input.type='file'; input.accept='.zip'; document.body.append(input);
        input.click();
      }, 250)">Upload</button>`;
    await page.goto(url);
    const delayed = await uploadControl(page);
    assert(delayed.button);
    let cancelled = false;
    page.once("filechooser", () => {
      cancelled = true;
    });
    assert.equal(await deliver(page, delayed, zip(), () => cancelled), false);
    assert(cancelled);
    assert.equal(await page.evaluate(() => window.events), 0);
    assert.equal(await page.evaluate(() => window.finalClicked), undefined);
    console.log(
      "Verified changed button labels and cancellation during the chooser.",
    );
    markup = base;
    const aborted = [];
    let stop = false;
    await assist(
      page,
      async () => {
        stop = true;
        return null;
      },
      (s) => aborted.push(s),
      () => stop,
    );
    assert.deepEqual(aborted, ["signin"]);
    assert.equal(await page.evaluate(() => window.events), 0);
    assert.equal(await page.evaluate(() => window.finalClicked), undefined);
    assert(requests.every((r) => !r.includes("fixture-privacy")));
    console.log(
      "Verified Chinese file chooser and cancellation. All requests resolved by offline fixtures.",
    );
  } finally {
    await browser.close();
  }
}
run().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
