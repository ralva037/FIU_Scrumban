FIU SCRUMBAN BOARD  (Sprint 5 project data)
======================================

QUICK START (Windows)
  1. Double-click setup.bat   (creates a venv and installs requirements)
  2. Double-click run.bat (Mac/Linux: sh run.sh). Every start resets the project data
                              automatically, so each computer begins from the same board.
                              (starts the app on http://localhost:5000 and, optionally,
                               a Cloudflare tunnel - see config.yml)
  Or by hand:  pip install -r requirements.txt  &&  python app.py

The first launch creates scrumban.db and loads the real project: the 92 cards of Sprints 1-5
(SB-01 to SB-92, from Scrumban_tasks_Sprint1-5.xlsx) with about 10 weeks of history, so every
board and chart works immediately.  If you already have an older scrumban.db, run
python seed_data.py --reset once to replace its sample cards with the project cards.

HOW THE 92 CARDS ARE PLACED
  Sprints 1-4  closed: all 64 cards Done, with back-dated history for the charts and measures
  Sprint 5     active (adoption period and final wrap up, 28 cards): 2 Done, 4 In Progress (at its
               limit of 4), 3 In Review (over its limit of 2 after a logged manager override),
               2 Blocked (with reasons), 2 Ready to Start (below the order point, so the
               Planning Trigger shows) and 15 in the Backlog, including the final wrap-up
               cards SB-81 to SB-92
  Also shown   one overcommitted member (4 active cards, limit 3), a stalled card, comments,
               subtasks and partly checked Done checklists, 5 task-type/priority/class-of-service
               mixes, epics as swimlanes, 3 measures that pass, and one open critical issue that
               still keeps the sponsor gate closed
To start over by hand:  python seed_data.py --reset   (run.bat already does this on every start)

TEAM LOGINS  (username = first name, passwords are set in seed_data.py)
  daniel       Daniel De Varona, Team Leader/Documentation (Admin)
  masoud       Masoud Sadjadi, Product Owner (Product Owner role)  password masoud1234
  raul         Raul Alvarenga, Developer & Designer/Scrum Master (Admin role)
  christopher  Christopher Cifuentes, Developer/QA Tester (Admin)
  cristian     Cristian Vargas, Developer/Compliance (Admin)
  viewer       Read-only account (Viewer role)  password viewer1234
  testdev      Test Developer (Developer role)  password developer1234
  testview     Test Viewer (Viewer role)  password testview1234

ONLINE HOSTING (Render)
  render.yaml in this folder describes the service (web service, 1 GB disk, SECRET_KEY).
  Start command: gunicorn -w 1 --threads 100 app:app   (keep one worker: SQLite + live updates)
  Settings: SCRUMBAN_DB=/var/data/scrumban.db, SECRET_KEY (generated), optional ALLOWED_ORIGINS,
  optional PW_DANIEL / PW_MASOUD / PW_VIEWER / PW_TESTDEV / PW_TESTVIEW / PW_RAUL / PW_CHRISTOPHER / PW_CRISTIAN to replace the default passwords.

PAGE NAMES (plain words, with the technical term in brackets)
  Board (Kanban board) | Backlog (Product Backlog) | Sprints (Iterations)
  Team Meetings (Ceremonies: daily stand-up and retrospective) | Progress Charts (Flow Analytics)
  My Work (My View) | Team Overview (Coordinator) | Settings
  Work limit = WIP limit | Plan next tasks = replenishment meeting | Done checklist = Definition of Done

PROJECT LAYOUT
  app.py              UI routes + JSON API + live updates (Socket.IO)
  models.py           SQLAlchemy / SQLite schema
  scrumban_engine.py  WIP validation, order-point triggers, DoD gate, automation rules,
                      iteration rollover, cycle-time maths, permissions
  analytics.py        Plotly chart generators + KPI tiles
  measures.py         Sprint 5 success measures (weekly DAU, self-correction, lag)
  exports.py          CSV / JSON / PDF executive report + CSV import
  theme.py            FIU palette, CSS (light + dark), SVG logo + asset loader
  project_cards.py    the 92 project cards (from the spreadsheet)
  seed_data.py        loads the cards, sprints, history and sample activity
  templates/, static/ pages, JS, bundled plotly.js + socket.io (works offline)
  tests/              python tests/test_scrumban.py

