# Music Stuff (formerly FLP → FLM Converter)

Literally an FLP to FLM file converter — a feature many people have been requesting. Now it's grown into a small toolset: a **Converter** for existing `.flp`/`.flm` projects, a **Generator** for building a small project from scratch, plus Showcase and Community modes.

📖 **Full user guide:** [`DOCS.md`](DOCS.md) — every tab, every setting, every export format, explained.
🆕 **What's new in v4:** [`CHANGELOG.md`](CHANGELOG.md)

A single-file, client-side tool that reads FL Studio Desktop project files (`.flp`), reconstructs their internal structure, and lets you export that data as MIDI, JSON, or an experimental `.flm` file for FL Studio Mobile. No install, no backend, no upload — everything runs in the browser tab.

**Live logic, zero setup.** Open `index.html`, drop a file, done.

---

## Why this exists

FL Studio Mobile can import MIDI, but it has no supported way to open a desktop `.flp` project. This tool bridges that gap as far as it can be bridged without an official spec:

- It **parses** the binary `.flp` event stream into a readable project model (title, tempo, channels, patterns, notes, arrangements, mixer, automation, time markers).
- It **exports** that model as standard MIDI (which FL Studio Mobile *can* import via its Channel Menu → *Import MIDI Tracks* feature).
- It **writes** a `.flm` file directly in the FL Studio Mobile container format: one channel per FLP channel, one clip per pattern placement on the playlist, notes with velocity, pan and slide. Image-Line has never published this format, so it is reverse-engineered; instruments and effects are not carried over (each channel opens with an empty rack and you pick a sound for it in the app).

Everything is labeled **best-effort**. Nothing here claims to be a verified, lossless converter.

## Features

### Generator mode (new in V3)
Build a small project from scratch — title, tempo, PPQ, time signature, channels, and notes — then export it through the exact same pipeline as a converted file. See `DOCS.md` for the full walkthrough.

### Edit before you export (new in V3)
Title, tempo, and per-channel name/volume/pan are editable directly in the results view. Fix a garbled title or an off tempo without starting over — every export downstream uses the edited values.

### Converter mode
Drop a file and get an immediate breakdown:

- **Project info** — title, tempo, time signature, PPQ, author/genre/comment, FL version string, created/time-spent timestamps, loop and pan-law flags.
- **Channels** — name, color, volume, pan, enabled state, and kind (Sampler / Native / Layer / Instrument / Automation), plus channel-level extras (root note, fine tune, reverb, group, sample path) when present.
- **Patterns** — name, color, and a real note list per pattern (position, length, key, velocity, pan, fine pitch, release) rendered as an interactive piano roll.
- **Arrangements & playlist** — every arrangement's tracks, with pattern blocks / audio clips placed on a proportional timeline per track.
- **Mixer** — inserts with name, color, icon, routing, and (where available) volume/pan decoded from the global mixer-parameters block, plus the detected effect chain (plugin names per slot) when present.
- **Instruments & effects** — the generator plugin on each channel (e.g. "Sytrus", "FLEX") and the effect plugins on each mixer insert are decoded from the project and shown as labels — useful context even though the actual plugin processing can never carry over to MIDI/FLM.
- **Slide notes** — portamento notes are read from the real flag bit (not just guessed), preserved on `.flm` export, and exported to `.mid` as real MIDI Portamento (CC5 + CC65) so a portamento-capable synth actually glides between them instead of playing two disconnected notes.
- **Time markers** — tempo/signature markers with position and name.
- **Automation** — automation-type channels get their point curve (position, value, tension) decoded.

### Showcase mode
Toggle to **🔍 Showcase** before dropping a file to preview the *raw* structure first:

- File size, header fields (format, PPQ, header channel count)
- Event counts broken down by wire type (byte / word / dword / variable-length)
- A histogram of the most frequent event IDs, resolved to their known names where possible
- A hex dump of the first 128 bytes

A **▶ Convert now** button then runs the same full parse used by Converter mode, so you can inspect before committing.

### Notes follow the playlist (new in v4)
Both `.mid` and `.flm` exports now place every pattern where the arrangement puts it (position, clip length and start offset), instead of chaining all patterns one after another. Projects without an arrangement still fall back to patterns laid out end to end, each rounded up to a whole bar.

### Exports
- **Download format toggle** — a `.mid` / `.flm` switch above the main download button picks what the primary "⬇ Download" and "📤 Share" buttons produce, so you don't have to dig into the lab section for a quick `.flm`.
- **Per-channel `.mid`** — one clean single-track MIDI file per channel, matching the documented *Channel Menu → Import MIDI Tracks* workflow in FL Studio Mobile.
- **Combined `.mid`** — every channel on its own MIDI channel in one file, useful for a quick listen in any DAW.
- **`.analysis.json`** — the full parsed project model, for scripting or debugging.
- **`.flm`** — the FL Studio Mobile format (see "Reading and writing .flm files" below).
- **`.flm` (Variant A — FLP container)** — reuses FL Studio's own `FLhd`/`FLdt` event-chunk format under a `.flm` extension, including reconstructed tracks, playlist, inserts, and time markers.
- **`.flm` (Variant B — JSON envelope)** — a 4-byte tag plus a length-prefixed JSON blob, a guess at what a from-scratch v3+ rewrite might use.

