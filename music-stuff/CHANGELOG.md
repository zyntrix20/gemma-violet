# Changelog

## v4.0.0

### .flm export
- Rewrote the `.flm` writer. Previous output could not be loaded as intended:
  - the `HEAD` chunk declared 369 bytes but 370 followed, which shifted every later chunk by one byte;
  - `CHHD` was written without a valid length (`0xF0000464`) and without its fixed-size fields;
  - note records were offset by two bytes (`u32` record size instead of `u16`); position was stored as a 24-bit fixed-point value instead of `u32` ticks, and length as `f32` instead of `f64` beats;
  - lanes had no `DESc`, clips had no `20LC` header or `CLHd`, channels had no `RACK`, and the instrument channel kind was byte-swapped (`0x00010000` instead of `0x100`);
  - 18 stray bytes were appended to every `EVN2`.
- Every chunk length is now computed from the bytes actually written, and clips are placed where the playlist puts them.

### .flm import
- The reader walks the chunk tree exactly (`RACK`, `CHNL`, `TRKH`, `CLIP` containers) and decodes notes, clip start ticks and offsets, channel names (custom → preset → base), level/pan/mute, drum lanes and lane labels. It builds a playlist from the clips.
- Files whose lengths don't tile (e.g. written by earlier versions) still open through the legacy scanner, with a warning.
- The Showcase chunk tree uses the exact walk when possible.

### .flp parsing
Checked against a real FL Studio 20.8.4 project:
- Channel names now come from the display-name event (`203`); the generator plugin (`201`) is shown as the plugin name.
- Mixer inserts are split by their `OUTPUT` event, so all of them are found (previously only inserts with an icon were). Effect names attach to the right slot, and no longer leak onto the last channel.
- Playlist track names were attached to the following track; playlist items were assigned to tracks in the order they appeared. Both are now correct.
- Patterns are keyed by their 1-based ID, removing the empty phantom "Pattern 1" and the off-by-one pattern names.
- Time markers: the name was attached to the next marker; the action bits in the position (e.g. time-signature markers) are now decoded. Pattern markers are kept separate from playlist markers.
- Tempo from older projects (coarse + fine events) is read.
- Playlist item size uses the FL version (32 bytes before FL 21, 60 after) instead of guessing from divisibility.
- UTF-16 text containing characters outside Latin-1 is decoded correctly.

### MIDI export
- Notes are placed according to the arrangement (position, clip length, start offset), with patterns laid out bar by bar only when there is no arrangement.
- The combined file skips MIDI channel 10 (GM drums) for melodic channels.

### Project
- Parsing and export code moved to `core.js`; `index.html` keeps the UI.
- Added `tests/` (`npm test`): synthetic FLP fixtures, FLP → FLM → FLM round trip, exact chunk tiling, byte-stable re-write, legacy fallback, MIDI placement; optional real-file test via `FLP_SAMPLE`.
- CI runs the tests. The Windows build no longer points at a non-existent `desktop/` folder, and Electron paths match the flat layout.
- The community server moved to `server/` with its own `package.json`, as the README described.
- The service worker caches `core.js`, and its cache name was bumped.
- The batch view's `.flm` button now uses the real writer instead of the "Variant A" lab format.
- Removed the stray 1-byte `icons/icon-192`.
