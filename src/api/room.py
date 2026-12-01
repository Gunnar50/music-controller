import uuid

import flask

from utils import api
from utils import exceptions
from utils import flask_helpers
from utils import spotify
from utils.room_manager import Room
from utils.room_manager import room_manager

ROUTES = flask.Blueprint('api_room', __name__, url_prefix='/api/room')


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


def get_room_parameters(room_code: str) -> api.RoomCodeRequest:
  """Validate the room code from the URL path."""
  params, _ = flask_helpers.get_parameters(
    api.RoomCodeRequest,
    extra_values={'room_code': room_code},
  )
  return params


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

  return api.RoomStateResponse(
    room_code=room.room_code,
    username=user.username if user else '',
    is_host=room.host_id == user_id,
    spotify_connected=room.spotify is not None,
    users=[
      api.RoomUserResponse(
        user_id=room_user.user_id,
        username=room_user.username,
        is_host=room_user.is_host,
      )
      for room_user in room.list_users()
    ],
    track=api.TrackResponse(**track.model_dump()) if track else None,
    error=error,
  )


@ROUTES.route('/', methods=('POST',))
@flask_helpers.json_handler
def create_room() -> tuple[api.RoomActionResponse, int]:
  params, _ = flask_helpers.get_parameters(api.CreateRoomRequest)
  user_id = get_or_create_user_id()
  room = room_manager.create_room(host_id=user_id, username=params.username)

  # Store room in user's flask session
  flask.session['active_room'] = room.room_code
  flask.session['username'] = params.username

  return api.RoomActionResponse(
    message='Room created',
    room_code=room.room_code,
    redirect_url=f'/room/{room.room_code}',
  ), 201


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
  params = get_room_parameters(room_code)
  room = room_manager.get_room(params.room_code)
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
  params = get_room_parameters(room_code)
  room = get_room_or_404(params.room_code)
  return api.RoomUsersResponse(
    users=[
      api.RoomUserResponse(
        user_id=user.user_id,
        username=user.username,
        is_host=user.is_host,
      )
      for user in room.list_users()
    ]
  )


@ROUTES.route('/<string:room_code>/state')
@flask_helpers.json_handler
def get_state(room_code: str) -> api.RoomStateResponse:
  params = get_room_parameters(room_code)
  room = get_room_or_404(params.room_code)
  user_id = get_or_create_user_id()
  return build_state(room, user_id)


@ROUTES.route('/<string:room_code>')
@flask_helpers.json_handler
def get_room(room_code: str) -> api.RoomStateResponse:
  params = get_room_parameters(room_code)
  room = get_room_or_404(params.room_code)
  user_id = get_or_create_user_id()
  return build_state(room, user_id)
