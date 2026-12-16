/* ParkSense web app, last part: the router for the driver app and the operator console.

   Nothing renders until there is a signed-in person. The session decides whether the
   sign-in screen or the app appears, and the person's role decides which side they get:
   a driver lands on the driver home, an attendant on the console, a manager on the
   dashboard. There is no picker and no switching sides. */
(function () {
  'use strict';
  var PS = window.PS, shellMode = '', timer = 0;
  function root() { return document.getElementById('root'); }
  function parts() { return (location.hash || '').replace(/^#\/?/, '').split('/'); }
  function home(role) { return role === 'driver' ? 'd/home' : role === 'manager' ? 'o/dashboard' : 'o/console'; }
  function route() {
    var p = parts(), r = root();
    clearInterval(timer);
    if (!PS.auth.session()) { shellMode = ''; PS.signInScreen(r); return; }
    if (!PS.me) { PS.enter(); return; }
    var mode = PS.me.role === 'driver' ? 'd' : 'o', land = home(PS.me.role);
    if (!p[0] || (p[0] === 'o' ? 'o' : 'd') !== mode) { location.hash = '#/' + land; return; }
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
