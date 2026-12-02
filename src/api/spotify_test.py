import datetime

import pytest

import main
from utils import spotify
from utils.room_manager import pending_auth
from utils.room_manager import room_manager
from utils.room_manager import SpotifyTokens
from utils.room_manager import Track


@pytest.fixture(autouse=True)
def no_device_transfer(monkeypatch):
  monkeypatch.setattr(spotify, 'ensure_active_device', lambda _token: None)


def test_play_activates_device_first(app, host, monkeypatch):
  client, room_code = host
  connect_spotify(room_code)
  calls = []
  monkeypatch.setattr(
    spotify,
    'ensure_active_device',
    lambda token: calls.append(('device', token)),
  )
  monkeypatch.setattr(
    spotify, 'play', lambda token: calls.append(('play', token))
  )
  monkeypatch.setattr(spotify, 'get_currently_playing', lambda _token: None)

  response = client.post(f'/api/spotify/{room_code}/play')

  assert response.status_code == 200
  assert calls == [('device', 'access'), ('play', 'access')]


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
def host(app, monkeypatch):
  client = app.test_client()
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
  response = client.post('/api/room/', json={'username': 'gustavo'})
  state = response.get_json()['redirect_url'].split('state=')[1].split('&')[0]
  callback = client.get(f'/api/spotify/callback?state={state}&code=code')
  return client, callback.headers['Location'].rsplit('/', 1)[1]


def disconnect_spotify(room_code):
  room = room_manager.get_room(room_code)
  assert room is not None
  room.spotify = None
  room.set_playback(None)
  return room


def get_state(client, room_code):
  location = client.get(f'/api/spotify/auth/{room_code}').headers['Location']
  return location.split('state=')[1].split('&')[0]


def connect_spotify(room_code):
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
  return room


def make_track(track_id='track-1', name='Song'):
  return Track(
    track_id=track_id,
    name=name,
    artists='Artist',
    album='Album',
    album_image_url='http://art',
    duration_ms=200000,
  )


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
  disconnect_spotify(room_code)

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
  disconnect_spotify(room_code)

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


def test_search_requires_member(app, host):
  _, room_code = host
  outsider = app.test_client()

  response = outsider.get(f'/api/spotify/{room_code}/search?query=song')

  assert response.status_code == 403
  assert (
    response.get_json()['description'] == 'Join the room before doing this.'
  )


def test_search_requires_spotify(app, host):
  _, room_code = host
  disconnect_spotify(room_code)

  response = host[0].get(f'/api/spotify/{room_code}/search?query=song')

  assert response.status_code == 409


def test_search_returns_tracks(app, host, monkeypatch):
  _, room_code = host
  connect_spotify(room_code)
  guest = app.test_client()
  guest.post(f'/api/room/{room_code}', json={'username': 'ana'})
  monkeypatch.setattr(
    spotify,
    'search_tracks',
    lambda _token, query, limit=10: [make_track(name=query)],
  )

  response = guest.get(f'/api/spotify/{room_code}/search?query=Song')

  assert response.status_code == 200
  assert response.get_json()['tracks'][0]['name'] == 'Song'


def test_add_to_queue_requires_member(app, host):
  _, room_code = host
  connect_spotify(room_code)
  outsider = app.test_client()

  response = outsider.post(
    f'/api/spotify/{room_code}/queue', json={'track_id': 'track-1'}
  )

  assert response.status_code == 403


def test_add_to_queue_and_list(app, host, monkeypatch):
  _, room_code = host
  connect_spotify(room_code)
  guest = app.test_client()
  guest.post(f'/api/room/{room_code}', json={'username': 'ana'})
  added = []
  monkeypatch.setattr(
    spotify,
    'add_to_queue',
    lambda _token, track_id: added.append(track_id),
  )
  monkeypatch.setattr(
    spotify, 'get_track', lambda _token, track_id: make_track(track_id)
  )
  monkeypatch.setattr(
    spotify, 'get_queue', lambda _token: [make_track('track-2', 'Next')]
  )

  queued = guest.post(
    f'/api/spotify/{room_code}/queue', json={'track_id': 'track-1'}
  )
  listed = guest.get(f'/api/spotify/{room_code}/queue')

  assert queued.status_code == 200
  assert queued.get_json()['message'] == 'Added to queue'
  assert queued.get_json()['track']['track_id'] == 'track-1'
  assert added == ['track-1']
  assert listed.status_code == 200
  assert [track['name'] for track in listed.get_json()['queue']] == ['Next']


def test_add_to_queue_requires_track_id(app, host):
  _, room_code = host
  connect_spotify(room_code)

  response = host[0].post(f'/api/spotify/{room_code}/queue', json={})

  assert response.status_code == 400


