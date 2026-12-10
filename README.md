# PlastiTrack

PlastiTrack is an Environmental Studies (EVS) college project that helps students measure and reduce their **single-use plastic footprint**.

- **Phase 1 (frontend):** a browser-based Single-Use Plastic Footprint Calculator (`index.html`, `style.css`, `script.js`).
- **Phase 2:** a Python/Flask + SQLite **backend** that adds saved history, eco challenges, a personal Plastic Impact Passport and a campus team challenge.
- **Phase 3 (integration):** the website is connected to the backend. The original calculator and its design are kept.
- **Phase 4 (platform):** a Home page and seven navigation pages present PlastiTrack as a personal and campus-wide plastic sustainability platform, not just a calculator.

The original calculator still works on its own, even if you open `index.html` directly from disk without the server. The other pages need the server and say so clearly when it is not running.

## Why PlastiTrack is more than a calculator
> **Understand your plastic use. Make a difference.**

A one-off calculator gives a single number and stops. PlastiTrack keeps going:
1. It saves each week you record and compares your weeks.
2. It turns better habits into challenges and badges.
3. It gathers everything in a personal **Plastic Impact Passport**.
4. It lets your progress count towards a **campus team**.
5. It produces a downloadable report.

No single feature is new on its own; the value is in the combination.

The workflow is **Measure → Reflect → Improve → Participate**.

Honest by design:
- Every number is labelled **Measured**, **Estimated**, **Potential** or **Self-reported**.
- Challenges are never counted as plastic savings.
- No artificial intelligence is used: all calculations and recommendations are rule-based.

### Pages
The website is one page with seven views, switched by `nav.js` through the address (`#home`, `#calculator` …). One page means your calculation and your signed-in account are shared by every view. Browser Back/Forward and bookmarks work. If `nav.js` fails to load, all views are simply shown one after another.

| Page | Address | Contents |
|---|---|---|
| Home | `#home` | A minimal, editorial introduction: heading and one "Explore PlastiTrack" button; the two featured capabilities (Impact Passport and Campus Community); the other features as a numbered list; the four-step workflow; and a short note about the numbers. It has its own warm off-white (or dark neutral) background, used on Home only. |
| Footprint Calculator | `#calculator` | The original calculator (sections 1–3, unchanged) and **Save this week** |
| My Dashboard | `#dashboard` | Saved weeks and the latest-vs-previous comparison |
| Eco Challenges | `#challenges` | Challenges and badges (self-reported) |
| Impact Passport | `#passport` | Signature feature: your personal sustainability record |
| Campus Community | `#campus` | Signature feature: teams, campus summary and leaderboard |
| Sustainability Report | `#report` | Download the PDF report |

On every page except Home, a bar at the top shows whether the server is connected and lets you sign in, create an account, sign out or change your password.

### Navigation
A slim sticky header shows the PlastiTrack logo and a **☰ Menu** button in the top-right corner. The button opens a slide-out panel listing the seven pages, each with an icon and a short description. The current page is highlighted.

The panel closes when you:
- choose a page;
- click outside it;
- click ✕;
- press **Esc**.

Keyboard focus moves into the panel and returns to the button when it closes. Clicking the logo returns to Home.

### Design
Every page shares one **premium dark-green** design:
- **Colours:** a deep green background with soft light at the top, slightly glossy panels with fine green-tinted borders and soft shadows, and one muted mint accent for buttons and highlights.
- **Typography:** serif headings over the site's sans-serif text.
- **Motion:** gentle transitions between pages and in the menu. They are switched off for people whose system asks for reduced motion.
- **Theme:** the site is always dark green, whatever the computer's light/dark setting. Normal printing (Ctrl+P) switches to a light, ink-saving layout.

Each feature page has its own header, and the distinctive features get their own presentation:
- **Home:** a "how your week adds up" diagram (your week → your passport → your campus) and an "honest numbers" section (Measured, Estimated, Potential, Self-reported).
- **Campus Community:** a three-step "how ranking works" band.
- **Impact Passport:** a record layout, with Measured and Self-reported side by side.
- **Eco Challenges:** a progress bar from your real challenge statuses, a seven-day daily check-in tracker on every joined challenge (Day 1–7 with checkmarks, the rest day marked ☾ when used, streak count, progress bar, next check-in date, whether the rest day is still available, and your previous best attempt), plus medal-style badges (mint for measured, sand for self-reported).
- **Calculator:** highlighted CO₂e and eco score, and a glowing potential-savings panel.
- **Sustainability Report:** a clear download panel.

It all lives in `site.css`, which points the original colour variables of `style.css` and `integration.css` at the palette, so those files are not modified. The printed Sustainability Report keeps its own fixed A4 colours (`report.css`).

---

## Features

### Original calculator (sections 1–3, preserved)
- Weekly usage inputs for 7 single-use plastic items.
- Weekly grams, annual kg, estimated annual CO₂e and an eco score out of 100.
- Breakdown by item.
- Rule-based recommendations for sustainable alternatives, with estimated annual savings.

`script.js` and `style.css` are unchanged. In `index.html`, three pieces of text were reworded so the page no longer calls the rule-based engine "AI":
- "AI impact score" → "Impact score"
- "3. AI recommendations" → "3. Recommendations"
- The "Planned: ML/LLM" note now reads "Recommendations come from a rule-based engine over a plastic dataset."

The original header and the calculator markup (sections 1–3) are kept unchanged inside the Footprint Calculator page.

### Features connected to the backend
| Feature | What you can do |
|---|---|
| **Save this week** (Calculator) and **My Dashboard** | Sign in and save the footprint you just calculated to your account, using the explicit **Save** button (Calculate never saves by itself). See whether your plastic use is going up or down, and list your saved weeks. |
| **Eco Challenges** | Join a challenge, then check in once a day for seven days (self-reported). One missed day per attempt is your rest day and keeps the streak; a second missed day resets it (earlier progress stays visible). After Day 7 the challenge is completed and earns its badge. Badges are labelled *Self-reported* or *Measured*. |
| **Plastic Impact Passport** | Your saved records, latest eco score, completed challenges, change since your first save, and the cumulative estimate with its method explained. |
| **Campus Community** | Create a team (you become its leader) or join one with the join code your leader gives you (one team per student), see your team's progress (the same for leader and members), and see campus totals and the leaderboard. Team figures appear only once at least 3 members contribute. Sample data is hidden unless you tick **Show sample data**, and every sample row is tagged "Sample". |

