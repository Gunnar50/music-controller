from utils import constants

# Allow CSRF token to be used in API calls from Javascript
CSRF_COOKIE_HTTPONLY = False

# Spotify app credentials live in constants so non-Flask code can read them
SPOTIFY_CLIENT_ID = constants.SPOTIFY_CLIENT_ID
SPOTIFY_CLIENT_SECRET = constants.SPOTIFY_CLIENT_SECRET
SPOTIFY_REDIRECT_URI = constants.SPOTIFY_REDIRECT_URI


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

CSP_POLICY['img-src'] += ['https://i.scdn.co/image/']
