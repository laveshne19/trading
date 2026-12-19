/* ===========================================================================
 * PATCH 2 — paste at the VERY BOTTOM of Code.gs, BELOW patch 1. Then save.
 *
 * You have all four credentials. This makes the bot use the right one:
 *
 *   GROWW ACCESS TOKEN   the simplest path. Pasted straight in, no minting,
 *                        nothing to go wrong. Expires daily — re-paste each
 *                        morning. Used first whenever it is present and fresh.
 *   GROWW API KEY        + secret, used to MINT a token when no fresh manual
 *   GROWW API SECRET     token exists. Works with either secret type: the
 *                        base32 TOTP seed OR the approval secret. Patch 1
 *                        detects which from its shape.
 *   LLM KEY              Claude, NVIDIA or OpenAI — detected from the prefix.
 *                        THIS IS WHERE THE NVIDIA KEY GOES.
 *
 * After pasting, run from the editor's function dropdown:
 *      uiSetCredentials     <- enter all four here
 *      diagSecretShape      <- confirm what landed, no values printed
 *      diagTestAuth
 * =========================================================================== */

var PROP_MANUAL_TOKEN = 'GROWW_MANUAL_TOKEN';
var PROP_MANUAL_DAY   = 'GROWW_MANUAL_TOKEN_DAY';

/** Today's date in IST as yyyy-MM-dd. Tokens are a per-trading-day thing. */
function istDay_(d) {
  return Utilities.formatDate(d || new Date(), 'Asia/Kolkata', 'yyyy-MM-dd');
}

/**
 * A manually pasted access token, if one is stored and still from today.
 *
 * Groww's portal tokens are daily. Rather than guess an expiry timestamp we
 * have not been given, we treat a pasted token as good for the IST calendar
 * day it was entered and no longer. A stale token would otherwise fail at
 * ORDER time, which is the worst moment to discover it.
 */
function manualToken_() {
  var p = props_();
  var tok = p.getProperty(PROP_MANUAL_TOKEN);
  if (!tok) return null;
  var day = p.getProperty(PROP_MANUAL_DAY);
  if (day !== istDay_()) return null;         // yesterday's token: ignore it
  return tok;
}

/**
 * Replaces the version in patch 1 / the base file.
 * Order: fresh manual token -> cached minted token -> mint a new one.
 */
function getAccessToken_(forceRefresh) {
  if (!forceRefresh) {
    var manual = manualToken_();
    if (manual) return manual;
  }

  var p = props_();
  if (!forceRefresh) {
    var tok = p.getProperty(PROP.TOKEN);
    var exp = Number(p.getProperty(PROP.TOKEN_EXP) || 0);
    if (tok && exp - TOKEN_SKEW_MS > Date.now()) return tok;
  }

  var lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    if (!forceRefresh) {
      var tok2 = p.getProperty(PROP.TOKEN);
      var exp2 = Number(p.getProperty(PROP.TOKEN_EXP) || 0);
      if (tok2 && exp2 - TOKEN_SKEW_MS > Date.now()) return tok2;
    }
    return mintAccessToken_();
  } finally {
    lock.releaseLock();
  }
}

/** Replaces the three-prompt version. Four fields, labelled for what you hold. */
function uiSetCredentials() {
  var ui = SpreadsheetApp.getUi();
  var ask = function (label, help) {
    var r = ui.prompt('Set ' + label,
      help + '\n\nLeave blank to keep the current value.', ui.ButtonSet.OK_CANCEL);
    if (r.getSelectedButton() !== ui.Button.OK) return null;
    return r.getResponseText().trim();
  };

  var v;

  v = ask('1 of 4 — Groww API key',
    'From Groww > Profile > Trading APIs. Sent as the Bearer token.');
  if (v === null) return;
  if (v) setSecret_(PROP.GROWW_KEY, v);

  v = ask('2 of 4 — Groww API secret',
    'EITHER kind works, the bot detects which:\n' +
    '  - a base32 TOTP seed (A-Z and 2-7, usually 16 or 32 characters)\n' +
    '  - an approval secret (longer, mixed characters)\n\n' +
    'NOT your password and NOT a 6-digit code.');
  if (v === null) return;
  if (v) {
    setSecret_(PROP.GROWW_SECRET, v);
    // The old minted token came from the previous secret — drop it.
    props_().deleteProperty(PROP.TOKEN);
    props_().deleteProperty(PROP.TOKEN_EXP);
  }

  v = ask('3 of 4 — Groww ACCESS TOKEN (optional, recommended)',
    'Paste the access token from the Groww portal.\n\n' +
    'When present it is used directly and no token is minted, which removes ' +
    'the whole auth step. It expires DAILY — re-paste it each morning, or ' +
    'leave this blank to let the bot mint from the key and secret.');
  if (v === null) return;
  if (v) {
    props_().setProperty(PROP_MANUAL_TOKEN, v);
    props_().setProperty(PROP_MANUAL_DAY, istDay_());
  }

  v = ask('4 of 4 — LLM key (Claude / NVIDIA / OpenAI)',
    'THIS IS WHERE THE NVIDIA KEY GOES.\n\n' +
    'The provider is detected from the prefix:\n' +
    '  nvapi-...   NVIDIA\n' +
    '  sk-ant-...  Anthropic\n' +
    '  sk-...      OpenAI\n\n' +
    'Optional. Blank means the bot runs rules-only, which is fine.');
  if (v === null) return;
  if (v) setSecret_(PROP.CLAUDE_KEY, v);

  ui.alert('Credentials saved',
    'Stored in Script Properties, never in the sheet.\n\n' +
    'Next: run diagSecretShape, then diagTestAuth.', ui.ButtonSet.OK);
}

