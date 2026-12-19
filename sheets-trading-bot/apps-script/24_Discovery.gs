/**
 * 24_Discovery.gs — the layer that finds moves BEFORE they happen, and the
 * checks the gate was missing.
 *
 * WHY THIS FILE EXISTS
 * --------------------
 * 17_Gate.gs is a confirmation gate. It demands three rising weekly highs,
 * ADX >= 40 and a DI ratio >= 2.5. Those are the fingerprints of a trend that
 * has ALREADY proven itself. That is deliberate and it is why the gate's
 * verdicts have been right.
 *
 * But it makes the system structurally blind to one whole family of trade:
 * the stock that coils under resistance for weeks on falling volume and then
 * detonates on news.
 *
 *   BHARATFORG, 9 Dec 2026. A consortium holding a 50% Bharat Forge stake was
 *   named L1 for the Rs 15,000 cr AMCA fighter programme. The stock +6.70%,
 *   its 2000 CE +339% in one session. Our gate could not have been in it:
 *   on 8 Dec the stock had ADX 23.95 and no sequence of rising highs. By the
 *   time it qualified, the move was priced.
 *
 *   What WAS visible on 8 Dec: a floor at 1,680-1,689 tested four times,
 *   lows rising 1,705 -> 1,772 -> 1,803, and a tightening range under a
 *   1,884.70 ceiling. The 2000 CE was Rs 11.30.
 *
 * compressionScan_() screens for exactly that shape, so the basket carries
 * pre-positioned candidates alongside confirmed trends. It does NOT relax the
 * gate: a compression candidate is a WATCH with a trigger level, never an
 * auto-buy. The gate still decides the entry once the trigger fires.
 */

var DISCOVERY_DEFAULTS = {
  // ---- compression screen ----
  COMPRESS_MIN_WEEKS: 4,          // need a base, not a pause
  COMPRESS_MAX_RANGE_PCT: 0.12,   // whole base inside 12% top-to-bottom
  COMPRESS_TIGHTENING_RATIO: 0.90,// last week's range vs the base's AVERAGE
                                  // week. Measuring against the FIRST week
                                  // alone fails on one noisy bar: SUNPHARMA's
                                  // pre-breakout base (16 Nov - 7 Dec) ran
                                  // 58.00 / 79.50 / 97.60 / 64.10, so
                                  // last/first = 1.11 and the real coil was
                                  // rejected. last/avg = 0.86 catches it.
  COMPRESS_MIN_RISING_LOWS: 2,    // the floor must be lifting
  COMPRESS_MAX_CEILING_DIST: 0.06,// spot within 6% of the lid it must clear

  // ---- volume-spike low (the TATASTEEL / WAAREEENER rule) ----
  VOLSPIKE_MULTIPLE: 2.0,         // >= 2x the trailing average = capitulation
  VOLSPIKE_LOOKBACK: 6,           // weeks of volume to average

  // ---- position sizing ----
  MAX_TRADE_RISK_PCT: 0.20,       // loss at the stop, as a share of capital
  MAX_TRADE_PREMIUM_PCT: 0.30     // premium out, as a share of capital
};

function discCfg_(key) {
  var all = (typeof cfg === 'function') ? cfg() : null;
  var v = (all && key in all) ? all[key] : undefined;
  if (v === undefined || v === null || v === '') return DISCOVERY_DEFAULTS[key];
  return isNaN(Number(v)) ? DISCOVERY_DEFAULTS[key] : Number(v);
}

/**
 * COMPRESSION SCREEN — find the coil before the break.
 *
 * @param {Object} s
 * @param {Array<number>} s.weeklyHighs  oldest -> newest
 * @param {Array<number>} s.weeklyLows   oldest -> newest
 * @param {number} s.spot
 * @param {string} s.symbol
 * @return {{watch:boolean, trigger:number|null, reasons:Array<string>, detail:string}}
 *
 * A pass means: put this on the watchlist with a trigger. It does NOT mean buy.
 */
