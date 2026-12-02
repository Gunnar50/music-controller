import datetime

import pytest

import main
from utils import spotify
from utils.room_manager import pending_auth
from utils.room_manager import room_manager
from utils.room_manager import SpotifyTokens


@pytest.fixture
def app():
  application = main.app
  application.config.update(
    TESTING=True,
    SPOTIFY_CLIENT_ID='client-id',
    SPOTIFY_CLIENT_SECRET='client-secret',
    SPOTIFY_REDIRECT_URI='http://127.0.0.1:5000/api/spotify/callback',
  )
  room_manager.clear()
  pending_auth.clear()
  yield application
  room_manager.clear()
  pending_auth.clear()


@pytest.fixture
def host(app):
  client = app.test_client()
  response = client.post('/api/room/', json={'username': 'gustavo'})
  return client, response.get_json()['room_code']


def get_state(client, room_code):
  location = client.get(f'/api/spotify/auth/{room_code}').headers['Location']
  return location.split('state=')[1].split('&')[0]


def test_callback_works_without_session_cookie(app, host, monkeypatch):
  _, room_code = host
  state = get_state(host[0], room_code)
  monkeypatch.setattr(
    spotify,
    'exchange_code',
    lambda _code: {
      'access_token': 'access',
      'refresh_token': 'refresh',
      'expires_in': 3600,
      'scope': 'scope',
    },
  )

  # A fresh client has no session cookie, like a host mismatch round trip
  response = app.test_client().get(
    f'/api/spotify/callback?state={state}&code=code'
  )

  assert response.status_code == 302
  assert response.headers['Location'] == f'/room/{room_code}'
  room = room_manager.get_room(room_code)
  assert room is not None
  assert room.spotify is not None
  assert room.spotify.access_token == 'access'


def test_callback_state_is_single_use(app, host):
  _, room_code = host
  state = get_state(host[0], room_code)

  app.test_client().get(f'/api/spotify/callback?state={state}&code=code')
  response = app.test_client().get(
    f'/api/spotify/callback?state={state}&code=code'
  )

  assert response.status_code == 400
  assert 'expired' in response.get_json()['description']


def test_callback_unknown_state(app):
  response = app.test_client().get(
    '/api/spotify/callback?state=bogus&code=code'
  )

  assert response.status_code == 400


def test_callback_missing_state(app):
  response = app.test_client().get('/api/spotify/callback?code=code')

  assert response.status_code == 400
  assert response.get_json()['description'] == 'Invalid params given.'


def test_callback_denied(app, host):
  _, room_code = host
  state = get_state(host[0], room_code)

  response = host[0].get(f'/api/spotify/callback?state={state}&error=denied')

  assert response.status_code == 502
  assert 'denied' in response.get_json()['description']


def test_auth_requires_host(app, host):
  _, room_code = host
  guest = app.test_client()
  guest.post(f'/api/room/{room_code}', json={'username': 'ana'})

  response = guest.get(f'/api/spotify/auth/{room_code}')

  assert response.status_code == 403


def test_auth_requires_spotify_config(app, host):
  _, room_code = host
  app.config['SPOTIFY_CLIENT_ID'] = ''

  response = host[0].get(f'/api/spotify/auth/{room_code}')

  assert response.status_code == 503


def test_auth_unknown_room(app):
  response = app.test_client().get('/api/spotify/auth/ZZZZZ')

  assert response.status_code == 404


def test_current_song_requires_spotify(app, host):
  _, room_code = host

  response = host[0].get(f'/api/spotify/{room_code}')

  assert response.status_code == 409


