/*
 * PlastiTrack page navigation (plain JavaScript, no framework).
 *
 * The website stays ONE page so the calculator, the saved-footprint
 * snapshot and your PlastiTrack ID are shared by every view. This file
 * shows one view at a time based on the address hash:
 *   #home  #calculator  #dashboard  #challenges  #passport  #campus  #report
 * Links to an element inside a view (e.g. #pt-history) open that view.
 * If this file does not load, every view is simply shown one after another.
 */
(function () {
  "use strict";

  var VIEWS = ["home", "calculator", "dashboard", "challenges", "passport", "campus", "report"];
  var DEFAULT_VIEW = "home";
  var root = document.documentElement;
  var current = null;

  function $(id) { return document.getElementById(id); }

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
    show(view, isView);
    if (!isView) {
      // The browser could not scroll to an element that was hidden a moment ago.
      var el = $(name);
      if (el && el.scrollIntoView) { el.scrollIntoView(); }
    }
  }

  root.classList.add("pt-views");
  window.addEventListener("hashchange", onHashChange);
  show(viewForHash(window.location.hash) || DEFAULT_VIEW, false);

  // For automated tests.
  window.PlastiNav = { views: VIEWS.slice(), show: show, viewForHash: viewForHash,
                       current: function () { return current; } };
})();
