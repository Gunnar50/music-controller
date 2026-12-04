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
const voteSkipButton = document.getElementById('vote-skip-button');
const copyCodeButton = document.getElementById('copy-code-button');
const leaveButton = document.getElementById('leave-button');
const userList = document.getElementById('user-list');
const searchForm = document.getElementById('search-form');
const searchInput = document.getElementById('search-input');
const searchResults = document.getElementById('search-results');
const clearSearchButton = document.getElementById('clear-search-button');
const queueList = document.getElementById('queue-list');
const queueEmpty = document.getElementById('queue-empty');
const queueSection = document.querySelector('.queue-section');

let currentTrack = null;
let syncedAt = Date.now();
let skipVotes = 0;
let skipVotesRequired = 0;
let hasVotedSkip = false;
let queuedIds = new Set();
let pendingOrder = [];

function formatTime(milliseconds) {
  const totalSeconds = Math.max(0, Math.floor(milliseconds / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

const ERROR_DISPLAY_MS = 6000;
let errorTimer = null;

function showError(message) {
  if (!message) {
    if (errorTimer === null) {
      errorBox.hidden = true;
    }
    return;
  }
  errorBox.textContent = message;
  errorBox.hidden = false;
  clearTimeout(errorTimer);
  errorTimer = setTimeout(() => {
    errorTimer = null;
    errorBox.hidden = true;
  }, ERROR_DISPLAY_MS);
}

function renderVote() {
  if (!voteSkipButton) {
    return;
  }
  if (!currentTrack) {
    voteSkipButton.textContent = 'Vote to skip';
    voteSkipButton.disabled = true;
    return;
  }
  voteSkipButton.disabled = hasVotedSkip;
  voteSkipButton.textContent = hasVotedSkip
    ? `Vote counted (${skipVotes}/${skipVotesRequired})`
    : `Vote to skip (${skipVotes}/${skipVotesRequired})`;
}

function renderTrack() {
  if (playbackButton) {
    const isPlaying = Boolean(currentTrack && currentTrack.is_playing);
    playbackButton.textContent = isPlaying ? 'Pause' : 'Play';
  }
  renderVote();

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

function renderUsers(users) {
  if (!userList) {
    return;
  }
  userList.replaceChildren();
  for (const user of users) {
    const item = document.createElement('li');

    const name = document.createElement('span');
    name.className = 'user-name';
    name.textContent = user.username;
    if (user.is_host) {
      const tag = document.createElement('span');
      tag.className = 'host-tag';
      tag.textContent = 'host';
      name.appendChild(tag);
    }
    item.appendChild(name);

    if (isHost && !user.is_host) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'secondary remove-user';
      button.textContent = 'Remove';
      button.addEventListener('click', () => removeUser(user.user_id, button));
      item.appendChild(button);
    }

    userList.appendChild(item);
  }
}

async function removeUser(userId, button) {
  button.disabled = true;
  try {
    const response = await csrfFetch(
      `/api/room/${roomCode}/users/${userId}/remove`,
      { method: 'POST' },
    );
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      showError(
        payload.description || payload.message || 'Could not remove the user.',
      );
      return;
    }
    showError('');
    renderUsers(payload.users);
  } catch (error) {
    showError('Cannot reach the server.');
  } finally {
    button.disabled = false;
  }
}

async function refresh() {
  try {
    const response = await csrfFetch(`/api/room/${roomCode}/state`);
    if (response.status === 403 || response.status === 404) {
      window.location.href = '/';
      return;
    }
    if (!response.ok) {
      showError('Room is no longer available.');
      return;
    }
    const state = await response.json();
    currentTrack = state.track;
    skipVotes = state.skip_votes;
    skipVotesRequired = state.skip_votes_required;
    hasVotedSkip = state.has_voted_skip;
    syncedAt = Date.now();
    renderTrack();
    showError(state.error || '');
    if (isHost) {
      renderUsers(state.users);
    }
  } catch (error) {
    showError('Cannot reach the server.');
  }
}

async function control(action) {
  if ((action === 'pause' || action === 'play') && currentTrack) {
    const elapsed = currentTrack.is_playing
      ? Math.min(
          currentTrack.progress_ms + (Date.now() - syncedAt),
          currentTrack.duration_ms,
        )
      : currentTrack.progress_ms;
    currentTrack = {
      ...currentTrack,
      progress_ms: elapsed,
      is_playing: action === 'play',
    };
    syncedAt = Date.now();
    renderTrack();
  }
  playbackButton.disabled = true;
  if (skipButton) {
    skipButton.disabled = true;
  }
  try {
    const response = await csrfFetch(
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

async function voteSkip() {
  if (!voteSkipButton) {
    return;
  }
  voteSkipButton.disabled = true;
  try {
    const response = await csrfFetch(`/api/spotify/${roomCode}/vote`, {
      method: 'POST',
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      showError(
        payload.description || payload.message || 'Could not count the vote.',
      );
      return;
    }
    showError('');
    skipVotes = payload.votes;
    skipVotesRequired = payload.required;
    hasVotedSkip = true;
    await refresh();
  } catch (error) {
    showError('Cannot reach the server.');
  } finally {
    renderVote();
  }
}

if (voteSkipButton) {
  voteSkipButton.addEventListener('click', voteSkip);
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

function renderTrackList(list, tracks, actionLabel, onAction, canRemove) {
  list.replaceChildren();
  for (const track of tracks) {
    const item = document.createElement('li');

    if (track.album_image_url) {
      const art = document.createElement('img');
      art.src = track.album_image_url;
      art.alt = '';
      item.appendChild(art);
    }

    const meta = document.createElement('div');
    meta.className = 'track-meta';

    const title = document.createElement('p');
    title.className = 'track-title';
    title.textContent = track.name;

    const subtitle = document.createElement('p');
    subtitle.className = 'track-subtitle';
    subtitle.textContent = track.artists;

    meta.append(title, subtitle);
    item.appendChild(meta);

    if (actionLabel) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = actionLabel;
      if (queuedIds.has(track.track_id)) {
        button.textContent = 'In queue';
        button.disabled = true;
      }
      button.addEventListener('click', () => onAction(track, button));
      item.appendChild(button);
    }

    if (canRemove && canRemove(track)) {
      const position = pendingOrder.indexOf(track.track_id);
      const up = document.createElement('button');
      up.type = 'button';
      up.className = 'secondary icon-button';
      up.title = 'Move up';
      up.setAttribute('aria-label', `Move ${track.name} up`);
      up.textContent = '\u25B2';
      up.disabled = position <= 0;
      up.addEventListener('click', () => moveInQueue(track, 'up', up));
      const down = document.createElement('button');
      down.type = 'button';
      down.className = 'secondary icon-button';
      down.title = 'Move down';
      down.setAttribute('aria-label', `Move ${track.name} down`);
      down.textContent = '\u25BC';
      down.disabled = position === pendingOrder.length - 1;
      down.addEventListener('click', () => moveInQueue(track, 'down', down));
      item.append(up, down);

      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'secondary icon-button';
      remove.title = 'Remove from queue';
      remove.setAttribute('aria-label', `Remove ${track.name} from queue`);
      remove.textContent = '\u{1F5D1}';
      remove.addEventListener('click', () =>
        removeFromQueue(track, remove),
      );
      item.appendChild(remove);
    }

    list.appendChild(item);
  }
}

async function moveInQueue(track, direction, button) {
  button.disabled = true;
  try {
    const response = await csrfFetch(
      `/api/spotify/${roomCode}/queue/${encodeURIComponent(track.track_id)}/move`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ direction }),
      },
    );
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      showError(
        payload.description || payload.message || 'Could not move the song.',
      );
    } else {
      showError('');
    }
  } catch (error) {
    showError('Cannot reach the server.');
  }
  await refreshQueue();
}

async function removeFromQueue(track, button) {
  button.disabled = true;
  try {
    const response = await csrfFetch(
      `/api/spotify/${roomCode}/queue/${encodeURIComponent(track.track_id)}`,
      { method: 'DELETE' },
    );
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      showError(
        payload.description || payload.message || 'Could not remove the song.',
      );
    } else {
      showError('');
    }
  } catch (error) {
    showError('Cannot reach the server.');
  }
  await refreshQueue();
}

async function loadQueuedIds() {
  try {
    const response = await csrfFetch(`/api/spotify/${roomCode}/queue`);
    if (response.ok) {
      const payload = await response.json();
      queuedIds = new Set(payload.queue.map((track) => track.track_id));
    }
  } catch (error) {
    // Search still works without the queued markers
  }
}

async function search(query) {
  searchResults.replaceChildren();
  await loadQueuedIds();
  try {
    const response = await csrfFetch(
      `/api/spotify/${roomCode}/search?query=${encodeURIComponent(query)}`,
    );
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      showError(
        payload.description || payload.message || 'Search failed.',
      );
      return;
    }
    showError('');
    if (payload.tracks.length === 0) {
      const empty = document.createElement('li');
      empty.textContent = 'No songs found.';
      searchResults.appendChild(empty);
      return;
    }
    renderTrackList(searchResults, payload.tracks, 'Add', addToQueue);
  } catch (error) {
    showError('Cannot reach the server.');
  }
}

