import datetime
import random
import secrets

from google.appengine.ext import ndb

from utils.models import PendingAuth
from utils.models import Room

CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ'
CODE_LENGTH = 5


class PendingAuthStore:
  """Short lived OAuth states, kept server side so the callback does not
  depend on the session cookie surviving the trip through Spotify."""

  def __init__(self, ttl_seconds: int = 600):
    self.ttl_seconds = ttl_seconds

  def create(
    self, room_code: str, user_id: str, username: str = ''
  ) -> PendingAuth:
    self._prune()
    pending = PendingAuth(
      id=secrets.token_urlsafe(16),
      room_code=room_code,
      user_id=user_id,
      username=username,
    )
    pending.put()
    return pending

  def pop(self, state: str) -> PendingAuth | None:
    self._prune()
    key = ndb.Key(PendingAuth, state)
    pending = key.get()
    if pending is None:
      return None
    key.delete()
    return pending

  def _prune(self) -> None:
    cutoff = datetime.datetime.now(datetime.UTC) - datetime.timedelta(
      seconds=self.ttl_seconds
    )
    stale = PendingAuth.query(PendingAuth.created_at < cutoff)
    for key in stale.iter(keys_only=True):
      key.delete()

  def clear(self) -> None:
    for key in PendingAuth.query().iter(keys_only=True):
      key.delete()


class RoomManager:
  def generate_code(self, length: int = CODE_LENGTH) -> str:
    while True:
      code = ''.join(random.choices(CODE_ALPHABET, k=length))
      if Room.get_by_id(code) is None:
        return code

  def create_room(self, host_id: str, username: str) -> Room:
    room = Room(id=self.generate_code(), host_id=host_id)
    room.add_user(host_id, username, is_host=True)
    room.put()
    return room

  def get_room(self, room_code: str | None) -> Room | None:
    if not room_code:
      return None
    return Room.get_by_id(room_code.upper())

  def delete_room(self, room_code: str) -> bool:
    key = ndb.Key(Room, room_code.upper())
    if key.get() is None:
      return False
    key.delete()
    return True

  def join_room(
    self, room_code: str, user_id: str, username: str
  ) -> Room | None:
    room = self.get_room(room_code)
    if room is None:
      return None
    room.add_user(user_id, username)
    room.put()
    return room

  def remove_user(self, room_code: str, user_id: str) -> bool:
    """Remove a user from the room. Returns True when they were a member."""
    room = self.get_room(room_code)
    if room is None:
      return False
    if not room.remove_user(user_id):
      return False
    room.put()
    return True

  def leave_room(self, room_code: str, user_id: str) -> bool:
    """Remove the user from the room. Returns True if the room was deleted."""
    room = self.get_room(room_code)
    if room is None:
      return False
    if room.host_id == user_id:
      return self.delete_room(room.room_code)
    room.remove_user(user_id)
    room.put()
    return False

  def clear(self) -> None:
    for key in Room.query().iter(keys_only=True):
      key.delete()


room_manager = RoomManager()
pending_auth = PendingAuthStore()
