// Test helpers for student accounts (used by the fake-page harnesses).
//
// Node's fetch has no cookie store, but a real browser keeps the
// HttpOnly session cookie for the page. jarFetch() gives each fake page
// its own one-cookie jar, so the page's own requests behave like a browser
// tab: the cookie set by /api/auth/login or /register is sent back with
// every later request, and cleared when the server clears it.
"use strict";
const assert = require("assert");

const COOKIE = "plastitrack_session";

function updateJar(jar, response) {
  const list = typeof response.headers.getSetCookie === "function"
    ? response.headers.getSetCookie() : [];
  for (const header of list) {
    const pair = header.split(";")[0];
    if (!pair.startsWith(COOKIE + "=")) continue;
    const cleared = /max-age=0/i.test(header) || /expires=thu, 01 jan 1970/i.test(header) ||
                    pair === COOKIE + "=";
    jar.cookie = cleared ? "" : pair;
  }
}

/* fetch(url, opts) that sends and stores the session cookie in `jar`. */
function jarFetch(base, jar) {
  return (url, opts) => {
    const options = Object.assign({}, opts || {});
    options.headers = Object.assign({}, (opts && opts.headers) || {});
    if (jar.cookie) options.headers.Cookie = jar.cookie;
    return fetch(base + url, options).then((response) => { updateJar(jar, response); return response; });
  };
}

let counter = 0;
// PlastiTrack ID -> session cookie of every account registered by a test.
const SESSIONS = new Map();

/* Since Phase 2 personal data needs the owner's session. For a direct API
   call (outside a fake page), return the Cookie header of the user the
   call names (user_id in the query string or JSON body), if that user is
   one of the test accounts. */
function sessionHeaders(url, body) {
  let named = null;
  const query = String(url).split("?")[1];
  if (query) named = new URLSearchParams(query).get("user_id");
  if (!named && body) {
    try { named = (typeof body === "string" ? JSON.parse(body) : body).user_id || null; } catch (e) { named = null; }
  }
  return named && SESSIONS.has(named) ? { Cookie: SESSIONS.get(named) } : {};
}

/* fetch() for direct API calls in tests: adds sessionHeaders(). */
function apiFetch(url, opts) {
  const options = Object.assign({}, opts || {});
  options.headers = Object.assign({}, (opts && opts.headers) || {}, sessionHeaders(url, options.body));
  return fetch(url, options);
}

/* Register a fresh student account through the real API.
   Returns {id (PlastiTrack ID), username, password, cookie}. */
async function registerAccount(server, prefix) {
  counter += 1;
  const username = (prefix || "st") + Date.now().toString(36) + counter;
  const password = "green-bottle-" + counter + "-pass";
  const response = await fetch(server + "/api/auth/register", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  const body = await response.json();
  assert.strictEqual(response.status, 201, JSON.stringify(body));
  const jar = { cookie: "" };
  updateJar(jar, response);
  assert.ok(jar.cookie, "session cookie set on registration");
  SESSIONS.set(body.user.plastitrack_id, jar.cookie);
  return { id: body.user.plastitrack_id, username, password, cookie: jar.cookie };
}

module.exports = { COOKIE, jarFetch, registerAccount, sessionHeaders, apiFetch };