def test_current_song_returns_flat_track(app, host, monkeypatch):
  _, room_code = host
  room = room_manager.get_room(room_code)
  assert room is not None
  room.set_spotify_tokens(
    SpotifyTokens(
      access_token='access',
      refresh_token='refresh',
      expires_at=datetime.datetime.now(datetime.UTC)
      + datetime.timedelta(hours=1),
    )
  )
  monkeypatch.setattr(
    spotify,
    'get_currently_playing',
    lambda _token: {
      'progress_ms': 1000,
      'is_playing': True,
      'item': {
        'id': 'track-1',
        'name': 'Song',
        'duration_ms': 200000,
        'artists': [{'name': 'Artist'}],
        'album': {'name': 'Album', 'images': [{'url': 'http://art'}]},
      },
    },
  )

  response = host[0].get(f'/api/spotify/{room_code}')
  payload = response.get_json()

  assert response.status_code == 200
  assert payload == {
    'track': {
      'track_id': 'track-1',
      'name': 'Song',
      'artists': 'Artist',
      'album': 'Album',
      'album_image_url': 'http://art',
      'duration_ms': 200000,
      'progress_ms': 1000,
      'is_playing': True,
    }
  }


def test_current_song_empty_when_nothing_playing(app, host, monkeypatch):
  _, room_code = host
  room = room_manager.get_room(room_code)
  assert room is not None
  room.set_spotify_tokens(
    SpotifyTokens(
      access_token='access',
      refresh_token='refresh',
      expires_at=datetime.datetime.now(datetime.UTC)
      + datetime.timedelta(hours=1),
    )
  )
  monkeypatch.setattr(spotify, 'get_currently_playing', lambda _token: None)

  response = host[0].get(f'/api/spotify/{room_code}')
  payload = response.get_json()

  assert response.status_code == 200
  assert payload == {'track': None}


def test_play_and_pause_require_host(app, host):
  _, room_code = host
  guest = app.test_client()
  guest.post(f'/api/room/{room_code}', json={'username': 'ana'})

  assert guest.post(f'/api/spotify/{room_code}/play').status_code == 403
  assert guest.post(f'/api/spotify/{room_code}/pause').status_code == 403
  assert guest.post(f'/api/spotify/{room_code}/skip').status_code == 403


def test_play_and_pause_return_playback(app, host, monkeypatch):
  client, room_code = host
  room = room_manager.get_room(room_code)
  assert room is not None
  room.set_spotify_tokens(
    SpotifyTokens(
      access_token='access',
      refresh_token='refresh',
      expires_at=datetime.datetime.now(datetime.UTC)
      + datetime.timedelta(hours=1),
    )
  )
  monkeypatch.setattr(spotify, 'play', lambda _token: None)
  monkeypatch.setattr(spotify, 'pause', lambda _token: None)
  monkeypatch.setattr(spotify, 'get_currently_playing', lambda _token: None)

  play = client.post(f'/api/spotify/{room_code}/play')
  pause = client.post(f'/api/spotify/{room_code}/pause')

  assert play.status_code == 200
  assert play.get_json() == {'message': 'Playing', 'is_playing': True}
  assert pause.status_code == 200
  assert pause.get_json() == {'message': 'Paused', 'is_playing': False}


def test_skip_requires_spotify(app, host):
  _, room_code = host

  response = host[0].post(f'/api/spotify/{room_code}/skip')

  assert response.status_code == 409


def test_skip_returns_playback(app, host, monkeypatch):
  client, room_code = host
  room = room_manager.get_room(room_code)
  assert room is not None
  room.set_spotify_tokens(
    SpotifyTokens(
      access_token='access',
      refresh_token='refresh',
      expires_at=datetime.datetime.now(datetime.UTC)
      + datetime.timedelta(hours=1),
    )
  )
  skipped = []
  monkeypatch.setattr(spotify, 'skip', lambda token: skipped.append(token))
  monkeypatch.setattr(
    spotify,
    'get_currently_playing',
    lambda _token: {
      'progress_ms': 0,
      'is_playing': True,
      'item': {
        'id': 'track-2',
        'name': 'Next song',
        'duration_ms': 100000,
        'artists': [{'name': 'Artist'}],
        'album': {'name': 'Album', 'images': []},
      },
    },
  )

  response = client.post(f'/api/spotify/{room_code}/skip')

  assert response.status_code == 200
  assert response.get_json() == {'message': 'Skipped', 'is_playing': True}
  assert skipped == ['access']
