"""ndb models for rooms, users, Spotify tokens and pending OAuth states.

These are storage definitions only. The in-memory room manager still owns
runtime behavior until it is migrated to ndb.
"""

import datetime

from google.appengine.ext import ndb
import pydantic


class PydanticJsonProperty(ndb.JsonProperty):
  """A JSON property which de/serializes to a pydantic model."""

  @ndb.utils.positional(2)
  def __init__(
    self,
    name=None,
    compressed=None,
    indexed=None,
    repeated=None,
    required=None,
    default=None,
    choices=None,
    validator=None,
    verbose_name=None,
    write_empty_list=None,
    data_model: type[pydantic.BaseModel] | None = None,
  ):
    if not data_model:
      raise ValueError('You must provide a data_model to PydanticJsonProperty!')
    super().__init__(
      name=name,
      compressed=compressed,
      indexed=indexed,
      repeated=repeated,
      required=required,
      default=default,
      choices=choices,
      validator=validator,
      verbose_name=verbose_name,
      write_empty_list=write_empty_list,
    )
    self._data_model = data_model

  def _validate(self, value: pydantic.BaseModel) -> None:
    if not isinstance(value, self._data_model):
      raise TypeError(
        'PydanticJsonProperty value must be of type '
        f'{self._data_model} (got {value})!'
      )

  # Note, these don't actually need to convert to/from *base* types (because ndb
  # takes care of calling all _(to|from)_base_type methods in the inheritance
  # tree), just to whatever type the super expects (so don't call super).

  def _to_base_type(self, data: pydantic.BaseModel) -> dict:
    return data.model_dump(mode='json')

  def _from_base_type(self, data: dict) -> pydantic.BaseModel:
    return self._data_model(**data)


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


class SkipVotes(pydantic.BaseModel):
  """Track id mapped to the user ids that voted to skip that track."""

  votes: dict[str, list[str]] = pydantic.Field(default_factory=dict)


class TrackedModel(ndb.Model):
  created_at = ndb.DateTimeProperty(auto_now_add=True)
  modified_at = ndb.DateTimeProperty(auto_now=True)


class Track(pydantic.BaseModel):
  track_id: str
  name: str
  artists: str
  album: str
  album_image_url: str | None = None
  duration_ms: int = 0
  progress_ms: int = 0
  is_playing: bool = False


class QueuedTrack(pydantic.BaseModel):
  track: Track
  added_by: str
  added_at: datetime.datetime


class PendingQueue(pydantic.BaseModel):
  """Tracks added by guests that still have to be pushed to Spotify."""

  tracks: list[QueuedTrack] = pydantic.Field(default_factory=list)
  locked_track_id: str = ''
  locked_added_by: str = ''


PLAYBACK_CACHE_SECONDS = 2

# Playback changes every couple of seconds, so it is cached in process memory
# instead of being written to the datastore on every poll.
_playback_cache: dict[str, tuple[Track | None, datetime.datetime]] = {}


def forget_playback(room_code: str) -> None:
  _playback_cache.pop(room_code.upper(), None)


def clear_playback_cache() -> None:
  _playback_cache.clear()


