import datetime
import random
import secrets

import pydantic

CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ'
CODE_LENGTH = 5
PLAYBACK_CACHE_SECONDS = 2


class RoomUser(pydantic.BaseModel):
  user_id: str
  username: str
  joined_at: datetime.datetime
  is_host: bool = False


class SpotifyTokens(pydantic.BaseModel):
  access_token: str
  refresh_token: str
  expires_at: datetime.datetime
  scope: str = ''


class Track(pydantic.BaseModel):
  track_id: str
  name: str
  artists: str
  album: str
  album_image_url: str | None = None
  duration_ms: int = 0
  progress_ms: int = 0
  is_playing: bool = False


class Room(pydantic.BaseModel):
  created_at: datetime.datetime
  room_code: str
  host_id: str
  users: dict[str, RoomUser] = pydantic.Field(default_factory=dict)
  spotify: SpotifyTokens | None = None
  playback: Track | None = None
  playback_updated_at: datetime.datetime | None = None
  skip_votes: dict[str, set[str]] = pydantic.Field(default_factory=dict)

  def add_user(
    self, user_id: str, username: str, is_host: bool = False
  ) -> RoomUser:
    user = RoomUser(
      user_id=user_id,
      username=username,
      joined_at=datetime.datetime.now(datetime.UTC),
      is_host=is_host,
    )
    self.users[user_id] = user
    return user

  def remove_user(self, user_id: str) -> bool:
    for voters in self.skip_votes.values():
      voters.discard(user_id)
    return self.users.pop(user_id, None) is not None

  def get_user(self, user_id: str) -> RoomUser | None:
    return self.users.get(user_id)

  def list_users(self) -> list[RoomUser]:
    return sorted(self.users.values(), key=lambda user: user.joined_at)

  def set_spotify_tokens(self, tokens: SpotifyTokens) -> None:
    self.spotify = tokens

  def set_playback(self, track: Track | None) -> None:
    previous_id = self.playback.track_id if self.playback else None
    current_id = track.track_id if track else None
    if current_id != previous_id:
      # Votes belong to a single song, so a new song starts from zero
      self.skip_votes.clear()
    self.playback = track
    self.playback_updated_at = datetime.datetime.now(datetime.UTC)

  def get_cached_playback(self) -> Track | None:
    if self.playback_updated_at is None:
      return None
    age = datetime.datetime.now(datetime.UTC) - self.playback_updated_at
    if age.total_seconds() > PLAYBACK_CACHE_SECONDS:
      return None
    return self.playback

  def add_skip_vote(self, track_id: str, user_id: str) -> bool:
    """Record a vote. Returns False when the user had already voted."""
    voters = self.skip_votes.setdefault(track_id, set())
    if user_id in voters:
      return False
    voters.add(user_id)
    return True

  def has_skip_vote(self, track_id: str, user_id: str) -> bool:
    return user_id in self.skip_votes.get(track_id, set())

  def skip_vote_count(self, track_id: str) -> int:
    return len(self.skip_votes.get(track_id, set()))

  def required_skip_votes(self) -> int:
    """Votes needed to skip: more than half of the people in the room."""
    return len(self.users) // 2 + 1


class PendingAuth(pydantic.BaseModel):
  """An OAuth round trip that is waiting for Spotify to call back.

  A pending auth either belongs to an existing room, or carries the username
  for a room that must be created once Spotify authorizes the host.
  """

  state: str
  user_id: str
  created_at: datetime.datetime
  room_code: str = ''
  username: str = ''


class PendingAuthStore:
  """Short lived OAuth states, kept server side so the callback does not
  depend on the session cookie surviving the trip through Spotify."""

  def __init__(self, ttl_seconds: int = 600):
    self.ttl_seconds = ttl_seconds
    self.by_state: dict[str, PendingAuth] = {}

  def create(
    self, room_code: str, user_id: str, username: str = ''
  ) -> PendingAuth:
    self._prune()
    pending = PendingAuth(
      state=secrets.token_urlsafe(16),
      room_code=room_code,
      user_id=user_id,
      username=username,
      created_at=datetime.datetime.now(datetime.UTC),
    )
    self.by_state[pending.state] = pending
    return pending

  def pop(self, state: str) -> PendingAuth | None:
    self._prune()
    return self.by_state.pop(state, None)

  def _prune(self) -> None:
    cutoff = datetime.datetime.now(datetime.UTC) - datetime.timedelta(
      seconds=self.ttl_seconds
    )
    for state, pending in list(self.by_state.items()):
      if pending.created_at < cutoff:
        del self.by_state[state]

  def clear(self) -> None:
    self.by_state.clear()


class RoomManager:
  def __init__(self):
    self.room_by_id: dict[str, Room] = {}

  def generate_code(self, length: int = CODE_LENGTH) -> str:
    while True:
      code = ''.join(random.choices(CODE_ALPHABET, k=length))
      if code not in self.room_by_id:
        return code

  def create_room(self, host_id: str, username: str) -> Room:
    room_code = self.generate_code()
    room = Room(
      created_at=datetime.datetime.now(datetime.UTC),
      room_code=room_code,
      host_id=host_id,
    )
    room.add_user(host_id, username, is_host=True)
    self.room_by_id[room_code] = room
    return room

  def get_room(self, room_code: str) -> Room | None:
    return self.room_by_id.get(room_code.upper())

  def delete_room(self, room_code: str) -> bool:
    room_code = room_code.upper()
    if room_code in self.room_by_id:
      del self.room_by_id[room_code]
      return True
    return False

  def join_room(
    self, room_code: str, user_id: str, username: str
  ) -> Room | None:
    room = self.get_room(room_code)
    if room is None:
      return None
    room.add_user(user_id, username)
    return room

  def remove_user(self, room_code: str, user_id: str) -> bool:
    """Remove a user from the room. Returns True when they were a member."""
    room = self.get_room(room_code)
    if room is None:
      return False
    return room.remove_user(user_id)

  def leave_room(self, room_code: str, user_id: str) -> bool:
    """Remove the user from the room. Returns True if the room was deleted."""
    room = self.get_room(room_code)
    if room is None:
      return False
    if room.host_id == user_id:
      return self.delete_room(room.room_code)
    room.remove_user(user_id)
    return False

  def clear(self) -> None:
    self.room_by_id.clear()


room_manager = RoomManager()
pending_auth = PendingAuthStore()
