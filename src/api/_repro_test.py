import pytest

from utils import spotify
from utils.fixtures import connect_spotify
from utils.fixtures import host  # noqa: F401
from utils.fixtures import join_guest
from utils.fixtures import make_track


def test_same_track_can_be_queued_twice(
  client_factory,
  host,  # noqa: F811
  monkeypatch: pytest.MonkeyPatch,
) -> None:
  _, room_code = host
  connect_spotify(room_code)
  guest = join_guest(client_factory, room_code)
  added = []
  monkeypatch.setattr(
    spotify, 'add_to_queue', lambda _token, track_id: added.append(track_id)
  )
  monkeypatch.setattr(
    spotify, 'get_track', lambda _token, track_id: make_track(track_id)
  )

  first = guest.post(
    f'/api/spotify/{room_code}/queue', json={'track_id': 'track-1'}
  )
  second = guest.post(
    f'/api/spotify/{room_code}/queue', json={'track_id': 'track-1'}
  )

  assert first.status_code == 200
  assert second.status_code == 200
  assert added == ['track-1', 'track-1']
