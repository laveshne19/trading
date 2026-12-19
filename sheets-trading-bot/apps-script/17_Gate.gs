/**
 * 17_Gate.gs — the entry gate. Every rule here was paid for with a real loss,
 * and the loss is named.
 *
 * The gate's job is to say NO. It returns a list of failures, not a score,
 * because a score invites the caller to trade a 68/100 when two mandatory
 * conditions failed. A confidence number is not a probability of making money.
 *
 * Pass/fail only. One failure = no trade.
 */

var GATE_DEFAULTS = {
  MIN_ADX: 40,                 // below this there is no trend to follow
  MIN_DI_RATIO: 2.5,           // +DI/-DI for a long, inverted for a short
  MIN_INTRINSIC_PCT: 0.40,     // CHOLAFIN at 100% time value: -Rs 6,875
  MIN_HEADROOM_RS: 0,          // strike must sit below the supertrend ceiling
  MAX_OPTION_DAY_MOVE: 0.25,   // 0.40 was too loose and 1-7 Dec proved it:
                               //   VOLTAS     +87% -> -Rs 3,993 (40% blocked it)
                               //   BLUESTARCO +40% -> -Rs 7,588 (40% LET IT THROUGH)
                               //   MOTHERSON  +27% -> -Rs 6,396 (40% LET IT THROUGH)
                               //   MAZDOCK    -21% -> survived (limit below market)
                               // 0.25 blocks all three losers, passes the winner.
  MAX_SPREAD_PCT: 0.02,
  MIN_DEPTH_LOTS: 1,
  MAX_SDS_TO_BREAKEVEN: 0.6,
  MIN_OI: 100,                 // TMPV dead contracts had OI 0
  MAX_POSITIONS_PER_SECTOR: 2, // 13 Nov: six banks, one rate print
  REQUIRE_OI_PRICE_AGREEMENT: true,
  MIN_LOW_DECLINE_PCT: 0.02,   // ITC's lows fell 1.6% in 3 weeks: a floor
  MIN_HIGH_RISE_PCT: 0.02      // same test, inverted, for longs
};

function gateCfg_(key) {
  // cfg() takes no arguments: it returns the whole resolved config object.
  var all = (typeof cfg === 'function') ? cfg() : null;
  var v = (all && key in all) ? all[key] : undefined;
  if (v === undefined || v === null || v === '') return GATE_DEFAULTS[key];
  if (typeof GATE_DEFAULTS[key] === 'boolean') {
    return (v === true || v === 'TRUE' || v === 'true');
  }
  return isNaN(Number(v)) ? GATE_DEFAULTS[key] : Number(v);
}

/**
 * @typedef {Object} GateCandidate
 * @property {string} symbol          option trading symbol, EXACT, from the
 *                                    live chain — never fuzzy search
 * @property {string} underlying
 * @property {string} right           'CE' | 'PE'
 * @property {number} strike
 * @property {number} spot
 * @property {number} ask
 * @property {number} bid
 * @property {number} lotSize
 * @property {number} optionDayChangePct   e.g. 0.68 for +68%
 * @property {number} oi
 * @property {number} oiDayChangePct
 * @property {number} stUpperBand     supertrend upper band of the underlying
 * @property {number} stLowerBand     supertrend LOWER band — a put's target
 * @property {number} underlyingDayChangePct  e.g. 0.031 for +3.1% on the stock
 * @property {number} stDirection     +1 up, -1 down
 * @property {number} adx
 * @property {number} plusDI
 * @property {number} minusDI
 * @property {number} atr             daily ATR of the underlying
 * @property {number} daysToExpiry    trading days
 * @property {number} depthLots       lots available at the touch
 * @property {string} sector
 * @property {number} sectorPositions positions already open in that sector
 * @property {Array<number>} weeklyHighs  oldest -> newest, >= 3
 * @property {Array<number>} weeklyLows   oldest -> newest, >= 3
 * @property {boolean} hasEventBeforeExpiry
 */

/**
 * Run every check. Returns { pass, failures[], checks[] }.
 * `failures` empty means take the trade.
 */
