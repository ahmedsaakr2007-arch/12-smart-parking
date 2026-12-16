# ParkSense

A smart parking garage in one app: drivers see which bays are free, reserve one ahead and pay from the phone, the attendant works the entry and exit lanes from a live map of the floors, and the manager sets the prices and watches the numbers.

Everything runs on the sample garage that ships with the app, behind a sign-in: the owner creates the accounts, and a person's role decides which view they get. Three views share one database: the driver app, the attendant console and the manager view. The booking, the ticket at the barrier and the bill at the exit are the same record, so a reserved bay is held on the map and the driver's ticket appears at the gate without anyone typing it in.

| Screenshot | What it shows |
| --- | --- |
| ![The driver home](docs/screenshots/01-driver-home.png) | The driver home: the ticket for the car inside now, live free counts for every level with what to do at its barrier, the next booking and recent visits. |
| ![Reserving a bay](docs/screenshots/02-reserve.png) | Reserving a bay: the car, the day, the arrival time and the length of stay first, then the free bays on each level to pick from, with the price on the right. |
| ![The live console](docs/screenshots/03-ops-console.png) | The attendant console: occupancy, entries and exits for the day, the entry and exit lanes, the live bay map floor by floor, who is arriving soon and every gate event. |
| ![The driver home at phone width](docs/screenshots/04-driver-home-phone.png) | The same driver home at 390 px: the level cards stack into blocks and the page keeps its width. |

The database that ships with the app is made-up sample data for a fictional garage: invented drivers, plates, bookings and gate events, and no real customers.

Money in this app is simulated. The wallet, the card and the gate payments are records in the sample database, and a top-up adds to the wallet without taking any real payment, because there is no payment processor behind it. Nothing here moves real money.

## Sign-in

The app has a real sign-in. A person signs in with an email and password; the app asks
the Supabase project who that is, and every request from the page carries that session's
token. Who you are is decided by the project and never by the page: the verified identity
is mapped to a row in this app's own `users` table through `users.auth_uid`, and the role
on that row is what the existing role rules check. One account system, not two. There is
no sign-up screen: the owner creates the accounts.

Nothing about the project ships in this repository. The app reads it from the machine it
runs on:

| Setting | Where it comes from |
| --- | --- |
| `PS_SUPABASE_URL` | the environment, or a `parksense.env` file next to the database |
| `PS_SUPABASE_ANON_KEY` | the same. This key is public by design; it still does not go in the repo |
| `PS_SUPABASE_SERVICE_ROLE_KEY` | the environment only, and only for `tools/provision_accounts.py`. The app never reads it and cannot create accounts |

With the first two missing the app still starts, and the sign-in screen says that sign-in
is not set up on this machine instead of failing silently. The page is handed the project
URL and the public key when it is served, and the Content-Security-Policy lets the page
talk to that project and to nothing else.

A failed sign-in says "That email and password don't match." A service that cannot answer,
which is what a paused project looks like, says something different and says plainly that
the password was not checked. Those two are separate states on purpose.

### Creating the accounts (owner, once)

Either:

1. run `tools/provision_accounts.py` on your machine. It creates the accounts confirmed,
   so no email is sent, and links each one to a person in the database; or
2. add the user in the Supabase dashboard, confirm the address by hand, and then link it
   from the manager's **People** screen by pasting the account id.

```bash
export PS_SUPABASE_URL=...                 # not a secret
export PS_SUPABASE_ANON_KEY=...            # public key
export PS_SUPABASE_SERVICE_ROLE_KEY=...    # privileged: environment only, never a file
export PS_DEMO_PASSWORD_DRIVER='...'
export PS_DEMO_PASSWORD_STAFF='...'
python tools/provision_accounts.py --roster demo-accounts.json            # dry run, writes nothing
python tools/provision_accounts.py --roster demo-accounts.json --apply    # writes
```

`demo-accounts.example.json` shows the roster. Each entry names the person by `user_id`;
the script never picks that row by matching an email address. Running it again is safe:
an account that already exists is updated instead of being created twice, a link that is
already right is left alone, and the run stops without writing anything when it finds two
accounts for one address, a link that already points at a different identity, or a person
whose role is not the one the roster intends.

### Before a demo, and after a pause

A Free project pauses after about a week without use, and a paused project cannot sign
anyone in. The sign-in screen then says the service cannot be reached and that this is not
a wrong password, and the app stops there rather than letting anyone in. To wake it, open
the **ParkSense** project in the Supabase dashboard (its own account, `eu-central-1`) and
press **Resume**. Then check that the demo accounts really sign in:

```bash
python tools/check_signin.py --roster demo-accounts.json
```

That signs two accounts in from fresh browser profiles, as two different roles, and fails
loudly if either cannot. It also tries a wrong password and expects it to be refused, so a
green run means something. `--no-browser` skips the browser step when Playwright is not
installed, and still checks the rest.

If the service still will not work after resuming it, do not demo a bypass: show the
recorded walkthrough instead, labelled as a recording.

### What sign-in does not cover

The garage's data is still the sample data that ships with the app, and it still lives in
a SQLite file on the machine that runs it. Sign-in decides who may act; it does not encrypt
the database, and it does not put the app on a server. One garage, one machine. The
per-run page token and the origin check are still there as well, and they are still not a
substitute for the session.

---

## Desktop window

`python app.py` opens the app in a window of its own, never in a browser tab:

1. **pywebview** - a real desktop window (WebView2 on Windows). Install it once with
   `pip install pywebview`. The app still runs without it.
2. **Microsoft Edge or Google Chrome in app mode** - a window with no tabs and no
   address bar, used when pywebview is not installed.
3. **Your default browser** - the last resort, so the app always opens.

The server picks a free port every time, so all the projects can run at the same
time. Closing the window stops the server.

| Switch | What it does |
|---|---|
| `python app.py` | open the app window (the normal way) |
| `python app.py --browser` | use the default browser instead of a window |
| `python app.py --no-window` | serve only, open nothing (tests, servers) |
| `python app.py --check` | build everything and exit |

Building the .exe with auto-py-to-exe: **One File**, **Window Based**, Script
Location `app.py`, Additional Files `web` -> `web` and `data` -> `data`, an icon of your own
(this repository does not ship one), and in Advanced -> Hidden Imports add `webview`,
`webview.platforms.winforms`, `webview.platforms.edgechromium`, `clr` and
`clr_loader`. PyInstaller's bundled hooks then copy the WebView2 and .NET files
by themselves.

## Diagrams

The four design diagrams for the project, drawn before the build, are in `docs/`:

![Use case diagram](docs/01-use-case-diagram.png)
![Activity diagram](docs/02-activity-diagram.png)
![Sequence diagram](docs/03-sequence-diagram.png)
![Data flow diagram](docs/04-data-flow-diagram.png)