### Downloadable Sustainability Report
Open the **Sustainability Report** page and click **Download Sustainability Report**. Your browser's print window opens; choose **Save as PDF** as the destination. Chrome and Edge suggest the file name `PlastiTrack-Sustainability-Report-<id>-<date>.pdf`.

The A4 report is built only from your saved records, using the same API as the website:
1. **Plastic footprint** (Measured): your latest saved week, with key figures, an eco-score ring and a breakdown of the seven items.
2. **Progress and history** (Measured): a comparison with your previous save and a chart of your saved weeks. With only one save, the report says there isn't enough history yet and shows no comparison numbers.
3. **Sustainability passport:** measured results (change since your first save, cumulative estimate, measured badges) are kept apart from self-reported achievements (completed challenges and challenge badges).
4. **Recommendations** (Potential savings): the rule-based swaps from the item dataset, calculated from your latest saved week. A separate "General habits" list holds general advice that is not based on your data.
5. **Campus contribution:** your team and its leaderboard rank among **real** teams only. Sample/demo data is never included, even if "Show sample data" is ticked on the dashboard.
6. **Footer:** CO₂e is an estimate using the project's assumed factor of 3.0 kg CO₂e per kg of plastic, and the report is not a certified environmental assessment.

A typical report is 2 pages; with a long history, a team and badges it can take 3. Text is never shrunk to fit.

Good to know:
- You must have saved at least one footprint first. Otherwise the button explains how.
- If the server is not running, you get a readable message instead of a report.
- Normal printing (Ctrl+P) is unchanged. Only the Download button switches printing to the report.
- The printed report always uses the light colours, even in dark mode, and contains no buttons or forms.


### Backend (new)
| Feature | What it does |
|---|---|
| **Footprint calculation API** | Python port of the exact `script.js` formulas and dataset, with strict input validation. |
| **Weekly footprint history** | Saves calculations per user in SQLite. Lists past records, compares the latest with the previous one and shows whether usage is increasing or decreasing. |
| **Eco challenges** | 5 built-in challenges. Users join, make one daily check-in per challenge per calendar day, and complete a challenge after 7 check-ins with at most one missed day (the rest day). Streaks, rest days, resets and badges are all derived from stored check-ins. |
| **Plastic Impact Passport** | Personal record: number of saved records, latest eco score, completed challenges, change since the first record, and a transparent cumulative-reduction estimate. |
| **Campus sustainability challenge** | Team registration, participation records, team summaries and a leaderboard based only on measured, comparable footprint data. |

### Calculation rules (identical to `script.js`)
```
weekly grams        = Σ (weekly quantity × grams per item)
annual plastic (kg) = weekly grams × 52 / 1000
annual CO₂e (kg)    = annual plastic kg × 3.0
eco score (0–100)   = max(0, round(100 − weekly grams / 10))
potential saving    = item weekly grams × item reduction fraction
```

> **The 3.0 kg CO₂e per kg of plastic factor is an approximate project assumption, not a universal scientific constant.** Real life-cycle emissions vary by plastic type, manufacturing and disposal.

The recommendations come from a **rule-based** engine over a fixed dataset. No machine learning or AI model is used anywhere in the backend.

### Measured vs. self-reported data
- **Measured:** footprint calculations the user saves. Only these can show a plastic reduction.
- **Self-reported:** challenge completions. They earn badges but **never** add plastic savings to the footprint, passport or leaderboard.

### Student accounts and privacy

- **Every student registers their own account** (username + password) and gets a unique, generated **PlastiTrack ID** such as `pt-7k3m9q`. The username is what you sign in with; the PlastiTrack ID is what your records are stored under.
- **Usernames:** 3–30 letters, digits, `_`, `-` or `.`; not case-sensitive (`Riya` and `riya` are the same account); `sample_` is reserved.
- **Passwords:** 8–128 characters, not the username, not a very common password. Stored only as a **scrypt hash** (Werkzeug, part of Flask); never logged or returned.
- **Sessions:** a signed cookie (`plastitrack_session`) that JavaScript cannot read (HttpOnly), is not sent with cross-site POSTs (SameSite=Lax) and expires after 14 days. **Sign out signs you out everywhere**: every older copy of the cookie stops working. Changing your password signs out your other devices.
- **Rate limits** (stored in SQLite, so they survive restarts): 5 failed sign-ins per username and 20 per network address in 15 minutes; 10 new accounts per network address per hour; 5 wrong claim codes per PlastiTrack ID in 15 minutes. "Incorrect username or password" never reveals which one was wrong.
- **Cross-site protection:** state-changing `/api` requests sent from another website's page are refused (Origin check), in addition to SameSite cookies.
- **Students who used PlastiTrack before accounts** (nicknames such as `riya_22`) keep their records. The coordinator runs `python -m backend.manage claim-code riya_22` and hands the printed one-time code to that student, who enters it under "I already used PlastiTrack…" when creating an account. Nobody can take over a nickname just by knowing it. Codes are stored hashed, work once and expire (14 days by default).
- **Forgotten password:** the coordinator runs `python -m backend.manage reset-password <username>`; a temporary password is printed and the student is signed out everywhere.
- **Your records are private.** Every personal-data endpoint (history, comparison, challenges you joined, check-ins, progress and badges, passport, joining a team) works only for the signed-in student and only on that student's own records:
  - not signed in → **401**;
  - naming another student's `user_id` → **403** "You can only access your own records." (the same answer whether that student exists or not, and nothing is changed);
  - `user_id` may still be sent for compatibility, but it must be your own; the normal way is to leave it out.
