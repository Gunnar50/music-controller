# music-controller

Local-first bridge between a room host's Spotify Premium account and the people
in the room. The host creates a room and gets a 5 letter code. Guests join with
that code and a username, no Spotify account needed. Everyone sees the song that
is playing; only the host can play and pause.

Rooms live in memory only (no database yet), so restarting the server clears
them.

## Prerequisites

- [uv](https://github.com/astral-sh/uv)
- A Spotify app from the [developer dashboard](https://developer.spotify.com/dashboard)
  with `http://127.0.0.1:5000/api/spotify/callback` added as a redirect URI
- Spotify Premium on the host account (playback control requires it)

## Local Development

Install dependencies:

```bash
npm run src:uv:install
```

Create a local `.env` from the example and fill in your Spotify credentials:

```bash
cp .env.example .env
```

Then start the server:

```bash
npm run src:serve:local
```

`utils/constants.py` loads `.env` from the repository root at import time.
Variables already set in the shell win over the file, so deploys and one-off
`export`s keep working.

The app runs at http://127.0.0.1:5000.

Open the app on the same host as `SPOTIFY_REDIRECT_URI`. If the page is served
from `localhost` but the redirect URI is `127.0.0.1`, the browser sends no
session cookie back and the OAuth callback fails. Set both to the same host.

Optional environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `SPOTIFY_REDIRECT_URI` | `http://127.0.0.1:5000/api/spotify/callback` | Must match the Spotify dashboard |
| `SECRET_KEY` | dev value | Flask session signing key |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Local server binding |

## Checks

```bash
npm run src:check:lint
npm run src:check:types
npm run src:test
```

## Views & APIs

Pages

- Index (create or join) - `/`
- Create room - `/create`
- Join room - `/join?code=<room_code>`
- Room - `/room/<room_code>`

Room APIs

- Create a room - `POST /api/room` with `{"username": "..."}`. Returns the
  Spotify authorize URL in `redirect_url`; the room is only created when the
  OAuth callback succeeds, so a denied or abandoned authorization leaves no
  room behind.
- Join a room - `POST /api/room/<room_code>` with `{"username": "..."}`
- Leave a room (host leaves, room is deleted) - `POST /api/room/<room_code>/leave`
- Room state (polled every 2s by the room page) - `GET /api/room/<room_code>/state`
- Get room - `GET /api/room/<room_code>`
- List users - `GET /api/room/<room_code>/users`

Spotify APIs

- Auth (host only, redirects to Spotify) - `GET /api/spotify/auth/<room_code>`
- OAuth callback - `GET /api/spotify/callback` (creates the room when the
  authorization started from room creation)
- Get current playing song - `GET /api/spotify/<room_code>`
- Play song (host only) - `POST /api/spotify/<room_code>/play`
- Pause song (host only) - `POST /api/spotify/<room_code>/pause`
- Skip song (host only) - `POST /api/spotify/<room_code>/skip`
- Vote to skip (anyone in the room, one vote per song) - `POST /api/spotify/<room_code>/vote`
- Search songs (anyone in the room) - `GET /api/spotify/<room_code>/search?query=<text>`
- List the queue (anyone in the room) - `GET /api/spotify/<room_code>/queue`
- Add to the queue (anyone in the room) - `POST /api/spotify/<room_code>/queue` with `{"track_id": "..."}`

Playback and queue calls need an active Spotify device. When the host connects
Spotify, and again before any play, pause, skip or queue call, the server
transfers playback to an available device with `play: false`, which activates
it without starting music. At least one Spotify app must be open on a phone or
computer, otherwise Spotify has no device to target.

A skip vote needs more than half of the room: two people need both votes, three
people need two votes. Votes reset when the song changes.

Not implemented yet: removing songs from the queue.
