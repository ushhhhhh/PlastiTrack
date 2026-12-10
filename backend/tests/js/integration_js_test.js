// End-to-end tests for integration.js (run by test_frontend_js.py).
//
// Loads the REAL script.js, api.js and integration.js into one sandbox with
// a small fake DOM built from index.html. API calls go to a REAL Flask
// server started by the Python test (argv[3] = its base URL).
//
// Usage: node integration_js_test.js <project_root> <server_base_url>
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { jarFetch, registerAccount, apiFetch } = require("./session_jar");

const ROOT = process.argv[2];
const SERVER = process.argv[3];
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8");
const HTML = read("index.html");
const SCRIPT_JS = read("script.js");
const API_JS = read("api.js");
const INTEGRATION_JS = read("integration.js");

/* ------------------------------------------------------ fake DOM --- */

class TextNode {
  constructor(text) { this.nodeType = 3; this._text = String(text); this.parentNode = null; }
  get textContent() { return this._text; }
  set textContent(v) { this._text = String(v); }
}

class Element {
  constructor(doc, tag, attrs) {
    this.ownerDocument = doc;
    this.nodeType = 1;
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.parentNode = null;
    this.className = "";
    this.style = {};
    this.listeners = {};
    this.onclick = null;
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this._html = null;
    this.id = "";
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === "class") this.className = v;
      else if (k === "value") this.value = v;
      else if (k === "disabled") this.disabled = true;
      else if (k === "checked") this.checked = true;
      else if (k === "id") this.id = v;
    }
    const self = this;
    this.classList = {
      add: (c) => { if (!self.classList.contains(c)) self.className = (self.className + " " + c).trim(); },
      remove: (c) => { self.className = self.className.split(/\s+/).filter((x) => x && x !== c).join(" "); },
      contains: (c) => self.className.split(/\s+/).includes(c),
      toggle: (c, on) => { (on ?? !self.classList.contains(c)) ? self.classList.add(c) : self.classList.remove(c); },
    };
  }
  get firstChild() { return this.children[0] || null; }
  get childNodes() { return this.children; }
  get textContent() {
    if (this._html !== null && !this.children.length) return this._html.replace(/<[^>]*>/g, "");
    return this.children.map((c) => c.textContent).join("");
  }
  set textContent(v) {
    this.children.forEach((c) => { c.parentNode = null; });
    this.children = [];
    this._html = null;
    if (String(v)) this.appendChild(new TextNode(v));
  }
  set innerHTML(html) {
    // Only the original script.js is allowed to use innerHTML.
    this.ownerDocument.innerHTMLWrites.push(this);
    this.children = [];
    this._html = String(html);
    for (const m of this._html.matchAll(/<(\w+)([^>]*)>/g)) {
      const attrs = {};
      for (const a of m[2].matchAll(/([\w-]+)(?:="([^"]*)")?/g)) attrs[a[1]] = a[2] ?? "";
      if (attrs.id) this.ownerDocument.register(new Element(this.ownerDocument, m[1], attrs));
    }
  }
  get innerHTML() { return this._html ?? ""; }
  appendChild(node) {
    if (node.parentNode) node.parentNode.removeChild(node);
    node.parentNode = this;
    this.children.push(node);
    return node;
  }
  removeChild(node) {
    const i = this.children.indexOf(node);
    if (i >= 0) this.children.splice(i, 1);
    node.parentNode = null;
    return node;
  }
  setAttribute(k, v) { if (k === "class") this.className = v; else this[k] = v; }
  getAttribute(k) { return k === "class" ? this.className : this[k]; }
  addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
  dispatch(type, extra) {
    const evt = Object.assign({ type, target: this, preventDefault() {} }, extra || {});
    if (type === "click" && typeof this.onclick === "function") this.onclick(evt);
    (this.listeners[type] || []).forEach((fn) => fn(evt));
    // bubble (needed for the #inputs "input" listener)
    if (this.parentNode && this.parentNode.dispatchBubble) this.parentNode.dispatchBubble(type, evt);
  }
  dispatchBubble(type, evt) {
    (this.listeners[type] || []).forEach((fn) => fn(evt));
    if (this.parentNode && this.parentNode.dispatchBubble) this.parentNode.dispatchBubble(type, evt);
  }
  click() { if (!this.disabled) this.dispatch("click"); }
  scrollIntoView() {}
  get options() { return this.children.filter((c) => c.tagName === "OPTION"); }
  closestId() {
    for (let n = this; n; n = n.parentNode) if (n.id) return n.id;
    return "";
  }
}

