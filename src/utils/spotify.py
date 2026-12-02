import datetime
import logging
import urllib.parse

import flask
import requests

from utils.room_manager import Room
from utils.room_manager import SpotifyTokens
from utils.room_manager import Track

LOGGER = logging.getLogger(__name__)

AUTHORIZE_URL = 'https://accounts.spotify.com/authorize'
TOKEN_URL = 'https://accounts.spotify.com/api/token'
API_BASE_URL = 'https://api.spotify.com/v1'
SCOPES = (
  'user-read-playback-state',
  'user-modify-playback-state',
  'user-read-currently-playing',
)
TIMEOUT_SECONDS = 10


class SpotifyError(Exception):
  """Raised when the Spotify API cannot be reached or returns an error."""


def get_config(name: str) -> str:
  return str(flask.current_app.config.get(name) or '')


def is_configured() -> bool:
  return bool(
    get_config('SPOTIFY_CLIENT_ID')
    and get_config('SPOTIFY_CLIENT_SECRET')
    and get_config('SPOTIFY_REDIRECT_URI')
  )


def get_authorize_url(state: str) -> str:
  params = {
    'client_id': get_config('SPOTIFY_CLIENT_ID'),
    'response_type': 'code',
    'redirect_uri': get_config('SPOTIFY_REDIRECT_URI'),
    'scope': ' '.join(SCOPES),
    'state': state,
  }
  return f'{AUTHORIZE_URL}?{urllib.parse.urlencode(params)}'


def exchange_code(code: str) -> dict:
  """Exchange an authorization code for an access/refresh token pair."""
  return _token_request(
    {
      'grant_type': 'authorization_code',
      'code': code,
      'redirect_uri': get_config('SPOTIFY_REDIRECT_URI'),
    }
  )


def refresh_access_token(refresh_token: str) -> dict:
  return _token_request(
    {'grant_type': 'refresh_token', 'refresh_token': refresh_token}
  )


def _token_request(payload: dict) -> dict:
  try:
    response = requests.post(
      TOKEN_URL,
      data=payload,
      auth=(
        get_config('SPOTIFY_CLIENT_ID'),
        get_config('SPOTIFY_CLIENT_SECRET'),
      ),
      timeout=TIMEOUT_SECONDS,
    )
  except requests.RequestException as error:
    raise SpotifyError(f'Token request failed: {error}') from error

  if response.status_code != 200:
    raise SpotifyError(f'Token request failed: {response.text}')

  return response.json()


def get_currently_playing(access_token: str) -> dict | None:
  """Return the currently playing item, or None when nothing is playing."""
  response = _api_request('GET', '/me/player/currently-playing', access_token)
  if response.status_code == 204 or not response.content:
    return None
  if response.status_code != 200:
    raise SpotifyError(f'Could not read playback: {response.text}')
  return response.json()


def get_devices(access_token: str) -> list[dict]:
  """Return the Spotify Connect devices available to the account."""
  response = _api_request('GET', '/me/player/devices', access_token)
  if not response.content:
    return []
  return response.json().get('devices') or []


def transfer_playback(access_token: str, device_id: str) -> None:
  """Move playback to a device without starting it."""
  _api_request(
    'PUT',
    '/me/player',
    access_token,
    json_body={'device_ids': [device_id], 'play': False},
  )


def ensure_active_device(access_token: str) -> None:
  """Make an available device active so playback commands have a target.

  Spotify rejects play, skip and queue calls with NO_ACTIVE_DEVICE until a
  device has been used. Transferring playback with play disabled activates a
  device without starting anything.
  """
  devices = get_devices(access_token)
  if any(device.get('is_active') for device in devices):
    return

  for device in devices:
    device_id = device.get('id')
    if device_id and not device.get('is_restricted'):
      transfer_playback(access_token, str(device_id))
      return

  raise SpotifyError(
    'No Spotify device is available. Open Spotify on a phone or computer '
    'and try again.'
  )


def play(access_token: str) -> None:
  _api_request('PUT', '/me/player/play', access_token)


def pause(access_token: str) -> None:
  _api_request('PUT', '/me/player/pause', access_token)


def skip(access_token: str) -> None:
  _api_request('POST', '/me/player/next', access_token)