def playing_payload(track_id='track-1', name='Song'):
  return {
    'progress_ms': 0,
    'is_playing': True,
    'item': {
      'id': track_id,
      'name': name,
      'duration_ms': 200000,
      'artists': [{'name': 'Artist'}],
      'album': {'name': 'Album', 'images': []},
    },
  }


def join_guest(app, room_code, username='ana'):
  client = app.test_client()
  client.post(f'/api/room/{room_code}', json={'username': username})
  return client


def test_vote_requires_member(app, host):
  _, room_code = host
  connect_spotify(room_code)

  response = app.test_client().post(f'/api/spotify/{room_code}/vote')

  assert response.status_code == 403
  assert (
    response.get_json()['description'] == 'Join the room before doing this.'
  )


def test_vote_requires_spotify(app, host):
  _, room_code = host
  disconnect_spotify(room_code)

  response = host[0].post(f'/api/spotify/{room_code}/vote')

  assert response.status_code == 409


def test_vote_without_playing_song(app, host, monkeypatch):
  _, room_code = host
  connect_spotify(room_code)
  monkeypatch.setattr(spotify, 'get_currently_playing', lambda _token: None)

  response = host[0].post(f'/api/spotify/{room_code}/vote')

  assert response.status_code == 409
  assert response.get_json()['description'] == 'Nothing is playing right now.'


def test_single_guest_vote_does_not_skip_two_people(app, host, monkeypatch):
  _, room_code = host
  connect_spotify(room_code)
  guest = join_guest(app, room_code)
  skipped = []
  monkeypatch.setattr(spotify, 'skip', lambda token: skipped.append(token))
  monkeypatch.setattr(
    spotify, 'get_currently_playing', lambda _token: playing_payload()
  )

  response = guest.post(f'/api/spotify/{room_code}/vote')
  payload = response.get_json()

  assert response.status_code == 200
  assert payload == {
    'message': 'Vote counted',
    'votes': 1,
    'required': 2,
    'skipped': False,
    'is_playing': True,
  }
  assert skipped == []


def test_host_vote_completes_skip_for_two_people(app, host, monkeypatch):
  client, room_code = host
  connect_spotify(room_code)
  guest = join_guest(app, room_code)
  skipped = []
  monkeypatch.setattr(spotify, 'skip', lambda token: skipped.append(token))
  monkeypatch.setattr(
    spotify, 'get_currently_playing', lambda _token: playing_payload()
  )

  guest.post(f'/api/spotify/{room_code}/vote')
  response = client.post(f'/api/spotify/{room_code}/vote')
  payload = response.get_json()

  assert response.status_code == 200
  assert payload['skipped'] is True
  assert payload['votes'] == 2
  assert payload['required'] == 2
  assert skipped == ['access']


def test_two_of_three_votes_skip(app, host, monkeypatch):
  _, room_code = host
  connect_spotify(room_code)
  ana = join_guest(app, room_code, 'ana')
  bia = join_guest(app, room_code, 'bia')
  skipped = []
  monkeypatch.setattr(spotify, 'skip', lambda token: skipped.append(token))
  monkeypatch.setattr(
    spotify, 'get_currently_playing', lambda _token: playing_payload()
  )

  first = ana.post(f'/api/spotify/{room_code}/vote').get_json()
  second = bia.post(f'/api/spotify/{room_code}/vote').get_json()

  assert first['required'] == 2
  assert first['skipped'] is False
  assert second['skipped'] is True
  assert skipped == ['access']


def test_duplicate_vote_is_not_counted(app, host, monkeypatch):
  _, room_code = host
  connect_spotify(room_code)
  guest = join_guest(app, room_code)
  monkeypatch.setattr(spotify, 'skip', lambda _token: None)
  monkeypatch.setattr(
    spotify, 'get_currently_playing', lambda _token: playing_payload()
  )

  guest.post(f'/api/spotify/{room_code}/vote')
  response = guest.post(f'/api/spotify/{room_code}/vote')

  assert response.status_code == 200
  assert response.get_json()['votes'] == 1
  assert response.get_json()['skipped'] is False


def test_state_reports_votes(app, host, monkeypatch):
  client, room_code = host
  connect_spotify(room_code)
  guest = join_guest(app, room_code)
  monkeypatch.setattr(
    spotify, 'get_currently_playing', lambda _token: playing_payload()
  )

  guest.post(f'/api/spotify/{room_code}/vote')
  guest_state = guest.get(f'/api/room/{room_code}/state').get_json()
  host_state = client.get(f'/api/room/{room_code}/state').get_json()

  assert guest_state['skip_votes'] == 1
  assert guest_state['skip_votes_required'] == 2
  assert guest_state['has_voted_skip'] is True
  assert host_state['has_voted_skip'] is False
