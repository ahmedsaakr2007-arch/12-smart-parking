# Demo script (about 6 minutes)

0. Before the client arrives: `python tools/check_signin.py --roster demo-accounts.json`. It
   signs both demo accounts in and fails loudly if either cannot, so you never find out in
   front of the client. If the project was paused, resume it in the dashboard first.
1. Run `python app.py`. Sign in as the demo driver: the account linked to Nadia Ismail, so
   the open ticket is yours from the first screen.
2. Home: live occupancy and your ticket. Find parking: open a level, filter EV bays, see free, occupied and reserved bays.
3. Reserve: pick a car, day, time and stay, choose a bay, try the code WELCOME10, pay. Cancel it later: free until 2 hours before (P7).
4. Parked now: live bill, pay with the wallet, start EV charging in an EV bay (P16).
5. Sign out (your name, top right, then **Sign out**) and sign in as the attendant with the
   open shift. Live console: let a plate in, see the bay map change. Try the same plate again: anti-passback blocks it (P10).
6. Exit lane: an unpaid ticket cannot leave (P11). Apply a validation code (P13), take cash, exit. Try a lost ticket (P12).
7. Fines: write a violation, then waive it. Incidents: log a stuck barrier. Waiting list: see drivers waiting for a full level.
8. Sign out and sign in as the manager, Layla Haddad: dashboard (occupancy, revenue, busiest hours), reports, edit a rate, turn on event pricing and watch the price multiplier (P2).
9. Change the language to Arabic to see the right-to-left layout, and the moon icon for dark mode.
