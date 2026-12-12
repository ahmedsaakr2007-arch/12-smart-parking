/* ParkSense web app, part 2: the driver app. */
(function () {
  'use strict';
  var h = K.h, PS = window.PS, D = PS.D, T = PS.T;

  function chargeCard(s) {
    var c = s.charger;
    if (!s.vev) return null;
    if (!c || !c.session) {
      if (s.bay_kind !== 'ev') return h('div', {class: 'alert info'}, K.icon('flash', 18), T('Your car can charge. Park in an EV bay (teal dot) to start.'));
      var tgt = K.select([[80, '80 %'], [90, '90 %'], [100, '100 %']], 80);
      return h('div', {class: 'ev-card'}, h('b', null, T('Charge your car')), h('div', {class: 'row'}, K.field(T('Charge up to'), tgt), K.btn(T('Start charging'), 'primary', function () { PS.post('charge/start', {id: s.id, target: tgt.value}).then(function () { PS.done(T('Charging started')); }).catch(K.fail); }, 'flash')));
    }
    var e = c.session, pct = Math.min(100, Math.round(20 + e.kwh / 60 * 100));
    return h('div', {class: 'ev-card'}, h('div', {class: 'row between'}, h('b', null, T('Charging') + ' ' + c.label), K.badge(e.done_at ? T('Finished, please unplug') : c.kw + ' kW', e.done_at ? 'warn' : 'ok')),
      h('div', {class: 'evbar'}, h('i', {style: {width: pct + '%'}})), h('div', {class: 'row between mini'}, h('span', null, PS.n(e.kwh, 1) + ' kWh, about ' + pct + ' %'), h('span', null, PS.$(e.cost) + (e.idle ? ' + ' + PS.$(e.idle) + ' ' + T('idle fee') : ''))),
      K.btn(T('Stop charging'), 'ghost', function () { PS.post('charge/stop', {id: e.id}).then(function () { PS.done(T('Charging stopped')); }).catch(K.fail); }));
  }
  function payBtn(s) {
    var q = s.quote;
    return K.btn(q.due > 0 ? T('Pay') + ' ' + PS.$(q.due) : T('Nothing to pay'), 'primary', function () {
      PS.payModal(T('Pay for parking'), q.due, ['card', 'apple_pay', 'wallet'], function (m) { PS.post('session/pay', {id: s.id, method: m}).then(function () { PS.done(T('Paid. You have 15 minutes to leave.')); }).catch(K.fail); }, T('After paying you have 15 minutes to drive out.'));
    }, 'wallet');
  }
  function ticketCard(s) {
    var q = s.quote;
    return h('div', {class: 'card'}, h('div', {class: 'row between'}, h('div', null, h('small', {class: 'mini'}, T('Ticket')), h('div', {class: 'tn'}, s.ticket)), PS.state(s.status)),
      h('div', {class: 'row', style: {margin: '10px 0'}}, PS.plate(s.plate, true), h('span', {class: 'badge info'}, s.level + ' / ' + s.bay), s.source === 'permit' ? K.badge(T('Permit'), 'ok') : s.source === 'reservation' ? K.badge(T('Booked'), 'ok') : null),
      h('p', {class: 'muted'}, T('In since') + ' ' + PS.stamp(s.entry_at) + (q.leave_by ? ' - ' + T('leave by') + ' ' + PS.time(q.leave_by) : '')), PS.billBox(q),
      h('div', {class: 'row', style: {marginTop: '12px'}}, q.due > 0 ? payBtn(s) : null), chargeCard(s) ? h('div', {style: {marginTop: '12px'}}, chargeCard(s)) : null);
  }

  D.home = function (m) {
    PS.get('driver/home').then(function (d) {
      var s = d.inside[0], hero;
      if (s) hero = h('div', {class: 'hero'}, h('div', null, h('h2', null, T('You are parked in') + ' ' + s.level + ' / ' + s.bay), h('p', null, T('In since') + ' ' + PS.stamp(s.entry_at) + ' - ' + s.quote.duration), h('div', {class: 'row', style: {marginTop: '12px'}}, s.quote.due > 0 ? h('button', {class: 'btn white', type: 'button', onclick: function () { PS.go('d/parked'); }}, T('Pay now')) : K.badge(T('Paid'), 'ok'), h('button', {class: 'btn line', type: 'button', onclick: function () { PS.go('d/parked'); }}, T('Open my ticket')))), h('div', {class: 'big'}, h('b', null, PS.$(s.quote.due)), h('small', null, T('due now'))));
      else hero = h('div', {class: 'hero'}, h('div', null, h('h2', null, T('Hello') + ', ' + d.user.name.split(' ')[0]), h('p', null, PS.n(d.occupancy, 0) + ' % ' + T('full right now') + '. ' + T('Reserve ahead to be sure of a bay.')), h('div', {class: 'row', style: {marginTop: '12px'}}, h('button', {class: 'btn white', type: 'button', onclick: function () { PS.go('d/book'); }}, T('Reserve a bay')), h('button', {class: 'btn line', type: 'button', onclick: function () { PS.go('d/find'); }}, T('See live bays')))), h('div', {class: 'big'}, h('b', null, PS.n(d.levels.reduce(function (a, l) { return a + l.free; }, 0))), h('small', null, T('free bays'))));
      m.appendChild(hero);
      m.appendChild(h('div', {class: 'row', style: {margin: '14px 0'}}, PS.surge(d.multiplier), d.user.blocked ? K.badge(T('Booking paused: unpaid fines'), 'bad') : null, h('span', {class: 'badge info'}, T('Wallet') + ' ' + PS.$(d.user.wallet)), K.badge(T(d.user.tier), d.user.tier === 'gold' ? 'warn' : '')));
      if (d.fines.length) m.appendChild(h('div', {class: 'alert bad'}, K.icon('alert', 18), d.fines.length + ' ' + T('unpaid fine(s)'), h('a', {href: '#/d/fines', style: {marginInlineStart: 'auto'}}, T('Pay now'))));
      m.appendChild(h('h3', {style: {margin: '16px 0 10px'}}, T('Live bays')));
      m.appendChild(h('div', {class: 'lvls'}, d.levels.map(function (lv) { return PS.levelCard(lv, false, function () { localStorage.setItem('ps_find', lv.id); PS.go('d/find'); }); })));
      m.appendChild(h('div', {class: 'grid cols-2', style: {marginTop: '18px'}},
        K.card(T('Upcoming bookings'), d.upcoming.length ? h('div', {class: 'list'}, d.upcoming.map(function (r) { return h('div', {class: 'item'}, h('div', {class: 'grow'}, h('b', null, r.level + ' / ' + r.bay + '  ' + r.code), h('small', null, PS.stamp(r.starts) + ' - ' + PS.time(r.ends))), PS.plate(r.plate)); })) : PS.empty('ticket', T('Nothing booked'), T('Reserve a bay and it is waiting for you.'))),
        K.card(T('Recent visits'), d.history.length ? h('div', {class: 'list'}, d.history.map(function (x) { return h('div', {class: 'item'}, h('div', {class: 'grow'}, h('b', null, x.level + ' / ' + x.bay), h('small', null, PS.stamp(x.entry_at) + ' - ' + x.duration)), h('b', null, PS.$(x.fee))); })) : PS.empty('car', T('No visits yet'), ''))));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  D.find = function (m) {
    var cur = parseInt(localStorage.getItem('ps_find') || '0', 10), kind = '';
    m.appendChild(PS.title(T('Find parking'), T('Live view from the bay sensors. Tap a free bay to reserve it.')));
    var mapBox = h('div');
    PS.get('levels').then(function (lv) {
      if (!cur || !lv.some(function (x) { return x.id === cur; })) cur = lv[0].id;
      var cards = h('div', {class: 'lvls'});
      function draw() {
        K.clear(cards); lv.forEach(function (l) { cards.appendChild(PS.levelCard(l, l.id === cur, function () { cur = l.id; localStorage.setItem('ps_find', cur); draw(); load(); })); });
      }
      function load() {
        K.clear(mapBox);
        PS.get('level/map', {id: cur}).then(function (r) {
          var kinds = [['', T('All')]].concat(['standard', 'ev', 'disabled', 'motorcycle', 'compact', 'van'].map(function (k) { return [k, T(PS.KIND[k])]; }));
          var holder = h('div');
          function paint() {
            K.clear(holder);
            holder.appendChild(PS.bayMap(r.bays, {dim: function (b) { return kind && b.kind !== kind; }, onPick: function (b) {
              var view = b.view;
              var m2 = K.modal(r.level.code + ' / ' + b.label, h('div', {class: 'stack'}, h('div', {class: 'row'}, PS.state(view === 'out_of_service' ? 'suspended' : view === 'occupied' ? 'open' : view === 'reserved' ? 'booked' : 'active'), K.badge(T(PS.KIND[b.kind]), 'info')),
                h('p', {class: 'muted'}, view === 'free' ? T('This bay is free right now.') : view === 'reserved' ? T('Held for a booking.') : view === 'occupied' ? T('Taken at the moment.') : T('This bay is out of service.')), b.next_res ? h('p', {class: 'mini'}, T('Next booking') + ': ' + PS.stamp(b.next_res)) : null),
                view === 'out_of_service' ? null : [K.btn(T('Reserve a bay like this'), 'primary', function () { m2.close(); PS.pref = {level: cur, bay: b.id, kind: b.kind}; PS.go('d/book'); })]);
            }}));
          }
          m2add(r, kinds, paint);
          function m2add(rr, ks, p) { mapBox.appendChild(K.card(rr.level.name, h('div', {class: 'stack'}, PS.chips(ks, kind, function (v) { kind = v; p(); }), holder, PS.mapLegend()), h('span', {class: 'mini'}, T('Height limit') + ' ' + rr.level.height_m + ' m'))); p(); }
          if (window.I18N) I18N.apply();
        }).catch(K.fail);
      }
      m.appendChild(cards); m.appendChild(h('div', {style: {height: '16px'}})); m.appendChild(mapBox); draw(); load();
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  D.book = function (m) {
    m.appendChild(PS.title(T('Reserve a bay'), T('Pick the time, then pick your bay from the map. You pay now and cancel free up to 2 hours before.')));
    Promise.all([PS.get('vehicles'), PS.get('levels')]).then(function (r) {
      var cars = r[0], levels = r[1], pref = PS.pref || {}; PS.pref = null;
      if (!cars.length) { m.appendChild(K.card('', PS.empty('car', T('Add a car first'), T('You need a registered vehicle to reserve.')), h('a', {class: 'btn primary', href: '#/d/cars'}, T('Add a car')))); return; }
      var now = new Date(Date.now() + 3600000); now.setMinutes(0, 0, 0);
      var pad = function (n) { return (n < 10 ? '0' : '') + n; };
      var veh = K.select(cars.map(function (c) { return [c.id, c.plate + ' - ' + (c.make || '') + ' ' + (c.model || '')]; }), cars[0].id);
      var date = K.input({type: 'date', value: K.iso(now), min: K.today()});
      var time = K.input({type: 'time', value: pad(now.getHours()) + ':00', step: 900});
      var dur = K.select([[1, '1 h'], [2, '2 h'], [3, '3 h'], [4, '4 h'], [6, '6 h'], [8, '8 h'], [12, '12 h']], 2);
      var lvl = K.select([[0, T('Any level')]].concat(levels.map(function (l) { return [l.id, l.name]; })), pref.level || 0);
      var promo = K.input({placeholder: 'WELCOME10', style: {textTransform: 'uppercase'}});
      var method = 'card', pick = pref.bay || 0, mapBox = h('div'), priceBox = h('div'), bays = [];
      /* The server tells us which bay kinds this car may take (P9), so the page offers
         only those and the list it asks for is the list the reservation will accept. */
      var kind = pref.kind || '', kinds = [], kindsBox = h('div');
      function carNow() { return cars.filter(function (c) { return String(c.id) === String(veh.value); })[0]; }
      function drawKinds() {
        var car = carNow() || {};
        kinds = car.kinds || [];
        if (kinds.indexOf(kind) < 0) kind = '';
        K.clear(kindsBox);
        kindsBox.appendChild(K.field(T('Bay'), PS.chips([['', T('All')]].concat(kinds.map(function (k) { return [k, T(PS.KIND[k] || k)]; })), kind, function (v) { kind = v; load(); })));
        if (window.I18N) I18N.apply();
      }
      function span() {
        var s = date.value + ' ' + time.value, e = new Date(s.replace(' ', 'T') + ':00'); e.setHours(e.getHours() + parseInt(dur.value, 10));
        return {starts: s, ends: e.getFullYear() + '-' + pad(e.getMonth() + 1) + '-' + pad(e.getDate()) + ' ' + pad(e.getHours()) + ':' + pad(e.getMinutes())};
      }
      function price() {
        K.clear(priceBox); if (!pick) { priceBox.appendChild(h('p', {class: 'muted'}, T('Pick a bay on the map to see the price.'))); return; }
        var sp = span();
        PS.get('reserve/price', {vehicle: veh.value, starts: sp.starts, ends: sp.ends, promo: promo.value.trim()}).then(function (p) {
          K.clear(priceBox);
          priceBox.appendChild(h('div', {class: 'bill'}, h('div', {class: 'sumrow'}, h('span', null, T('Parking')), h('b', null, PS.$(p.parking))), h('div', {class: 'sumrow'}, h('span', null, T('Booking fee')), h('b', null, PS.$(p.booking_fee))), p.discount ? h('div', {class: 'sumrow'}, h('span', null, T('Promo discount')), h('b', null, '-' + PS.$(p.discount))) : null, h('div', {class: 'sumrow tot'}, h('span', null, T('Total')), h('span', null, PS.$(p.total)))));
          priceBox.appendChild(h('div', {style: {margin: '10px 0'}}, PS.chips([['card', T('Card')], ['apple_pay', T('Apple Pay')], ['wallet', T('Wallet')]], method, function (v) { method = v; })));
          priceBox.appendChild(K.btn(T('Pay and reserve') + ' ' + PS.$(p.total), 'primary', function () {
            PS.post('reserve', {vehicle_id: veh.value, bay_id: pick, starts: sp.starts, ends: sp.ends, promo: promo.value.trim(), method: method}).then(function (r2) { K.toast(T('Reserved') + ' ' + r2.code); PS.go('d/trips'); }).catch(K.fail);
          }, 'ticket'));
          if (window.I18N) I18N.apply();
        }).catch(function (e) { K.clear(priceBox); priceBox.appendChild(h('div', {class: 'alert bad'}, K.icon('alert', 16), e.message)); });
      }
      function load() {
        var sp = span();
        PS.get('bays/available', {level: lvl.value, kind: kind, starts: sp.starts, ends: sp.ends, vehicle: veh.value}).then(function (b) {
          bays = b; if (!b.some(function (x) { return x.id === pick; })) pick = 0;
          K.clear(mapBox);
          if (!b.length) { mapBox.appendChild(PS.empty('map', T('No bay free for that time'), T('Try another time or level.'))); price(); return; }
          var byLevel = {}; b.forEach(function (x) { (byLevel[x.level] = byLevel[x.level] || []).push(x); });
          Object.keys(byLevel).forEach(function (code) { mapBox.appendChild(h('h4', {style: {margin: '10px 0 6px'}}, code + ' - ' + byLevel[code].length + ' ' + T('free'))); mapBox.appendChild(PS.bayMap(byLevel[code].map(function (x) { return Object.assign({}, x, {view: 'free'}); }), {pickId: pick, onPick: function (x) { pick = x.id; load2(); }})); });
          mapBox.appendChild(h('div', {style: {marginTop: '10px'}}, PS.mapLegend()));
          price(); if (window.I18N) I18N.apply();
        }).catch(function (e) { K.clear(mapBox); mapBox.appendChild(h('div', {class: 'alert bad'}, K.icon('alert', 16), e.message)); });
      }
      function load2() { K.clear(mapBox); var keep = pick; load(); pick = keep; }
      veh.onchange = function () { kind = ''; pick = 0; drawKinds(); load(); };
      [date, time, dur, lvl].forEach(function (el) { el.onchange = load; });
      promo.onchange = price;
      m.appendChild(h('div', {class: 'grid cols-main'},
        K.card(T('When and where'), h('div', {class: 'stack'}, h('div', {class: 'form-grid'}, K.field(T('Car'), veh), K.field(T('Day'), date), K.field(T('Arrive at'), time), K.field(T('Stay'), dur), K.field(T('Level'), lvl)), kindsBox, mapBox)),
        K.card(T('Your price'), h('div', {class: 'stack'}, K.field(T('Promo code'), promo), priceBox))));
      drawKinds(); load();
    }).catch(K.fail);
  };

  D.trips = function (m) {
    m.appendChild(PS.title(T('My bookings'), T('Free cancellation up to 2 hours before. Later cancellations keep the booking fee.'), K.btn(T('New booking'), 'primary', function () { PS.go('d/book'); }, 'plus')));
    var holder = h('div'), tab = 'upcoming';
    function load() {
      K.clear(holder);
      PS.get('reservations', {status: tab === 'upcoming' ? 'upcoming' : ''}).then(function (rows) {
        if (tab === 'past') rows = rows.filter(function (r) { return r.status !== 'booked'; });
        holder.appendChild(K.card('', K.table({cols: [{key: 'code', label: T('Code')}, {key: 'level', label: T('Bay'), render: function (r) { return r.level + ' / ' + r.bay; }}, {key: 'starts', label: T('From'), render: function (r) { return PS.stamp(r.starts); }}, {key: 'ends', label: T('Until'), render: function (r) { return PS.time(r.ends); }}, {key: 'plate', label: T('Car'), render: function (r) { return PS.plate(r.plate); }}, {key: 'price', label: T('Paid'), render: function (r) { return PS.$(r.price); }}, {key: 'status', label: T('Status'), render: function (r) { return PS.state(r.status); }},
          {key: 'id', label: '', noSort: true, render: function (r) { return r.status === 'booked' ? K.btn(T('Cancel'), 'ghost sm', function (e) { e.stopPropagation(); K.confirm(T('Cancel booking?'), r.cancel_fee ? T('The booking fee is kept') + ': ' + PS.$(r.cancel_fee) : T('You get everything back.'), T('Cancel booking'), function () { PS.post('reservation/cancel', {id: r.id}).then(function () { PS.done(T('Booking canceled')); }).catch(K.fail); }, true); }) : null; }}], rows: rows, pageSize: 10, empty: T('Nothing here yet.')})));
        if (window.I18N) I18N.apply();
      }).catch(K.fail);
    }
    m.appendChild(PS.tabs([['upcoming', T('Upcoming')], ['past', T('Past')]], tab, function (v) { tab = v; load(); })); m.appendChild(holder); load();
  };

  D.parked = function (m) {
    m.appendChild(PS.title(T('Parked now'), T('Your ticket, your bill and your charger.')));
    PS.get('driver/home').then(function (d) {
      if (!d.inside.length) m.appendChild(K.card('', PS.empty('car', T('Your car is not in the garage'), T('When you drive in, your ticket shows up here.'))));
      else m.appendChild(h('div', {class: 'grid cols-2'}, d.inside.map(ticketCard)));
      return PS.get('my/sessions');
    }).then(function (rows) {
      rows = rows.filter(function (r) { return r.status === 'closed'; });
      m.appendChild(h('h3', {style: {margin: '18px 0 10px'}}, T('Past visits')));
      m.appendChild(K.card('', K.table({cols: [{key: 'entry_at', label: T('In'), render: function (r) { return PS.stamp(r.entry_at); }}, {key: 'exit_at', label: T('Out'), render: function (r) { return PS.stamp(r.exit_at); }}, {key: 'level', label: T('Bay'), render: function (r) { return (r.level || '') + ' / ' + (r.bay || ''); }}, {key: 'duration', label: T('Time')}, {key: 'source', label: T('Type'), render: function (r) { return T({walkup: 'Walk-up', reservation: 'Booked', permit: 'Permit'}[r.source]); }}, {key: 'fee', label: T('Paid'), render: function (r) { return PS.$(r.fee); }}], rows: rows, pageSize: 8})));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  D.wallet = function (m) {
    m.appendChild(PS.title(T('Wallet'), T('Prepaid money for quick payments.')));
    PS.get('wallet').then(function (w) {
      var amt = K.input({type: 'number', min: 5, max: 500, value: 25});
      m.appendChild(h('div', {class: 'grid cols-main'}, K.card(T('History'), K.table({cols: [{key: 'at', label: T('When'), render: function (r) { return PS.stamp(r.at); }}, {key: 'note', label: T('What')}, {key: 'amount', label: T('Amount'), render: function (r) { return h('b', {style: {color: r.amount < 0 ? 'var(--bad-ink)' : 'var(--ok-ink)'}}, (r.amount > 0 ? '+' : '') + PS.$(r.amount)); }}, {key: 'balance', label: T('Balance'), render: function (r) { return PS.$(r.balance); }}], rows: w.tx, pageSize: 10})),
        h('div', {class: 'stack'}, h('div', {class: 'wallet'}, h('small', null, T('Balance')), h('b', null, PS.$(w.balance)), h('span', null, T('Pay for parking, bookings and permits'))),
          K.card(T('Top up'), h('div', {class: 'stack'}, PS.chips([[10, '$10'], [25, '$25'], [50, '$50'], [100, '$100']], 25, function (v) { amt.value = v; }), K.field(T('Amount'), amt, T('From $5 to $500, by card.')), K.btn(T('Add money'), 'primary', function () { PS.post('wallet/topup', {amount: amt.value}).then(function () { PS.done(T('Money added')); }).catch(K.fail); }, 'plus'))))));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  D.cars = function (m) {
    m.appendChild(PS.title(T('My cars'), T('Registered vehicles for bookings, permits and automatic plate reading.'), K.btn(T('Add a car'), 'primary', function () { addCar(); }, 'plus')));
    function addCar() {
      var plate = K.input({placeholder: 'ABC1234', style: {textTransform: 'uppercase'}}), make = K.input(), model = K.input(), color = K.input(), kind = K.select([['car', T('Car')], ['ev', T('Electric car')], ['motorcycle', T('Motorcycle')], ['van', T('Van')]], 'car');
      var m2 = K.modal(T('Add a car'), h('div', {class: 'form-grid'}, K.field(T('Plate'), plate), K.field(T('Type'), kind), K.field(T('Make'), make), K.field(T('Model'), model), K.field(T('Colour'), color)), [K.btn(T('Cancel'), 'ghost', function () { m2.close(); }), K.btn(T('Save'), 'primary', function () { PS.post('vehicle/add', {plate: plate.value, kind: kind.value, make: make.value, model: model.value, color: color.value}).then(function () { m2.close(); PS.done(T('Car added')); }).catch(K.fail); })]);
    }
    PS.get('vehicles').then(function (cars) {
      if (!cars.length) { m.appendChild(K.card('', PS.empty('car', T('No cars yet'), T('Add your first car.')))); return; }
      m.appendChild(h('div', {class: 'grid cols-3'}, cars.map(function (c) {
        return h('div', {class: 'card'}, h('div', {class: 'row between'}, PS.plate(c.plate, true), c.inside ? K.badge(T('Inside'), 'ok') : null), h('h3', {style: {margin: '10px 0 2px'}}, (c.make || '') + ' ' + (c.model || '')), h('p', {class: 'muted'}, (c.color || '') + ' - ' + T(c.ev ? 'Electric' : c.kind)),
          c.permit ? h('div', {class: 'alert ok', style: {marginTop: '10px'}}, K.icon('key', 16), T('Permit until') + ' ' + PS.day(c.permit.ends)) : null,
          h('div', {class: 'row', style: {marginTop: '10px'}}, K.btn(T('Remove'), 'ghost sm', function () { K.confirm(T('Remove this car?'), c.plate, T('Remove'), function () { PS.post('vehicle/remove', {id: c.id}).then(function () { PS.done(T('Removed')); }).catch(K.fail); }, true); })));
      })));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  D.permits = function (m) {
    m.appendChild(PS.title(T('Permits'), T('A monthly permit parks your car free in Basement 1.')));
    Promise.all([PS.get('permits/mine'), PS.get('vehicles'), PS.lookups()]).then(function (r) {
      var list = r[0], cars = r[1], price = parseFloat(r[2].settings.permit_price || '180');
      m.appendChild(h('div', {class: 'grid cols-main'}, K.card(T('My permits'), list.length ? K.table({cols: [{key: 'plate', label: T('Car'), render: function (x) { return PS.plate(x.plate); }}, {key: 'level', label: T('Level'), render: function (x) { return x.level || T('Any'); }}, {key: 'starts', label: T('From'), render: function (x) { return PS.day(x.starts); }}, {key: 'ends', label: T('Until'), render: function (x) { return PS.day(x.ends); }}, {key: 'price', label: T('Price'), render: function (x) { return PS.$(x.price); }}, {key: 'status', label: T('Status'), render: function (x) { return PS.state(x.status); }}], rows: list, pageSize: 8}) : PS.empty('key', T('No permit yet'), T('Buy one and skip the meter.'))),
        K.card(T('Buy a permit'), (function () {
          var car = K.select(cars.map(function (c) { return [c.id, c.plate]; }), cars[0] && cars[0].id), months = K.select([[1, '1 ' + T('month')], [3, '3 ' + T('months')], [6, '6 ' + T('months') + ' (-10 %)'], [12, '12 ' + T('months') + ' (-10 %)']], 1), cost = h('div', {class: 'due'}), meth = 'card';
          function up() { var n = parseInt(months.value, 10); cost.textContent = PS.$(price * n * (n >= 6 ? 0.9 : 1)); } months.onchange = up; up();
          return h('div', {class: 'stack'}, K.field(T('Car'), car), K.field(T('Length'), months), cost, PS.chips([['card', T('Card')], ['apple_pay', T('Apple Pay')], ['wallet', T('Wallet')]], meth, function (v) { meth = v; }), K.btn(T('Buy permit'), 'primary', function () { PS.post('permit/buy', {vehicle_id: car.value, months: months.value, level_id: 1, method: meth}).then(function () { PS.done(T('Permit active')); }).catch(K.fail); }, 'key'));
        })())));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  D.fines = function (m) {
    m.appendChild(PS.title(T('Fines'), T('Three unpaid fines in 30 days pause new bookings.')));
    PS.get('fines/mine').then(function (rows) {
      if (!rows.length) { m.appendChild(K.card('', PS.empty('check', T('No fines'), T('Thank you for parking well.')))); return; }
      m.appendChild(K.card('', K.table({cols: [{key: 'at', label: T('When'), render: function (r) { return PS.stamp(r.at); }}, {key: 'plate', label: T('Car'), render: function (r) { return PS.plate(r.plate); }}, {key: 'kind', label: T('Reason'), render: function (r) { return T(r.kind.replace(/_/g, ' ')); }}, {key: 'fine', label: T('Fine'), render: function (r) { return PS.$(r.fine); }}, {key: 'status', label: T('Status'), render: function (r) { return PS.state(r.status); }},
        {key: 'id', label: '', noSort: true, render: function (r) { return r.status === 'open' ? K.btn(T('Pay'), 'primary sm', function () { PS.payModal(T('Pay fine'), r.fine, ['card', 'apple_pay'], function (mt) { PS.post('fine/pay', {id: r.id, method: mt}).then(function () { PS.done(T('Fine paid')); }).catch(K.fail); }); }) : null; }}], rows: rows, pageSize: 10})));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };

  D.alerts = function (m) {
    m.appendChild(PS.title(T('Notifications'), '', K.btn(T('Mark all read'), 'ghost', function () { PS.post('notifications/read').then(function () { PS.done(); }).catch(K.fail); })));
    PS.get('notifications').then(function (rows) {
      m.appendChild(rows.length ? h('div', {class: 'list'}, rows.map(function (n) { return h('a', {class: 'item', href: '#/' + (n.link || 'd/home'), style: {opacity: n.read ? .75 : 1}}, K.icon('bell', 18), h('div', {class: 'grow'}, h('b', null, T(n.title)), h('small', null, n.body)), h('small', null, PS.ago(n.created)), n.read ? null : K.badge(T('New'), 'info')); })) : K.card('', PS.empty('bell', T('All quiet'), '')));
      if (window.I18N) I18N.apply();
    }).catch(K.fail);
  };
})();
