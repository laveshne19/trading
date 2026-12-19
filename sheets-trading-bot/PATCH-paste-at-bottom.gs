/* ===========================================================================
 * PATCH — paste this at the VERY BOTTOM of your Code.gs, then save.
 *
 * Nothing above needs to change. Apps Script keeps the LAST definition of a
 * function name, so these override the broken ones already in the file.
 *
 * Fixes:
 *   1. "TOTP secret contains a non-base32 character at position 36"
 *      Your Groww key is the APPROVAL type, not the TOTP type. Different
 *      credential, different auth route.
 *   2. Adds NVIDIA (and any OpenAI-compatible provider) alongside Claude.
 *
 * AFTER PASTING, run these from the Apps Script editor's function dropdown
 * (the bar above the code, next to the Run button):
 *      diagSecretShape      <- safe, never prints your secret
 *      diagTestAuth
 *      diagVerifyEndpoints
 * =========================================================================== */

// ============================ 1. GROWW AUTH ================================

/**
 * Groww issues TWO kinds of API credential:
 *
 *   TOTP type      a base32 seed — A-Z and 2-7 only, usually 16 or 32 chars.
 *                  Auth sends a 6-digit code built from it.
 *
 *   APPROVAL type  an opaque, longer string that is NOT base32. Auth sends a
 *                  SHA-256 checksum of apiKey + secret + epoch seconds.
 *
 * A secret with an offending character at position 36 is longer than any
 * base32 seed and cannot be one. We decide from the secret's SHAPE, never
 * from a setting you have to get right.
 */
function detectKeyType_(secret) {
  var raw = String(secret || '');
  var cleaned = raw.toUpperCase().replace(/=+$/, '').replace(/\s+/g, '');
  if (!cleaned) return { type: 'none', reason: 'secret is empty' };

  var A = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  for (var i = 0; i < cleaned.length; i++) {
    if (A.indexOf(cleaned.charAt(i)) === -1) {
      return { type: 'approval', length: raw.length, firstNonBase32: i + 1,
               reason: 'not base32 (first offending character at position ' +
                       (i + 1) + ' of ' + raw.length + ')' };
    }
  }
  return { type: 'totp', length: cleaned.length,
           reason: 'pure base32, ' + cleaned.length + ' characters' };
}

/** SHA-256 over apiKey + secret + epochSeconds, lowercase hex. */
function growwChecksum_(apiKey, secret, epochSeconds) {
  var input = String(apiKey) + String(secret) + String(epochSeconds);
  var bytes = Utilities.computeDigest(
    Utilities.DigestAlgorithm.SHA_256, input, Utilities.Charset.UTF_8);
  var hex = '';
  for (var i = 0; i < bytes.length; i++) {
    var b = (bytes[i] + 256) % 256;
    hex += (b < 16 ? '0' : '') + b.toString(16);
  }
  return hex;
}

var APPROVAL_BODY_VARIANTS = [
  function (ck, ts) { return { key_type: 'approval', checksum: ck, timestamp: ts }; },
  function (ck, ts) { return { checksum: ck, timestamp: ts }; },
  function (ck, ts) { return { key_type: 'approval', checksum: ck, timestamp: String(ts) }; }
];

/** Replaces the TOTP-only version above. Routes by detected key type. */
function mintAccessToken_() {
  var apiKey = getSecret_(PROP.GROWW_KEY);
  var secret = getSecret_(PROP.GROWW_SECRET);
  var kind = detectKeyType_(secret);
  var url = GROWW.BASE + GROWW.TOKEN.p;
  var lastErr = 'no attempt was made';

  var bodies = [];
  if (kind.type === 'approval') {
    var ts = Math.floor(Date.now() / 1000);
    var ck = growwChecksum_(apiKey, secret, ts);
    for (var a = 0; a < APPROVAL_BODY_VARIANTS.length; a++) {
      bodies.push(APPROVAL_BODY_VARIANTS[a](ck, ts));
    }
  } else if (kind.type === 'totp') {
    var code6 = generateTOTP_(secret);
    for (var t = 0; t < AUTH_BODY_VARIANTS.length; t++) {
      bodies.push(AUTH_BODY_VARIANTS[t](code6));
    }
  } else {
    throw new Error('No Groww API secret is set. Run Setup > 2. Set credentials.');
  }

  for (var i = 0; i < bodies.length; i++) {
    var body = bodies[i];
    var res = UrlFetchApp.fetch(url, {
      method: 'post',
      contentType: 'application/json',
      headers: {
        'Authorization': 'Bearer ' + apiKey,
        'X-API-VERSION': GROWW.API_VERSION,
        'Accept': 'application/json'
      },
      payload: JSON.stringify(body),
      muteHttpExceptions: true
    });

    var httpCode = res.getResponseCode();
    var text = res.getContentText();

    if (httpCode >= 200 && httpCode < 300) {
      var json;
      try { json = JSON.parse(text); }
      catch (e) { throw new Error('Auth returned non-JSON: ' + truncate_(text, 300)); }
      var data = json.payload || json.data || json;
      var token = data.token || data.access_token || data.accessToken;
      if (!token) {
        lastErr = 'HTTP 200 but no token field in: ' + truncate_(text, 300);
        continue;
      }
      var expMs = normaliseExpiry_(data.expiry || data.expires_at || data.expiry_time);
      props_().setProperty(PROP.TOKEN, token);
      props_().setProperty(PROP.TOKEN_EXP, String(expMs));
      audit_('AUTH', 'Token minted (' + kind.type + '), expires ' +
             fmtIst_(new Date(expMs)));
      return token;
    }

    // Log the body's KEYS only — an approval body carries a checksum derived
    // from the secret, and this string goes to the execution log.
    lastErr = 'HTTP ' + httpCode + ' with ' + kind.type + ' body ' +
      JSON.stringify(Object.keys(body)) + ': ' + truncate_(text, 300);

    if (httpCode === 401 || httpCode === 403) break;  // credential, not shape
  }

  throw new Error('Groww auth failed (' + kind.type + ' flow). ' + lastErr +
    '\n\nCheck: (1) the API key is correct and the Trade API is enabled, ' +
    '(2) run diagSecretShape to confirm the key type was detected right.');
}

