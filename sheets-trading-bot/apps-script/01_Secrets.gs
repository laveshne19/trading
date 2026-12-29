/**
 * 01_Secrets.gs — credential storage.
 *
 * SECRETS NEVER GO IN SHEET CELLS. Anyone you share the spreadsheet with can
 * read a cell; Script Properties are bound to the script and are not visible to
 * viewers or editors of the sheet's data. The Groww secret in particular is a
 * TOTP seed — it mints trading sessions. Treat it like a password.
 *
 * Set them once via the menu: Trading Bot > Setup > Set credentials.
 */

var PROP = {
  GROWW_KEY:    'GROWW_API_KEY',
  GROWW_SECRET: 'GROWW_API_SECRET',   // base32 TOTP seed
  CLAUDE_KEY:   'CLAUDE_API_KEY',
  TOKEN:        'GROWW_ACCESS_TOKEN', // cached daily token
  TOKEN_EXP:    'GROWW_TOKEN_EXPIRY', // epoch ms
  KILLED_ON:    'KILL_SWITCH_DATE'    // yyyy-MM-dd the kill switch tripped
};

function props_() { return PropertiesService.getScriptProperties(); }

function getSecret_(name) {
  var v = props_().getProperty(name);
  if (!v) {
    throw new Error('Missing credential "' + name + '". Set it via ' +
      'Trading Bot > Setup > Set credentials.');
  }
  return v;
}

function setSecret_(name, value) {
  if (value === null || value === undefined || String(value).trim() === '') {
    props_().deleteProperty(name);
  } else {
    props_().setProperty(name, String(value).trim());
  }
}

/** Interactive credential entry. Values are never written to a cell. */
function uiSetCredentials() {
  var ui = SpreadsheetApp.getUi();
  var ask = function (label, prop, help) {
    var r = ui.prompt('Set ' + label,
      help + '\n\nLeave blank to keep the current value.', ui.ButtonSet.OK_CANCEL);
    if (r.getSelectedButton() !== ui.Button.OK) return false;
    var v = r.getResponseText().trim();
    if (v) setSecret_(prop, v);
    return true;
  };

  if (!ask('Groww API key', PROP.GROWW_KEY,
      'From Groww > Trade API. Sent as the Bearer token.')) return;
  if (!ask('Groww API secret (TOTP seed)', PROP.GROWW_SECRET,
      'The base32 seed string, e.g. JBSWY3DPEHPK3PXP.\n' +
      'This is NOT your password and NOT a 6-digit code.')) return;
  if (!ask('Claude API key', PROP.CLAUDE_KEY,
      'From console.anthropic.com. Starts with sk-ant-.')) return;

  // Any stored token was minted from the old key — drop it.
  props_().deleteProperty(PROP.TOKEN);
  props_().deleteProperty(PROP.TOKEN_EXP);

  ui.alert('Credentials saved',
    'Stored in Script Properties, not in the sheet.\n\n' +
    'Next: Trading Bot > Diagnostics > Test Groww auth.', ui.ButtonSet.OK);
}

/** Which credentials are present — never returns the values themselves. */
function credentialStatus() {
  var p = props_();
  var mask = function (name) {
    var v = p.getProperty(name);
    if (!v) return 'NOT SET';
    return 'set (' + v.length + ' chars, ends ' + v.slice(-4) + ')';
  };
  return {
    growwKey:    mask(PROP.GROWW_KEY),
    growwSecret: p.getProperty(PROP.GROWW_SECRET) ? 'set (hidden)' : 'NOT SET',
    claudeKey:   mask(PROP.CLAUDE_KEY)
  };
}

function uiClearCredentials() {
  var ui = SpreadsheetApp.getUi();
  var r = ui.alert('Delete all stored credentials?',
    'This removes the Groww key, Groww TOTP seed, Claude key and the cached ' +
    'access token from Script Properties. Trading will stop working until you ' +
    'set them again.', ui.ButtonSet.YES_NO);
  if (r !== ui.Button.YES) return;
  [PROP.GROWW_KEY, PROP.GROWW_SECRET, PROP.CLAUDE_KEY,
   PROP.TOKEN, PROP.TOKEN_EXP].forEach(function (k) { props_().deleteProperty(k); });
  ui.alert('Credentials deleted.');
}

/* ===========================================================================
 * FOUR-FIELD CREDENTIAL DIALOG (19 Dec)
 *
 * The three-field version had nowhere to put a pasted access token and
 * described the LLM slot as "Claude API key ... starts with sk-ant-", so an
 * NVIDIA key had no obvious home. Overrides uiSetCredentials above.
 * ===========================================================================
 */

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