function runGate(c) {
  var checks = [], failures = [];
  var isCall = (c.right || 'CE').toUpperCase() === 'CE';

  function add(name, ok, detail, lesson) {
    checks.push({ name: name, ok: ok, detail: detail, lesson: lesson || '' });
    if (!ok) failures.push(name + ': ' + detail);
  }

  // ---- 1. Contract is real and tradeable -------------------------------
  add('CONTRACT_LIVE',
      c.oi >= gateCfg_('MIN_OI'),
      'OI ' + c.oi + ' vs floor ' + gateCfg_('MIN_OI'),
      'fuzzy search returned TMPV contracts with OI 0 and volume 0');

  // ---- 2. Direction agrees with the supertrend -------------------------
  var dirOk = isCall ? (c.stDirection > 0) : (c.stDirection < 0);
  add('SUPERTREND_DIRECTION', dirOk,
      'supertrend ' + (c.stDirection > 0 ? 'UP' : 'DOWN') + ' vs ' + c.right,
      'VEDL +2.15% with supertrend DOWN and RSI 22 is a bounce, not a trend');

  // ---- 3. Trend strength ------------------------------------------------
  add('ADX', c.adx >= gateCfg_('MIN_ADX'),
      'ADX ' + round2_(c.adx) + ' vs floor ' + gateCfg_('MIN_ADX'),
      'NIFTY IT ADX 13 while INFY was +3.72% — no trend to follow');

  // ---- 4. Directional conviction ---------------------------------------
  var diRatio = isCall
    ? (c.minusDI > 0 ? c.plusDI / c.minusDI : Infinity)
    : (c.plusDI  > 0 ? c.minusDI / c.plusDI : Infinity);
  add('DI_RATIO', diRatio >= gateCfg_('MIN_DI_RATIO'),
      'DI ratio ' + round2_(diRatio) + ' vs floor ' + gateCfg_('MIN_DI_RATIO'),
      'BHARTIARTL DI fell 2.19x -> 1.62x and the position bled');

  // ---- 5. Headroom: strike must sit below the ceiling ------------------
  // A call's room is strike -> upper band. A put's room is strike -> LOWER
  // band: the downside trend target. Measuring a put against the upper band
  // makes headroom negative for essentially every OTM put, which silently
  // rejected the whole short side of the book (8 Dec: eight gated downtrends,
  // zero puts offered). CHOLAFIN 1600 PE against a 1604.06 lower band =
  // -4.06, the SONACOMS 980 error mirrored; the 1700 PE = +95.94, correct.
  //
  // Second correction, 18 Dec. When supertrend direction is DOWN the ACTIVE
  // line is the UPPER band (trailing resistance above price); the value
  // reported as the "lower band" is the inactive candidate and can sit ABOVE
  // spot. WAAREEENER that day: spot 2,099.90, stLowerBand 2,240.81 — 141
  // points ABOVE. Every put then scored hugely negative headroom, including
  // ones that deserved to pass, so the short side was being rejected for a
  // reason that was an artefact of the indicator rather than the chart.
  // Fall back to the structural downside target: the lowest completed weekly
  // low, which is a level the stock actually traded at.
  var putTarget = c.stLowerBand;
  if (!isCall && (!(c.stLowerBand < c.spot))) {
    var lows = (c.weeklyLows && c.weeklyLows.length)
      ? c.weeklyLows : [c.spot];
    putTarget = Math.min.apply(null, lows);
  }
  var headroom = isCall ? (c.stUpperBand - c.strike)
                        : (c.strike - putTarget);
  add('HEADROOM', headroom > gateCfg_('MIN_HEADROOM_RS'),
      'headroom Rs ' + round2_(headroom),
      'SONACOMS 980 strike vs a 968.25 ceiling; BEL 420 vs 420.66');

  // ---- 6. Intrinsic ratio ----------------------------------------------
  var intrinsic = isCall ? Math.max(0, c.spot - c.strike)
                         : Math.max(0, c.strike - c.spot);
  var intrinsicPct = c.ask > 0 ? intrinsic / c.ask : 0;
  add('INTRINSIC', intrinsicPct >= gateCfg_('MIN_INTRINSIC_PCT'),
      round2_(intrinsicPct * 100) + '% intrinsic vs floor ' +
        round2_(gateCfg_('MIN_INTRINSIC_PCT') * 100) + '%',
      'CHOLAFIN 1880 CE at 100% time value whipsawed +/-Rs 3,000 on a flat stock');

  // ---- 7. IV inflation --------------------------------------------------
  // The raw day-change is the right test for an OUT-of-the-money option,
  // whose whole price is time value: if it doubled, volatility repriced.
  //
  // It is the WRONG test for an in-the-money option, where a large move can
  // be pure delta. SUNPHARMA 2100 CE on 18 Dec printed +244% on the day, and
  // the raw cap brands that inflated. But its TIME VALUE fell from 21.10 to
  // 4.65: every rupee of the rise was intrinsic, bought by a 4.44% move in
  // the stock. Meanwhile the 2160 CE, which the raw test treats identically,
  // saw time value ROSE 7.55 -> 24.30. That one IS inflated.
  //
  // So: when we can measure it, judge an option by its time-value component.
  // Falling or flat time value = delta, allowed. Rising time value = the
  // option got more expensive in its own right, and the raw cap applies.
  // With no previous-day data we fall back to the raw cap, which is the
  // stricter reading.
  var tvNow = null, tvPrev = null, tvFell = false;
  var haveTv = (typeof c.prevOptionPrice === 'number' &&
                typeof c.prevSpot === 'number' &&
                c.prevOptionPrice > 0);
  if (haveTv) {
    var intrNow = isCall ? Math.max(0, c.spot - c.strike)
                         : Math.max(0, c.strike - c.spot);
    var intrPrev = isCall ? Math.max(0, c.prevSpot - c.strike)
                          : Math.max(0, c.strike - c.prevSpot);
    tvNow = c.ask - intrNow;
    tvPrev = c.prevOptionPrice - intrPrev;
    tvFell = tvNow <= tvPrev;
  }
  var rawOk = !(c.optionDayChangePct > gateCfg_('MAX_OPTION_DAY_MOVE'));
  add('IV_INFLATION',
      haveTv ? tvFell : rawOk,
      haveTv
        ? ('time value ' + round2_(tvPrev) + ' -> ' + round2_(tvNow) + ' (' +
           (tvFell ? 'FELL — the move is delta, not vol'
                   : 'ROSE — the option itself repriced') + '), option ' +
           round2_((c.optionDayChangePct || 0) * 100) + '% today')
        : ('option ' + round2_((c.optionDayChangePct || 0) * 100) +
           '% today vs cap ' +
           round2_(gateCfg_('MAX_OPTION_DAY_MOVE') * 100) +
           '% (no prior-day data, raw cap applied)'),
      'ICICIBANK 1700 CE bought at +40%: -Rs 15,750');

  // ---- 8. OI paired with price -----------------------------------------
  if (gateCfg_('REQUIRE_OI_PRICE_AGREEMENT')) {
    var oiUp = c.oiDayChangePct > 0;
    var pxUp = c.optionDayChangePct > 0;
    // The best entry for a put is a BOUNCE day, when the stock rises and the
    // put deflates on delta alone (8 Dec: CHOLAFIN puts -43% to -50% with the
    // stock +3.09%). Judging that by the call-shaped "price must be up" test
    // brands the cheapest entry we ever get as writer pressure and blocks it.
    // Writers are only writers when OI rises while the option bleeds AND the
    // underlying is moving our way anyway.
    // Fail CLOSED: with no underlying move supplied we cannot tell a cheap
    // entry from writer pressure, so we take the stricter reading. ITC cost
    // Rs 6,054.75 by resolving exactly this ambiguity in favour of the
    // position already recommended.
    var hasUnd = (typeof c.underlyingDayChangePct === 'number');
    var undWithUs = hasUnd
      ? (isCall ? c.underlyingDayChangePct > 0 : c.underlyingDayChangePct < 0)
      : true;
    var cheapEntry = oiUp && !pxUp && !undWithUs;
    var longBuildup = (oiUp && pxUp) || cheapEntry;
    var shortCovering = !oiUp && pxUp;
    add('OI_CONFIRMS', longBuildup,
        'OI ' + round2_((c.oiDayChangePct || 0) * 100) + '% with price ' +
          round2_((c.optionDayChangePct || 0) * 100) + '% = ' +
          (longBuildup ? 'long buildup' :
           shortCovering ? 'SHORT COVERING, not fresh buying' : 'writers'),
        'ITC 260 CE read as "call writing" when rising OI + rising price was buying');
  }

  // ---- 9. Liquidity -----------------------------------------------------
  var sp = spreadPct(c.bid, c.ask);
  add('SPREAD', sp !== null && sp <= gateCfg_('MAX_SPREAD_PCT'),
      sp === null ? 'book not two-sided' : round2_(sp * 100) + '% spread',
      'MANKIND showed 11-48% spreads on zero volume');
  add('DEPTH', c.depthLots >= gateCfg_('MIN_DEPTH_LOTS'),
      c.depthLots + ' lots at the touch',
      '');

  // ---- 10. Distance to breakeven, in standard deviations ---------------
  // A gate must never throw: a crash is an unhandled NO that looks like a
  // bug report instead of a verdict. An unknown or zero lot size reached
  // breakevenMove() and raised "qty must be > 0", which is exactly the case
  // that matters most — 18 Dec, SUNPHARMA quoted at half its real lot.
  var qty = Number(c.lotSize) > 0 ? Number(c.lotSize) : 0;
  var be = qty > 0 ? breakevenMove(c.ask, qty, (c.ask - c.bid))
                   : { absolute: Infinity, costs: null };
  var bePrice = isCall ? (c.strike + c.ask + be.absolute)
                       : (c.strike - c.ask - be.absolute);
  var movePct = Math.abs(bePrice - c.spot) / c.spot;
  var atrPct = c.spot > 0 ? c.atr / c.spot : 0;
  var sds = (atrPct > 0 && c.daysToExpiry > 0)
    ? movePct / (atrPct * Math.sqrt(c.daysToExpiry)) : Infinity;
  add('SDS_TO_BREAKEVEN', qty > 0 && sds <= gateCfg_('MAX_SDS_TO_BREAKEVEN'),
      qty > 0
        ? (round2_(sds) + ' SD needed vs cap ' +
           gateCfg_('MAX_SDS_TO_BREAKEVEN') + ' (breakeven ' +
           round2_(bePrice) + ' after costs)')
        : 'lot size unknown — cannot compute breakeven, refusing',
      '');

  // ---- 11. Direction-specific structure --------------------------------
  var struct = isCall ? structureForLong_(c.weeklyHighs, c.weeklyLows)
                      : structureForShort_(c.weeklyHighs, c.weeklyLows);
  add('WEEKLY_STRUCTURE', struct.ok, struct.detail,
      'ITC: falling highs on a FLAT floor is a triangle on support, not a ' +
      'downtrend. Cost Rs 6,054.75.');

  // ---- 11b. Capitulation low (shorts only) -----------------------------
  // Outranks the weekly-lows sequence. A low made on a volume spike is where
  // the sellers finished, not where they began. TATASTEEL 156.70 on 3.4x
  // volume (1 Dec, put withdrawn, correct); WAAREEENER 2,085.00 on 2.9x
  // volume (18 Dec, put refused despite three lower highs and four lower
  // lows). Only runs when weekly volumes are supplied.
  if (!isCall && c.weeklyVolumes && c.weeklyVolumes.length) {
    var vs = (typeof volumeSpikeLow_ === 'function')
      ? volumeSpikeLow_(c.weeklyLows, c.weeklyVolumes)
      : { isSpike: false, detail: 'volume check unavailable' };
    add('NO_CAPITULATION_LOW', !vs.isSpike, vs.detail,
        'TATASTEEL 156.70 on 396.3m shares was a bottom, not a breakdown');
  }

  // ---- 11c. Position size -----------------------------------------------
  // The cap that matters is the loss AT THE STOP, not the premium deployed,
  // and neither can be computed without a real lot size. MOTILALOFS reached
  // 52% of capital in one position because 775 x 68.00 was never multiplied
  // out before the trade was named.
  if (typeof c.priceAtStop === 'number' && typeof sizeCheck_ === 'function') {
    var lot = (typeof resolveLotSize_ === 'function')
      ? resolveLotSize_(c.underlying, c.lotSize)
      : { size: c.lotSize, source: c.lotSize ? 'live' : 'unknown' };
    add('LOT_SIZE_KNOWN', lot.source !== 'unknown',
        'lot ' + lot.size + ' (' + lot.source + ')',
        'SUNPHARMA quoted at 350 when it is 700: the position was double ' +
        'what I told the user it was');
    if (lot.source !== 'unknown') {
      var sz = sizeCheck_({
        entryPrice: c.ask, priceAtStop: c.priceAtStop,
        lotSize: lot.size, capital: c.capital
      });
      add('POSITION_SIZE', sz.ok, sz.detail,
          'MOTILALOFS 775 x 68.00 = Rs 52,700 = 52% of the account');
    }
  }

  // ---- 12. Sector concentration ----------------------------------------
  add('SECTOR_CAP',
      (c.sectorPositions || 0) < gateCfg_('MAX_POSITIONS_PER_SECTOR'),
      (c.sectorPositions || 0) + ' already open in ' + c.sector +
        ' vs cap ' + gateCfg_('MAX_POSITIONS_PER_SECTOR'),
      '13 Nov: six bank positions, one CPI print, all red together');

  // ---- 13. Event calendar ----------------------------------------------
  add('NO_EVENT', !c.hasEventBeforeExpiry,
      c.hasEventBeforeExpiry ? 'a scheduled event lands before expiry' : 'clear',
      'MAZDOCK fell 12.8% on results I had not looked up');

  return {
    pass: failures.length === 0,
    failures: failures,
    checks: checks,
    metrics: {
      headroom: round2_(headroom),
      intrinsicPct: round4_(intrinsicPct),
      diRatio: round2_(diRatio),
      spreadPct: sp === null ? null : round4_(sp),
      sdsToBreakeven: round2_(sds),
      breakevenPrice: round2_(bePrice),
      costPerRoundTrip: be.costs
    }
  };
}

