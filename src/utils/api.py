import enum

import pydantic


class CreateRoomRequest(pydantic.BaseModel):
  username: str = pydantic.Field(min_length=1, max_length=32)


class JoinRoomRequest(pydantic.BaseModel):
  room_code: str = pydantic.Field(min_length=1, max_length=16)
  username: str = pydantic.Field(min_length=1, max_length=32)


class SpotifyCallbackRequest(pydantic.BaseModel):
  state: str = pydantic.Field(min_length=1)
  code: str = ''
  error: str = ''


class SearchTracksRequest(pydantic.BaseModel):
  room_code: str = pydantic.Field(min_length=1, max_length=16)
  query: str = pydantic.Field(min_length=1, max_length=100)


class QueueTrackRequest(pydantic.BaseModel):
  room_code: str = pydantic.Field(min_length=1, max_length=16)
  track_id: str = pydantic.Field(min_length=1, max_length=64)


class RoomUserResponse(pydantic.BaseModel):
  user_id: str
  username: str
  is_host: bool


class TrackResponse(pydantic.BaseModel):
  track_id: str
  name: str
  artists: str
  album: str
  album_image_url: str | None = None
  duration_ms: int = 0
  progress_ms: int = 0
  is_playing: bool = False


class RoomStateResponse(pydantic.BaseModel):
  room_code: str
  username: str
  is_host: bool
  users: list[RoomUserResponse]
  track: TrackResponse | None = None
  error: str | None = None
  skip_votes: int = 0
  skip_votes_required: int = 0
  has_voted_skip: bool = False


class RoomActionResponse(pydantic.BaseModel):
  message: str
  room_code: str
  redirect_url: str


class LeaveRoomResponse(pydantic.BaseModel):
  message: str
  redirect_url: str


class RoomUsersResponse(pydantic.BaseModel):
  users: list[RoomUserResponse]


class CurrentSongResponse(pydantic.BaseModel):
  track: TrackResponse | None = None


class PlaybackResponse(pydantic.BaseModel):
  message: str
  is_playing: bool


class SearchTracksResponse(pydantic.BaseModel):
  tracks: list[TrackResponse]


class QueueItemResponse(TrackResponse):
  source: str
  added_by: str | None = None
  locked: bool = False


class QueueResponse(pydantic.BaseModel):
  queue: list[QueueItemResponse]


class MoveDirection(enum.StrEnum):
  UP = 'up'
  DOWN = 'down'


class MoveQueueTrackRequest(pydantic.BaseModel):
  direction: MoveDirection


class MoveQueueTrackResponse(pydantic.BaseModel):
  message: str


class RemoveFromQueueResponse(pydantic.BaseModel):
  message: str


class AddToQueueResponse(pydantic.BaseModel):
  message: str
  track: TrackResponse


class VoteSkipResponse(pydantic.BaseModel):
  message: str
  votes: int
  required: int
  skipped: bool
  is_playing: bool
