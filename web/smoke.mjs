// Browser smoke test of the static export (web/out) with the locally installed Chrome.
// Usage: npm run build && npm run smoke     (SCREENSHOTS=../presentation/figures to save images)
import {createReadStream, existsSync, mkdirSync, statSync} from "node:fs";
import {createServer} from "node:http";
import {extname, join, resolve} from "node:path";
import {chromium} from "playwright-core";

const OUT = resolve("out");
const SHOTS = process.env.SCREENSHOTS ? resolve(process.env.SCREENSHOTS) : null;
const CHROME = process.env.CHROME_PATH ?? [
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
].find(p => existsSync(p));
if (!existsSync(join(OUT, "index.html"))) throw new Error("web/out missing: run `npm run build` first");
if (!CHROME) throw new Error("No Chrome/Chromium found; set CHROME_PATH");
if (SHOTS) mkdirSync(SHOTS, {recursive: true});

const TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".geojson": "application/geo+json", ".woff2": "font/woff2", ".woff": "font/woff", ".svg": "image/svg+xml", ".txt": "text/plain"};
const server = createServer((req, res) => {
  let path = join(OUT, decodeURIComponent(new URL(req.url, "http://x").pathname));
  if (existsSync(path) && statSync(path).isDirectory()) path = join(path, "index.html");
  if (!path.startsWith(OUT) || !existsSync(path)) { res.writeHead(404); res.end("not found"); return; }
  res.writeHead(200, {"content-type": TYPES[extname(path)] ?? "application/octet-stream"});
  createReadStream(path).pipe(res);
});
await new Promise(r => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}/`;

const results = [];
const check = (name, ok, detail = "") => { results.push({name, ok, detail}); console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? ` — ${detail}` : ""}`); };
const browser = await chromium.launch({executablePath: CHROME, args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]});

async function open(viewport, label) {
  const ctx = await browser.newContext({viewport, deviceScaleFactor: 2, reducedMotion: "reduce"});
  const page = await ctx.newPage();
  const errors = [];
  page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", e => errors.push(String(e)));
  page.on("response", r => { if (r.status() >= 400) errors.push(`HTTP ${r.status()} ${r.url()}`); });
  const external = [];
  page.on("request", r => { if (!r.url().startsWith(base) && !r.url().startsWith("data:") && !r.url().startsWith("blob:")) external.push(r.url()); });
  await page.goto(base, {waitUntil: "networkidle"});
  await page.waitForSelector(".panel h2", {timeout: 30000});
  await page.waitForSelector(".maplibregl-canvas", {timeout: 30000});
  await page.waitForFunction(() => !document.querySelector(".map-loading"), null, {timeout: 30000});
  await page.waitForTimeout(800);
  return {ctx, page, errors, external, label};
}