/**
 * LONGS read the sequence of HIGHS. Rising highs = uptrend.
 */
function structureForLong_(highs, lows) {
  if (!highs || highs.length < 3) {
    return { ok: false, detail: 'need >= 3 weekly highs' };
  }
  var n = highs.length;
  var a = highs[n - 3], c = highs[n - 1];
  var rise = a > 0 ? (c - a) / a : 0;
  var minRise = gateCfg_('MIN_HIGH_RISE_PCT');

  if (c <= a) {
    return { ok: false,
      detail: 'highs ' + highs.slice(-3).join(' -> ') +
              ' not rising — a bounce inside lower highs' };
  }
  if (rise < minRise) {
    return { ok: false,
      detail: 'highs ' + highs.slice(-3).join(' -> ') + ' rise only ' +
              round2_(rise * 100) + '% (need ' + round2_(minRise * 100) +
              '%) — that is a range, not an uptrend' };
  }
  return { ok: true,
    detail: 'highs ' + highs.slice(-3).join(' -> ') + ' rising ' +
            round2_(rise * 100) + '%' };
}

/**
 * SHORTS read the sequence of LOWS. This is the half that flatters a put if
 * you skip it. Flat lows under falling highs is a descending triangle resting
 * on proven support — never buy its puts.
 */
