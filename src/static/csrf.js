const CSRF_COOKIE_NAME = '_csrf_token';
const CSRF_HEADER_NAME = 'X-CSRFToken';
const SAFE_METHODS = ['GET', 'HEAD', 'OPTIONS'];

function readCookie(name) {
  const prefix = `${name}=`;
  for (const part of document.cookie.split(';')) {
    const cookie = part.trim();
    if (cookie.startsWith(prefix)) {
      return decodeURIComponent(cookie.slice(prefix.length));
    }
  }
  return '';
}

// flask-seasurf rejects unsafe requests without the token header, so every
// non-GET call goes through here.
function csrfFetch(url, options = {}) {
  const method = (options.method || 'GET').toUpperCase();
  if (SAFE_METHODS.includes(method)) {
    return fetch(url, options);
  }
  const token = readCookie(CSRF_COOKIE_NAME);
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set(CSRF_HEADER_NAME, token);
  }
  return fetch(url, { ...options, headers });
}