function compressionScan_(s) {
  var reasons = [];
  var H = s.weeklyHighs || [], L = s.weeklyLows || [];
  var need = discCfg_('COMPRESS_MIN_WEEKS');

  if (H.length < need || L.length < need) {
    return { watch: false, trigger: null,
             reasons: ['need >= ' + need + ' weekly bars, have ' +
                       Math.min(H.length, L.length)],
             detail: 'insufficient history' };
  }

  var h = H.slice(-need), l = L.slice(-need);
  var top = Math.max.apply(null, h);
  var bottom = Math.min.apply(null, l);
  var rangePct = top > 0 ? (top - bottom) / top : 1;

  // 1. The whole base must be tight. A 25% swing is not a coil.
  var tightEnough = rangePct <= discCfg_('COMPRESS_MAX_RANGE_PCT');
  if (!tightEnough) {
    reasons.push('base spans ' + round2_(rangePct * 100) + '% (cap ' +
                 round2_(discCfg_('COMPRESS_MAX_RANGE_PCT') * 100) + '%)');
  }

  // 2. The most recent week should be tighter than the base's typical week.
  //    This is the "contraction" that separates a coil from a drifting
  //    sideways market. Measured against the AVERAGE week, not the first one,
  //    because a single wide bar anywhere in the base otherwise vetoes it.
  var ranges = [];
  for (var r = 0; r < need; r++) ranges.push(h[r] - l[r]);
  var avgRange = ranges.reduce(function (a, b) { return a + b; }, 0) / need;
  var lastRange = ranges[need - 1];
  var ratio = avgRange > 0 ? lastRange / avgRange : 99;
  var tightening = ratio <= discCfg_('COMPRESS_TIGHTENING_RATIO');
  if (!tightening) {
    reasons.push('range not contracting: last/avg = ' + round2_(ratio) +
                 ' (need <= ' + discCfg_('COMPRESS_TIGHTENING_RATIO') + ')');
  }

  // 3. The floor must be rising. A flat floor under a flat lid is a box that
  //    can break either way; a RISING floor under a fixed lid is pressure.
  //    This is the long-side mirror of the ITC rule (Rs 6,054.75): there a
  //    flat floor under falling highs meant "do not short". Here a rising
  //    floor under a flat lid means "get ready to buy".
  var risingLows = 0;
  for (var i = 1; i < l.length; i++) if (l[i] > l[i - 1]) risingLows++;
  var floorLifting = risingLows >= discCfg_('COMPRESS_MIN_RISING_LOWS');
  if (!floorLifting) {
    reasons.push('lows ' + l.join(' -> ') + ' lift only ' + risingLows +
                 ' of ' + (l.length - 1) + ' weeks (need ' +
                 discCfg_('COMPRESS_MIN_RISING_LOWS') + ')');
  }

  // 4. Price must be NEAR the lid. A coil 20% below its ceiling is not about
  //    to clear it, and a trigger that far away is not actionable.
  var distToCeiling = top > 0 ? (top - s.spot) / top : 1;
  var nearCeiling = distToCeiling >= 0 &&
                    distToCeiling <= discCfg_('COMPRESS_MAX_CEILING_DIST');
  if (!nearCeiling) {
    reasons.push('spot ' + round2_(s.spot) + ' is ' +
                 round2_(distToCeiling * 100) + '% from the ' + round2_(top) +
                 ' lid (cap ' +
                 round2_(discCfg_('COMPRESS_MAX_CEILING_DIST') * 100) + '%)');
  }

  var watch = tightEnough && tightening && floorLifting && nearCeiling;

  return {
    watch: watch,
    // The trigger is a CLOSE above the lid, never an intraday touch. BANKBARODA
    // traded 289.25 on 9 Dec and closed 292.45; an intraday rule would have
    // stopped us out of a position that went on to pay.
    trigger: watch ? round2_(top) : null,
    reasons: reasons,
    detail: watch
      ? ('coiled: base ' + round2_(rangePct * 100) + '% wide, range ratio ' +
         round2_(ratio) + ', ' + risingLows + ' rising lows, lid ' +
         round2_(top) + ' is ' + round2_(distToCeiling * 100) + '% away')
      : 'not compressed'
  };
}

/**
 * VOLUME-SPIKE LOW — a capitulation low is support until proven otherwise.
 *
 * Set 1 Dec after TATASTEEL: its 156.70 low came on 396.3m shares, 3.4x the
 * trailing average, and the next week made a HIGHER low on one-eighth the
 * volume. We withdrew that put and were right.
 *
 * Re-confirmed 18 Dec on WAAREEENER: the 2,085.00 low printed on 8.31m vs a
 * 2.9m average (2.9x). Three lower highs and four lower lows said "short";
 * this rule said wait, and it is the rule that outranks them.
 *
 * @return {{isSpike:boolean, multiple:number, detail:string}}
 */
