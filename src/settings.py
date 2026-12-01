import os

# Allow CSRF token to be used in API calls from Javascript
CSRF_COOKIE_HTTPONLY = False

# Flask session signing key. Set SECRET_KEY in the environment when deployed.
SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-only-secret-key')

# Spotify app credentials (https://developer.spotify.com/dashboard)
SPOTIFY_CLIENT_ID = os.environ.get('SPOTIFY_CLIENT_ID', '')
SPOTIFY_CLIENT_SECRET = os.environ.get('SPOTIFY_CLIENT_SECRET', '')
SPOTIFY_REDIRECT_URI = os.environ.get(
  'SPOTIFY_REDIRECT_URI', 'http://127.0.0.1:5000/api/spotify/callback'
)

NONE = "'none'"
SELF = "'self'"
DATA = 'data:'

# Start with strict
CSP_POLICY = {
  'default-src': [NONE],
  'connect-src': [SELF],
  'img-src': [SELF],
  'script-src': [SELF],
  'style-src': [SELF],
}
