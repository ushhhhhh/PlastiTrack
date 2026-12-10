/*
 * PlastiTrack Sustainability Report (printable A4 / "Save as PDF").
 *
 * - Built ONLY from real API responses for the current PlastiTrack ID;
 *   when something is missing the report says so instead of inventing it.
 * - Measured results, self-reported actions and potential savings are
 *   labelled separately.
 * - Sample/demo data is never used as personal results: the leaderboard is
 *   always requested with include_sample=false, and sample users/teams are
 *   refused or left out.
 * - Printing uses the browser's own print window. Only the "Download
 *   Sustainability Report" button switches printing to report-only mode;
 *   normal Ctrl+P printing is unchanged (see report.css).
 * - All text is inserted with textContent / createElement (never innerHTML).
 * - Recommendations are rule-based (PlastiTrack item dataset), not AI.
 */
(function () {
  "use strict";

  var API = window.PlastiAPI;
  var SVG_NS = "http://www.w3.org/2000/svg";
  var PRINT_CLASS = "pt-print-report";
  var HISTORY_LIMIT = 12;

  var GENERAL_HABITS = [
    "Keep a small reuse kit in your bag: a bottle, a cloth bag, a spoon and a small container.",
    "Say \"no straw, no cutlery, no bag\" when you order, before your food is packed.",
    "Refill instead of re-buying: use water stations, refill packs and bulk shops.",
    "Choose loose fruit and snacks, or one larger pack instead of many small sachets.",
    "Save your footprint every week. Measured progress is what really counts."
  ];

  /* ------------------------------------------------------ helpers --- */

  function $(id) { return document.getElementById(id); }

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
      parent.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
    }
    return parent;
  }

  function svg(tag, attrs, text) {
    var node = document.createElementNS(SVG_NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, String(attrs[k])); });
    if (text !== undefined) { node.textContent = String(text); }
    return node;
  }

  function fmt(value, digits) {
    var n = Number(value);
    return isFinite(n) ? n.toFixed(digits === undefined ? 1 : digits) : "–";
  }

  function grams(value) {
    var n = Number(value);
    return fmt(n, Math.round(n) === n ? 0 : 1);
  }

  function signed(value, digits, unit) {
    var n = Number(value);
    if (!isFinite(n)) { return "–"; }
    return (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(n).toFixed(digits) + (unit || "");
  }

  function fmtDate(iso, withTime) {
    if (!iso) { return "–"; }
    var d = new Date(iso);
    if (isNaN(d.getTime())) { return String(iso); }
    var opts = { day: "numeric", month: "long", year: "numeric" };
    if (withTime) { opts.hour = "2-digit"; opts.minute = "2-digit"; }
    return d.toLocaleString(undefined, opts);
  }

  function isoDay(d) {
    function pad(n) { return (n < 10 ? "0" : "") + n; }
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
  }

  function tag(kind, text) { return el("span", "ptr-tag ptr-tag-" + kind, text); }

  function section(title, tagNode, extraClass) {
    var s = el("section", "ptr-section" + (extraClass ? " " + extraClass : ""));
    var head = el("div", "ptr-head");
    append(head, el("h2", null, title), tagNode);
    append(s, head);
    return s;
  }

  function callout(text, kind) {
    return el("div", "ptr-callout" + (kind ? " ptr-callout-" + kind : ""), text);
  }

  function kpi(value, label, extraClass) {
    var box = el("div", "ptr-kpi" + (extraClass ? " " + extraClass : ""));
    append(box, el("b", null, value), el("span", null, label));
    return box;
  }

  function settle(promise) {
    return promise.then(function (value) { return { ok: true, value: value }; },
                        function (error) { return { ok: false, error: error }; });
  }

  function ReportError(message) { this.message = message; }

  function state() {
    return (window.PlastiIntegration && window.PlastiIntegration.state) || {};
  }

  function setMsg(text, kind) {
    var msg = $("pt-report-msg");
    if (!msg) { return; }
    msg.className = "pt-msg" + (kind ? " pt-" + kind : "");
    msg.textContent = text;
  }

  /* ---------------------------------------------------- data load --- */

  function loadData(userId) {
    return Promise.all([API.getHistory(userId, HISTORY_LIMIT), API.getPassport(userId)])
      .then(function (required) {
        var history = required[0], passport = required[1];
        if (!history || !history.total_records || !history.records.length) {
          throw new ReportError("There are no saved footprints for \"" + userId + "\" yet. " +
            "In the Footprint Calculator, calculate your footprint and click \"Save this week's footprint\". " +
            "The report is built from saved records only.");
        }
        if (!passport) {
          throw new ReportError("Your passport could not be loaded. Please try again.");
        }
        if (history.is_sample || (passport.user && passport.user.is_sample)) {
          throw new ReportError("Reports are not available for sample (demo) users.");
        }
        var latest = history.records[0];
        var quantities = {};
        latest.categories.forEach(function (c) { quantities[c.item_id] = c.weekly_quantity; });
        return Promise.all([
          settle(API.getComparison(userId)),
          settle(API.calculate(quantities)),
          settle(API.getLeaderboard(false))    // real participants only, always
        ]).then(function (optional) {
          return {
            userId: userId, generatedAt: new Date(),
            history: history, passport: passport, latest: latest,
            comparison: optional[0], calc: optional[1], leaderboard: optional[2]
          };
        });
      });
  }

  /* --------------------------------------------------- the report --- */

  function buildHeader(d) {
    // A plain div (not <header>): style.css styles "header p" with theme
    // colours, which must not leak into the printed report.
    var header = el("div", "ptr-header");
    var left = el("div");
    var brand = el("div", "ptr-brand");
    append(brand, "Plasti", el("span", null, "Track"));
    append(left, el("span", "ptr-eyebrow", "Sustainability Report"), brand,
           el("p", "ptr-title", "Single-use plastic footprint"));
    var baseline = d.passport.measured_footprint.baseline;
    var first = baseline ? baseline.recorded_at
      : d.history.records[d.history.records.length - 1].recorded_at;
    var meta = el("dl", "ptr-meta");
    [["Generated", fmtDate(d.generatedAt.toISOString(), true)],
     ["PlastiTrack ID", d.userId],
     ["Saved records", String(d.history.total_records)],
     ["Data period", fmtDate(first) + " – " + fmtDate(d.latest.recorded_at)]
    ].forEach(function (row) { append(meta, el("dt", null, row[0]), el("dd", null, row[1])); });
    append(header, left, meta);
    return header;
  }

  function ecoRing(score) {
    var r = 16, c = 2 * Math.PI * r, s = Math.max(0, Math.min(100, Number(score) || 0));
    var ring = svg("svg", { "class": "ptr-ring", viewBox: "0 0 40 40", role: "img",
                            "aria-label": "Eco score " + score + " out of 100" });
    append(ring,
      svg("circle", { cx: 20, cy: 20, r: r, fill: "none", stroke: "#eef5f0", "stroke-width": 5 }),
      svg("circle", { cx: 20, cy: 20, r: r, fill: "none", stroke: "#2a8f60", "stroke-width": 5,
                      "stroke-linecap": "round", "stroke-dasharray": (c * s / 100).toFixed(2) + " " + c.toFixed(2),
                      transform: "rotate(-90 20 20)" }),
      svg("text", { x: 20, y: 24, "text-anchor": "middle", "font-size": 11, "font-weight": 800,
                    fill: "#173125" }, String(score)));
    return ring;
  }

  function buildFootprint(d) {
    var r = d.latest;
    var s = section("1. Plastic footprint", tag("measured", "Measured · latest save"));
    append(s, el("p", "ptr-muted", "From your latest saved footprint (" + fmtDate(r.recorded_at, true) +
      "), based on the weekly quantities you entered."));
    var kpis = el("div", "ptr-kpis");
    var scoreBox = el("div", "ptr-kpi");
    append(scoreBox, ecoRing(r.eco_score), el("span", null, "Eco score (0–100)"));
    append(kpis,
      kpi(grams(r.weekly_grams) + " g", "plastic per week"),
      kpi(fmt(r.annual_kg, 1) + " kg", "plastic per year"),
      kpi(fmt(r.annual_co2e_kg, 1) + " kg", "CO₂e per year (estimate)"),
      scoreBox);
    append(s, kpis);

    var total = r.categories.reduce(function (a, c) { return a + c.weekly_grams; }, 0);
    var max = Math.max.apply(null, r.categories.map(function (c) { return c.weekly_grams; })) || 1;
    var table = el("table", "ptr-table");
    var head = el("tr");
    ["Item", "Per week", "Plastic / week", "Share", ""].forEach(function (h, i) {
      append(head, el("th", i === 1 || i === 2 || i === 3 ? "ptr-num" : null, h));
    });
    var thead = el("thead"); append(thead, head);
    var tbody = el("tbody");
    r.categories.forEach(function (c) {
      var tr = el("tr");
      var track = el("div", "ptr-track"), fill = el("div", "ptr-fill");
      fill.style.width = (c.weekly_grams / max * 100).toFixed(1) + "%";
      append(track, fill);
      var barCell = el("td", "ptr-barcell"); append(barCell, track);
      append(tr, el("td", null, c.name), el("td", "ptr-num", String(c.weekly_quantity)),
             el("td", "ptr-num", grams(c.weekly_grams) + " g"),
             el("td", "ptr-num", total > 0 ? fmt(c.weekly_grams / total * 100, 1) + "%" : "–"),
             barCell);
      append(tbody, tr);
    });
    append(table, thead, tbody);
    append(s, el("h3", null, "Breakdown by item"), table);
    return s;
  }

  function historyChart(records, totalRecords) {
    var rows = records.slice().reverse();          // oldest -> newest
    var W = 520, H = 100, top = 14, bottom = 20, left = 6, right = 6;
    var max = Math.max.apply(null, rows.map(function (r) { return r.weekly_grams; })) || 1;
    var slot = (W - left - right) / rows.length;
    var barW = Math.min(36, slot * 0.6);
    var chart = svg("svg", { "class": "ptr-chart", viewBox: "0 0 " + W + " " + H, role: "img",
                             "aria-label": "Weekly plastic in your last " + rows.length + " saves" });
    append(chart, svg("line", { x1: left, y1: H - bottom, x2: W - right, y2: H - bottom,
                                stroke: "#d8e9dd", "stroke-width": 1 }));
    rows.forEach(function (r, i) {
      var h = (H - top - bottom) * (r.weekly_grams / max);
      var x = left + slot * i + (slot - barW) / 2;
      var y = H - bottom - h;
      var last = i === rows.length - 1;
      append(chart,
        svg("rect", { x: x.toFixed(1), y: y.toFixed(1), width: barW.toFixed(1), height: Math.max(h, 0.5).toFixed(1),
                      rx: 3, fill: last ? "#2a8f60" : "#9fd4b9" }),
        svg("text", { x: (x + barW / 2).toFixed(1), y: (y - 4).toFixed(1), "text-anchor": "middle",
                      "font-size": 9, fill: "#173125" }, grams(r.weekly_grams)),
        svg("text", { x: (x + barW / 2).toFixed(1), y: H - 8, "text-anchor": "middle", "font-size": 8,
                      fill: "#587465" }, new Date(r.recorded_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })));
    });
    var caption = el("p", "ptr-small", "Weekly plastic (grams) in your " +
      (totalRecords > rows.length ? "latest " + rows.length + " of " + totalRecords : rows.length) +
      " saved footprints, oldest to newest. The latest save is shown in dark green.");
    var wrap = el("div");
    append(wrap, chart, caption);
    return wrap;
  }

  function buildProgress(d) {
    var s = section("2. Progress and history", tag("measured", "Measured"));
    var cmp = d.comparison;
    if (!cmp.ok) {
      append(s, callout("The comparison was unavailable when this report was generated (" +
        cmp.error.message + "). No comparison figures are shown.", "warn"));
    } else if (cmp.value.trend === "insufficient_data") {
      append(s, callout("Not enough history yet: you have " + d.history.total_records +
        " saved footprint" + (d.history.total_records === 1 ? "" : "s") +
        ". Save at least one more week to see whether your plastic use is going up or down. " +
        "No comparison figures are shown until then."));
    } else {
      var c = cmp.value, ch = c.change;
      var direction = c.trend === "decreasing" ? "went down" : c.trend === "increasing" ? "went up" : "did not change";
      var pct = ch.weekly_percent === null ? "" : " (" + signed(ch.weekly_percent, 1, "%") + ")";
      append(s, el("p", null, "Compared with your previous save on " + fmtDate(c.previous.recorded_at) +
        ", your weekly plastic use " + direction +
        (c.trend === "unchanged" ? "." : " by " + grams(Math.abs(ch.weekly_grams)) + " g" + pct + ".")));
      var up = c.trend === "increasing" ? "ptr-up" : null;
      var kpis = el("div", "ptr-kpis");
      append(kpis,
        kpi(signed(ch.weekly_grams, 0, " g"), "change in plastic / week", up),
        kpi(ch.weekly_percent === null ? "–" : signed(ch.weekly_percent, 1, "%"),
            c.trend === "increasing" ? "increase since previous save"
              : c.trend === "decreasing" ? "improvement since previous save" : "change since previous save", up),
        kpi(signed(ch.eco_score, 0), "change in eco score", up),
        kpi(signed(ch.annual_co2e_kg, 1, " kg"), "change in CO₂e / year (estimate)", up));
      append(s, kpis);
    }
    if (d.history.records.length >= 2) {
      append(s, el("h3", null, "Your saved weeks"), historyChart(d.history.records, d.history.total_records));
    }
    return s;
  }

  function badgeChip(b) {
    var chip = el("div", "ptr-badge");
    append(chip, el("b", null, b.name), el("span", null, b.description),
           el("div", "ptr-small", (b.basis === "measured" ? "Measured" : "Self-reported") +
              " · earned " + fmtDate(b.earned_at)));
    return chip;
  }

  function buildPassport(d) {
    var p = d.passport, m = p.measured_footprint, sr = p.self_reported_actions;
    var s = section("3. Sustainability passport", tag("real", "Personal record"));
    var cols = el("div", "ptr-cols");

    var measured = el("div", "ptr-box ptr-box-measured");
    var mhead = el("div", "ptr-head");
    append(mhead, el("h3", null, "Measured results"), tag("measured", "Measured"));
    append(measured, mhead);
    var change = m.change_since_baseline;
    if (change.trend === "insufficient_data") {
      append(measured, el("p", null, "Change since your first save: not enough data yet (at least two saved footprints are needed)."));
    } else {
      append(measured, el("p", null, "Change since your first save (" + fmtDate(m.baseline.recorded_at) + "): " +
        signed(change.weekly_grams, 0, " g") + " per week" +
        (change.weekly_percent === null ? "" : " (" + signed(change.weekly_percent, 1, "%") + ")") + "."));
    }
    var est = m.estimated_cumulative_reduction;
    if (est.sufficient_data) {
      var kg = Number(est.estimated_kg);
      append(measured, el("p", null, kg >= 0
        ? "Estimated plastic avoided since your first save: " + fmt(kg, 2) + " kg (about " +
          fmt(est.estimated_co2e_kg, 2) + " kg CO₂e, estimate) over " + fmt(est.weeks_covered, 1) + " weeks."
        : "Estimated extra plastic used compared with your first save: " + fmt(-kg, 2) + " kg over " +
          fmt(est.weeks_covered, 1) + " weeks."));
      if (est.note) { append(measured, el("p", "ptr-small", est.note)); }
    } else {
      append(measured, el("p", null, "Cumulative reduction: not enough data yet. " + (est.reason || "")));
    }
    if (change.trend !== "insufficient_data") {
      var rate = Number(change.annualised_reduction_kg_if_sustained);
      append(measured, el("p", "ptr-small", "Yearly rate if your latest weekly use continued: " + fmt(Math.abs(rate), 2) +
        " kg " + (rate >= 0 ? "less" : "more") + " plastic than at your first save. This is a rate, not added to the estimate above."));
    }
    var measuredBadges = p.badges.filter(function (b) { return b.basis === "measured"; });
    if (measuredBadges.length) {
      var mb = el("div", "ptr-badges");
      measuredBadges.forEach(function (b) { append(mb, badgeChip(b)); });
      append(measured, el("h3", null, "Measured badges"), mb);
    }

    var self = el("div", "ptr-box ptr-box-self");
    var shead = el("div", "ptr-head");
    append(shead, el("h3", null, "Self-reported achievements"), tag("self", "Self-reported"));
    append(self, shead);
    if (sr.completed_challenges) {
      append(self, el("p", null, "Completed challenges: " + sr.completed_challenges));
      var ul = el("ul", "ptr-list");
      sr.completed.forEach(function (c) {
        append(ul, el("li", null, c.title + " (" + fmtDate(c.completed_at) + ")"));
      });
      append(self, ul);
    } else {
      append(self, el("p", null, "No challenges completed yet."));
    }
    var selfBadges = p.badges.filter(function (b) { return b.basis !== "measured"; });
    if (selfBadges.length) {
      var sb = el("div", "ptr-badges");
      selfBadges.forEach(function (b) { append(sb, badgeChip(b)); });
      append(self, el("h3", null, "Self-reported badges"), sb);
    }
    append(self, el("p", "ptr-small", "Self-reported actions are not verified and are never counted as measured plastic savings."));

    append(cols, measured, self);
    append(s, cols);
    if (!p.badges.length) { append(s, el("p", "ptr-small", "No badges earned yet.")); }
    return s;
  }

  function buildRecommendations(d) {
    var s = section("4. Recommendations", tag("potential", "Potential savings"), "ptr-flow");
    // Heading, intro, top tip and table stay together on one page.
    var core = el("div", "ptr-keep");
    core.appendChild(s.firstChild);
    append(s, core);
    append(core, el("p", "ptr-muted", "Rule-based recommendations from PlastiTrack's item dataset, " +
      "calculated from your latest saved footprint. They show what you could save, not what you have saved."));
    var calc = d.calc;
    if (!calc.ok) {
      append(core, callout("Recommendations were unavailable when this report was generated (" +
        calc.error.message + ").", "warn"));
    } else {
      var ps = calc.value.potential_savings;
      if (!ps.recommendations.length) {
        append(core, callout("Your latest saved footprint has no single-use plastic in the seven categories, so there is nothing to swap. Well done!"));
      } else {
        append(core, callout(ps.top_recommendation, "top"));
        var table = el("table", "ptr-table");
        var head = el("tr");
        ["#", "Item and tip", "Switch to", "Could save / year"].forEach(function (h, i) {
          append(head, el("th", i === 3 ? "ptr-num" : null, h));
        });
        var thead = el("thead"); append(thead, head);
        var tbody = el("tbody");
        ps.recommendations.forEach(function (rec) {
          var tr = el("tr");
          var item = el("td");
          append(item, el("b", null, rec.name), el("div", "ptr-small", rec.tip));
          append(tr, el("td", null, String(rec.rank)), item, el("td", null, rec.alternative),
                 el("td", "ptr-num", "~" + fmt(rec.annual_kg_saved, 1) + " kg"));
          append(tbody, tr);
        });
        append(table, thead, tbody);
        append(core, table);
        var box = el("div", "ptr-box ptr-box-potential");
        append(box, el("p", null, "If you made all of these swaps, you could avoid about " +
          fmt(ps.annual_kg, 1) + " kg of plastic and " + fmt(ps.annual_co2e_kg, 1) +
          " kg CO₂e (estimate) per year."), el("p", "ptr-small", "This is a potential saving. It only becomes a measured result when your saved footprints go down."));
        append(s, box);
      }
    }
    var habits = el("div", "ptr-box ptr-habits");
    var hhead = el("div", "ptr-head");
    append(hhead, el("h3", null, "General habits"), tag("real", "General advice"));
    var list = el("ul", "ptr-list");
    GENERAL_HABITS.forEach(function (h) { append(list, el("li", null, h)); });
    append(habits, hhead, el("p", "ptr-small", "Everyday tips for everyone. They are not based on your data."), list);
    append(s, habits);
    return s;
  }

  function buildCampus(d) {
    var s = section("5. Campus contribution", tag("real", "Real participants only"));
    var team = d.passport.team;
    if (!team) {
      append(s, el("p", null, "You are not in a campus team yet. Join one in PlastiTrack's Campus Community to take part."));
    } else if (team.team_is_sample) {
      append(s, el("p", null, "Your account is linked to a sample (demo) team, so no campus result is shown."));
    } else {
      append(s, el("p", null, "Team: " + team.team_name + " (joined " + fmtDate(team.joined_at) + ")."));
      var lb = d.leaderboard;
      if (!lb.ok) {
        append(s, callout("The leaderboard was unavailable when this report was generated (" + lb.error.message + ").", "warn"));
      } else {
        var board = lb.value;
        var entry = board.leaderboard.filter(function (e) { return e.team_id === team.team_id && !e.is_sample; })[0];
        var unranked = board.unranked.some(function (e) { return e.team_id === team.team_id; });
        if (entry) {
          var ranked = board.leaderboard.filter(function (e) { return !e.is_sample; }).length;
          var pct = Number(entry.average_reduction_percent);
          append(s, el("p", null, "Leaderboard position: rank " + entry.rank + " of " + ranked +
            " ranked team" + (ranked === 1 ? "" : "s") + ". Average measured change in weekly plastic: " +
            fmt(Math.abs(pct), 1) + "% " + (pct >= 0 ? "less" : "more") + " (members with two or more saves: " +
            entry.members_with_comparable_data + " of " + entry.member_count + ")."));
        } else if (unranked) {
          var why = board.unranked.filter(function (e) { return e.team_id === team.team_id; })[0];
          append(s, el("p", null, "Leaderboard position: not ranked yet. " + why.unranked_reason));
        } else {
          append(s, el("p", null, "Leaderboard position: your team is not on the leaderboard."));
        }
        append(s, el("p", "ptr-small", "The rank reflects your whole team, not only you. " + board.method));
      }
    }
    append(s, el("p", "ptr-small", "Sample (demo) data is excluded from this report."));
    return s;
  }

  function buildFooter(d) {
    var f = el("footer", "ptr-footer");
    var factor = d.calc.ok ? d.calc.value.assumptions.co2e_per_kg_plastic : 3.0;
    var p1 = el("p");
    append(p1, el("strong", null, "CO₂e is an estimate. "),
      "All CO₂e figures use PlastiTrack's assumed factor of " + fmt(factor, 1) +
      " kg CO₂e per kg of plastic. This is a project assumption, not a scientific constant, and this report is not a certified environmental assessment.");
    var p2 = el("p");
    append(p2, el("strong", null, "Measured"), " = calculated from your saved weekly footprints (still based on quantities you entered). ",
      el("strong", null, "Self-reported"), " = challenges you marked as done; not verified and not counted as savings. ",
      el("strong", null, "Potential"), " = what the rule-based recommendations say you could save.");
    // The method note is only relevant when the estimate is actually shown.
    var est = d.passport.measured_footprint.estimated_cumulative_reduction;
    var p3 = est.sufficient_data ? el("p", null, "Cumulative estimate method: " + est.method) : null;
    var p4 = el("p", null, "Item weights are approximate averages. Calculations are rule-based; no AI is used. " +
      "Generated by PlastiTrack (EVS college project) from records on a local PlastiTrack server. " +
      "The PlastiTrack ID belongs to a student account; footprint quantities are as entered by that student.");
    append(f, p1, p2, p3, p4);
    return f;
  }

  function buildReport(d) {
    var root = $("pt-report");
    while (root.firstChild) { root.removeChild(root.firstChild); }
    append(root, buildHeader(d), buildFootprint(d), buildProgress(d), buildPassport(d),
           buildRecommendations(d), buildCampus(d), buildFooter(d));
    return root;
  }

  /* ------------------------------------------------------ printing --- */

  var restoreFns = [];

  function restore() {
    document.body.classList.remove(PRINT_CLASS);
    while (restoreFns.length) { restoreFns.pop()(); }
  }

  function printReport(d) {
    var previousTitle = document.title;
    document.title = "PlastiTrack-Sustainability-Report-" + d.userId + "-" + isoDay(d.generatedAt);
    restoreFns.push(function () { document.title = previousTitle; });

    function afterPrint() { restore(); }
    window.addEventListener("afterprint", afterPrint);
    restoreFns.push(function () { window.removeEventListener("afterprint", afterPrint); });

    // Fallbacks so normal Ctrl+P can never stay in report-only mode, even
    // in a browser that does not fire "afterprint".
    var mql = window.matchMedia ? window.matchMedia("print") : null;
    function onMedia(e) { if (!e.matches) { restore(); } }
    if (mql && mql.addEventListener) {
      mql.addEventListener("change", onMedia);
      restoreFns.push(function () { mql.removeEventListener("change", onMedia); });
    }

    document.body.classList.add(PRINT_CLASS);
    try {
      window.print();
    } finally {
      // window.print() blocks until the print window closes in Chrome and
      // Edge; restore on the next user interaction as a last resort.
      function onInteract() { restore(); }
      setTimeout(function () {
        if (!document.body.classList.contains(PRINT_CLASS)) { return; }
        document.addEventListener("pointerdown", onInteract, true);
        document.addEventListener("keydown", onInteract, true);
        restoreFns.push(function () {
          document.removeEventListener("pointerdown", onInteract, true);
          document.removeEventListener("keydown", onInteract, true);
        });
      }, 0);
    }
  }

  /* ------------------------------------------------------- button --- */

  function onClick() {
    var button = $("pt-report-btn");
    var st = state();
    if (!API) { setMsg("The report needs api.js, which did not load.", "error"); return; }
    if (API.isFilePage()) {
      setMsg("This page was opened from a file. Start the server (python -m backend.app) and open http://127.0.0.1:5000/ to download your report.", "error");
      return;
    }
    if (!st.online) {
      setMsg("Cannot reach the PlastiTrack server, so the report cannot be created. Start the server (python -m backend.app) and reload the page.", "error");
      return;
    }
    if (!st.userId) {
      setMsg("Sign in above first to create your report.", "error");
      return;
    }
    button.disabled = true;
    setMsg("Preparing your report…");
    loadData(st.userId).then(function (data) {
      buildReport(data);
      printReport(data);
      setMsg("Report created from your saved records. In the print window, choose \"Save as PDF\" as the destination.", "success");
    }).catch(function (err) {
      setMsg((err && err.message) ? err.message : "The report could not be created. Please try again.", "error");
    }).then(function () { button.disabled = false; });
  }

  function init() {
    var button = $("pt-report-btn");
    if (button) { button.addEventListener("click", onClick); }
  }

  // For automated tests only.
  window.PlastiReport = { loadData: loadData, buildReport: buildReport, restore: restore };

  init();
})();
