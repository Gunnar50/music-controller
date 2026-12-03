import os
from pathlib import Path

from dotenv import load_dotenv

# Load local development secrets from the repository root .env (if present).
# Real environment variables win, so shells and deploys keep working.
load_dotenv(Path(__file__).resolve().parents[2] / '.env')

GAE_ENV = os.getenv('GAE_ENV')
GAE_VERSION = os.getenv('GAE_VERSION')
GAE_PROJECT = os.getenv('GOOGLE_CLOUD_PROJECT')
IS_LOCAL = GAE_ENV is None or GAE_ENV == 'localdev'


# Spotify app credentials (https://developer.spotify.com/dashboard)
SPOTIFY_CLIENT_ID = os.environ.get('SPOTIFY_CLIENT_ID', '')
SPOTIFY_CLIENT_SECRET = os.environ.get('SPOTIFY_CLIENT_SECRET', '')
SPOTIFY_REDIRECT_URI = os.environ.get(
  'SPOTIFY_REDIRECT_URI', 'http://127.0.0.1:5000/api/spotify/callback'
)