function volumeSpikeLow_(weeklyLows, weeklyVolumes) {
  var L = weeklyLows || [], V = weeklyVolumes || [];
  if (L.length < 2 || V.length !== L.length) {
    return { isSpike: false, multiple: 0, detail: 'volume history unavailable' };
  }
  // Which week made the lowest low?
  var lowIdx = 0;
  for (var i = 1; i < L.length; i++) if (L[i] < L[lowIdx]) lowIdx = i;

  var look = discCfg_('VOLSPIKE_LOOKBACK');
  var prior = [];
  for (var j = Math.max(0, lowIdx - look); j < lowIdx; j++) prior.push(V[j]);
  if (!prior.length) {
    return { isSpike: false, multiple: 0, detail: 'no prior volume to compare' };
  }
  var avg = prior.reduce(function (a, b) { return a + b; }, 0) / prior.length;
  var mult = avg > 0 ? V[lowIdx] / avg : 0;
  var isSpike = mult >= discCfg_('VOLSPIKE_MULTIPLE');

  return {
    isSpike: isSpike,
    multiple: round2_(mult),
    detail: 'lowest low ' + round2_(L[lowIdx]) + ' on ' + round2_(mult) +
            'x the ' + prior.length + '-week average volume' +
            (isSpike ? ' — CAPITULATION, treat that low as support' : '')
  };
}

/**
 * POSITION SIZE — what the trade loses if the stock reaches its stop.
 *
 * Replaces "premium <= 25% of capital", which is the wrong metric. The number
 * that matters is the loss AT THE STOP, not the cash deployed.
 *
 * 10 Dec: MOTILALOFS 1240 CE, 775 x Rs 68.00 = Rs 52,700 = 52% of a Rs 1 lakh
 * account, in ONE position, because the lot size was never multiplied out
 * before the trade was named.
 *
 * @return {{ok:boolean, premium:number, lossAtStop:number,
 *           premiumPct:number, riskPct:number, detail:string}}
 */
function sizeCheck_(p) {
  var capital = p.capital || (typeof cfg === 'function' ? cfg().CAPITAL : 100000);
  var premium = p.entryPrice * p.lotSize;
  var lossAtStop = Math.max(0, (p.entryPrice - p.priceAtStop)) * p.lotSize;
  var premiumPct = capital > 0 ? premium / capital : 1;
  var riskPct = capital > 0 ? lossAtStop / capital : 1;

  var maxRisk = discCfg_('MAX_TRADE_RISK_PCT');
  var maxPrem = discCfg_('MAX_TRADE_PREMIUM_PCT');
  var ok = riskPct <= maxRisk && premiumPct <= maxPrem;

  return {
    ok: ok,
    premium: round2_(premium),
    lossAtStop: round2_(lossAtStop),
    premiumPct: round4_(premiumPct),
    riskPct: round4_(riskPct),
    detail: 'premium Rs ' + round2_(premium) + ' (' +
            round2_(premiumPct * 100) + '% of capital), loss at stop Rs ' +
            round2_(lossAtStop) + ' (' + round2_(riskPct * 100) + '%)' +
            (ok ? '' : ' — OVER the ' + round2_(maxRisk * 100) +
                   '% risk / ' + round2_(maxPrem * 100) + '% premium cap')
  };
}

/**
 * LOT SIZE — never guess it, and never let a trade be named without it.
 *
 * 18 Dec, both wrong and both in the same message: SUNPHARMA quoted at a lot
 * of 350 when it is 700 (so a Rs 23,100 position was really Rs 46,200, over
 * the cap), and CUB at 1,750 when it is 2,325.
 *
 * Cached lots are a convenience, not a source of truth: NSE revises them.
 * resolveLotSize_ returns {size, source} and the caller MUST refuse to size a
 * trade when source is 'unknown'.
 */
var LOT_SIZE_CACHE = {
  NIFTY: 65, BANKNIFTY: 35,
  SUNPHARMA: 700, CUB: 2325, BANKBARODA: 2925, AXISBANK: 625,
  ICICIBANK: 700, CHOLAFIN: 625, MOTILALOFS: 775, DATAPATTNS: 125,
  BHARATFORG: 500, SAIL: 4700, ENRIN: 175, EICHERMOT: 100,
  INDIGO: 150, PNB: 8000, SONACOMS: 1225, IRFC: 5425
};

