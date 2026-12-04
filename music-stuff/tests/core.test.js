// Run with: node --test tests/
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const { loadCore } = require('./load-core');

const core = loadCore();
const { FLPParser, FLMParser, RealFlmWriter, MidiWriter, buildTimeline } = core;

// --- a tiny FLP builder, following the event order FL Studio 20 writes -----

class FlpBuilder {
  constructor() { this.ev = []; }
  byte(id, v) { this.ev.push(id, v & 0xFF); return this; }
  word(id, v) { this.ev.push(id, v & 0xFF, (v >> 8) & 0xFF); return this; }
  dword(id, v) { v >>>= 0; this.ev.push(id, v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >>> 24) & 0xFF); return this; }
  data(id, bytes) {
    this.ev.push(id);
    let n = bytes.length;
    do { let b = n & 0x7F; n >>>= 7; if (n) b |= 0x80; this.ev.push(b); } while (n);
    this.ev.push(...bytes);
    return this;
  }
  text(id, s) {
    const out = [];
    for (const ch of s) { const c = ch.codePointAt(0); out.push(c & 0xFF, c >> 8); }
    out.push(0, 0);
    return this.data(id, out);
  }
  ascii(id, s) { return this.data(id, [...Buffer.from(s + '\0', 'latin1')]); }
  notes(list) {
    const b = Buffer.alloc(list.length * 24);
    list.forEach((n, i) => {
      const o = i * 24;
      b.writeUInt32LE(n.position, o);
      b.writeUInt16LE(n.slide ? 0x08 : 0, o + 4);
      b.writeUInt16LE(n.channel, o + 6);
      b.writeUInt32LE(n.length, o + 8);
      b.writeUInt16LE(n.key, o + 12);
      b[o + 16] = 120; b[o + 18] = 64; b[o + 20] = 64; b[o + 21] = n.velocity ?? 100;
      b[o + 22] = 128; b[o + 23] = 128;
    });
    return this.data(224, [...b]);
  }
  playlist(items) {
    const b = Buffer.alloc(items.length * 32);
    items.forEach((it, i) => {
      const o = i * 32;
      b.writeUInt32LE(it.position, o);
      b.writeUInt16LE(20480, o + 4);
      b.writeUInt16LE(20480 + it.pattern, o + 6);
      b.writeUInt32LE(it.length, o + 8);
      b.writeUInt16LE(499 - it.track, o + 12);
      b.writeFloatLE(-1, o + 24);
      b.writeFloatLE(-1, o + 28);
    });
    return this.data(233, [...b]);
  }
  track(name) {
    const data = Buffer.alloc(66);
    data[12] = 1; // enabled
    this.data(238, [...data]);
    if (name) this.text(239, name);
    return this;
  }
  build(ppq = 96) {
    const head = Buffer.alloc(22);
    head.write('FLhd', 0, 'latin1'); head.writeUInt32LE(6, 4);
    head.writeUInt16LE(0, 8); head.writeUInt16LE(2, 10); head.writeUInt16LE(ppq, 12);
    head.write('FLdt', 14, 'latin1'); head.writeUInt32LE(this.ev.length, 18);
    const buf = Buffer.concat([head, Buffer.from(this.ev)]);
    return buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.length);
  }
}

function sampleProject() {
  const f = new FlpBuilder();
  f.ascii(199, '20.8.4.2576');
  f.dword(156, 128500);                 // 128.5 BPM
  f.byte(17, 4).byte(18, 4);
  f.text(194, 'Test Song');
  // Patterns come before the channels in FL 20 files.
  f.word(65, 1).text(193, 'Verse');
  f.notes([
    { position: 0, length: 96, key: 60, channel: 0, velocity: 100 },
    { position: 96, length: 48, key: 64, channel: 0, velocity: 80, slide: true },
    { position: 0, length: 192, key: 36, channel: 1, velocity: 128 },
  ]);
  f.word(65, 2).text(193, 'Hook');
  f.notes([{ position: 0, length: 96, key: 67, channel: 0 }]);
  // Channels: internal plugin name (201) and display name (203) follow CHAN_NEW.
  f.word(64, 0).byte(21, 2).text(201, 'Sytrus').text(203, 'Lead');
  f.word(64, 1).byte(21, 0).text(201, '').text(203, 'Kick');
  // Arrangement: track data comes first, its name after it.
  f.word(99, 0).text(241, 'Arrangement');
  f.playlist([
    { position: 384, pattern: 1, length: 384, track: 0 },
    { position: 768, pattern: 2, length: 384, track: 1 },
  ]);
  f.track('Drums & Lead').track('Hooks').track(null);
  // Mixer: name, flags, then per slot the plugin events *before* SLOT_INDEX,
  // and OUTPUT last.
  f.text(204, 'Master').data(236, [...Buffer.alloc(12)]).word(98, 0).dword(147, 0);
  f.text(204, 'Bus').data(236, [...Buffer.alloc(12)])
    .text(201, 'Fruity Limiter').text(203, 'My Limiter').word(98, 0)
    .word(98, 1)
    .dword(147, 0xFFFFFFFF);
  return f.build();
}

