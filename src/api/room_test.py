import pytest

import main
from utils.room_manager import pending_auth
from utils.room_manager import room_manager


@pytest.fixture
def app():
  application = main.app
  application.config.update(TESTING=True)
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


def test_create_room_returns_model(app):
  response = app.test_client().post('/api/room/', json={'username': 'gustavo'})
  payload = response.get_json()

  assert response.status_code == 200
  assert payload['message'] == 'Room created'
  assert len(payload['room_code']) == 5
  assert payload['redirect_url'] == f'/room/{payload["room_code"]}'


def test_create_room_requires_username(app):
  response = app.test_client().post('/api/room/', json={})

  assert response.status_code == 400
  assert response.get_json()['description'] == 'Invalid params given.'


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
  assert payload['spotify_connected'] is False
  assert payload['track'] is None
  assert payload['error'] is None


def test_leave_room_returns_model(app, host):
  client, room_code = host
  response = client.post(f'/api/room/{room_code}/leave')

  assert response.status_code == 200
  assert response.get_json() == {
    'message': 'Left room successfully',
    'redirect_url': '/',
  }
  assert room_manager.get_room(room_code) is None
