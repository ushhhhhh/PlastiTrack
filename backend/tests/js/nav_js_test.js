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

test("navigation has the 7 required pages, in order, with matching links", () => {
  const nav = HTML.slice(HTML.indexOf('<nav class="pt-nav"'), HTML.indexOf("</nav>"));
  const links = [...nav.matchAll(/<a id="pt-nav-(\w+)" href="#(\w+)">([^<]+)<\/a>/g)];
  assert.deepStrictEqual(links.map((m) => m[3]), ["Home", "Footprint Calculator", "My Dashboard",
    "Eco Challenges", "Impact Passport", "Campus Community", "Sustainability Report"]);
  links.forEach((m) => assert.strictEqual(m[1], m[2]));
  assert.deepStrictEqual(links.map((m) => m[1]), VIEWS);
});

test("existing features live in the right views (all original ids kept)", () => {
  const expected = {
    calculator: ["inputs", "go", "out", "rec", "sW", "sS", "bars", "alts", "pt-save", "pt-save-msg"],
    dashboard: ["pt-trend", "pt-history"],
    challenges: ["pt-challenge-list", "pt-badges"],
    passport: ["pt-passport"],
    campus: ["pt-team-status", "pt-team-select", "pt-team-join", "pt-team-name", "pt-team-create",
             "pt-show-sample", "pt-summary", "pt-leaderboard"],
    report: ["pt-report-btn", "pt-report-msg"],
  };
  for (const [view, ids] of Object.entries(expected)) {
    const html = viewHtml(view);
    ids.forEach((id) => assert.ok(html.includes('id="' + id + '"'), id + " in " + view));
  }
  const idbar = HTML.slice(HTML.indexOf('id="pt-idbar"'), HTML.indexOf('id="pt-view-calculator"'));
  ["pt-server", "pt-user", "pt-user-set", "pt-user-msg"].forEach((id) => assert.ok(idbar.includes('id="' + id + '"'), id));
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

test("Home: required heading, supporting text, one button, features and workflow", () => {
  const raw = viewHtml("home");
  const home = plainText(raw);
  assert.ok(home.includes("Understand your plastic use. Make a difference."));
  assert.ok(home.includes("A simple way to measure everyday plastic consumption, follow your progress and make more thoughtful choices."));
  const buttons = [...raw.matchAll(/class="ph-button"[^>]*>([^<]+)</g)].map((m) => m[1]);
  assert.deepStrictEqual(buttons, ["Explore PlastiTrack"], "exactly one primary button");
  // Featured capabilities, then the rest as a numbered text list.
  const featured = raw.slice(raw.indexOf('class="ph-featured"'), raw.indexOf('class="ph-list"'));
  assert.ok(featured.includes("Plastic Impact Passport") && featured.includes("Campus Sustainability Community"));
  const listed = [...raw.matchAll(/<span class="ph-num">(\d+)<\/span>\s*<h3>([^<]+)<\/h3>/g)].map((m) => m[1] + " " + m[2]);
  assert.deepStrictEqual(listed, ["01 Footprint calculator", "02 Weekly progress", "03 Eco challenges", "04 Sustainability report",
                                  "1 Measure", "2 Reflect", "3 Improve", "4 Participate"]);
  assert.match(home, /Measure → Reflect → Improve → Participate/);
  // Every link on Home goes to a real page or to a section of Home.
  const pages = new Set(VIEWS.concat(["pt-home-explore"]));
  [...raw.matchAll(/href="#([^"]+)"/g)].forEach((m) => assert.ok(pages.has(m[1]), "link target " + m[1]));
});

test("Home: restrained design (no illustration, icons, badges or emoji)", () => {
  const raw = viewHtml("home");
  assert.doesNotMatch(raw, /<svg|<img/i, "no illustrations or icons");
  assert.doesNotMatch(raw, /Signature feature|class="card/, "no badges or card grid");
  assert.doesNotMatch(raw, /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u, "no emoji");
  // Signature labels remain on the Passport and Campus pages themselves.
  assert.strictEqual((HTML.match(/Signature feature<\/span>/g) || []).length, 2);
});

test("Home: accurate claims (no AI, no invented numbers, no 'unique' claims)", () => {
  const all = plainText(HTML);
  const aiMentions = all.match(/[^.]*\b(AI|artificial intelligence|machine learning)\b[^.]*\./gi) || [];
  aiMentions.forEach((s) => assert.match(s, /not|does not|no /i, "AI only mentioned as a negation: " + s));
  const home = plainText(viewHtml("home"));
  assert.doesNotMatch(home, /%/, "no percentages on Home");
  assert.doesNotMatch(home, /\b(only|first|unique|world's|best)\b[^.]*\b(platform|calculator|app)\b/i);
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