class Document {
  constructor(html) {
    this.byId = {};
    this.innerHTMLWrites = [];
    const opens = [...html.matchAll(/<(\w+)([^>]*\bid="([^"]+)"[^>]*)>/g)];
    for (const m of opens) {
      const tag = m[1];
      const attrs = {};
      for (const a of m[2].matchAll(/([\w-]+)(?:="([^"]*)")?/g)) attrs[a[1]] = a[2] ?? "";
      this.register(new Element(this, tag, attrs));
    }
    // #inputs rows are appended by script.js; give #inputs a parent for bubbling.
  }
  register(el) {
    this.byId[el.id] = el;
    // inputs created through innerHTML bubble to #inputs
    if (el.id.startsWith("q_") && this.byId.inputs) el.parentNode = this.byId.inputs;
  }
  getElementById(id) { return this.byId[id] || null; }
  createElement(tag) { return new Element(this, tag); }
  createTextNode(text) { return new TextNode(text); }
}

/* ---------------------------------------------------------- page --- */

function makePage(options) {
  options = options || {};
  const doc = new Document(HTML);
  const calls = [];
  let inflight = 0;
  const storage = {};
  // Session cookie of this "browser tab" (see session_jar.js).
  const jar = { cookie: options.user ? options.user.cookie : "" };
  const serverFetch = jarFetch(SERVER, jar);
  const ctx = {
    document: doc,
    location: { protocol: options.protocol || "http:" },
    localStorage: {
      getItem: (k) => (k in storage ? storage[k] : null),
      setItem: (k, v) => { storage[k] = String(v); },
      removeItem: (k) => { delete storage[k]; },
    },
    AbortController,
    setTimeout, clearTimeout, console,
    fetch: (url, opts) => {
      calls.push({ url, method: (opts && opts.method) || "GET",
                   headers: Object.assign({}, (opts && opts.headers) || {}),
                   body: opts && opts.body ? JSON.parse(opts.body) : undefined });
      inflight++;
      // A test's own fetch gets the cookie-aware one to pass requests on.
      const p = options.fetch ? options.fetch(url, opts, serverFetch) : serverFetch(url, opts);
      return p.finally(() => { inflight--; });
    },
  };
  ctx.window = ctx;
  if (options.storedId) storage["plastitrack.userId"] = options.storedId;
  vm.createContext(ctx);
  vm.runInContext(SCRIPT_JS, ctx, { filename: "script.js" });
  if (!options.originalOnly) {
    vm.runInContext(API_JS, ctx, { filename: "api.js" });
    vm.runInContext(INTEGRATION_JS, ctx, { filename: "integration.js" });
  }
  const $ = (id) => doc.getElementById(id);
  async function settle() {
    for (let idle = 0; idle < 3;) {
      await new Promise((r) => setTimeout(r, 15));
      idle = inflight === 0 ? idle + 1 : 0;
    }
  }
  function setInputs(values) {
    for (const [id, v] of Object.entries(values)) $("q_" + id).value = String(v);
  }
  function edit(id, v) {
    $("q_" + id).value = String(v);
    $("q_" + id).dispatch("input");
  }
  function signIn(username, password) {
    $("pt-tab-signin").click();
    $("pt-signin-username").value = username; $("pt-signin-password").value = password;
    $("pt-signin-form").dispatch("submit");
  }
  function signOut() { $("pt-signout").click(); }
  function text(id) { return $(id).textContent; }
  function originalOutputs() {
    return ["sW", "sY", "sC", "sS", "rP", "rC", "top"].map((id) => text(id))
      .concat([$("bars").innerHTML, $("alts").innerHTML]);
  }
  function findAll(root, pred, out = []) {
    for (const c of root.children || []) {
      if (c.nodeType === 1) { if (pred(c)) out.push(c); findAll(c, pred, out); }
    }
    return out;
  }
  return { ctx, doc, $, calls, settle, setInputs, edit, signIn, signOut, text, originalOutputs, findAll, jar, storage };
}

const DEFAULTS = { bottle: 7, bag: 5, straw: 3, cutlery: 2, box: 2, cup: 4, wrap: 6 };
const LOWER = { bottle: 2, bag: 1, straw: 0, cutlery: 0, box: 0, cup: 1, wrap: 0 };
let uid = 0;
const freshId = (p) => (p || "user") + "_" + Date.now().toString(36) + (uid++);
const account = (prefix) => registerAccount(SERVER, prefix);
const posts = (page, url) => page.calls.filter((c) => c.method === "POST" && c.url === url);

/* --------------------------------------------------------- tests --- */

const tests = [];
const test = (name, fn) => tests.push({ name, fn });

test("original calculator output is identical with integration loaded", async () => {
  for (const values of [DEFAULTS, LOWER, { bottle: 14, cup: 9, wrap: 2.5 }, { straw: -3, bag: 4 }]) {
    const plain = makePage({ originalOnly: true });
    plain.setInputs(values); plain.$("go").click();
    const page = makePage();
    await page.settle();
    page.setInputs(values); page.$("go").click();
    await page.settle();
    assert.deepStrictEqual(page.originalOutputs(), plain.originalOutputs(), JSON.stringify(values));
    assert.ok(!page.$("out").classList.contains("hide"));
    assert.ok(!page.$("rec").classList.contains("hide"));
  }
});

test("calculate never saves automatically", async () => {
  const page = makePage({ user: await account() });
  await page.settle();
  for (let i = 0; i < 3; i++) { page.$("go").click(); await page.settle(); }
  assert.strictEqual(posts(page, "/api/history").length, 0);
  assert.ok(posts(page, "/api/calculate").length >= 1, "server check uses /api/calculate");
});

test("connected banner shown when server is up", async () => {
  const page = makePage();
  await page.settle();
  assert.match(page.$("pt-server").className, /pt-ok/);
  assert.match(page.text("pt-server"), /Connected/);
});

test("file:// page: calculator works, banner explains, no requests", async () => {
  const page = makePage({ protocol: "file:" });
  await page.settle();
  page.$("go").click();
  await page.settle();
  assert.strictEqual(page.text("sW"), "212");
  assert.match(page.$("pt-server").className, /pt-warn/);
  assert.match(page.text("pt-server"), /opened from a file/);
  assert.match(page.text("pt-server"), /calculator still works/);
  assert.strictEqual(page.calls.length, 0);
  assert.strictEqual(page.$("pt-save").disabled, true);
});

test("server down: calculator works, banner shows how to start server", async () => {
  const page = makePage({ fetch: () => Promise.reject(new TypeError("Failed to fetch")) });
  await page.settle();
  page.$("go").click();
  assert.strictEqual(page.text("sS"), "79");
  assert.match(page.text("pt-server"), /Cannot reach the PlastiTrack server/);
  assert.match(page.text("pt-server"), /127\.0\.0\.1:5000/);
  assert.match(page.text("pt-history"), /Server not available/);
  assert.match(page.text("pt-save-msg"), /Start the PlastiTrack server/);
});

test("accounts: create, sign out, sign in through the forms (no ID box, no stored nickname)", async () => {
  const page = makePage({ storedId: "old_nickname" });   // left over from before accounts
  await page.settle();
  assert.strictEqual(page.storage["plastitrack.userId"], undefined, "old stored nickname removed");
  assert.strictEqual(page.ctx.PlastiIntegration.state.userId, "");
  assert.strictEqual(page.$("pt-account-out").hidden, false);
  assert.strictEqual(page.$("pt-account-in").hidden, true);
  assert.match(page.text("pt-save-msg"), /Calculate your footprint first/);
  assert.match(page.text("pt-challenge-list"), /Sign in above to join challenges/);
  assert.match(page.text("pt-passport"), /Sign in to see your passport/);

  // Create an account through the form.
  page.$("pt-tab-register").click();
  assert.strictEqual(page.$("pt-register-form").hidden, false);
  assert.strictEqual(page.$("pt-signin-form").hidden, true);
  const username = "form" + Date.now().toString(36);
  page.$("pt-register-username").value = username;
  page.$("pt-register-password").value = "short";
  page.$("pt-register-form").dispatch("submit");
  await page.settle();
  assert.match(page.$("pt-account-msg").className, /pt-error/);
  assert.match(page.text("pt-account-msg"), /Password: at least 8 characters/);
  assert.strictEqual(page.ctx.PlastiIntegration.state.userId, "");
  page.$("pt-register-password").value = "green-bottle-form-1";
  page.$("pt-register-name").value = "Riya";
  page.$("pt-register-form").dispatch("submit");
  page.$("pt-register-form").dispatch("submit");          // double submit
  await page.settle();
  assert.strictEqual(posts(page, "/api/auth/register").length, 2, "one failed + one successful request");
  const id = page.ctx.PlastiIntegration.state.userId;
  assert.match(id, /^pt-[a-z0-9]{6}$/);
  assert.match(page.text("pt-account-msg"), new RegExp("Account created. Your PlastiTrack ID is " + id));
  assert.match(page.text("pt-account-who"), new RegExp("Signed in as Riya \\(" + username + "\\) · PlastiTrack ID " + id));
  assert.strictEqual(page.$("pt-register-password").value, "", "password field cleared");
  assert.strictEqual(page.$("pt-account-in").hidden, false);
  assert.strictEqual(page.$("pt-account-out").hidden, true);
  assert.ok(page.jar.cookie.startsWith("plastitrack_session="), "browser holds the session cookie");
  assert.ok(!JSON.stringify(page.storage).includes(id), "nothing about the account in localStorage");
  assert.match(page.text("pt-challenge-list"), /Join challenge/);
  const userCalls = page.calls.filter((c) => /user_id=/.test(c.url));
  assert.ok(userCalls.length > 0 && userCalls.every((c) => c.url.includes("user_id=" + id)));

  // Sign out: personal sections are cleared straight away.
  page.signOut();
  await page.settle();
  assert.strictEqual(page.ctx.PlastiIntegration.state.userId, "");
  assert.strictEqual(page.jar.cookie, "", "server cleared the cookie");
  assert.match(page.text("pt-account-msg"), /Signed out/);
  assert.match(page.text("pt-passport"), /Sign in to see your passport/);
  assert.strictEqual(page.$("pt-account-out").hidden, false);

  // Wrong password, then the right one.
  page.signIn(username, "not-the-password");
  await page.settle();
  assert.match(page.text("pt-account-msg"), /Incorrect username or password/);
  assert.strictEqual(page.ctx.PlastiIntegration.state.userId, "");
  page.signIn(username.toUpperCase(), "green-bottle-form-1");
  await page.settle();
  assert.strictEqual(page.ctx.PlastiIntegration.state.userId, id);
  assert.strictEqual(page.$("pt-signin-password").value, "", "password field cleared");
  assert.match(page.text("pt-account-msg"), /Signed in as/);

  // A reloaded page finds the session through /api/auth/me.
  const reloaded = makePage({ user: { cookie: page.jar.cookie } });
  await reloaded.settle();
  assert.strictEqual(reloaded.ctx.PlastiIntegration.state.userId, id);
});

test("accounts: change password from the signed-in bar", async () => {
  const acct = await account();
  const page = makePage({ user: acct });
  await page.settle();
  page.$("pt-password-current").value = "wrong-password-1";
  page.$("pt-password-new").value = "brand-new-phrase-1";
  page.$("pt-password-form").dispatch("submit");
  await page.settle();
  assert.match(page.text("pt-account-msg"), /current password is not correct/);
  page.$("pt-password-current").value = acct.password;
  page.$("pt-password-form").dispatch("submit");
  await page.settle();
  assert.match(page.text("pt-account-msg"), /Password changed\. Other devices have been signed out\./);
  assert.strictEqual(page.$("pt-password-current").value, "");
  assert.strictEqual(page.ctx.PlastiIntegration.state.userId, acct.id, "still signed in here");
  // The old cookie (another device) no longer works.
  const other = makePage({ user: acct });
  await other.settle();
  assert.strictEqual(other.ctx.PlastiIntegration.state.userId, "");
});

test("accounts: a claim code moves an earlier nickname into a new account", async () => {
  const nickname = freshId("legacy");
  const { execFileSync } = require("child_process");
  // Records saved under a nickname before accounts existed (no account can
  // write as a nickname any more, so the service is called directly).
  execFileSync(process.env.PT_PYTHON, ["-c",
    "import sys; from backend.app import create_app; from backend.database import get_db; " +
    "from backend.services import footprint_service as f; app = create_app(); ctx = app.app_context(); ctx.push(); " +
    "f.save_calculation(get_db(), sys.argv[1], {'bottle': 7, 'bag': 5, 'straw': 3, 'cutlery': 2, 'box': 2, 'cup': 4, 'wrap': 6})",
    nickname], { cwd: ROOT, env: Object.assign({}, process.env, { PLASTITRACK_DB: process.env.PT_DB }) });
  const out = execFileSync(process.env.PT_PYTHON, ["-m", "backend.manage", "claim-code", nickname],
    { cwd: ROOT, env: Object.assign({}, process.env, { PLASTITRACK_DB: process.env.PT_DB }) }).toString();
  const code = out.match(/([2-9A-Z]{5}-[2-9A-Z]{5})/)[1];
  const page = makePage();
  await page.settle();
  page.$("pt-tab-register").click();
  page.$("pt-register-username").value = "claim" + Date.now().toString(36);
  page.$("pt-register-password").value = "green-bottle-claim-1";
  page.$("pt-claim-box").open = true;
  page.$("pt-claim-id").value = nickname;
  page.$("pt-claim-code").value = "AAAAA-AAAAA";
  page.$("pt-register-form").dispatch("submit");
  await page.settle();
  assert.match(page.text("pt-account-msg"), /claim code is not valid/);
  page.$("pt-claim-code").value = code;
  page.$("pt-register-form").dispatch("submit");
  await page.settle();
  assert.strictEqual(page.ctx.PlastiIntegration.state.userId, nickname);
  assert.match(page.text("pt-account-msg"), /earlier records are now in this account/);
  assert.match(page.text("pt-history"), /1 saved week/);
});

test("explicit save: once per calculation, then history + trend update", async () => {
  const acct = await account(); const id = acct.id;
  const page = makePage({ user: acct });
  await page.settle();
  assert.strictEqual(page.$("pt-save").disabled, true, "disabled before calculate");
  page.$("go").click();
  await page.settle();
  assert.strictEqual(page.$("pt-save").disabled, false);
  assert.match(page.text("pt-save-msg"), /Server check: results match/);
  page.$("pt-save").click();
  page.$("pt-save").click();                  // double click while saving
  await page.settle();
  assert.strictEqual(posts(page, "/api/history").length, 1);
  assert.deepStrictEqual(posts(page, "/api/history")[0].body,
    { user_id: id, quantities: DEFAULTS });
  assert.strictEqual(page.$("pt-save").disabled, true, "disabled after save");
  assert.match(page.text("pt-save-msg"), /Saved for/);
  assert.match(page.text("pt-save-msg"), /212 g plastic\/week, eco score 79/);
  page.$("pt-save").click();
  await page.settle();
  assert.strictEqual(posts(page, "/api/history").length, 1, "no duplicate save");
  assert.match(page.text("pt-history"), /1 saved week\./);

  page.setInputs(LOWER); page.$("go").click(); await page.settle();
  page.$("pt-save").click(); await page.settle();
  assert.strictEqual(posts(page, "/api/history").length, 2);
  assert.match(page.text("pt-trend"), /went down/);
  assert.match(page.text("pt-trend"), /-172 g/);
  assert.match(page.text("pt-history"), /2 saved weeks\./);
});

test("editing inputs after Calculate blocks saving until recalculated", async () => {
  const page = makePage({ user: await account() });
  await page.settle();
  page.$("go").click(); await page.settle();
  page.edit("bottle", 1);
  assert.strictEqual(page.$("pt-save").disabled, true);
  assert.match(page.text("pt-save-msg"), /changed a value/);
  page.$("pt-save").click(); await page.settle();
  assert.strictEqual(posts(page, "/api/history").length, 0);
  page.$("go").click(); await page.settle();
  assert.strictEqual(page.$("pt-save").disabled, false);
});

test("negative and >10000 values: original display unchanged, saving blocked", async () => {
  const page = makePage({ user: await account() });
  await page.settle();
  page.setInputs({ straw: -4, cup: 10001 });
  page.$("go").click(); await page.settle();
  assert.ok(page.text("sS").length > 0, "original results still shown");
  assert.strictEqual(page.$("pt-save").disabled, true);
  const msg = page.text("pt-save-msg");
  assert.match(msg, /Plastic straw: must not be negative/);
  assert.match(msg, /Disposable plastic\/coated cup: must not exceed 10000/);
  assert.strictEqual(posts(page, "/api/history").length, 0);
  assert.strictEqual(posts(page, "/api/calculate").length, 0, "invalid values never sent");
});

test("no ID: saving explains what to do", async () => {
  const page = makePage();
  await page.settle();
  page.$("go").click(); await page.settle();
  assert.strictEqual(page.$("pt-save").disabled, true);
  assert.match(page.text("pt-save-msg"), /Sign in or create an account above to save/);
});

test("only script.js ever uses innerHTML (new sections use safe text)", async () => {
  const page = makePage({ user: await account() });
  await page.settle();
  page.$("go").click(); await page.settle();
  page.$("pt-save").click(); await page.settle();
  const bad = page.doc.innerHTMLWrites.filter((e) => e.closestId().startsWith("pt-"));
  assert.deepStrictEqual(bad.map((e) => e.closestId()), []);
});

/* ---------------------------------------- stage 6: challenges --- */

function buttonsIn(page, id, label) {
  return page.findAll(page.$(id), (e) => e.tagName === "BUTTON" && e.textContent === label);
}

test("challenges: listed without ID, no buttons until ID chosen", async () => {
  const page = makePage();
  await page.settle();
  assert.match(page.text("pt-challenge-list"), /Avoid plastic water bottles for seven days/);
  assert.match(page.text("pt-challenge-list"), /Sign in above to join challenges/);
  assert.strictEqual(page.findAll(page.$("pt-challenge-list"), (e) => e.tagName === "BUTTON").length, 0);
});

function checkInButtons(page) {
  return page.findAll(page.$("pt-challenge-list"),
    (e) => e.tagName === "BUTTON" && /^Check in for today/.test(e.textContent));
}

/* Server's "today" for a user (the browser never decides the day). */
async function serverToday(userId) {
  const r = await apiFetch(SERVER + "/api/challenges?user_id=" + userId);
  const joined = (await r.json()).challenges.find((c) => c.streak);
  return joined.streak.today;
}

function addDays(ymd, k) {
  const d = new Date(ymd + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + k);
  return d.toISOString().slice(0, 10);
}

/* Write past check-ins straight into the server's SQLite file - the only
   way to simulate earlier days against a real server. */
function seedCheckins(userId, challengeId, dates) {
  const { execFileSync } = require("child_process");
  const code = [
    "import sqlite3, sys, json",
    "c = sqlite3.connect(sys.argv[1])",
    "for i, d in enumerate(json.loads(sys.argv[4])):",
    "    c.execute(\"INSERT INTO challenge_checkins (user_id, challenge_id, checkin_date, streak_day, journey, created_at)"
      + " VALUES (?, ?, ?, ?, 1, 'seed')\", (sys.argv[2], int(sys.argv[3]), d, i + 1))",
    "c.commit()",
  ].join("\n");
  execFileSync(process.env.PT_PYTHON, ["-c", code, process.env.PT_DB, userId, String(challengeId),
                                       JSON.stringify(dates)]);
}

test("challenges: join -> daily check-in -> tracker, no badge after day 1", async () => {
  const acct = await account(); const id = acct.id;
  const page = makePage({ user: acct });
  await page.settle();
  assert.strictEqual(buttonsIn(page, "pt-challenge-list", "Join challenge").length, 5);
  buttonsIn(page, "pt-challenge-list", "Join challenge")[0].click();
  await page.settle();
  assert.deepStrictEqual(posts(page, "/api/challenges/join")[0].body, { user_id: id, challenge_id: 1 });
  let list = page.text("pt-challenge-list");
  assert.match(list, /Joined "Avoid plastic water bottles/);
  assert.match(list, /In progress/);
  assert.match(list, /0\/7 days · current streak/);
  assert.match(list, /Today's check-in is ready\. Mark Day 1/);
  assert.match(page.text("pt-checkin-reminder"), /Today's check-in is waiting\..*Avoid plastic water bottles/);
  assert.strictEqual(page.$("pt-checkin-reminder").hidden, false);
  const tracker = page.findAll(page.$("pt-challenge-list"), (e) => e.className === "pt-streak-days")[0];
  assert.strictEqual(tracker.children.length, 7);

  assert.deepStrictEqual(checkInButtons(page).map((b) => b.textContent), ["Check in for today (Day 1)"]);
  const button = checkInButtons(page)[0];
  button.click(); button.click();                      // double click
  await page.settle();
  assert.strictEqual(posts(page, "/api/challenges/checkin").length, 1, "button sends one request");
  assert.deepStrictEqual(posts(page, "/api/challenges/checkin")[0].body, { user_id: id, challenge_id: 1 });
  list = page.text("pt-challenge-list");
  assert.match(list, /Great job! Day 1 of 7 completed\. Come back tomorrow to continue your streak\./);
  assert.match(list, /does not change your measured footprint/);
  assert.match(list, /1\/7 days/);
  assert.match(list, /Next check-in: Tomorrow/);
  assert.match(list, /Today's check-in is done/);
  assert.strictEqual(checkInButtons(page).length, 0, "no second check-in today");
  const done = page.findAll(page.$("pt-challenge-list"), (e) => /\bpt-day-done\b/.test(e.className));
  assert.strictEqual(done.length, 1);
  assert.strictEqual(page.$("pt-checkin-reminder").hidden, true);
  assert.match(page.text("pt-badges"), /No badges yet/);

  // The API itself refuses a second check-in today (not just the UI).
  const again = await apiFetch(SERVER + "/api/challenges/checkin", { method: "POST",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify({ user_id: id, challenge_id: 1 }) });
  assert.strictEqual(again.status, 409);
});

test("challenges: welcome back -> day 7 -> completed with badge", async () => {
  const acct = await account(); const id = acct.id;
  await apiFetch(SERVER + "/api/challenges/join", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: id, challenge_id: 3 }) });
  const today = await serverToday(id);
  seedCheckins(id, 3, [-6, -5, -4, -3, -2, -1].map((k) => addDays(today, k)));
  const page = makePage({ user: acct });
  await page.settle();
  assert.match(page.text("pt-checkin-reminder"), /Welcome back! Your next daily check-in is ready\./);
  let list = page.text("pt-challenge-list");
  assert.match(list, /Welcome back! Your next daily check-in is ready \(Day 7 of 7\)/);
  assert.match(list, /6\/7 days/);
  assert.match(page.text("pt-badges"), /No badges yet/);
  assert.deepStrictEqual(checkInButtons(page).map((b) => b.textContent), ["Check in for today (Day 7)"]);
  checkInButtons(page)[0].click();
  await page.settle();
  list = page.text("pt-challenge-list");
  assert.match(list, /Congratulations! You completed your 7-day challenge!/);
  assert.match(list, /7\/7 days/);
  assert.match(list, /Completed on .* \(self-reported\)/);
  assert.strictEqual(checkInButtons(page).length, 0);
  assert.match(page.text("pt-badges"), /First Step/);
  assert.match(page.text("pt-badges"), /Self-reported/);
  assert.strictEqual(buttonsIn(page, "pt-challenge-list", "Join challenge").length, 4);
});

const restMarks = (page) => page.findAll(page.$("pt-challenge-list"), (e) => /\bpt-day-rest\b/.test(e.className || ""));

test("challenges: one missed day uses the rest day and the streak continues", async () => {
  const acct = await account(); const id = acct.id;
  await apiFetch(SERVER + "/api/challenges/join", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: id, challenge_id: 2 }) });
  const today = await serverToday(id);
  seedCheckins(id, 2, [-4, -3, -2].map((k) => addDays(today, k)));     // days 1-3, then yesterday missed
  const page = makePage({ user: acct });
  await page.settle();
  let list = page.text("pt-challenge-list");
  assert.match(list, /You missed a day, but your streak is safe! Your rest day has been used\. Check in today for Day 4 of 7\./);
  assert.match(list, /3\/7 days/, "the streak is kept");
  assert.match(list, /Rest day used .*missing another day will restart the challenge/);
  assert.strictEqual(restMarks(page).length, 1, "one rest-day marker in the tracker");
  const cells = page.findAll(page.$("pt-challenge-list"), (e) => e.tagName === "LI").map((li) => li.textContent);
  assert.deepStrictEqual(cells.slice(0, 5).map((t) => t.replace(/ –.*$/, "")), ["✓Day 1", "✓Day 2", "✓Day 3", "☾Rest", "4Day 4"]);
  assert.match(page.text("pt-checkin-reminder"), /Your streak is safe/);
  assert.deepStrictEqual(checkInButtons(page).map((b) => b.textContent), ["Check in for today (Day 4)"]);
  checkInButtons(page)[0].click();
  await page.settle();
  list = page.text("pt-challenge-list");
  assert.match(list, /You missed a day, but your streak is safe! Your rest day has been used\. Day 4 of 7 completed\./);
  assert.match(list, /4\/7 days/);
  assert.strictEqual(restMarks(page).length, 1, "the rest day stays visible");
  assert.doesNotMatch(list, /Previous best/, "no earlier attempt");
});

