# Plan (ParkSense, smart parking)

## Users
| User | What they do |
| --- | --- |
| Driver | Finds a bay, reserves and pays, pays the ticket, charges the EV, buys a permit, pays fines |
| Attendant | Runs entry and exit lanes, issues lost tickets, applies validations, writes fines and incidents, closes a cash shift |
| Garage manager | Watches occupancy and revenue, edits rates, event pricing, promo codes and permits |

## Look
From the real parking brands: SpotHero blue #135AFF with light blue #71BCFF (driver app and top bar), SKIDATA charcoal #1B1E21 with grey #71787D (operator sidebar), ParkMobile green #009D00 (free bays and success), ParkWhiz cyan #00A9E0 (info). Bay states: free green, occupied blue, reserved amber, out of service grey, EV teal. Dark mode uses lighter surfaces so the blue stays visible. Light backgrounds carry dark text, dark backgrounds light text.

## Rules (P1-P20)
- P1  the first 15 minutes are free; after that parking is billed in 15 minute blocks at the hourly rate of the vehicle kind
- P2  surge: at 85 % occupancy the rate rises 25 %, at 95 % it rises 50 %; an active event rule multiplies it again; the factor is locked at entry
- P3  the fee of one calendar day never passes the daily cap
- P4  a stay that begins after 20:00 and ends before 06:00 never passes the night cap
- P5  a driver with an active permit for that level and plate parks free on that level
- P6  a reservation holds its bay from 15 minutes before it starts to 30 minutes after; later it becomes a no-show and the booking fee is kept
- P7  a reservation is cancelled for free until 2 hours before it starts; later 50 % of its price is kept
- P8  a reservation is 30 minutes to 7 days long, cannot start in the past and cannot overlap another one on the same bay or the same vehicle
- P9  a bay only takes the vehicle it is made for: EV bays EVs, disabled bays holders of a disabled permit, motorcycle bays motorcycles, van bays vans
- P10 a plate can have one open session only (anti-passback) and the vehicle must fit the level height
- P11 a vehicle leaves only when the session is paid in full; after paying there are 15 minutes to reach the gate, later the extra time is billed
- P12 a lost ticket costs the lost-ticket fee or the computed fee, whichever is higher; only an attendant can issue it
- P13 a merchant validation gives free minutes (at most 180), once per session, before it expires
- P14 a promo code takes 5 to 50 % off a reservation while it is valid and has uses left
- P15 the wallet is topped up with 5 to 500 dollars, pays only up to its balance and receives refunds
- P16 EV charging needs an EV bay and a session; energy is billed per kWh and a charger left plugged in 10 minutes after it is done costs an idle fee per minute
- P17 a fine over 20 dollars can be waived by a manager only; three unpaid fines in 30 days block new reservations
- P18 staying more than 15 minutes after a reservation ended adds an overstay penalty
- P19 an out-of-service bay is never assigned; a level closes only when no vehicle is inside
- P20 a vehicle inside for more than 14 days opens an abandoned vehicle incident

## Data (24 tables)
settings, users, levels, bays, rates, rate_rules, vehicles, permits, promo_codes, reservations, sessions, validations, payments, wallet_tx, ev_chargers, ev_sessions, gates, gate_events, violations, incidents, shifts, waitlist, notifications, activity_log.

## Demo data
First run builds 118 people, 300 bays on 5 levels, about 1,680 sessions over 14 days, 176 reservations, 24 EV chargers, permits, promo codes, fines, incidents and shifts.

## Pages
Driver: Home, Find parking, Reserve, My bookings, Parked now, Wallet, My cars, Permits, Fines, Alerts. Attendant: Live console, Gates, Vehicles inside, EV chargers, Fines, Incidents, Waiting list, Shifts and cash, Validations. Manager: Dashboard, Reports, Rates, Event pricing, Promo codes, Permits, People, Activity, Settings.