- **Still public:** health, the item dataset, the calculator (`/api/calculate`), the challenge catalogue (without anyone's status) and the campus teams, summary and leaderboard, which only contain team figures, never individual students. Team figures based on fewer than 3 members are withheld (see *Team statistics and the 3-member rule*).
- **Earlier nicknames** without an account cannot be read or changed by anyone until their owner claims them with a code.
- **Sample data** (`sample_` users) can never sign in; it is visible only inside the campus totals and leaderboard.
- API answers are sent with `Cache-Control: no-store`, so a shared browser or a proxy never keeps a copy of someone's records.
- If your session ends while the page is open (it expired, or you signed out on another device), the page switches to signed-out and says so. A printed report is removed from the page when the account changes.
- **Two tabs, two students:** a browser has one sign-in for all its tabs. If tab A shows one student and someone signs in as another student in tab B, tab A's buttons must not act on the new account. Each request from the page names the student it shows (`X-PlastiTrack-User` header). If that is no longer who is signed in, the server refuses with **409** `"reason": "account_changed"`, nothing is read or changed, and the page switches to the account that is really signed in and says so.

### Campus teams: leaders and join codes

- **Creating a team** needs sign-in. The student who creates it becomes its **leader** and first member.
- **Joining** works only with the team's **join code**: 8 letters and digits such as `K7MQ-3XRB` (no look-alikes such as 0/O or 1/I; case and the dash don't matter). The leader shares it in person or in the class group. There is no list to pick a team from any more. Wrong codes are limited to 10 per student per 15 minutes.
- **One team per student.** To switch, leave your team first.
- **What the leader can do:** see the join code, issue a new one (the old one stops working), hand over leadership to a member, remove a member, and disband the team. Hand-over and removal work by typing the member's **username**. Removing someone also issues a new code, so they can't simply rejoin.
- **What the leader cannot do:** see a member list, or see or change anyone's footprints, challenges or badges. Removing a member or disbanding only ends team membership; everybody's own records are kept. Leaders see the team's size and the same combined statistics as every member (see below).
- **Leaving:** a member can leave at any time. The leader must hand over leadership or disband the team first.
- **Members** see the team's name and size, the leader's username and when they joined, but not the join code.
- **Teams created before leaders existed** got a join code when the database was upgraded. Their earliest member with an account became the leader. If no member has an account yet, the team stays leaderless until the coordinator runs `team-leader` (see *Admin commands*).

### Team statistics and the 3-member rule

- **Your team's progress** (Campus Community, when you're in a team) shows the leaderboard position, how many members have two saved weeks, the average change in plastic, the measured reduction per week, the average latest weekly plastic and the self-reported challenge count. **The leader and the members see exactly the same figures.** Nobody sees a member list or any member's own numbers.
- **The 3-member rule:** every figure built from members' saved data is shown only when at least **3 members** contribute to it. Otherwise it shows "–" with an explanation. With one or two contributors, a team average would be (or, together with your own, would reveal) a classmate's personal result.
- **Ranking:** a team is ranked only when at least 3 members each have two comparable saved weeks. Until then it is listed as "not ranked yet (N so far)".
- **Campus totals** add up only the team figures that are shown. A small team's hidden figures are left out rather than included, so they can't be worked out by subtracting the other teams from the total.
- **Always shown:** member counts, and how many members have saved data (counts only, never values), so a team can see how close it is to being ranked.
- You see whether **your own** saved weeks count towards your team (`you` in the response); that is about you only.

### Daily challenge streaks

- Joining starts a seven-day journey. Each day the user makes **one** check-in ("Check in for today").
- **One check-in per user, per challenge, per calendar day.** This is enforced by a UNIQUE constraint in SQLite, inside a single write transaction, so repeated or simultaneous requests get HTTP 409 and never create a second record.
- **Calendar day = the server's date**, never the browser's. By default it is the server computer's local day; set the Flask config key `CHECKIN_UTC_OFFSET_MINUTES` (e.g. `330` for India) to pin a fixed time zone.
- A check-in on the day after the previous one continues the streak.
- **One rest day per attempt:** one missed calendar day per attempt ("journey") is forgiven. Check in on days 1, 2 and 3, miss day 4, check in on day 5: that check-in is **Day 4 of 7** and the page says "You missed a day, but your streak is safe! Your rest day has been used." The tracker shows the missed day as a rest day (☾) and says whether the rest day is still available.
- **A second missed day** in the same attempt (two days in a row, or another single day later) resets the streak: "Your streak has reset, but your previous progress is saved. Start again today!" The next check-in starts a new attempt at Day 1, which has its own rest day. A missed day is never counted as a check-in.
- **Nothing is deleted.** Every check-in and every earlier attempt stays in the database; the tracker shows the best previous attempt and the total number of check-ins ("Previous best: 5 of 7 days · 9 check-ins in total"). The rest day needs no extra column: it is a one-day gap between two check-ins of the same attempt, worked out from the stored dates. Attempts recorded before the rest day existed are kept exactly as they were.
- After **7 check-ins in one attempt** (so within at most 8 calendar days) the challenge is marked completed and the existing self-reported badges count it. Joining or fewer than 7 days never earns a badge. Badges are derived from stored data, so they cannot be awarded twice, and a completed challenge accepts no further check-ins.
- **Reminder:** while PlastiTrack is open, the ID bar (on every page except Home) shows "Welcome back! Your next daily check-in is ready." when a check-in is due, or "Your streak is safe: you used your rest day." (naming only those challenges) after a missed day. There are no background or push notifications.
- Challenges completed with the earlier one-click button (before daily check-ins) stay completed as they were.
- Every badge is labelled `"basis": "self_reported"` or `"basis": "measured"`.

---

## Technology stack
- **Python 3.10+** (tested on Python 3.13.5, Windows 11)
- **Flask 3**: web framework / REST API
- **SQLite**: built into Python, so there is no database server to install
- **unittest**: built-in test framework (the tests also run under pytest)
- **Plain HTML, CSS and JavaScript** for the website: no framework and no build step
- **Node.js** (optional, testing only): runs the original `script.js` and the frontend tests. The website itself does not need Node.

No paid APIs, cloud services or external network calls are used. After the one-time `pip install`, everything runs offline.

---

## Project structure