/** Clear a stale pasted token without touching the key or secret. */
function clearManualToken() {
  props_().deleteProperty(PROP_MANUAL_TOKEN);
  props_().deleteProperty(PROP_MANUAL_DAY);
  var msg = 'Pasted access token cleared. The bot will mint from the API key ' +
            'and secret on the next call.';
  Logger.log(msg);
  try {
    if (SpreadsheetApp.getActive()) {
      SpreadsheetApp.getUi().alert('Token cleared', msg,
        SpreadsheetApp.getUi().ButtonSet.OK);
    }
  } catch (e) {}
  return msg;
}

/** Extends patch 1's diagnostic with the token row. Still prints no values. */
function diagSecretShape() {
  var get = function (prop) {
    try { return getSecret_(prop) || ''; } catch (e) { return ''; }
  };
  var key = get(PROP.GROWW_KEY), sec = get(PROP.GROWW_SECRET),
      llm = get(PROP.CLAUDE_KEY);
  var p = props_();
  var mTok = p.getProperty(PROP_MANUAL_TOKEN) || '';
  var mDay = p.getProperty(PROP_MANUAL_DAY) || '';

  var L = ['Credential shape — no values are shown or logged.', ''];

  L.push('GROWW_API_KEY     ' + (key ? 'set, ' + key.length + ' chars' : 'NOT SET'));

  if (!sec) {
    L.push('GROWW_API_SECRET  NOT SET');
  } else {
    var d = detectKeyType_(sec);
    L.push('GROWW_API_SECRET  set, ' + sec.length + ' chars — type ' +
           d.type.toUpperCase());
    L.push('                  ' + d.reason);
    if (/\s/.test(sec)) {
      L.push('                  WARNING: contains WHITESPACE — re-enter it.');
    }
  }

  if (!mTok) {
    L.push('ACCESS TOKEN      not pasted (bot will MINT from key + secret)');
  } else if (mDay === istDay_()) {
    L.push('ACCESS TOKEN      pasted today (' + mDay + '), ' + mTok.length +
           ' chars — USED DIRECTLY, no minting');
  } else {
    L.push('ACCESS TOKEN      STALE, pasted ' + mDay + ' and today is ' +
           istDay_());
    L.push('                  it is being ignored; the bot will mint instead.');
    L.push('                  Re-paste it via uiSetCredentials.');
  }

  L.push('LLM KEY           ' + (llm
    ? 'set, ' + llm.length + ' chars — provider ' + llmProvider_(llm).name
    : 'NOT SET (rules-only, which is fine)'));

  L.push('');
  L.push('ROUTE THE BOT WILL TAKE: ' + (
    (mTok && mDay === istDay_()) ? 'pasted access token'
    : sec ? ('mint via the ' + detectKeyType_(sec).type.toUpperCase() + ' flow')
          : 'NONE — no secret and no fresh token'));

  var msg = L.join('\n');
  Logger.log(msg);
  try {
    if (SpreadsheetApp.getActive()) {
      SpreadsheetApp.getUi().alert('Credential shape', msg,
        SpreadsheetApp.getUi().ButtonSet.OK);
    }
  } catch (e2) {}
  return msg;
}
