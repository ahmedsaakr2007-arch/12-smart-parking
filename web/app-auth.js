/* ParkSense sign-in: the screen, the session, and the one rule that decides whether a
   failure is a wrong password or a service that cannot answer.

   The project URL and the public anon key arrive in the page from the server
   (window.PS_SUPABASE), which reads them from the machine's environment. No
   privileged key is ever in this page, and the app cannot create accounts. */
(function () {
  'use strict';
  var h = K.h, PS = window.PS, KEY = 'ps_session';
  var CFG = window.PS_SUPABASE || null;
  var auth = PS.auth = {};
  var typed = {email: '', password: ''};

  /* ---------------------------------------------------------------- the session */
  function read() {
    try { var s = JSON.parse(localStorage.getItem(KEY) || 'null'); return s && s.access ? s : null; }
    catch (e) { return null; }
  }
  function write(s) { try { localStorage.setItem(KEY, JSON.stringify(s)); } catch (e) {} }

  auth.configured = !!CFG;
  auth.session = read;
  auth.token = function () { var s = read(); return s ? s.access : ''; };

  /* Forget everything this browser held. The server drops its copy too. */
  auth.clear = function () {
    try { localStorage.removeItem(KEY); } catch (e) {}
    PS.me = null; PS.cache = null;
  };
  auth.signOut = function () {
    var s = read();
    if (s && s.access) { PS.post('signout', {}).catch(function () {}); }
    auth.clear();
  };

  /* ---------------------------------------------------------------- the project */
  /* Two numbers, both in milliseconds: how long the page waits on the project's auth
     endpoints, and how long it waits on the app's own API. The first matches the ten
     seconds the server itself allows when it validates a token, so a paused project fails
     the same way in both places instead of hanging. */
  auth.PROJECT_TIMEOUT_MS = 10000;
  auth.API_TIMEOUT_MS = 15000;

  function post(grant, body) {
    var url = String(CFG.url).replace(/\/+$/, '') + '/auth/v1/token?grant_type=' + grant;
    var ctl = new AbortController();
    var timer = setTimeout(function () { ctl.abort(); }, auth.PROJECT_TIMEOUT_MS);
    return fetch(url, {
      method: 'POST',
      signal: ctl.signal,
      headers: {'Content-Type': 'application/json', apikey: CFG.anonKey},
      body: JSON.stringify(body)
    }).then(function (r) {
      clearTimeout(timer);
      return r.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
        return {status: r.status, data: data};
      });
    }, function (err) {
      clearTimeout(timer);
      throw err;
    });
  }

  /* The rule, in one place: only an explicit answer from the service is a failed
     sign-in. A request that got no answer at all, a paused project, a rate limit and a
     broken project are all "unavailable", and are never shown as a wrong password. */
  auth.classify = function (answer) {
    if (!answer) return 'unavailable';
    var data = answer.data || {};
    var code = String(data.error_code || data.error || data.code || '');
    if (answer.status === 200 && data.access_token) return 'ok';
    if (answer.status === 429) return 'rate';
    if (/email_not_confirmed/i.test(code)) return 'unconfirmed';
    if (answer.status === 400 || answer.status === 401 || answer.status === 403) {
      return /invalid_grant|invalid_credentials|invalid login|user_not_found/i.test(code) ? 'bad' : 'unavailable';
    }
    return 'unavailable';
  };

  auth.signIn = function (email, password) {
    if (!CFG) return Promise.resolve({state: 'unconfigured'});
    return post('password', {email: email, password: password}).then(function (answer) {
      var state = auth.classify(answer);
      if (state !== 'ok') return {state: state};
      var d = answer.data;
      write({access: d.access_token, refresh: d.refresh_token || '', expires_in: d.expires_in || 3600, at: Date.now()});
      return {state: 'ok'};
    }).catch(function () { return {state: 'unavailable'}; });
  };

  /* A new access token from the refresh token. Used when the server says the session
     has expired; if it cannot be renewed the person signs in again. */
  /* One renewal per session, not one per failed request: a page that fires six requests
     on load and finds the token expired must not post six renewals at a paused project.
     The first caller starts the renewal and everyone else waits on the same promise. */
  var renewing = null;
  auth.refresh = function () {
    if (renewing) return renewing;
    var s = read();
    if (!s || !s.refresh || !CFG) return Promise.resolve(false);
    renewing = post('refresh_token', {refresh_token: s.refresh}).then(function (answer) {
      renewing = null;
      if (answer.status !== 200 || !answer.data || !answer.data.access_token) return false;
      var d = answer.data;
      write({access: d.access_token, refresh: d.refresh_token || s.refresh, expires_in: d.expires_in || 3600, at: Date.now()});
      return true;
    }, function () {
      renewing = null;
      return 'unavailable';      // the project did not answer: not the same as a refused token
    });
    return renewing;
  };

  /* ---------------------------------------------------------------- the words */
  var SAY = {
    bad: 'That email and password don\'t match.',
    rate: 'Too many attempts. Wait a minute, then try again.',
    unconfirmed: 'This account has not been confirmed yet. Ask the garage owner.',
    unbound: 'This account isn\'t set up in ParkSense yet. Ask the garage owner to add you.',
    blocked: 'This account is blocked. Ask the garage owner.',
    unconfigured: 'Sign-in is not set up on this machine. Set PS_SUPABASE_URL and PS_SUPABASE_ANON_KEY, or put them in parksense.env next to the database, then start the app again.',
    unavailable: "We can't reach the sign-in service, so your password was not checked. This is not a wrong password. Try again in a minute. If it keeps happening, tell whoever gave you this demo."
  };
  PS.signInWords = SAY;

  var NOTICE = {not_set_up: 'unbound', blocked: 'blocked', unavailable: 'unavailable'};

  function homeFor(role) { return role === 'driver' ? 'd/home' : role === 'manager' ? 'o/dashboard' : 'o/console'; }

  /* ---------------------------------------------------------------- the screens */
  /* The brand and the two controls a person reaches for first sit in a bar at the top,
     where a phone's thumb and a bilingual reader both look. The form starts under it, so
     the Sign in button is on the first screen at 390 px. In Arabic the bar mirrors: the
     brand on the right, the language and theme on the left. */
  function shell(inner) {
    return h('div', {class: 'signin'},
      h('div', {class: 'signin-top'},
        h('div', {class: 'brand'}, h('span', {class: 'logo'}, 'P'), h('span', {class: 'brandname'}, 'ParkSense')),
        tools()),
      h('div', {class: 'signin-in'}, inner));
  }

  function tools() {
    return h('div', {class: 'signin-tools'}, K.langPicker(), K.themeButton());
  }

  function panel(kind, text, retry) {
    return h('div', {class: 'signin-panel ' + kind, role: kind === 'unavailable' ? 'alert' : null},
      h('div', {class: 'signin-panel-head'}, K.icon(kind === 'unavailable' ? 'alert' : 'shield', 20), h('b', null, PS.T(kind === 'unavailable' ? 'Sign-in is unavailable' : 'Not this time'))),
      h('p', null, PS.T(text)),
      retry ? h('button', {class: 'btn ghost', type: 'button', onclick: retry}, PS.T('Try again')) : null);
  }

  /* The sign-in screen. `notice` is a refusal code when the person is signed in but
     cannot be let into the app, so the message sits above a fresh form. */
  PS.signInScreen = function (root, notice) {
    root = root || document.getElementById('root');
    K.clear(root);
    var err = h('div', {class: 'signin-err', role: 'alert', 'aria-live': 'polite'});
    function say(text) { K.clear(err); if (text) err.appendChild(h('span', null, PS.T(text))); }

    if (!CFG) {
      root.appendChild(shell(h('div', {class: 'signin-card'}, panel('unavailable', SAY.unconfigured, null))));
      if (window.I18N) I18N.apply();
      return;
    }

    /* An email address and a password are Latin text in a left-to-right field, whatever
       the interface language is: dir=ltr keeps the address reading from the left, keeps
       the placeholder on the same side as the text that replaces it, and puts the caret
       at the end of what was typed. The label and the copy around it stay RTL. */
    var email = K.input({type: 'email', name: 'email', autocomplete: 'username', placeholder: 'you@example.com',
      dir: 'ltr', 'aria-label': PS.T('Email'), value: typed.email});
    var password = K.input({type: 'password', name: 'password', autocomplete: 'current-password',
      dir: 'ltr', 'aria-label': PS.T('Password'), value: typed.password});
    var button = h('button', {class: 'btn primary signin-go', type: 'submit'}, PS.T('Sign in'));
    var form = h('form', {class: 'signin-form', onsubmit: function (e) { e.preventDefault(); submit(); }},
      h('label', {class: 'field'}, h('span', {class: 'field-label'}, PS.T('Email')), email),
      h('label', {class: 'field'}, h('span', {class: 'field-label'}, PS.T('Password')), password),
      err, button);

    function busy(on) {
      button.disabled = on;
      K.clear(button);
      button.appendChild(document.createTextNode(on ? PS.T('Signing in...') : PS.T('Sign in')));
    }

    function submit() {
      typed.email = email.value.trim();
      typed.password = password.value;
      if (!typed.email || !typed.password) { say('Enter your email and password.'); return; }
      say('');
      busy(true);
      auth.signIn(typed.email, typed.password).then(function (result) {
        busy(false);
        if (result.state === 'ok') { typed.password = ''; PS.enter(); return; }
        if (result.state === 'unavailable') {
          K.clear(form);
          form.appendChild(panel('unavailable', SAY.unavailable, function () { K.refresh && K.refresh(); PS.signInScreen(root); }));
          password.value = '';
          if (window.I18N) I18N.apply();
          return;
        }
        if (result.state === 'unconfigured') { PS.signInScreen(root); return; }
        say(SAY[result.state] || SAY.unavailable);
        password.value = '';
        password.focus();
      });
    }

    var card = h('div', {class: 'signin-card'},
      h('p', {class: 'signin-lead'}, PS.T('Sign in to the garage.')),
      notice ? panel(notice === 'unavailable' ? 'unavailable' : 'notice', SAY[NOTICE[notice] || notice] || '', null) : null,
      form,
      h('p', {class: 'signin-note'}, PS.T('Sample garage. Demo data only.')));
    root.appendChild(shell(card));
    if (window.I18N) I18N.apply();
    if (!notice) email.focus();
    else password.focus();
  };

  /* The service cannot answer. This is a full stop, not a field error: the person is
     offered one retry and nothing else, and the app is not drivable from here. */
  PS.showUnavailable = function (root) {
    root = root || document.getElementById('root');
    if (!root || root.querySelector('.signin')) return;
    K.clear(root);
    root.appendChild(shell(h('div', {class: 'signin-card'},
      panel('unavailable', SAY.unavailable, function () {
        if (PS.auth.session()) PS.enter(); else PS.signInScreen(root);
      }))));
    if (window.I18N) I18N.apply();
  };

  /* The server said there is no session: drop what this browser held and sign in again. */
  PS.onSignedOut = function () {
    auth.clear();
    var root = document.getElementById('root');
    if (!root || root.querySelector('.signin')) return;
    PS.signInScreen(root);
  };

  /* Signed in: ask the app who this is, then land on the right home for the role. */
  PS.enter = function (land) {
    if (PS._entering) return PS._entering;
    var root = document.getElementById('root');
    PS._entering = PS.get('whoami').then(function (me) {
      PS._entering = null;
      PS.me = me; PS.cache = null;
      if (land) {
        var target = '#/' + homeFor(me.role);
        if (location.hash !== target) location.hash = target;
      }
      if (window.K && K.refresh) K.refresh();
      return true;
    }).catch(function (e) {
      PS._entering = null;
      var code = e && e.code;
      if (code === 'not_set_up' || code === 'blocked') { auth.clear(); PS.signInScreen(root, code); return false; }
      if (code === 'sign_in_required') { PS.onSignedOut(); return false; }
      if (code === 'unavailable') { PS.showUnavailable(root); return false; }
      K.fail(e);
      return false;
    });
    return PS._entering;
  };
})();