```
PlastiTrack/
├── index.html                ← Home page + seven views; original header and calculator kept unchanged
├── nav.js                    ← page navigation (one view at a time, by address hash)
├── site.css                  ← Home page and navigation styles (original colour variables)
├── style.css, script.js      ← original frontend (unchanged)
├── api.js                    ← API helper: requests, timeouts, error messages, input/ID checks
├── integration.js            ← logic for the backend features (safe text rendering, no framework)
├── integration.css           ← styles for the backend features, using the original colour variables
├── report.js                 ← Sustainability Report: loads real API data, builds the report, opens the print window
├── report.css                ← report print layout (A4); hidden on screen and in normal printing
├── README.md
├── .gitignore
├── database/
│   ├── plastitrack.db                 ← created automatically (not committed)
│   ├── .secret_key                    ← session signing key for local use (not committed)
│   └── backups/                       ← copies from upgrades and `manage backup` (not committed)
└── backend/
    ├── app.py                 Flask app, sessions, cross-site check, error handling, serves the frontend
    ├── database.py            SQLite schema, auto table creation, challenge catalogue
    ├── migrations.py          numbered database upgrades (PRAGMA user_version) with backup
    ├── manage.py              admin commands: claim codes, password reset, teams, backup, check
    ├── serve.py               production server (waitress) with the deployment self-check
    ├── deploy_check.py        deployment self-check: database, secret key, HTTPS, OneDrive, backups
    ├── models.py              data-access helpers (SQL for users and footprints)
    ├── calculations.py        dataset + formulas ported from script.js
    ├── errors.py              error types → HTTP 400 / 401 / 403 / 404 / 409 / 429
    ├── seed_sample_data.py    optional, clearly labelled sample data
    ├── requirements.txt
    ├── routes/                one Flask blueprint per feature
    │   ├── footprint.py   history.py   challenges.py   passport.py   campus.py   auth.py
    ├── services/              business logic
    │   ├── footprint_service.py   challenge_service.py
    │   ├── passport_service.py    campus_service.py
    │   ├── auth_service.py        accounts, passwords, sessions, rate limits, claims
    └── tests/
        ├── test_calculations.py   test_api.py   test_auth.py   test_privacy.py   test_teams.py
        ├── test_http.py   test_deployment.py   test_frontend_js.py
        ├── js_reference.js        runs the original script.js for comparison
        └── js/                    Node tests for api.js and integration.js
```

### How the frontend talks to the backend
- `script.js` is never modified. `integration.js` adds a second click listener to the existing **Calculate** button. That listener runs after the original one and only takes a snapshot of the inputs for saving.
- `api.js` sends every request with an 8-second timeout. It turns server errors, network failures and timeouts into readable messages.
- **Who is signed in** comes from the session cookie. The page still sends the signed-in student's own PlastiTrack ID with personal requests as a safety check: if another tab has since signed in as someone else, the server refuses (403) instead of saving to the wrong account. If the server answers 401 (the session ended), the page switches to signed-out and asks the student to sign in again.
- **Before saving**, values are checked with the backend's rules: numbers from 0 to 10,000, and an empty box counts as 0. Negative or too-large values are named in a message and are not saved. The original calculator display is not affected.
- **Safe text:** all new content is built with `textContent`, never `innerHTML`, so text that users type (such as team names) can never run as code.
- The page must be opened at `http://127.0.0.1:5000/` to use the features that need the server. Opened from disk, the calculator works and the status line explains how to start the server.

Differences from the suggested structure, and why:
- `services/passport_service.py` and `services/campus_service.py` were added so each feature's rules live in one place.
- `errors.py` holds shared error types used by every service.
- `seed_sample_data.py` loads optional demo data.
- `tests/js_reference.js` runs the untouched `script.js` in Node for the comparison test.

### Architecture
```
Browser / API client
      │  HTTP + JSON
      ▼
routes/*.py      (parse request, return JSON + status code)
      ▼
services/*.py    (rules: comparisons, badges, passport, leaderboard)
      ▼
calculations.py  (pure formulas)      models.py (SQL)
                                            ▼
                                   database/plastitrack.db (SQLite)
```

The Flask app also serves the website from the project root, through an allow-list of exactly ten files: `index.html`, `style.css`, `script.js`, `api.js`, `integration.js`, `integration.css`, `report.js`, `report.css`, `nav.js` and `site.css`. The database and source code are never served.

---

## Installation (Windows, PowerShell)

Open PowerShell in the project folder (the one that contains `index.html`):

```powershell
cd "$HOME\OneDrive\Desktop\PlastiTrack"

# 1. Create a virtual environment (one time)
python -m venv .venv

# 2. Install dependencies (one time; needs internet)
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

> Tip: the commands call `.venv\Scripts\python.exe` directly, so you do not need to activate the environment or change PowerShell's execution policy. If you prefer activating it, run `.\.venv\Scripts\Activate.ps1`. If that is blocked, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

## Running locally

```powershell
.\.venv\Scripts\python.exe -m backend.app
```

- Website: <http://127.0.0.1:5000/>. Open this address, not the file, to use saving, challenges, passport and campus.
- API health check: <http://127.0.0.1:5000/api/health>
- Stop the server with **Ctrl + C**.

The database file `database\plastitrack.db` and all its tables are created automatically on first start. To use a different file, set `$env:PLASTITRACK_DB = "C:\path\to\file.db"` before starting.

**Database upgrades** run automatically on start-up. Each one is numbered (SQLite `PRAGMA user_version`), runs once, inside one transaction, and only adds tables or columns. If the database already holds data, a full copy is saved first in `database\backups\`.

**Session secret key.** Session cookies are signed with a secret key. For local use one is generated automatically and kept in `database\.secret_key` (not committed to git). For a class, see *Deploying for a class*.

**Admin commands** (run on the server computer):

```powershell
.\.venv\Scripts\python.exe -m backend.manage legacy-list                 # nicknames without an account
.\.venv\Scripts\python.exe -m backend.manage claim-code riya_22          # one-time claim code (shown once)
.\.venv\Scripts\python.exe -m backend.manage reset-password <username>   # temporary password
.\.venv\Scripts\python.exe -m backend.manage team-list                   # teams, join codes, leaders
.\.venv\Scripts\python.exe -m backend.manage team-leader 1 <username>    # make a member the leader
.\.venv\Scripts\python.exe -m backend.manage backup                      # copy the database to database\backups\
.\.venv\Scripts\python.exe -m backend.manage check                       # deployment self-check
```

## Deploying for a class

`python -m backend.app` is Flask's **development** server: fine on your own laptop, not for a class. For a class use the **production server**, which runs PlastiTrack with [waitress](https://docs.pylonsproject.org/projects/waitress/) (installed by `requirements.txt`):

```powershell
.\.venv\Scripts\python.exe -m backend.serve                          # this computer only, port 8000
.\.venv\Scripts\python.exe -m backend.serve --host 0.0.0.0           # other computers on the network
```

Every time it starts it runs the **deployment self-check** and prints the result (`manage check` runs the same check on its own). Lines marked `WARN` should be fixed before real students use it; a `PROBLEM` (for example a setting that would stop anyone from signing in) stops the server from starting.

### Settings (environment variables)

| Variable | What it does |
|---|---|
| `PLASTITRACK_DB` | Path of the database file. Default `database\plastitrack.db` inside the project. |
| `PLASTITRACK_SECRET_KEY` | Key that signs sign-in cookies, at least 32 characters. Without it a key file is created next to the database. Changing it signs everybody out. |
| `PLASTITRACK_SECURE_COOKIES` | `1` = the sign-in cookie is only sent over HTTPS. Set it only behind an HTTPS proxy. |
| `PLASTITRACK_PROXY_HOPS` | Number of HTTPS proxies in front of the server (normally `1`). Then the real student address (sign-in limits) and the `https://` address (cross-site check) come from the proxy. Leave it unset without a proxy, so nobody can fake their address. |