function resolveLotSize_(underlying, liveLot) {
  // A live value from the contract master always wins.
  if (liveLot && Number(liveLot) > 0) {
    return { size: Number(liveLot), source: 'live' };
  }
  var key = String(underlying || '').toUpperCase().replace(/[^A-Z]/g, '');
  if (LOT_SIZE_CACHE[key]) {
    return { size: LOT_SIZE_CACHE[key], source: 'cache' };
  }
  return { size: 0, source: 'unknown' };
}

/**
 * TRIGGER BOOK — a level set today must be CHECKED every day, without being
 * asked.
 *
 * 10 Dec we set "buy INDIGO if it CLOSES above 5,765". It closed at 5,820 on
 * 7 Dec... and nobody looked. The trigger fired, the breakout then failed,
 * and the whole round trip happened unobserved. A level nobody checks is not
 * a plan, it is a note.
 *
 * Triggers persist in script properties so they survive restarts.
 */
function saveTrigger_(t) {
  var book = loadTriggers_();
  book = book.filter(function (x) { return x.id !== t.id; });
  book.push({
    id: t.id,
    underlying: t.underlying,
    direction: t.direction,          // 'above' | 'below'
    level: Number(t.level),
    note: t.note || '',
    setOn: t.setOn || new Date().toISOString().slice(0, 10),
    firedOn: null
  });
  _putProp_('TRIGGER_BOOK', JSON.stringify(book));
  return book.length;
}

function loadTriggers_() {
  var raw = _getProp_('TRIGGER_BOOK');
  if (!raw) return [];
  try { return JSON.parse(raw) || []; } catch (e) { return []; }
}

/**
 * Check every stored trigger against today's CLOSES.
 * @param {Object} closes  { SYMBOL: closingPrice }
 * @return {Array} the triggers that fired today
 */
function checkTriggers_(closes) {
  var book = loadTriggers_(), fired = [], changed = false;
  var today = new Date().toISOString().slice(0, 10);

  for (var i = 0; i < book.length; i++) {
    var t = book[i];
    if (t.firedOn) continue;
    var px = closes[t.underlying];
    if (typeof px !== 'number') continue;

    var hit = (t.direction === 'above') ? (px > t.level) : (px < t.level);
    if (hit) {
      t.firedOn = today;
      changed = true;
      fired.push({
        id: t.id, underlying: t.underlying, level: t.level,
        close: px, direction: t.direction, note: t.note,
        detail: t.underlying + ' closed ' + round2_(px) + ' ' + t.direction +
                ' ' + round2_(t.level) + ' — TRIGGER FIRED (set ' + t.setOn + ')'
      });
    }
  }
  if (changed) _putProp_('TRIGGER_BOOK', JSON.stringify(book));
  return fired;
}

function _getProp_(k) {
  try { return PropertiesService.getScriptProperties().getProperty(k); }
  catch (e) { return null; }
}
function _putProp_(k, v) {
  try { PropertiesService.getScriptProperties().setProperty(k, v); }
  catch (e) { /* tests run without the properties service */ }
}

/* =====================================================================
 * DAILY DISCOVERY RUN — the part that makes this a bot instead of a file.
 *
 * Runs after the close. Three jobs, in this order:
 *   1. Check every stored trigger against today's closes. A level nobody
 *      checks is a note, not a plan (INDIGO closed 5,820 on 7 Dec through a
 *      5,765 trigger set on 10 Dec, and the fire went unnoticed for ten days).
 *   2. Scan the F&O universe for compression and store new triggers.
 *   3. Report. Fired triggers lead; new watches follow.
 * ===================================================================== */

function jobDiscovery() {
  var out = { fired: [], newWatches: [], errors: [], ranAt: new Date() };

  // --- 1. Fired triggers come first: they are actionable TODAY ---------
  try {
    var closes = discoveryCloses_();
    out.fired = checkTriggers_(closes);
  } catch (e) {
    out.errors.push('trigger check: ' + e.message);
  }

  // --- 2. Compression scan --------------------------------------------
  try {
    var universe = discoveryUniverse_();
    for (var i = 0; i < universe.length; i++) {
      var u = universe[i];
      var r = compressionScan_(u);
      if (!r.watch) continue;
      var id = 'compress-' + u.symbol;
      var existing = loadTriggers_().filter(function (t) { return t.id === id; });
      if (existing.length && !existing[0].firedOn) continue;  // already watching
      saveTrigger_({
        id: id, underlying: u.symbol, direction: 'above', level: r.trigger,
        note: 'compression: ' + r.detail
      });
      out.newWatches.push({ symbol: u.symbol, trigger: r.trigger,
                            detail: r.detail });
    }
  } catch (e2) {
    out.errors.push('compression scan: ' + e2.message);
  }

  // --- 3. Report -------------------------------------------------------
  try { notifyDiscovery_(out); } catch (e3) { out.errors.push('notify: ' + e3.message); }
  return out;
}

