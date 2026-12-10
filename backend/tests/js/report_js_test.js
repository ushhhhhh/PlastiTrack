// Tests for report.js (Sustainability Report), run by test_frontend_js.py.
// Loads the real script.js, api.js, integration.js and report.js into one
// fake page and talks to a REAL Flask server.
//
// Usage: node report_js_test.js <project_root> <server_base_url>
//        (env PT_PYTHON / PT_DB let it run the real sample-data script)
"use strict";
const assert = require("assert");
const { execFileSync } = require("child_process");
const { makePage } = require("./fake_dom");
const { registerAccount, apiFetch } = require("./session_jar");

const ROOT = process.argv[2];
const SERVER = process.argv[3];
const ALL = ["script.js", "api.js", "integration.js", "report.js"];

const DEFAULTS = { bottle: 7, bag: 5, straw: 3, cutlery: 2, box: 2, cup: 4, wrap: 6 };
const LOWER = { bottle: 2, bag: 1, straw: 0, cutlery: 0, box: 0, cup: 1, wrap: 0 };
let n = 0;
const freshId = (p) => (p || "rep") + "_" + Date.now().toString(36) + (n++);
const account = (prefix) => registerAccount(SERVER, prefix);
const page = (opts) => makePage(Object.assign({ root: ROOT, server: SERVER, scripts: ALL }, opts || {}));

async function api(method, url, body) {
  const r = await apiFetch(SERVER + url, { method, headers: { "Content-Type": "application/json" },
                                        body: body ? JSON.stringify(body) : undefined });
  return r.json();
}
async function saveViaUi(p, values) {
  if (values) p.setInputs(values);
  p.$("go").click(); await p.settle();
  p.$("pt-save").click(); await p.settle();
}
/* Phase 4: a team is ranked only once 3 members have two saved weeks.
   Adds two classmates (joined with the code) who have saved two weeks. */
async function addSavingTeammates(team) {
  for (let i = 0; i < 2; i++) {
    const mate = await account();
    await api("POST", "/api/campus/join", { user_id: mate.id, join_code: team.join_code });
    await api("POST", "/api/history", { user_id: mate.id, quantities: DEFAULTS });
    await api("POST", "/api/history", { user_id: mate.id, quantities: LOWER });
  }
}

async function generate(p) { p.$("pt-report-btn").click(); await p.settle(); }
const report = (p) => p.text("pt-report");
const nodes = (p, pred) => p.findAll(p.$("pt-report"), pred);

const tests = [];
const test = (name, fn) => tests.push({ name, fn });

/* ------------------------------------------------ guard rails --- */

test("no ID: readable message, print never called", async () => {
  const p = page();
  await p.settle();
  await generate(p);
  assert.match(p.text("pt-report-msg"), /Sign in above first/);
  assert.strictEqual(p.prints.length, 0);
});