/**
 * SAFE DIAGNOSTIC — reports the SHAPE of your credentials, never their value.
 * Built so nobody ever has to paste a secret that mints live trading sessions.
 */
function diagSecretShape() {
  var key = '', sec = '';
  try { key = getSecret_(PROP.GROWW_KEY) || ''; } catch (e) {}
  try { sec = getSecret_(PROP.GROWW_SECRET) || ''; } catch (e2) {}

  var L = ['Credential shape — no values are shown or logged.', ''];
  L.push('GROWW_API_KEY     ' + (key ? 'set, ' + key.length + ' characters'
                                     : 'NOT SET'));

  if (!sec) {
    L.push('GROWW_API_SECRET  NOT SET');
  } else {
    var d = detectKeyType_(sec);
    L.push('GROWW_API_SECRET  set, ' + sec.length + ' characters');
    L.push('  contains: ' + [
      /[A-Z]/.test(sec) ? 'A-Z' : null,
      /[a-z]/.test(sec) ? 'a-z' : null,
      /[0-9]/.test(sec) ? '0-9' : null,
      /[^A-Za-z0-9\s]/.test(sec) ? 'symbols' : null,
      /\s/.test(sec) ? 'WHITESPACE' : null
    ].filter(function (x) { return x; }).join(', '));
    L.push('  key type detected: ' + d.type.toUpperCase());
    L.push('  reason: ' + d.reason);
    L.push('');
    if (d.type === 'approval') {
      L.push('-> APPROVAL flow: the bot sends a SHA-256 checksum.');
      L.push('   This is why the old build failed at position 36.');
    } else if (d.type === 'totp') {
      L.push('-> TOTP flow: the bot builds a 6-digit code.');
      if (d.length !== 16 && d.length !== 32) {
        L.push('   NOTE: base32 seeds are normally 16 or 32 characters;');
        L.push('   ' + d.length + ' is unusual. Re-copy it if auth fails.');
      }
    }
    if (/\s/.test(sec)) {
      L.push('');
      L.push('WARNING: the stored secret contains WHITESPACE. A stray space');
      L.push('or newline from copy-paste breaks auth. Re-enter it via');
      L.push('Setup > 2. Set credentials.');
    }
  }

  var llm = '';
  try { llm = getSecret_(PROP.CLAUDE_KEY) || ''; } catch (e3) {}
  L.push('');
  if (!llm) {
    L.push('LLM KEY           NOT SET (bot runs rules-only — that is fine)');
  } else {
    L.push('LLM KEY           set, ' + llm.length + ' characters');
    L.push('  provider detected: ' + llmProvider_(llm).name);
  }

  var msg = L.join('\n');
  Logger.log(msg);
  try {
    if (SpreadsheetApp.getActive()) {
      SpreadsheetApp.getUi().alert('Credential shape', msg,
        SpreadsheetApp.getUi().ButtonSet.OK);
    }
  } catch (e4) {}
  return msg;
}

// ============================ 2. LLM PROVIDER ==============================

/**
 * Pick the provider from the KEY, so one field works for any of them.
 *
 *   nvapi-...   NVIDIA NIM      OpenAI-compatible chat completions
 *   sk-ant-...  Anthropic       messages API
 *   sk-...      OpenAI          chat completions
 *
 * NVIDIA model IDs are namespaced, e.g. "nvidia/llama-3.3-nemotron-super-49b-v1".
 * Set LLM_MODEL in the Config sheet to the exact ID from NVIDIA's catalogue —
 * confirm it at build.nvidia.com rather than trusting the default below, since
 * these IDs change and a wrong one returns HTTP 404.
 */