try {
  // ------------------------------------------------------------ desktop
  const d = await open({width: 1440, height: 900}, "desktop");
  const {page} = d;
  const stamp = await page.textContent(".stamp strong");
  check("present view is date-stamped with the latest snapshot", /2026/.test(stamp ?? ""), stamp ?? "");
  const total = await page.textContent(".stat-v");
  check("present view shows an observed count", Number(total) > 0, total ?? "");
  check("map canvas rendered", await page.isVisible(".maplibregl-canvas"));
  check("attribution present", (await page.textContent(".maplibregl-ctrl-attrib")).includes("OpenStreetMap"));
  if (SHOTS) await page.screenshot({path: join(SHOTS, "map-present-desktop.png")});

  await page.getByRole("button", {name: /Future/}).click();
  const futureText = await page.textContent(".panel");
  check("future view disabled with plain explanation", /No forecast is published/.test(futureText) && /audit/i.test(futureText));
  if (SHOTS) await page.screenshot({path: join(SHOTS, "future-disabled-desktop.png")});

  await page.getByRole("button", {name: "Past"}).click();
  await page.waitForSelector("#snap");
  const before = await page.textContent(".field strong");
  await page.locator("#snap").focus();
  for (let i = 0; i < 3; i++) await page.keyboard.press("ArrowLeft");
  const after = await page.textContent(".field strong");
  check("time slider changes the snapshot (keyboard)", before !== after, `${before} → ${after}`);
  check("change legend shown in past view", await page.isVisible(".scale >> text=Change in mapped venues"));
  await page.locator("#snap").press("End");
  if (SHOTS) await page.screenshot({path: join(SHOTS, "map-change-desktop.png")});

  const search = page.getByRole("combobox", {name: /Search neighbourhoods/});
  await search.fill("zirm");
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => document.querySelector(".panel h2")?.textContent === "Žirmūnai");
  check("diacritic-insensitive neighbourhood search selects Žirmūnai", true);

  // The presentation's opening path (presentation/DEMO.md §1): Naujamiestis, change since 2016, the station square.
  await search.fill("naujam");
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => document.querySelector(".panel h2")?.textContent === "Naujamiestis");
  await page.selectOption("#base", "2");
  const hotText = (await page.textContent(".hotspots")) ?? "";
  check("demo path: Naujamiestis since 2016 lists the station square 6 → 17 (+11)", /6 → 17\s*\+11/.test(hotText), hotText.slice(0, 80));
  if (SHOTS) { await page.waitForTimeout(600); await page.screenshot({path: join(SHOTS, "naujamiestis-change-desktop.png")}); }
  await page.getByRole("button", {name: "Show all Vilnius", exact: true}).click();

  const hot = page.locator(".hotspots button").first();
  check("hotspot list populated", await hot.count() > 0);
  await hot.click();
  await page.waitForFunction(() => /500 m square/.test(document.querySelector(".panel h2")?.textContent ?? ""));
  check("selecting a hotspot opens the 500 m square detail", true, await page.textContent(".panel h2"));
  check("cell detail lists venues or an explicit zero", await page.isVisible("#venues-h"));
  if (SHOTS) await page.screenshot({path: join(SHOTS, "cell-detail-desktop.png")});

  await page.getByRole("button", {name: "Show table"}).first().click();
  check("chart has a table view", await page.isVisible(".panel .data-table"));

  await page.getByRole("button", {name: /Method/}).click();
  check("methodology dialog opens", await page.isVisible("dialog.about[open]"));
  const about = await page.textContent("dialog.about");
  check("methodology states gate result", /Data audit: FAIL|Data audit: PASS/.test(about));
  if (SHOTS) {
    await page.locator("dialog.about h3", {hasText: "Retrospective model test"}).evaluate(el => el.scrollIntoView({block: "start"}));
    await page.screenshot({path: join(SHOTS, "methodology-model-desktop.png")});
  }
  check("retrospective model test is shown as history, not a forecast",
    /Retrospective model test \(history only\)/.test(about) && /not used to forecast today/.test(about));
  await page.keyboard.press("Escape");
  check("methodology dialog closes with Escape", !(await page.isVisible("dialog.about[open]")));

  const unnamed = await page.$$eval("button, [role=button], a, input, select", els => els.filter(e => {
    const name = (e.getAttribute("aria-label") || e.textContent || e.getAttribute("title") || (e.id && document.querySelector(`label[for="${e.id}"]`)?.textContent) || e.closest("label")?.textContent || "").trim();
    return !name && e.offsetParent !== null;
  }).map(e => e.outerHTML.slice(0, 80)));
  check("every visible control has an accessible name", unnamed.length === 0, unnamed.join(" | "));
  check("no external network requests", d.external.length === 0, d.external.slice(0, 3).join(", "));
  check("no console errors (desktop)", d.errors.length === 0, d.errors.slice(0, 3).join(" | "));
  await d.ctx.close();

  // ------------------------------------------------------------ mobile
  const m = await open({width: 390, height: 844}, "mobile");
  const box = await m.page.locator(".panel").boundingBox();
  check("mobile uses a bottom sheet", box && box.y > 844 * 0.4 && box.width >= 380, JSON.stringify(box));
  if (SHOTS) await m.page.screenshot({path: join(SHOTS, "map-present-mobile.png")});
  await m.page.getByRole("button", {name: "Hide details"}).click();
  const closed = await m.page.locator(".panel").boundingBox();
  check("bottom sheet collapses", closed && closed.height < 80, JSON.stringify(closed));
  check("no horizontal overflow on mobile", await m.page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  check("no console errors (mobile)", m.errors.length === 0, m.errors.slice(0, 3).join(" | "));
  await m.ctx.close();

  // ------------------------------------------------------------ missing data state
  const ctx = await browser.newContext({viewport: {width: 1200, height: 800}});
  const page2 = await ctx.newPage();
  await page2.route("**/data/insights.json", r => r.fulfill({status: 404, body: "missing"}));
  await page2.goto(base);
  await page2.waitForSelector(".fatal[role=alert]", {timeout: 15000});
  const msg = await page2.textContent(".fatal");
  check("missing data shows an explicit error, no substitute numbers", /could not be loaded/.test(msg) && /No substitute numbers/.test(msg));
  await ctx.close();
} catch (e) {
  check("smoke run completed", false, String(e).split("\n")[0]);
} finally {
  await browser.close();
  server.close();
}
const failed = results.filter(r => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