test("no saved footprint: explains calculate + save first, print never called", async () => {
  const p = page({ user: await account() });
  await p.settle();
  await generate(p);
  assert.match(p.text("pt-report-msg"), /no saved footprints/);
  assert.match(p.text("pt-report-msg"), /Save this week's footprint/);
  assert.strictEqual(p.prints.length, 0);
  assert.strictEqual(report(p), "");
});

test("file:// page: readable message, no requests, no print", async () => {
  const p = page({ protocol: "file:", user: await account() });
  await p.settle();
  await generate(p);
  assert.match(p.text("pt-report-msg"), /opened from a file/);
  assert.strictEqual(p.calls.length, 0);
  assert.strictEqual(p.prints.length, 0);
});

test("server goes down: readable error, no print, button re-enabled", async () => {
  let down = false;
  const p = page({ user: await account(),
    fetch: (url, opts, viaBrowser) => down ? Promise.reject(new TypeError("Failed to fetch")) : viaBrowser(url, opts) });
  await p.settle();
  await saveViaUi(p, DEFAULTS);
  down = true;
  await generate(p);
  assert.match(p.text("pt-report-msg"), /Cannot reach the PlastiTrack server/);
  assert.strictEqual(p.prints.length, 0);
  assert.strictEqual(p.$("pt-report-btn").disabled, false);
});

/* --------------------------------------------- report content --- */

test("one saved week: real figures, honest 'not enough history', print mode on/off", async () => {
  const acct = await account(); const id = acct.id;
  const p = page({ user: acct });
  await p.settle();
  await saveViaUi(p, DEFAULTS);
  await generate(p);

  assert.strictEqual(p.prints.length, 1, "print called once");
  const at = p.prints[0];
  assert.ok(at.bodyClass.split(" ").includes("pt-print-report"), "report-only mode while printing");
  assert.match(at.title, new RegExp("^PlastiTrack-Sustainability-Report-" + id + "-\\d{4}-\\d{2}-\\d{2}$"));
  assert.strictEqual(p.doc.body.className.includes("pt-print-report"), false, "mode removed after printing");
  assert.match(p.doc.title, /^PlastiTrack - Single-Use Plastic Footprint Calculator$/, "title restored");
  assert.match(p.text("pt-report-msg"), /Save as PDF/);

  const text = report(p);
  assert.match(text, /Sustainability Report/);
  assert.match(text, new RegExp("PlastiTrack ID" + id));
  assert.match(text, /Saved records1/);
  // Key figures equal the saved record from the API.
  const hist = await api("GET", "/api/history?user_id=" + id);
  const r = hist.records[0];
  assert.strictEqual(r.weekly_grams, 211.5);
  assert.ok(text.includes("211.5 gplastic per week"), "weekly grams exactly as saved");
  assert.ok(text.includes(r.annual_kg.toFixed(1) + " kgplastic per year"));
  assert.ok(text.includes(r.annual_co2e_kg.toFixed(1) + " kgCO₂e per year (estimate)"));
  assert.ok(text.includes(String(r.eco_score)) && text.includes("Eco score (0–100)"));
  // All seven categories.
  for (const c of r.categories) assert.ok(text.includes(c.name), c.name);
  const rows = nodes(p, (e) => e.tagName === "TR" && e.closestId() === "pt-report");
  assert.ok(rows.length >= 8, "7 category rows + header");
  // Honest missing-data handling - no comparison numbers.
  assert.match(text, /Not enough history yet: you have 1 saved footprint/);
  assert.doesNotMatch(text, /since previous save/);
  assert.match(text, /Change since your first save: not enough data yet/);
  assert.match(text, /Cumulative reduction: not enough data yet/);
  // Recommendations: exactly the backend's rule-based output.
  const calc = await api("POST", "/api/calculate", { quantities: DEFAULTS });
  assert.ok(text.includes(calc.potential_savings.top_recommendation));
  assert.match(text, /Rule-based recommendations/);
  assert.doesNotMatch(text, /\bAI\b(?! is used)/);
  assert.match(text, /General habits/);
  assert.match(text, /not based on your data/);
  // Campus + footer.
  assert.match(text, /not in a campus team yet/);
  assert.match(text, /3\.0 kg CO₂e per kg of plastic/);
  assert.match(text, /not a certified environmental assessment/);
});

/* A challenge completes only after 7 consecutive daily check-ins: write the
   six earlier days straight into the server's SQLite file, then make
   today's (7th) check-in through the real API. */
async function completeWithDailyCheckins(userId, challengeId) {
  const { execFileSync } = require("child_process");
  const list = await api("GET", "/api/challenges?user_id=" + userId);
  const today = list.challenges.find((c) => c.id === challengeId).streak.today;
  const day = (k) => { const d = new Date(today + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + k);
                       return d.toISOString().slice(0, 10); };
  const code = [
    "import sqlite3, sys, json",
    "c = sqlite3.connect(sys.argv[1])",
    "for i, d in enumerate(json.loads(sys.argv[4])):",
    "    c.execute(\"INSERT INTO challenge_checkins (user_id, challenge_id, checkin_date, streak_day, journey, created_at)"
      + " VALUES (?, ?, ?, ?, 1, 'seed')\", (sys.argv[2], int(sys.argv[3]), d, i + 1))",
    "c.commit()",
  ].join("\n");
  execFileSync(process.env.PT_PYTHON, ["-c", code, process.env.PT_DB, userId, String(challengeId),
                                       JSON.stringify([-6, -5, -4, -3, -2, -1].map(day))]);
  const done = await api("POST", "/api/challenges/checkin", { user_id: userId, challenge_id: challengeId });
  assert.strictEqual(done.challenge_completed, true);
}

test("full history: comparison, chart, passport split, campus rank match the API", async () => {
  const acct = await account(); const id = acct.id;
  const teamName = "Report Team " + freshId("t");
  const team = await api("POST", "/api/campus/teams", { user_id: id, name: teamName });
  await addSavingTeammates(team);
  const p = page({ user: acct });
  await p.settle();
  await saveViaUi(p, DEFAULTS);
  await saveViaUi(p, LOWER);
  await api("POST", "/api/challenges/join", { user_id: id, challenge_id: 1 });
  await completeWithDailyCheckins(id, 1);
  await generate(p);
  const text = report(p);

  const cmp = await api("GET", "/api/history/comparison?user_id=" + id);
  assert.strictEqual(cmp.trend, "decreasing");
  assert.ok(text.includes("your weekly plastic use went down by " + Math.abs(cmp.change.weekly_grams) + " g (−" +
    Math.abs(cmp.change.weekly_percent).toFixed(1) + "%)"), "comparison sentence uses API numbers");
  assert.ok(text.includes("−" + Math.abs(cmp.change.weekly_grams).toFixed(0) + " gchange in plastic / week"));
  assert.ok(text.includes("+" + cmp.change.eco_score + "change in eco score"));
  assert.match(text, /improvement since previous save/);
  // Chart: one bar per saved record.
  const bars = nodes(p, (e) => e.tagName === "rect");
  assert.strictEqual(bars.length, 2);

  const passport = await api("GET", "/api/passport?user_id=" + id);
  const est = passport.measured_footprint.estimated_cumulative_reduction;
  assert.ok(text.includes("Estimated plastic avoided since your first save: " + Number(est.estimated_kg).toFixed(2) + " kg"));
  // Measured vs self-reported badges are in separate boxes.
  const measuredBox = nodes(p, (e) => e.className === "ptr-box ptr-box-measured")[0].textContent;
  const selfBox = nodes(p, (e) => e.className === "ptr-box ptr-box-self")[0].textContent;
  assert.match(measuredBox, /Measured Reducer/);
  assert.doesNotMatch(measuredBox, /First Step/);
  assert.match(selfBox, /First Step/);
  assert.match(selfBox, /Avoid plastic water bottles for seven days/);
  assert.doesNotMatch(selfBox, /Measured Reducer/);
  assert.match(selfBox, /never counted as measured plastic savings/);
  // Three distinct labels.
  assert.ok(nodes(p, (e) => /ptr-tag-measured/.test(e.className)).length >= 2);
  assert.ok(nodes(p, (e) => /ptr-tag-self/.test(e.className)).length >= 1);
  assert.ok(nodes(p, (e) => /ptr-tag-potential/.test(e.className)).length === 1);
  assert.match(text, /This is a potential saving/);

  const board = await api("GET", "/api/campus/leaderboard?include_sample=false");
  const entry = board.leaderboard.find((e) => e.team_id === team.team_id);
  assert.ok(text.includes("Team: " + teamName));
  assert.ok(text.includes("rank " + entry.rank + " of " + board.leaderboard.length + " ranked team"));
});

test("a team below 3 members with saved weeks is reported as not ranked, with the reason", async () => {
  const acct = await account(); const id = acct.id;
  await api("POST", "/api/campus/teams", { user_id: id, name: "Small " + freshId("t") });
  const p = page({ user: acct });
  await p.settle();
  await saveViaUi(p, DEFAULTS);
  await saveViaUi(p, LOWER);
  await generate(p);
  const text = report(p);
  assert.match(text, /Leaderboard position: not ranked yet\. Needs at least 3 members with two comparable saved weeks \(1 so far\)\./);
  assert.doesNotMatch(text, /rank \d+ of/);
});

test("sample data never appears, even with 'Show sample data' ticked", async () => {
  const acct = await account(); const id = acct.id;
  const team = await api("POST", "/api/campus/teams", { user_id: id, name: "Real " + freshId("t") });
  await addSavingTeammates(team);
  execFileSync(process.env.PT_PYTHON, ["-m", "backend.seed_sample_data"],
               { cwd: ROOT, env: Object.assign({}, process.env, { PLASTITRACK_DB: process.env.PT_DB }) });
  try {
    const p = page({ user: acct });
    await p.settle();
    p.$("pt-show-sample").checked = true; p.$("pt-show-sample").dispatch("change"); await p.settle();
    assert.match(p.text("pt-leaderboard"), /\[SAMPLE\]/, "dashboard shows sample when ticked");
    await saveViaUi(p, DEFAULTS);
    await saveViaUi(p, LOWER);
    const before = p.calls.length;
    await generate(p);
    const reportCalls = p.calls.slice(before);
    const lb = reportCalls.filter((c) => c.url.startsWith("/api/campus/leaderboard"));
    assert.deepStrictEqual(lb.map((c) => c.url), ["/api/campus/leaderboard?include_sample=false"]);
    const text = report(p);
    assert.doesNotMatch(text, /\[SAMPLE\]|Green Warriors|Eco Rangers|sample_/);
    const realBoard = await api("GET", "/api/campus/leaderboard?include_sample=false");
    assert.ok(text.includes(" of " + realBoard.leaderboard.length + " ranked team"), "rank counts real teams only");
    assert.match(text, /Sample \(demo\) data is excluded/);
  } finally {
    execFileSync(process.env.PT_PYTHON, ["-m", "backend.seed_sample_data", "--remove"],
                 { cwd: ROOT, env: Object.assign({}, process.env, { PLASTITRACK_DB: process.env.PT_DB }) });
  }
});

test("XSS: HTML in a team name is printed as plain text", async () => {
  const acct = await account(); const id = acct.id;
  const evil = '<img src=x onerror="alert(1)"> ' + freshId("x");
  const team = await api("POST", "/api/campus/teams", { user_id: id, name: evil });
  const p = page({ user: acct });
  await p.settle();
  await saveViaUi(p, DEFAULTS);
  await generate(p);
  assert.ok(report(p).includes("Team: " + evil));
  assert.strictEqual(nodes(p, (e) => e.tagName === "IMG").length, 0);
  assert.strictEqual(p.doc.innerHTMLWrites.filter((e) => e.closestId() === "pt-report").length, 0);
});

test("report contains no buttons, inputs, links or forms", async () => {
  const p = page({ user: await account() });
  await p.settle();
  await saveViaUi(p, DEFAULTS);
  await generate(p);
  const ui = nodes(p, (e) => ["BUTTON", "INPUT", "SELECT", "TEXTAREA", "FORM", "A", "NAV"].includes(e.tagName));
  assert.strictEqual(ui.length, 0);
});

test("generating twice replaces the report (no duplicates)", async () => {
  const p = page({ user: await account() });
  await p.settle();
  await saveViaUi(p, DEFAULTS);
  await generate(p);
  await generate(p);
  assert.strictEqual(p.prints.length, 2);
  assert.strictEqual(nodes(p, (e) => e.className === "ptr-header").length, 1);
  assert.strictEqual(p.$("pt-report").children.length, 7);
});

test("original calculator output unchanged with report.js loaded", async () => {
  const plain = page({ scripts: ["script.js"] });
  const full = page();
  await full.settle();
  for (const p of [plain, full]) { p.setInputs({ bottle: 9, cup: 3, straw: -2 }); p.$("go").click(); }
  const out = (p) => ["sW", "sY", "sC", "sS", "rP", "rC", "top"].map((x) => p.text(x)).concat([p.$("bars").innerHTML, p.$("alts").innerHTML]);
  assert.deepStrictEqual(out(full), out(plain));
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
