import logging

import flask
import werkzeug

from utils import api
from utils import exceptions
from utils import flask_helpers
from utils import queue_manager
from utils import spotify
from utils.models import PendingAuth
from utils.models import Room
from utils.models import SpotifyTokens
from utils.models import Track
from utils.room_manager import pending_auth
from utils.room_manager import room_manager

ROUTES = flask.Blueprint('spotify', __name__, url_prefix='/api/spotify')
LOGGER = logging.getLogger(__name__)


def get_room_or_404(room_code: str) -> Room:
  room = room_manager.get_room(room_code)
  if room is None:
    raise exceptions.InvalidRoomException
  return room


def require_host(room: Room) -> str:
  """Return the host user id, or raise when the caller is not the host."""
  user_id = flask.session.get('user_id')
  if user_id is None or room.host_id != user_id:
    raise exceptions.ForbiddenException
  return user_id


def require_member(room: Room) -> str:
  """Return the caller user id, or raise when they have not joined."""
  user_id = flask.session.get('user_id')
  if user_id is None or room.get_user(user_id) is None:
    raise exceptions.NotInRoomException
  return user_id


def require_spotify(room: Room) -> str:
  if not spotify.is_configured():
    raise exceptions.SpotifyNotConfiguredException
  if room.spotify is None:
    raise exceptions.SpotifyNotConnectedException
  try:
    return spotify.get_valid_access_token(room)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error


@ROUTES.route('/auth/<string:room_code>')
def spotify_auth(room_code: str) -> werkzeug.Response:
  room = get_room_or_404(room_code)
  user_id = require_host(room)

  if not spotify.is_configured():
    raise exceptions.SpotifyNotConfiguredException

  pending = pending_auth.create(room.room_code, user_id)
  flask.session['spotify_state'] = pending.state
  flask.session['spotify_room'] = room.room_code

  return flask.redirect(spotify.get_authorize_url(pending.state))


@ROUTES.route('/callback')
def spotify_callback():
  params, _ = flask_helpers.get_parameters(api.SpotifyCallbackRequest)
  state = params.state

  pending = pending_auth.pop(state) if state else None
  if pending is None:
    # Fall back to the session values in case the state store was restarted
    session_state = flask.session.pop('spotify_state', '')
    session_room = flask.session.pop('spotify_room', '')
    if not state or state != session_state or not session_room:
      raise exceptions.InvalidOAuthStateException
    pending = PendingAuth(
      id=state,
      room_code=session_room,
      user_id=str(flask.session.get('user_id') or ''),
    )

  room = get_room_or_404(pending.room_code) if pending.room_code else None

  if params.error or not params.code:
    raise exceptions.SpotifyApiException(
      description='Spotify authorization was denied.'
    )

  try:
    payload = spotify.exchange_code(params.code)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  if room is None:
    if not pending.username:
      raise exceptions.InvalidOAuthStateException
    room = room_manager.create_room(
      host_id=pending.user_id, username=pending.username
    )

  room.set_playback(None)
  room.set_spotify_tokens(SpotifyTokens(**spotify.build_tokens(payload)))
  room.put()

  # Activate a device right away so playback and queue calls work before the
  # host touches the Spotify app. A missing device is not fatal here.
  try:
    spotify.ensure_active_device(str(payload['access_token']))
  except spotify.SpotifyError as error:
    LOGGER.warning('Could not activate a Spotify device: %s', error)

  # Restore the session when the cookie did not survive the Spotify round trip
  if not flask.session.get('user_id'):
    flask.session['user_id'] = pending.user_id
  flask.session['active_room'] = room.room_code
  if (user := room.get_user(pending.user_id)) is not None:
    flask.session['username'] = user.username

  return flask.redirect(f'/room/{room.room_code}')


@ROUTES.route('/<string:room_code>')
@flask_helpers.json_handler
def get_current_song(room_code: str) -> api.CurrentSongResponse:
  room = get_room_or_404(room_code)
  require_spotify(room)

  try:
    track = spotify.get_room_track(room, force=True)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  if track is None:
    return api.CurrentSongResponse(track=None)

  return api.CurrentSongResponse(track=api.TrackResponse(**track.model_dump()))


@ROUTES.route('/<string:room_code>/play', methods=('POST',))
@flask_helpers.json_handler
def play_song(room_code: str) -> api.PlaybackResponse:
  room = get_room_or_404(room_code)
  require_host(room)
  access_token = require_spotify(room)

  try:
    spotify.ensure_active_device(access_token)
    spotify.play(access_token)
    spotify.get_room_track(room, force=True)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  return api.PlaybackResponse(message='Playing', is_playing=True)


@ROUTES.route('/<string:room_code>/pause', methods=('POST',))
@flask_helpers.json_handler
def pause_song(room_code: str) -> api.PlaybackResponse:
  room = get_room_or_404(room_code)
  require_host(room)
  access_token = require_spotify(room)

  try:
    spotify.ensure_active_device(access_token)
    spotify.pause(access_token)
    track = spotify.get_room_track(room, force=True)
    if track is not None and track.is_playing:
      track.is_playing = False
      room.set_playback(track)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  return api.PlaybackResponse(message='Paused', is_playing=False)


@ROUTES.route('/<string:room_code>/skip', methods=('POST',))
@flask_helpers.json_handler
def skip_song(room_code: str) -> api.PlaybackResponse:
  room = get_room_or_404(room_code)
  require_host(room)
  access_token = require_spotify(room)

  try:
    spotify.ensure_active_device(access_token)
    queue_manager.sync_queue(room, access_token, force=True)
    spotify.skip(access_token)
    track = spotify.get_room_track(room, force=True)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  return api.PlaybackResponse(
    message='Skipped', is_playing=bool(track and track.is_playing)
  )


