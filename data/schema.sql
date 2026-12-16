-- ParkSense: smart parking garage. 24 tables. Times are 'YYYY-MM-DD HH:MM' text (local), money is a REAL in dollars.
PRAGMA foreign_keys = OFF;
DROP TABLE IF EXISTS activity_log; DROP TABLE IF EXISTS notifications; DROP TABLE IF EXISTS waitlist; DROP TABLE IF EXISTS promo_codes;
DROP TABLE IF EXISTS validations; DROP TABLE IF EXISTS shifts; DROP TABLE IF EXISTS incidents; DROP TABLE IF EXISTS violations;
DROP TABLE IF EXISTS gate_events; DROP TABLE IF EXISTS gates; DROP TABLE IF EXISTS ev_sessions; DROP TABLE IF EXISTS ev_chargers;
DROP TABLE IF EXISTS wallet_tx; DROP TABLE IF EXISTS payments; DROP TABLE IF EXISTS sessions; DROP TABLE IF EXISTS reservations;
DROP TABLE IF EXISTS permits; DROP TABLE IF EXISTS vehicles; DROP TABLE IF EXISTS rate_rules; DROP TABLE IF EXISTS rates;
DROP TABLE IF EXISTS bays; DROP TABLE IF EXISTS levels; DROP TABLE IF EXISTS users; DROP TABLE IF EXISTS settings;
PRAGMA foreign_keys = ON;

CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE users (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL CHECK (role IN ('driver','attendant','manager')), title TEXT NOT NULL DEFAULT '',
  wallet REAL NOT NULL DEFAULT 0, disabled_permit INTEGER NOT NULL DEFAULT 0, blocked INTEGER NOT NULL DEFAULT 0,
  tier TEXT NOT NULL DEFAULT 'standard', joined TEXT NOT NULL DEFAULT '',
  auth_uid TEXT UNIQUE                                  -- the Supabase auth user this person signs in as (NULL: cannot sign in)
);

CREATE TABLE levels (
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, zone TEXT NOT NULL DEFAULT 'general',
  color TEXT NOT NULL DEFAULT '#135AFF', open INTEGER NOT NULL DEFAULT 1, height_m REAL NOT NULL DEFAULT 2.1,
  entry TEXT NOT NULL DEFAULT ''
);

CREATE TABLE bays (
  id INTEGER PRIMARY KEY, level_id INTEGER NOT NULL REFERENCES levels(id), label TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'standard' CHECK (kind IN ('standard','ev','disabled','motorcycle','compact','van')),
  state TEXT NOT NULL DEFAULT 'free' CHECK (state IN ('free','occupied','reserved','out_of_service')),
  sensor INTEGER NOT NULL DEFAULT 1, row_no INTEGER NOT NULL DEFAULT 0, col_no INTEGER NOT NULL DEFAULT 0,
  UNIQUE (level_id, label)
);

CREATE TABLE rates (
  id INTEGER PRIMARY KEY, vehicle_kind TEXT NOT NULL, hourly REAL NOT NULL, daily_cap REAL NOT NULL,
  night_cap REAL NOT NULL, lost_ticket REAL NOT NULL, UNIQUE (vehicle_kind)
);

CREATE TABLE rate_rules (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('surge','event','holiday')),
  threshold INTEGER NOT NULL DEFAULT 0, multiplier REAL NOT NULL DEFAULT 1, starts TEXT NOT NULL DEFAULT '', ends TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE vehicles (
  id INTEGER PRIMARY KEY, owner_id INTEGER REFERENCES users(id), plate TEXT NOT NULL UNIQUE, kind TEXT NOT NULL DEFAULT 'car',
  make TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '', ev INTEGER NOT NULL DEFAULT 0, height_m REAL NOT NULL DEFAULT 1.6
);

CREATE TABLE permits (
  id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id), vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  level_id INTEGER REFERENCES levels(id), kind TEXT NOT NULL DEFAULT 'monthly', starts TEXT NOT NULL, ends TEXT NOT NULL,
  price REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','expired','canceled','suspended'))
);