test("challenges: a second missed day resets, previous progress stays visible", async () => {
  const acct = await account(); const id = acct.id;
  await apiFetch(SERVER + "/api/challenges/join", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: id, challenge_id: 2 }) });
  const today = await serverToday(id);
  seedCheckins(id, 2, [-5, -4, -3].map((k) => addDays(today, k)));     // then 2 days missed in a row
  const page = makePage({ user: acct });
  await page.settle();
  let list = page.text("pt-challenge-list");
  assert.match(list, /Your streak has reset, but your previous progress is saved\. Start again today!/);
  assert.match(list, /0\/7 days/);
  assert.match(list, /Previous best: 3 of 7 days · 3 check-ins in total\./);
  assert.strictEqual(restMarks(page).length, 0);
  assert.deepStrictEqual(checkInButtons(page).map((b) => b.textContent), ["Check in for today (Day 1)"]);
  checkInButtons(page)[0].click();
  await page.settle();
  list = page.text("pt-challenge-list");
  assert.match(list, /Great job! Day 1 of 7 completed/);
  assert.match(list, /Rest day available: you can miss one day without losing your streak\./, "a new attempt has its own rest day");
  assert.match(list, /Previous best: 3 of 7 days · 4 check-ins in total\./);
});

test("challenges: server conflict message is shown, not swallowed", async () => {
  const acct = await account(); const id = acct.id;
  await apiFetch(SERVER + "/api/challenges/join", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: id, challenge_id: 2 }) });
  const page = makePage({ user: acct });
  await page.settle();
  // Check in from "another tab" first, then click the stale button here.
  await apiFetch(SERVER + "/api/challenges/checkin", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: id, challenge_id: 2 }) });
  checkInButtons(page)[0].click();
  await page.settle();
  assert.match(page.text("pt-challenge-list"), /already checked in today/);
  assert.strictEqual(checkInButtons(page).length, 0);
});

