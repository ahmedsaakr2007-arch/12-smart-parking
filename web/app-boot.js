/* ParkSense web app, last part: the router for the gate, the driver app and the operator console. */
(function () {
  'use strict';
  var PS = window.PS, shellMode = '', timer = 0;
  function root() { return document.getElementById('root'); }
  function parts() { return (location.hash || '').replace(/^#\/?/, '').split('/'); }
  var HOME = {d: 'd/home', a: 'o/console', m: 'o/dashboard'};
  function route() {
    var p = parts(), r = root();
    clearInterval(timer);
    if (p[0] === 'gate' || (!p[0] && !localStorage.getItem('ps_mode')) || !PS.user()) { shellMode = ''; PS.gate(r); return; }
    if (!p[0]) { location.hash = '#/' + (HOME[localStorage.getItem('ps_mode')] || 'd/home'); return; }
    var mode = p[0] === 'o' ? 'o' : 'd';
    if (shellMode !== mode) { shellMode = mode; if (mode === 'o') PS.shellO(r); else PS.shellD(r); }
    var mount = document.getElementById('content');
    if (!mount) return;
    K.clear(mount); mount.classList.remove('enter'); void mount.offsetWidth; mount.classList.add('enter');
    var table = mode === 'o' ? PS.O : PS.D, dflt = mode === 'o' ? 'console' : 'home', name = p[1] || dflt;
    var fn = table[name] || table[dflt];
    PS.lookups().then(function () { try { fn(mount); } catch (e) { K.fail(e); } if (window.I18N) I18N.apply(); }).catch(K.fail);
    var cur = table[name] ? name : dflt;
    if (mode === 'o') PS.markO(cur); else PS.markD(cur);
    window.scrollTo(0, 0);
    if (window.I18N) I18N.apply();
    if (cur === 'console') timer = setInterval(function () { if (PS.live) PS.live(); }, 20000);
  }
  window.addEventListener('hashchange', route);
  K.refresh = route;
  function start() { route(); if (window.I18N) I18N.apply(); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