/**
 * Today's closing prices for every underlying that has a live trigger.
 * Only the symbols we are actually watching — no blanket market pull.
 */
function discoveryCloses_() {
  var book = loadTriggers_().filter(function (t) { return !t.firedOn; });
  var out = {};
  if (!book.length) return out;
  var syms = book.map(function (t) { return t.underlying; });
  // Dedupe.
  var seen = {}, uniq = [];
  for (var i = 0; i < syms.length; i++) {
    if (!seen[syms[i]]) { seen[syms[i]] = 1; uniq.push(syms[i]); }
  }
  for (var j = 0; j < uniq.length; j++) {
    try {
      var q = (typeof growwLtp === 'function') ? growwLtp(uniq[j]) : null;
      if (q && typeof q.ltp === 'number') {
        // assertSymbol throws if the API resolved to a different instrument.
        if (typeof assertSymbol === 'function' && q.symbol) {
          assertSymbol(uniq[j], q.symbol);
        }
        out[uniq[j]] = q.ltp;
      }
    } catch (e) { /* one bad symbol must not kill the run */ }
  }
  return out;
}

/**
 * The names to screen for compression, each with four weekly bars.
 * Reads the Watchlist sheet so the universe is the user's, not hard-coded.
 */
function discoveryUniverse_() {
  if (typeof readWatchlist_ !== 'function') return [];
  var rows = readWatchlist_() || [];
  var out = [];
  for (var i = 0; i < rows.length; i++) {
    var sym = rows[i].symbol || rows[i].underlying;
    if (!sym) continue;
    try {
      var w = (typeof weeklyBars_ === 'function') ? weeklyBars_(sym, 6) : null;
      if (!w || !w.highs || w.highs.length < 4) continue;
      out.push({ symbol: sym, weeklyHighs: w.highs, weeklyLows: w.lows,
                 spot: w.lastClose });
    } catch (e) { /* skip names whose history will not load */ }
  }
  return out;
}

function notifyDiscovery_(out) {
  var lines = [];
  if (out.fired.length) {
    lines.push('TRIGGERS FIRED TODAY (' + out.fired.length + ') — act on these:');
    for (var i = 0; i < out.fired.length; i++) lines.push('  ' + out.fired[i].detail);
    lines.push('');
  }
  if (out.newWatches.length) {
    lines.push('NEW COMPRESSION WATCHES (' + out.newWatches.length + '):');
    for (var j = 0; j < out.newWatches.length; j++) {
      var w = out.newWatches[j];
      lines.push('  ' + w.symbol + ' — buy only on a CLOSE above ' +
                 round2_(w.trigger) + '. ' + w.detail);
    }
    lines.push('');
  }
  if (out.errors.length) {
    lines.push('ERRORS: ' + out.errors.join(' | '));
  }
  if (!lines.length) {
    lines.push('No triggers fired and no new compression setups.');
  }
  // A fired trigger is the one thing worth an out-of-band ping.
  if (typeof notify_ === 'function') {
    notify_(out.fired.length ? 'TRIGGER FIRED — ' + out.fired.length + ' level(s)'
                             : 'Discovery: nothing to act on',
            lines.join('\n'));
  }
  if (typeof Logger !== 'undefined') Logger.log(lines.join('\n'));
  return lines.join('\n');
}

/** Menu entry: run discovery on demand. */
function uiDiscoveryNow() {
  var out = jobDiscovery();
  var msg = notifyDiscovery_(out);
  if (typeof SpreadsheetApp !== 'undefined' && SpreadsheetApp.getActive &&
      SpreadsheetApp.getActive()) {
    SpreadsheetApp.getUi().alert('Discovery', msg, SpreadsheetApp.getUi().ButtonSet.OK);
  }
  return out;
}