test("passport: new user gets a friendly message, not an error", async () => {
  const page = makePage({ user: await account() });
  await page.settle();
  assert.match(page.text("pt-passport"), /No passport yet/);
  assert.doesNotMatch(page.text("pt-passport"), /unavailable/);
});

test("passport: measured and self-reported sections, estimate explained", async () => {
  const acct = await account(); const id = acct.id;
  const page = makePage({ user: acct });
  await page.settle();
  page.$("go").click(); await page.settle();
  page.$("pt-save").click(); await page.settle();
  let text = page.text("pt-passport");
  assert.match(text, /1saved footprints/);
  assert.match(text, /79latest eco score/);
  assert.match(text, /Not enough data for a reduction estimate/);
  page.setInputs(LOWER); page.$("go").click(); await page.settle();
  page.$("pt-save").click(); await page.settle();
  buttonsIn(page, "pt-challenge-list", "Join challenge")[0].click(); await page.settle();
  checkInButtons(page)[0].click(); await page.settle();
  text = page.text("pt-passport");
  assert.match(text, /2saved footprints/);
  assert.match(text, /0challenges completed/);             // day 1 of 7 only
  assert.match(text, /-172 gchange \/ week since first save/);
  assert.match(text, /Estimated plastic avoided since your first save/);
  assert.match(text, /less than one week/);           // honest note for same-day saves
  assert.match(text, /Self-reported actions/);
  assert.match(text, /No challenges completed yet/);
  assert.match(text, /approximate project assumption/);
  assert.match(text, /Team: not in a campus team yet/);
  assert.match(page.text("pt-badges"), /Measured Reducer/);
  assert.match(page.text("pt-badges"), /Measured/);
});

