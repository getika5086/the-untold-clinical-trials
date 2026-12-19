(function(){
  // Private, cookieless visit counting. No IP addresses or cookies are stored.
  // A random ID lives in sessionStorage and disappears when the tab closes.
  // Searches and filters are sent without that ID, so they can't be tied to a visitor.
  var m = document.querySelector('meta[name="tt-endpoint"]'), url = m && m.content;
  if (!url) return;
  var h = location.hostname, local = /^(localhost|127\.0\.0\.1|\[::1\])$/.test(h);
  var ls = function(k, v){ try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } };
  var ss = function(k, v){ try { if (v === undefined) return sessionStorage.getItem(k); sessionStorage.setItem(k, v); } catch (e) { return null; } };
  if (local) {
    // On a local preview, add ?test=on to the address to record your visits as tests, ?test=off to stop.
    var tm = /[?&]test=(on|off)\b/.exec(location.search);
    if (tm) { try { if (tm[1] === 'on') localStorage.setItem('tt-test', '1'); else localStorage.removeItem('tt-test'); } catch (e) {} }
    if (ls('tt-test')) document.addEventListener('DOMContentLoaded', function(){
      var b = document.createElement('a');
      b.href = location.pathname + '?test=off'; b.textContent = 'Test mode: visits recorded · turn off';
      b.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:99;background:#FFF6DA;color:#141821;border:1px solid #E5D39A;border-radius:999px;padding:7px 14px;font:500 13px Inter,sans-serif;text-decoration:none;box-shadow:0 4px 14px rgba(0,0,0,.12)';
      document.body.appendChild(b);
    });
  }
  if (local && !ls('tt-test')) return;                       // local previews never count
  if (navigator.globalPrivacyControl === true) return;       // honour Global Privacy Control
  var ua = navigator.userAgent || '';
  if (navigator.webdriver || /bot|crawl|spider|slurp|headless|lighthouse|preview|facebookexternalhit/i.test(ua)) return;

  var q = [], pad = function(n){ return (n < 10 ? '0' : '') + n; }, d = new Date();
  var today = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()), month = today.slice(0, 7);
  var seen = (ls('tt-v') || '|').split('|');                 // only dates are stored, never an ID
  var newDay = seen[0] !== today ? 1 : 0, newMonth = seen[1] !== month ? 1 : 0;
  ls('tt-v', today + '|' + month);
  var sid = ss('tt-s'); if (!sid) { sid = (local ? 'test-' : '') + Math.random().toString(36).slice(2, 10); ss('tt-s', sid); }
  var idx = +(ss('tt-n') || 0) + 1; ss('tt-n', idx);
  var path = location.pathname.replace(/\/index\.html$/, '/'), meta = document.querySelector('meta[name="tt-page"]');
  var kind = meta ? meta.content : path === '/' ? 'home' : /explore/.test(path) ? 'search' : /^\/q\//.test(path) ? 'topic' : /^\/trial\//.test(path) ? 'trial' : /method/.test(path) ? 'method' : 'other';
  var w = innerWidth, device = w < 700 ? 'mobile' : w < 1100 ? 'tablet' : 'desktop';
  var browser = /Edg\//.test(ua) ? 'Edge' : /OPR\//.test(ua) ? 'Opera' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome' : /Safari\//.test(ua) ? 'Safari' : 'Other';
  var os = /iPhone|iPad|iPod/.test(ua) ? 'iOS' : /Android/.test(ua) ? 'Android' : /Mac OS X/.test(ua) ? 'Mac' : /Windows/.test(ua) ? 'Windows' : /Linux/.test(ua) ? 'Linux' : 'Other';
  var ref = ''; try { var r = new URL(document.referrer); if (r.hostname !== h) ref = r.hostname.replace(/^www\./, ''); } catch (e) {}
  var utm = (location.search.match(/[?&]utm_source=([^&]{1,40})/) || [])[1] || '';
  var tz = ''; try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (e) {}
  var base = {sid: sid, path: path, kind: kind, i: idx};

  function send(now){
    if (!q.length) return;
    var body = JSON.stringify({v: 1, e: q.splice(0, 40)});
    var ok = false;
    try { ok = navigator.sendBeacon && navigator.sendBeacon(url, new Blob([body], {type: 'text/plain'})); } catch (e) {}
    if (!ok) { try { fetch(url, {method: 'POST', body: body, keepalive: true, mode: 'no-cors', headers: {'Content-Type': 'text/plain'}}); } catch (e) {} }
    if (q.length) send(now);
  }
  function push(o, now){ o.t = Date.now(); q.push(o); if (now || q.length >= 20) send(); }
  function ev(type, extra, now){ var o = {tab: 'events', type: type}; for (var k in base) o[k] = base[k]; for (var x in extra) o[x] = extra[x]; push(o, now); }

  // The page view goes out at once; everything else is batched until the page is hidden.
  ev('pageview', {nd: newDay, nm: newMonth, ref: ref, utm: utm, device: device, sw: w, browser: browser, os: os,
                  lang: (navigator.language || '').slice(0, 5), tz: tz}, true);
  if (kind === '404') push({tab: 'errors', kind: local ? 'test-404' : '404', path: path, msg: ref ? 'from ' + ref : '', src: '', line: 0}, true);

  var start = Date.now(), maxScroll = 0, hidden = false;
  addEventListener('scroll', function(){
    var s = (scrollY + innerHeight) / Math.max(1, document.documentElement.scrollHeight);
    if (s > maxScroll) maxScroll = s;
  }, {passive: true});
  addEventListener('load', function(){
    setTimeout(function(){
      var n = performance.getEntriesByType && performance.getEntriesByType('navigation')[0];
      if (n && n.loadEventEnd > 0) ev('perf', {val: Math.round(n.loadEventEnd)});
    }, 0);
  });
  function leave(){
    if (hidden) return; hidden = true;
    if (typeof flushSearch === 'function') flushSearch();
    ev('leave', {val: Math.round((Date.now() - start) / 1000), scroll: Math.round(Math.min(1, maxScroll) * 100)});
    send();
  }
  document.addEventListener('visibilitychange', function(){ if (document.visibilityState === 'hidden') leave(); else { hidden = false; start = Date.now(); } });
  addEventListener('pagehide', leave);

  // Clicks out to sources, and data downloads
  document.addEventListener('click', function(e){
    var a = e.target.closest && e.target.closest('a[href]'); if (!a) return;
    var href = a.getAttribute('href') || '';
    if (/data\/trials\.(csv|json)$/.test(href)) ev('download', {detail: href.split('/').pop()});
    else if (/^https?:/.test(href) && a.hostname !== h) ev('outbound', {detail: a.hostname.replace(/^www\./, '')});
  }, true);

  // Errors
  var errs = 0;
  function err(kind, msg, src, line){
    if (++errs > 5) return;
    push({tab: 'errors', kind: (local ? 'test-' : '') + kind, path: path, msg: String(msg || '').slice(0, 200), src: String(src || '').replace(location.origin, '').slice(0, 120), line: line || 0}, true);
  }
  addEventListener('error', function(e){
    if (e.target && e.target !== window && (e.target.src || e.target.href)) err('resource', 'failed to load', e.target.src || e.target.href, 0);
    else err('js', e.message, e.filename, e.lineno);
  }, true);
  addEventListener('unhandledrejection', function(e){ err('js', e.reason && (e.reason.message || e.reason), '', 0); });

  // Search and filters: recorded without the session ID, once the visitor pauses.
  var timer = 0, last = '', pending = null;
  function flushSearch(){ if (pending) { clearTimeout(timer); var f = pending; pending = null; f(); } }
  function where(){ if (local) return 'local test'; return kind === 'search' ? 'search page' : kind === 'home' ? 'home' : kind; }
  window.ttTrack = {
    search: function(text, results, filters){
      text = String(text || '').toLowerCase().replace(/\s+/g, ' ').trim().slice(0, 100);
      var f = []; for (var k in filters || {}) if (filters[k]) f.push(k + '=' + filters[k]);
      var key = text + '|' + f.join(',');
      if ((!text && !f.length) || key === last) return;
      clearTimeout(timer);
      pending = function(){ last = key; push({tab: 'searches', kind: text ? 'search' : 'filter', q: text, n: results, f: f.join(' '), where: where(), nct: ''}); };
      timer = setTimeout(flushSearch, 1500);
    },
    click: function(text, nct){
      flushSearch();
      text = String(text || '').toLowerCase().replace(/\s+/g, ' ').trim().slice(0, 100);
      push({tab: 'searches', kind: 'click', q: text, n: '', f: '', where: where(), nct: nct}, true);
    },
    error: function(msg){ err('load', msg, '', 0); }
  };
})();