Make a secret key once and keep it somewhere safe (not in OneDrive, not in git):

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

### Step 1: move the data out of OneDrive

This project folder is inside OneDrive. OneDrive syncs files while they change, which can lock the live database or make "conflict copies" of it, and it copies `database\.secret_key` to the cloud. For a class, keep the data in a normal folder:

```powershell
# Stop the server first (Ctrl + C), then:
New-Item -ItemType Directory -Force C:\PlastiTrack-data
# Copy from a fresh, consistent backup rather than the live file:
.\.venv\Scripts\python.exe -m backend.manage backup
$newest = Get-ChildItem database\backups\*-manual.db | Sort-Object LastWriteTime | Select-Object -Last 1
Copy-Item $newest.FullName C:\PlastiTrack-data\plastitrack.db
$env:PLASTITRACK_DB = "C:\PlastiTrack-data\plastitrack.db"
$env:PLASTITRACK_SECRET_KEY = "<the key you made above>"
.\.venv\Scripts\python.exe -m backend.manage check --host 0.0.0.0
```

`$env:` settings last for this PowerShell window only; put them at the top of a small start script (`start-plastitrack.ps1`, kept outside OneDrive) so every start uses the same database and key. Students have to sign in again once after the key changes.

### Step 2a: a demo on a trusted network (plain HTTP)

```powershell
.\.venv\Scripts\python.exe -m backend.serve --host 0.0.0.0 --port 8000
```

Allow Python through Windows Firewall when asked (private networks only), find the laptop's address with `ipconfig` (for example `192.168.1.20`), and students open `http://192.168.1.20:8000/`. **Over plain HTTP, passwords travel unencrypted across the network**: use this only for a short demo on a network you trust, and ask students not to reuse a password from anywhere else.

### Step 2b: real use (HTTPS)

