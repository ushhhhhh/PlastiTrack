// Tests for nav.js (page views) and the Home page content in index.html.
// Usage: node nav_js_test.js <project_root>
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const { makePage } = require("./fake_dom");

const ROOT = process.argv[2];
const HTML = fs.readFileSync(path.join(ROOT, "index.html"), "utf8");
const VIEWS = ["home", "calculator", "dashboard", "challenges", "passport", "campus", "report"];
const ALL = ["script.js", "api.js", "integration.js", "report.js", "nav.js"];
const offline = () => Promise.reject(new TypeError("Failed to fetch"));
const page = (opts) => makePage(Object.assign({ root: ROOT, scripts: ALL, fetch: offline }, opts || {}));
const active = (p) => VIEWS.filter((v) => p.$("pt-view-" + v).classList.contains("is-active"));

/** Text of one view's markup in index.html (from its opening tag to the next view / </main>). */
function viewHtml(view) {
  const start = HTML.indexOf('id="pt-view-' + view + '"');
  assert.ok(start > 0, "view " + view + " exists");
  const rest = HTML.slice(start + 10);
  const ends = [rest.indexOf('id="pt-view-'), rest.indexOf('id="pt-idbar"'), rest.indexOf("</main>")].filter((i) => i >= 0);
  return rest.slice(0, Math.min(...ends));
}
const plainText = (html) => html.replace(/<svg[\s\S]*?<\/svg>/g, "").replace(/<[^>]+>/g, " ").replace(/&amp;/g, "&").replace(/\s+/g, " ");

const tests = [];
const test = (name, fn) => tests.push({ name, fn });

test("no hash: Home is the only visible view", () => {
  const p = page();
  assert.deepStrictEqual(active(p), ["home"]);
  assert.ok(p.doc.documentElement.classList.contains("pt-views"));
  assert.strictEqual(p.doc.documentElement.getAttribute("data-view"), "home");
  assert.strictEqual(p.$("pt-nav-home").getAttribute("aria-current"), "page");
});

test("every view opens from its hash; exactly one view and one nav link active", () => {
  for (const v of VIEWS) {
    const p = page({ hash: "#" + v });
    assert.deepStrictEqual(active(p), [v], v);
    const current = VIEWS.filter((x) => p.$("pt-nav-" + x).getAttribute("aria-current") === "page");
    assert.deepStrictEqual(current, [v]);
  }
});

test("clicking a nav link (hashchange) switches view and moves focus", () => {
  const p = page();
  p.navigate("#campus");
  assert.deepStrictEqual(active(p), ["campus"]);
  assert.strictEqual(p.doc.activeElement, p.$("pt-view-campus"));
  p.navigate("#report");
  assert.deepStrictEqual(active(p), ["report"]);
});

// "Links to an element inside a view open that view" needs real element
// nesting, which this fake page does not model: it is checked in the
// real-browser test instead.

test("skip link and unknown hashes keep the current view", () => {
  const p = page({ hash: "#challenges" });
  p.navigate("#pt-main");
  assert.deepStrictEqual(active(p), ["challenges"]);
  p.navigate("#does-not-exist");
  assert.deepStrictEqual(active(p), ["challenges"]);
  assert.deepStrictEqual(active(page({ hash: "#nonsense" })), ["home"], "unknown start hash -> Home");
});

test("navigation has the 7 required pages, in order, with icons and matching links", () => {
  const nav = HTML.slice(HTML.indexOf('<nav id="pt-nav"'), HTML.indexOf("</nav>"));
  const links = [...nav.matchAll(/<a id="pt-nav-(\w+)" href="#(\w+)">([\s\S]*?)<\/a>/g)];
  const labels = links.map((m) => (m[3].match(/<span class="pt-nav-label">([^<]+)<\/span>/) || [])[1]);
  assert.deepStrictEqual(labels, ["Home", "Footprint Calculator", "My Dashboard",
    "Eco Challenges", "Impact Passport", "Campus Community", "Sustainability Report"]);
  links.forEach((m) => assert.strictEqual(m[1], m[2]));
  assert.deepStrictEqual(links.map((m) => m[1]), VIEWS);
  links.forEach((m) => assert.match(m[3], /<svg class="pt-nav-icon"/, m[1] + " has an icon"));
  assert.match(HTML, /<button type="button" id="pt-menu-btn"[^>]*aria-expanded="false"[^>]*aria-controls="pt-nav"/);
});