test('FLP parser: names, patterns, playlist rows and mixer slots', () => {
  const p = new FLPParser(sampleProject()).parse();
  assert.equal(p.title, 'Test Song');
  assert.equal(p.tempo, 128.5);
  assert.deepEqual(p.channels.map(c => c.name), ['Lead', 'Kick']);
  assert.equal(p.channels[0].pluginName, 'Sytrus');
  assert.equal(p.channels[1].pluginName, null);
  // No phantom "pattern 0".
  assert.deepEqual(p.patterns.map(x => [x.iid, x.name, x.notes.length]), [[1, 'Verse', 3], [2, 'Hook', 1]]);
  assert.equal(p.patterns[0].notes[1].slide, true);
  const arr = p.arrangements[0];
  assert.deepEqual(arr.tracks.map(t => t.name), ['Drums & Lead', 'Hooks', 'Track 3']);
  assert.equal(arr.tracks[0].items[0].label, 'Verse');
  assert.equal(arr.tracks[1].items[0].label, 'Hook');
  assert.deepEqual(p.inserts.map(i => i.name), ['Master', 'Bus']);
  assert.deepEqual(p.inserts[1].slots.map(s => s.pluginName), ['My Limiter', null]);
  assert.equal(p.channels.some(c => c.pluginName === 'Fruity Limiter'), false, 'mixer plugins must not leak onto channels');
});

test('timeline follows the playlist', () => {
  const p = new FLPParser(sampleProject()).parse();
  const tl = buildTimeline(p);
  assert.equal(tl.fromArrangement, true);
  const starts = tl.clips.map(c => [c.patternName, c.channelIdx, c.start]);
  assert.deepEqual(starts, [['Verse', 0, 384], ['Verse', 1, 384], ['Hook', 0, 768]]);
});

test('timeline without an arrangement lays patterns out bar by bar', () => {
  const p = new FLPParser(sampleProject()).parse();
  p.arrangements = [];
  const tl = buildTimeline(p);
  assert.equal(tl.fromArrangement, false);
  assert.deepEqual(tl.clips.map(c => c.start), [0, 0, 384]);
});

function chunkTilingErrors(bytes) {
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const errors = [];
  const containers = { RACK: 8, CHNL: 8, CLIP: 8, TRKH: 0 };
  const walk = (start, end, path) => {
    let off = start;
    while (off < end) {
      if (off + 8 > end) { errors.push(`${path}: ${end - off} stray bytes`); return; }
      const tag = Buffer.from(bytes.subarray(off, off + 4)).toString('latin1');
      const len = dv.getUint32(off + 4, true);
      if (off + 8 + len > end) { errors.push(`${path}/${tag}: overruns its parent`); return; }
      if (tag in containers) walk(off + 8 + containers[tag], off + 8 + len, `${path}/${tag}`);
      off += 8 + len;
    }
  };
  walk(4, bytes.length, '');
  return errors;
}

test('FLM writer: every chunk length is exact', () => {
  const p = new FLPParser(sampleProject()).parse();
  const bytes = new RealFlmWriter(p).build();
  assert.equal(Buffer.from(bytes.subarray(0, 8)).toString('latin1'), '10LFHEAD');
  const dv = new DataView(bytes.buffer);
  assert.equal(dv.getUint32(8, true), 369, 'HEAD payload is 369 bytes with version 4.10.15');
  assert.equal(dv.getFloat64(12 + 264, true), 128.5, 'tempo at HEAD+264');
  assert.deepEqual(chunkTilingErrors(bytes), []);
});

