/* ParkSense web app, part 4: the manager pages. */
(function () {
  'use strict';
  var h = K.h, PS = window.PS, O = PS.O, T = PS.T;
  function lbl(s) { return T(String(s).replace(/_/g, ' ')); }
  var PAL = ['#135AFF', '#009D00', '#E39A12', '#7B4BC4', '#0E9F8E', '#D9480F', '#71787D', '#00A9E0'];

  O.dashboard = function (m) {
    m.appendChild(PS.title(T('Dashboard'), T('How the garage is doing right now and over the last 14 days.')));
    PS.get('dashboard').then(function (d) {
      var k = d.kpi;
      m.appendChild(h('div', {class: 'kpis'}, [[T('Occupancy'), PS.n(k.occupancy) + ' %', k.inside + ' ' + T('vehicles inside'), '#135AFF'], [T('Revenue today'), PS.$(k.revenue_today), T('14 days') + ': ' + PS.$(k.revenue_14), '#009D00'], [T('Entries today'), PS.n(k.entries_today), T('average stay') + ' ' + k.avg_stay, '#00A9E0'], [T('No-show rate'), k.no_show + ' %', T('of finished bookings'), '#E39A12'], [T('EV energy today'), PS.n(k.ev_kwh, 1) + ' kWh', '', '#0E9F8E'], [T('Open fines'), PS.n(k.open_fines), PS.n(k.incidents) + ' ' + T('open incidents'), '#C42B1C'], [T('Active permits'), PS.n(k.permits), '', '#7B4BC4']].map(function (x) { return PS.kpi(x[0], x[1], x[2], x[3]); })));
      m.appendChild(h('div', {class: 'row', style: {marginBottom: '14px'}}, PS.surge(k.multiplier)));
      var days = d.trend.days.map(function (x) { return x.slice(5); });
      m.appendChild(h('div', {class: 'grid cols-2'},
        K.card(T('Revenue per day'), K.bars(d.trend.revenue.map(function (v, i) { return {label: days[i], value: v, color: '#135AFF'}; }))),
        K.card(T('Entries per day'), K.line(d.trend.entries.map(function (v, i) { return {label: days[i], value: v}; })))));
      var mx = Math.max.apply(null, d.hours.concat([1]));
      m.appendChild(h('div', {class: 'grid cols-2', style: {marginTop: '18px'}},
        K.card(T('Busiest hours (last 14 days)'), h('div', null, h('div', {class: 'hbars'}, d.hours.map(function (v, i) { return h('div', {title: i + ':00  ' + v, style: {height: Math.max(2, v / mx * 100) + '%'}}); })), h('div', {class: 'hlab'}, h('span', null, '0:00'), h('span', null, '6:00'), h('span', null, '12:00'), h('span', null, '18:00'), h('span', null, '23:00')))),
        K.card(T('Revenue by source'), h('div', null, K.donut(d.by_kind.map(function (r, i) { return {label: lbl(r.name), value: r.n, color: PAL[i % PAL.length]}; }), {center: '$' + PS.n(d.by_kind.reduce(function (a, r) { return a + r.n; }, 0))}), K.legend(d.by_kind.map(function (r, i) { return {label: lbl(r.name), value: PS.$(r.n), color: PAL[i % PAL.length]}; }))))));
      m.appendChild(h('div', {class: 'grid cols-2', style: {marginTop: '18px'}},
        K.card(T('Levels right now'), h('div', null, d.levels.map(function (l) { return h('div', {class: 'bar-row'}, h('span', null, l.code), h('div', {class: 'track'}, h('i', {style: {width: l.pct + '%', background: l.color}})), h('b', null, l.pct + ' %')); }))),
        K.card(T('Top customers (14 days)'), K.table({cols: [{key: 'name', label: T('Driver')}, {key: 'n', label: T('Payments')}, {key: 'spent', label: T('Spent'), render: function (r) { return PS.$(r.spent); }}], rows: d.top, pageSize: 6}))));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  O.reports = function (m) {
    m.appendChild(PS.title(T('Reports'), T('Last 30 days.'), K.btn(T('Download shifts CSV'), 'ghost', function () { PS.get('reports').then(function (r) { K.csv('shifts', ['name', 'starts', 'cash_start', 'cash_taken', 'cash_end', 'variance'], r.shifts.map(function (s) { return [s.name, s.starts, s.cash_start, s.cash_taken, s.cash_end, s.variance]; })); }); }, 'download')));
    PS.get('reports').then(function (r) {
      function bar(rows, c) { return PS.barRows(rows.map(function (x) { return {label: lbl(x.name), value: x.n, color: c}; })); }
      m.appendChild(h('div', {class: 'grid cols-3'},
        K.card(T('How long people stay'), bar(r.duration, '#135AFF')), K.card(T('Revenue by payment method'), PS.barRows(r.by_method.map(function (x, i) { return {label: lbl(x.name), value: x.n, color: PAL[i]}; }))), K.card(T('Visits by type'), bar(r.by_source, '#009D00')),
        K.card(T('Visits by level'), bar(r.levels, '#3A6EA5')), K.card(T('Fines by reason'), bar(r.violations, '#C42B1C')), K.card(T('Validations used by merchant'), bar(r.merchants, '#E39A12'))));
      m.appendChild(h('div', {class: 'grid cols-2', style: {marginTop: '18px'}},
        K.card(T('EV energy per day (kWh)'), r.ev.length ? K.bars(r.ev.map(function (x) { return {label: x.name.slice(5), value: x.n, color: '#0E9F8E'}; })) : h('p', {class: 'muted'}, T('No charging yet.'))),
        K.card(T('Permits ending in 14 days'), r.permits_due.length ? K.table({cols: [{key: 'name', label: T('Driver')}, {key: 'plate', label: T('Car'), render: function (x) { return PS.plate(x.plate); }}, {key: 'ends', label: T('Ends'), render: function (x) { return PS.day(x.ends); }}], rows: r.permits_due, pageSize: 6}) : h('p', {class: 'muted'}, T('None.')))));
      m.appendChild(h('div', {style: {height: '18px'}}));
      m.appendChild(K.card(T('Cash drawers, last shifts'), K.table({cols: [{key: 'starts', label: T('Start'), render: function (x) { return PS.stamp(x.starts); }}, {key: 'name', label: T('Attendant')}, {key: 'cash_taken', label: T('Cash taken'), render: function (x) { return PS.$(x.cash_taken); }}, {key: 'variance', label: T('Difference'), render: function (x) { return x.closed ? PS.$(x.variance) : '-'; }}], rows: r.shifts, pageSize: 6})));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  O.rates = function (m) {
    m.appendChild(PS.title(T('Rates'), T('Hourly price is billed in 15-minute blocks. The first 15 minutes are free. The daily cap and the night cap limit the bill.')));
    PS.get('rates').then(function (rows) {
      var inputs = {};
      function cell(r, f) { var i = K.input({type: 'number', step: '0.5', min: 0, value: r[f], 'aria-label': f}); inputs[r.id + f] = i; return i; }
      m.appendChild(K.card('', h('div', {class: 'stack'}, K.table({cols: [{key: 'vehicle_kind', label: T('Vehicle'), render: function (r) { return h('b', null, T({car: 'Car', motorcycle: 'Motorcycle', van: 'Van', ev: 'Electric car'}[r.vehicle_kind])); }}, {key: 'hourly', label: T('Per hour'), noSort: true, render: function (r) { return cell(r, 'hourly'); }}, {key: 'daily_cap', label: T('Daily cap'), noSort: true, render: function (r) { return cell(r, 'daily_cap'); }}, {key: 'night_cap', label: T('Night cap (8 pm to 6 am)'), noSort: true, render: function (r) { return cell(r, 'night_cap'); }}, {key: 'lost_ticket', label: T('Lost ticket'), noSort: true, render: function (r) { return cell(r, 'lost_ticket'); }}], rows: rows, pageSize: 10}),
        PS.isManager() ? K.btn(T('Save rates'), 'primary', function () { PS.post('rates/save', {rows: rows.map(function (r) { return {id: r.id, hourly: inputs[r.id + 'hourly'].value, daily_cap: inputs[r.id + 'daily_cap'].value, night_cap: inputs[r.id + 'night_cap'].value, lost_ticket: inputs[r.id + 'lost_ticket'].value}; })}).then(function () { PS.done(T('Rates saved')); }).catch(K.fail); }) : h('p', {class: 'muted'}, T('Only a manager can change rates.')))));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  O.rules = function (m) {
    m.appendChild(PS.title(T('Event pricing'), T('Busy-garage pricing and event days raise the hourly price by a multiplier.'), K.btn(T('New event'), 'primary', function () {
      var name = K.input({placeholder: T('Stadium concert')}), mult = K.input({type: 'number', step: '0.05', min: 1, max: 3, value: 1.5}), s = K.input({placeholder: '2026-12-05 18:00'}), e = K.input({placeholder: '2026-12-05 23:59'});
      var m2 = K.modal(T('New event'), h('div', {class: 'form-grid'}, K.field(T('Name'), name), K.field(T('Multiplier'), mult, T('1.0 to 3.0')), K.field(T('Starts'), s, 'YYYY-MM-DD HH:MM'), K.field(T('Ends'), e)), [K.btn(T('Save'), 'primary', function () { PS.post('rule/save', {name: name.value, multiplier: mult.value, starts: s.value, ends: e.value}).then(function () { m2.close(); PS.done(T('Event added')); }).catch(K.fail); })]);
    }, 'plus')));
    PS.get('rules').then(function (rows) {
      m.appendChild(K.card('', K.table({cols: [{key: 'name', label: T('Rule')}, {key: 'kind', label: T('Type'), render: function (r) { return K.badge(lbl(r.kind), r.kind === 'surge' ? 'warn' : 'info'); }}, {key: 'multiplier', label: T('Multiplier'), render: function (r) { return h('b', null, 'x' + r.multiplier); }}, {key: 'starts', label: T('When'), render: function (r) { return r.kind === 'surge' ? T('Above') + ' ' + r.threshold + ' % ' + T('full') : PS.stamp(r.starts) + ' - ' + PS.stamp(r.ends); }},
        {key: 'active', label: T('On'), noSort: true, render: function (r) { var c = h('input', {type: 'checkbox', 'aria-label': 'Active', onchange: function () { PS.post('rule/save', {id: r.id, active: c.checked}).then(function () { K.toast(T('Saved')); }).catch(function (e) { c.checked = !c.checked; K.fail(e); }); }}); c.checked = !!r.active; return c; }}], rows: rows, pageSize: 10})));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  O.promos = function (m) {
    m.appendChild(PS.title(T('Promo codes'), T('Percent off the parking part of a booking.'), K.btn(T('New code'), 'primary', function () {
      var code = K.input({style: {textTransform: 'uppercase'}, placeholder: 'NEWYEAR'}), pct = K.input({type: 'number', min: 5, max: 50, value: 15}), exp = K.input({type: 'date'}), max = K.input({type: 'number', value: 100}), note = K.input();
      var m2 = K.modal(T('New promo code'), h('div', {class: 'form-grid'}, K.field(T('Code'), code), K.field(T('Percent'), pct, T('5 to 50')), K.field(T('Expires'), exp), K.field(T('Max uses'), max), K.field(T('Note'), note)), [K.btn(T('Save'), 'primary', function () { PS.post('promo/save', {code: code.value, percent: pct.value, expires: exp.value, max_uses: max.value, note: note.value}).then(function () { m2.close(); PS.done(T('Code added')); }).catch(K.fail); })]);
    }, 'plus')));
    PS.get('promos').then(function (rows) {
      m.appendChild(K.card('', K.table({cols: [{key: 'code', label: T('Code'), render: function (r) { return h('b', null, r.code); }}, {key: 'percent', label: T('Off'), render: function (r) { return r.percent + ' %'; }}, {key: 'used', label: T('Used'), render: function (r) { return r.used + ' / ' + r.max_uses; }}, {key: 'expires', label: T('Expires'), render: function (r) { return PS.day(r.expires); }}, {key: 'note', label: T('Note')},
        {key: 'active', label: T('On'), noSort: true, render: function (r) { var c = h('input', {type: 'checkbox', 'aria-label': 'Active', onchange: function () { PS.post('promo/save', {id: r.id, active: c.checked}).then(function () { K.toast(T('Saved')); }).catch(function (e) { c.checked = !c.checked; K.fail(e); }); }}); c.checked = !!r.active; return c; }}], rows: rows, pageSize: 10})));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  O.permits = function (m) {
    m.appendChild(PS.title(T('Permits'), T('Monthly permits for Basement 1. A manager can suspend or restore one.')));
    PS.get('permits').then(function (rows) {
      m.appendChild(K.card('', K.table({cols: [{key: 'owner', label: T('Driver')}, {key: 'plate', label: T('Car'), render: function (r) { return PS.plate(r.plate); }}, {key: 'level', label: T('Level'), render: function (r) { return r.level || T('Any'); }}, {key: 'starts', label: T('From'), render: function (r) { return PS.day(r.starts); }}, {key: 'ends', label: T('Until'), render: function (r) { return PS.day(r.ends); }}, {key: 'price', label: T('Price'), render: function (r) { return PS.$(r.price); }}, {key: 'status', label: T('Status'), render: function (r) { return PS.state(r.status); }},
        {key: 'id', label: '', noSort: true, render: function (r) { if (!PS.isManager() || r.status === 'expired' || r.status === 'canceled') return null; var to = r.status === 'suspended' ? 'active' : 'suspended'; return K.btn(T(to === 'active' ? 'Restore' : 'Suspend'), 'ghost sm', function () { PS.post('permit/status', {id: r.id, status: to}).then(function () { PS.done(T('Updated')); }).catch(K.fail); }); }}], rows: rows, search: true, pageSize: 12})));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  O.people = function (m) {
    m.appendChild(PS.title(T('People'), T('Drivers and staff. Blocking stops new bookings.')));
    PS.get('people').then(function (rows) {
      m.appendChild(K.card('', K.table({cols: [{key: 'name', label: T('Name'), render: function (r) { return h('div', {class: 'cell'}, K.avatar(r.name, 30), h('div', null, h('b', null, r.name), h('small', null, r.email))); }}, {key: 'role', label: T('Role'), render: function (r) { return K.badge(T(r.role), r.role === 'driver' ? '' : 'info'); }}, {key: 'tier', label: T('Tier'), render: function (r) { return r.role === 'driver' ? T(r.tier) : ''; }}, {key: 'vehicles', label: T('Cars')}, {key: 'reservations', label: T('Bookings')}, {key: 'wallet', label: T('Wallet'), render: function (r) { return r.role === 'driver' ? PS.$(r.wallet) : ''; }},
        {key: 'blocked', label: T('Booking'), noSort: true, render: function (r) { if (r.role !== 'driver') return null; return K.btn(r.blocked ? T('Blocked, unblock') : T('Block'), r.blocked ? 'primary sm' : 'ghost sm', function (e) { e.stopPropagation(); PS.post('user/flag', {id: r.id, field: 'blocked', value: r.blocked ? 0 : 1}).then(function () { PS.done(T('Updated')); }).catch(K.fail); }); }},
        {key: 'auth_uid', label: T('Sign-in'), noSort: true, render: function (r) { return PS.isManager() ? K.btn(r.auth_uid ? T('Linked') : T('Not linked'), r.auth_uid ? 'soft sm' : 'ghost sm', function (e) { e.stopPropagation(); PS.signInLink(r); }) : (r.auth_uid ? K.badge(T('Linked'), 'ok') : K.badge(T('Not linked'), '')); }}], rows: rows, search: true, pageSize: 12})));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  /* Link a person to the sign-in identity the owner provisioned for them, or take it away.
     This writes one column on one row and nothing else: creating the identity itself needs
     a privileged key, which this app does not hold. */
  PS.signInLink = function (person) {
    if (!PS.isManager()) return;
    var field = K.input({placeholder: '00000000-0000-0000-0000-000000000000', value: person.auth_uid || '', dir: 'ltr'});
    var m = K.modal(T('Sign-in for') + ' ' + person.name, h('div', {class: 'stack'},
      h('p', {class: 'muted'}, T('Paste the sign-in id the owner created for this person. Creating the account itself is done on the owner\'s machine with the provisioning script, or in the Supabase dashboard.')),
      K.field(T('Sign-in id'), field, T('The account id from the dashboard or the provisioning script.'))),
      [K.btn(T('Close'), 'ghost', function () { m.close(); }),
       person.auth_uid ? K.btn(T('Remove the link'), 'danger', function () {
         PS.post('user/signin', {id: person.id, unlink: 1}).then(function () { m.close(); PS.done(T('Sign-in link removed')); }).catch(K.fail);
       }) : null,
       K.btn(T('Save'), 'primary', function () {
         PS.post('user/signin', {id: person.id, auth_uid: field.value.trim()}).then(function () { m.close(); PS.done(T('Sign-in link saved')); }).catch(K.fail);
       })]);
  };

  O.activity = function (m) {
    m.appendChild(PS.title(T('Activity'), T('Who did what, newest first.')));
    PS.get('activity').then(function (rows) { m.appendChild(K.card('', K.table({cols: [{key: 'at', label: T('When'), render: function (r) { return PS.stamp(r.at); }}, {key: 'actor', label: T('Who'), render: function (r) { return r.actor || '-'; }}, {key: 'action', label: T('Action')}, {key: 'subject', label: T('About')}, {key: 'detail', label: T('Detail')}], rows: rows, search: true, pageSize: 15}))); if (window.I18N) I18N.apply(); }).catch(K.fail);
  };

  O.settings = function (m) {
    m.appendChild(PS.title(T('Settings'), T('Garage name and the monthly permit price.')));
    PS.lookups().then(function (l) {
      var name = K.input({value: l.settings.garage_name}), price = K.input({type: 'number', value: l.settings.permit_price, min: 20, max: 1000});
      m.appendChild(K.card('', h('div', {class: 'stack', style: {maxWidth: '520px'}}, K.field(T('Garage name'), name), K.field(T('Monthly permit price'), price, T('20 to 1000 dollars.')), PS.isManager() ? K.btn(T('Save settings'), 'primary', function () { PS.post('settings/save', {garage_name: name.value, permit_price: price.value}).then(function () { PS.cache = null; PS.done(T('Settings saved')); }).catch(K.fail); }) : h('p', {class: 'muted'}, T('Only a manager can change settings.')))));
      m.appendChild(h('div', {style: {height: '16px'}}));
      m.appendChild(K.card(T('Business rules'), h('ul', {class: 'muted'}, ['P1 First 15 minutes free, then 15-minute blocks.', 'P2 Busy pricing above 85 % and 95 % full, plus event days.', 'P3 Daily cap per calendar day.', 'P4 Night cap for stays from 8 pm to 6 am.', 'P5 Permits park free on their level.', 'P6 A booking holds the bay from 15 minutes early to 15 minutes late.', 'P8 No double booking of a bay or a car.', 'P9 Bay kinds match the vehicle (EV, accessible, motorcycle, van).', 'P10 One car, one session, and the level height must fit.', 'P11 Pay first, then leave within 15 minutes.', 'P12 Lost ticket needs an ID check.', 'P15 Wallet top-up from $5 to $500.', 'P16 EV charging only in EV bays, idle fee after finishing.', 'P17 Three unpaid fines pause booking.', 'P20 Vehicles inside 14 days become an incident.'].map(function (x) { return h('li', null, T(x)); }))));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };
})();
