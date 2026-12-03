const errorBox = document.getElementById('error');

function showError(message) {
  errorBox.textContent = message;
  errorBox.hidden = !message;
}

async function postJson(url, body) {
  const response = await csrfFetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(
      payload.description || payload.message || 'Request failed.',
    );
  }
  return payload;
}

document
  .getElementById('create-form')
  .addEventListener('submit', async (event) => {
    event.preventDefault();
    const username = document.getElementById('create-username').value.trim();
    try {
      const payload = await postJson('/api/room', { username });
      window.location.href = payload.redirect_url;
    } catch (error) {
      showError(error.message);
    }
  });

document
  .getElementById('join-form')
  .addEventListener('submit', async (event) => {
    event.preventDefault();
    const code = document
      .getElementById('join-code')
      .value.trim()
      .toUpperCase();
    const username = document.getElementById('join-username').value.trim();
    try {
      const payload = await postJson(`/api/room/${code}`, { username });
      window.location.href = payload.redirect_url;
    } catch (error) {
      showError(error.message);
    }
  });
