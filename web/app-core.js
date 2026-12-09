/* ParkSense web app, part 1: helpers, the gate, the driver app shell and the operator console shell. */
(function () {
  'use strict';
  var h = K.h;
  var PS = window.PS = {D: {}, O: {}};
  var I = K.registerIcon;
  I('grid', 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z');
  I('swap', 'M7 4L3 8l4 4M3 8h14M17 20l4-4-4-4M21 16H7');
  I('shield', 'M12 3l8 3v6c0 5-3.500 8-8 9-4.500-1-8-4-8-9V6z');
  I('alert', 'M12 3l10 18H2zM12 10v5M12 18h.01');
  I('bell', 'M6 17V11a6 6 0 0112 0v6l2 2H4zM10 21h4');
  I('flash', 'M13 2L4 14h7l-1 8 9-12h-7z');
  I('gate', 'M3 20V8M21 20V8M3 12h18M3 16h18M7 8v12M12 8v12M17 8v12');
  I('key', 'M14 8a4 4 0 11-3 6.500L4 21v-3l-1 0v-2h2v-2l3.500-3.500A4 4 0 0114 8zM16 8h.01');
  I('clock', 'M12 21a9 9 0 100-18 9 9 0 000 18zM12 7v5l3 2');
  I('cog', 'M12 15a3 3 0 100-6 3 3 0 000 6zM19 12l2-1-2-4-2 1a7 7 0 00-2-1l-.5-2h-4L10 7a7 7 0 00-2 1L6 7 4 11l2 1a7 7 0 000 2l-2 1 2 4 2-1a7 7 0 002 1l.5 2h4l.5-2a7 7 0 002-1l2 1 2-4-2-1a7 7 0 000-2z');
  I('layers', 'M12 3l9 5-9 5-9-5zM3 13l9 5 9-5M3 17l9 5 9-5');

  PS.user = function () { return parseInt(localStorage.getItem('ps_u') || '0', 10) || 0; };
  function qs(o) { return Object.keys(o).filter(function (k) { return o[k] !== '' && o[k] !== null && o[k] !== undefined && o[k] !== false; }).map(function (k) { return k + '=' + encodeURIComponent(o[k] === true ? 1 : o[k]); }).join('&'); }
  PS.get = function (path, params) { return K.api(path + '?' + qs(Object.assign({u: PS.user()}, params || {}))); };
  PS.post = function (path, body) { return K.api(path + '?' + qs({u: PS.user()}), body || {}); };
  PS.T = function (t) { return window.I18N && I18N.t ? I18N.t(t) : t; };
  PS.arg = function (i) { return decodeURIComponent((location.hash || '').replace(/^#\/?/, '').split('/')[i === undefined ? 2 : i] || ''); };
  PS.go = function (path) { location.hash = '#/' + path; };
  PS.done = function (msg) { if (msg) K.toast(msg); K.refresh(); };
  PS.me = null;
  function dd(s) { return new Date(String(s).length === 10 ? s + 'T00:00:00' : String(s).replace(' ', 'T').slice(0, 16)); }
  PS.stamp = function (s) { if (!s) return '-'; try { return dd(s).toLocaleString(K.locale(), {day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'}); } catch (e) { return s; } };
  PS.day = function (s) { if (!s) return '-'; try { return dd(s).toLocaleDateString(K.locale(), {day: 'numeric', month: 'short', year: 'numeric'}); } catch (e) { return s; } };
  PS.time = function (s) { if (!s) return '-'; try { return dd(s).toLocaleTimeString(K.locale(), {hour: 'numeric', minute: '2-digit'}); } catch (e) { return s; } };
  PS.ago = function (s) {
    var m = Math.round((Date.now() - dd(s).getTime()) / 60000);
    if (isNaN(m)) return '';
    if (m < 1) return PS.T('just now');
    if (m < 60) return m + PS.T('m ago');
    if (m < 1440) return Math.round(m / 60) + PS.T('h ago');
    return Math.round(m / 1440) + PS.T('d ago');
  };
  PS.n = function (v, d) { return K.num(v === null || v === undefined ? 0 : v, {maximumFractionDigits: d === undefined ? 0 : d}); };
  PS.$ = function (v) { return K.money(v || 0); };
  PS.title = function (t, sub, right) { return h('div', {class: 'page-title'}, h('div', null, h('h2', null, t), sub ? h('p', null, sub) : null), right || null); };
  PS.kpi = function (label, value, note, color, cls) { return h('div', {class: 'kpi', style: {'--kc': color || 'var(--accent)'}}, h('small', null, label), h('b', null, value), note ? h('em', {class: cls || ''}, note) : null); };
  PS.empty = function (icon, title, text) { return h('div', {style: {textAlign: 'center', padding: '30px 16px'}}, h('div', {style: {color: 'var(--muted)'}}, K.icon(icon, 40)), h('h3', null, title), h('p', {class: 'muted'}, text || '')); };
  PS.plate = function (p, big) { return h('span', {class: 'plate' + (big ? ' big' : ''), dir: 'ltr'}, p || '-'); };
  var STL = {open: 'Inside', paid: 'Paid, can leave', closed: 'Closed', lost: 'Lost ticket', booked: 'Booked', arrived: 'Arrived', completed: 'Completed', canceled: 'Canceled', no_show: 'No show', active: 'Active', expired: 'Expired', suspended: 'Suspended', in_progress: 'In progress', resolved: 'Resolved', waived: 'Waived', low: 'Low', medium: 'Medium', high: 'High'};
  PS.state = function (s) { return h('span', {class: 'st st-' + s}, PS.T(STL[s] || s)); };
  PS.KIND = {standard: 'Standard', ev: 'EV charging', disabled: 'Accessible', motorcycle: 'Motorcycle', compact: 'Compact', van: 'Van'};
  PS.kindTags = function (kinds) {
    var c = (PS.cache && PS.cache.kind_colors) || {};
    return h('div', {class: 'kinds'}, Object.keys(kinds || {}).filter(function (k) { return kinds[k] > 0 && k !== 'standard'; }).map(function (k) { return h('span', {style: {background: c[k] || '#3A6EA5'}}, kinds[k] + ' ' + PS.T(PS.KIND[k])); }));
  };
  PS.tabs = function (items, value, onPick) {
    var box = h('div', {class: 'tabs'});
    items.forEach(function (it) { var b = h('button', {type: 'button', class: String(it[0]) === String(value) ? 'on' : '', onclick: function () { K.$$('button', box).forEach(function (x) { x.classList.remove('on'); }); b.classList.add('on'); onPick(it[0]); }}, it[1]); box.appendChild(b); });
    return box;
  };
  PS.chips = function (items, value, onPick) {
    var box = h('div', {class: 'chips'});
    items.forEach(function (it) { var b = h('button', {type: 'button', class: 'chip' + (String(it[0]) === String(value) ? ' on' : ''), onclick: function () { K.$$('button', box).forEach(function (x) { x.classList.remove('on'); }); b.classList.add('on'); onPick(it[0]); }}, it[1]); box.appendChild(b); });
    return box;
  };
  PS.barRows = function (rows, color) {
    rows = rows.map(function (r) { return Array.isArray(r) ? {label: r[0], value: r[1]} : r; });
    var max = Math.max.apply(null, rows.map(function (r) { return r.value; }).concat([1]));
    return h('div', null, rows.map(function (r) { return h('div', {class: 'bar-row'}, h('span', {title: r.label}, r.label), h('div', {class: 'track'}, h('i', {style: {width: (100 * r.value / max) + '%', background: r.color || color || 'var(--accent)'}})), h('b', null, PS.n(r.value))); }));
  };
  PS.lookups = function () { return PS.cache ? Promise.resolve(PS.cache) : PS.get('lookups').then(function (l) { PS.cache = l; return l; }); };
  PS.isManager = function () { return !!(PS.me && PS.me.role === 'manager'); };
  PS.surge = function (m) { return h('span', {class: 'surge' + (m > 1 ? '' : ' calm')}, K.icon('flash', 14), m > 1 ? PS.T('Busy pricing') + ' x' + m : PS.T('Standard pricing')); };

  /* a bay map. bays: [{id,label,kind,view|state,plate?,since?}] */
  PS.bayMap = function (bays, o) {
    o = o || {};
    var kc = (PS.cache && PS.cache.kind_colors) || {};
    var box = h('div', {class: 'bays'});
    bays.forEach(function (b) {
      var st = b.view || b.state || 'free';
      var tip = b.label + ' - ' + PS.T(PS.KIND[b.kind] || b.kind) + (b.plate ? ' - ' + b.plate : '') + ' - ' + PS.T({free: 'Free', occupied: 'Occupied', reserved: 'Reserved', out_of_service: 'Out of service'}[st]);
      var cls = 'bay ' + st + (o.pickId === b.id ? ' pick' : '') + (o.dim && o.dim(b) ? ' dim' : '');
      var btn = h('button', {type: 'button', class: cls, title: tip, 'aria-label': tip, disabled: o.onPick ? null : true, onclick: o.onPick ? function () { o.onPick(b); } : null},
        b.kind !== 'standard' ? h('i', {class: 'k', style: {background: kc[b.kind] || '#3A6EA5'}}) : null,
        h('span', {class: 'num'}, b.label.split('-')[1] || b.label), b.plate ? h('small', {class: 'num'}, b.plate.slice(-4)) : null);
      box.appendChild(btn);
    });
    return box;
  };
  PS.mapLegend = function () {
    var kc = (PS.cache && PS.cache.kind_colors) || {};
    return h('div', {class: 'legend-row'},
      [['#009D00', 'Free'], ['#135AFF', 'Occupied'], ['#E39A12', 'Reserved'], ['#71787D', 'Out of service']].map(function (x) { return h('span', null, h('i', {style: {background: x[0]}}), PS.T(x[1])); }),
      ['ev', 'disabled', 'motorcycle', 'compact', 'van'].map(function (k) { return h('span', null, h('i', {style: {background: kc[k], borderRadius: '50%'}}), PS.T(PS.KIND[k])); }));
  };
  PS.levelCard = function (lv, on, onPick) {
    return h('button', {type: 'button', class: 'lvl' + (on ? ' on' : ''), style: {'--lc': lv.color}, onclick: onPick},
      h('div', {class: 'row between'}, h('b', null, lv.name), lv.open ? null : K.badge(PS.T('Closed'), 'bad')),
      h('div', {class: 'row between'}, h('span', {class: 'free-n'}, PS.n(lv.free)), h('small', null, PS.T('free of') + ' ' + PS.n(lv.usable))),
      h('div', {class: 'meter'}, h('i', {style: {width: lv.pct + '%'}})), PS.kindTags(lv.free_by_kind),
      h('small', null, PS.T('Height limit') + ' ' + lv.height_m + ' m'),
      lv.entry ? h('small', {class: 'entry-note'}, PS.T('At the barrier') + ': ' + lv.entry) : null);
  };
  /* pick a payment method, then run fn(method) */
  PS.payModal = function (title, amount, methods, fn, note) {
    var sel = methods[0];
    var chips = PS.chips(methods.map(function (m) { return [m, PS.T({card: 'Card', apple_pay: 'Apple Pay', wallet: 'Wallet', cash: 'Cash'}[m])]; }), sel, function (v) { sel = v; });
    var m = K.modal(title, h('div', {class: 'stack'}, h('div', {class: 'due'}, PS.$(amount)), note ? h('p', {class: 'muted'}, note) : null, h('div', null, h('div', {class: 'field-label'}, PS.T('Pay with')), chips)),
      [K.btn(PS.T('Cancel'), 'ghost', function () { m.close(); }), K.btn(PS.T('Pay') + ' ' + PS.$(amount), 'primary', function () { m.close(); fn(sel); })]);
  };
  PS.billBox = function (q) {
    var rows = [[PS.T('Time inside'), q.duration], [PS.T('Parking'), PS.$(q.parking)]];
    if (q.multiplier > 1) rows.push([PS.T('Busy pricing'), 'x' + q.multiplier]);
    if (q.free_minutes) rows.push([PS.T('Validation'), q.free_minutes + ' ' + PS.T('min free')]);
    if (q.overstay) rows.push([PS.T('Overstay fee'), PS.$(q.overstay)]);
    if (q.ev) rows.push([PS.T('EV charging'), PS.$(q.ev)]);
    rows.push([PS.T('Already paid'), PS.$(q.paid)]);
    return h('div', {class: 'bill'}, rows.map(function (r) { return h('div', {class: 'sumrow'}, h('span', null, r[0]), h('b', null, r[1])); }), h('div', {class: 'sumrow tot'}, h('span', null, PS.T('Due now')), h('span', null, PS.$(q.due))));
  };

  /* ------------------------------------------------------------ gate */
  var HOME = {d: 'd/home', a: 'o/console', m: 'o/dashboard'};
  PS.gate = function (root) {
    K.clear(root);
    function pick(mode) {
      PS.get('who').then(function (w) {
        var u = mode === 'd' ? w.drivers[0] : mode === 'm' ? (w.staff.filter(function (a) { return a.role === 'manager'; })[0] || w.staff[0]) : (w.staff.filter(function (a) { return a.role === 'attendant'; })[0] || w.staff[0]);
        localStorage.setItem('ps_u', u.id); localStorage.setItem('ps_mode', mode); PS.go(HOME[mode]);
      }).catch(K.fail);
    }
    var cols = ['#009D00', '#135AFF', '#E39A12', '#71787D'];
    root.appendChild(h('div', {class: 'gate'}, h('div', {class: 'gate-in'},
      h('div', {class: 'brand'}, h('span', {class: 'logo'}, 'P'), 'ParkSense'),
      h('div', {class: 'strip'}, ['Free', 'Occupied', 'Reserved', 'Out of service'].map(function (l, i) { return h('span', {style: {borderColor: cols[i]}}, l); })),
      h('h1', null, 'Find a bay. ', h('em', null, 'Park without the wait.')),
      h('p', {class: 'lead'}, 'A smart parking garage: drivers see live bays, reserve ahead and pay from the phone, attendants run the gates with a live map, and managers set the prices and watch the numbers.'),
      h('div', {class: 'faces'},
        h('button', {class: 'face f1', type: 'button', onclick: function () { pick('d'); }}, K.icon('car', 30), h('h2', null, 'I need to park'), h('p', null, 'Find a free bay, reserve one, pay for your stay, charge your EV.'), h('span', {class: 'go'}, 'Open the driver app', K.icon('chevr', 16))),
        h('button', {class: 'face f2', type: 'button', onclick: function () { pick('a'); }}, K.icon('gate', 30), h('h2', null, 'I work the gates'), h('p', null, 'Live bay map, entry and exit lanes, lost tickets, EV chargers, fines and incidents.'), h('span', {class: 'go'}, 'Open the attendant console', K.icon('chevr', 16))),
        h('button', {class: 'face f3', type: 'button', onclick: function () { pick('m'); }}, K.icon('chart', 30), h('h2', null, 'Garage manager'), h('p', null, 'Dashboard, reports, rates, event pricing, permits and people.'), h('span', {class: 'go'}, 'Open the manager view', K.icon('chevr', 16)))),
      h('div', {class: 'tools'}, K.langPicker(), K.themeButton()))));
    if (window.I18N) I18N.apply();
  };

  /* ------------------------------------------------------------ driver shell */
  var DNAV = [['home', 'grid', 'Home'], ['find', 'map', 'Find parking'], ['book', 'ticket', 'Reserve'], ['trips', 'clock', 'My bookings'], ['parked', 'car', 'Parked now'], ['wallet', 'wallet', 'Wallet'], ['cars', 'layers', 'My cars'], ['permits', 'key', 'Permits'], ['fines', 'alert', 'Fines']];
  PS.shellD = function (root) {
    K.clear(root);
    var nav = h('nav', null, DNAV.map(function (n) { return h('a', {href: '#/d/' + n[0], 'data-p': n[0]}, K.icon(n[1], 18), PS.T(n[2])); }));
    var who = h('button', {class: 'whoami', type: 'button', onclick: PS.switchUser}, K.avatar('?', 30), h('span', {id: 'who-name'}, ''));
    var bell = h('a', {class: 'icon-btn bellbtn', href: '#/d/alerts', title: 'Notifications', 'aria-label': 'Notifications'}, K.icon('bell', 18), h('span', {class: 'dotcount', id: 'bell', hidden: true}));
    root.appendChild(h('header', {class: 'dhead no-print'}, h('div', {class: 'dhead-in'}, h('a', {class: 'brandrow', href: '#/d/home'}, h('span', {class: 'logo'}, 'P'), 'ParkSense'), nav,
      h('div', {class: 'right'}, K.langPicker(), K.themeButton(), bell, who, h('a', {class: 'icon-btn', href: '#/gate', title: 'Switch side', 'aria-label': 'Switch side', onclick: function () { localStorage.removeItem('ps_mode'); }}, K.icon('swap', 18))))));
    root.appendChild(h('main', {class: 'dmain', id: 'content'}));
    PS.loadMe();
  };
  PS.loadMe = function () {
    return PS.get('who').then(function (w) {
      var all = w.staff.concat(w.drivers), me = all.filter(function (u) { return u.id === PS.user(); })[0] || all[0];
      if (!me) return;
      PS.me = me; if (me.id !== PS.user()) localStorage.setItem('ps_u', me.id);
      var n = document.getElementById('who-name'); if (n) n.textContent = me.name.split(' ')[0];
      var b = K.$('.whoami'); if (b && b.firstChild) b.replaceChild(K.avatar(me.name, 30), b.firstChild);
      K.$$('.mgr-only').forEach(function (el) { el.hidden = !PS.isManager(); });
      var wn = document.getElementById('sb-name'); if (wn) { wn.textContent = me.name; document.getElementById('sb-role').textContent = me.title || me.role; }
      PS.get('notifications').then(function (ns) { var c = ns.filter(function (x) { return !x.read; }).length; var el = document.getElementById('bell'); if (el) { el.textContent = c; el.hidden = !c; } var el2 = document.getElementById('cnt-alerts'); if (el2) { el2.textContent = c; el2.hidden = !c; } }).catch(function () {});
    }).catch(function () {});
  };
  PS.switchUser = function () {
    PS.get('who').then(function (w) {
      var ops = location.hash.indexOf('#/o') === 0, list = ops ? w.staff : w.drivers.slice(0, 24);
      var m = K.modal(PS.T('Who is signed in?'), h('div', {class: 'list', style: {maxHeight: '60vh', overflow: 'auto'}}, list.map(function (c) {
        return h('div', {class: 'item', style: {cursor: 'pointer'}, onclick: function () { localStorage.setItem('ps_u', c.id); m.close(); K.toast(PS.T('Switched person')); PS.cache = null; PS.loadMe(); K.refresh(); }},
          K.avatar(c.name, 34), h('div', {class: 'grow'}, h('b', null, c.name), h('small', null, c.title || PS.T(c.tier))), c.id === PS.user() ? K.badge(PS.T('Active'), 'ok') : null); })));
    }).catch(K.fail);
  };
  PS.markD = function (page) { K.$$('.dhead nav a').forEach(function (a) { a.classList.toggle('on', a.getAttribute('data-p') === page); }); };

  /* ------------------------------------------------------------ operator shell */
  var ONAV = [['console', 'grid', 'Live console'], ['gates', 'gate', 'Gates'], ['sessions', 'car', 'Vehicles inside'], ['chargers', 'flash', 'EV chargers'], ['fines', 'alert', 'Fines'], ['incidents', 'shield', 'Incidents'], ['waitlist', 'clock', 'Waiting list'], ['shifts', 'dollar', 'Shifts and cash'], ['validations', 'ticket', 'Validations']];
  var MNAV = [['dashboard', 'chart', 'Dashboard'], ['reports', 'list', 'Reports'], ['rates', 'dollar', 'Rates'], ['rules', 'flash', 'Event pricing'], ['promos', 'ticket', 'Promo codes'], ['permits', 'key', 'Permits'], ['people', 'users', 'People'], ['activity', 'clock', 'Activity'], ['settings', 'cog', 'Settings']];
  PS.shellO = function (root) {
    K.clear(root);
    var sb = h('aside', {class: 'osb no-print', id: 'osb'});
    function closeSb() { sb.classList.remove('open'); }
    sb.appendChild(h('div', {class: 'brandrow'}, h('span', {class: 'logo'}, 'P'), 'ParkSense'));
    sb.appendChild(h('button', {class: 'whoami', type: 'button', onclick: PS.switchUser}, K.avatar('?', 34), h('span', null, h('b', {id: 'sb-name'}, ''), h('small', {id: 'sb-role'}, ''))));
    var sbSearch = h('input', {type: 'search', class: 'sbsearch', placeholder: PS.T('Plate, ticket or booking'), 'aria-label': 'Search', onkeydown: function (e) { if (e.key === 'Enter' && sbSearch.value.trim()) PS.omni(sbSearch.value.trim()); }});
    sb.appendChild(h('div', {class: 'sbsearchbox'}, K.icon('search', 15), sbSearch));
    sb.appendChild(h('button', {class: 'btn primary newinc', type: 'button', onclick: function () { PS.newIncident(); }}, K.icon('plus', 16), PS.T('Log incident')));
    sb.appendChild(h('h6', null, PS.T('Operations')));
    ONAV.forEach(function (n) { sb.appendChild(h('a', {class: 'nav', href: '#/o/' + n[0], 'data-p': n[0], onclick: closeSb}, K.icon(n[1], 18), PS.T(n[2]))); });
    sb.appendChild(h('h6', {class: 'mgr-only', hidden: true}, PS.T('Management')));
    MNAV.forEach(function (n) { sb.appendChild(h('a', {class: 'nav mgr-only', hidden: true, href: '#/o/' + n[0], 'data-p': n[0], onclick: closeSb}, K.icon(n[1], 18), PS.T(n[2]))); });
    sb.appendChild(h('div', {class: 'sp'}));
    sb.appendChild(h('div', {class: 'sbtools'}, K.langPicker(), K.themeButton(), h('a', {class: 'icon-btn', href: '#/gate', title: 'Switch side', 'aria-label': 'Switch side', onclick: function () { localStorage.removeItem('ps_mode'); }}, K.icon('swap', 18))));
    root.appendChild(h('div', {class: 'obar no-print'}, h('button', {class: 'icon-btn', 'aria-label': 'Menu', type: 'button', onclick: function () { sb.classList.toggle('open'); }}, K.icon('menu', 22)), h('b', null, 'ParkSense')));
    root.appendChild(h('div', {class: 'oapp'}, sb, h('main', {class: 'omain', id: 'content'})));
    PS.loadMe();
  };
  PS.markO = function (page) { K.$$('#osb a.nav').forEach(function (a) { a.classList.toggle('on', a.getAttribute('data-p') === page); }); };

  PS.omni = function (q) {
    PS.get('search', {q: q}).then(function (r) {
      function sec(title, items, label, fn) { return items.length ? h('div', null, h('h4', null, title), h('div', {class: 'list'}, items.map(function (x) { return h('a', {class: 'item', href: '#', onclick: function (e) { e.preventDefault(); m.close(); fn(x); }}, h('div', {class: 'grow'}, h('b', null, label(x)))); }))) : null; }
      var m = K.modal(PS.T('Search') + ': ' + q, h('div', {class: 'stack'},
        sec(PS.T('Parking sessions'), r.sessions, function (x) { return x.ticket + '  ' + x.plate + '  (' + PS.T(x.status) + ')'; }, function (x) { PS.sessionModal(x.id); }),
        sec(PS.T('Bookings'), r.reservations, function (x) { return x.code + '  ' + x.plate + '  ' + PS.stamp(x.starts); }, function () { PS.go('o/sessions'); }),
        sec(PS.T('Vehicles'), r.vehicles, function (x) { return x.plate + '  ' + x.make + ' ' + x.model + (x.owner ? ' (' + x.owner + ')' : ''); }, function () { PS.go('o/sessions'); }),
        sec(PS.T('People'), r.people, function (x) { return x.name + ' (' + x.role + ')'; }, function () { PS.go('o/people'); }),
        !(r.sessions.length + r.reservations.length + r.vehicles.length + r.people.length) ? h('p', {class: 'muted'}, PS.T('Nothing found.')) : null), null, {wide: true});
    }).catch(K.fail);
  };
})();