test("accounts: claim fields in a closed claim box are ignored", async () => {
  const page = makePage();
  await page.settle();
  page.$("pt-tab-register").click();
  page.$("pt-register-username").value = "closed" + Date.now().toString(36);
  page.$("pt-register-password").value = "green-bottle-closed-1";
  page.$("pt-claim-box").open = true;
  page.$("pt-claim-id").value = "someone_else";
  page.$("pt-claim-code").value = "AAAAA-AAAAA";
  page.$("pt-claim-box").open = false;              // student changed their mind
  page.$("pt-register-form").dispatch("submit");
  await page.settle();
  const body = posts(page, "/api/auth/register")[0].body;
  assert.strictEqual(body.claim_id, undefined);
  assert.strictEqual(body.claim_code, undefined);
  assert.match(page.ctx.PlastiIntegration.state.userId, /^pt-/);
  assert.match(page.text("pt-account-msg"), /Account created/);
});

test("signing out and in as another student never shows the previous student's data", async () => {
  const a = await account("alpha"), b = await account("beta");
  const page = makePage({ user: a });
  await page.settle();
  page.$("go").click(); await page.settle();
  page.$("pt-save").click(); await page.settle();
  assert.match(page.text("pt-history"), /1 saved week/);
  page.signOut(); await page.settle();
  assert.match(page.text("pt-history"), /Sign in to see your saved weeks/);
  page.signIn(b.username, b.password); await page.settle();
  assert.strictEqual(page.ctx.PlastiIntegration.state.userId, b.id);
  assert.match(page.text("pt-history"), /No saved weeks yet/);
  assert.match(page.text("pt-passport"), /No passport yet/);
  assert.doesNotMatch(page.text("pt-passport"), new RegExp(a.id));
});

