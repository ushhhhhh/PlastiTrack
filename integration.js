/*
 * PlastiTrack frontend <-> backend integration (sections 4-7).
 *
 * - The original calculator in script.js is NOT modified. This file only
 *   adds an extra click listener to the existing "Calculate" button; the
 *   original handler always runs first and works with or without a server.
 * - All dynamic content is built with createElement + textContent (never
 *   innerHTML), so user-entered text such as team names is always shown as
 *   plain text and can never run as code.
 * - Students sign in to their own account (session cookie, HttpOnly, set
 *   by the server). state.userId is the signed-in student's PlastiTrack
 *   ID; it is empty when nobody is signed in.
 * - All calculations are rule-based (see script.js and the backend); there
 *   is no AI or machine learning here.
 */
(function () {
  "use strict";

  var API = window.PlastiAPI;
  // Before accounts existed the chosen nickname was kept here. It is
  // removed on load and no longer used.
  var OLD_STORAGE_KEY = "plastitrack.userId";

  var state = {
    online: false,        // server reachable?
    userId: "",           // signed-in student's PlastiTrack ID, "" if none
    account: null,        // {plastitrack_id, username, display_name, ...}
    snapshot: null,       // {raw, check} captured when Calculate is clicked
    stale: false,         // inputs edited after the last Calculate
    saving: false,
    showSample: false     // sample data hidden by default
  };

  // Loaders are registered by each section below.
  var userLoaders = [];     // need a user id
  var globalLoaders = [];   // campus-wide data

  /* ------------------------------------------------------- helpers --- */

  function $(id) { return document.getElementById(id); }

  /* Safe element builder: text is always set with textContent. */
  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text !== undefined && text !== null) { node.textContent = String(text); }
    return node;
  }

  function append(parent) {
    for (var i = 1; i < arguments.length; i++) {
      var child = arguments[i];
      if (child === null || child === undefined || child === false) { continue; }
      parent.appendChild(typeof child === "string"
        ? document.createTextNode(child) : child);
    }
    return parent;
  }

  function clear(node) {
    while (node && node.firstChild) { node.removeChild(node.firstChild); }
    return node;
  }

  function note(text) { return el("p", "note", text); }

  function setMsg(node, text, kind, lines) {
    if (!node) { return; }
    clear(node);
    node.className = "pt-msg" + (kind ? " pt-" + kind : "");
    if (text) { append(node, text); }
    if (lines && lines.length) {
      var ul = el("ul");
      lines.forEach(function (line) { append(ul, el("li", null, line)); });
      append(node, ul);
    }
  }

  function showIn(container) {
    clear(container);
    for (var i = 1; i < arguments.length; i++) { append(container, arguments[i]); }
  }

  function forgetOldStoredId() {
    try { window.localStorage.removeItem(OLD_STORAGE_KEY); } catch (e) { /* ignore */ }
  }

  function itemNames() {
    var names = {};
    (window.ITEMS || []).forEach(function (item) { names[item.id] = item.name; });
    return names;
  }

  function readRawInputs() {
    var raw = {};
    (window.ITEMS || []).forEach(function (item) {
      var input = $("q_" + item.id);
      raw[item.id] = input ? input.value : "";
    });
    return raw;
  }

  function fmt(value, digits) {
    var n = Number(value);
    return isFinite(n) ? n.toFixed(digits === undefined ? 1 : digits) : "–";
  }

  function signed(value, digits, unit) {
    var n = Number(value);
    if (!isFinite(n)) { return "–"; }
    return (n > 0 ? "+" : "") + n.toFixed(digits) + (unit || "");
  }

  function fmtDate(iso) {
    if (!iso) { return "–"; }
    try {
      var d = new Date(iso);
      if (isNaN(d.getTime())) { return String(iso); }
      return d.toLocaleString(undefined, { day: "numeric", month: "short",
        year: "numeric", hour: "2-digit", minute: "2-digit" });
    } catch (e) { return String(iso); }
  }

  function errorText(err) {
    return (err && err.message) ? err.message : "Something went wrong. Please try again.";
  }

  function errorLines(err) {
    return API.describeFieldErrors(err && err.details, itemNames());
  }

  function stat(value, label) {
    var box = el("div", "stat");
    append(box, el("b", null, value), el("span", null, label));
    return box;
  }

  function table(headers, rows, numericCols) {
    var wrap = el("div", "pt-table-wrap");
    var t = el("table", "pt-table");
    var thead = el("thead"), tr = el("tr");
    headers.forEach(function (h, i) {
      append(tr, el("th", numericCols && numericCols[i] ? "pt-num" : null, h));
    });
    append(thead, tr);
    var tbody = el("tbody");
    rows.forEach(function (cells) {
      var row = el("tr");
      cells.forEach(function (cell, i) {
        var td = el("td", numericCols && numericCols[i] ? "pt-num" : null);
        append(td, cell);
        append(row, td);
      });
      append(tbody, row);
    });
    append(t, thead, tbody);
    return append(wrap, t);
  }

  function sampleTag() { return el("span", "pt-sample", "Sample"); }

  /* Ignore responses that arrive after the user switched to another ID. */
  function forUser(userId, fn) {
    return function (data) { if (state.userId === userId) { fn(data); } };
  }

  /* -------------------------------------------- server connection --- */

  function setBanner(kind, text) {
    var banner = $("pt-server");
    if (!banner) { return; }
    banner.className = "pt-status" + (kind ? " pt-" + kind : "");
    banner.textContent = text;
  }

  function checkServer() {
    return API.health().then(function (health) {
      if (!health || health.database !== "ok") {
        throw new API.ApiError("http", "The server is running but its database is not ready.");
      }
      state.online = true;
      setBanner("ok", "Connected to the PlastiTrack server. Saving, challenges, " +
        "passport and campus features are available.");
      return API.me().then(function (who) {
        setAccount(who && who.authenticated ? who.user : null);
      }, function () { setAccount(null); }).then(refreshGlobal);
    }).catch(function (err) {
      state.online = false;
      setBanner("warn", errorText(err) + " The footprint calculator still works without the server.");
      showOffline();
    }).then(updateSaveButton);
  }

  function showOffline() {
    ["pt-history", "pt-challenge-list", "pt-badges", "pt-passport",
     "pt-team-status", "pt-summary", "pt-leaderboard"].forEach(function (id) {
      var node = $(id);
      if (node) { showIn(node, note("Server not available.")); }
    });
    var trend = $("pt-trend");
    if (trend) { clear(trend); }
    ["pt-team-forms", "pt-team-leader", "pt-team-member", "pt-team-stats-box"].forEach(function (id) { show($(id), false); });
  }

  function refreshUser() {
    if (!state.online) { return; }
    userLoaders.forEach(function (load) { load(state.userId); });
  }

  function refreshGlobal() {
    if (!state.online) { return; }
    globalLoaders.forEach(function (load) { load(); });
  }

  function refreshAll() { refreshUser(); refreshGlobal(); }

  /* --------------------------------------------------- account --- */

  function show(node, visible) { if (node) { node.hidden = !visible; } }

  function accountLabel(user) {
    return user.display_name ? user.display_name + " (" + user.username + ")" : user.username;
  }

  /* Signed in (user) or signed out (null): update the bar and reload every
     personal section, so one student's data is never left on screen. */
  var reportHelp = null;   // the report button's original help text

  function setAccount(user) {
    var changed = (state.account && state.account.plastitrack_id) !== (user && user.plastitrack_id);
    if (changed) {
      // A printed report belongs to the student who made it: never leave it
      // in the page for the next person on a shared computer.
      var report = $("pt-report");
      if (report) { clear(report); }
      if (reportHelp !== null) { setMsg($("pt-report-msg"), reportHelp); }
    }
    state.account = user || null;
    state.userId = user ? user.plastitrack_id : "";
    API.pageUser = user ? user.plastitrack_id : null;
    show($("pt-account-in"), !!user);
    show($("pt-account-out"), !user);
    var who = $("pt-account-who");
    if (who) {
      clear(who);
      if (user) {
        append(who, "Signed in as ", el("b", null, accountLabel(user)),
               " · PlastiTrack ID ", el("code", null, user.plastitrack_id));
      }
    }
    updateSaveButton();
    refreshUser();
  }

  function selectTab(which) {
    var register = which === "register";
    show($("pt-signin-form"), !register);
    show($("pt-register-form"), register);
    var a = $("pt-tab-signin"), b = $("pt-tab-register");
    if (a) { a.setAttribute("aria-pressed", String(!register)); a.className = "pt-tab" + (register ? "" : " pt-tab-on"); }
    if (b) { b.setAttribute("aria-pressed", String(register)); b.className = "pt-tab" + (register ? " pt-tab-on" : ""); }
    setMsg($("pt-account-msg"), "");
  }

  function value(id) { var n = $(id); return n ? String(n.value || "") : ""; }
  function setValue(id, v) { var n = $(id); if (n) { n.value = v; } }

  function accountError(err) {
    var details = (err && err.details) || {};
    var labels = { username: "Username", password: "Password", display_name: "Display name",
                   claim_id: "Earlier PlastiTrack ID", claim_code: "Claim code",
                   current_password: "Current password", new_password: "New password" };
    var lines = Object.keys(details).map(function (k) { return (labels[k] || k) + ": " + details[k]; });
    setMsg($("pt-account-msg"), errorText(err), "error", lines);
  }

  /* Disable a form's button while its request runs (no double submits). */
  function busy(buttonId, on) { var b = $(buttonId); if (b) { b.disabled = on; } }

  function onSignIn(e) {
    if (e) { e.preventDefault(); }
    if (!state.online) { setMsg($("pt-account-msg"), "Start the PlastiTrack server to sign in.", "error"); return; }
    var username = value("pt-signin-username").trim(), password = value("pt-signin-password");
    if (!username || !password) { setMsg($("pt-account-msg"), "Enter your username and password.", "error"); return; }
    if ($("pt-signin-btn") && $("pt-signin-btn").disabled) { return; }
    busy("pt-signin-btn", true);
    API.login(username, password).then(function (res) {
      setValue("pt-signin-password", "");
      setAccount(res.user);
      setMsg($("pt-account-msg"), "Signed in as " + res.user.username + ".", "success");
    }).catch(accountError).then(function () { busy("pt-signin-btn", false); });
  }

  function onRegister(e) {
    if (e) { e.preventDefault(); }
    if (!state.online) { setMsg($("pt-account-msg"), "Start the PlastiTrack server to create an account.", "error"); return; }
    if ($("pt-register-btn") && $("pt-register-btn").disabled) { return; }
    var details = {
      username: value("pt-register-username").trim(),
      password: value("pt-register-password")
    };
    var name = value("pt-register-name").trim();
    if (name) { details.display_name = name; }
    // Claim fields count only while their box is open: text typed there and
    // then hidden again must not turn a normal sign-up into a failed claim.
    var claimBox = $("pt-claim-box");
    var claimId = value("pt-claim-id").trim(), claimCode = value("pt-claim-code").trim();
    if (claimBox && claimBox.open && (claimId || claimCode)) {
      details.claim_id = claimId; details.claim_code = claimCode;
    }
    busy("pt-register-btn", true);
    API.register(details).then(function (res) {
      ["pt-register-password", "pt-claim-code", "pt-claim-id"].forEach(function (id) { setValue(id, ""); });
      setAccount(res.user);
      setMsg($("pt-account-msg"), "Account created. Your PlastiTrack ID is " + res.user.plastitrack_id +
        (details.claim_id ? " and your earlier records are now in this account." : "."), "success");
    }).catch(accountError).then(function () { busy("pt-register-btn", false); });
  }

  function onSignOut() {
    busy("pt-signout", true);
    API.logout().catch(function () { /* signed out locally either way */ }).then(function () {
      setAccount(null);
      setMsg($("pt-account-msg"), "Signed out.", "success");
      busy("pt-signout", false);
    });
  }

  function onChangePassword(e) {
    if (e) { e.preventDefault(); }
    if ($("pt-password-btn") && $("pt-password-btn").disabled) { return; }
    busy("pt-password-btn", true);
    API.changePassword(value("pt-password-current"), value("pt-password-new")).then(function (res) {
      setValue("pt-password-current", ""); setValue("pt-password-new", "");
      setMsg($("pt-account-msg"), res.message, "success");
    }).catch(accountError).then(function () { busy("pt-password-btn", false); });
  }

  /* ------------------------------------- 4. save & track progress --- */

  function onCalculate() {
    // Runs AFTER the original script.js handler, which has already shown
    // the results. We only take a snapshot of the inputs for saving.
    var raw = readRawInputs();
    state.snapshot = { raw: raw, check: API.validateQuantities(raw), verified: null };
    state.stale = false;
    updateSaveButton();
    verifyWithServer(state.snapshot);
  }

  /* Optional consistency check: POST /api/calculate must agree with the
     numbers the original calculator just displayed. */
  function verifyWithServer(snapshot) {
    if (!state.online || !snapshot.check.ok) { return; }
    API.calculate(snapshot.check.quantities).then(function (result) {
      if (state.snapshot !== snapshot) { return; }
      var shownGrams = ($("sW") || {}).textContent;
      var shownScore = ($("sS") || {}).textContent;
      snapshot.verified = fmt(result.weekly_grams, 0) === String(shownGrams) &&
                          String(result.eco_score) === String(shownScore);
      updateSaveButton();
    }).catch(function () { /* the save itself will report problems */ });
  }

  function updateSaveButton() {
    var button = $("pt-save"), msg = $("pt-save-msg");
    if (!button) { return; }
    var snap = state.snapshot;
    var canSave = false;
    if (state.saving) {
      setMsg(msg, "Saving…");
    } else if (!snap) {
      setMsg(msg, "Calculate your footprint first, then save it here.");
    } else if (state.stale) {
      setMsg(msg, "You changed a value after calculating. Click \"Calculate my footprint\" again before saving.", "error");
    } else if (!snap.check.ok) {
      setMsg(msg, "These values can't be saved:", "error",
        API.describeFieldErrors(snap.check.errors, itemNames()).concat([
          "Saved records must use numbers from 0 to " + API.MAX_WEEKLY_QUANTITY +
          ". (The calculator above treats negative or empty boxes as 0.)"]));
    } else if (!state.online) {
      setMsg(msg, "Start the PlastiTrack server to save your footprint.", "error");
    } else if (!state.userId) {
      setMsg(msg, "Sign in or create an account above to save this footprint.");
    } else {
      canSave = true;
      var check = snap.verified === true ? " Server check: results match."
        : snap.verified === false ? " Warning: the server calculated different numbers. Please recalculate." : "";
      setMsg(msg, "Ready to save this week's footprint to your account (" + state.account.username + ")." + check,
             snap.verified === false ? "error" : null);
    }
    button.disabled = !canSave;
  }

  function onSave() {
    var snap = state.snapshot;
    if (!snap || state.stale || !snap.check.ok || !state.online ||
        !state.userId || state.saving) { return; }
    state.saving = true;
    updateSaveButton();
    var userId = state.userId;
    API.saveFootprint(userId, snap.check.quantities).then(function (res) {
      state.saving = false;
      state.snapshot = null;     // one save per calculation: no duplicates
      updateSaveButton();
      var rec = res.record;
      setMsg($("pt-save-msg"), "Saved for \"" + userId + "\" on " + fmtDate(rec.recorded_at) +
        ": " + fmt(rec.weekly_grams, 0) + " g plastic/week, eco score " + rec.eco_score + ".", "success");
      refreshAll();
    }).catch(function (err) {
      state.saving = false;
      updateSaveButton();
      setMsg($("pt-save-msg"), "Not saved: " + errorText(err), "error", errorLines(err));
    });
  }

  function loadTrend(userId) {
    var box = $("pt-trend");
    if (!box) { return; }
    if (!userId) { clear(box); return; }
    API.getComparison(userId).then(forUser(userId, function (cmp) {
      clear(box);
      if (cmp.trend === "insufficient_data") {
        if (cmp.total_records) {
          append(box, note("Save another week to see whether your plastic use is going up or down."));
        }
        return;
      }
      var cls = cmp.trend === "decreasing" ? "pt-down" : cmp.trend === "increasing" ? "pt-up" : "";
      var heading = el("p", "pt-trend " + cls);
      append(heading, el("b", null, cmp.message));
      append(heading, " Compared with your previous save on " + fmtDate(cmp.previous.recorded_at) + ".");
      var stats = el("div", "stats");
      append(stats,
        stat(signed(cmp.change.weekly_grams, 0, " g"), "change in plastic / week"),
        stat(cmp.change.weekly_percent === null ? "–" : signed(cmp.change.weekly_percent, 1, "%"),
             "change since last save"),
        stat(signed(cmp.change.eco_score, 0), "change in eco score"));
      append(box, heading, stats);
    })).catch(function (err) { showIn(box, note("Trend unavailable: " + errorText(err))); });
  }

  function loadHistory(userId) {
    var box = $("pt-history");
    if (!box) { return; }
    if (!userId) { showIn(box, note("Sign in to see your saved weeks.")); return; }
    showIn(box, note("Loading…"));
    API.getHistory(userId, 20).then(forUser(userId, function (data) {
      if (!data.total_records) {
        showIn(box, note("No saved weeks yet for \"" + userId + "\"."));
        return;
      }
      var rows = data.records.map(function (r) {
        return [fmtDate(r.recorded_at), fmt(r.weekly_grams, 0), fmt(r.annual_kg, 1),
                fmt(r.annual_co2e_kg, 1), String(r.eco_score)];
      });
      showIn(box,
        table(["Saved on", "g / week", "kg / year", "kg CO₂e / year", "Eco score"],
              rows, [false, true, true, true, true]),
        note(data.total_records > data.returned
          ? "Showing your latest " + data.returned + " of " + data.total_records + " saved weeks."
          : data.total_records + " saved week" + (data.total_records === 1 ? "" : "s") + "."));
    })).catch(function (err) { showIn(box, note("History unavailable: " + errorText(err))); });
  }

  userLoaders.push(loadTrend, loadHistory);

  /* ------------------------------------------------ 5. challenges --- */

  var challengeMsg = { text: "", kind: null };

  /* "YYYY-MM-DD" (a server calendar day) -> "Thu, 10 Dec". Built from the
     parts, so the browser's time zone can never shift it by a day. */
  function fmtDay(ymd, today) {
    if (!ymd) { return "–"; }
    var p = String(ymd).split("-");
    var d = new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]));
    if (isNaN(d.getTime())) { return String(ymd); }
    if (today) {
      var t = String(today).split("-");
      var diff = Math.round((d - new Date(Number(t[0]), Number(t[1]) - 1, Number(t[2]))) / 86400000);
      if (diff === 0) { return "Today"; }
      if (diff === 1) { return "Tomorrow"; }
    }
    return d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
  }

  /* One sentence for the current streak state (server-computed). */
  function streakStatusText(st) {
    var n = st.duration_days;
    switch (st.state) {
      case "not_started":
        return "Today's check-in is ready. Mark Day 1 once you have kept the challenge today.";
      case "ready":
        return "Welcome back! Your next daily check-in is ready (Day " + (st.current_streak + 1) + " of " + n + ").";
      case "rest_day":
        // Server text: "You missed a day, but your streak is safe! ..."
        return st.message + " Check in today for Day " + (st.current_streak + 1) + " of " + n + ".";
      case "checked_in_today":
        return "Day " + st.current_streak + " of " + n + " completed today. Come back tomorrow to continue your streak.";
      case "missed":
        // Server text: "Your streak has reset, but your previous progress is saved. Start again today!"
        return st.message;
      case "completed":
        return st.completed_by_daily_streak
          ? "Congratulations! You completed your " + n + "-day challenge!"
          : "Completed with the earlier one-click button (before daily check-ins).";
      default:
        return "";
    }
  }

  /* The attempt's one rest day: still available, or used (and when). */
  function restDayText(st) {
    if (st.state === "completed") {
      return st.rest_day ? "Completed with your rest day used on " + fmtDay(st.rest_day.date) + "." : null;
    }
    if (st.state === "missed") { return null; }          // a fresh attempt starts today
    return st.rest_day_available
      ? "Rest day available: you can miss one day without losing your streak."
      : "Rest day used" + (st.rest_day ? " (" + fmtDay(st.rest_day.date) + ")" : "") +
        ": missing another day will restart the challenge.";
  }

  /* Earlier attempts are never deleted: show the effort they represent. */
  function previousEffortText(st) {
    if (!st.previous_attempts) { return null; }
    return "Previous best: " + st.best_previous_streak + " of " + st.duration_days + " days · " +
           st.total_checkins + " check-in" + (st.total_checkins === 1 ? "" : "s") + " in total.";
  }

  /* Seven-day tracker: day cells (and the rest day), streak count,
     progress bar, next date, rest day and previous effort. */
  function streakTracker(st) {
    var n = st.duration_days, done = st.current_streak;
    var box = el("div", "pt-streak pt-streak-" + st.state);
    var top = el("div", "pt-streak-top");
    var count = el("p", "pt-streak-count");
    append(count, el("b", null, done + "/" + n), " days · current streak");
    var next = el("p", "pt-streak-next");
    if (st.state === "completed") {
      append(next, "All " + n + " days done");
    } else if (st.can_check_in) {
      append(next, "Check-in open: ", el("b", null, "today"));
    } else {
      append(next, "Next check-in: ", el("b", null, fmtDay(st.next_checkin_date, st.today)));
    }
    append(top, count, next);

    var track = el("div", "pt-progress-track");
    track.setAttribute("role", "progressbar");
    track.setAttribute("aria-valuemin", "0");
    track.setAttribute("aria-valuemax", String(n));
    track.setAttribute("aria-valuenow", String(done));
    track.setAttribute("aria-label", "Daily streak: " + done + " of " + n + " days");
    var fill = el("div", "pt-progress-fill");
    fill.style.width = (n ? Math.round(done / n * 100) : 0) + "%";
    append(track, fill);

    var rest = st.rest_day;
    var list = el("ol", "pt-streak-days" + (rest ? " pt-streak-days-rest" : ""));
    list.setAttribute("aria-label", "Daily check-ins");
    (st.days || []).forEach(function (d) {
      var isNext = !d.done && st.can_check_in && d.day === done + 1;
      var li = el("li", "pt-day" + (d.done ? " pt-day-done" : isNext ? " pt-day-next" : ""));
      var mark = el("span", "pt-day-mark", d.done ? "✓" : String(d.day));
      mark.setAttribute("aria-hidden", "true");
      append(li, mark, el("span", "pt-day-label", "Day " + d.day),
             el("span", "pt-sr", d.done ? " – checked in" : isNext ? " – ready today" : " – pending"));
      append(list, li);
      if (rest && rest.after_day === d.day) {
        // The missed day that the rest day covered, in its place.
        var r = el("li", "pt-day pt-day-rest");
        r.title = "Rest day: " + fmtDay(rest.date);
        var rm = el("span", "pt-day-mark", "☾");
        rm.setAttribute("aria-hidden", "true");
        append(r, rm, el("span", "pt-day-label", "Rest"),
               el("span", "pt-sr", " – rest day, missed but your streak was kept"));
        append(list, r);
      }
    });

    var restText = restDayText(st), effort = previousEffortText(st);
    return append(box, top, track, list, el("p", "pt-streak-status", streakStatusText(st)),
                  restText ? el("p", "pt-streak-rest" + (st.rest_day_available ? "" : " pt-streak-rest-used"), restText) : null,
                  effort ? el("p", "pt-streak-history", effort) : null);
  }

  function challengeCard(c, userId) {
    var card = el("div", "alt pt-challenge" + (userId && c.status ? " pt-challenge-" + c.status : ""));
    var head = el("div", "pt-challenge-head");
    var stateLabel = { not_joined: "Not joined", joined: "In progress", completed: "Completed" };
    append(head, el("b", null, c.title));
    if (userId && c.status) {
      append(head, el("span", "pt-state pt-state-" + c.status, stateLabel[c.status] || c.status));
    }
    append(card, head, el("div", null, c.description));
    var itemName = itemNames()[c.related_item];
    append(card, el("small", null,
      (itemName ? "Replaces: " + itemName + " · " : "") + c.duration_days + " days · one check-in per day"));

    if (userId && c.streak) { append(card, streakTracker(c.streak)); }

    if (userId) {
      var actions = el("div", "pt-actions");
      if (c.status === "not_joined") {
        actions.appendChild(challengeButton("Join challenge", userId, c, "join"));
      } else if (c.status === "joined" && c.streak && c.streak.can_check_in) {
        actions.appendChild(challengeButton(
          // current_streak is 0 for a new or reset attempt, and kept after a rest day.
          "Check in for today (Day " + (c.streak.current_streak + 1) + ")",
          userId, c, "checkin"));
      } else if (c.status === "joined") {
        append(actions, el("small", null, "Today's check-in is done (self-reported)."));
      } else if (c.status === "completed") {
        append(actions, el("small", null, "Completed on " + fmtDate(c.completed_at) + " (self-reported)."));
      }
      append(card, actions);
    }
    return card;
  }

  function challengeButton(label, userId, c, action) {
    var button = el("button", "pt-btn", label);
    button.type = "button";
    button.addEventListener("click", function () {
      if (button.disabled) { return; }
      button.disabled = true;           // no double submits; server also rejects
      var call = action === "join" ? API.joinChallenge : API.checkInChallenge;
      call(userId, c.id).then(function (data) {
        challengeMsg = action === "join"
          ? { text: "Joined \"" + c.title + "\". Your " + c.duration_days + "-day journey starts with today's check-in.", kind: "success" }
          : { text: data.message + " (Self-reported: earns badges, does not change your measured footprint.)", kind: "success" };
        refreshUser();
      }).catch(function (err) {
        challengeMsg = { text: errorText(err), kind: "error" };
        refreshUser();
      });
    });
    return button;
  }

  /* In-app reminder in the ID bar (shown on every page except Home) when a
     joined challenge has today's check-in open. No background or push
     notifications: it only appears while PlastiTrack is open. */
  function updateCheckinReminder(userId, challenges) {
    var box = $("pt-checkin-reminder");
    if (!box) { return; }
    var open = userId ? challenges.filter(function (c) {
      return c.status === "joined" && c.streak && c.streak.can_check_in;
    }) : [];
    clear(box);
    if (!open.length) { box.hidden = true; return; }
    var welcome = open.some(function (c) { return c.streak.state === "ready"; });
    // Streaks kept by the rest day are named on their own, so the "safe"
    // message never covers a challenge whose streak was reset.
    var safe = open.filter(function (c) { return c.streak.state === "rest_day"; });
    var others = open.filter(function (c) { return c.streak.state !== "rest_day"; });
    var titles = function (list) { return list.map(function (c) { return c.title; }).join("; "); };
    var link = el("a", null, "Go to Eco Challenges");
    link.href = "#challenges";
    if (safe.length) {
      append(box, el("b", null, "Your streak is safe: you used your rest day."),
             " Check in today to keep it going: " + titles(safe) + ". " +
             (others.length ? "Also open today: " + titles(others) + ". " : ""), link);
    } else {
      append(box,
        el("b", null, welcome ? "Welcome back! Your next daily check-in is ready." : "Today's check-in is waiting."),
        " " + titles(open) + ". ", link);
    }
    box.hidden = false;
  }

  /* Progress summary from the real challenge statuses (no extra request). */
  function challengeProgress(challenges) {
    var total = challenges.length;
    var done = challenges.filter(function (c) { return c.status === "completed"; }).length;
    var active = challenges.filter(function (c) { return c.status === "joined"; }).length;
    var wrap = el("div", "pt-progress");
    var text = el("p", "pt-progress-text");
    append(text, el("b", null, done + " of " + total),
           " challenges completed" + (active ? " · " + active + " in progress" : "") + " (self-reported)");
    var track = el("div", "pt-progress-track");
    track.setAttribute("role", "progressbar");
    track.setAttribute("aria-valuemin", "0");
    track.setAttribute("aria-valuemax", String(total));
    track.setAttribute("aria-valuenow", String(done));
    track.setAttribute("aria-label", "Challenges completed");
    var fill = el("div", "pt-progress-fill");
    fill.style.width = (total ? Math.round(done / total * 100) : 0) + "%";
    append(track, fill);
    return append(wrap, text, track);
  }

  function loadChallenges(userId) {
    var box = $("pt-challenge-list");
    if (!box) { return; }
    API.getChallenges(userId || undefined).then(function (data) {
      if (state.userId !== userId) { return; }
      clear(box);
      if (challengeMsg.text) {
        var msg = el("p");
        setMsg(msg, challengeMsg.text, challengeMsg.kind);
        append(box, msg);
        challengeMsg = { text: "", kind: null };
      }
      updateCheckinReminder(userId, data.challenges);
      if (!userId) { append(box, note("Sign in above to join challenges.")); }
      else { append(box, challengeProgress(data.challenges)); }
      data.challenges.forEach(function (c) { append(box, challengeCard(c, userId)); });
    }).catch(function (err) { showIn(box, note("Challenges unavailable: " + errorText(err))); });
  }

  function loadBadges(userId) {
    var box = $("pt-badges");
    if (!box) { return; }
    if (!userId) { showIn(box, note("Sign in to see your badges.")); return; }
    API.getProgress(userId).then(forUser(userId, function (data) {
      if (!data.badges.length) {
        showIn(box, note("No badges yet. Finish a 7-day challenge, or save three weeks, to earn one."));
        return;
      }
      var chips = el("div", "pt-chips");
      data.badges.forEach(function (b) {
        var chip = el("div", "pt-chip pt-chip-" + (b.basis === "measured" ? "measured" : "self"));
        append(chip, el("b", null, b.name), el("span", null, b.description),
               el("small", null, " " + (b.basis === "measured" ? "Measured" : "Self-reported") +
                 " · earned " + fmtDate(b.earned_at)));
        append(chips, chip);
      });
      showIn(box, chips, note("\"Self-reported\" badges come from challenges you completed with 7 daily check-ins. " +
        "\"Measured\" badges come from your saved footprints."));
    })).catch(function (err) { showIn(box, note("Badges unavailable: " + errorText(err))); });
  }

  userLoaders.push(loadChallenges, loadBadges);

  /* ------------------------------------------------- 6. passport --- */

  var passportListeners = [];   // other sections that use the passport

  function loadPassport(userId) {
    var box = $("pt-passport");
    if (!box) { return; }
    if (!userId) {
      showIn(box, note("Sign in to see your passport."));
      passportListeners.forEach(function (fn) { fn(null, userId); });
      return;
    }
    API.getPassport(userId).then(forUser(userId, function (p) {
      passportListeners.forEach(function (fn) { fn(p, userId); });
      // A new account exists but has no records yet: same friendly message.
      var empty = p && p.measured_footprint.total_records === 0 &&
        !p.self_reported_actions.completed_challenges && !p.self_reported_actions.challenges_in_progress;
      if (!p || empty) {
        showIn(box, note("No passport yet for \"" + userId + "\". Save a footprint or join a challenge to start one."));
        return;
      }
      var m = p.measured_footprint, s = p.self_reported_actions;
      var change = m.change_since_baseline;
      var stats = el("div", "stats");
      append(stats,
        stat(String(m.total_records), "saved footprints"),
        stat(m.latest_eco_score === null ? "–" : String(m.latest_eco_score), "latest eco score"),
        stat(String(s.completed_challenges), "challenges completed"),
        stat(change.trend === "insufficient_data" ? "–" : signed(change.weekly_grams, 0, " g"),
             "change / week since first save"));

      var measured = el("div", "alt");
      append(measured, el("b", null, "Measured footprint"));
      var est = m.estimated_cumulative_reduction;
      if (est.sufficient_data) {
        var kg = Number(est.estimated_kg);
        append(measured, el("div", null, kg >= 0
          ? "Estimated plastic avoided since your first save: " + fmt(kg, 2) + " kg (about " +
            fmt(est.estimated_co2e_kg, 2) + " kg CO₂e) over " + fmt(est.weeks_covered, 1) + " weeks."
          : "Estimated extra plastic used compared with your first save: " + fmt(-kg, 2) +
            " kg over " + fmt(est.weeks_covered, 1) + " weeks."));
        if (est.note) { append(measured, el("small", null, est.note)); }
      } else {
        append(measured, el("div", null, "Not enough data for a reduction estimate yet: " +
          (est.reason || "save at least two footprints.")));
      }
      if (change.trend !== "insufficient_data") {
        append(measured, el("small", null, "If your latest weekly use continued for a year, you would use " +
          fmt(Math.abs(change.annualised_reduction_kg_if_sustained), 2) + " kg " +
          (change.annualised_reduction_kg_if_sustained >= 0 ? "less" : "more") +
          " plastic than at your first save (a yearly rate, not added to the estimate above)."));
      }

      var reported = el("div", "alt");
      append(reported, el("b", null, "Self-reported actions"),
        el("div", null, s.completed_challenges
          ? "Completed: " + s.completed.map(function (c) { return c.title; }).join("; ") + "."
          : "No challenges completed yet."),
        el("small", null, s.note));

      var teamLine = note(p.team
        ? "Team: " + p.team.team_name + (p.team.team_is_sample ? " (sample)" : "")
        : "Team: not in a campus team yet.");

      showIn(box, stats, measured, reported, teamLine,
        note("How the estimate works: " + est.method),
        note("CO₂e uses an approximate project assumption (3.0 kg CO₂e per kg of plastic), not a scientific constant."));
    })).catch(function (err) { showIn(box, note("Passport unavailable: " + errorText(err))); });
  }

  userLoaders.push(loadPassport);

  /* ------------------------------------------ 7. campus challenge --- */

  state.team = null;
  var SAMPLE_TEAM_PREFIX = "[sample]";

  /* Join codes are shown as XXXX-XXXX; the server ignores the dash. */
  function fmtCode(code) {
    return code && code.length === 8 ? code.slice(0, 4) + "-" + code.slice(4) : (code || "");
  }

  /* Ask before anything that cannot be undone (window.confirm/prompt). */
  function ask(question) {
    return typeof window.confirm === "function" ? window.confirm(question) : true;
  }

  function renderTeam(team, userId) {
    var box = $("pt-team-status");
    if (!box) { return; }
    state.team = team || null;
    var isLeader = !!(team && team.role === "leader");
    show($("pt-team-forms"), !!userId && !team);
    show($("pt-team-leader"), isLeader);
    show($("pt-team-member"), !!team && !isLeader);
    if (!userId) {
      showIn(box, note("Sign in above to create or join a team."));
      return;
    }
    if (!team) {
      showIn(box, note("You're not in a team yet. Join with the code your team leader gives you, " +
                       "or create a team and share its code. Each student can be in one team."));
      return;
    }
    var p = el("p", "note");
    append(p, "Your team: ", el("b", null, team.team_name),
           team.team_is_sample ? sampleTag() : null,
           " · " + team.member_count + " member" + (team.member_count === 1 ? "" : "s") +
           " · " + (isLeader ? "you lead this team" :
                    team.leader_username ? "leader: " + team.leader_username :
                    "no leader yet (ask your project coordinator)") +
           " · joined " + fmtDate(team.joined_at) + ".");
    var nodes = [p];
    if (isLeader && team.join_code) {
      var code = el("p", "note");
      append(code, "Join code: ", el("span", "pt-code", fmtCode(team.join_code)),
             " Share it only with classmates who should join.");
      nodes.push(code);
    }
    showIn.apply(null, [box].concat(nodes));
  }

  /* A withheld team figure (fewer than 3 contributing members) is null. */
  function shownOr(value, text) { return value === null || value === undefined ? "–" : text; }

  function renderTeamStats(data) {
    var box = $("pt-team-stats");
    if (!box) { return; }
    var t = data.team, r = data.ranking, you = data.you, min = data.min_group_size;
    var pct = Number(t.average_reduction_percent);
    var stats = el("div", "stats");
    append(stats,
      stat(r.ranked ? "#" + r.rank + " of " + r.ranked_teams : "Not ranked", "leaderboard position"),
      stat(t.members_with_comparable_data + " of " + t.member_count, "members with 2+ saved weeks"),
      stat(shownOr(t.average_reduction_percent, fmt(Math.abs(pct), 1) + "% " + (pct >= 0 ? "less" : "more")),
           "avg. change in plastic"),
      stat(shownOr(t.total_measured_weekly_reduction_grams,
                   fmt(t.total_measured_weekly_reduction_grams, 0) + " g"), "measured reduction / week"),
      stat(shownOr(t.average_latest_weekly_grams, fmt(t.average_latest_weekly_grams, 0) + " g"),
           "avg. latest weekly plastic"),
      stat(shownOr(t.self_reported_challenges_completed, String(t.self_reported_challenges_completed)),
           "challenges completed (self-reported)"));
    var nodes = [stats];
    if (!r.ranked) { nodes.push(note("Not ranked yet: " + r.reason)); }
    if (t.withheld.length) {
      nodes.push(note("“–” means hidden for now: figures appear once at least " + min +
                      " members contribute, so nobody's own results can be worked out."));
    }
    nodes.push(note(you.counted_in_ranking
      ? (r.ranked ? "Your saved weeks count towards your team's ranking."
                  : "Your saved weeks will count towards your team's ranking once it is ranked.")
      : you.saved_weeks === 1
        ? "Save one more week in the Calculator to count towards your team's ranking."
        : you.saved_weeks
          ? "Your saved weeks count towards your team's averages."
          : "Save your footprint in the Calculator to count towards your team."));
    showIn.apply(null, [box].concat(nodes));
  }

  function loadTeamStats(userId, team) {
    show($("pt-team-stats-box"), !!team);
    if (!team || !$("pt-team-stats")) { return; }
    API.myTeamStats().then(forUser(userId, renderTeamStats)).catch(forUser(userId, function (err) {
      showIn($("pt-team-stats"), note("Team statistics unavailable: " + errorText(err)));
    }));
  }

  function loadMyTeam(userId) {
    if (!$("pt-team-status")) { return; }
    if (!userId) { renderTeam(null, ""); loadTeamStats("", null); return; }
    API.myTeam().then(forUser(userId, function (data) {
      renderTeam(data.team, userId);
      loadTeamStats(userId, data.team);
    })).catch(forUser(userId, function (err) {
      show($("pt-team-stats-box"), false);
      showIn($("pt-team-status"), note("Team unavailable: " + errorText(err)));
    }));
  }
  userLoaders.push(loadMyTeam);

  /* Run a team action: disable its button, show the outcome, reload. */
  function teamAction(button, call, success) {
    var msg = $("pt-team-msg");
    if (!state.online) { setMsg(msg, "Start the PlastiTrack server first.", "error"); return; }
    if (!state.userId) { setMsg(msg, "Sign in above first.", "error"); return; }
    if (button) { button.disabled = true; }
    call().then(function (result) {
      if (button) { button.disabled = false; }
      setMsg(msg, success(result), "success");
      refreshAll();
    }).catch(function (err) {
      if (button) { button.disabled = false; }
      setMsg(msg, errorText(err), "error");
    });
  }

  function onJoinTeam(e) {
    if (e) { e.preventDefault(); }
    var input = $("pt-join-code");
    var code = String(input.value || "").replace(/[\s-]/g, "").toUpperCase();
    if (code.length !== 8) {
      setMsg($("pt-team-msg"), "A join code has 8 letters and digits, e.g. K7MQ-3XRB.", "error"); return;
    }
    teamAction($("pt-team-join"), function () { return API.joinTeam(code); }, function (team) {
      input.value = "";
      return "You joined " + team.team_name + ".";
    });
  }

  function onCreateTeam(e) {
    if (e) { e.preventDefault(); }
    var msg = $("pt-team-msg"), input = $("pt-team-name");
    var name = String(input.value || "").trim();
    if (name.length < 2 || name.length > 60) {
      setMsg(msg, "Team names must be 2-60 characters.", "error"); return;
    }
    if (name.toLowerCase().indexOf(SAMPLE_TEAM_PREFIX) === 0) {
      setMsg(msg, "Names starting with \"[SAMPLE]\" are reserved for demo data.", "error"); return;
    }
    teamAction($("pt-team-create"), function () { return API.createTeam(name); }, function (team) {
      input.value = "";
      return "Team \"" + team.team_name + "\" created and you lead it. Share the join code " +
             fmtCode(team.join_code) + " with classmates who should join.";
    });
  }

  function leaderUsername() {
    var value = String($("pt-leader-username").value || "").trim();
    if (!value) { setMsg($("pt-team-msg"), "Type the member's username first.", "error"); }
    return value;
  }

  function onTransfer() {
    var username = leaderUsername();
    if (!username || !ask("Make \"" + username + "\" the team leader? You will become an ordinary member.")) { return; }
    teamAction($("pt-team-transfer"), function () { return API.transferLeadership(username); }, function () {
      $("pt-leader-username").value = "";
      return username + " now leads the team.";
    });
  }

  function onRemove() {
    var username = leaderUsername();
    if (!username || !ask("Remove \"" + username + "\" from the team? Their own records are not affected. " +
                          "A new join code will be issued.")) { return; }
    teamAction($("pt-team-remove"), function () { return API.removeMember(username); }, function (team) {
      $("pt-leader-username").value = "";
      return username + " was removed. The new join code is " + fmtCode(team.join_code) + ".";
    });
  }

  function onNewCode() {
    if (!ask("Issue a new join code? The current code will stop working.")) { return; }
    teamAction($("pt-team-newcode"), function () { return API.newTeamCode(); }, function (team) {
      return "New join code: " + fmtCode(team.join_code) + ".";
    });
  }

  function onDisband() {
    var team = state.team;
    if (!team) { return; }
    var typed = typeof window.prompt === "function"
      ? window.prompt("This deletes the team \"" + team.team_name + "\" for every member (their own " +
                      "records are kept). Type the team's name to confirm:")
      : null;
    if (typed === null || typed === undefined) { return; }
    teamAction($("pt-team-disband"), function () { return API.disbandTeam(typed); }, function (r) {
      return "Team \"" + r.team_name + "\" was disbanded.";
    });
  }

  function onLeave() {
    var team = state.team;
    if (!team || !ask("Leave " + team.team_name + "? Your own records are kept. " +
                      "You'll need a join code to come back.")) { return; }
    teamAction($("pt-team-leave"), function () { return API.leaveTeam(); }, function (r) {
      return "You left " + r.team_name + ".";
    });
  }

  function sampleBanner() {
    return el("div", "pt-sample-banner",
      "Includes SAMPLE demo data for testing. Rows tagged \"Sample\" are not real student participation.");
  }

  function loadSummary() {
    var box = $("pt-summary");
    if (!box) { return; }
    var include = state.showSample;
    API.getSummary(include).then(function (data) {
      if (state.showSample !== include) { return; }
      var t = data.totals;
      var stats = el("div", "stats");
      append(stats,
        stat(String(t.teams), "teams"),
        stat(String(t.participants), "participants"),
        stat(String(t.participants_with_comparable_data), "with 2+ saved weeks"),
        stat(shownOr(t.footprint_records, String(t.footprint_records)), "saved footprints"),
        stat(shownOr(t.total_measured_weekly_reduction_grams,
                     fmt(t.total_measured_weekly_reduction_grams, 0) + " g"), "measured reduction / week"),
        stat(shownOr(t.self_reported_challenges_completed, String(t.self_reported_challenges_completed)),
             "challenges completed (self-reported)"));
      showIn(box, data.contains_sample_data ? sampleBanner() : null, stats, note(data.privacy_note));
    }).catch(function (err) { showIn(box, note("Summary unavailable: " + errorText(err))); });
  }

  function loadLeaderboard() {
    var box = $("pt-leaderboard");
    if (!box) { return; }
    var include = state.showSample;
    API.getLeaderboard(include).then(function (data) {
      if (state.showSample !== include) { return; }
      clear(box);
      if (data.contains_sample_data) { append(box, sampleBanner()); }
      if (!data.leaderboard.length) {
        append(box, note("No team is ranked yet. A team is ranked once at least " + data.min_group_size +
                         " of its members have saved two weeks."));
      } else {
        var rows = data.leaderboard.map(function (e) {
          var name = el("span");
          append(name, el("b", null, e.team_name), e.is_sample ? sampleTag() : null);
          var pct = Number(e.average_reduction_percent);
          return [String(e.rank), name,
                  fmt(Math.abs(pct), 1) + "% " + (pct >= 0 ? "less" : "more"),
                  e.members_with_comparable_data + " of " + e.member_count];
        });
        append(box, table(["Rank", "Team", "Avg. change in plastic", "Members with 2+ saves"],
                          rows, [true, false, true, true]));
      }
      if (data.unranked.length) {
        var p = el("p", "note");
        append(p, "Not ranked yet (needs " + data.min_group_size + " members with two saved weeks): ");
        data.unranked.forEach(function (t, i) {
          append(p, i ? ", " : "", el("span", null, t.team_name), t.is_sample ? sampleTag() : null,
                 " (" + t.members_with_comparable_data + " so far)");
        });
        append(box, p);
      }
      append(box, note("How ranking works: " + data.method));
    }).catch(function (err) { showIn(box, note("Leaderboard unavailable: " + errorText(err))); });
  }

  globalLoaders.push(loadSummary, loadLeaderboard);

  /* ----------------------------------------------------- start up --- */

  function init() {
    if (!API) { return; }   // api.js failed to load: original page still works

    var go = $("go");
    if (go) { go.addEventListener("click", onCalculate); }

    var inputs = $("inputs");
    if (inputs) {
      inputs.addEventListener("input", function () {
        if (state.snapshot) { state.stale = true; updateSaveButton(); }
      });
    }

    var save = $("pt-save");
    if (save) { save.addEventListener("click", onSave); }

    var on = function (id, type, fn) { var n = $(id); if (n) { n.addEventListener(type, fn); } };
    on("pt-signin-form", "submit", onSignIn);
    on("pt-register-form", "submit", onRegister);
    on("pt-password-form", "submit", onChangePassword);
    on("pt-signout", "click", onSignOut);
    on("pt-tab-signin", "click", function () { selectTab("signin"); });
    on("pt-tab-register", "click", function () { selectTab("register"); });
    selectTab("signin");
    on("pt-join-form", "submit", onJoinTeam);
    on("pt-create-form", "submit", onCreateTeam);
    on("pt-team-transfer", "click", onTransfer);
    on("pt-team-remove", "click", onRemove);
    on("pt-team-newcode", "click", onNewCode);
    on("pt-team-disband", "click", onDisband);
    on("pt-team-leave", "click", onLeave);
    var showSample = $("pt-show-sample");
    if (showSample) {
      showSample.checked = false;          // sample data hidden by default
      showSample.addEventListener("change", function () {
        state.showSample = !!showSample.checked;
        loadSummary();
        loadLeaderboard();
      });
    }

    forgetOldStoredId();
    reportHelp = $("pt-report-msg") ? $("pt-report-msg").textContent : null;
    // The server said "not signed in" for personal data: the session ended.
    API.onUnauthorized = function () {
      if (!state.account) { return; }
      setAccount(null);
      setMsg($("pt-account-msg"), "Your session has ended. Please sign in again.", "error");
    };
    // Someone signed in as another student in a different tab or window.
    // The server refused the request (nothing was read or changed); show
    // the account the browser is really signed in as now.
    var switching = false;
    API.onAccountChanged = function () {
      if (switching) { return; }
      switching = true;
      var before = state.account;
      API.me().then(function (who) {
        var user = who && who.authenticated ? who.user : null;
        setAccount(user);
        setMsg($("pt-account-msg"), (user
          ? "You signed in as " + user.username + " in another tab or window, so this page now shows that account."
          : "You signed out in another tab or window.") +
          (before ? " Nothing was changed for " + before.username + "." : ""), "error");
      }, function () {
        setAccount(null);
      }).then(function () { switching = false; });
    };
    show($("pt-account-in"), false);
    updateSaveButton();
    checkServer();
  }

  // Read (never changed) by report.js for the signed-in student and the
  // connection status, and used by the automated tests.
  window.PlastiIntegration = { state: state, refreshAll: refreshAll };

  init();
})();
