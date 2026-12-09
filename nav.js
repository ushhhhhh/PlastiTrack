/*
 * PlastiTrack page navigation (plain JavaScript, no framework).
 *
 * The website stays ONE page so the calculator, the saved-footprint
 * snapshot and your PlastiTrack ID are shared by every view. This file
 *  - shows one view at a time based on the address hash:
 *      #home #calculator #dashboard #challenges #passport #campus #report
 *    (links to an element inside a view, e.g. #pt-history, open that view);
 *  - runs the hamburger menu: a slide-out panel with the seven pages that
 *    closes on selection, on the backdrop, or with Escape.
 * If this file does not load, every view is shown one after another and
 * the navigation is a plain list of links.
 */
(function () {
  "use strict";

  var VIEWS = ["home", "calculator", "dashboard", "challenges", "passport", "campus", "report"];
  var DEFAULT_VIEW = "home";
  var root = document.documentElement;
  var current = null;

  function $(id) { return document.getElementById(id); }

  /* ------------------------------------------------------ views --- */

  /* Which view does a hash point to? null = not a view and not inside one. */
  function viewForHash(hash) {
    var name = String(hash || "").replace(/^#/, "");
    if (!name) { return DEFAULT_VIEW; }
    if (VIEWS.indexOf(name) >= 0) { return name; }
    for (var node = $(name); node; node = node.parentNode) {
      var id = node.id || "";
      if (id.indexOf("pt-view-") === 0) { return id.slice("pt-view-".length); }
    }
    return null;
  }

  function show(view, moveFocus) {
    if (VIEWS.indexOf(view) < 0) { view = DEFAULT_VIEW; }
    VIEWS.forEach(function (name) {
      var section = $("pt-view-" + name), link = $("pt-nav-" + name);
      if (section) {
        if (name === view) { section.classList.add("is-active"); }
        else { section.classList.remove("is-active"); }
      }
      if (link) {
        if (name === view) { link.setAttribute("aria-current", "page"); }
        else if (link.removeAttribute) { link.removeAttribute("aria-current"); }
        else { link.setAttribute("aria-current", ""); }
      }
    });
    root.setAttribute("data-view", view);
    var changed = view !== current;
    current = view;
    if (moveFocus && changed) {
      if (window.scrollTo) { window.scrollTo(0, 0); }
      var target = $("pt-view-" + view);
      if (target && target.focus) {
        try { target.focus({ preventScroll: true }); } catch (e) { target.focus(); }
      }
    }
    return view;
  }

  function onHashChange() {
    var name = String(window.location.hash || "").replace(/^#/, "");
    var view = viewForHash(window.location.hash);
    if (!view) { return; }  // e.g. the skip link: keep the current view
    var isView = !name || VIEWS.indexOf(name) >= 0;
    show(view, isView && !menuOpen);
    if (!isView) {
      // The browser could not scroll to an element that was hidden a moment ago.
      var el = $(name);
      if (el && el.scrollIntoView) { el.scrollIntoView(); }
    }
  }

  /* ------------------------------------------------------- menu --- */

  var menuOpen = false;
  var button = $("pt-menu-btn"), panel = $("pt-nav"), backdrop = $("pt-nav-backdrop"), closeBtn = $("pt-nav-close");

  function links() {
    return VIEWS.map(function (v) { return $("pt-nav-" + v); }).filter(Boolean);
  }

  function setMenu(open, returnFocus) {
    if (!button || !panel) { return; }
    menuOpen = open;
    button.setAttribute("aria-expanded", open ? "true" : "false");
    button.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    if (open) {
      root.classList.add("pt-menu-open");
      if (backdrop) { backdrop.removeAttribute ? backdrop.removeAttribute("hidden") : (backdrop.hidden = false); }
      var active = $("pt-nav-" + current) || links()[0];
      if (active && active.focus) { setTimeout(function () { active.focus(); }, 0); }
    } else {
      root.classList.remove("pt-menu-open");
      if (backdrop) { backdrop.setAttribute("hidden", ""); }
      if (returnFocus && button.focus) { button.focus(); }
    }
  }

  function onKeydown(e) {
    if (!menuOpen) { return; }
    if (e.key === "Escape" || e.key === "Esc") {
      e.preventDefault && e.preventDefault();
      setMenu(false, true);
      return;
    }
    if (e.key === "Tab") {
      // Keep keyboard focus inside the open panel.
      var items = [closeBtn].concat(links()).filter(Boolean);
      var first = items[0], last = items[items.length - 1];
      var active = document.activeElement;
      if (e.shiftKey && active === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && active === last) { e.preventDefault(); first.focus(); }
    }
  }

  function initMenu() {
    if (!button || !panel) { return; }
    button.addEventListener("click", function () { setMenu(!menuOpen, false); });
    if (closeBtn) { closeBtn.addEventListener("click", function () { setMenu(false, true); }); }
    if (backdrop) { backdrop.addEventListener("click", function () { setMenu(false, true); }); }
    links().forEach(function (link) {
      link.addEventListener("click", function () {
        // The hash change switches the view; close the panel straight away.
        setMenu(false, false);
      });
    });
    document.addEventListener("keydown", onKeydown);
    // The logo returns to Home.
    var logo = document.querySelector ? document.querySelector(".hero h1") : null;
    if (logo) {
      logo.addEventListener("click", function () { window.location.hash = "#home"; });
    }
  }

  root.classList.add("pt-views");
  window.addEventListener("hashchange", onHashChange);
  show(viewForHash(window.location.hash) || DEFAULT_VIEW, false);
  initMenu();
  // Enable the menu's slide animation only after the first frame, so the
  // panel does not visibly slide away while the page is loading.
  var raf = window.requestAnimationFrame || function (fn) { return setTimeout(fn, 16); };
  raf(function () { raf(function () { root.classList.add("pt-nav-ready"); }); });

  // For automated tests.
  window.PlastiNav = { views: VIEWS.slice(), show: show, viewForHash: viewForHash,
                       current: function () { return current; },
                       menuOpen: function () { return menuOpen; }, setMenu: setMenu };
})();
