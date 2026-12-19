/**
 * 25_Fallback.gs — free market data when Groww's Live Data add-on is absent.
 *
 * WHY THIS EXISTS
 * ---------------
 * 19 Dec 2026, endpoint probe. Account endpoints answered cleanly:
 *     OK MARGIN_USER / POSITIONS_USER (4 rows) / ORDER_LIST
 * Every data endpoint returned the same thing:
 *     403 {"status":"FAILURE","error":{"code":"403",
 *          "message":"Access forbidden for this request."}}
 *
 * Account data working while /v1/live-data/* is forbidden is the signature of
 * the Live Data add-on not being on the plan. It is paid and separate from the
 * trading API, and it gates LTP, OHLC, QUOTE, GREEKS, OPTION_CHAIN and the
 * historical candle range — all six.
 *
 * WHAT THIS RECOVERS, AND WHAT IT CANNOT
 * --------------------------------------
 * GOOGLEFINANCE is built into Sheets, needs no key and has no quota worth
 * worrying about. It covers NSE EQUITIES: daily OHLCV, which is everything the
 * gate's stock-side needs — weekly structure, ADX, DI, supertrend, ATR, the
 * compression screen and the trigger book.
 *
 * It does NOT cover Indian options. No free source does. So without the
 * add-on there is no strike price, no bid/ask, no open interest and no greeks,
 * and the bot therefore cannot size or place an option trade.
 *
 * That split is the honest one, and it is why this file sets a MODE rather
 * than pretending to be a drop-in replacement:
 *
 *   FULL            Groww live data available. Everything runs.
 *   ANALYSIS_ONLY   add-on absent. Structure, indicators, compression and
 *                   triggers all run on GOOGLEFINANCE data and ALERT you.
 *                   No option is priced and no order is ever placed.
 *
 * GOOGLEFINANCE quotes Indian equities on a delay (roughly 15-20 minutes).
 * That is fine for weekly structure and for end-of-day trigger checks, which
 * are measured on the CLOSE anyway. It is NOT fine for intraday entries, and
 * ANALYSIS_ONLY mode does not attempt them.
 */

var GF_SHEET = '_GFData';          // hidden worksheet that hosts the formulas
var DATA_MODE_PROP = 'DATA_MODE';
var DATA_MODE_DAY_PROP = 'DATA_MODE_DAY';

/**
 * Which data source is live? Probes Groww once a day and caches the verdict,
 * so a 403 does not cost a request on every candidate.
 */
function dataMode_(forceRecheck) {
  var p = props_();
  if (!forceRecheck) {
    var cached = p.getProperty(DATA_MODE_PROP);
    var day = p.getProperty(DATA_MODE_DAY_PROP);
    if (cached && day === istDay_()) return cached;
  }

  var mode = 'ANALYSIS_ONLY';
  try {
    var res = growwGet_(GROWW.LTP, { segment: 'CASH', exchange_symbols: 'NSE_RELIANCE' });
    if (res && res.code >= 200 && res.code < 300) mode = 'FULL';
  } catch (e) { /* any failure means we assume the add-on is absent */ }

  p.setProperty(DATA_MODE_PROP, mode);
  p.setProperty(DATA_MODE_DAY_PROP, istDay_());
  audit_('DATA', 'Data mode for ' + istDay_() + ': ' + mode);
  return mode;
}

/** The hidden worksheet that GOOGLEFINANCE formulas are evaluated in. */
function gfSheet_() {
  var ss = SpreadsheetApp.getActive();
  var sh = ss.getSheetByName(GF_SHEET);
  if (!sh) {
    sh = ss.insertSheet(GF_SHEET);
    sh.hideSheet();
  }
  return sh;
}

/**
 * Daily OHLCV for an NSE equity, newest LAST.
 *
 * GOOGLEFINANCE returns a header row plus one row per session:
 *   Date | Open | High | Low | Close | Volume
 *
 * @return {Array<{date:Date,open:number,high:number,low:number,
 *                 close:number,volume:number}>}
 */
function gfDailyCandles_(symbol, calendarDays) {
  var sh = gfSheet_();
  sh.clear();

  var days = calendarDays || 180;
  var end = new Date();
  var start = new Date(end.getTime() - days * 24 * 3600 * 1000);
  var fmt = function (d) {
    return 'DATE(' + d.getFullYear() + ',' + (d.getMonth() + 1) + ',' +
           d.getDate() + ')';
  };

  var ticker = 'NSE:' + String(symbol).toUpperCase().replace(/[^A-Z0-9&-]/g, '');
  var formula = '=GOOGLEFINANCE("' + ticker + '","all",' + fmt(start) + ',' +
                fmt(end) + ',"DAILY")';
  sh.getRange('A1').setFormula(formula);
  SpreadsheetApp.flush();

  // GOOGLEFINANCE resolves asynchronously; give it a moment to populate.
  var values = null;
  for (var attempt = 0; attempt < 10; attempt++) {
    values = sh.getDataRange().getValues();
    if (values.length > 2) break;
    Utilities.sleep(600);
  }
  if (!values || values.length < 3) {
    throw new Error('GOOGLEFINANCE returned no rows for ' + ticker +
      '. Check the NSE symbol spelling, or the ticker may not be covered.');
  }
  // Row 0 is the header. A #N/A error lands as a string in A1.
  if (typeof values[0][0] === 'string' && values[0][0].indexOf('#') === 0) {
    throw new Error('GOOGLEFINANCE error for ' + ticker + ': ' + values[0][0]);
  }

  var out = [];
  for (var i = 1; i < values.length; i++) {
    var r = values[i];
    if (!(r[0] instanceof Date)) continue;
    out.push({ date: r[0], open: Number(r[1]), high: Number(r[2]),
               low: Number(r[3]), close: Number(r[4]), volume: Number(r[5]) });
  }
  out.sort(function (a, b) { return a.date - b.date; });
  return out;
}