FEATURES
  Board       Customisable columns (admin: add / rename / reorder / delete), hard & soft WIP
              limits, Bright Gold header at limit, flashing Magenta when over, manager override
              with logged reason, drag-and-drop + quick-move buttons, swimlanes (assignee,
              priority, epic, class of service), filters (search, assignee, priority, type,
              class of service, tag, blocked, aging > N days).
  Cards       ID, title, priority, type, assignee, due date, aging pill, subtask progress,
              DoD progress, T-shirt size, tags, comments, full audit trail.
  Planning    Order-point "Planning Trigger Alert" + replenishment meeting, stack-ranked
              backlog (no story points), 1-4 week iterations with goals and automatic rollover.
  DoD         Global + per-task-type templates copied to each card; a card cannot enter Done
              until its checklist is 100% checked.
  Ceremonies  Stand-up mode (member filter, blocked/aging highlight, 15-minute timer),
              retrospectives (Start/Stop/Continue or Went Well/Bottlenecks/Actions) that
              convert items into backlog cards.
  Automation  If-this-then-that rules (aging, all subtasks done, moved to column, WIP limit
              hit, due soon -> flag stale / notify / tag / set priority).
  Access      Role-based (Admin, Product Owner, Developer, Viewer) or Flat Team mode.
  Analytics   CFD, cycle/lead scatter with 50/85/95 percentile lines, throughput run chart,
              WIP aging, burnup, type donut, assignee workload, time-per-column, KPI tiles.
  Data        Export cards CSV, board+metrics JSON, branded PDF report, measures CSV;
              import tasks from CSV. Light "Crisp White" and dark "Navy" themes.

OFFICIAL FIU LOGO
  The app ships with a built-in stand-in FIU block logo. To use the official artwork, put
  these files in static/brand/ (the loader picks them up automatically):
     fiu-block-knockout.svg|png   (white strokes, for the dark blue header)
     fiu-block-positive.svg|png   (navy strokes, for white backgrounds)
     fiu-panther-knockout.svg|png / fiu-panther-positive.svg|png   (optional panther mark)

NOTE: the old skeleton.db is no longer used; the new schema lives in scrumban.db.


=====================================================================
WHAT WE BUILT ON  (credits for every outside piece)
=====================================================================
Format: piece, type, source, license, and how we used it.

  Flask                  Library. pypi.org/project/Flask. BSD-3-Clause.
                         Runs the web server, the pages and the sign in.
  Werkzeug               Library. pypi.org/project/Werkzeug. BSD-3-Clause.
                         Hashes and checks the passwords.
  Flask-SocketIO and     Libraries. pypi.org. MIT.
  simple-websocket       Send live updates so the board changes for everyone without refreshing.
  Socket.IO client       JavaScript file in static/vendor (socket.io.min.js). socket.io and
  (socket.io.min.js)     npmjs.com. MIT. Receives the live updates in the browser.
  SQLAlchemy             Library. pypi.org/project/SQLAlchemy. MIT.
                         Connects the program to the SQLite database that stores cards,
                         sprints, users and history.
  Plotly (plotly.js and  Library and JavaScript file in static/vendor (plotly.min.js).
  the Python package)    plotly.com and pypi.org/project/plotly. MIT.
                         Draws the charts on the Progress Charts page.
  ReportLab              Library. pypi.org/project/reportlab. BSD license.
                         Creates the PDF report.
  Waitress and Gunicorn  Libraries. pypi.org. Waitress uses ZPL 2.1 and Gunicorn uses MIT.
                         They run the program on a computer and on the Render host.
  Python and SQLite      Language and database. python.org. Python uses the PSF license and
                         SQLite is public domain. The whole program is written in Python and
                         the data is saved in SQLite.
  Cloudflare Tunnel      Tool. cloudflare.com. Apache 2.0. Used by run.bat to open the program
  (cloudflared)          through a web link during the presentation.
  Render                 Online hosting service. render.com. Service terms, not a code license.
                         Used to host the program online (render.yaml).
  FIU name and colors    Brand material. FIU brand guidelines. Not an open license. Used for
                         the colors and the page design. The logo in the program is a
                         stand-in that we drew ourselves.
  Written by our team    The pages, the board logic (work limits, planning alert, Done
                         checklist, automatic rules), the charts and success measures, the 92
                         project cards and the Scrumban tasks spreadsheet.

