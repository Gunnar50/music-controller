import datetime

import pydantic
import pytest

from utils import models


def test_room_code_comes_from_key_id():
  room = models.Room(key=models.ndb.Key(models.Room, 'ABCDE'), host_id='host-1')

  assert room.room_code == 'ABCDE'


def test_pending_auth_state_comes_from_key_id():
  pending = models.PendingAuth(
    key=models.ndb.Key(models.PendingAuth, 'state-1'), user_id='host-1'
  )

  assert pending.state == 'state-1'


def test_users_property_round_trips_room_user():
  prop = models.Room._properties['users']
  user = models.RoomUser(
    user_id='host-1',
    username='gustavo',
    joined_at=datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC),
    is_host=True,
  )

  base = prop._to_base_type(user)

  assert base == {
    'user_id': 'host-1',
    'username': 'gustavo',
    'joined_at': '2026-01-02T03:04:05Z',
    'is_host': True,
  }
  assert prop._from_base_type(base) == user


def test_spotify_property_round_trips_tokens():
  prop = models.Room._properties['spotify']
  tokens = models.SpotifyTokens(
    access_token='access',
    refresh_token='refresh',
    expires_at=datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC),
    scope='scope',
  )

  base = prop._to_base_type(tokens)

  assert base['access_token'] == 'access'
  assert prop._from_base_type(base) == tokens


def test_skip_votes_property_round_trips_votes():
  prop = models.Room._properties['skip_votes']
  votes = models.SkipVotes(votes={'track-1': ['host-1', 'guest-1']})

  base = prop._to_base_type(votes)

  assert base == {'votes': {'track-1': ['host-1', 'guest-1']}}
  assert prop._from_base_type(base) == votes


def test_property_rejects_other_models():
  prop = models.Room._properties['spotify']
  votes = models.SkipVotes()

  with pytest.raises(TypeError, match='PydanticJsonProperty value'):
    prop._validate(votes)


def test_property_requires_data_model():
  with pytest.raises(ValueError, match='data_model'):
    models.PydanticJsonProperty()


def test_room_round_trips_through_datastore():
  room = models.Room(id='ABCDE', host_id='host-1')
  room.users = [
    models.RoomUser(
      user_id='host-1',
      username='gustavo',
      joined_at=datetime.datetime(2026, 1, 2, tzinfo=datetime.UTC),
      is_host=True,
    )
  ]
  room.spotify = models.SpotifyTokens(
    access_token='access',
    refresh_token='refresh',
    expires_at=datetime.datetime(2026, 1, 2, tzinfo=datetime.UTC),
    scope='scope',
  )
  room.skip_votes = models.SkipVotes(votes={'track-1': ['host-1']})
  room.put()

  stored = models.Room.get_by_id('ABCDE')

  assert stored is not None
  assert stored.room_code == 'ABCDE'
  assert stored.host_id == 'host-1'
  assert stored.users == room.users
  assert stored.spotify == room.spotify
  assert stored.skip_votes == room.skip_votes
  assert stored.created_at is not None


def test_room_user_is_pydantic():
  assert issubclass(models.RoomUser, pydantic.BaseModel)
  assert issubclass(models.SpotifyTokens, pydantic.BaseModel)
