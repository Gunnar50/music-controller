import datetime

from utils import room_manager as room_manager_module
from utils.room_manager import RoomManager
from utils.room_manager import Track


def test_generate_code_is_five_letters():
  manager = RoomManager()
  code = manager.generate_code()
  assert len(code) == 5
  assert code.isalpha()
  assert code.isupper()


def test_create_room_adds_host():
  manager = RoomManager()
  room = manager.create_room(host_id='host-1', username='gustavo')

  assert room.room_code in manager.room_by_id
  assert room.host_id == 'host-1'
  assert [user.username for user in room.list_users()] == ['gustavo']
  assert room.get_user('host-1').is_host


def test_join_room_adds_guest():
  manager = RoomManager()
  room = manager.create_room(host_id='host-1', username='gustavo')

  joined = manager.join_room(room.room_code.lower(), 'guest-1', 'ana')

  assert joined is room
  assert [user.username for user in room.list_users()] == ['gustavo', 'ana']


def test_join_unknown_room_returns_none():
  manager = RoomManager()
  assert manager.join_room('ZZZZZ', 'guest-1', 'ana') is None


def test_host_leaving_deletes_room():
  manager = RoomManager()
  room = manager.create_room(host_id='host-1', username='gustavo')

  assert manager.leave_room(room.room_code, 'host-1')
  assert manager.get_room(room.room_code) is None


def test_guest_leaving_keeps_room():
  manager = RoomManager()
  room = manager.create_room(host_id='host-1', username='gustavo')
  manager.join_room(room.room_code, 'guest-1', 'ana')

  assert not manager.leave_room(room.room_code, 'guest-1')
  assert [user.username for user in room.list_users()] == ['gustavo']


def test_remove_user_removes_member():
  manager = RoomManager()
  room = manager.create_room(host_id='host-1', username='gustavo')
  manager.join_room(room.room_code, 'guest-1', 'ana')

  assert manager.remove_user(room.room_code, 'guest-1')
  assert [user.username for user in room.list_users()] == ['gustavo']
  assert not manager.remove_user(room.room_code, 'guest-1')


def test_remove_user_unknown_room_returns_false():
  manager = RoomManager()
  assert not manager.remove_user('ZZZZZ', 'guest-1')


def test_playback_cache_expires(monkeypatch):
  manager = RoomManager()
  room = manager.create_room(host_id='host-1', username='gustavo')
  room.set_playback(
    Track(track_id='1', name='Song', artists='Artist', album='Album')
  )

  assert room.get_cached_playback() is not None

  stale = datetime.datetime.now(datetime.UTC) - datetime.timedelta(seconds=10)
  monkeypatch.setattr(
    room_manager_module, 'PLAYBACK_CACHE_SECONDS', 2, raising=False
  )
  room.playback_updated_at = stale

  assert room.get_cached_playback() is None


def test_pending_auth_is_single_use():
  store = room_manager_module.PendingAuthStore()
  pending = store.create('ABCDE', 'host-1')

  assert store.pop(pending.state) == pending
  assert store.pop(pending.state) is None


def test_pending_auth_expires():
  store = room_manager_module.PendingAuthStore(ttl_seconds=0)
  pending = store.create('ABCDE', 'host-1')

  assert store.pop(pending.state) is None