def search_tracks(
  access_token: str, query: str, limit: int = 10
) -> list[Track]:
  """Search Spotify's catalogue for tracks matching the query."""
  response = _api_request(
    'GET',
    '/search',
    access_token,
    params={'q': query, 'type': 'track', 'limit': str(limit)},
  )
  items = (response.json().get('tracks') or {}).get('items') or []
  return [track for item in items if (track := parse_item(item)) is not None]


def get_track(access_token: str, track_id: str) -> Track | None:
  """Return a single track by its Spotify id."""
  response = _api_request('GET', f'/tracks/{track_id}', access_token)
  if not response.content:
    return None
  return parse_item(response.json())


def add_to_queue(access_token: str, track_id: str) -> None:
  """Append a track to the host's playback queue."""
  _api_request(
    'POST',
    '/me/player/queue',
    access_token,
    params={'uri': f'spotify:track:{track_id}'},
  )


def get_queue(access_token: str) -> list[Track]:
  """Return the tracks queued after the current one."""
  response = _api_request('GET', '/me/player/queue', access_token)
  if response.status_code == 204 or not response.content:
    return []
  items = response.json().get('queue') or []
  return [track for item in items if (track := parse_item(item)) is not None]


def _api_request(
  method: str,
  path: str,
  access_token: str,
  params: dict[str, str] | None = None,
  json_body: dict | None = None,
) -> requests.Response:
  try:
    response = requests.request(
      method,
      f'{API_BASE_URL}{path}',
      headers={'Authorization': f'Bearer {access_token}'},
      params=params,
      json=json_body,
      timeout=TIMEOUT_SECONDS,
    )
  except requests.RequestException as error:
    raise SpotifyError(f'Spotify request failed: {error}') from error

  if response.status_code in (401, 403, 404):
    raise SpotifyError(_error_message(response))
  if response.status_code >= 500:
    raise SpotifyError(f'Spotify is unavailable: {response.text}')

  return response


def _error_message(response: requests.Response) -> str:
  try:
    error = response.json().get('error', {})
  except ValueError:
    return f'Spotify request failed with {response.status_code}'

  message = error.get('message') or error.get('reason')
  if message:
    return str(message)
  return f'Spotify request failed with {response.status_code}'


def parse_track(payload: dict | None) -> Track | None:
  """Convert a currently-playing payload into a Track."""
  if not payload:
    return None

  item = payload.get('item')
  if not item:
    return None

  track = parse_item(item)
  if track is None:
    return None

  return track.model_copy(
    update={
      'progress_ms': int(payload.get('progress_ms') or 0),
      'is_playing': bool(payload.get('is_playing')),
    }
  )


def parse_item(item: dict | None) -> Track | None:
  """Convert a Spotify track object into a Track."""
  if not item:
    return None

  images = item.get('album', {}).get('images') or []
  artists = ', '.join(
    artist.get('name', '') for artist in item.get('artists', [])
  )

  return Track(
    track_id=item.get('id') or '',
    name=item.get('name') or '',
    artists=artists,
    album=item.get('album', {}).get('name') or '',
    album_image_url=images[0].get('url') if images else None,
    duration_ms=int(item.get('duration_ms') or 0),
  )


def build_tokens(payload: dict) -> dict:
  """Convert a token payload into SpotifyTokens field values."""
  expires_in = int(payload.get('expires_in') or 3600)
  return {
    'access_token': payload['access_token'],
    'refresh_token': payload.get('refresh_token') or '',
    'expires_at': datetime.datetime.now(datetime.UTC)
    + datetime.timedelta(seconds=expires_in),
    'scope': payload.get('scope') or '',
  }


def get_valid_access_token(room: Room) -> str:
  """Return a usable access token, refreshing it when it is about to expire."""
  tokens = room.spotify
  if tokens is None:
    raise SpotifyError('Spotify is not connected')

  margin = datetime.timedelta(seconds=30)
  if tokens.expires_at - margin > datetime.datetime.now(datetime.UTC):
    return tokens.access_token

  values = build_tokens(refresh_access_token(tokens.refresh_token))
  if not values['refresh_token']:
    values['refresh_token'] = tokens.refresh_token
  room.set_spotify_tokens(SpotifyTokens(**values))
  return str(values['access_token'])


def get_room_track(room: Room, force: bool = False) -> Track | None:
  """Return the room playback, using the short lived cache when possible."""
  if not force and (cached := room.get_cached_playback()) is not None:
    return cached
  if room.spotify is None:
    return None

  access_token = get_valid_access_token(room)
  track = parse_track(get_currently_playing(access_token))
  room.set_playback(track)
  return track
