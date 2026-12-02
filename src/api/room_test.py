import pytest

import main
from utils import spotify
from utils.room_manager import pending_auth
from utils.room_manager import room_manager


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


@pytest.fixture(autouse=True)
def fake_spotify(monkeypatch):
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
  monkeypatch.setattr(spotify, 'ensure_active_device', lambda _token: None)
  monkeypatch.setattr(spotify, 'get_currently_playing', lambda _token: None)


def authorize(client, username):
  """Create a room through the Spotify round trip and return its code."""
  response = client.post('/api/room/', json={'username': username})
  state = response.get_json()['redirect_url'].split('state=')[1].split('&')[0]
  callback = client.get(f'/api/spotify/callback?state={state}&code=code')
  return callback.headers['Location'].rsplit('/', 1)[1]


@pytest.fixture
def host(app):
  client = app.test_client()
  return client, authorize(client, 'gustavo')


def test_create_room_redirects_to_spotify(app):
  response = app.test_client().post('/api/room/', json={'username': 'gustavo'})
  payload = response.get_json()

  assert response.status_code == 200
  assert payload['message'] == 'Connect Spotify to finish creating the room'
  assert payload['room_code'] == ''
  assert payload['redirect_url'].startswith(spotify.AUTHORIZE_URL)
  assert room_manager.room_by_id == {}


def test_create_room_requires_username(app):
  response = app.test_client().post('/api/room/', json={})

  assert response.status_code == 400
  assert response.get_json()['description'] == 'Invalid params given.'


def test_create_room_requires_spotify_config(app):
  app.config['SPOTIFY_CLIENT_ID'] = ''

  response = app.test_client().post('/api/room/', json={'username': 'gustavo'})

  assert response.status_code == 503
  assert room_manager.room_by_id == {}


def test_callback_creates_room(app):
  client = app.test_client()
  room_code = authorize(client, 'gustavo')

  room = room_manager.get_room(room_code)
  assert room is not None
  assert [user.username for user in room.list_users()] == ['gustavo']
  assert room.list_users()[0].is_host is True
  assert room.spotify is not None
  assert room.spotify.access_token == 'access'


def test_callback_denied_creates_no_room(app):
  client = app.test_client()
  response = client.post('/api/room/', json={'username': 'gustavo'})
  state = response.get_json()['redirect_url'].split('state=')[1].split('&')[0]

  callback = client.get(f'/api/spotify/callback?state={state}&error=denied')

  assert callback.status_code == 502
  assert room_manager.room_by_id == {}


def test_join_room_returns_model(app, host):
  _, room_code = host
  response = app.test_client().post(
    f'/api/room/{room_code}', json={'username': 'ana'}
  )

  assert response.status_code == 200
  assert response.get_json() == {
    'message': 'Joined room',
    'room_code': room_code,
    'redirect_url': f'/room/{room_code}',
  }


def test_join_unknown_room(app):
  response = app.test_client().post('/api/room/ZZZZZ', json={'username': 'ana'})

  assert response.status_code == 404


def test_path_room_code_wins_over_query(app, host):
  _, room_code = host
  response = app.test_client().post(
    f'/api/room/{room_code}?room_code=ZZZZZ', json={'username': 'ana'}
  )

  assert response.status_code == 200
  assert response.get_json()['room_code'] == room_code


def test_users_returns_model(app, host):
  client, room_code = host
  app.test_client().post(f'/api/room/{room_code}', json={'username': 'ana'})

  response = client.get(f'/api/room/{room_code}/users')
  payload = response.get_json()

  assert response.status_code == 200
  assert [user['username'] for user in payload['users']] == ['gustavo', 'ana']
  assert payload['users'][0]['is_host'] is True


def test_state_returns_model(app, host):
  client, room_code = host
  response = client.get(f'/api/room/{room_code}/state')
  payload = response.get_json()

  assert response.status_code == 200
  assert payload['room_code'] == room_code
  assert payload['username'] == 'gustavo'
  assert payload['is_host'] is True
  assert payload['track'] is None
  assert payload['error'] is None


def test_remove_user_requires_host(app, host):
  _, room_code = host
  guest = app.test_client()
  guest.post(f'/api/room/{room_code}', json={'username': 'ana'})
  room = room_manager.get_room(room_code)
  assert room is not None
  guest_id = room.list_users()[1].user_id

  response = guest.post(f'/api/room/{room_code}/users/{guest_id}/remove')

  assert response.status_code == 403
  assert [user.username for user in room.list_users()] == ['gustavo', 'ana']


def test_host_removes_guest(app, host):
  client, room_code = host
  guest = app.test_client()
  guest.post(f'/api/room/{room_code}', json={'username': 'ana'})
  room = room_manager.get_room(room_code)
  assert room is not None
  guest_id = room.list_users()[1].user_id

  response = client.post(f'/api/room/{room_code}/users/{guest_id}/remove')
  payload = response.get_json()

  assert response.status_code == 200
  assert [user['username'] for user in payload['users']] == ['gustavo']
  assert guest.get(f'/api/room/{room_code}/state').status_code == 403


def test_host_cannot_remove_self(app, host):
  client, room_code = host
  room = room_manager.get_room(room_code)
  assert room is not None

  response = client.post(f'/api/room/{room_code}/users/{room.host_id}/remove')

  assert response.status_code == 400


def test_remove_unknown_user(app, host):
  client, room_code = host

  response = client.post(f'/api/room/{room_code}/users/missing/remove')

  assert response.status_code == 404
  assert response.get_json()['description'] == 'User is not in this room.'


def test_leave_room_returns_model(app, host):
  client, room_code = host
  response = client.post(f'/api/room/{room_code}/leave')

  assert response.status_code == 200
  assert response.get_json() == {
    'message': 'Left room successfully',
    'redirect_url': '/',
  }
  assert room_manager.get_room(room_code) is None