Put an HTTPS proxy in front and let only the proxy reach PlastiTrack. For example with [Caddy](https://caddyserver.com/), which gets a certificate automatically for a domain name that points at the computer:

```powershell
$env:PLASTITRACK_PROXY_HOPS = "1"
$env:PLASTITRACK_SECURE_COOKIES = "1"
.\.venv\Scripts\python.exe -m backend.serve --host 127.0.0.1 --port 8000
# in a second window:
caddy reverse-proxy --from plastitrack.your-college.example --to 127.0.0.1:8000
```

Students then open `https://plastitrack.your-college.example/`. A hosting service that runs Python apps behind HTTPS works the same way: start `python -m backend.serve`, and set the four variables above.

### Backups and restore

- `manage backup` writes a consistent copy (safe while the server runs) to `backups\` next to the database. Database upgrades also make one automatically. Old backups are never deleted automatically.
- Make one at least weekly. The self-check warns when the newest backup is more than 7 days old. To do it automatically, save this as `C:\PlastiTrack-data\backup-plastitrack.ps1` (change the project path to yours):

  ```powershell
  # A scheduled task does not see $env: settings made in a PowerShell
  # window, so the script sets the database path itself.
  $env:PLASTITRACK_DB = "C:\PlastiTrack-data\plastitrack.db"
  Set-Location "C:\Users\<you>\OneDrive\Desktop\PlastiTrack"
  & .\.venv\Scripts\python.exe -m backend.manage backup *>> C:\PlastiTrack-data\backup-log.txt
  ```

  In Task Scheduler, create a weekly task with the program `powershell.exe` and the arguments `-NoProfile -ExecutionPolicy Bypass -File C:\PlastiTrack-data\backup-plastitrack.ps1`. Check `backup-log.txt` after the first run: it should say `Backup written: C:\PlastiTrack-data\backups\…`. Without the `PLASTITRACK_DB` line, the task would back up the default database inside OneDrive instead.
- Copy backups to a second place now and then (a USB drive). They contain students' records and password hashes, so keep them private.
- **Restore:** stop the server, copy the backup over the database file (keep the broken one aside), start the server.

### Logs

The production server logs start-up, warnings and errors to the console. Request bodies are never logged, so passwords never appear in logs. Passwords are stored only as scrypt hashes; the one exception is the temporary password printed by `manage reset-password`, which appears only in the coordinator's own console.

### Optional: sample data for testing the campus features
```powershell
.\.venv\Scripts\python.exe -m backend.seed_sample_data            # add
.\.venv\Scripts\python.exe -m backend.seed_sample_data --remove   # remove
```
Sample teams are named `[SAMPLE] …`, sample users start with `sample_`, and both are stored with `is_sample = true`. **This is demo data, not real student participation.** Add `?include_sample=false` to the campus endpoints to hide it. The sample teams follow the 3-member rule too: `[SAMPLE] Green Warriors` has 3 members with two saved weeks and is ranked; `[SAMPLE] Eco Rangers` has 2 and shows as not ranked yet.

Sample and real data are kept apart:
- The `sample_` user-id prefix and the `[SAMPLE]` team-name prefix are **reserved**. The API rejects them (400) for real users and teams.
- Sample users can only join sample teams, and real users can only join real teams (409).
- History, comparison and passport responses include `is_sample`.
- If an older database already contains a real user with a sample id, the seed script stops without changing any real data.
- `--remove` deletes only rows flagged `is_sample = 1`.

---

## API documentation

All endpoints return JSON. Request bodies must be JSON with the header `Content-Type: application/json`.

**User identifiers.** A `user_id` is 3–40 characters: letters, digits, `_`, `-` or `.`. Examples: `riya_22`, `student.01`.
- Ids are **case-sensitive**: `Riya_22` and `riya_22` are different users.
- The `sample_` prefix is reserved for sample data.
- A user is created automatically the first time they save a footprint or join something.
- Personal-data endpoints need a signed-in student and work only on that student's own records (see *Student accounts and privacy*). `user_id` is optional; if sent, it must be your own PlastiTrack ID.

**Item ids.** The quantity keys are `bottle`, `bag`, `straw`, `cutlery`, `box`, `cup` and `wrap`.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Server and database status |
| POST | `/api/auth/register` | Create an account (`username`, `password`, optional `display_name`; optional `claim_id` + `claim_code` to take over an earlier nickname). 201 and signed in |
| POST | `/api/auth/login` | Sign in (`username`, `password`). 401 wrong details, 429 too many attempts |
| POST | `/api/auth/logout` | Sign out everywhere |
| GET | `/api/auth/me` | Who is signed in (always 200: `{"authenticated": …, "user": …}`) |
| POST | `/api/auth/password` | Change password (`current_password`, `new_password`); needs sign-in |
| GET | `/api/items` | The plastic dataset (weights, alternatives, tips) |
| POST | `/api/calculate` | Calculate a footprint (not saved) |
| POST | `/api/history` | Calculate **and save** a footprint |
| GET | `/api/history?limit=50` | Your saved footprints, newest first (sign-in) |
| GET | `/api/history/comparison` | Your latest vs. previous footprint and trend (sign-in) |
| GET | `/api/challenges` | Challenge list (public); with your status and streaks when signed in |
| POST | `/api/challenges/join` | Join a challenge |
| POST | `/api/challenges/checkin` | Today's daily check-in for a joined challenge (201; 409 if already checked in today, not joined or already completed) |
| POST | `/api/challenges/complete` | Kept for compatibility: same as `/checkin` (records today's check-in; it no longer completes a challenge in one click) |
| GET | `/api/challenges/progress` | Your joined and completed challenges, plus badges (sign-in) |
| GET | `/api/passport` | Your Plastic Impact Passport (sign-in) |
| GET | `/api/campus/teams` | List teams (names and sizes only) |
| POST | `/api/campus/teams` | Create a team; you become its leader (sign-in). Returns the join code |
| POST | `/api/campus/join` | Join a team with `{"join_code": "…"}` (sign-in) |
| GET | `/api/campus/my-team` | Your team, or `{"team": null}` (sign-in; the join code only for the leader) |
| GET | `/api/campus/my-team/stats` | Your team's figures and rank, the same for leader and members; figures from fewer than 3 members are `null` and named in `withheld` (sign-in) |
| POST | `/api/campus/my-team/leave` | Leave your team (not while you lead it) |
| POST | `/api/campus/my-team/new-code` | Leader: replace the join code |
| POST | `/api/campus/my-team/remove` | Leader: `{"username": "…"}` removes a member (and issues a new code) |
| POST | `/api/campus/my-team/leader` | Leader: `{"username": "…"}` hands over leadership |
| POST | `/api/campus/my-team/disband` | Leader: `{"confirm_name": "<team name>"}` deletes the team (members' records are kept) |
| GET | `/api/campus/summary[?include_sample=false]` | Campus totals and per-team summaries (3-member rule applied) |
| GET | `/api/campus/leaderboard[?include_sample=false]` | Team ranking (teams need 3 members with comparable data) |

### Status codes
| Code | Meaning |
|---|---|
| 200 | OK |
| 201 | Created (footprint saved, challenge joined, team created or joined) |
| 400 | Invalid input. The response `details` lists each bad field. |
| 401 | Not signed in (or the session ended) |
| 403 | Not allowed: another student's records, a leader-only action, or a request from another website |
| 404 | Unknown user, challenge, team or URL |
| 405 | Wrong HTTP method |
| 409 | Conflict: e.g. checking in to a challenge you have not joined or already completed, a second check-in on the same day, duplicate team name, user already in another team, mixing sample and real teams. With `"reason": "account_changed"`: a different student is now signed in in this browser (see *Two tabs, two students*) |
| 413 | Request body larger than 64 KB |
| 429 | Too many attempts (sign-in, claim codes, join codes); `Retry-After` says how many seconds to wait |
| 500 | Unexpected server error (details are logged in the server console, not sent to the client) |
| 503 | Database busy or missing tables (`/api/health` reports which) |

Error format:
```json
{"error": "Invalid weekly quantities.", "status": 400,
 "details": {"bottle": "must not be negative"}}
```

### Input validation
- Quantities must be finite JSON numbers that are ≥ 0 and ≤ 10 000. Decimals are allowed.
- Numeric strings such as `"5"`, booleans, `NaN` and `Infinity` are rejected.
- Unknown item ids are rejected, so typos are not silently ignored.
- A missing item counts as 0, the same as an empty box in the frontend.
- The server always recalculates results itself. Any result values a client sends are ignored.

> Note: the original frontend silently turns negative numbers into 0. The backend **rejects** them with HTTP 400 instead, as required for this stage.

### Examples (PowerShell)

```powershell
$api = "http://127.0.0.1:5000/api"

# Calculate (not saved)
Invoke-RestMethod -Method Post -Uri "$api/calculate" -ContentType "application/json" `
  -Body '{"quantities":{"bottle":7,"bag":5,"straw":3,"cutlery":2,"box":2,"cup":4,"wrap":6}}'

# Create an account once; -WebSession keeps the session cookie for the
# following requests (use -Uri "$api/auth/login" next time).
Invoke-RestMethod -Method Post -Uri "$api/auth/register" -ContentType "application/json" `
  -Body '{"username":"riya_22","password":"a long private phrase"}' -SessionVariable s

# Save two weeks and compare (your own records; no user_id needed)
Invoke-RestMethod -Method Post -Uri "$api/history" -ContentType "application/json" -WebSession $s `
  -Body '{"quantities":{"bottle":7,"bag":5,"cup":4}}'
Invoke-RestMethod -Method Post -Uri "$api/history" -ContentType "application/json" -WebSession $s `
  -Body '{"quantities":{"bottle":2,"bag":1,"cup":1}}'
Invoke-RestMethod "$api/history" -WebSession $s
Invoke-RestMethod "$api/history/comparison" -WebSession $s

# Challenges (challenge_id may be the number or the slug)
Invoke-RestMethod "$api/challenges" -WebSession $s
Invoke-RestMethod -Method Post -Uri "$api/challenges/join" -ContentType "application/json" -WebSession $s `
  -Body '{"challenge_id":1}'
Invoke-RestMethod -Method Post -Uri "$api/challenges/checkin" -ContentType "application/json" -WebSession $s `
  -Body '{"challenge_id":1}'

# Passport (ConvertTo-Json shows the nested sections)
Invoke-RestMethod "$api/passport" -WebSession $s | ConvertTo-Json -Depth 6

# Campus
# Create a team (you lead it); the answer includes its join_code. A classmate
# signed in with their own session joins with:  -Body '{"join_code":"K7MQ-3XRB"}'
Invoke-RestMethod -Method Post -Uri "$api/campus/teams" -ContentType "application/json" -WebSession $s `
  -Body '{"name":"Green Warriors","description":"FYBSc EVS group"}'
Invoke-RestMethod "$api/campus/my-team" -WebSession $s
Invoke-RestMethod "$api/campus/summary" | ConvertTo-Json -Depth 6
Invoke-RestMethod "$api/campus/leaderboard" | ConvertTo-Json -Depth 6
```

`curl.exe` (built into Windows 10/11) also works, e.g. `curl.exe http://127.0.0.1:5000/api/health`.

### How the estimates work

**History comparison.** The latest record is compared with the previous record made with the same dataset version. A change within ±0.001 g counts as `unchanged`; otherwise the trend is `increasing` or `decreasing`.

**Passport: cumulative reduction estimate.**
- The baseline is the user's first saved footprint.
- Between each pair of consecutive records, weekly usage is assumed to change linearly. The difference from the baseline is multiplied by the weeks in that period (a trapezoidal estimate).
- Each week is counted once against one fixed baseline, so nothing is double-counted.
- Nothing is extrapolated beyond the latest record.
- Challenges are not included.
- A negative value means more plastic was used than at the baseline.
- At least 2 comparable records are required; otherwise the estimate is `null`.

The passport also shows `annualised_reduction_kg_if_sustained`. This is a yearly *rate*, kept separate and labelled so that it is not added to the cumulative figure.

**Campus leaderboard.**
- A member counts as having comparable data when they have at least 2 footprints with the current dataset version.
- Member reduction % = (first − latest) / first × 100.
- Team score = the average of these percentages, so large teams do not win by size alone.
- Ties are broken by the number of members with comparable data, then by team name.
- A team is ranked only when at least 3 members have comparable data (with a first week above 0 g). Other teams are listed as `unranked` with the reason.
- Every team figure built from members' data is withheld (`null`, named in `withheld`) when fewer than 3 members contribute, and campus totals add up only the shown figures.
- Challenge completions do not affect the ranking.

### Database schema
| Table | Columns |
|---|---|
| `users` | `id` (user identifier, PK), `display_name`, `is_sample`, `created_at` |
| `footprints` | `id` PK, `user_id` → users, `recorded_at` (UTC ISO 8601), `weekly_grams`, `annual_kg`, `annual_co2e_kg`, `eco_score`, `dataset_version` |
| `footprint_items` | `footprint_id` → footprints, `item_id`, `weekly_quantity`, `weekly_grams` (PK: footprint_id + item_id) |
| `challenges` | `id` PK, `slug` (unique), `title`, `description`, `related_item`, `duration_days` |
| `user_challenges` | `user_id` → users, `challenge_id` → challenges, `status` (`joined`/`completed`), `joined_at`, `completed_at` (PK: user_id + challenge_id) |
| `challenge_checkins` | `user_id` → users, `challenge_id` → challenges, `checkin_date` (YYYY-MM-DD, server calendar day), `streak_day` (1–7; continues across the one rest day), `journey` (1st, 2nd… attempt), `created_at`. **UNIQUE (user_id, challenge_id, checkin_date)**: one check-in per day, enforced by SQLite. Rows are kept when a streak breaks. |
| `teams` | `id` PK, `name` (unique, case-insensitive), `description`, `is_sample`, `created_at`, `leader_user_id` → users, `join_code` (unique; none for sample teams) |
| `team_members` | `user_id` PK → users (one team per user), `team_id` → teams, `joined_at` |
| `accounts` | `user_id` PK → users (the PlastiTrack ID), `username` (unique, case-insensitive), `password_hash` (scrypt), `session_version`, `created_at`, `last_login_at`, `password_changed_at` |
| `legacy_claims` | `user_id` PK → users, `code_hash`, `created_at`, `expires_at`, `used_at` (one-time codes for earlier nicknames) |
| `auth_attempts` | `scope` (e.g. failed sign-ins for one username), `attempted_at` (rate limiting; entries older than a day are deleted) |

Badges are not stored. They are calculated from the tables above every time, so they can never get out of sync.

---

## Testing

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -t . -v
```

(`.\.venv\Scripts\python.exe -m pytest backend/tests` also works if pytest is installed.)

There are 209 Python tests in eight files:
- `test_calculations.py` checks the formulas.
- `test_api.py` uses the Flask test client. Its daily-streak tests use a simulated server clock to cover check-ins day by day, same-day duplicates, one missed day kept by the rest day (Day 4 of 7 after missing day 4), two separate or two consecutive missed days resetting, a miss after Day 6 still completing, completing with the rest day (badge once, passport counts it, measured footprint unchanged), all earlier attempts preserved, attempts from before the rest day left unchanged, badges only after 7 check-ins, no duplicate badges, independent users, and no effect on measured data or the campus ranking.
- `test_auth.py` covers student accounts: registration rules, hashed passwords, sign-in and sign-out, rate limits, session cookie flags, stolen/tampered/expired cookies, password changes, cross-site requests, legacy claim codes, the admin commands, database migrations (with backup and rollback) and the secret key.
- `test_privacy.py` checks that records stay private: as one student it tries every personal-data endpoint against another student, and as a signed-out visitor. It confirms 401/403, that no data leaks and that the database is unchanged; it also covers unclaimed nicknames, sample data, ended sessions and that public endpoints stay public. (`accounts_helper.py` gives the older API tests a real signed-in session for each test user.)
- `test_teams.py` covers teams: creating makes you leader, joining only with the code (any case, wrong codes rate limited), one team per student, leader-only actions refused for members and outsiders, removing and handing over by username, leaving and disbanding, that members never see the code or a member list, that nothing a leader does changes anyone's records, the database upgrade for existing teams and the `team-list` / `team-leader` admin commands. It also covers team statistics: figures from fewer than 3 members withheld, ranking from 3 members, leader and members seeing identical figures, no member ever identified, and a match with the public leaderboard.
- `test_deployment.py` covers deployment: two tabs signed in as different students (409 `account_changed`, nothing read or changed), passwords never in logs, API answers or the database file, the HTTPS-proxy setting (real client address and `https://` origin; forwarded headers ignored without it), the deployment self-check, the backup command, and real requests through the waitress production server.
- `test_http.py` starts a real multi-threaded HTTP server on a free port, so it can test concurrent requests and server restarts.
- `test_frontend_js.py` runs the Node.js frontend tests:
  - `js/api_js_test.js` has 17 checks of the API helper.
  - `js/integration_js_test.js` has 31 end-to-end checks, including a rest day keeping the streak, a second missed day resetting it with the previous best shown, a second tab signing in as another student, creating an account, signing out and in through the forms, changing a password, claiming an earlier nickname, and creating, joining, leading, leaving and disbanding a team, and a team that is ranked only once its third member has saved two weeks. It loads the real `script.js`, `api.js` and `integration.js` into one page and talks to a real Flask server. It proves the original calculator's output is identical with the integration loaded, that saving is explicit and happens once per calculation, that sample data is hidden by default, and that team names containing HTML are shown as plain text.

  - `js/report_js_test.js` has 12 checks of the Sustainability Report against a real Flask server:
    - every figure matches the API;
    - missing history is stated honestly, with no invented numbers;
    - no report and no print window when nothing is saved, or when the server is down;
    - sample data never appears, even with "Show sample data" ticked;
    - HTML in team names prints as plain text;
    - the report contains no buttons or forms;
    - report-only printing is switched off again after printing.
  - `js/nav_js_test.js` has 12 checks of the page navigation and the Home page:
    - exactly one view is shown, and Back, skip link and unknown addresses behave correctly;
    - the seven pages appear in order;
    - every existing feature sits in the right page and all original ids are kept;
    - the original header and calculator markup are unchanged, and calculator output is identical;
    - the required Home text, the single button, the featured capabilities and the workflow are present;
    - Home has no illustrations, icons, badges or emoji;
    - no AI claims, no percentages and no "unique/best" claims on Home.
  - `js/fake_dom.js` is the small fake browser page these tests use.

If Node.js is not installed, the JavaScript tests are skipped.

The tests use temporary database files and never touch `database\plastitrack.db`. They cover:
- **Real HTTP:** persistence after a server restart, creation of a missing database folder, concurrent duplicate requests (joins, completions, team creation, one student creating several teams at once, team joins, first saves) never causing a 500 or a double completion, the 413 size limit, and static file content types.
- **Data integrity:** a failed save leaves no partial rows, users cannot see each other's data, sample and real data stay separated, and the seed script refuses to touch real users.
- **Calculations:** hand-calculated results, JavaScript-style rounding, the zero-usage case and the eco-score floor at 0.
- **Comparison with the original frontend:** the dataset is checked against `script.js` text. If Node.js is installed, the **original `script.js` is executed** for 10 input sets and every displayed number must match.
- **Validation:** negative, non-numeric, NaN/Infinity, too-large and unknown inputs, plus malformed request bodies.
- **Database:** automatic table creation, saving and reading history, per-user separation and the `limit` parameter.
- **History comparisons:** increasing, decreasing, unchanged and insufficient data.
- **Challenges:** joining (by id and by slug), completing, error cases (409/404/400) and badges, including proof that completing challenges adds no savings.
- **Passport:** record counts, latest score, change since baseline and the cumulative-reduction estimate (positive and negative).
- **Campus:** team creation and join-code rules, leaderboard ranking and averages, the 3-member rule (withheld figures, totals that add up only shown figures, a one-member team revealing nothing), unranked teams, summaries, and sample-data flagging and filtering.
- **Error handling:** JSON 404/405/500 responses, and checks that private files are not served.

---

## Reliability notes
- **Connections:** one SQLite connection per request, closed when the request ends. Anything not committed is rolled back, so a request that fails half-way leaves no partial data.
- **Transactions:** each write request commits once, after all of its inserts succeed.
- **Duplicate requests:** joining, completing, team creation and team membership use single atomic SQL statements (`INSERT … ON CONFLICT DO NOTHING`, `INSERT OR IGNORE`, `UPDATE … WHERE status = 'joined'`). Duplicate requests, even simultaneous ones, get 200 or 409, never 500 and never a double completion.
- **Waiting writers:** SQLite waits up to 10 seconds for a concurrent writer before answering 503.
- **SQL safety:** every value is passed as a `?` parameter. No user input is ever placed into SQL text.
- **Missing database:** the database file, its folder and all tables are recreated on start-up if they are missing. `/api/health` returns 503 if tables disappear while the server is running.

## Limitations
- Anyone who has a team's join code can join until the leader issues a new one, so leaders should share it only with their group.
- A leader who forgets a member's username can't look it up in PlastiTrack (there is deliberately no member list); they ask the member.
- The 3-member rule hides single results, but not everything: in a team of exactly 3, each member knows their own figure, so the average tells them the *sum* of the other two. When someone joins, leaves or saves a new week, the change in a team figure can also hint at that one person's data. These are limits of any small-group statistic.
- User ids are case-sensitive. The frontend integration should normalise them (for example, lowercase) before sending.
- The backend rejects quantities above 10 000 per item per week. The original frontend does not limit this, so the integration step should validate the same way or show the backend's error message.
- The API must be called from the same origin: open the page at `http://127.0.0.1:5000/`, not by double-clicking `index.html`. CORS is not enabled. When opened from disk, the calculator still works and the status bar shows how to start the server.
- Normal printing (Ctrl+P) prints the page you are viewing, without the navigation. Before the pages existed, it printed the whole site at once. The Sustainability Report is unaffected.
- On a shared computer, sign out when you finish: the session lasts 14 days otherwise.
- There is no way yet to delete a saved week.
- The Sustainability Report is created by your browser's print window ("Save as PDF"). The server does not create PDF files itself, so the exact look can differ slightly between browsers. It was tested in Chrome and Edge.
- The report is created only for the signed-in student, from their own records.
- All data is **self-entered**. Weekly quantities are not verified, so even "measured" footprints are estimates from what users report.
- Item weights and the 3.0 CO₂e factor are approximate project assumptions.
- One team per student; to switch, leave the current team and join another with its code.
- The Flask development server is meant for local use only.
