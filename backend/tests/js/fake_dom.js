// Minimal fake browser page for Node tests (no dependencies).
// Builds elements for every id in index.html, runs the given real scripts
// in one sandbox, and forwards fetch() to a real server.
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { jarFetch } = require("./session_jar");

class TextNode {
  constructor(text) { this.nodeType = 3; this._text = String(text); this.parentNode = null; }
  get textContent() { return this._text; }
  set textContent(v) { this._text = String(v); }
}

class Element {
  constructor(doc, tag, attrs, ns) {
    this.ownerDocument = doc;
    this.namespaceURI = ns || "http://www.w3.org/1999/xhtml";
    this.nodeType = 1;
    this.tagName = ns ? tag : tag.toUpperCase();
    this.children = [];
    this.parentNode = null;
    this.className = "";
    this.style = {};
    this.attributes = {};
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
  setAttribute(k, v) {
    this.attributes[k] = String(v);
    if (k === "class") this.className = String(v); else if (k === "id") this.id = String(v);
  }
  getAttribute(k) { return k === "class" ? this.className : this.attributes[k]; }
  removeAttribute(k) { delete this.attributes[k]; }
  focus() { this.ownerDocument.activeElement = this; }
  addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
  removeEventListener(type, fn) { this.listeners[type] = (this.listeners[type] || []).filter((f) => f !== fn); }
  dispatch(type, extra) {
    const evt = Object.assign({ type, target: this, preventDefault() {} }, extra || {});
    if (type === "click" && typeof this.onclick === "function") this.onclick(evt);
    (this.listeners[type] || []).forEach((fn) => fn(evt));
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
    this.listeners = {};
    this.title = (html.match(/<title>([^<]*)<\/title>/) || [])[1] || "";
    this.documentElement = new Element(this, "html");
    this.activeElement = null;
    this.body = new Element(this, "body");
    for (const m of html.matchAll(/<(\w+)([^>]*\bid="([^"]+)"[^>]*)>/g)) {
      const attrs = {};
      for (const a of m[2].matchAll(/([\w-]+)(?:="([^"]*)")?/g)) attrs[a[1]] = a[2] ?? "";
      this.register(new Element(this, m[1], attrs));
    }
    // The report container is a direct child of <body>, like in index.html.
    if (this.byId["pt-report"]) this.body.appendChild(this.byId["pt-report"]);
  }
  register(el) {
    this.byId[el.id] = el;
    if (el.id.startsWith("q_") && this.byId.inputs) el.parentNode = this.byId.inputs;
  }
  getElementById(id) { return this.byId[id] || null; }
  createElement(tag) { return new Element(this, tag); }
  createElementNS(ns, tag) { return new Element(this, tag, null, ns); }
  createTextNode(text) { return new TextNode(text); }
  addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
  removeEventListener(type, fn) { this.listeners[type] = (this.listeners[type] || []).filter((f) => f !== fn); }
}

function findAll(root, pred, out = []) {
  for (const c of root.children || []) {
    if (c.nodeType === 1) { if (pred(c)) out.push(c); findAll(c, pred, out); }
  }
  return out;
}

/**
 * options: root, server, scripts (file names), protocol, storedId,
 *          fetch (override), onPrint (called inside window.print)
 */
function makePage(options) {
  const html = fs.readFileSync(path.join(options.root, "index.html"), "utf8");
  const doc = new Document(html);
  const calls = [];
  const prints = [];
  let inflight = 0;
  const storage = {};
  const winListeners = {};
  // Session cookie of this "browser tab" (see session_jar.js).
  const jar = { cookie: options.user ? options.user.cookie : "" };
  const serverFetch = jarFetch(options.server || "", jar);
  const ctx = {
    document: doc,
    location: { protocol: options.protocol || "http:", hash: options.hash || "" },
    scrollTo: () => {},
    localStorage: {
      getItem: (k) => (k in storage ? storage[k] : null),
      setItem: (k, v) => { storage[k] = String(v); },
      removeItem: (k) => { delete storage[k]; },
    },
    AbortController, setTimeout, clearTimeout, console,
    addEventListener: (t, fn) => { (winListeners[t] = winListeners[t] || []).push(fn); },
    removeEventListener: (t, fn) => { winListeners[t] = (winListeners[t] || []).filter((f) => f !== fn); },
    matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
    print: () => {
      prints.push({
        bodyClass: doc.body.className,
        title: doc.title,
        reportText: doc.getElementById("pt-report").textContent,
      });
      if (options.onPrint) options.onPrint();
      (winListeners.afterprint || []).slice().forEach((fn) => fn({ type: "afterprint" }));
    },
    fetch: (url, opts) => {
      calls.push({ url, method: (opts && opts.method) || "GET",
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
  for (const name of options.scripts) {
    vm.runInContext(fs.readFileSync(path.join(options.root, name), "utf8"), ctx, { filename: name });
  }
  const $ = (id) => doc.getElementById(id);
  async function settle() {
    for (let idle = 0; idle < 3;) {
      await new Promise((r) => setTimeout(r, 15));
      idle = inflight === 0 ? idle + 1 : 0;
    }
  }
  return {
    ctx, doc, $, calls, prints, settle, winListeners,
    text: (id) => $(id).textContent,
    navigate: (hash) => {
      ctx.location.hash = hash;
      (winListeners.hashchange || []).slice().forEach((fn) => fn({ type: "hashchange" }));
    },
    setInputs: (values) => { for (const [id, v] of Object.entries(values)) $("q_" + id).value = String(v); },
    signIn: (username, password) => {
      $("pt-tab-signin").click();
      $("pt-signin-username").value = username; $("pt-signin-password").value = password;
      $("pt-signin-form").dispatch("submit");
    },
    jar,
    findAll: (root, pred) => findAll(root, pred),
  };
}

module.exports = { makePage, findAll };
