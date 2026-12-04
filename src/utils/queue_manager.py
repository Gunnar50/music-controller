"""Push the room's pending queue to Spotify, one track at a time.

Guests add tracks to the pending queue in the datastore. A single pending
track is handed to Spotify's queue while the current track is close to its
end, and it stays locked until Spotify starts playing it.
"""

import cachetools
from google.appengine.ext import ndb

from utils import spotify
from utils.models import PendingQueue
from utils.models import QueuedTrack
from utils.models import Room
from utils.models import Track

PUSH_THRESHOLD_MS = 10_000
QUEUE_CACHE_SECONDS = 3

_queue_cache: cachetools.TTLCache = cachetools.TTLCache(
  maxsize=256, ttl=QUEUE_CACHE_SECONDS
)


def get_cached_queue(room: Room, access_token: str) -> list[Track]:
  """Return the Spotify queue, cached for a few seconds per room."""
  key = room.room_code.upper()
  cached = _queue_cache.get(key)
  if cached is not None:
    return cached
  tracks = spotify.get_queue(access_token)
  _queue_cache[key] = tracks
  return tracks


def forget_queue(room_code: str) -> None:
  _queue_cache.pop(room_code.upper(), None)


def clear_queue_cache() -> None:
  _queue_cache.clear()


@ndb.transactional()
def _lock_next_track(room_code: str) -> QueuedTrack | None:
  room = Room.get_by_id(room_code.upper())
  if room is None:
    return None
  pending = room.get_pending_queue()
  if not pending.tracks or pending.locked_track_id:
    return None
  queued = room.pop_pending_track()
  if queued is None:
    return None
  room.lock_pending_track(queued)
  room.put()
  return queued


@ndb.transactional()
def _clear_lock(room_code: str) -> PendingQueue:
  room = Room.get_by_id(room_code.upper())
  if room is None:
    return PendingQueue()
  pending = room.get_pending_queue()
  if not pending.locked_track_id:
    return pending
  room.clear_pending_lock()
  room.put()
  return room.get_pending_queue()


@ndb.transactional()
def _restore_track(room_code: str, queued: QueuedTrack) -> None:
  room = Room.get_by_id(room_code.upper())
  if room is None:
    return
  room.restore_pending_track(queued)
  room.clear_pending_lock()
  room.put()


@ndb.transactional()
def remove_pending_track(room_code: str, track_id: str) -> bool:
  room = Room.get_by_id(room_code.upper())
  if room is None or not room.remove_pending_track(track_id):
    return False
  room.put()
  return True


@ndb.transactional()
def move_pending_track(room_code: str, track_id: str, offset: int) -> bool:
  room = Room.get_by_id(room_code.upper())
  if room is None or not room.move_pending_track(track_id, offset):
    return False
  room.put()
  return True


def sync_queue(room: Room, access_token: str, force: bool = False) -> None:
  """Push the next pending track to Spotify when the current one is ending.

  With force, push right away, as needed before a skip.
  """
  pending = room.get_pending_queue()
  if not pending.tracks and not pending.locked_track_id:
    return

  track = spotify.get_room_track(room)

  if pending.locked_track_id:
    if track is not None and track.track_id == pending.locked_track_id:
      pending = _clear_lock(room.room_code)
    elif _is_queued(room, access_token, pending.locked_track_id):
      return
    else:
      pending = _clear_lock(room.room_code)

  if not pending.tracks:
    return

  if (
    not force
    and track is not None
    and track.duration_ms - track.progress_ms > PUSH_THRESHOLD_MS
  ):
    return

  queued = _lock_next_track(room.room_code)
  if queued is None:
    return

  try:
    spotify.ensure_active_device(access_token)
    spotify.add_to_queue(access_token, queued.track.track_id)
  except spotify.SpotifyError:
    _restore_track(room.room_code, queued)
    raise

  forget_queue(room.room_code)


def _is_queued(room: Room, access_token: str, track_id: str) -> bool:
  return any(
    track.track_id == track_id for track in get_cached_queue(room, access_token)
  )