test("two tabs: after another student signs in elsewhere, this page never acts on their account", async () => {
  const a = await account("taba"), b = await account("tabb");
  const page = makePage({ user: a });
  await page.settle();
  assert.strictEqual(page.ctx.PlastiIntegration.state.userId, a.id);
  // Another tab of the same browser signs in as b: the shared cookie changes,
  // but this page still shows a.
  page.jar.cookie = b.cookie;
  page.$("go").click(); await page.settle();
  page.$("pt-save").click(); await page.settle();
  const save = posts(page, "/api/history")[0];
  assert.strictEqual(save.headers["X-PlastiTrack-User"], a.id, "the page says which student it shows");
  // Nothing was saved for either student, and the page now shows b.
  assert.strictEqual((await api("GET", "/api/history?user_id=" + a.id)).total_records, 0);
  assert.strictEqual((await api("GET", "/api/history?user_id=" + b.id)).total_records, 0);
  assert.strictEqual(page.ctx.PlastiIntegration.state.userId, b.id);
  assert.match(page.text("pt-account-who"), new RegExp("Signed in as .*" + b.username));
  assert.match(page.text("pt-account-msg"),
    new RegExp("You signed in as " + b.username + " in another tab or window.*Nothing was changed for " + a.username));
  // From now on the page works normally for b.
  page.$("go").click(); await page.settle();
  page.$("pt-save").click(); await page.settle();
  assert.strictEqual((await api("GET", "/api/history?user_id=" + b.id)).total_records, 1);
  assert.strictEqual((await api("GET", "/api/history?user_id=" + a.id)).total_records, 0);
});

/* -------------------------------------------- stage 7: campus --- */

async function api(method, url, body) {
  const r = await apiFetch(SERVER + url, { method, headers: { "Content-Type": "application/json" },
                                        body: body ? JSON.stringify(body) : undefined });
  return r.json();
}

const hidden = (page, id) => page.$(id).hidden === true;
const codeShown = (page) => (page.text("pt-team-status").match(/Join code: ([2-9A-Z]{4}-[2-9A-Z]{4})/) || [])[1];

async function saveTwoWeeks(page) {
  page.$("go").click(); await page.settle(); page.$("pt-save").click(); await page.settle();
  page.setInputs(LOWER); page.$("go").click(); await page.settle(); page.$("pt-save").click(); await page.settle();
}

async function joinWithCode(page, code) {
  page.$("pt-join-code").value = code;
  page.$("pt-join-form").dispatch("submit"); await page.settle();
}