/**
 * Roll daily bars into weekly ones — the form every structure rule wants.
 * A week's high is its highest high, its low the lowest low, its close the
 * last session's close, its volume the sum.
 *
 * Exposed separately from gfDailyCandles_ so it can be tested without a
 * spreadsheet attached.
 */
function toWeekly_(daily) {
  if (!daily || !daily.length) return [];
  var weeks = {}, order = [];

  for (var i = 0; i < daily.length; i++) {
    var d = daily[i];
    var key = weekKey_(d.date);
    if (!weeks[key]) {
      weeks[key] = { key: key, high: d.high, low: d.low, close: d.close,
                     open: d.open, volume: d.volume, start: d.date };
      order.push(key);
    } else {
      var w = weeks[key];
      if (d.high > w.high) w.high = d.high;
      if (d.low < w.low) w.low = d.low;
      w.close = d.close;          // daily is sorted, so the last wins
      w.volume += d.volume;
    }
  }
  return order.map(function (k) { return weeks[k]; });
}

/** ISO-ish week key: the Monday of that date's week, as yyyy-MM-dd. */
function weekKey_(date) {
  var d = new Date(date.getTime());
  var dow = d.getDay();                      // 0 Sun .. 6 Sat
  var back = (dow === 0) ? 6 : (dow - 1);    // Monday starts the week
  d.setDate(d.getDate() - back);
  var mm = ('0' + (d.getMonth() + 1)).slice(-2);
  var dd = ('0' + d.getDate()).slice(-2);
  return d.getFullYear() + '-' + mm + '-' + dd;
}

/**
 * The shape 24_Discovery.gs asks for: { highs, lows, volumes, lastClose }.
 * Prefers Groww when the add-on is live, falls back to GOOGLEFINANCE.
 */
function weeklyBars_(symbol, weeks) {
  var want = weeks || 6;
  var daily;

  if (dataMode_() === 'FULL' && typeof growwCandles_ === 'function') {
    try {
      daily = growwCandles_(symbol, want * 9);   // ~9 calendar days per week
    } catch (e) { daily = null; }
  }
  if (!daily || !daily.length) {
    daily = gfDailyCandles_(symbol, want * 9);
  }

  var wk = toWeekly_(daily).slice(-want);
  return {
    highs:  wk.map(function (w) { return w.high; }),
    lows:   wk.map(function (w) { return w.low; }),
    volumes: wk.map(function (w) { return w.volume; }),
    lastClose: wk.length ? wk[wk.length - 1].close : null,
    source: (dataMode_() === 'FULL') ? 'groww' : 'googlefinance'
  };
}

/** Today's close for one NSE equity. Used by the trigger check. */
function gfLastClose_(symbol) {
  var d = gfDailyCandles_(symbol, 10);
  return d.length ? d[d.length - 1].close : null;
}

/**
 * Diagnostic: which source is live, and does the fallback actually work?
 */
function diagDataSource() {
  var mode = dataMode_(true);
  var L = ['Data source — ' + istDay_(), ''];
  L.push('Groww Live Data add-on: ' +
         (mode === 'FULL' ? 'ACTIVE' : 'NOT AVAILABLE (403 on /v1/live-data/*)'));
  L.push('Mode: ' + mode);
  L.push('');

  if (mode === 'FULL') {
    L.push('Everything runs: structure, indicators, option chain, sizing,');
    L.push('and (once DRY_RUN is off) orders.');
  } else {
    L.push('ANALYSIS_ONLY. What still works, on free GOOGLEFINANCE data:');
    L.push('  - weekly structure (the highs/lows rules)');
    L.push('  - ADX, DI, supertrend, ATR');
    L.push('  - the compression screen');
    L.push('  - the trigger book and its daily close check');
    L.push('  -> you get ALERTS naming the stock and the level.');
    L.push('');
    L.push('What does NOT work without the add-on:');
    L.push('  - option LTP, bid/ask, open interest, greeks, the chain');
    L.push('  -> so no strike is picked, nothing is sized, no order is placed.');
    L.push('     You trade the alert manually, as we have been doing.');
    L.push('');
    L.push('Testing the fallback on RELIANCE...');
    try {
      var w = weeklyBars_('RELIANCE', 4);
      L.push('  OK — ' + w.highs.length + ' weekly bars, last close ' +
             round2_(w.lastClose) + ', source ' + w.source);
    } catch (e) {
      L.push('  FAILED: ' + e.message);
      L.push('  (this needs the script bound to a Sheet, not run standalone)');
    }
  }

  var msg = L.join('\n');
  Logger.log(msg);
  try {
    if (SpreadsheetApp.getActive()) {
      SpreadsheetApp.getUi().alert('Data source', msg,
        SpreadsheetApp.getUi().ButtonSet.OK);
    }
  } catch (e2) {}
  return msg;
}
