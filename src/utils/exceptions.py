from http import HTTPStatus

from werkzeug import exceptions


class MusicControllerHttpException(exceptions.HTTPException):
  """Base exception class for MusicController"""


class InvalidParameterException(MusicControllerHttpException):
  """Raised when some of the required endpoint params are missing.

  This could be URL params or params expected in the request body.
  """

  code = HTTPStatus.BAD_REQUEST
  description = 'Invalid params given.'


class InvalidOAuthStateException(InvalidParameterException):
  """Raised when the Spotify OAuth state is unknown, reused or expired."""

  description = (
    'Spotify authorization expired or was already used. '
    'Start the connection again from the room page.'
  )


class InvalidRoomException(MusicControllerHttpException):
  code = HTTPStatus.NOT_FOUND
  description = 'Invalid room code'


class UserNotFoundException(MusicControllerHttpException):
  """Raised when the user to remove is not a member of the room."""

  code = HTTPStatus.NOT_FOUND
  description = 'User is not in this room.'


class ForbiddenException(MusicControllerHttpException):
  """Raised when a guest tries to do something only the host can do."""

  code = HTTPStatus.FORBIDDEN
  description = 'Only the room host can do this.'


class NotInRoomException(MusicControllerHttpException):
  """Raised when the caller is not a member of the room."""

  code = HTTPStatus.FORBIDDEN
  description = 'Join the room before doing this.'


class SpotifyNotConnectedException(MusicControllerHttpException):
  code = HTTPStatus.CONFLICT
  description = 'The room host has not connected a Spotify account.'


class NothingPlayingException(MusicControllerHttpException):
  """Raised when a skip vote arrives while no song is playing."""

  code = HTTPStatus.CONFLICT
  description = 'Nothing is playing right now.'


class TrackNotQueuedException(MusicControllerHttpException):
  """Raised when the track to remove is not in the pending queue."""

  code = HTTPStatus.NOT_FOUND
  description = 'That song is not in the app queue anymore.'


class TrackCannotMoveException(MusicControllerHttpException):
  """Raised when the track is missing or already at the edge of the queue."""

  code = HTTPStatus.CONFLICT
  description = 'That song cannot be moved any further.'


class TrackAlreadyQueuedException(MusicControllerHttpException):
  """Raised when the track is already in the room's pending queue."""

  code = HTTPStatus.CONFLICT
  description = 'That song is already in the queue.'


class SpotifyNotConfiguredException(MusicControllerHttpException):
  code = HTTPStatus.SERVICE_UNAVAILABLE
  description = 'Spotify credentials are not configured on the server.'


class SpotifyApiException(MusicControllerHttpException):
  code = HTTPStatus.BAD_GATEWAY
  description = 'Spotify request failed.'
