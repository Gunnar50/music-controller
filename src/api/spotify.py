import datetime

import flask

from utils import api
from utils import exceptions
from utils import flask_helpers
from utils import spotify
from utils.room_manager import pending_auth
from utils.room_manager import PendingAuth
from utils.room_manager import Room
from utils.room_manager import room_manager
from utils.room_manager import SpotifyTokens

ROUTES = flask.Blueprint('spotify', __name__, url_prefix='/api/spotify')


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


def require_spotify(room: Room) -> str:
  if not spotify.is_configured():
    raise exceptions.SpotifyNotConfiguredException
  if room.spotify is None:
    raise exceptions.SpotifyNotConnectedException
  try:
    return spotify.get_valid_access_token(room)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error


@ROUTES.route('/auth')
def spotify_auth():
  params, _ = flask_helpers.get_parameters(api.RoomCodeRequest)
  room = get_room_or_404(params.room_code)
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
  code = params.code
  denied = params.error

  pending = pending_auth.pop(state) if state else None
  if pending is None:
    # Fall back to the session values in case the state store was restarted
    session_state = flask.session.pop('spotify_state', '')
    session_room = flask.session.pop('spotify_room', '')
    if not state or state != session_state or not session_room:
      raise exceptions.InvalidOAuthStateException
    pending = PendingAuth(
      state=state,
      room_code=session_room,
      user_id=str(flask.session.get('user_id') or ''),
      created_at=datetime.datetime.now(datetime.UTC),
    )

  room = get_room_or_404(pending.room_code)

  if denied or not code:
    raise exceptions.SpotifyApiException(
      description='Spotify authorization was denied.'
    )

  try:
    payload = spotify.exchange_code(code)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  room.set_spotify_tokens(SpotifyTokens(**spotify.build_tokens(payload)))
  room.set_playback(None)

  # Restore the session when the cookie did not survive the Spotify round trip
  if not flask.session.get('user_id'):
    flask.session['user_id'] = pending.user_id
  flask.session['active_room'] = room.room_code
  if (user := room.get_user(pending.user_id)) is not None:
    flask.session['username'] = user.username

  return flask.redirect(f'/room/{room.room_code}')


@ROUTES.route('/')
@flask_helpers.json_handler
def get_current_song() -> api.CurrentSongResponse:
  params, _ = flask_helpers.get_parameters(api.RoomCodeRequest)
  room = get_room_or_404(params.room_code)
  require_spotify(room)

  try:
    track = spotify.get_room_track(room, force=True)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  if track is None:
    return api.CurrentSongResponse(track=None)

  return api.CurrentSongResponse(track=api.TrackResponse(**track.model_dump()))


@ROUTES.route('/play', methods=('POST',))
@flask_helpers.json_handler
def play_song() -> api.PlaybackResponse:
  params, _ = flask_helpers.get_parameters(api.RoomCodeRequest)
  room = get_room_or_404(params.room_code)
  require_host(room)
  access_token = require_spotify(room)

  try:
    spotify.play(access_token)
    spotify.get_room_track(room, force=True)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  return api.PlaybackResponse(message='Playing', is_playing=True)


@ROUTES.route('/pause', methods=('POST',))
@flask_helpers.json_handler
def pause_song() -> api.PlaybackResponse:
  params, _ = flask_helpers.get_parameters(api.RoomCodeRequest)
  room = get_room_or_404(params.room_code)
  require_host(room)
  access_token = require_spotify(room)

  try:
    spotify.pause(access_token)
    spotify.get_room_track(room, force=True)
  except spotify.SpotifyError as error:
    raise exceptions.SpotifyApiException(description=str(error)) from error

  return api.PlaybackResponse(message='Paused', is_playing=False)