test('FLP -> FLM -> FLM parser keeps notes, names and placement', () => {
  const src = new FLPParser(sampleProject()).parse();
  const back = new FLMParser(new RealFlmWriter(src).build().buffer).parse();
  assert.equal(back.title, 'Test Song');
  assert.equal(back.tempo, 128.5);
  assert.equal(back.ppq, 128);
  assert.deepEqual(back.channels.map(c => c.name), ['MASTER', 'Lead', 'Kick']);

  const tl = buildTimeline(back);
  const notes = tl.clips.flatMap(c => c.notes.map(n => ({ ch: back.channels[c.channelIdx].name, at: c.start + n.position, len: n.length, key: n.key, vel: n.velocity, slide: !!n.slide })));
  notes.sort((a, b) => a.at - b.at || a.key - b.key);
  // 96 PPQ -> 128 PPQ: tick 384 becomes 512, and so on.
  assert.deepEqual(notes, [
    { ch: 'Kick', at: 512, len: 256, key: 36, vel: 128, slide: false },
    { ch: 'Lead', at: 512, len: 128, key: 60, vel: 100, slide: false },
    { ch: 'Lead', at: 640, len: 64, key: 64, vel: 80, slide: true },
    { ch: 'Lead', at: 1024, len: 128, key: 67, vel: 100, slide: false },
  ]);
});

test('FLM round trip is stable (write -> read -> write gives the same bytes)', () => {
  const src = new FLPParser(sampleProject()).parse();
  const first = new RealFlmWriter(src).build();
  const second = new RealFlmWriter(new FLMParser(first.buffer).parse()).build();
  assert.deepEqual(Buffer.from(second), Buffer.from(first));
});

test('FLM parser falls back to the legacy scanner for misaligned files', () => {
  // HEAD declares 369 bytes but 370 follow: what earlier versions wrote.
  const b = Buffer.alloc(8 + 4 + 370 + 10);
  b.write('10LFHEAD', 0, 'latin1');
  b.writeUInt32LE(369, 8);
  b.write('Old', 20, 'latin1');
  b.writeDoubleLE(120, 276);
  b.write('TDIV', 382, 'latin1'); b.writeUInt32LE(2, 386); b[390] = 4; b[391] = 4;
  const p = new FLMParser(b.buffer.slice(b.byteOffset, b.byteOffset + b.length)).parse();
  assert.equal(p.title, 'Old');
  assert.equal(p.tempo, 120);
  assert.match(p.warnings[0], /legacy scanner/);
});

test('MIDI export places notes where the playlist does', () => {
  const p = new FLPParser(sampleProject()).parse();
  const bytes = new MidiWriter(p).build();
  // Walk the single track and collect note-on ticks.
  const dv = new DataView(bytes.buffer);
  let off = 14 + 8, tick = 0, status = 0;
  const ons = [];
  const vlq = () => { let v = 0, b; do { b = bytes[off++]; v = (v << 7) | (b & 0x7F); } while (b & 0x80); return v; };
  const end = 14 + 8 + dv.getUint32(18, false);
  while (off < end) {
    tick += vlq();
    let b = bytes[off];
    if (b === 0xFF) { off += 2; const n = vlq(); off += n; continue; }
    if (b & 0x80) { status = b; off++; }
    const hi = status & 0xF0;
    const d1 = bytes[off++], d2 = bytes[off++];
    if (hi === 0x90 && d2 > 0) ons.push([tick, d1]);
  }
  ons.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  assert.deepEqual(ons, [[384, 36], [384, 60], [480, 64], [768, 67]]);
});

// Optional: check against a real project, e.g. PyFLP's tests/assets/FL 20.8.4.flp
//   FLP_SAMPLE=/path/to/file.flp node --test tests/
test('real FLP file (FLP_SAMPLE)', { skip: !process.env.FLP_SAMPLE }, () => {
  const buf = fs.readFileSync(process.env.FLP_SAMPLE);
  const p = new FLPParser(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.length)).parse();
  assert.ok(p.channels.length > 0);
  const flm = new RealFlmWriter(p).build();
  assert.deepEqual(chunkTilingErrors(flm), []);
  const back = new FLMParser(flm.buffer).parse();
  const count = proj => buildTimeline(proj).clips.reduce((s, c) => s + c.notes.length, 0);
  assert.equal(count(back), count(p));
});