function structureForShort_(highs, lows) {
  if (!lows || lows.length < 3) {
    return { ok: false, detail: 'need >= 3 weekly lows' };
  }
  var n = lows.length;
  var a = lows[n - 3], b = lows[n - 2], c = lows[n - 1];

  // Direction alone is not enough. ITC's lows were 256.95 -> 254.80 -> 252.85:
  // technically falling, but by 1.6% across three weeks. That is a floor being
  // tested, not a downtrend. TATASTEEL's were 184.34 -> 173.88 -> 158.89, a
  // 13.8% decline. The difference is magnitude, and it cost Rs 6,054.75.
  var minDecline = gateCfg_('MIN_LOW_DECLINE_PCT');
  var decline = a > 0 ? (a - c) / a : 0;
  var monotonic = (c < b && b < a);

  if (!monotonic) {
    return { ok: false,
      detail: 'lows ' + lows.slice(-3).join(' -> ') + ' not making lower lows' };
  }
  if (decline < minDecline) {
    return { ok: false,
      detail: 'lows ' + lows.slice(-3).join(' -> ') + ' fall only ' +
              round2_(decline * 100) + '% over three weeks (need ' +
              round2_(minDecline * 100) + '%) — that is compression on ' +
              'proven support, FLAT within noise, not a breakdown' };
  }
  return { ok: true,
    detail: 'lows ' + lows.slice(-3).join(' -> ') + ' falling ' +
            round2_(decline * 100) + '%' };
}

