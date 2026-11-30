/* ParkSense web app, part 3: the attendant console. */
(function () {
  'use strict';
  var h = K.h, PS = window.PS, O = PS.O, T = PS.T;
  function lbl(s) { return T(String(s).replace(/_/g, ' ')); }

  PS.sessionModal = function (sid) {
    PS.get('session', {id: sid}).then(function (s) {
      var q = s.quote, body = h('div', {class: 'stack'},
        h('div', {class: 'row between'}, h('div', {class: 'row'}, PS.plate(s.plate, true), PS.state(s.status)), h('span', {class: 'tn'}, s.ticket)),
        h('div', {class: 'row'}, K.badge((s.level || '-') + ' / ' + (s.bay || '-'), 'info'), K.badge(T({walkup: 'Walk-up', reservation: 'Booked', permit: 'Permit'}[s.source]), s.source === 'walkup' ? '' : 'ok'), s.owner ? K.badge(s.owner) : K.badge(T('Visitor')), s.make ? K.badge(s.make + ' ' + s.model) : null),
        h('p', {class: 'muted'}, T('In') + ' ' + PS.stamp(s.entry_at) + (s.exit_at ? ' - ' + T('Out') + ' ' + PS.stamp(s.exit_at) : '') + (s.note ? ' - ' + s.note : '')),
        PS.billBox(q),
        s.validation ? h('div', {class: 'alert ok'}, K.icon('ticket', 16), s.validation.merchant + ': ' + s.validation.free_minutes + ' ' + T('min free')) : null,
        s.payments.length ? h('div', null, h('h4', null, T('Payments')), s.payments.map(function (p) { return h('div', {class: 'sumrow'}, h('span', null, PS.stamp(p.at) + ' - ' + lbl(p.method) + ' (' + lbl(p.kind) + ')'), h('b', null, PS.$(p.amount))); })) : null);
      var acts = [];
      if (s.status === 'open' || s.status === 'paid') {
        acts.push(K.btn(T('Take payment'), 'primary', function () {
          PS.payModal(T('Take payment'), q.due, ['cash', 'card', 'apple_pay'].concat(s.owner ? ['wallet'] : []), function (mt) { PS.post('session/pay', {id: s.id, method: mt}).then(function () { m.close(); PS.done(T('Payment taken')); }).catch(K.fail); });
        }, 'wallet'));
        acts.push(K.btn(T('Stamp validation'), 'ghost', function () {
          var code = K.input({placeholder: 'V123456'});
          var m2 = K.modal(T('Stamp validation'), K.field(T('Validation code'), code), [K.btn(T('Apply'), 'primary', function () { PS.post('session/validate', {id: s.id, code: code.value}).then(function () { m2.close(); m.close(); PS.done(T('Validation applied')); }).catch(K.fail); })]);
        }, 'ticket'));
        acts.push(K.btn(T('Lost ticket'), 'ghost', function () { lostTicket(s.plate, m); }, 'alert'));
        acts.push(K.btn(T('Open exit gate'), 'ghost', function () { PS.post('gate/exit', {plate: s.plate}).then(function () { m.close(); PS.done(T('Vehicle left')); }).catch(K.fail); }, 'gate'));
      }
      var m = K.modal(T('Parking session'), body, acts, {wide: true});
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };
  function lostTicket(plate, parent) {
    var p = K.input({value: plate || '', style: {textTransform: 'uppercase'}}), note = K.input({placeholder: T('ID checked, for example driving licence number')}), meth = 'cash';
    var m = K.modal(T('Lost ticket'), h('div', {class: 'stack'}, h('p', {class: 'muted'}, T('The driver pays the flat lost-ticket fee or the real bill, whichever is higher. Check an ID first.')), K.field(T('Plate'), p), K.field(T('ID you checked'), note), PS.chips([['cash', T('Cash')], ['card', T('Card')]], 'cash', function (v) { meth = v; })),
      [K.btn(T('Charge and release'), 'primary', function () { PS.post('session/lost', {plate: p.value, note: note.value, method: meth}).then(function () { m.close(); if (parent) parent.close(); PS.done(T('Lost ticket charged')); }).catch(K.fail); })]);
  }
  PS.newIncident = function (pre) {
    pre = pre || {};
    PS.lookups().then(function (l) {
      var kind = K.select([['broken_light', T('Broken light')], ['spill', T('Spill')], ['damage', T('Car damage')], ['barrier', T('Barrier fault')], ['sensor', T('Sensor fault')], ['flood', T('Flooding')], ['security', T('Security')], ['other', T('Other')]], 'other');
      var lv = K.select(l.levels.map(function (x) { return [x.id, x.name]; }), pre.level || l.levels[0].id), sev = K.select([['low', T('Low')], ['medium', T('Medium')], ['high', T('High')]], 'low'), desc = K.textarea ? K.textarea() : h('textarea');
      var out = h('input', {type: 'checkbox'}), bayLabel = pre.bayLabel;
      var m = K.modal(T('Log an incident'), h('div', {class: 'stack'}, h('div', {class: 'form-grid'}, K.field(T('Type'), kind), K.field(T('Level'), lv), K.field(T('How serious'), sev)), K.field(T('What happened'), desc), pre.bay ? h('label', {class: 'row'}, out, T('Take bay') + ' ' + bayLabel + ' ' + T('out of service')) : null),
        [K.btn(T('Cancel'), 'ghost', function () { m.close(); }), K.btn(T('Save incident'), 'primary', function () { PS.post('incident/add', {kind: kind.value, level_id: lv.value, severity: sev.value, description: desc.value, bay_id: pre.bay || '', take_out: out.checked}).then(function () { m.close(); PS.done(T('Incident logged')); }).catch(K.fail); })]);
    });
  };

  /* ------------------------------------------------------------ console */
  O.console = function (m) {
    var cur = parseInt(localStorage.getItem('ps_olevel') || '0', 10), kpi = h('div', {class: 'kpis'}), mapBox = h('div'), side = h('div', {class: 'stack'}), tabsBox = h('div'), data = null;
    m.appendChild(PS.title(T('Live console'), T('Everything that happens at the gates and on the floors, updated every 20 seconds.')));
    m.appendChild(kpi);
    var plateIn = K.input({placeholder: 'ABC1234', style: {textTransform: 'uppercase'}, 'aria-label': 'Plate'}), kindIn = K.select([['car', T('Car')], ['ev', T('Electric')], ['motorcycle', T('Motorcycle')], ['van', T('Van')]], 'car'), gateIn = K.select([], ''), charge = h('input', {type: 'checkbox'}), access = h('input', {type: 'checkbox'});
    var plateOut = K.input({placeholder: T('Plate or ticket'), style: {textTransform: 'uppercase'}, 'aria-label': 'Plate or ticket'}), gateOut = K.select([], '');
    var lanes = h('div', {class: 'grid cols-2', style: {marginBottom: '18px'}},
      h('div', {class: 'lane', style: {'--lc': '#009D00'}}, h('h3', null, T('Entry lane')), h('div', {class: 'form-grid'}, K.field(T('Plate'), plateIn), K.field(T('Vehicle'), kindIn), K.field(T('Gate'), gateIn)), h('div', {class: 'row'}, h('label', {class: 'row'}, charge, T('Wants to charge')), h('label', {class: 'row'}, access, T('Accessible bay'))),
        K.btn(T('Let in'), 'primary', function () { PS.post('gate/entry', {plate: plateIn.value, kind: kindIn.value, gate_id: gateIn.value, charge: charge.checked, accessible: access.checked}).then(function (s) { plateIn.value = ''; K.toast(T('Bay') + ' ' + s.level + ' / ' + s.bay + ' - ' + T('ticket') + ' ' + s.ticket); load(); }).catch(K.fail); }, 'chevr')),
      h('div', {class: 'lane', style: {'--lc': '#135AFF'}}, h('h3', null, T('Exit lane')), h('div', {class: 'form-grid'}, K.field(T('Plate or ticket'), plateOut), K.field(T('Gate'), gateOut)),
        h('div', {class: 'row'}, K.btn(T('Check and let out'), 'primary', function () { PS.post('gate/exit', {plate: plateOut.value, gate_id: gateOut.value}).then(function (s) { plateOut.value = ''; K.toast(T('Out') + ': ' + s.plate); load(); }).catch(function (e) { K.fail(e); }); }, 'gate'), K.btn(T('Look up'), 'ghost', function () { PS.get('sessions', {q: plateOut.value, status: 'inside'}).then(function (r) { if (r.length) PS.sessionModal(r[0].id); else K.toast(T('Nothing inside with that plate or ticket'), 'error'); }).catch(K.fail); }, 'search'), K.btn(T('Lost ticket'), 'ghost', function () { lostTicket(plateOut.value); }, 'alert'))));
    m.appendChild(lanes);
    m.appendChild(h('div', {class: 'grid cols-main'}, K.card(T('Live bay map'), h('div', {class: 'stack'}, tabsBox, mapBox, PS.mapLegend())), side));
    function kp(d) {
      K.clear(kpi);
      [[T('Occupancy'), PS.n(d.occupancy) + ' %', d.inside + ' ' + T('inside'), '#135AFF'], [T('Entries today'), PS.n(d.entries), PS.n(d.exits) + ' ' + T('exits'), '#009D00'], [T('Waiting to pay'), PS.n(d.unpaid), T('open tickets'), '#E39A12'], [T('Fines open'), PS.n(d.fines), '', '#C42B1C'], [T('Incidents open'), PS.n(d.incidents), PS.n(d.waiting) + ' ' + T('on waiting list'), '#7B4BC4']].forEach(function (x) { kpi.appendChild(PS.kpi(x[0], x[1], x[2], x[3])); });
    }
    function drawMap() {
      K.clear(tabsBox); K.clear(mapBox);
      tabsBox.appendChild(PS.tabs(data.levels.map(function (l) { return [l.id, l.code + ' (' + l.free + ')']; }), cur, function (v) { cur = v; localStorage.setItem('ps_olevel', v); drawMap(); }));
      PS.get('level/map', {id: cur}).then(function (r) {
        var lv = data.levels.filter(function (x) { return x.id === cur; })[0];
        mapBox.appendChild(h('div', {class: 'row between', style: {marginBottom: '8px'}}, h('b', null, r.level.name), h('div', {class: 'row'}, PS.kindTags(lv.free_by_kind), K.btn(lv.open ? T('Close level') : T('Open level'), 'ghost sm', function () { PS.post('level/open', {id: cur, open: !lv.open}).then(function () { load(); }).catch(K.fail); }))));
        mapBox.appendChild(PS.bayMap(r.bays, {onPick: function (b) {
          if (b.session_id) { PS.sessionModal(b.session_id); return; }
          var acts = [];
          if (b.state === 'out_of_service') acts.push(K.btn(T('Put back in service'), 'primary', function () { PS.post('bay/state', {id: b.id, state: 'free'}).then(function () { m2.close(); load(); }).catch(K.fail); }));
          else { acts.push(K.btn(T('Take out of service'), 'ghost', function () { PS.post('bay/state', {id: b.id, state: 'out_of_service'}).then(function () { m2.close(); load(); }).catch(K.fail); })); acts.push(K.btn(T('Log incident'), 'ghost', function () { m2.close(); PS.newIncident({level: cur, bay: b.id, bayLabel: b.label}); })); }
          var m2 = K.modal(b.label, h('div', {class: 'stack'}, h('div', {class: 'row'}, PS.state(b.view === 'out_of_service' ? 'suspended' : b.view === 'occupied' ? 'open' : b.view === 'reserved' ? 'booked' : 'active'), K.badge(T(PS.KIND[b.kind]), 'info')), b.next_res ? h('p', {class: 'muted'}, T('Next booking') + ': ' + PS.stamp(b.next_res)) : null), acts);
        }}));
        if (window.I18N) I18N.apply();
      }).catch(K.fail);
    }
    function drawSide() {
      K.clear(side);
      side.appendChild(K.card(T('Arriving soon'), data.arrivals.length ? h('div', {class: 'list'}, data.arrivals.map(function (r) { return h('div', {class: 'item'}, h('div', {class: 'grow'}, h('b', null, r.level + ' / ' + r.bay), h('small', null, PS.time(r.starts) + ' - ' + r.customer)), PS.plate(r.plate)); })) : h('p', {class: 'muted'}, T('No bookings in the next 3 hours.'))));
      side.appendChild(K.card(T('Gate activity'), h('div', {class: 'list'}, data.events.slice(0, 7).map(function (e) { return h('div', {class: 'item'}, h('span', {class: 'led ' + (e.result === 'ok' ? 'online' : e.result === 'denied' ? 'offline' : 'open_hold'), style: {width: '10px', height: '10px', borderRadius: '50%'}}), h('div', {class: 'grow'}, h('b', null, e.plate || '-'), h('small', null, e.gate + ' - ' + lbl(e.reason || e.result))), h('small', null, PS.time(e.at))); }))));
      side.appendChild(K.card(T('EV chargers'), h('div', {class: 'row'}, ['charging', 'available', 'fault'].map(function (s) { return h('div', {class: 'tile'}, h('b', null, data.chargers.filter(function (c) { return c.status === s || (s === 'charging' && c.status === 'idle'); }).length), h('small', null, lbl(s))); }))));
    }
    function load() {
      return PS.get('console').then(function (d) {
        data = d; if (!cur || !d.levels.some(function (l) { return l.id === cur; })) cur = d.levels[0].id;
        kp(d); drawMap(); drawSide();
        [[gateIn, 'entry'], [gateOut, 'exit']].forEach(function (p) { var sel = p[0], keep = sel.value; K.clear(sel); d.gates.filter(function (g) { return g.kind === p[1]; }).forEach(function (g) { var o = h('option', {value: g.id}, g.name + (g.status === 'online' ? '' : ' (' + lbl(g.status) + ')')); if (g.status === 'offline') o.disabled = true; sel.appendChild(o); }); if (keep) sel.value = keep; });
        if (window.I18N) I18N.apply();
      }).catch(K.fail);
    }
    PS.live = load; load();
  };

  O.gates = function (m) {
    m.appendChild(PS.title(T('Gates'), T('Lane status and the last 80 gate events.')));
    PS.get('gates').then(function (d) {
      m.appendChild(h('div', {class: 'grid cols-3'}, d.gates.map(function (g) {
        var st = K.select([['online', T('Online')], ['offline', T('Offline')], ['open_hold', T('Held open')]], g.status); st.onchange = function () { PS.post('gate/set', {id: g.id, status: st.value}).then(function () { PS.done(T('Gate updated')); }).catch(K.fail); };
        return h('div', {class: 'gstat'}, h('span', {class: 'led ' + g.status}), h('div', {class: 'grow'}, h('b', null, g.name), h('small', null, g.today + ' ' + T('today') + ', ' + g.denied + ' ' + T('denied'))), st);
      })));
      m.appendChild(h('div', {style: {height: '16px'}}));
      m.appendChild(K.card(T('Gate events'), K.table({cols: [{key: 'at', label: T('When'), render: function (r) { return PS.stamp(r.at); }}, {key: 'gate', label: T('Gate')}, {key: 'plate', label: T('Plate'), render: function (r) { return r.plate ? PS.plate(r.plate) : '-'; }}, {key: 'result', label: T('Result'), render: function (r) { return K.badge(lbl(r.result), r.result === 'ok' ? 'ok' : r.result === 'denied' ? 'bad' : 'warn'); }}, {key: 'reason', label: T('Reason'), render: function (r) { return r.reason ? lbl(r.reason) : ''; }}], rows: d.events, search: true, pageSize: 12})));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  O.sessions = function (m) {
    var status = 'inside', q = '', holder = h('div');
    m.appendChild(PS.title(T('Vehicles'), T('Everything inside now and the history. Tap a row for the bill and actions.'), K.btn(T('Lost ticket'), 'ghost', function () { lostTicket(''); }, 'alert')));
    var search = K.input({type: 'search', placeholder: T('Plate or ticket'), 'aria-label': 'Search', style: {maxWidth: '260px'}});
    search.oninput = function () { q = search.value; load(); };
    m.appendChild(h('div', {class: 'row', style: {marginBottom: '12px'}}, PS.tabs([['inside', T('Inside now')], ['open', T('Unpaid')], ['paid', T('Paid')], ['closed', T('Left')]], status, function (v) { status = v; load(); }), search));
    m.appendChild(holder);
    function load() {
      PS.get('sessions', {status: status, q: q}).then(function (rows) {
        K.clear(holder);
        holder.appendChild(K.card(rows.length + ' ' + T('vehicles'), K.table({cols: [{key: 'ticket', label: T('Ticket')}, {key: 'plate', label: T('Plate'), render: function (r) { return PS.plate(r.plate); }}, {key: 'level', label: T('Bay'), render: function (r) { return (r.level || '-') + ' / ' + (r.bay || '-'); }}, {key: 'entry_at', label: T('In'), render: function (r) { return PS.stamp(r.entry_at); }}, {key: 'minutes', label: T('Time'), render: function (r) { return r.duration; }}, {key: 'source', label: T('Type'), render: function (r) { return T({walkup: 'Walk-up', reservation: 'Booked', permit: 'Permit'}[r.source]); }}, {key: 'due', label: T('Due'), render: function (r) { return r.status === 'closed' ? PS.$(r.fee) : h('b', null, PS.$(r.due)); }}, {key: 'status', label: T('Status'), render: function (r) { return PS.state(r.status); }}], rows: rows, pageSize: 14, onRow: function (r) { PS.sessionModal(r.id); }})));
        if (window.I18N) I18N.apply();
      }).catch(K.fail);
    }
    load();
  };

  O.chargers = function (m) {
    m.appendChild(PS.title(T('EV chargers'), T('Charging is billed per kWh. After the target is reached an idle fee starts after a grace period.')));
    PS.get('chargers').then(function (rows) {
      m.appendChild(h('div', {class: 'grid cols-3'}, rows.map(function (c) {
        var e = c.session, pct = e ? Math.min(100, Math.round(20 + e.kwh / 60 * 100)) : 0;
        return h('div', {class: 'ev-card', style: {borderInlineStartColor: c.status === 'fault' ? 'var(--bad)' : c.status === 'available' ? 'var(--free)' : 'var(--ev)'}}, h('div', {class: 'row between'}, h('b', null, c.label + '  ' + c.level + ' / ' + c.bay), K.badge(lbl(c.status), c.status === 'fault' ? 'bad' : c.status === 'available' ? 'ok' : c.status === 'idle' ? 'warn' : 'info')), h('small', {class: 'mini'}, c.kw + ' kW - ' + PS.$(c.price_kwh) + ' / kWh'),
          e ? [PS.plate(e.plate), h('div', {class: 'evbar'}, h('i', {style: {width: pct + '%'}})), h('div', {class: 'row between mini'}, h('span', null, PS.n(e.kwh, 1) + ' kWh, ' + pct + ' %'), h('b', null, PS.$(e.cost + e.idle))), K.btn(T('Stop'), 'ghost sm', function () { PS.post('charge/stop', {id: e.id}).then(function () { PS.done(T('Charging stopped')); }).catch(K.fail); })] : h('p', {class: 'muted'}, c.status === 'fault' ? T('Out of order') : T('Free to use')));
      })));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  O.fines = function (m) {
    var status = '', holder = h('div');
    var plate = K.input({placeholder: 'ABC1234', style: {textTransform: 'uppercase'}}), kind = K.select([['wrong_bay', T('Wrong bay type') + ' - $40'], ['no_ticket', T('No ticket') + ' - $25'], ['overstay', T('Overstay') + ' - $30'], ['blocking', T('Blocking a lane') + ' - $60'], ['ev_no_charge', T('Parked in EV bay, not charging') + ' - $35'], ['damage', T('Damage') + ' - $150']], 'wrong_bay');
    var amt = {wrong_bay: 40, no_ticket: 25, overstay: 30, blocking: 60, ev_no_charge: 35, damage: 150};
    m.appendChild(PS.title(T('Fines'), T('Issue a fine, take payment or waive it (waivers above $20 need a manager).')));
    m.appendChild(K.card(T('Issue a fine'), h('div', {class: 'row'}, K.field(T('Plate'), plate), K.field(T('Reason'), kind), K.btn(T('Issue fine'), 'primary', function () { PS.post('violation/add', {plate: plate.value, kind: kind.value, fine: amt[kind.value]}).then(function () { plate.value = ''; K.toast(T('Fine issued')); load(); }).catch(K.fail); }, 'alert'))));
    m.appendChild(h('div', {style: {height: '16px'}}));
    m.appendChild(PS.tabs([['', T('All')], ['open', T('Open')], ['paid', T('Paid')], ['waived', T('Waived')]], status, function (v) { status = v; load(); })); m.appendChild(holder);
    function load() {
      PS.get('violations', {status: status}).then(function (rows) {
        K.clear(holder);
        holder.appendChild(K.card('', K.table({cols: [{key: 'at', label: T('When'), render: function (r) { return PS.stamp(r.at); }}, {key: 'plate', label: T('Plate'), render: function (r) { return PS.plate(r.plate); }}, {key: 'kind', label: T('Reason'), render: function (r) { return lbl(r.kind); }}, {key: 'fine', label: T('Fine'), render: function (r) { return PS.$(r.fine); }}, {key: 'attendant', label: T('Issued by'), render: function (r) { return r.attendant || '-'; }}, {key: 'status', label: T('Status'), render: function (r) { return PS.state(r.status); }},
          {key: 'id', label: '', noSort: true, render: function (r) { return r.status !== 'open' ? null : h('div', {class: 'row'}, K.btn(T('Paid cash'), 'primary sm', function () { PS.post('violation/settle', {id: r.id, method: 'cash'}).then(function () { load(); }).catch(K.fail); }), K.btn(T('Waive'), 'ghost sm', function () { PS.post('violation/settle', {id: r.id, waive: true}).then(function () { load(); }).catch(K.fail); })); }}], rows: rows, search: true, pageSize: 12})));
        if (window.I18N) I18N.apply();
      }).catch(K.fail);
    }
    load();
  };

  O.incidents = function (m) {
    var status = '', holder = h('div');
    m.appendChild(PS.title(T('Incidents'), T('Spills, faults, damage and security issues.'), K.btn(T('Log incident'), 'primary', function () { PS.newIncident(); }, 'plus')));
    m.appendChild(PS.tabs([['', T('All')], ['open', T('Open')], ['in_progress', T('In progress')], ['resolved', T('Resolved')]], status, function (v) { status = v; load(); })); m.appendChild(holder);
    function load() {
      PS.get('incidents', {status: status}).then(function (rows) {
        K.clear(holder);
        holder.appendChild(K.card('', K.table({cols: [{key: 'opened', label: T('Opened'), render: function (r) { return PS.stamp(r.opened); }}, {key: 'kind', label: T('Type'), render: function (r) { return lbl(r.kind); }}, {key: 'description', label: T('What happened')}, {key: 'level', label: T('Level'), render: function (r) { return r.level || '-'; }}, {key: 'severity', label: T('Severity'), render: function (r) { return PS.state(r.severity); }}, {key: 'status', label: T('Status'), render: function (r) { return PS.state(r.status); }},
          {key: 'id', label: '', noSort: true, render: function (r) { var s = K.select([['open', T('Open')], ['in_progress', T('In progress')], ['resolved', T('Resolved')]], r.status); s.onchange = function () { PS.post('incident/status', {id: r.id, status: s.value}).then(function () { PS.done(T('Updated')); }).catch(K.fail); }; return s; }}], rows: rows, search: true, pageSize: 12})));
        if (window.I18N) I18N.apply();
      }).catch(K.fail);
    }
    load();
  };

  O.waitlist = function (m) {
    m.appendChild(PS.title(T('Waiting list'), T('Drivers waiting for a bay. The first one is notified when a matching bay frees up.')));
    PS.get('waitlist').then(function (rows) { m.appendChild(K.card('', rows.length ? K.table({cols: [{key: 'created', label: T('Since'), render: function (r) { return PS.ago(r.created); }}, {key: 'name', label: T('Driver'), render: function (r) { return r.name || '-'; }}, {key: 'plate', label: T('Car'), render: function (r) { return r.plate ? PS.plate(r.plate) : '-'; }}, {key: 'kind', label: T('Wants'), render: function (r) { return T(PS.KIND[r.kind] || r.kind); }}, {key: 'status', label: T('Status'), render: function (r) { return lbl(r.status); }}], rows: rows, pageSize: 10}) : PS.empty('clock', T('Nobody is waiting'), ''))); if (window.I18N) I18N.apply(); }).catch(K.fail);
  };

  O.shifts = function (m) {
    m.appendChild(PS.title(T('Shifts and cash'), T('Start a shift with the cash drawer, close it with the count. The system shows the difference.')));
    PS.get('shifts').then(function (rows) {
      var mine = rows.filter(function (s) { return !s.closed && s.attendant_id === PS.user(); })[0];
      var box;
      if (mine) { var cash = K.input({type: 'number', step: '0.01', value: ''}); box = K.card(T('Your shift is open'), h('div', {class: 'stack'}, h('p', {class: 'muted'}, T('Started') + ' ' + PS.stamp(mine.starts) + ' - ' + T('post') + ' ' + mine.post + ' - ' + T('drawer at start') + ' ' + PS.$(mine.cash_start) + ', ' + T('cash taken') + ' ' + PS.$(mine.cash_taken) + ', ' + T('expected') + ' ' + PS.$(mine.expected)), h('div', {class: 'row'}, K.field(T('Cash counted now'), cash), K.btn(T('Close shift'), 'primary', function () { PS.post('shift/close', {id: mine.id, cash: cash.value}).then(function (r) { K.toast(T('Difference') + ': ' + PS.$(r.variance)); PS.done(); }).catch(K.fail); })))); }
      else { var post = K.select([['Entry', T('Entry')], ['Exit', T('Exit')], ['Floors', T('Floors')]], 'Entry'), start = K.input({type: 'number', step: '0.01', value: 150}); box = K.card(T('Start your shift'), h('div', {class: 'row'}, K.field(T('Post'), post), K.field(T('Cash in drawer'), start), K.btn(T('Start shift'), 'primary', function () { PS.post('shift/start', {post: post.value, cash: start.value}).then(function () { PS.done(T('Shift started')); }).catch(K.fail); }))); }
      m.appendChild(box); m.appendChild(h('div', {style: {height: '16px'}}));
      m.appendChild(K.card(T('Recent shifts'), K.table({cols: [{key: 'starts', label: T('Start'), render: function (r) { return PS.stamp(r.starts); }}, {key: 'name', label: T('Attendant')}, {key: 'post', label: T('Post'), render: function (r) { return T(r.post); }}, {key: 'cash_start', label: T('Drawer'), render: function (r) { return PS.$(r.cash_start); }}, {key: 'cash_taken', label: T('Cash taken'), render: function (r) { return PS.$(r.cash_taken); }}, {key: 'cash_end', label: T('Counted'), render: function (r) { return r.closed ? PS.$(r.cash_end) : '-'; }}, {key: 'variance', label: T('Difference'), render: function (r) { return r.closed ? h('b', {style: {color: r.variance < 0 ? 'var(--bad-ink)' : r.variance > 0 ? 'var(--warn-ink)' : 'var(--ok-ink)'}}, PS.$(r.variance)) : K.badge(T('Open'), 'info'); }}], rows: rows, pageSize: 10})));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  O.validations = function (m) {
    m.appendChild(PS.title(T('Validations'), T('Shops and venues give these codes so customers park free for a while (up to 3 hours).')));
    PS.get('validations').then(function (rows) { m.appendChild(K.card('', K.table({cols: [{key: 'code', label: T('Code')}, {key: 'merchant', label: T('Merchant')}, {key: 'free_minutes', label: T('Free time'), render: function (r) { return r.free_minutes + ' ' + T('min'); }}, {key: 'expires', label: T('Expires'), render: function (r) { return PS.stamp(r.expires); }}, {key: 'used', label: T('Status'), render: function (r) { return r.used ? K.badge(T('Used'), '') : r.expires < new Date().toISOString().slice(0, 16).replace('T', ' ') ? K.badge(T('Expired'), 'bad') : K.badge(T('Valid'), 'ok'); }}], rows: rows, search: true, pageSize: 12}))); if (window.I18N) I18N.apply(); }).catch(K.fail);
  };
})();
