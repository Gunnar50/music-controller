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


class Room(TrackedModel):
  """A room, stored with the room code as its datastore key id."""

  host_id = ndb.StringProperty(required=True)
  users = PydanticJsonProperty(data_model=RoomUser, repeated=True)
  spotify = PydanticJsonProperty(data_model=SpotifyTokens)
  skip_votes = PydanticJsonProperty(data_model=SkipVotes)

  @property
  def room_code(self) -> str:
    return self.key.id() or ''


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