@ROUTES.route('/<string:room_code>/vote', methods=('POST',))
@flask_helpers.json_handler
def vote_skip(room_code: str) -> api.VoteSkipResponse:
  room = get_room_or_404(room_code)
  user_id = require_member(room)
  access_token = require_spotify(room)

  try:
    track = spotify.get_room_track(room, force=True)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  if track is None:
    raise exceptions.NothingPlayingException

  room.add_skip_vote(track.track_id, user_id)
  room.put()
  votes = room.skip_vote_count(track.track_id)
  required = room.required_skip_votes()

  if votes < required:
    return api.VoteSkipResponse(
      message='Vote counted',
      votes=votes,
      required=required,
      skipped=False,
      is_playing=track.is_playing,
    )

  try:
    queue_manager.sync_queue(room, access_token, force=True)
    spotify.skip(access_token)
    next_track = spotify.get_room_track(room, force=True)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  return api.VoteSkipResponse(
    message='Skipped',
    votes=votes,
    required=required,
    skipped=True,
    is_playing=bool(next_track and next_track.is_playing),
  )


@ROUTES.route('/<string:room_code>/search')
@flask_helpers.json_handler
def search_tracks(room_code: str) -> api.SearchTracksResponse:
  params, _ = flask_helpers.get_parameters(
    api.SearchTracksRequest, extra_values={'room_code': room_code}
  )
  room = get_room_or_404(params.room_code)
  require_member(room)
  access_token = require_spotify(room)

  try:
    tracks = spotify.search_tracks(access_token, params.query)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  return api.SearchTracksResponse(
    tracks=[api.TrackResponse(**track.model_dump()) for track in tracks]
  )


def build_queue_item(
  room: Room,
  track: Track,
  source: str = 'spotify',
  added_by: str = '',
  locked: bool = False,
) -> api.QueueItemResponse:
  user = room.get_user(added_by or None)
  return api.QueueItemResponse(
    **track.model_dump(),
    source=source,
    added_by=user.username if user else None,
    locked=locked,
  )


def build_queue_items(
  room: Room, tracks: list[Track]
) -> list[api.QueueItemResponse]:
  """Merge the pending queue into the Spotify queue around the locked track."""
  pending = room.get_pending_queue()
  locked_id = pending.locked_track_id
  split = 0
  if locked_id:
    for index, track in enumerate(tracks):
      if track.track_id == locked_id:
        split = index + 1
        break

  items = []
  for track in tracks[:split]:
    locked = bool(locked_id) and track.track_id == locked_id
    items.append(
      build_queue_item(
        room,
        track,
        added_by=pending.locked_added_by if locked else '',
        locked=locked,
      )
    )
  items.extend(
    build_queue_item(
      room, queued.track, source='pending', added_by=queued.added_by
    )
    for queued in pending.tracks
  )
  items.extend(build_queue_item(room, track) for track in tracks[split:])
  return items


@ROUTES.route('/<string:room_code>/queue')
@flask_helpers.json_handler
def get_queue(room_code: str) -> api.QueueResponse:
  room = get_room_or_404(room_code)
  require_member(room)
  access_token = require_spotify(room)

  try:
    queue_manager.sync_queue(room, access_token)
  except spotify.SpotifyError as error:
    LOGGER.warning('Could not sync the pending queue: %s', error)

  try:
    tracks = queue_manager.get_cached_queue(room, access_token)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  return api.QueueResponse(queue=build_queue_items(room, tracks))


@ROUTES.route('/<string:room_code>/queue', methods=('POST',))
@flask_helpers.json_handler
def add_to_queue(room_code: str) -> api.AddToQueueResponse:
  params, _ = flask_helpers.get_parameters(
    api.QueueTrackRequest, extra_values={'room_code': room_code}
  )
  room = get_room_or_404(params.room_code)
  user_id = require_member(room)
  access_token = require_spotify(room)

  try:
    track = spotify.get_track(access_token, params.track_id)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  if track is None:
    raise exceptions.SpotifyApiException(
      description='Could not find that track on Spotify.'
    )

  if not room.add_pending_track(track, user_id):
    raise exceptions.TrackAlreadyQueuedException

  room.put()

  try:
    queue_manager.sync_queue(room, access_token)
  except spotify.SpotifyError as error:
    LOGGER.warning('Could not push the pending track to Spotify: %s', error)

  return api.AddToQueueResponse(
    message='Added to queue', track=api.TrackResponse(**track.model_dump())
  )


@ROUTES.route(
  '/<string:room_code>/queue/<string:track_id>',
  methods=('DELETE',),
)
@flask_helpers.json_handler
def remove_from_queue(
  room_code: str,
  track_id: str,
) -> api.RemoveFromQueueResponse:
  room = get_room_or_404(room_code)
  require_host(room)

  if not queue_manager.remove_pending_track(room.room_code, track_id):
    raise exceptions.TrackNotQueuedException

  return api.RemoveFromQueueResponse(message='Removed from queue')


@ROUTES.route(
  '/<string:room_code>/queue/<string:track_id>/move',
  methods=('POST',),
)
@flask_helpers.json_handler
def move_in_queue(room_code: str, track_id: str) -> api.MoveQueueTrackResponse:
  params, _ = flask_helpers.get_parameters(api.MoveQueueTrackRequest)
  room = get_room_or_404(room_code)
  require_host(room)

  offset = -1 if params.direction == api.MoveDirection.UP else 1
  if not queue_manager.move_pending_track(room.room_code, track_id, offset):
    raise exceptions.TrackCannotMoveException

  return api.MoveQueueTrackResponse(message='Moved in queue')
