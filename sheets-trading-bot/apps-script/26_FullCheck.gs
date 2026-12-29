/**
 * 26_FullCheck.gs — one function that tests the whole chain and says, in
 * plain words, whether the bot is working.
 *
 * Every stage is independent: a failure in one does not stop the rest, because
 * the useful output is the FULL picture, not the first thing that broke. No
 * stage prints a credential value.
 *
 * Run it from the menu (Diagnostics > FULL CHECK) or from the editor's
 * function dropdown as diagFullCheck.
 */

function diagFullCheck() {
  var L = [], okCount = 0, failCount = 0, warnCount = 0;

  function stage(n, label, fn) {
    var r;
    try { r = fn(); }
    catch (e) { r = { status: 'FAIL', detail: e.message }; }
    var tag = r.status === 'OK' ? 'OK  ' : (r.status === 'WARN' ? 'WARN' : 'FAIL');
    if (r.status === 'OK') okCount++;
    else if (r.status === 'WARN') warnCount++;
    else failCount++;
    L.push(tag + '  ' + n + '. ' + label);
    if (r.detail) {
      String(r.detail).split('\n').forEach(function (line) {
        L.push('        ' + line);
      });
    }
  }

  L.push('FULL CHECK — ' + fmtIst_(new Date()) + ' IST');
  L.push('='.repeat(60));
  L.push('');

  // ---- 1. Credentials present ------------------------------------------
  stage(1, 'Credentials stored', function () {
    var get = function (p) {
      try { return getSecret_(p) || ''; } catch (e) { return ''; }
    };
    var key = get(PROP.GROWW_KEY), sec = get(PROP.GROWW_SECRET);
    var pr = props_();
    var tok = pr.getProperty(PROP_MANUAL_TOKEN) || '';
    var day = pr.getProperty(PROP_MANUAL_DAY) || '';
    var llm = get(PROP.CLAUDE_KEY);

    var bits = [];
    bits.push('API key: ' + (key ? key.length + ' chars' : 'MISSING'));
    bits.push('secret: ' + (sec ? detectKeyType_(sec).type.toUpperCase() : 'MISSING'));
    bits.push('pasted token: ' + (!tok ? 'none'
      : (day === istDay_() ? 'fresh (today)' : 'STALE from ' + day)));
    bits.push('LLM: ' + (llm ? llmProvider_(llm).name : 'none (rules-only)'));

    if (!key || !sec) {
      return { status: 'FAIL', detail: bits.join('\n') +
        '\nRun Setup > 2. Set credentials.' };
    }
    if (sec && /\s/.test(sec)) {
      return { status: 'FAIL', detail: bits.join('\n') +
        '\nThe secret contains WHITESPACE — re-enter it.' };
    }
    if (tok && day !== istDay_()) {
      return { status: 'WARN', detail: bits.join('\n') +
        '\nThe pasted token is from a previous day and is being ignored.' +
        '\nThe bot will mint instead. Re-paste it to use the direct route.' };
    }
    return { status: 'OK', detail: bits.join('\n') };
  });

  // ---- 2. Auth ----------------------------------------------------------
  var haveToken = false;
  stage(2, 'Groww authentication', function () {
    var t = getAccessToken_(false);
    if (!t) return { status: 'FAIL', detail: 'no token returned' };
    haveToken = true;
    var route = manualToken_() ? 'pasted access token'
      : 'minted via the ' + detectKeyType_(getSecret_(PROP.GROWW_SECRET))
          .type.toUpperCase() + ' flow';
    return { status: 'OK', detail: 'token obtained (' + t.length +
             ' chars) — route: ' + route };
  });

  // ---- 3. Account endpoints --------------------------------------------
  stage(3, 'Account endpoints (orders, positions, margin)', function () {
    if (!haveToken) return { status: 'FAIL', detail: 'skipped — no token' };
    var hits = [], misses = [];
    [['margin', GROWW.MARGIN_USER], ['positions', GROWW.POSITIONS_USER],
     ['orders', GROWW.ORDER_LIST]].forEach(function (pair) {
      try {
        var r = growwGet_(pair[1], {});
        if (r && r.code >= 200 && r.code < 300) hits.push(pair[0]);
        else misses.push(pair[0] + ' HTTP ' + (r ? r.code : '?'));
      } catch (e) { misses.push(pair[0] + ' ' + e.message); }
    });
    if (!misses.length) {
      return { status: 'OK', detail: 'all three answered: ' + hits.join(', ') };
    }
    return { status: hits.length ? 'WARN' : 'FAIL',
             detail: 'ok: ' + (hits.join(', ') || 'none') +
                     '\nfailed: ' + misses.join('; ') };
  });

  // ---- 4. Data mode -----------------------------------------------------
  var mode = 'ANALYSIS_ONLY';
  stage(4, 'Market data source', function () {
    mode = dataMode_(true);
    if (mode === 'FULL') {
      return { status: 'OK', detail: 'Groww Live Data add-on is ACTIVE. ' +
               'Option chain, LTP and greeks all available.' };
    }
    return { status: 'WARN', detail:
      'ANALYSIS_ONLY — the Live Data add-on is not on the plan (403).\n' +
      'Structure, indicators, compression and triggers still run on free\n' +
      'GOOGLEFINANCE data and will ALERT you. No option is priced and no\n' +
      'order is placed. This is expected, not a fault.' };
  });

  // ---- 5. The fallback actually returns bars ----------------------------
  stage(5, 'Weekly bars for a real stock (RELIANCE)', function () {
    var w = weeklyBars_('RELIANCE', 5);
    if (!w || !w.highs || w.highs.length < 3) {
      return { status: 'FAIL', detail: 'got ' +
        ((w && w.highs) ? w.highs.length : 0) + ' weekly bars, need >= 3' };
    }
    return { status: 'OK', detail: w.highs.length + ' weekly bars from ' +
      w.source + '\nhighs: ' + w.highs.map(round2_).join(' -> ') +
      '\nlows:  ' + w.lows.map(round2_).join(' -> ') +
      '\nlast close: ' + round2_(w.lastClose) };
  });

  // ---- 6. The gate runs and refuses a bad candidate ---------------------
  stage(6, 'Risk gate', function () {
    // A deliberately terrible candidate: 0% intrinsic, no trend, inflated.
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
    if (g.pass) {
      return { status: 'FAIL', detail:
        'the gate PASSED a candidate with no trend, 0% intrinsic and a ' +
        '+180% option. It is not enforcing anything.' };
    }
    return { status: 'OK', detail: 'refused a deliberately bad candidate on ' +
      g.failures.length + ' counts, e.g.\n  ' +
      g.failures.slice(0, 3).join('\n  ') };
  });

  // ---- 7. Compression screen -------------------------------------------
  stage(7, 'Compression screen', function () {
    var r = compressionScan_({
      symbol: 'SUNPHARMA',
      weeklyHighs: [1914.80, 1931.00, 1970.00, 1947.80],
      weeklyLows:  [1856.80, 1851.50, 1872.40, 1883.70],
      spot: 1927.00
    });
    if (!r.watch) {
      return { status: 'FAIL', detail:
        'failed to flag the SUNPHARMA base that broke out on 14 Dec: ' +
        r.reasons.join('; ') };
    }
    return { status: 'OK', detail:
      'flagged the known SUNPHARMA setup, trigger ' + r.trigger };
  });

  // ---- 8. Trigger book round-trips -------------------------------------
  stage(8, 'Trigger book (save, check, persist)', function () {
    saveTrigger_({ id: '__selftest', underlying: '__SELFTEST',
                   direction: 'above', level: 100, note: 'self-test' });
    var fired = checkTriggers_({ __SELFTEST: 150 });
    var again = checkTriggers_({ __SELFTEST: 160 });
    // Clean up after ourselves.
    var book = loadTriggers_().filter(function (t) { return t.id !== '__selftest'; });
    props_().setProperty('TRIGGER_BOOK', JSON.stringify(book));

    if (fired.length !== 1) {
      return { status: 'FAIL', detail: 'trigger did not fire on a close above' };
    }
    if (again.length !== 0) {
      return { status: 'FAIL', detail: 'trigger fired twice' };
    }
    return { status: 'OK', detail:
      'fires once on a close through the level, then stays quiet\n' +
      loadTriggers_().length + ' real trigger(s) currently stored' };
  });

  // ---- 9. Sheets built --------------------------------------------------
  stage(9, 'Workbook', function () {
    var ss = SpreadsheetApp.getActive();
    if (!ss) return { status: 'WARN', detail: 'not bound to a Sheet' };
    var want = [SHEETS.DASH, SHEETS.CONFIG, SHEETS.WATCHLIST, SHEETS.SIGNALS,
                SHEETS.ORDERS, SHEETS.POSITIONS, SHEETS.TRADELOG];
    var missing = want.filter(function (n) { return !ss.getSheetByName(n); });
    if (missing.length) {
      return { status: 'FAIL', detail: 'missing: ' + missing.join(', ') +
        '\nRun Setup > 1. Build sheets.' };
    }
    var wl = ss.getSheetByName(SHEETS.WATCHLIST);
    var rows = wl ? Math.max(0, wl.getLastRow() - 1) : 0;
    if (!rows) {
      return { status: 'WARN', detail: 'all sheets present, but the ' +
        'Watchlist is EMPTY — the compression scan has nothing to screen.\n' +
        'Add one NSE symbol per row.' };
    }
    return { status: 'OK', detail: 'all sheets present, ' + rows +
             ' symbol(s) on the Watchlist' };
  });

  // ---- 10. Scheduler ----------------------------------------------------
  stage(10, 'Scheduler', function () {
    var t = ScriptApp.getProjectTriggers() || [];
    if (!t.length) {
      return { status: 'WARN', detail: 'no triggers installed — the bot will ' +
        'only run when you press a menu item.\nRun Setup > 3. Install scheduler.' };
    }
    return { status: 'OK', detail: t.length + ' trigger(s) installed' };
  });

  // ---- 11. Safety state -------------------------------------------------
  stage(11, 'Safety settings', function () {
    var c = cfg();
    var bits = ['DRY_RUN: ' + c.DRY_RUN,
                'PLACE_EXCHANGE_STOP: ' + c.PLACE_EXCHANGE_STOP,
                'ENABLE_EOD_CARRY: ' + c.ENABLE_EOD_CARRY];
    if (c.DRY_RUN) {
      return { status: 'OK', detail: bits.join('\n') +
        '\nDRY_RUN is ON: orders are logged, never sent. Correct for now.' };
    }
    if (!c.PLACE_EXCHANGE_STOP) {
      return { status: 'FAIL', detail: bits.join('\n') +
        '\nLIVE with no exchange stop. The gate will refuse to trade.' };
    }
    return { status: 'WARN', detail: bits.join('\n') +
      '\nLIVE MODE. Real orders will be sent.' };
  });

  // ---- verdict ----------------------------------------------------------
  L.push('');
  L.push('='.repeat(60));
  L.push(okCount + ' OK, ' + warnCount + ' warnings, ' + failCount + ' failures');
  L.push('');
  if (failCount) {
    L.push('VERDICT: NOT READY. Fix the FAIL lines above, then run this again.');
  } else if (mode === 'ANALYSIS_ONLY') {
    L.push('VERDICT: WORKING in ANALYSIS_ONLY mode.');
    L.push('');
    L.push('The bot will screen your Watchlist, check your trigger levels on');
    L.push('each close and alert you. It will NOT price options or place');
    L.push('orders — that needs the Groww Live Data add-on.');
    L.push('');
    L.push('Next: put symbols on the Watchlist, then Run discovery now.');
  } else {
    L.push('VERDICT: WORKING in FULL mode.');
    L.push('');
    L.push('Leave DRY_RUN on for one session and read the gate verdicts.');
    L.push('You are checking that it refuses the right things.');
  }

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
