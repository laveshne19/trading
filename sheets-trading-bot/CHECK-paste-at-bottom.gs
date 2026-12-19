/* ===========================================================================
 * FULL CHECK — small, self-contained. Paste at the VERY BOTTOM of Code.gs.
 *
 * Works on whatever build you currently have. Stage 0 reports which modules
 * are actually loaded, so if you are on an older build this tells you so
 * instead of failing with a confusing error.
 *
 * After pasting and saving, run it one of two ways:
 *   A) Apps Script editor -> function dropdown (next to Run) -> diagFullCheck
 *   B) close and REOPEN the Google Sheet, then
 *      Trading Bot > Diagnostics > FULL CHECK
 *
 * (B) needs the reopen because the menu is built by onOpen(), which only
 * fires when the spreadsheet opens. Pasting code never rebuilds it.
 * =========================================================================== */

function diagFullCheck() {
  var L = [], ok = 0, warn = 0, bad = 0;
  var has = function (n) { return typeof this[n] === 'function'; };

  function fn(name) {
    try { return eval('typeof ' + name) === 'function'; }
    catch (e) { return false; }
  }

  function stage(label, run) {
    var r;
    try { r = run(); } catch (e) { r = { s: 'FAIL', d: e.message }; }
    if (r.s === 'OK') ok++; else if (r.s === 'WARN') warn++; else bad++;
    L.push((r.s === 'OK' ? 'OK  ' : r.s === 'WARN' ? 'WARN' : 'FAIL') +
           '  ' + label);
    if (r.d) String(r.d).split('\n').forEach(function (x) { L.push('        ' + x); });
  }

  L.push('FULL CHECK — ' + new Date());
  L.push('============================================================');
  L.push('');

  // ---- 0. Which build is loaded ----------------------------------------
  stage('0. Build contents', function () {
    var mods = [
      ['runGate',          'risk gate'],
      ['detectKeyType_',   'approval-key auth (patch 1)'],
      ['llmProvider_',     'NVIDIA / multi-provider LLM (patch 1)'],
      ['manualToken_',     'pasted access token (patch 2)'],
      ['compressionScan_', 'compression screen'],
      ['saveTrigger_',     'trigger book'],
      ['dataMode_',        'GOOGLEFINANCE fallback'],
      ['weeklyBars_',      'weekly bar builder']
    ];
    var present = [], missing = [];
    for (var i = 0; i < mods.length; i++) {
      (fn(mods[i][0]) ? present : missing).push(mods[i][1]);
    }
    if (!missing.length) {
      return { s: 'OK', d: 'complete build — all 8 components present' };
    }
    return { s: 'WARN', d:
      'present: ' + present.join(', ') +
      '\nMISSING: ' + missing.join(', ') +
      '\n-> you are on an older build. Everything below still runs; the' +
      '\n   missing parts are simply skipped.' };
  });

  // ---- 1. Credentials ---------------------------------------------------
  stage('1. Credentials stored (shapes only, no values)', function () {
    var g = function (p) { try { return getSecret_(p) || ''; } catch (e) { return ''; } };
    var key = g(PROP.GROWW_KEY), sec = g(PROP.GROWW_SECRET), llm = g(PROP.CLAUDE_KEY);
    var b = [];
    b.push('API key: ' + (key ? key.length + ' chars' : 'MISSING'));
    b.push('secret:  ' + (sec
      ? (fn('detectKeyType_') ? detectKeyType_(sec).type.toUpperCase() + ', ' : '') +
        sec.length + ' chars'
      : 'MISSING'));
    if (fn('manualToken_')) {
      var p = props_();
      var t = p.getProperty('GROWW_MANUAL_TOKEN') || '';
      var d = p.getProperty('GROWW_MANUAL_TOKEN_DAY') || '';
      b.push('token:   ' + (!t ? 'none (will mint)'
        : (d === Utilities.formatDate(new Date(), 'Asia/Kolkata', 'yyyy-MM-dd')
           ? 'pasted today — used directly' : 'STALE from ' + d)));
    }
    b.push('LLM:     ' + (llm
      ? (fn('llmProvider_') ? llmProvider_(llm).name : llm.length + ' chars')
      : 'none (rules-only, fine)'));

    if (!key || !sec) return { s: 'FAIL', d: b.join('\n') + '\nRun Setup > 2.' };
    if (/\s/.test(sec)) return { s: 'FAIL', d: b.join('\n') +
      '\nThe secret contains WHITESPACE — re-enter it.' };
    return { s: 'OK', d: b.join('\n') };
  });

  // ---- 2. Auth ----------------------------------------------------------
  var tokenOk = false;
  stage('2. Groww authentication', function () {
    var t = getAccessToken_(false);
    if (!t) return { s: 'FAIL', d: 'no token returned' };
    tokenOk = true;
    return { s: 'OK', d: 'token obtained, ' + t.length + ' chars' };
  });

  // ---- 3. Account endpoints --------------------------------------------
  stage('3. Account endpoints', function () {
    if (!tokenOk) return { s: 'FAIL', d: 'skipped — no token' };
    var good = [], bad2 = [];
    [['margin', GROWW.MARGIN_USER], ['positions', GROWW.POSITIONS_USER],
     ['orders', GROWW.ORDER_LIST]].forEach(function (pr) {
      try {
        var r = growwGet_(pr[1], {});
        if (r && r.code >= 200 && r.code < 300) good.push(pr[0]);
        else bad2.push(pr[0] + ' HTTP ' + (r ? r.code : '?'));
      } catch (e) { bad2.push(pr[0] + ': ' + e.message); }
    });
    if (!bad2.length) return { s: 'OK', d: 'all three answered' };
    return { s: good.length ? 'WARN' : 'FAIL',
             d: 'ok: ' + (good.join(', ') || 'none') + '\nfailed: ' + bad2.join('; ') };
  });

  // ---- 4. Live data -----------------------------------------------------
  stage('4. Market data (Live Data add-on)', function () {
    var r;
    try { r = growwGet_(GROWW.LTP, { segment: 'CASH', exchange_symbols: 'NSE_RELIANCE' }); }
    catch (e) { return { s: 'WARN', d: 'LTP call threw: ' + e.message }; }
    if (r && r.code >= 200 && r.code < 300) {
      return { s: 'OK', d: 'add-on ACTIVE — option chain and LTP available' };
    }
    return { s: 'WARN', d: 'HTTP ' + (r ? r.code : '?') +
      ' — the Live Data add-on is NOT on the plan.\n' +
      'Expected. Structure, indicators, compression and triggers still run\n' +
      'and ALERT you; no option is priced and no order is placed.' };
  });

  // ---- 5. Risk gate still REFUSES --------------------------------------
  stage('5. Risk gate refuses a bad candidate', function () {
    if (!fn('runGate')) return { s: 'FAIL', d: 'runGate is not defined' };
    var g = runGate({
      symbol: 'TEST', underlying: 'RELIANCE', right: 'CE',
      strike: 3000, spot: 2900, ask: 40, bid: 39, lotSize: 250,
      optionDayChangePct: 1.8, oi: 500, oiDayChangePct: 0.2,
      stUpperBand: 2950, stLowerBand: 2800, stDirection: 1,
      adx: 15, plusDI: 20, minusDI: 19, atr: 30,
      daysToExpiry: 7, depthLots: 5, sector: 'ENERGY', sectorPositions: 0,
      weeklyHighs: [2900, 2890, 2880], weeklyLows: [2800, 2790, 2780],
      hasEventBeforeExpiry: false
    });
    if (g.pass) return { s: 'FAIL', d:
      'The gate PASSED a candidate with no trend, 0% intrinsic and a +180% ' +
      'option.\nIt is not enforcing anything. This is the one stage that ' +
      'must never fail.' };
    return { s: 'OK', d: 'refused on ' + g.failures.length + ' counts, e.g.\n  ' +
      g.failures.slice(0, 3).join('\n  ') };
  });

  // ---- 6. Compression screen -------------------------------------------
  stage('6. Compression screen', function () {
    if (!fn('compressionScan_')) {
      return { s: 'WARN', d: 'not in this build — skipped' };
    }
    var r = compressionScan_({
      symbol: 'SUNPHARMA',
      weeklyHighs: [1914.80, 1931.00, 1970.00, 1947.80],
      weeklyLows:  [1856.80, 1851.50, 1872.40, 1883.70],
      spot: 1927.00
    });
    if (!r.watch) return { s: 'FAIL', d:
      'did not flag the SUNPHARMA base that broke out 14 Dec: ' +
      r.reasons.join('; ') };
    return { s: 'OK', d: 'flagged the known setup, trigger ' + r.trigger };
  });

  // ---- 7. Trigger book --------------------------------------------------
  stage('7. Trigger book', function () {
    if (!fn('saveTrigger_')) return { s: 'WARN', d: 'not in this build — skipped' };
    saveTrigger_({ id: '__t', underlying: '__T', direction: 'above', level: 100 });
    var a = checkTriggers_({ __T: 150 }), b = checkTriggers_({ __T: 160 });
    var book = loadTriggers_().filter(function (x) { return x.id !== '__t'; });
    props_().setProperty('TRIGGER_BOOK', JSON.stringify(book));
    if (a.length !== 1) return { s: 'FAIL', d: 'did not fire on a close above' };
    if (b.length !== 0) return { s: 'FAIL', d: 'fired twice' };
    return { s: 'OK', d: 'fires once then stays quiet; ' + book.length +
             ' real trigger(s) stored' };
  });

  // ---- 8. Workbook ------------------------------------------------------
  stage('8. Workbook', function () {
    var ss = SpreadsheetApp.getActive();
    if (!ss) return { s: 'WARN', d: 'not bound to a Sheet' };
    var want = [SHEETS.DASH, SHEETS.CONFIG, SHEETS.WATCHLIST, SHEETS.SIGNALS,
                SHEETS.ORDERS, SHEETS.POSITIONS, SHEETS.TRADELOG];
    var miss = want.filter(function (n) { return !ss.getSheetByName(n); });
    if (miss.length) return { s: 'FAIL', d: 'missing: ' + miss.join(', ') +
      '\nRun Setup > 1. Build sheets.' };
    var wl = ss.getSheetByName(SHEETS.WATCHLIST);
    var rows = wl ? Math.max(0, wl.getLastRow() - 1) : 0;
    if (!rows) return { s: 'WARN', d: 'all sheets present, but the Watchlist ' +
      'is EMPTY — the scan has nothing to screen.\nAdd one NSE symbol per row.' };
    return { s: 'OK', d: 'all sheets present, ' + rows + ' watchlist symbol(s)' };
  });

  // ---- 9. Scheduler + safety -------------------------------------------
  stage('9. Scheduler', function () {
    var t = ScriptApp.getProjectTriggers() || [];
    if (!t.length) return { s: 'WARN', d: 'none installed — the bot only runs ' +
      'from the menu.\nRun Setup > 3. Install scheduler.' };
    return { s: 'OK', d: t.length + ' trigger(s) installed' };
  });

  stage('10. Safety settings', function () {
    var c = cfg();
    var b = ['DRY_RUN: ' + c.DRY_RUN,
             'PLACE_EXCHANGE_STOP: ' + c.PLACE_EXCHANGE_STOP,
             'ENABLE_EOD_CARRY: ' + c.ENABLE_EOD_CARRY];
    if (c.DRY_RUN) return { s: 'OK', d: b.join('\n') +
      '\nDRY_RUN is ON: orders are logged, never sent.' };
    if (!c.PLACE_EXCHANGE_STOP) return { s: 'FAIL', d: b.join('\n') +
      '\nLIVE with no exchange stop — the gate will refuse to trade.' };
    return { s: 'WARN', d: b.join('\n') + '\nLIVE MODE. Real orders will be sent.' };
  });

  L.push('');
  L.push('============================================================');
  L.push(ok + ' OK, ' + warn + ' warnings, ' + bad + ' failures');
  L.push('');
  L.push(bad ? 'VERDICT: NOT READY — fix the FAIL lines, then run again.'
             : 'VERDICT: WORKING. Warnings above are expected or optional.');

  var msg = L.join('\n');
  Logger.log(msg);
  try {
    if (SpreadsheetApp.getActive()) {
      SpreadsheetApp.getUi().alert('Full check', msg,
        SpreadsheetApp.getUi().ButtonSet.OK);
    }
  } catch (e) {}
  return msg;
}

/**
 * Rebuild the menu without closing the Sheet. Run this once after pasting.
 */
function rebuildMenu() {
  onOpen();
  try {
    SpreadsheetApp.getUi().alert('Menu rebuilt',
      'Look under Trading Bot > Diagnostics. If FULL CHECK still is not ' +
      'there, run diagFullCheck straight from the editor dropdown instead.',
      SpreadsheetApp.getUi().ButtonSet.OK);
  } catch (e) {}
}