/**
 * Assert the API gave us the instrument we asked for. The Groww MCP silently
 * resolves "Nifty 50" to INFY and "Bank Nifty" to HDFCBANK when the segment
 * is CASH instead of INDEX, and raises no error.
 */
function assertSymbol(requested, returned) {
  if (!returned) throw new Error('symbol check: no symbol returned for ' + requested);
  var r = String(requested).toUpperCase().replace(/[^A-Z0-9]/g, '');
  var g = String(returned).toUpperCase().replace(/[^A-Z0-9]/g, '');

  if (r === g) return true;
  if (r.length >= 4 && g.length >= 4 &&
      (g.indexOf(r) !== -1 || r.indexOf(g) !== -1)) return true;

  // NSE tickers abbreviate: "Aurobindo Pharma" -> AUROPHARMA, "Tata Consumer
  // Products" -> TATACONSUM. The ticker's letters appear in order inside the
  // company name. "Nifty 50" -> INFY does NOT satisfy this, which is the
  // whole point: that resolution is silently wrong and must throw.
  if (g.length >= 4 && isSubsequence_(g, r)) return true;
  if (r.length >= 4 && isSubsequence_(r, g)) return true;

  throw new Error('SYMBOL MISMATCH: asked for "' + requested +
    '", API returned "' + returned + '". Refusing to use this data.');
}

/** Are all of `needle`'s characters present in `hay`, in order? */
function isSubsequence_(needle, hay) {
  var i = 0;
  for (var j = 0; j < hay.length && i < needle.length; j++) {
    if (hay.charAt(j) === needle.charAt(i)) i++;
  }
  return i === needle.length;
}