test("campus: create and lead a team, classmates join with the code, ranked from 3 members", async () => {
  const leader = await account();
  const team = "Team " + freshId("t");
  const page = makePage({ user: leader });
  await page.settle();
  assert.match(page.text("pt-team-status"), /not in a team yet/);
  assert.ok(!hidden(page, "pt-team-forms") && hidden(page, "pt-team-leader") && hidden(page, "pt-team-member"));
  assert.ok(hidden(page, "pt-team-stats-box"), "no team statistics outside a team");
  page.$("pt-team-name").value = "  " + team + "  ";
  page.$("pt-create-form").dispatch("submit"); await page.settle();
  assert.deepStrictEqual(posts(page, "/api/campus/teams")[0].body, { name: team });
  assert.match(page.text("pt-team-msg"), /created and you lead it/);
  assert.match(page.text("pt-team-status"), new RegExp("Your team: " + team + ".*1 member.*you lead this team"));
  const code = codeShown(page);
  assert.ok(code, "the leader sees the join code");
  assert.ok(page.text("pt-team-msg").includes(code), "code repeated in the success message");
  assert.ok(hidden(page, "pt-team-forms") && !hidden(page, "pt-team-leader") && hidden(page, "pt-team-member"));
  assert.ok(!hidden(page, "pt-team-stats-box"));
  assert.match(page.text("pt-team-stats"), /Save your footprint in the Calculator to count/);
  assert.match(page.text("pt-leaderboard"), new RegExp("Not ranked yet.*" + team + " \\(0 so far\\)"));

  // Two saved weeks alone do not rank a team, and nothing from one
  // student's data is published.
  await saveTwoWeeks(page);
  assert.match(page.text("pt-leaderboard"), new RegExp(team + " \\(1 so far\\)"));
  let stats = page.text("pt-team-stats");
  assert.match(stats, /Not rankedleaderboard position/);
  assert.match(stats, /1 of 1members with 2\+ saved weeks/);
  assert.match(stats, /–avg\. change in plastic/);
  assert.match(stats, /–measured reduction/);
  assert.match(stats, /Needs at least 3 members with two comparable saved weeks \(1 so far\)/);
  assert.match(stats, /hidden for now/);
  assert.match(stats, /Your saved weeks will count towards your team's ranking once it is ranked/);
  assert.doesNotMatch(stats, /81\.1/);
  assert.match(page.text("pt-summary"), /at least 3 members/);

  // A classmate joins with the code (any case, with or without the dash).
  const mate = makePage({ user: await account() });
  await mate.settle();
  await joinWithCode(mate, " " + code.toLowerCase() + " ");
  assert.deepStrictEqual(posts(mate, "/api/campus/join")[0].body, { join_code: code.replace("-", "") });
  assert.match(mate.text("pt-team-msg"), new RegExp("You joined " + team));
  assert.match(mate.text("pt-team-status"), new RegExp("2 members.*leader: " + leader.username));
  assert.strictEqual(codeShown(mate), undefined, "members never see the join code");
  assert.ok(hidden(mate, "pt-team-forms") && hidden(mate, "pt-team-leader") && !hidden(mate, "pt-team-member"));
  assert.strictEqual(mate.$("pt-join-code").value, "");
  await saveTwoWeeks(mate);
  assert.match(mate.text("pt-team-stats"), /2 of 2members/);
  assert.match(mate.text("pt-team-stats"), /–avg\. change/);

  // The third member with two saved weeks ranks the team.
  const third = makePage({ user: await account() });
  await third.settle();
  await joinWithCode(third, code);
  assert.match(third.text("pt-team-stats"), /Save your footprint/);
  await saveTwoWeeks(third);
  const row = third.findAll(third.$("pt-leaderboard"), (e) => e.tagName === "TR").find((r) => r.textContent.includes(team));
  assert.ok(row, "team ranked once 3 members have two saved weeks");
  assert.match(row.textContent, /81\.1% less/);
  assert.match(row.textContent, /3 of 3/);
  stats = third.text("pt-team-stats");
  assert.match(stats, /#\d+ of \d+leaderboard position/);
  assert.match(stats, /81\.1% lessavg\. change in plastic/);
  assert.doesNotMatch(stats, /hidden for now/);
  assert.match(stats, /Your saved weeks count towards your team's ranking\./);
  assert.match(third.text("pt-leaderboard"), /How ranking works/);
  assert.match(third.text("pt-summary"), /saved footprints/);
  // The leader sees the same team figures - and still no member list.
  page.signOut(); await page.settle();
  page.signIn(leader.username, leader.password); await page.settle();
  assert.match(page.text("pt-team-stats"), /81\.1% lessavg\. change in plastic/);
  assert.match(page.text("pt-team-stats"), /3 of 3members/);
  assert.doesNotMatch(page.text("pt-team-stats") + page.text("pt-team-status"), /pt-[0-9a-f]{6,}/);
});

test("campus: wrong or malformed join codes explain what to do", async () => {
  const page = makePage({ user: await account() });
  await page.settle();
  page.$("pt-join-code").value = "abc";
  page.$("pt-join-form").dispatch("submit");
  assert.match(page.text("pt-team-msg"), /8 letters and digits/);
  assert.strictEqual(posts(page, "/api/campus/join").length, 0, "malformed code never sent");
  page.$("pt-join-code").value = "ZZZZ-ZZZZ";
  page.$("pt-join-form").dispatch("submit"); await page.settle();
  assert.match(page.text("pt-team-msg"), /doesn't match any team/);
  assert.match(page.text("pt-team-status"), /not in a team yet/);
});

test("campus: leader tools ask first, hand over, new code, leave and disband", async () => {
  const leader = await account(), mateAcct = await account();
  const team = "Lead " + freshId("l");
  const page = makePage({ user: leader });
  await page.settle();
  let answer = true;
  const asked = [];
  page.ctx.confirm = (q) => { asked.push(q); return answer; };
  page.$("pt-team-name").value = team; page.$("pt-create-form").dispatch("submit"); await page.settle();
  const code = codeShown(page);

  // New code: cancelled first (nothing sent), then confirmed.
  answer = false;
  page.$("pt-team-newcode").click(); await page.settle();
  assert.strictEqual(posts(page, "/api/campus/my-team/new-code").length, 0);
  answer = true;
  page.$("pt-team-newcode").click(); await page.settle();
  const code2 = codeShown(page);
  assert.ok(code2 && code2 !== code, "a new code is shown");
  assert.match(page.text("pt-team-msg"), new RegExp("New join code: " + code2));

  // A username is needed for hand-over / removal.
  page.$("pt-team-transfer").click();
  assert.match(page.text("pt-team-msg"), /Type the member's username first/);
  page.$("pt-leader-username").value = "not-a-member-" + freshId("n");
  page.$("pt-team-remove").click(); await page.settle();
  assert.match(page.text("pt-team-msg"), /No member of your team has that username/);

  const mate = makePage({ user: mateAcct });
  await mate.settle();
  mate.$("pt-join-code").value = code2; mate.$("pt-join-form").dispatch("submit"); await mate.settle();

  // Hand over leadership: the old leader becomes a member and can leave.
  page.$("pt-leader-username").value = mateAcct.username;
  page.$("pt-team-transfer").click(); await page.settle();
  assert.match(asked[asked.length - 1], /Make ".*" the team leader/);
  assert.deepStrictEqual(posts(page, "/api/campus/my-team/leader")[0].body, { username: mateAcct.username });
  assert.match(page.text("pt-team-status"), new RegExp("leader: " + mateAcct.username));
  assert.strictEqual(codeShown(page), undefined);
  assert.ok(hidden(page, "pt-team-leader") && !hidden(page, "pt-team-member"));
  page.$("pt-team-leave").click(); await page.settle();
  assert.match(page.text("pt-team-msg"), new RegExp("You left " + team));
  assert.match(page.text("pt-team-status"), /not in a team yet/);

  // Disband: the new leader must type the team's name.
  mate.ctx.PlastiIntegration.refreshAll(); await mate.settle();
  assert.ok(!hidden(mate, "pt-team-leader"), "the new leader gets the tools");
  mate.ctx.prompt = () => null;                       // cancelled
  mate.$("pt-team-disband").click(); await mate.settle();
  assert.strictEqual(posts(mate, "/api/campus/my-team/disband").length, 0);
  mate.ctx.prompt = () => "wrong name";
  mate.$("pt-team-disband").click(); await mate.settle();
  assert.match(mate.text("pt-team-msg"), /Type the team's name exactly/);
  mate.ctx.prompt = () => team.toLowerCase();
  mate.$("pt-team-disband").click(); await mate.settle();
  assert.match(mate.text("pt-team-msg"), new RegExp("Team \"" + team + "\" was disbanded"));
  assert.match(mate.text("pt-team-status"), /not in a team yet/);
  assert.doesNotMatch(mate.text("pt-leaderboard"), new RegExp(team));
});

test("campus: duplicate team and reserved [SAMPLE] names give clear messages", async () => {
  const team = "Dup " + freshId("d");
  const first = makePage({ user: await account() });
  await first.settle();
  first.$("pt-team-name").value = team; first.$("pt-create-form").dispatch("submit"); await first.settle();
  const page = makePage({ user: await account() });
  await page.settle();
  page.$("pt-team-name").value = team.toUpperCase(); page.$("pt-create-form").dispatch("submit"); await page.settle();
  assert.match(page.text("pt-team-msg"), /already exists/);
  page.$("pt-team-name").value = "[Sample] Fake"; page.$("pt-create-form").dispatch("submit"); await page.settle();
  assert.match(page.text("pt-team-msg"), /reserved/);
  assert.strictEqual(posts(page, "/api/campus/teams").length, 1, "reserved name never sent");
  page.$("pt-team-name").value = "x"; page.$("pt-create-form").dispatch("submit");
  assert.match(page.text("pt-team-msg"), /2-60 characters/);
});

test("campus: signed out, the team forms are hidden and explain what to do", async () => {
  const page = makePage();
  await page.settle();
  assert.ok(hidden(page, "pt-team-forms") && hidden(page, "pt-team-leader") && hidden(page, "pt-team-member"));
  assert.match(page.text("pt-team-status"), /Sign in above to create or join a team/);
  assert.ok(hidden(page, "pt-team-stats-box"), "no team statistics when signed out");
});

test("XSS: a team name with HTML is shown as plain text everywhere", async () => {
  const evil = '<img src=x onerror="alert(1)"> ' + freshId("x");
  const ownerAcct = await account();
  await api("POST", "/api/campus/teams", { user_id: ownerAcct.id, name: evil });
  const page = makePage({ user: ownerAcct });
  await page.settle();
  assert.ok(page.text("pt-team-status").includes(evil));
  assert.ok(page.text("pt-leaderboard").includes(evil));
  const imgs = page.findAll(page.doc.getElementById("pt-campus"), (e) => e.tagName === "IMG");
  assert.strictEqual(imgs.length, 0, "no <img> element was created");
  const bad = page.doc.innerHTMLWrites.filter((e) => e.closestId().startsWith("pt-"));
  assert.strictEqual(bad.length, 0);
});

test("sample data: hidden by default, labelled when shown, never joinable", async () => {
  // Create sample data exactly like the seed script does (sample-only path).
  const { execFileSync } = require("child_process");
  const page = makePage({ user: await account() });
  await page.settle();
  assert.strictEqual(page.$("pt-show-sample").checked, false);
  const initial = page.calls.filter((c) => /campus\/(summary|leaderboard)/.test(c.url));
  assert.ok(initial.length >= 2 && initial.every((c) => c.url.endsWith("include_sample=false")));
  assert.doesNotMatch(page.text("pt-leaderboard"), /\[SAMPLE\]/);

  // Seed via the real script into the same database the server uses.
  execFileSync(process.env.PT_PYTHON, ["-m", "backend.seed_sample_data"],
               { cwd: ROOT, env: Object.assign({}, process.env, { PLASTITRACK_DB: process.env.PT_DB }) });
  page.ctx.PlastiIntegration.refreshAll(); await page.settle();
  assert.doesNotMatch(page.text("pt-leaderboard"), /\[SAMPLE\]/, "still hidden after seeding");
  assert.doesNotMatch(page.text("pt-summary"), /SAMPLE demo data/);

  page.$("pt-show-sample").checked = true; page.$("pt-show-sample").dispatch("change"); await page.settle();
  assert.match(page.text("pt-leaderboard"), /\[SAMPLE\] Green Warriors/);
  assert.match(page.text("pt-leaderboard"), /not real student participation/);
  assert.match(page.text("pt-summary"), /not real student participation/);
  const sampleRows = page.findAll(page.$("pt-leaderboard"), (e) => e.tagName === "TR")
    .filter((r) => r.textContent.includes("[SAMPLE]"));
  assert.ok(sampleRows.length >= 1 && sampleRows.every((r) => /Sample/.test(r.textContent.replace("[SAMPLE]", ""))),
            "every sample row carries the Sample tag");

  page.$("pt-show-sample").checked = false; page.$("pt-show-sample").dispatch("change"); await page.settle();
  assert.doesNotMatch(page.text("pt-leaderboard"), /\[SAMPLE\]/);
  execFileSync(process.env.PT_PYTHON, ["-m", "backend.seed_sample_data", "--remove"],
               { cwd: ROOT, env: Object.assign({}, process.env, { PLASTITRACK_DB: process.env.PT_DB }) });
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
