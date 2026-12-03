import logging
import uuid

import flask

from utils import api
from utils import exceptions
from utils import flask_helpers
from utils import queue_manager
from utils import spotify
from utils.models import Room
from utils.room_manager import pending_auth
from utils.room_manager import room_manager

ROUTES = flask.Blueprint('api_room', __name__, url_prefix='/api/room')
LOGGER = logging.getLogger(__name__)


def get_or_create_user_id() -> str:
  if 'user_id' not in flask.session:
    flask.session['user_id'] = str(uuid.uuid4())
  return flask.session['user_id']


def get_room_or_404(room_code: str) -> Room:
  room = room_manager.get_room(room_code)
  if room is None:
    # If user has an invalid room code in session, clear it
    flask.session.pop('active_room', None)
    raise exceptions.InvalidRoomException
  return room


def build_users(room: Room) -> list[api.RoomUserResponse]:
  return [
    api.RoomUserResponse(
      user_id=room_user.user_id,
      username=room_user.username,
      is_host=room_user.is_host,
    )
    for room_user in room.list_users()
  ]


def build_state(room: Room, user_id: str) -> api.RoomStateResponse:
  """Build the room state that every client polls for realtime updates."""
  user = room.get_user(user_id)
  track = None
  error = None

  if room.spotify is not None:
    try:
      track = spotify.get_room_track(room)
    except spotify.SpotifyError as spotify_error:
      error = str(spotify_error)

    pending = room.get_pending_queue()
    if pending.tracks or pending.locked_track_id:
      try:
        queue_manager.sync_queue(room, spotify.get_valid_access_token(room))
      except spotify.SpotifyError as spotify_error:
        LOGGER.warning('Could not sync the pending queue: %s', spotify_error)

  return api.RoomStateResponse(
    room_code=room.room_code,
    username=user.username if user else '',
    is_host=room.host_id == user_id,
    users=build_users(room),
    track=api.TrackResponse(**track.model_dump()) if track else None,
    error=error,
    skip_votes=room.skip_vote_count(track.track_id) if track else 0,
    skip_votes_required=room.required_skip_votes(),
    has_voted_skip=bool(track and room.has_skip_vote(track.track_id, user_id)),
  )


@ROUTES.route('', methods=('POST',))
@flask_helpers.json_handler
def create_room() -> api.RoomActionResponse:
  params, _ = flask_helpers.get_parameters(api.CreateRoomRequest)
  user_id = get_or_create_user_id()

  if not spotify.is_configured():
    raise exceptions.SpotifyNotConfiguredException

  # The room is only created once Spotify authorizes the host, so a failed or
  # abandoned authorization leaves no room behind.
  pending = pending_auth.create('', user_id, params.username)
  flask.session['spotify_state'] = pending.state

  return api.RoomActionResponse(
    message='Connect Spotify to finish creating the room',
    room_code='',
    redirect_url=spotify.get_authorize_url(pending.state),
  )


@ROUTES.route('/<string:room_code>', methods=('POST',))
@flask_helpers.json_handler
def join_room(room_code: str) -> api.RoomActionResponse:
  params, _ = flask_helpers.get_parameters(
    api.JoinRoomRequest, extra_values={'room_code': room_code}
  )
  room = get_room_or_404(params.room_code)
  user_id = get_or_create_user_id()

  room_manager.join_room(room.room_code, user_id, params.username)
  flask.session['active_room'] = room.room_code
  flask.session['username'] = params.username

  return api.RoomActionResponse(
    message='Joined room',
    room_code=room.room_code,
    redirect_url=f'/room/{room.room_code}',
  )


@ROUTES.route('/<string:room_code>/leave', methods=('POST',))
@flask_helpers.json_handler
def leave_room(room_code: str) -> api.LeaveRoomResponse:
  room = room_manager.get_room(room_code)
  user_id = flask.session.get('user_id')

  if room is not None and user_id is not None:
    # If the host leaves, the room is deleted
    room_manager.leave_room(room.room_code, user_id)

  # Clear active room from session
  flask.session.pop('active_room', None)

  return api.LeaveRoomResponse(
    message='Left room successfully', redirect_url='/'
  )


@ROUTES.route('/<string:room_code>/users')
@flask_helpers.json_handler
def get_users(room_code: str) -> api.RoomUsersResponse:
  room = get_room_or_404(room_code)
  return api.RoomUsersResponse(users=build_users(room))


@ROUTES.route(
  '/<string:room_code>/users/<string:user_id>/remove', methods=('POST',)
)
@flask_helpers.json_handler
def remove_user(room_code: str, user_id: str) -> api.RoomUsersResponse:
  room = get_room_or_404(room_code)
  host_id = flask.session.get('user_id')
  if host_id is None or room.host_id != host_id:
    raise exceptions.ForbiddenException
  if user_id == room.host_id:
    raise exceptions.InvalidParameterException

  if not room_manager.remove_user(room.room_code, user_id):
    raise exceptions.UserNotFoundException

  return api.RoomUsersResponse(users=build_users(room))


@ROUTES.route('/<string:room_code>/state')
@flask_helpers.json_handler
def get_state(room_code: str) -> api.RoomStateResponse:
  room = get_room_or_404(room_code)
  user_id = flask.session.get('user_id')
  if user_id is None or room.get_user(user_id) is None:
    raise exceptions.NotInRoomException
  return build_state(room, user_id)


@ROUTES.route('/<string:room_code>')
@flask_helpers.json_handler
def get_room(room_code: str) -> api.RoomStateResponse:
  room = get_room_or_404(room_code)
  user_id = get_or_create_user_id()
  return build_state(room, user_id)