function llmProvider_(key) {
  var k = String(key || '');
  if (k.indexOf('nvapi-') === 0) {
    return { name: 'NVIDIA',
             url: 'https://integrate.api.nvidia.com/v1/chat/completions',
             style: 'openai',
             defaultModel: 'nvidia/llama-3.3-nemotron-super-49b-v1' };
  }
  if (k.indexOf('sk-ant-') === 0) {
    return { name: 'Anthropic',
             url: 'https://api.anthropic.com/v1/messages',
             style: 'anthropic',
             defaultModel: 'claude-sonnet-5-5' };
  }
  return { name: 'OpenAI-compatible',
           url: 'https://api.openai.com/v1/chat/completions',
           style: 'openai',
           defaultModel: 'gpt-4o-mini' };
}

/** Replaces the Anthropic-only version above. Same contract, any provider. */
function claudeSignal_(snapshot, model) {
  var c = cfg();
  var key = getSecret_(PROP.CLAUDE_KEY);
  if (!key) throw new Error('No LLM key set. The bot runs rules-only without one.');

  var p = llmProvider_(key);
  var useModel = model || c.LLM_MODEL || p.defaultModel;

  var userMsg = [
    'Market snapshot, ' + fmtIst_(new Date()) + ' IST.',
    'Today is ' + (snapshot.isExpiry ? 'an EXPIRY day.' : 'not an expiry day.'),
    '',
    JSON.stringify(snapshot, null, 2),
    '',
    'Decide. JSON only.'
  ].join('\n');

  var headers, payload;
  if (p.style === 'anthropic') {
    headers = { 'x-api-key': key, 'anthropic-version': '2023-06-01' };
    payload = {
      model: useModel,
      max_tokens: c.AI_MAX_TOKENS,
      system: TRADER_SYSTEM_PROMPT,
      messages: [{ role: 'user', content: userMsg }]
    };
  } else {
    headers = { 'Authorization': 'Bearer ' + key };
    payload = {
      model: useModel,
      max_tokens: c.AI_MAX_TOKENS,
      temperature: 0.2,          // a trading verdict should not be creative
      messages: [
        { role: 'system', content: TRADER_SYSTEM_PROMPT },
        { role: 'user',   content: userMsg }
      ]
    };
  }

  var res = UrlFetchApp.fetch(p.url, {
    method: 'post',
    contentType: 'application/json',
    headers: headers,
    payload: JSON.stringify(payload),
    muteHttpExceptions: true
  });

  var httpCode = res.getResponseCode();
  var text = res.getContentText();
  if (httpCode < 200 || httpCode >= 300) {
    throw new Error(p.name + ' HTTP ' + httpCode + ' (model "' + useModel +
      '"): ' + truncate_(text, 400) +
      (httpCode === 404 ? '\n\n404 usually means the model ID is wrong. ' +
        'Set LLM_MODEL in the Config sheet to an exact ID from the ' +
        'provider catalogue.' : ''));
  }

  var body = JSON.parse(text);
  var out = '';
  if (p.style === 'anthropic') {
    (body.content || []).forEach(function (blk) {
      if (blk.type === 'text') out += blk.text;
    });
  } else {
    var ch = (body.choices || [])[0];
    out = (ch && ch.message && ch.message.content) ? ch.message.content : '';
    // Some reasoning models put the answer in a separate field.
    if (!out && ch && ch.message && ch.message.reasoning_content) {
      out = ch.message.reasoning_content;
    }
  }
  if (!out) throw new Error(p.name + ' returned an empty reply: ' +
                            truncate_(text, 300));

  var sig = parseSignalJson_(out);
  sig._raw = truncate_(out, 2000);
  sig._model = useModel;
  sig._provider = p.name;
  sig._usage = body.usage || null;
  return sig;
}

/** Replaces the Claude-only diagnostic. Works for whichever key is set. */
function diagTestClaude() {
  var msg;
  try {
    var sig = claudeSignal_({
      note: 'connectivity probe only, do not trade on this',
      isExpiry: false, underlying: 'NIFTY', spot: 25800, trend: 'flat'
    });
    msg = sig._provider + ' OK (' + sig._model + ')\n\n' +
          'decision: ' + sig.decision + '\nthesis: ' + (sig.thesis || '-');
  } catch (e) {
    msg = 'LLM test FAILED\n\n' + e.message;
  }
  Logger.log(msg);
  try {
    if (SpreadsheetApp.getActive()) {
      SpreadsheetApp.getUi().alert('LLM test', msg,
        SpreadsheetApp.getUi().ButtonSet.OK);
    }
  } catch (e2) {}
  return msg;
}