async function addToQueue(track, button) {
  button.disabled = true;
  try {
    const response = await csrfFetch(`/api/spotify/${roomCode}/queue`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ track_id: track.track_id }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      showError(
        payload.description || payload.message || 'Could not queue the song.',
      );
      if (response.status === 409) {
        queuedIds.add(track.track_id);
        button.textContent = 'In queue';
      } else {
        button.disabled = false;
      }
      return;
    }
    showError('');
    queuedIds.add(track.track_id);
    button.textContent = 'In queue';
    await refreshQueue();
  } catch (error) {
    showError('Cannot reach the server.');
    button.disabled = false;
  }
}

async function refreshQueue() {
  if (!queueList || !queueSection || !queueSection.open) {
    return;
  }
  try {
    const response = await csrfFetch(`/api/spotify/${roomCode}/queue`);
    if (!response.ok) {
      return;
    }
    const payload = await response.json();
    queuedIds = new Set(payload.queue.map((track) => track.track_id));
    pendingOrder = payload.queue
      .filter((track) => track.source === 'pending')
      .map((track) => track.track_id);
    renderTrackList(
      queueList,
      payload.queue,
      null,
      null,
      (track) => isHost && track.source === 'pending',
    );
    queueEmpty.hidden = payload.queue.length > 0;
  } catch (error) {
    // Keep the last rendered queue when the server is unreachable
  }
}

if (searchForm) {
  searchForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const query = searchInput.value.trim();
    if (query) {
      await search(query);
    }
  });
}

if (clearSearchButton) {
  clearSearchButton.addEventListener('click', () => {
    searchInput.value = '';
    searchResults.replaceChildren();
    searchInput.focus();
  });
}

leaveButton.addEventListener('click', async () => {
  await csrfFetch(`/api/room/${roomCode}/leave`, { method: 'POST' });
  window.location.href = '/';
});

if (queueSection) {
  queueSection.addEventListener('toggle', () => {
    if (queueSection.open) {
      refreshQueue();
    }
  });
}

setInterval(refresh, 2000);
setInterval(refreshQueue, 5000);
setInterval(renderTrack, 1000);
refresh();
refreshQueue();
