// No school account or network. Every request is answered by a local fixture.
"use strict";
const assert = require("node:assert/strict");
const { chromium } = require(process.argv[2]);
const {
  calendarPage,
  inspect,
  assist,
} = require("../desktop/quercus_portal.cjs");
const host = "https://q.utoronto.ca";
const pageURL = host + "/calendar";
const signInURL = "https://signin.example.edu/login";
const feed = host + "/feeds/calendars/user_offline-Test123.ics";
const base =
  '<div id="calendar-feed"><button id="calendar-feed-button" onclick="window.opened++;document.getElementById(\'calendar_feed_box\').style.display=\'block\'">Calendar Feed</button></div>';
const box =
  '<div id="calendar_feed_box"><p id="calendar-feed-box-lower"><input id="calendar-feed-url-input" value="' +
  feed +
  '"><a href="' +
  feed +
  '">View calendar</a></p></div>';
const hidden = box.replace("<div ", '<div style="display:none" ');
const fixture =
  "<script>window.opened=0;window.actions=0</script><button onclick='window.actions++'>Accept</button>";
async function check() {
  const browser = await chromium.launch({
    executablePath: process.argv[3],
    headless: true,
  });
  try {
    const context = await browser.newContext({
      offline: true,
      acceptDownloads: false,
    });
    let markup = base + hidden;
    let redirect = false;
    const requests = [];
    await context.route("**/*", async (route) => {
      const url = route.request().url();
      requests.push(url);
      let body = markup;
      if (redirect && url === pageURL)
        body = '<script>location.replace("' + signInURL + '")</script>';
      if (url === signInURL)
        body =
          '<input type="password"><button onclick="window.actions++">Sign in</button>' +
          base +
          hidden;
      return route.fulfill({
        contentType: "text/html; charset=utf-8",
        body: fixture + body,
      });
    });
    const page = await context.newPage();
    page.setDefaultTimeout(4000);
    for (const url of [
      "http://q.utoronto.ca/calendar",
      "https://q.utoronto.ca.example.org/calendar",
      "https://other@q.utoronto.ca/calendar",
      "https://q.utoronto.ca:8000/calendar",
      "https://example.org/?to=q.utoronto.ca/calendar",
      "about:blank",
      host + "/courses/1/calendar",
      host + "/login",
      host + "/calendar/events",
    ])
      assert.equal(calendarPage(url), false);
    for (const url of [
      signInURL,
      host + "/courses/1 ",
      host + "/login",
      "https://other.example/calendar",
    ]) {
      await page.goto(url);
      assert.equal(await inspect(page, true), null);
      assert.equal(await page.evaluate(() => window.opened), 0);
    }
    console.log(
      "Verified strict calendar page and untouched sign-in controls.",
    );
    for (const invalid of [
      box,
      box + box,
      base + hidden + hidden,
      base + base + hidden,
      "<form>" + base + "</form>" + hidden,
      base.replace("<button ", "<button disabled ") + hidden,
      '<iframe srcdoc="' +
        (base + box).replaceAll('"', "&quot;") +
        '"></iframe>',
      base + box.replace("input ", "input type='password' "),
      base + box.replace("<input", "<input hidden"),
      base + box.replace("<input", '<input style="opacity:0"'),
      base + box.replace("<a href", "<a hidden href"),
      base + box.replace("user_offline", "user_other"),
      base + box.replaceAll("https:", "http:"),
      base + box.replaceAll("q.utoronto.ca", "q.utoronto.ca.example.org"),
      base + box.replaceAll(".ics", ".ics?extra=1"),
      base + box.replaceAll(".ics", ".ics#other"),
      base + box.replaceAll("/feeds/calendars/", "/courses/"),
      base + box.replaceAll("user_offline", "x".repeat(4096)),
    ]) {
      markup = invalid;
      await page.goto(pageURL);
      assert.equal(await inspect(page, true), null);
      assert.equal(await page.evaluate(() => window.opened), 0);
    }
    markup = base + box;
    await page.goto(pageURL);
    await page
      .locator("#calendar-feed-url-input")
      .fill(feed.replace("user_", "different_"));
    assert.equal(await inspect(page, true), null);
    console.log(
      "Verified refusal of ambiguous, hidden, edited and off-site calendar feeds.",
    );
    markup = base + hidden;
    await page.goto(pageURL + "/#view_name=month");
    assert.equal(await inspect(page, false), null);
    assert.equal(await inspect(page, true), "opening");
    assert.equal(await inspect(page, false), feed);
    assert.equal(await page.evaluate(() => window.opened), 1);
    await page.goto(signInURL);
    assert.equal(await inspect(page, false), null);
    redirect = true;
    const task = assist(page, () => false);
    await page.waitForURL(signInURL);
    await page.waitForTimeout(650);
    assert.equal(await page.evaluate(() => window.actions + window.opened), 0);
    redirect = false;
    await page.goto(pageURL);
    assert.equal(await task, "feed " + feed);
    assert.equal(await page.evaluate(() => window.opened), 1);
    assert.equal(await page.evaluate(() => window.actions), 0);
    assert.equal(
      requests.some((url) => url.includes("/feeds/")),
      false,
    );
    console.log(
      "Verified one calendar dialog click after user sign-in and no feed navigation.",
    );
    let stop = false;
    await page.goto(signInURL);
    const aborted = assist(page, () => stop);
    await page.waitForFunction(() => window.opened === 1);
    stop = true;
    assert.equal(await aborted, "closed");
    console.log("Verified cancellation with no handoff.");
  } finally {
    await browser.close();
  }
}
check().catch(() => {
  console.error("Offline calendar check failed.");
  process.exitCode = 1;
});