If you test either `.flm` variant against a real device, feedback on what happens is genuinely useful — this is the one part of the tool nobody can currently verify from the outside.

## Supported FLP versions

The parser targets the common event layout used from **FL Studio 10 through the current 25 / 2026 releases** (Image-Line moved to year-based version numbers in 2025). It degrades gracefully on older or unusual files: unrecognized or malformed events are skipped individually (with a warning) rather than aborting the whole parse, so a handful of unknown events won't leave you with nothing. Playlist items auto-detect the pre-FL21 (32-byte) vs FL21+ (60-byte) struct size.

## Reading and writing .flm files

A `.flm` file is the magic `10LF` followed by chunks (4-byte tag, `u32` little-endian length, payload). The main ones:

| Chunk | Contents |
|---|---|
| `HEAD` | title (256-byte string at +8), tempo (`f64` at +264), loop, view, key, next channel id, app version |
| `KEYB`, `TDIV` | chord pads; beat subdivision and beats per bar |
| `RACK` | per channel: `u32` kind + `10KR`, then `RHED`, `RPRM` (level, pan, mute, solo…) and the instrument/effect modules |
| `CHNL` | per channel: `u32` kind + `20HC`, then `CHHD` (name, playlist row, id), `SEND`, and one `TRKH` per lane |
| `TRKH` | a lane: `DESc` (lane kind: 0 notes, 1 automation, 2 audio, 3 drums) followed by `CLIP`s |
| `CLIP` | `u32` start tick + `20LC`, then `CLHd` (lengths in beats), `ZOOM`, `EVN2` |
| `EVN2` | `u16` record size (20), then records: `u32` position (ticks, 128 per beat), `f64` length (beats), `i16` key, `u8` velocity, `u8` pan, `u16` pitch, `u8` repeat, `u8` slide |

The reader walks this tree exactly (a chunk is only treated as a container when its children tile it to the byte) and falls back to the older tolerant scanner for files whose lengths don't line up, such as `.flm` files written by earlier versions of this tool. The writer builds every length from what it actually wrote, and the test suite checks that a written file reads back to the same notes and re-writes to identical bytes.

