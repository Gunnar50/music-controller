const root = document.querySelector('.room');
const roomCode = root.dataset.roomCode;
const isHost = root.dataset.isHost === 'true';

const trackName = document.getElementById('track-name');
const trackArtists = document.getElementById('track-artists');
const albumArt = document.getElementById('album-art');
const progressBar = document.getElementById('progress-bar');
const trackTime = document.getElementById('track-time');
const errorBox = document.getElementById('error');
const playbackButton = document.getElementById('playback-button');
const skipButton = document.getElementById('skip-button');
const copyCodeButton = document.getElementById('copy-code-button');
const leaveButton = document.getElementById('leave-button');
const spotifyStatus = document.getElementById('spotify-status');
const spotifyConnect = document.getElementById('spotify-connect');
const userList = document.getElementById('user-list');

let currentTrack = null;
let syncedAt = Date.now();

function formatTime(milliseconds) {
  const totalSeconds = Math.max(0, Math.floor(milliseconds / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

function showError(message) {
  errorBox.textContent = message;
  errorBox.hidden = !message;
}

function renderTrack() {
  if (playbackButton) {
    const isPlaying = Boolean(currentTrack && currentTrack.is_playing);
    playbackButton.textContent = isPlaying ? 'Pause' : 'Play';
  }

  if (!currentTrack) {
    trackName.textContent = 'Nothing playing';
    trackArtists.textContent = '';
    albumArt.hidden = true;
    progressBar.style.width = '0%';
    trackTime.textContent = '0:00 / 0:00';
    return;
  }

  trackName.textContent = currentTrack.name;
  trackArtists.textContent = currentTrack.artists;

  if (currentTrack.album_image_url) {
    albumArt.src = currentTrack.album_image_url;
    albumArt.hidden = false;
  } else {
    albumArt.hidden = true;
  }

  const elapsed = currentTrack.is_playing
    ? Math.min(
        currentTrack.progress_ms + (Date.now() - syncedAt),
        currentTrack.duration_ms,
      )
    : currentTrack.progress_ms;
  const ratio = currentTrack.duration_ms
    ? elapsed / currentTrack.duration_ms
    : 0;
  progressBar.style.width = `${Math.min(100, ratio * 100)}%`;
  trackTime.textContent = `${formatTime(elapsed)} / ${formatTime(
    currentTrack.duration_ms,
  )}`;
}

function renderSpotify(connected) {
  if (!spotifyStatus || !spotifyConnect) {
    return;
  }
  spotifyStatus.textContent = connected
    ? 'Connected. Playback is controlled from this room.'
    : 'Not connected.';
  spotifyConnect.hidden = connected;
}

function renderUsers(users) {
  if (!userList) {
    return;
  }
  userList.replaceChildren();
  for (const user of users) {
    const item = document.createElement('li');
    item.textContent = user.username;
    if (user.is_host) {
      const tag = document.createElement('span');
      tag.className = 'host-tag';
      tag.textContent = 'host';
      item.appendChild(tag);
    }
    userList.appendChild(item);
  }
}

async function refresh() {
  try {
    const response = await fetch(`/api/room/${roomCode}/state`);
    if (!response.ok) {
      showError('Room is no longer available.');
      return;
    }
    const state = await response.json();
    currentTrack = state.track;
    syncedAt = Date.now();
    renderTrack();
    showError(state.error || '');
    if (isHost) {
      renderSpotify(state.spotify_connected);
      renderUsers(state.users);
    }
  } catch (error) {
    showError('Cannot reach the server.');
  }
}

async function control(action) {
  playbackButton.disabled = true;
  if (skipButton) {
    skipButton.disabled = true;
  }
  try {
    const response = await fetch(
      `/api/spotify/${roomCode}/${action}`,
      { method: 'POST' },
    );
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      showError(
        payload.description || payload.message || 'Spotify request failed.',
      );
      return;
    }
    showError('');
    await refresh();
  } catch (error) {
    showError('Cannot reach the server.');
  } finally {
    playbackButton.disabled = false;
    if (skipButton) {
      skipButton.disabled = false;
    }
  }
}

if (playbackButton) {
  playbackButton.addEventListener('click', () =>
    control(currentTrack && currentTrack.is_playing ? 'pause' : 'play'),
  );
}

if (skipButton) {
  skipButton.addEventListener('click', () => control('skip'));
}

async function copyText(text) {
  if (!navigator.clipboard) {
    throw new Error('Clipboard is unavailable');
  }
  await navigator.clipboard.writeText(text);
}

function showCopied() {
  copyCodeButton.classList.add('copied');
  copyCodeButton.title = 'Copied!';
  setTimeout(() => {
    copyCodeButton.classList.remove('copied');
    copyCodeButton.title = 'Copy room code';
  }, 1500);
}

function selectRoomCode() {
  const roomCodeElement = document.querySelector('.room-code');
  if (!roomCodeElement) {
    return;
  }
  const range = document.createRange();
  range.selectNodeContents(roomCodeElement);
  const selection = window.getSelection();
  selection.removeAllRanges();
  selection.addRange(range);
}

if (copyCodeButton) {
  copyCodeButton.addEventListener('click', async () => {
    try {
      await copyText(roomCode);
      showCopied();
    } catch (error) {
      // Plain http on a LAN address has no clipboard API, so select it instead
      selectRoomCode();
      showError('Copy is blocked here. The code is selected, press Ctrl/Cmd+C.');
    }
  });
}

leaveButton.addEventListener('click', async () => {
  await fetch(`/api/room/${roomCode}/leave`, { method: 'POST' });
  window.location.href = '/';
});

setInterval(refresh, 2000);
setInterval(renderTrack, 1000);
refresh();
