// CloudFront Function (JS 2.0): read-only edge guard, targeted bot/proxy blocking,
// strict path allowlist, URI normalization rejection, www -> apex canonical redirect,
// and query-string filtering.
// Uses plain lookup objects (not Set/Map) for guaranteed CloudFront Functions JS 2.0 compatibility.

const HTML_ALLOWED_PARAMS = {
  cid: true, sid: true, name: true, id: true, colegiul: true, cam: true, sim: true, exp: true,
  p: true, q: true, start: true, sort: true, order: true, maverick: true, showall: true,
  college_restrict: true, from: true, room: true, year: true, tagid: true,
  feed: true, paged: true, cat: true, m: true, s: true,
  dq: true, decl_type: true, decl_id: true, declaration_id: true, text_mode: true, force: true,
};

const API_ALLOWED_PARAMS = {
  q: true, term: true, limit: true, autocomplete: true,
  e: true, w: true, n: true, s: true, z: true, sv: true,
  tagId: true, personId: true, room: true, year: true,
};

const STATIC_ALLOWED_PARAMS = {
  v: true,
};

const ALLOWED_STATIC_PREFIXES = [
  '/css/',
  '/js/',
  '/images/',
  '/i/',
  '/banner/',
  '/wp-content/themes/pistruiatul/',
];

const ALLOWED_STATIC_EXACT = {
  '/styles.css': true,
  '/styles-comments.css': true,
  '/styles_noprint.css': true,
  '/favicon.ico': true,
  '/robots.txt': true,
};

const ALLOWED_API_EXACT = {
  '/api/search.php': true,
  '/api/get_svs.php': true,
  '/api/compass_vote_details.php': true,
};

const ALLOWED_HTML_EXACT = {
  '/': true,
  '/index.php': true,
  '/eurosim.php': true,
};

function hasOwn(obj, key) {
  return Object.prototype.hasOwnProperty.call(obj, key);
}

function deny(statusCode, statusDescription) {
  return {
    statusCode: statusCode,
    statusDescription: statusDescription,
    headers: {
      'cache-control': { value: 'public, max-age=60' },
      'content-type': { value: 'text/plain; charset=utf-8' },
    },
    body: statusDescription + '\n',
  };
}

function serializeQueryString(qs) {
  const parts = [];
  const keys = Object.keys(qs).sort();
  for (let i = 0; i < keys.length; i++) {
    const k = keys[i];
    const entry = qs[k];
    if (entry.multiValue) {
      for (let j = 0; j < entry.multiValue.length; j++) {
        parts.push(k + '=' + entry.multiValue[j].value);
      }
    } else if (entry.value !== '') {
      parts.push(k + '=' + entry.value);
    } else {
      parts.push(k);
    }
  }
  return parts.length > 0 ? '?' + parts.join('&') : '';
}

function filterQueryString(qs, allowedMap) {
  const filtered = {};
  const keys = Object.keys(qs);
  for (let i = 0; i < keys.length; i++) {
    const k = keys[i];
    if (hasOwn(allowedMap, k)) {
      filtered[k] = qs[k];
    }
  }
  return filtered;
}

function isAllowedStatic(uri) {
  if (hasOwn(ALLOWED_STATIC_EXACT, uri)) {
    return true;
  }
  for (let i = 0; i < ALLOWED_STATIC_PREFIXES.length; i++) {
    if (uri.startsWith(ALLOWED_STATIC_PREFIXES[i])) {
      return !uri.toLowerCase().endsWith('.php');
    }
  }
  return false;
}

const BLOCKED_EXACT_UAS = {
  // Malformed Chrome/120 scanner UA (missing AppleWebKit/Safari tokens; probes anti-censorship/logo paths).
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0': true,
};

const BLOCKED_UA_SUBSTRINGS = [
  'baiduspider',
  'bytespider',
];

function isBlockedBotRequest(headers) {
  // Tencent AI residential proxy middleware (NetNut) leaks this internal header globally.
  if (hasOwn(headers, 'reqkeyproxyinfo')) {
    return true;
  }
  const ua = headers['user-agent'] ? headers['user-agent'].value : '';
  if (hasOwn(BLOCKED_EXACT_UAS, ua)) {
    return true;
  }
  const lowerUa = ua.toLowerCase();
  for (let i = 0; i < BLOCKED_UA_SUBSTRINGS.length; i++) {
    if (lowerUa.includes(BLOCKED_UA_SUBSTRINGS[i])) {
      return true;
    }
  }
  return false;
}

function handler(event) {
  const request = event.request;
  const headers = request.headers;
  const method = request.method;
  const uri = request.uri;
  const hostHeader = headers.host ? headers.host.value.toLowerCase() : '';

  // 0. Drop known abusive scrapers / leaked residential-proxy bots before redirect or origin lookup.
  if (isBlockedBotRequest(headers)) {
    return deny(403, 'Forbidden');
  }

  // 1. Canonical redirect: www.<domain> -> https://<domain>
  if (hostHeader.startsWith('www.')) {
    const apex = hostHeader.slice(4);
    const qsStr = serializeQueryString(request.querystring);
    return {
      statusCode: 301,
      statusDescription: 'Moved Permanently',
      headers: {
        location: { value: 'https://' + apex + uri + qsStr },
        'cache-control': { value: 'public, max-age=86400' },
      },
    };
  }

  // 2. Read-only site: only GET and HEAD allowed.
  if (method !== 'GET' && method !== 'HEAD') {
    return deny(405, 'Method Not Allowed');
  }

  // 3. Reject unnormalized/traversal/encoded-slash paths before allowlist matching.
  const lowerUri = uri.toLowerCase();
  if (
    uri.includes('//') ||
    uri.includes('..') ||
    uri.includes('\\') ||
    lowerUri.includes('%2f') ||
    lowerUri.includes('%5c') ||
    lowerUri.includes('%00')
  ) {
    return deny(400, 'Bad Request');
  }

  // 4. Strict path allowlist + strip unknown query params to prevent cache-busting.
  if (hasOwn(ALLOWED_HTML_EXACT, uri)) {
    request.querystring = filterQueryString(request.querystring, HTML_ALLOWED_PARAMS);
    return request;
  }

  if (hasOwn(ALLOWED_API_EXACT, uri)) {
    request.querystring = filterQueryString(request.querystring, API_ALLOWED_PARAMS);
    return request;
  }

  if (isAllowedStatic(uri)) {
    request.querystring = filterQueryString(request.querystring, STATIC_ALLOWED_PARAMS);
    return request;
  }

  return deny(404, 'Not Found');
}