test("hamburger menu: opens, closes on page choice, backdrop, close button and Escape", () => {
  const p = page();
  const btn = p.$("pt-menu-btn"), html = p.doc.documentElement;
  const isOpen = () => html.classList.contains("pt-menu-open");
  assert.strictEqual(isOpen(), false);
  btn.click();
  assert.strictEqual(isOpen(), true);
  assert.strictEqual(btn.getAttribute("aria-expanded"), "true");
  assert.strictEqual(btn.getAttribute("aria-label"), "Close menu");
  assert.strictEqual(p.$("pt-nav-backdrop").getAttribute("hidden"), undefined, "backdrop shown");
  // choosing a page closes the menu and switches the view
  p.$("pt-nav-campus").click();
  p.navigate("#campus");
  assert.strictEqual(isOpen(), false);
  assert.strictEqual(btn.getAttribute("aria-expanded"), "false");
  assert.deepStrictEqual(active(p), ["campus"]);
  // backdrop (click outside)
  btn.click(); p.$("pt-nav-backdrop").click();
  assert.strictEqual(isOpen(), false);
  assert.strictEqual(p.$("pt-nav-backdrop").getAttribute("hidden"), "");
  // close button returns focus to the menu button
  btn.click(); p.$("pt-nav-close").click();
  assert.strictEqual(isOpen(), false);
  assert.strictEqual(p.doc.activeElement, btn);
  // Escape key
  btn.click();
  (p.doc.listeners.keydown || []).forEach((fn) => fn({ key: "Escape", preventDefault() {} }));
  assert.strictEqual(isOpen(), false);
  // button toggles
  btn.click(); btn.click();
  assert.strictEqual(isOpen(), false);
});

test("existing features live in the right views (all original ids kept)", () => {
  const expected = {
    calculator: ["inputs", "go", "out", "rec", "sW", "sS", "bars", "alts", "pt-save", "pt-save-msg"],
    dashboard: ["pt-trend", "pt-history"],
    challenges: ["pt-challenge-list", "pt-badges"],
    passport: ["pt-passport"],
    campus: ["pt-team-status", "pt-join-code", "pt-team-join", "pt-team-name", "pt-team-create",
             "pt-team-leader", "pt-team-member",
             "pt-show-sample", "pt-summary", "pt-leaderboard"],
    report: ["pt-report-btn", "pt-report-msg"],
  };
  for (const [view, ids] of Object.entries(expected)) {
    const html = viewHtml(view);
    ids.forEach((id) => assert.ok(html.includes('id="' + id + '"'), id + " in " + view));
  }
  const idbar = HTML.slice(HTML.indexOf('id="pt-idbar"'), HTML.indexOf('id="pt-view-calculator"'));
  ["pt-server", "pt-checkin-reminder", "pt-account-in", "pt-account-out", "pt-signin-form",
   "pt-register-form", "pt-signout", "pt-password-form", "pt-account-msg"].forEach((id) => assert.ok(idbar.includes('id="' + id + '"'), id));
  assert.ok(HTML.indexOf('id="pt-report"') > HTML.indexOf("</main>"), "print container stays outside the views");
  // Every id is unique.
  const ids = [...HTML.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]);
  assert.strictEqual(new Set(ids).size, ids.length);
});

test("original header and calculator markup unchanged", () => {
  const original = [
    '<header class="hero">', '<div class="eyebrow">Eco habit tracker</div>', "<h1>Plasti<span>Track</span></h1>",
    "<p>Measure your single-use plastic impact and discover smarter swaps that cut waste faster.</p>",
    "<h2>1. Enter your weekly usage</h2>", '<div id="inputs"></div>', '<button id="go">Calculate my footprint</button>',
    '<section id="out" class="card hide"><h2>2. Your footprint</h2>', '<section id="rec" class="card hide"><h2>3. Recommendations</h2>',
    '<p class="note">Recommendations come from a rule-based engine over a plastic dataset.</p></section>',
  ];
  original.forEach((s) => assert.ok(HTML.includes(s), s));
});

test("calculator works identically with navigation loaded", () => {
  const plain = makePage({ root: ROOT, scripts: ["script.js"] });
  const full = page({ hash: "#calculator" });
  for (const p of [plain, full]) { p.setInputs({ bottle: 4, wrap: 9, straw: -1 }); p.$("go").click(); }
  const out = (p) => ["sW", "sY", "sC", "sS", "rP", "rC", "top"].map((x) => p.text(x)).concat([p.$("bars").innerHTML, p.$("alts").innerHTML]);
  assert.deepStrictEqual(out(full), out(plain));
});

