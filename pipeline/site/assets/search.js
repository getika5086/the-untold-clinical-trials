
(function(){
  var root = document.getElementById('finder'); if (!root) return;
  var up = root.dataset.up || '', full = root.dataset.full === '1';
  var q = document.getElementById('q'), list = document.getElementById('list'), count = document.getElementById('count'),
      more = document.getElementById('more'), dym = document.getElementById('dym');
  var data = [], meta = {}, step = full ? 30 : 6, shown = step, state = {l: '', s: '', y: '', t: '', c: ''};
  function filtering(){ return Object.keys(state).some(function(k){ return state[k]; }); }
  var LABEL = {};
  function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
  function words(s){
    s = s.toLowerCase().replace(/[’']/g, '').replace(/[^a-z0-9\s-]/g, ' ');
    var out = [], syn = meta.syn || {}, stop = meta.stop || [];
    Object.keys(syn).concat(Object.keys(meta.alias || {})).forEach(function(k){ if (k.indexOf(' ') > 0 && s.indexOf(k) >= 0) { out.push(k); s = s.split(k).join(' '); } });
    s.split(/\s+/).forEach(function(w){ if (w && stop.indexOf(w) < 0) out.push(w); });
    return out;
  }
  function hasWord(k, w){ return (' ' + k).indexOf(' ' + w) >= 0 || (w.length > 3 && /s$/.test(w) && (' ' + k).indexOf(' ' + w.slice(0, -1)) >= 0); }
  function match(d, ws){
    if (state.l && d.l !== state.l) return false;
    if (state.t && d.t.indexOf(state.t) < 0) return false;
    if (state.c && d.c !== state.c) return false;
    if (state.s === 's' && !(d.p < 50)) return false;
    if (state.s === 'm' && !(d.p >= 50 && d.p < 200)) return false;
    if (state.s === 'l' && !(d.p >= 200)) return false;
    if (state.y === 'a' && !(d.y && d.y < 2010)) return false;
    if (state.y === 'b' && !(d.y >= 2010 && d.y < 2020)) return false;
    if (state.y === 'c' && !(d.y >= 2020)) return false;
    var syn = meta.syn || {};
    for (var i = 0; i < ws.length; i++) {
      var w = ws[i], topics = syn[w] || [];
      if (hasWord(d.k, w)) continue;
      if ((meta.alias || {})[w] && hasWord(d.k, meta.alias[w])) continue;
      if (topics.some(function(t){ return d.t.indexOf(t) >= 0; })) continue;
      return false;
    }
    return true;
  }
  function card(d){
    var L = LABEL[d.l] || ['', 'pill-u'];
    var m = d.up ? esc(d.cn) + ' · ' + d.p.toLocaleString() + ' people' + (d.pl ? ' planned' : '') + (d.ey ? ' · results expected ' + d.ey : '')
                 : esc(d.cn) + ' · ' + d.p.toLocaleString() + ' people' + (d.y ? ' · ' + d.y : '');
    return '<a class="card" href="' + up + 'trial/' + esc(d.n) + '.html"><span class="pill ' + L[1] + '">' + esc(L[0]) + '</span>' +
      '<h3>' + esc(d.h) + '</h3><p>' + esc(d.w) + '</p><span class="meta">' + m + '</span></a>';
  }
  function suggest(ws){
    var qs = meta.q || [], hit = qs.filter(function(x){ return ws.some(function(w){ return x.say.some(function(s){ return s.indexOf(w) === 0 || w.indexOf(s) === 0; }) || x.title.toLowerCase().indexOf(w) >= 0; }); });
    if (!hit.length) hit = qs.slice(0, 6);
    return '<p class="body" style="font-size:16px">No trials match every word. Try fewer words, clear a filter, or try one of these topics:</p><div class="chips" style="margin-top:12px">' +
      hit.map(function(x){ return '<a class="chip" href="' + up + 'q/' + x.slug + '.html">' + esc(x.title) + '</a>'; }).join('') + '</div>';
  }
  function render(){
    var raw = q.value.trim(), ws = words(raw);
    if (!full && !ws.length && !filtering()) { list.innerHTML = ''; count.textContent = ''; more.hidden = true; dym.innerHTML = ''; root.classList.remove('on'); return; }
    root.classList.add('on');
    var hits = data.filter(function(d){ return match(d, ws); });
    count.textContent = raw && ws.length ? hits.length.toLocaleString() + (hits.length === 1 ? ' trial matches' : ' trials match') + ' “' + raw + '”' : hits.length.toLocaleString() + (hits.length === 1 ? ' trial' : ' trials');
    list.innerHTML = hits.slice(0, shown).map(card).join('');
    dym.innerHTML = hits.length ? '' : suggest(ws);
    more.hidden = hits.length <= shown;
    if (!full) { more.textContent = 'See all ' + hits.length.toLocaleString(); }
  }
  function track(){ if (window.ttTrack) window.ttTrack.search(q.value, data.filter(function(d){ return match(d, words(q.value.trim())); }).length, {evidence: state.l, topic: state.t, kind: state.c, size: state.s, finished: state.y}); }
  function remember(){ try { sessionStorage.setItem('tt-q', q.value); sessionStorage.setItem('tt-f', JSON.stringify(state)); } catch (e) {} }
  function press(){
    ['l','s','y'].forEach(function(k){ document.querySelectorAll('[data-' + k + ']').forEach(function(b){ b.setAttribute('aria-pressed', b.getAttribute('data-' + k) === state[k]); }); });
  }
  root.querySelectorAll('[data-l],[data-s],[data-y]').forEach(function(b){
    b.addEventListener('click', function(){ ['l','s','y'].forEach(function(k){ if (b.hasAttribute('data-' + k)) state[k] = b.getAttribute('data-' + k); }); shown = step; press(); remember(); render(); track(); });
  });
  var tsel = document.getElementById('topic'), csel = document.getElementById('kind');
  if (tsel) tsel.addEventListener('change', function(){ state.t = tsel.value; shown = step; remember(); render(); track(); });
  if (csel) csel.addEventListener('change', function(){ state.c = csel.value; shown = step; remember(); render(); track(); });
  document.getElementById('f').addEventListener('submit', function(e){ e.preventDefault(); remember(); if (!full && (q.value.trim() || filtering())) location.href = up + 'explore.html'; });
  more.addEventListener('click', function(){ if (!full) { remember(); location.href = up + 'explore.html'; return; } shown += 30; render(); });
  root.querySelectorAll('[data-ask]').forEach(function(b){ b.addEventListener('click', function(){ q.value = b.dataset.ask; render(); track(); q.focus(); }); });
  list.addEventListener('click', function(e){ var a = e.target.closest('a.card'); if (a && window.ttTrack) window.ttTrack.click(q.value, (a.getAttribute('href') || '').replace(/^.*trial\//, '').replace('.html', '')); });
  if (full) { try { var saved = sessionStorage.getItem('tt-q'), f = JSON.parse(sessionStorage.getItem('tt-f') || 'null'); if (saved) q.value = saved;
    if (f) { Object.keys(state).forEach(function(k){ state[k] = f[k] || ''; }); if (tsel) tsel.value = state.t; if (csel) csel.value = state.c; } } catch (e) {} }
  fetch(up + 'assets/index.json?v=' + (root.dataset.v || '')).then(function(r){ return r.json(); }).then(function(j){
    data = j.cards; meta = j.meta; LABEL = meta.labels || {}; press();
    q.addEventListener('input', function(){ shown = step; remember(); render(); track(); });
    render();
  }).catch(function(){ count.textContent = 'Search could not load. Browse the topics instead.'; if (window.ttTrack) window.ttTrack.error('search index did not load'); });
})();
