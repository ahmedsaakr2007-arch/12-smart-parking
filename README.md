# ParkSense

A smart parking garage in one app: drivers see which bays are free, reserve one ahead and pay from the phone, the attendant works the entry and exit lanes from a live map of the floors, and the manager sets the prices and watches the numbers.

Everything runs on the sample garage that ships with the app. Three views share one database: the driver app, the attendant console and the manager view. The booking, the ticket at the barrier and the bill at the exit are the same record, so a reserved bay is held on the map and the driver's ticket appears at the gate without anyone typing it in.

| Screenshot | What it shows |
| --- | --- |
| ![The driver home](docs/screenshots/01-driver-home.png) | The driver home: the ticket for the car inside now, live free counts for every level with what to do at its barrier, the next booking and recent visits. |
| ![Reserving a bay](docs/screenshots/02-reserve.png) | Reserving a bay: the car, the day, the arrival time and the length of stay first, then the free bays on each level to pick from, with the price on the right. |
| ![The live console](docs/screenshots/03-ops-console.png) | The attendant console: occupancy, entries and exits for the day, the entry and exit lanes, the live bay map floor by floor, who is arriving soon and every gate event. |
| ![The driver home at phone width](docs/screenshots/04-driver-home-phone.png) | The same driver home at 390 px: the level cards stack into blocks and the page keeps its width. |

The database that ships with the app is made-up sample data for a fictional garage: invented drivers, plates, bookings and gate events, and no real customers.

Money in this app is simulated. The wallet, the card and the gate payments are records in the sample database, and a top-up adds to the wallet without taking any real payment, because there is no payment processor behind it. Nothing here moves real money.

## What this demo does not protect

The API needs a token that the page carries, so another web page cannot drive the app, and the server refuses a request from another origin. That is not a sign-in. The app takes the signed-in person from the request itself, so anyone who can load the page can act as any of the sample users, the manager included, and the role checks only decide what that named person is allowed to do. It assumes one trusted person on a trusted local machine: it binds to 127.0.0.1, so only that machine can reach it, and everything in it is invented sample data. Binding to localhost limits who can connect; it is not authorization. A real deployment needs a real sign-in, which this demo deliberately does not have.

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

## Licence

MIT, in [LICENSE](LICENSE).
