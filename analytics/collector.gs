/**
 * The Untold Clinical Trials: private visit collector.
 *
 * Paste into a Google Sheet's Apps Script editor (Extensions > Apps Script),
 * set READ_KEY, run setup() once, then Deploy > New deployment > Web app,
 * "Execute as: Me", "Who has access: Anyone". See analytics/README.md.
 *
 * The site sends events here; the local dashboard reads them back with READ_KEY.
 * Nothing here stores IP addresses: Apps Script never sees them.
 */
const READ_KEY = 'PASTE_READ_KEY_HERE';

const TABS = {
  events:   ['ts', 'type', 'path', 'kind', 'sid', 'i', 'nd', 'nm', 'ref', 'utm', 'device', 'sw', 'browser', 'os', 'lang', 'tz', 'val', 'scroll', 'detail'],
  searches: ['ts', 'kind', 'q', 'n', 'f', 'where', 'nct'],
  errors:   ['ts', 'kind', 'path', 'msg', 'src', 'line'],
};
const MAX_EVENTS_PER_POST = 40;

function setup() {
  const book = SpreadsheetApp.getActiveSpreadsheet();
  Object.keys(TABS).forEach(function (name) {
    const sh = book.getSheetByName(name) || book.insertSheet(name);
    sh.getRange(1, 1, 1, TABS[name].length).setValues([TABS[name]]).setFontWeight('bold');
    sh.setFrozenRows(1);
  });
  // A small per-day summary inside the sheet, for a quick look without the dashboard.
  const daily = book.getSheetByName('daily') || book.insertSheet('daily');
  daily.clear();
  daily.getRange('A1').setFormula(
    '=QUERY({ARRAYFORMULA(IF(events!A2:A="",,LEFT(events!A2:A,10))),events!B2:B,events!G2:G},' +
    '"select Col1, count(Col1), sum(Col3) where Col2 = \'pageview\' group by Col1 order by Col1 desc ' +
    'label Col1 \'date (UTC)\', count(Col1) \'page views\', sum(Col3) \'visitors\'",0)');
  const blank = book.getSheetByName('Sheet1');
  if (blank && blank.getLastRow() === 0 && book.getSheets().length > 1) book.deleteSheet(blank);
}

function clean(v, max) {
  if (v === null || v === undefined) return '';
  if (typeof v === 'number') return isFinite(v) ? v : '';
  // A leading = + - @ would make the sheet treat text as a formula.
  return String(v).slice(0, max || 200).replace(/^[=+\-@]/, "'$&");
}

function doPost(e) {
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    const list = Array.isArray(body.e) ? body.e.slice(0, MAX_EVENTS_PER_POST) : [];
    const rows = { events: [], searches: [], errors: [] };
    const now = Date.now();
    list.forEach(function (ev) {
      const cols = TABS[ev && ev.tab];
      if (!cols) return;
      // Trust the client clock only within a day of the server's.
      const t = typeof ev.t === 'number' && Math.abs(ev.t - now) < 864e5 ? ev.t : now;
      rows[ev.tab].push(cols.map(function (c) { return c === 'ts' ? new Date(t).toISOString() : clean(ev[c]); }));
    });
    const lock = LockService.getScriptLock();
    lock.waitLock(10000);
    try {
      const book = SpreadsheetApp.getActiveSpreadsheet();
      Object.keys(rows).forEach(function (name) {
        if (!rows[name].length) return;
        const sh = book.getSheetByName(name);
        sh.getRange(sh.getLastRow() + 1, 1, rows[name].length, TABS[name].length).setValues(rows[name]);
      });
    } finally {
      lock.releaseLock();
    }
  } catch (err) {
    // Never fail loudly to a visitor's browser.
  }
  return ContentService.createTextOutput('ok');
}

/** The dashboard reads rows from row `from` on: ?key=…&tab=events&from=2 */
function doGet(e) {
  const p = (e && e.parameter) || {};
  if (READ_KEY === 'PASTE_READ_KEY_HERE' || p.key !== READ_KEY) {
    return ContentService.createTextOutput(JSON.stringify({ error: 'forbidden' })).setMimeType(ContentService.MimeType.JSON);
  }
  const cols = TABS[p.tab];
  if (!cols) return ContentService.createTextOutput(JSON.stringify({ error: 'unknown tab' })).setMimeType(ContentService.MimeType.JSON);
  const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(p.tab);
  const from = Math.max(2, parseInt(p.from, 10) || 2), last = sh.getLastRow();
  const n = Math.min(5000, last - from + 1);
  const rows = n > 0 ? sh.getRange(from, 1, n, cols.length).getValues() : [];
  return ContentService.createTextOutput(JSON.stringify({ cols: cols, rows: rows, next: from + Math.max(n, 0), last: last }))
    .setMimeType(ContentService.MimeType.JSON);
}