test("Home: heading, supporting text, calls to action, signature features and workflow", () => {
  const raw = viewHtml("home");
  const home = plainText(raw);
  assert.ok(home.includes("Understand your plastic use. Make a difference."));
  assert.ok(home.includes("A simple way to measure everyday plastic consumption, follow your progress and make more thoughtful choices."));
  const ctas = [...raw.matchAll(/<a class="ph-button[^"]*" href="#([\w-]+)">([^<]+)</g)].map((m) => m[2] + " -> " + m[1]);
  assert.ok(ctas.includes("Calculate your footprint -> calculator"), ctas.join(", "));
  assert.ok(ctas.includes("Explore PlastiTrack -> pt-home-explore"), ctas.join(", "));
  const sig = raw.slice(raw.indexOf('class="ph-signature"'), raw.indexOf('class="ph-tiles"'));
  assert.match(sig, /Campus Community/);
  assert.match(sig, /Impact Passport/);
  assert.match(plainText(sig), /ranked by their members' average measured reduction/);
  assert.match(plainText(sig), /not team size/);
  const tiles = [...raw.matchAll(/<li>\s*<span class="ph-tile-icon"[\s\S]*?<h3>([^<]+)<\/h3>/g)].map((m) => m[1]);
  assert.deepStrictEqual(tiles, ["Footprint calculator", "Weekly progress", "Eco challenges", "Sustainability report"]);
  const honest = [...raw.matchAll(/<dt><span class="ph-dot[^"]*"><\/span>([^<]+)<\/dt>/g)].map((m) => m[1]);
  assert.deepStrictEqual(honest, ["Measured", "Estimated", "Potential", "Self-reported"]);
  const steps = [...raw.matchAll(/<span class="ph-num">(\d)<\/span>\s*<h3>([^<]+)<\/h3>/g)].map((m) => m[1] + " " + m[2]);
  assert.deepStrictEqual(steps, ["1 Measure", "2 Reflect", "3 Improve", "4 Participate"]);
  assert.match(home, /Measure → Reflect → Improve → Participate/);
  const pages = new Set(VIEWS.concat(["pt-home-explore"]));
  [...raw.matchAll(/href="#([^"]+)"/g)].forEach((m) => assert.ok(pages.has(m[1]), "link target " + m[1]));
});

test("Home: no photos, emoji or invented statistics", () => {
  const raw = viewHtml("home");
  assert.doesNotMatch(raw, /<img/i, "no photos");
  assert.doesNotMatch(raw, /[\u{1F300}-\u{1FAFF}]/u, "no emoji");
  // Only allowed numbers: the 3.0 CO2e factor (and the workflow step numbers, removed here).
  const text = plainText(raw.replace(/^[^>]*>/, "")            // the view's own opening tag
                              .replace(/<span class="ph-num">\d<\/span>/g, "")).replace(/\bA4\b/g, "");  // paper size
  const numbers = text.match(/\d+(\.\d+)?/g) || [];
  assert.deepStrictEqual(numbers, ["3.0"], "no invented figures: " + numbers.join(", "));
  // Signature labels on the Passport and Campus pages themselves.
  assert.strictEqual((HTML.match(/Signature feature<\/span>/g) || []).length, 2);
});

test("Home: accurate claims (no AI, no invented numbers, no 'unique' claims)", () => {
  const all = plainText(HTML);
  const aiMentions = all.match(/[^.]*\b(AI|artificial intelligence|machine learning)\b[^.]*\./gi) || [];
  aiMentions.forEach((s) => assert.match(s, /not|does not|no /i, "AI only mentioned as a negation: " + s));
  const home = plainText(viewHtml("home"));
  assert.doesNotMatch(home, /%/, "no percentages on Home");
  assert.doesNotMatch(home, /\b(the only|the first|unique|world's|the best|revolutionary)\b/i);
  assert.match(home, /self-reported, so they are never counted as plastic savings/);
  assert.match(home, /Suggestions are rule-based, not AI-generated, and show potential savings only/);
  assert.match(home, /CO₂e is an estimate based on an assumed 3\.0 kg per kg of plastic/);
});

(async () => {
  let failed = 0;
  for (const t of tests) {
    try { await t.fn(); console.log("ok   " + t.name); }
    catch (e) { failed++; console.log("FAIL " + t.name + "\n     " + (e && e.stack || e)); }
  }
  console.log(`${tests.length - failed}/${tests.length} passed`);
  process.exit(failed ? 1 : 0);
})();
