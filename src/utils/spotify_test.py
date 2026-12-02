import pytest

from utils import spotify


def test_ensure_active_device_keeps_active_device(monkeypatch):
  transferred = []
  monkeypatch.setattr(
    spotify,
    'get_devices',
    lambda _token: [{'id': 'phone', 'is_active': True}],
  )
  monkeypatch.setattr(
    spotify,
    'transfer_playback',
    lambda _token, device_id: transferred.append(device_id),
  )

  spotify.ensure_active_device('access')

  assert transferred == []


def test_ensure_active_device_transfers_to_first_usable_device(monkeypatch):
  transferred = []
  monkeypatch.setattr(
    spotify,
    'get_devices',
    lambda _token: [
      {'id': 'restricted', 'is_active': False, 'is_restricted': True},
      {'id': 'laptop', 'is_active': False, 'is_restricted': False},
    ],
  )
  monkeypatch.setattr(
    spotify,
    'transfer_playback',
    lambda _token, device_id: transferred.append(device_id),
  )

  spotify.ensure_active_device('access')

  assert transferred == ['laptop']


def test_ensure_active_device_without_devices(monkeypatch):
  monkeypatch.setattr(spotify, 'get_devices', lambda _token: [])

  with pytest.raises(spotify.SpotifyError, match='No Spotify device'):
    spotify.ensure_active_device('access')