The layout was cross-checked against the independent [Honeydew](https://github.com/daijro/honeydew) reimplementation of FL Studio Mobile (format facts only; no code is shared). It is still unofficial: please report how the files behave in your version of FL Studio Mobile.

## What's *not* covered

- Actual plugin/instrument state (VST parameters, synth presets) — only the channel rack shell (volume, pan, name, color, type) is read.
- Audio sample data itself — sample *paths* are read where present, but the raw audio isn't extracted or re-encoded.
- Instruments and effects in `.flm` output — channels are written with an empty rack, so each one needs a sound picked in FL Studio Mobile. Audio clips and automation are not written either.
- Full mixer EQ/effect chains — inserts expose routing/volume/pan; per-slot effect plugin data is not parsed.

## Usage

1. Open `index.html` in any modern desktop or mobile browser.
2. Pick **Converter** (parse immediately) or **Showcase** (preview raw structure first).
3. Drop a `.flp`, `.flm`, or `.zip` file onto the drop zone, or tap it to browse. Zipped projects are extracted in the browser (via [JSZip](https://stuk.github.io/jszip/)) and any `.flp`/`.flm` files found inside — including in subfolders — are picked up automatically; one match converts immediately, more than one runs as a batch. Non-project files in the zip are ignored.
4. Review the detected project data.
5. Download whichever export you need — per-channel `.mid` is the safest bet for actually getting notes into FL Studio Mobile today.

No server, no network request, no account. The file never leaves your device. (The Community tab is the one exception — see below — and it's entirely optional.)

## Community tab (optional, needs a server)

There's a third tab — **🌐 Community** — where people can post short write-ups about their conversions and browse what others shared. Unlike everything else in this app, **this feature needs a real backend**: it's not client-side.

### Running the server

The server lives in `server/` — a small Express app (`server/server.js`, with its own `package.json`) and JSON-file storage (no database to set up):

```bash
cd server
npm install
npm start        # or: PORT=4000 npm start
```

It exposes:

| Method | Path | What it does |
|---|---|---|
| GET | `/api/health` | Health check |
| GET | `/api/community/posts?limit=&before=&q=` | List posts, newest first, paginated, optional search |
| POST | `/api/community/posts` | Create a post — `{ author, title, message, fileName }` → returns the post plus a one-time `ownerKey` |
| POST | `/api/community/posts/:id/like` | Like a post |
| DELETE | `/api/community/posts/:id` | Delete a post — needs `{ ownerKey }` matching the one returned at creation |

Posts are stored in `server/data/community.json`, created automatically on first write. There's a simple in-memory rate limit (5 posts/minute per IP) and input-length caps (title 100 chars, message 1000, author 40) — no auth system, so treat this as a lightweight community board, not something holding sensitive data.

### Pointing the site at your server

In `index.html`, find:

```js
const COMMUNITY_API_URL = 'http://localhost:3000';
```

and change it to wherever you deploy `server.js` (Render, Railway, Fly.io, a VPS, etc. — anywhere that can run a Node process). It defaults to `localhost:3000` for local development. If the server isn't reachable, the Community tab shows a friendly "can't reach the server" message instead of breaking the rest of the site — the converter itself never depends on this.

The server has CORS enabled for all origins by default; tighten that in `server.js` if you're deploying it publicly.

## Google Sign-In (optional)

There's an optional "Sign in with Google" button in Settings → Account. It's purely cosmetic — it decodes your name/email/photo client-side (via [Google Identity Services](https://developers.google.com/identity/gsi/web)) to show a small account badge, and stores that locally in the browser. **Nothing is uploaded anywhere; there's no server, no Drive access, no gating of features.**

It ships with a placeholder and does nothing until you configure your own OAuth Client ID:

1. Go to the [Google Cloud Console credentials page](https://console.cloud.google.com/apis/credentials) and create (or pick) a project.
2. Create an **OAuth 2.0 Client ID** of type **Web application**.
3. Under **Authorized JavaScript origins**, add the exact origin(s) you'll host the site on (e.g. `https://yourname.github.io` — no path, no trailing slash). `http://localhost:PORT` works too for local testing, but `file://` does not; Google Identity Services requires a real HTTP(S) origin.
4. Copy the generated Client ID (ends in `.apps.googleusercontent.com`).
5. In `index.html`, find the line near the top of the `<script>` block:
   ```js
   const GOOGLE_CLIENT_ID = 'YOUR_GOOGLE_OAUTH_CLIENT_ID.apps.googleusercontent.com';
   ```
   and replace it with your own Client ID.

Until you do that, the sign-in area just shows a note pointing back here instead of a broken button.

## Installing as an app

This is a full [PWA](https://web.dev/progressive-web-apps/) — you can install it like a native app instead of just bookmarking it.

- **Android / desktop Chrome, Edge:** an **📲 Install app** button appears automatically once the browser decides it's installable. Tap it, confirm, and it launches full-screen from your home screen / app list — no browser chrome, works offline after the first load.
- **iOS Safari:** doesn't support one-tap install, so the button instead reminds you to use Share → **Add to Home Screen**.
- **Offline:** a service worker (`sw.js`) caches the app shell on first visit, so it keeps working with no connection after that.

To deploy it yourself (e.g. GitHub Pages):
1. Serve the repository root: `index.html`, `core.js`, `manifest.json`, `sw.js` and `icons/` must stay side by side.
2. Serve over HTTPS — service workers and install prompts require it (GitHub Pages does this automatically).
3. When you change `index.html` or `core.js`, bump `CACHE_NAME` in `sw.js` so installed copies update.

## Native desktop app (Windows / macOS / Linux)

Beyond the PWA, there's a native wrapper built with Electron — same app, packaged as an installable `.exe`/`.dmg`/`AppImage`. Run `npm install`, then `npm start` to launch it or `npm run dist` to package it. `main.js` is the Electron entry point; app metadata and per-platform build targets live in `project.js`.

## Technical notes

- Written in vanilla HTML/CSS/JS — no build step, no dependencies. The parsers and writers live in `core.js` (no DOM access), the UI in `index.html`.
- Tests: `npm test` (or `node --test tests/core.test.js`). Set `FLP_SAMPLE=/path/to/project.flp` to also run the round trip on a real project, e.g. PyFLP's `tests/assets/FL 20.8.4.flp`.
- The event-ID map was cross-referenced against the [PyFLP](https://github.com/demberto/PyFLP) project's reverse-engineered format reference to keep offsets accurate (channel, pattern, arrangement, track, mixer, insert, plugin, and time-marker event IDs).
- Note structs are the standard 24-byte layout (`position`, `length`, `key`, `velocity`, `pan`, `release`, `fine pitch`, `group`, `MIDI channel`, `rack channel`).
- Playlist items are read as either the 32-byte (pre-FL 21) or 60-byte (FL 21+) struct, auto-detected from the block size.
- Text events are decoded as UTF-16LE when the byte pattern matches, falling back to UTF-8 and then Latin-1.
- Event order matters and follows FL Studio 20+: a channel's display name (`203`) and plugin name (`201`) follow `CHAN_NEW`; a playlist track's name follows its data event; a mixer slot's plugin events come *before* its `SLOT_INDEX`; every insert ends with its `OUTPUT` event; a time marker starts with its position.

## License

Apache 2.0.

## Repository

github.com/Brenninho123/FLP-to-FLM-Converter
