/**
 * discovery.cjs — tests for 24_Discovery.gs and the 18 Dec gate patches.
 *
 *   node test/discovery.cjs
 *
 * Every weekly bar below was pulled from the Groww API during December 2026
 * and is reproduced exactly. Where a case has a known outcome, the expected
 * answer is the decision that actually worked.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const SRC = path.join(__dirname, '..', 'apps-script');

const props = {};
const sandbox = {
  console, Math, Date, JSON, Number, String, Boolean, Array, Object, Error,
  isNaN, parseInt, parseFloat, RegExp, Infinity,
  Logger: { log: () => {} },
  Utilities: { sleep: () => {}, formatDate: () => '' },
  PropertiesService: {
    getScriptProperties: () => ({
      getProperty: (k) => (k in props ? props[k] : null),
      setProperty: (k, v) => { props[k] = v; },
      deleteProperty: (k) => { delete props[k]; }
    })
  },
  LockService: { getScriptLock: () => ({ waitLock: () => {}, releaseLock: () => {} }) },
  UrlFetchApp: { fetch() { throw new Error('network call attempted'); } },
  MailApp: { sendEmail() {} },
  Session: { getEffectiveUser: () => ({ getEmail: () => 't@e.com' }) },
  ScriptApp: { getProjectTriggers: () => [] },
  SpreadsheetApp: { getActive: () => null }
};
const ctx = vm.createContext(sandbox);
for (const f of ['00_Config.gs','14_Util.gs','15_Costs.gs','16_Hold.gs',
                 '17_Gate.gs','24_Discovery.gs','25_Fallback.gs']) {
  const p = path.join(SRC, f);
  if (fs.existsSync(p)) vm.runInContext(fs.readFileSync(p, 'utf8'), ctx, { filename: f });
}

let pass = 0, fail = 0; const results = [];
function check(name, fn) {
  try {
    const r = fn();
    if (r === true || r === undefined) { pass++; results.push(['PASS', name, '']); }
    else { fail++; results.push(['FAIL', name, String(r)]); }
  } catch (e) { fail++; results.push(['FAIL', name, e.message]); }
}
const R = ctx;

// ===================== COMPRESSION SCREEN =============================
// SUNPHARMA, the four weeks ENDING 7 Dec — before the 14 Dec week that broke
// out on 2.7x volume and ran to 2,176. This is the shape we were blind to.
const SUN_PRE = {
  symbol: 'SUNPHARMA',
  weeklyHighs: [1914.80, 1931.00, 1970.00, 1947.80],
  weeklyLows:  [1856.80, 1851.50, 1872.40, 1883.70],
  spot: 1927.00                      // 7 Dec close
};

check('compression FLAGS the SUNPHARMA base that broke out a week later', () => {
  const r = R.compressionScan_(SUN_PRE);
  if (!r.watch) return 'not flagged: ' + r.reasons.join('; ');
  return true;
});

check('compression trigger is the lid (1970.00), a CLOSE above it', () => {
  const r = R.compressionScan_(SUN_PRE);
  return r.trigger === 1970 ? true : 'trigger was ' + r.trigger;
});

// A downtrend must NOT look like a coil. WAAREEENER, four weeks to 23 Nov.
check('compression REJECTS WAAREEENER (12.69% base, not a coil)', () => {
  const r = R.compressionScan_({
    symbol: 'WAAREEENER',
    weeklyHighs: [2473.80, 2629.90, 2578.90, 2497.10],
    weeklyLows:  [2296.10, 2371.50, 2375.10, 2365.00],
    spot: 2377.00
  });
  return r.watch === false ? true : 'wrongly flagged as compressed';
});

// A stock already running must NOT look like a coil. PRESTIGE +30.6%/5wk.
check('compression REJECTS PRESTIGE mid-advance (22% base)', () => {
  const r = R.compressionScan_({
    symbol: 'PRESTIGE',
    weeklyHighs: [1650.00, 1700.00, 1704.10, 1856.80],
    weeklyLows:  [1448.10, 1571.70, 1619.00, 1661.50],
    spot: 1796.70
  });
  return r.watch === false ? true : 'wrongly flagged as compressed';
});

// A decline must NOT look like a coil. CUB, four weeks to 14 Dec.
check('compression REJECTS CUB in a confirmed downtrend', () => {
  const r = R.compressionScan_({
    symbol: 'CUB',
    weeklyHighs: [253.99, 238.71, 221.99, 213.75],
    weeklyLows:  [231.76, 210.64, 202.26, 192.38],
    spot: 206.80
  });
  return r.watch === false ? true : 'wrongly flagged as compressed';
});

check('compression refuses to judge without 4 weekly bars', () => {
  const r = R.compressionScan_({ symbol: 'X', weeklyHighs: [10, 11],
                                 weeklyLows: [9, 9.5], spot: 10.5 });
  return r.watch === false && /insufficient/.test(r.detail)
    ? true : 'should have refused';
});

// ===================== VOLUME-SPIKE LOW ===============================
// WAAREEENER, 18 Dec: the 2,085.00 low printed on 8.31m vs a ~2.9m average.
check('WAAREEENER 2,085 low is flagged as capitulation (2.9x volume)', () => {
  const r = R.volumeSpikeLow_(
    [2375.10, 2365.00, 2323.80, 2310.60, 2085.00],
    [2794963, 2022364, 2625735, 2896617, 8308517]);
  if (!r.isSpike) return 'not flagged, multiple=' + r.multiple;
  return r.multiple >= 2.0 ? true : 'multiple too low: ' + r.multiple;
});

// CUB, same day: 192.38 on 33.0m against a ~25.6m average = 1.29x. NOT a spike.
check('CUB 192.38 low is NOT capitulation (1.29x) so the put stays valid', () => {
  const r = R.volumeSpikeLow_(
    [228.85, 231.76, 210.64, 202.26, 192.38],
    [31760268, 21107386, 43123493, 26805243, 33006203]);
  return r.isSpike === false ? true
    : 'wrongly flagged, multiple=' + r.multiple;
});

check('volume-spike check fails safe when volumes are missing', () => {
  const r = R.volumeSpikeLow_([10, 9, 8], null);
  return r.isSpike === false && /unavailable/.test(r.detail)
    ? true : 'should report unavailable';
});

// ===================== LOT SIZE =======================================
check('SUNPHARMA lot resolves to 700, not the 350 I quoted on 18 Dec', () => {
  const r = R.resolveLotSize_('SUNPHARMA', null);
  return r.size === 700 ? true : 'got ' + r.size;
});

check('CUB lot resolves to 2325, not the 1750 I quoted', () => {
  const r = R.resolveLotSize_('CUB', null);
  return r.size === 2325 ? true : 'got ' + r.size;
});

check('a live lot from the contract master beats the cache', () => {
  const r = R.resolveLotSize_('SUNPHARMA', 1400);
  return (r.size === 1400 && r.source === 'live') ? true : JSON.stringify(r);
});

check('an unknown underlying reports source=unknown, never a guess', () => {
  const r = R.resolveLotSize_('NOTAREALTICKER', null);
  return (r.size === 0 && r.source === 'unknown') ? true : JSON.stringify(r);
});

// ===================== POSITION SIZE ==================================
// MOTILALOFS 1240 CE: 775 x 68.00 = Rs 52,700 on a Rs 1 lakh account.
check('MOTILALOFS at 52% of capital is REFUSED', () => {
  const r = R.sizeCheck_({ entryPrice: 68.00, priceAtStop: 22.00,
                           lotSize: 775, capital: 100000 });
  if (r.ok) return 'should have failed: ' + r.detail;
  return Math.abs(r.premium - 52700) < 1 ? true : 'premium ' + r.premium;
});

// CUB 210 PE at the size actually available: 7.00 x 2325 = Rs 16,275.
check('CUB 210 PE at Rs 16,275 on Rs 1.62L passes both caps', () => {
  const r = R.sizeCheck_({ entryPrice: 7.00, priceAtStop: 3.50,
                           lotSize: 2325, capital: 162414 });
  return r.ok === true ? true : 'rejected: ' + r.detail;
});

// SUNPHARMA 2100 CE at the REAL lot of 700: 66 x 700 = Rs 46,200 = 28%.
check('SUNPHARMA 2100 CE at the real 700 lot is 28% of capital', () => {
  const r = R.sizeCheck_({ entryPrice: 66.00, priceAtStop: 20.00,
                           lotSize: 700, capital: 162414 });
  return Math.abs(r.premiumPct - 0.2845) < 0.002
    ? true : 'premiumPct ' + r.premiumPct;
});

// ===================== TRIGGER BOOK ===================================
check('a trigger set on 10 Dec fires on the 7 Dec-style close above it', () => {
  R.saveTrigger_({ id: 'indigo-breakout', underlying: 'INDIGO',
                   direction: 'above', level: 5765,
                   note: 'five-week ceiling', setOn: '2026-12-10' });
  const fired = R.checkTriggers_({ INDIGO: 5820 });
  if (fired.length !== 1) return 'fired ' + fired.length + ' triggers';
  return fired[0].underlying === 'INDIGO' ? true : JSON.stringify(fired[0]);
});

check('the same trigger does not fire twice', () => {
  const again = R.checkTriggers_({ INDIGO: 5830 });
  return again.length === 0 ? true : 'fired again';
});

check('a trigger below its level stays quiet', () => {
  R.saveTrigger_({ id: 'bse-breakout', underlying: 'BSE',
                   direction: 'above', level: 4175, setOn: '2026-12-09' });
  const fired = R.checkTriggers_({ BSE: 4106.90 });
  return fired.length === 0 ? true : 'fired early';
});

check('a DOWNSIDE trigger fires on a close below its level', () => {
  R.saveTrigger_({ id: 'tcs-breakdown', underlying: 'TCS',
                   direction: 'below', level: 2408.20, setOn: '2026-11-12' });
  const fired = R.checkTriggers_({ TCS: 2390.00 });
  return fired.length === 1 ? true : 'fired ' + fired.length;
});

// ===================== GATE: ITM TIME-VALUE TEST ======================
// SUNPHARMA 18 Dec. Spot 2,166.20; prev close 2,075.00.
function sunCandidate(strike, ask, prevPrice, dayChg) {
  return {
    symbol: 'SUNPHARMA26DEC' + strike + 'CE', underlying: 'SUNPHARMA',
    right: 'CE', strike: strike, spot: 2166.20, ask: ask, bid: ask - 0.5,
    prevOptionPrice: prevPrice, prevSpot: 2075.00,
    lotSize: 700, optionDayChangePct: dayChg,
    oi: 3551, oiDayChangePct: -0.129,
    stUpperBand: 2185.58, stLowerBand: 1969.32, stDirection: 1,
    adx: 43.97, plusDI: 40.61, minusDI: 4.99, atr: 48.49,
    daysToExpiry: 7, depthLots: 5, sector: 'PHARMA', sectorPositions: 0,
    weeklyHighs: [1931.00, 1970.00, 1947.80, 2176.00],
    weeklyLows:  [1851.50, 1872.40, 1883.70, 1949.00],
    hasEventBeforeExpiry: false
  };
}

check('SUNPHARMA 2100 CE +244% PASSES: its time value fell 21.10 -> 4.65', () => {
  const g = R.runGate(sunCandidate(2100, 71.65, 21.10, 2.4408));
  const iv = g.checks.find(c => c.name === 'IV_INFLATION');
  return iv.ok === true ? true : 'blocked: ' + iv.detail;
});

check('SUNPHARMA 2160 CE +304% FAILS: its time value rose 7.55 -> 24.30', () => {
  const g = R.runGate(sunCandidate(2160, 30.50, 7.55, 3.0397));
  const iv = g.checks.find(c => c.name === 'IV_INFLATION');
  return iv.ok === false ? true : 'wrongly allowed: ' + iv.detail;
});

check('with no prior-day data the strict raw cap still applies', () => {
  const c = sunCandidate(2100, 71.65, 21.10, 2.4408);
  delete c.prevOptionPrice; delete c.prevSpot;
  const g = R.runGate(c);
  const iv = g.checks.find(c2 => c2.name === 'IV_INFLATION');
  return iv.ok === false && /raw cap/.test(iv.detail)
    ? true : 'should fail closed: ' + iv.detail;
});

// ===================== GATE: PUT HEADROOM WHEN ST IS DOWN =============
// WAAREEENER 18 Dec: stLowerBand 2,240.81 sits 141 points ABOVE spot.
check('a put whose stLowerBand is ABOVE spot uses the weekly low instead', () => {
  const g = R.runGate({
    symbol: 'WAAREEENER26DEC2000PE', underlying: 'WAAREEENER',
    right: 'PE', strike: 2000, spot: 2099.90, ask: 19.45, bid: 18.95,
    lotSize: 275, optionDayChangePct: 10.44,
    oi: 1370, oiDayChangePct: 14.93,
    stUpperBand: 2440.56, stLowerBand: 2240.81, stDirection: -1,
    adx: 22.20, plusDI: 13.82, minusDI: 38.08, atr: 70.04,
    daysToExpiry: 7, depthLots: 5, sector: 'RENEW', sectorPositions: 0,
    weeklyHighs: [2497.10, 2449.80, 2456.90, 2421.00],
    weeklyLows:  [2365.00, 2323.80, 2310.60, 2085.00],
    hasEventBeforeExpiry: false
  });
  // 2000 - 2085.00 (lowest weekly low) = -85, still negative and still a
  // fail — but for the RIGHT reason, the chart, not an inactive band.
  const hr = g.checks.find(c => c.name === 'HEADROOM');
  return /-85/.test(hr.detail) ? true : 'headroom read: ' + hr.detail;
});

check('WAAREEENER put is blocked by the capitulation-low rule too', () => {
  const g = R.runGate({
    symbol: 'WAAREEENER26DEC2200PE', underlying: 'WAAREEENER',
    right: 'PE', strike: 2200, spot: 2099.90, ask: 123.00, bid: 121.00,
    lotSize: 275, optionDayChangePct: 13.47,
    oi: 705, oiDayChangePct: 0.91,
    stUpperBand: 2440.56, stLowerBand: 2240.81, stDirection: -1,
    adx: 22.20, plusDI: 13.82, minusDI: 38.08, atr: 70.04,
    daysToExpiry: 7, depthLots: 5, sector: 'RENEW', sectorPositions: 0,
    weeklyHighs: [2497.10, 2449.80, 2456.90, 2421.00],
    weeklyLows:  [2365.00, 2323.80, 2310.60, 2085.00],
    weeklyVolumes: [2022364, 2625735, 2896617, 8308517],
    hasEventBeforeExpiry: false
  });
  const cap = g.checks.find(c => c.name === 'NO_CAPITULATION_LOW');
  if (!cap) return 'capitulation check did not run';
  return cap.ok === false ? true : 'should have blocked: ' + cap.detail;
});

// ===================== GATE: SIZE CHECKS WIRED IN =====================
check('the gate refuses to size a trade when the lot is unknown', () => {
  const c = sunCandidate(2100, 71.65, 21.10, 2.4408);
  c.underlying = 'NOTAREALTICKER'; c.lotSize = 0; c.priceAtStop = 20;
  const g = R.runGate(c);
  const k = g.checks.find(x => x.name === 'LOT_SIZE_KNOWN');
  return k && k.ok === false ? true : 'should have refused';
});

check('the gate blocks a position that is 52% of capital', () => {
  const c = sunCandidate(2100, 68.00, 21.10, 2.4408);
  c.underlying = 'MOTILALOFS'; c.lotSize = 775;
  c.priceAtStop = 22.00; c.capital = 100000;
  const g = R.runGate(c);
  const k = g.checks.find(x => x.name === 'POSITION_SIZE');
  return k && k.ok === false ? true : 'should have blocked';
});

// ===================== REGRESSION: the old rules still hold ===========
check('REGRESSION: AXISBANK 1440 CE at 0% intrinsic is still refused', () => {
  const g = R.runGate({
    symbol: 'AXISBANK26DEC1440CE', underlying: 'AXISBANK', right: 'CE',
    strike: 1440, spot: 1427.00, ask: 32.00, bid: 31.50,
    prevOptionPrice: 30.00, prevSpot: 1425.00,
    lotSize: 625, optionDayChangePct: 0.06,
    oi: 1200, oiDayChangePct: 0.05,
    stUpperBand: 1500, stLowerBand: 1380, stDirection: 1,
    adx: 42, plusDI: 30, minusDI: 10, atr: 21.00,
    daysToExpiry: 19, depthLots: 5, sector: 'BANK', sectorPositions: 0,
    weeklyHighs: [1457.20, 1462.70, 1470.00], weeklyLows: [1380, 1383, 1426.80],
    hasEventBeforeExpiry: false
  });
  const i = g.checks.find(c => c.name === 'INTRINSIC');
  return i.ok === false ? true : 'the 0%-intrinsic rule regressed';
});

check('REGRESSION: ITC-style flat lows still block a put', () => {
  const s = R.structureForShort_(
    [269.80, 267.40, 264.85], [256.95, 254.80, 252.85]);
  return s.ok === false ? true : 'the ITC rule regressed';
});

// ===================== WEEKLY AGGREGATION (25_Fallback) ===============
// Without the Live Data add-on, weekly bars are rolled up from free daily
// GOOGLEFINANCE data. Every structure rule reads these, so the roll-up is
// load-bearing: a wrong week boundary silently changes every verdict.
const D = (y, m, d) => new Date(y, m - 1, d);

check('Mon and Fri of one week share a week key', () =>
  R.weekKey_(D(2026,12,14)) === R.weekKey_(D(2026,12,18))
    ? true : 'keys differ');

check('Sunday belongs to the week that started the previous Monday', () =>
  R.weekKey_(D(2026,12,20)) === R.weekKey_(D(2026,12,14))
    ? true : 'Sunday split into its own week');

check('the next Monday starts a new week', () =>
  R.weekKey_(D(2026,12,21)) !== R.weekKey_(D(2026,12,14))
    ? true : 'weeks did not roll over');

check('a weekly bar takes the highest high, lowest low and LAST close', () => {
  const w = R.toWeekly_([
    { date: D(2026,12,14), open:100, high:110, low:95,  close:105, volume:10 },
    { date: D(2026,12,15), open:105, high:120, low:103, close:118, volume:20 },
    { date: D(2026,12,18), open:118, high:119, low:90,  close:92,  volume:30 },
    { date: D(2026,12,21), open:92,  high:99,  low:91,  close:98,  volume:40 }
  ]);
  if (w.length !== 2) return 'expected 2 weeks, got ' + w.length;
  const a = w[0];
  if (a.high !== 120) return 'high ' + a.high;
  if (a.low !== 90) return 'low ' + a.low;
  if (a.close !== 92) return 'close ' + a.close + ' (must be the last session)';
  if (a.volume !== 60) return 'volume ' + a.volume;
  return true;
});

check('an empty day list yields no weekly bars rather than throwing', () =>
  R.toWeekly_([]).length === 0 ? true : 'should be empty');

// ===================== REPORT =========================================
for (const [st, n, d] of results) {
  if (st === 'FAIL') console.log(`  ${st}  ${n}${d ? '  -- ' + d : ''}`);
}
console.log(`\ndiscovery.cjs: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