class Room(TrackedModel):
  """A room, stored with the room code as its datastore key id."""

  host_id = ndb.StringProperty(required=True)
  users = PydanticJsonProperty(data_model=RoomUser, repeated=True)
  spotify = PydanticJsonProperty(data_model=SpotifyTokens)
  skip_votes = PydanticJsonProperty(data_model=SkipVotes)
  pending_queue = PydanticJsonProperty(data_model=PendingQueue)

  @property
  def room_code(self) -> str:
    return self.key.id() or ''

  def add_user(
    self, user_id: str, username: str, is_host: bool = False
  ) -> RoomUser:
    user = RoomUser(
      user_id=user_id,
      username=username,
      joined_at=datetime.datetime.now(datetime.UTC),
      is_host=is_host,
    )
    self.users = [
      existing for existing in (self.users or []) if existing.user_id != user_id
    ] + [user]
    return user

  def remove_user(self, user_id: str) -> bool:
    users = self.users or []
    remaining = [user for user in users if user.user_id != user_id]
    if len(remaining) == len(users):
      return False
    self.users = remaining
    if self.skip_votes is not None:
      for voters in self.skip_votes.votes.values():
        if user_id in voters:
          voters.remove(user_id)
    return True

  def get_user(self, user_id: str | None) -> RoomUser | None:
    if user_id is None:
      return None
    for user in self.users or []:
      if user.user_id == user_id:
        return user
    return None

  def list_users(self) -> list[RoomUser]:
    return sorted(self.users or [], key=lambda user: user.joined_at)

  def set_spotify_tokens(self, tokens: SpotifyTokens) -> None:
    self.spotify = tokens

  def set_playback(self, track: Track | None) -> None:
    previous = _playback_cache.get(self.room_code)
    previous_id = previous[0].track_id if previous and previous[0] else None
    current_id = track.track_id if track else None
    if (
      current_id != previous_id
      and self.skip_votes is not None
      and any(self.skip_votes.votes.values())
    ):
      # Votes belong to a single song, so a new song starts from zero
      self.skip_votes = SkipVotes()
      self.put()
    _playback_cache[self.room_code] = (
      track,
      datetime.datetime.now(datetime.UTC),
    )

  def get_cached_playback(self) -> Track | None:
    entry = _playback_cache.get(self.room_code)
    if entry is None:
      return None
    track, updated_at = entry
    age = datetime.datetime.now(datetime.UTC) - updated_at
    if age.total_seconds() > PLAYBACK_CACHE_SECONDS:
      return None
    return track

  def add_skip_vote(self, track_id: str, user_id: str) -> bool:
    """Record a vote. Returns False when the user had already voted."""
    votes = self.skip_votes or SkipVotes()
    voters = votes.votes.setdefault(track_id, [])
    if user_id in voters:
      return False
    voters.append(user_id)
    self.skip_votes = votes
    return True

  def has_skip_vote(self, track_id: str, user_id: str) -> bool:
    if self.skip_votes is None:
      return False
    return user_id in self.skip_votes.votes.get(track_id, [])

  def skip_vote_count(self, track_id: str) -> int:
    if self.skip_votes is None:
      return 0
    return len(self.skip_votes.votes.get(track_id, []))

  def required_skip_votes(self) -> int:
    """Votes needed to skip: more than half of the people in the room."""
    return len(self.users or []) // 2 + 1

  def get_pending_queue(self) -> PendingQueue:
    return self.pending_queue or PendingQueue()

  def add_pending_track(self, track: Track, user_id: str) -> bool:
    """Append a track to the pending queue. False when it is already there."""
    pending = self.get_pending_queue()
    if track.track_id == pending.locked_track_id:
      return False
    if any(
      queued.track.track_id == track.track_id for queued in pending.tracks
    ):
      return False
    pending.tracks.append(
      QueuedTrack(
        track=track,
        added_by=user_id,
        added_at=datetime.datetime.now(datetime.UTC),
      )
    )
    self.pending_queue = pending
    return True

  def pop_pending_track(self) -> QueuedTrack | None:
    pending = self.get_pending_queue()
    if not pending.tracks:
      return None
    queued = pending.tracks.pop(0)
    self.pending_queue = pending
    return queued

  def restore_pending_track(self, queued: QueuedTrack) -> None:
    pending = self.get_pending_queue()
    pending.tracks.insert(0, queued)
    self.pending_queue = pending

  def remove_pending_track(self, track_id: str) -> bool:
    pending = self.get_pending_queue()
    remaining = [
      queued for queued in pending.tracks if queued.track.track_id != track_id
    ]
    if len(remaining) == len(pending.tracks):
      return False
    pending.tracks = remaining
    self.pending_queue = pending
    return True

  def move_pending_track(self, track_id: str, offset: int) -> bool:
    pending = self.get_pending_queue()
    tracks = pending.tracks
    index = next(
      (
        i
        for i, queued in enumerate(tracks)
        if queued.track.track_id == track_id
      ),
      None,
    )
    if index is None:
      return False
    target = index + offset
    if not 0 <= target < len(tracks):
      return False
    tracks.insert(target, tracks.pop(index))
    self.pending_queue = pending
    return True

  def lock_pending_track(self, queued: QueuedTrack) -> None:
    pending = self.get_pending_queue()
    pending.locked_track_id = queued.track.track_id
    pending.locked_added_by = queued.added_by
    self.pending_queue = pending

  def clear_pending_lock(self) -> None:
    pending = self.get_pending_queue()
    pending.locked_track_id = ''
    pending.locked_added_by = ''
    self.pending_queue = pending


class PendingAuth(TrackedModel):
  """An OAuth round trip that is waiting for Spotify to call back.

  A pending auth either belongs to an existing room, or carries the username
  for a room that must be created once Spotify authorizes the host.
  """

  room_code = ndb.StringProperty(default='')
  user_id = ndb.StringProperty(required=True)
  username = ndb.StringProperty(default='')

  @property
  def state(self) -> str:
    return self.key.id() or ''