CREATE TABLE promo_codes (
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, percent INTEGER NOT NULL, expires TEXT NOT NULL, max_uses INTEGER NOT NULL DEFAULT 100,
  used INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE reservations (
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, customer_id INTEGER NOT NULL REFERENCES users(id), vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  bay_id INTEGER NOT NULL REFERENCES bays(id), starts TEXT NOT NULL, ends TEXT NOT NULL, price REAL NOT NULL DEFAULT 0, discount REAL NOT NULL DEFAULT 0,
  promo_id INTEGER REFERENCES promo_codes(id), status TEXT NOT NULL DEFAULT 'booked' CHECK (status IN ('booked','arrived','completed','canceled','no_show')),
  created TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE sessions (
  id INTEGER PRIMARY KEY, ticket TEXT NOT NULL UNIQUE, vehicle_id INTEGER REFERENCES vehicles(id), plate TEXT NOT NULL, bay_id INTEGER REFERENCES bays(id),
  source TEXT NOT NULL DEFAULT 'walkup' CHECK (source IN ('walkup','reservation','permit')), reservation_id INTEGER REFERENCES reservations(id), permit_id INTEGER REFERENCES permits(id),
  entry_at TEXT NOT NULL, exit_at TEXT NOT NULL DEFAULT '', multiplier REAL NOT NULL DEFAULT 1, fee REAL NOT NULL DEFAULT 0, paid REAL NOT NULL DEFAULT 0,
  paid_at TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','paid','closed','lost')), validation_id INTEGER REFERENCES validations(id),
  attendant_id INTEGER REFERENCES users(id), note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE validations (
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, merchant TEXT NOT NULL, free_minutes INTEGER NOT NULL DEFAULT 60, expires TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE payments (
  id INTEGER PRIMARY KEY, session_id INTEGER REFERENCES sessions(id), reservation_id INTEGER REFERENCES reservations(id), permit_id INTEGER REFERENCES permits(id),
  user_id INTEGER REFERENCES users(id), amount REAL NOT NULL, method TEXT NOT NULL CHECK (method IN ('card','wallet','cash','apple_pay')), kind TEXT NOT NULL DEFAULT 'parking',
  at TEXT NOT NULL, ref TEXT NOT NULL DEFAULT '', refunded REAL NOT NULL DEFAULT 0, attendant_id INTEGER REFERENCES users(id)
);

CREATE TABLE wallet_tx (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), amount REAL NOT NULL, kind TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', at TEXT NOT NULL, balance REAL NOT NULL DEFAULT 0
);

CREATE TABLE ev_chargers (
  id INTEGER PRIMARY KEY, bay_id INTEGER NOT NULL REFERENCES bays(id), label TEXT NOT NULL, kw REAL NOT NULL DEFAULT 7.4, status TEXT NOT NULL DEFAULT 'available' CHECK (status IN ('available','charging','idle','fault')), price_kwh REAL NOT NULL DEFAULT 0.35
);

CREATE TABLE ev_sessions (
  id INTEGER PRIMARY KEY, charger_id INTEGER NOT NULL REFERENCES ev_chargers(id), session_id INTEGER REFERENCES sessions(id), started TEXT NOT NULL,
  stopped TEXT NOT NULL DEFAULT '', kwh REAL NOT NULL DEFAULT 0, target_pct INTEGER NOT NULL DEFAULT 80, done_at TEXT NOT NULL DEFAULT '', cost REAL NOT NULL DEFAULT 0, idle_fee REAL NOT NULL DEFAULT 0
);

CREATE TABLE gates (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('entry','exit')), status TEXT NOT NULL DEFAULT 'online' CHECK (status IN ('online','offline','open_hold')), lane INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE gate_events (
  id INTEGER PRIMARY KEY, gate_id INTEGER NOT NULL REFERENCES gates(id), at TEXT NOT NULL, plate TEXT NOT NULL DEFAULT '', result TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', session_id INTEGER REFERENCES sessions(id)
);

CREATE TABLE violations (
  id INTEGER PRIMARY KEY, session_id INTEGER REFERENCES sessions(id), plate TEXT NOT NULL, kind TEXT NOT NULL, fine REAL NOT NULL DEFAULT 0, at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','paid','waived')), note TEXT NOT NULL DEFAULT '', attendant_id INTEGER REFERENCES users(id)
);

CREATE TABLE incidents (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, level_id INTEGER REFERENCES levels(id), bay_id INTEGER REFERENCES bays(id), reporter_id INTEGER REFERENCES users(id),
  severity TEXT NOT NULL DEFAULT 'low' CHECK (severity IN ('low','medium','high')), description TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','resolved')), opened TEXT NOT NULL, resolved TEXT NOT NULL DEFAULT ''
);

CREATE TABLE shifts (
  id INTEGER PRIMARY KEY, attendant_id INTEGER NOT NULL REFERENCES users(id), starts TEXT NOT NULL, ends TEXT NOT NULL, post TEXT NOT NULL DEFAULT 'Entry', cash_start REAL NOT NULL DEFAULT 0, cash_end REAL NOT NULL DEFAULT 0, closed INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE waitlist (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), vehicle_id INTEGER REFERENCES vehicles(id), level_id INTEGER REFERENCES levels(id), kind TEXT NOT NULL DEFAULT 'standard', created TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'waiting'
);

CREATE TABLE notifications (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', link TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE activity_log (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor_id INTEGER, action TEXT NOT NULL, subject TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX ix_sessions_plate ON sessions(plate, status);
CREATE INDEX ix_sessions_entry ON sessions(entry_at);
CREATE INDEX ix_res_bay ON reservations(bay_id, starts);
CREATE INDEX ix_bays_level ON bays(level_id, state);