The same credits are on the project poster.  The licenses of the libraries ask us to keep
their copyright notices.

=====================================================================
AI USE
=====================================================================
We used an AI assistant, Microsoft Copilot, as a support tool. It helped with the
project data (the 92 cards, the sprints, the demo accounts and the automatic reset on start),
the presentation scripts and this README. The project poster was designed with Claude
(made by Anthropic). The same disclosure is on the poster. The team is responsible for
checking the final work.

=====================================================================
ISSUES WE FOUND IN OUR OWN PROJECT
=====================================================================
PRIVACY
  Issue:    The program saves names, usernames, comments, a history of every card change and a
            record of each login time. The Team Overview page also shows the workload of each
            person. run.bat opens a Cloudflare Tunnel, which makes the program reachable from
            the internet.
  Affects:  The team members and any future users.
  What to do: Use the tunnel only for demos and close it afterwards. Keep only the data the
            program needs. Keep the Team Overview limited to Admins and Product Owners. Delete
            old login records.

SECURITY
  Issue:    Passwords are stored as hashes, which is good. However, the default passwords (for
            example daniel1234) are written in seed_data.py and in this README. If the secret
            key is not set, the program uses a default key. The live update connection accepts
            any origin if ALLOWED_ORIGINS is not set. There is also no limit on failed login
            attempts.
  Affects:  All users, mostly the Admin accounts, which can change roles and settings.
  What to do: Set the password and SECRET_KEY environment variables before hosting online. Set
            ALLOWED_ORIGINS. Remove the passwords from this README. Add a limit on failed
            logins.

LEGAL
  Issue:    The program includes outside libraries such as Plotly and Socket.IO, and their
            licenses ask us to keep the copyright notices. The program also uses the FIU name
            and colors, and the official FIU logo is not included.
  Affects:  The team, and FIU as the owner of the brand.
  What to do: Keep the credits above with each license. Ask for permission before using the
            official FIU logo. Keep the stand-in logo marked as a stand-in.

FAIRNESS AND HARM
  Issue:    The Team Overview, the workload table and the "over its limit" warning show how
            many cards each person has and which cards are stuck. A manager could use this to
            judge people without context, for example someone who has blocked cards that are
            not their fault. Also, the open serious problem "Weekly export stops when a card
            has no assignee" means cards with no owner can be left out of reports.
  Affects:  Team members, especially those with blocked or overdue cards, and cards that have
            no owner.
  What to do: Show the blocked reason next to every stuck card. Explain that the numbers are
            for planning, not for grading people. Fix the export problem before the showcase.

=====================================================================
ONE DECISION, ONE CODE
=====================================================================
Decision:   Who can see the Team Overview and Settings pages. The Team Overview shows the
            workload of each person, and Settings can change roles and rules.
Clause:     ACM Code of Ethics 1.6, Respect privacy.
Options:    1. Let every user see every page (Flat Team mode). Simple and open, but everyone
               could see the personal workload data and change settings.
            2. Use roles. Only Admins and Product Owners see the Team Overview, only Admins see
               Settings, and Viewers can only read the board.
            3. Remove the workload by person completely. This protects privacy the most, but
               the Product Owner could not find overloaded people or stuck work.
Chosen:     Option 2. Clause 1.6 says to use personal information only for the purpose it was
            collected for and to limit access to it. Workload data is collected to plan work,
            so only the people who plan work should see it. Developers and Viewers do not need
            it. Option 2 keeps the data useful and limits who can see it. The program does this
            now: the testdev and testview accounts do not have the Team Overview or Settings
            menus.
