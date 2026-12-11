/* DWP Studio: чтение и запись программ DirectWave (.dwp), WAV, FLAC и ZIP.
   Раскладка блоков .dwp и байты шаблонов взяты из описания формата в ConvertWithMoss
   (Jürgen Moßgraber, LGPLv3): https://github.com/git-moss/ConvertWithMoss,
   documentation/design/DIRECTWAVE_DWP_FORMAT.md и format/directwave. */
'use strict';
const DW = (() => {
const hexb = h => Uint8Array.from(h.match(/../g).map(b => parseInt(b, 16)));
const PREAMBLE = '447750722600000006000000100000000000000023000000000000000000000000000000010000000000000000000000640000001e000000000000000000000000000000803f0000000000000000000000000000000000000000';
const TOP = [[0x69, '00000000403f0000403f0000003f0000403f'], [0x6A, '000000803e0000003f0000403f0000803e'], [0x6B, '000000803e0000003f0000803e00000000'], [0x6C, '00000000cdcccc3d0000803f0000000000000000'], [0x6C, '00000000cdcccc3d0000803f0000000000000000']];
const CONTAINER = 'f40100001900000000000000190c1a007f000000000000803f0000003f0000000000020000f50100000e000000000000004c656164202d20416c6f6e652030f60100002400000000000000473a5c355c4c656164202d20416c6f6e655c4c656164202d20416c6f6e6520302e776176f70100002800000000000000006c050000000000020000004000000000442c4702000000a3100400486b05000000000020000000f801000008000000000000000000003f00006400f90100000e000000000000000000000000000000000000000000fa01000030000000000000000000000000000000000000000000803f0000000000000000000000000000000000000000000000000000000000000000fb01000014000000000000000000000050237e3f000000000000000000000000fb01000014000000000000000000000000000000000000000000000000000000fc01000002000000000000000000fd0100001000000000000000c976be3dae47a13ef8fb7d3f295c0f3ffe0100000900000000000000000000000000000000ff01000009000000000000000000000000000000000002000009000000000000000000000000000000000102000009000000000000000000000000000000000202000010000000000000000000000000000000f8fb7d3f6f15d53e0202000010000000000000000000000000000000f8fb7d3f6f15d53e030200001400000000000000020000006e12833a000000000000000000000000030200001400000000000000020000006e12833a000000000000000000000000040200000800000000000000020002000000003f040200000800000000000000040001002549123f04020000080000000000000000000000000000000402000008000000000000000000000000000000040200000800000000000000000000000000000004020000080000000000000000000000000000000402000008000000000000000000000000000000040200000800000000000000000000000000000004020000080000000000000000000000000000000402000008000000000000000000000000000000040200000800000000000000000000000000000004020000080000000000000000000000000000000402000008000000000000000000000000000000040200000800000000000000000000000000000004020000080000000000000000000000000000000402000008000000000000000000000000000000040000000000000000000000';

const LOOP = { OFF: 0, ONESHOT: 1, FORWARD: 2, SUSTAIN: 3, BOUNCE: 4 };
const view = b => new DataView(b.buffer, b.byteOffset, b.byteLength);
const enc = s => new TextEncoder().encode(s);
const dec = b => new TextDecoder('latin1').decode(b);

function concat(parts) {
  let n = 0;
  for (const p of parts) n += p.length;
  const o = new Uint8Array(n);
  let k = 0;
  for (const p of parts) { o.set(p, k); k += p.length; }
  return o;
}

/* Блок: u32 тег, u32 длина, u32 0, данные. */
function block(tag, payload) {
  const p = typeof payload === 'string' ? enc(payload) : payload;
  const h = new Uint8Array(12), v = view(h);
  v.setUint32(0, tag, true); v.setUint32(4, p.length, true);
  return concat([h, p]);
}
function blocks(b, from = 0, to = b.length) {
  const out = [], v = view(b);
  let o = from;
  while (o + 12 <= to) {
    const tag = v.getUint32(o, true), len = v.getUint32(o + 4, true);
    if (o + 12 + len > to) return null;
    out.push({ tag, payload: b.subarray(o + 12, o + 12 + len) });
    o += 12 + len;
  }
  return o === to ? out : null;
}

/* ---------- чтение .dwp ---------- */
function parse(bytes) {
  const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  const magic = dec(b.subarray(0, 4));
  if (magic === 'DwBk') throw new Error('Это банк DirectWave (.dwb). Открой в DirectWave нужную программу и сохрани её как .dwp.');
  if (magic !== 'DwPr') throw new Error('Это не файл DirectWave .dwp (нет подписи DwPr).');
  // Длина вступления зависит от версии: ищем место, откуда цепочка блоков сходится ровно до конца файла.
  let start = -1, top = null;
  const v = view(b);
  for (let s = 0x30; s < Math.min(0x200, b.length - 12); s++) {
    if (v.getUint32(s, true) !== 0x66) continue;
    const t = blocks(b, s);
    if (t) { start = s; top = t; break; }
  }
  if (!top) throw new Error('Не получилось разобрать .dwp: файл повреждён или неизвестной версии.');
  const preamble = b.slice(0, start);
  const nZones = top.filter(x => x.tag === 3).length;
  let countAt = 0x4A;
  if (preamble.length < countAt + 4 || view(preamble).getUint32(countAt, true) !== nZones) {
    countAt = -1;
    for (let o = 0x30; o + 4 <= preamble.length; o++) if (view(preamble).getUint32(o, true) === nZones) { countAt = o; break; }
  }
  const inst = { name: 'Instrument', version: v.getUint32(4, true), preamble, countAt, head: [], tail: [], zones: [] };
  let seenZone = false;
  for (const t of top) {
    if (t.tag === 3) { seenZone = true; inst.zones.push(parseZone(t.payload)); continue; }
    if (t.tag === 2) continue;
    if (t.tag === 0x66) inst.name = dec(t.payload).replace(/\0+$/, '') || inst.name;
    (seenZone ? inst.tail : inst.head).push({ tag: t.tag, payload: t.payload.slice() });
  }
  return inst;
}

function parseZone(payload) {
  const list = blocks(payload) || [];
  const z = {
    blocks: [], root: 60, lo: 0, hi: 127, vlo: 0, vhi: 127, gain: 1, pan: 0.5, semi: 0, fine: 0, kt: 100,
    loop: 0, ls: 0, le: 0, frames: 0, chans: 1, sr: 44100, bits: 16, env: [0, 0.5, 1, 0.25],
    filter: { type: 0, cut: 1, res: 0 }, name: '', path: '', audio: null, raw: null
  };
  let filt = 0;
  for (const bl of list) {
    const p = bl.payload, v = view(p);
    switch (bl.tag) {
      case 0x1F4:
        z.root = p[0]; z.lo = p[1]; z.hi = p[2]; z.vlo = p[3]; z.vhi = p[4] || 127;
        if (p.length >= 17) { z.gain = v.getFloat32(9, true); z.pan = v.getFloat32(13, true); }
        break;
      case 0x1F5: z.name = dec(p).replace(/\0+$/, ''); break;
      case 0x1F6: z.path = dec(p).replace(/\0+$/, ''); break;
      case 0x1F7:
        z.frames = v.getUint32(0, true); z.chans = Math.max(1, Math.min(2, v.getUint32(8, true)));
        z.sr = Math.round(v.getFloat32(16, true)) || 44100; z.loop = v.getUint32(20, true);
        z.ls = v.getUint32(24, true); z.le = v.getUint32(28, true);
        if (p.length >= 40) z.bits = v.getUint32(36, true) || 16;
        break;
      case 0x1F8: z.semi = v.getInt8(4); z.fine = v.getInt8(5); z.kt = p[6]; break;
      case 0x1FB:
        if (filt++ === 0 && p.length >= 12) z.filter = { type: v.getUint32(0, true), cut: v.getFloat32(4, true), res: v.getFloat32(8, true) };
        break;
      case 0x1FD: if (p.length >= 16) z.env = [0, 4, 8, 12].map(o => v.getFloat32(o, true)); break;
      case 0x205: z.raw = { kind: 'pcm', data: p.slice() }; continue;
      case 0x206: z.raw = { kind: 'flac', data: p.slice(8, 8 + v.getUint32(0, true)) }; continue;
    }
    z.blocks.push({ tag: bl.tag, payload: p.slice() });
  }
  if (![0, 1, 2, 3, 4].includes(z.loop)) z.loop = 0;
  if (!(z.gain >= 0 && z.gain < 100)) z.gain = 1;
  if (!(z.pan >= 0 && z.pan <= 1)) z.pan = 0.5;
  return z;
}

/* Встроенный звук: снимаем по 256 кадров тишины с каждой стороны. */
function cutGuard(chs, frames) {
  const len = chs[0].length;
  let off = 0;
  if (frames && len >= frames + 512) off = 256;
  else if (frames && len > frames) off = (len - frames) >> 1;
  const n = frames ? Math.min(frames, len - off) : len - off;
  return chs.map(c => c.slice(off, off + n));
}
function decodePcm(z) {
  const d = z.raw.data, ch = z.chans, bits = z.bits === 32 ? 32 : z.bits === 24 ? 24 : 16, bps = bits / 8;
  const per = Math.floor(d.length / ch / bps), v = view(d), out = [];
  for (let c = 0; c < ch; c++) {
    const a = new Float32Array(per), base = c * per * bps;
    for (let i = 0; i < per; i++) {
      const o = base + i * bps;
      a[i] = bits === 16 ? v.getInt16(o, true) / 32768 : bits === 24 ? (((d[o] | d[o + 1] << 8 | d[o + 2] << 16) << 8) >> 8) / 8388608 : v.getFloat32(o, true);
    }
    out.push(a);
  }
  return cutGuard(out, z.frames);
}

/* ---------- WAV ---------- */
function parseWav(bytes) {
  const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes), v = view(b);
  if (dec(b.subarray(0, 4)) !== 'RIFF' || dec(b.subarray(8, 12)) !== 'WAVE') return null;
  let o = 12, fmt = null, data = null, loop = null, root = null;
  while (o + 8 <= b.length) {
    const id = dec(b.subarray(o, o + 4)), n = v.getUint32(o + 4, true), p = o + 8;
    if (id === 'fmt ') fmt = { tag: v.getUint16(p, true), ch: v.getUint16(p + 2, true), sr: v.getUint32(p + 4, true), bits: v.getUint16(p + 14, true) };
    if (fmt && fmt.tag === 0xFFFE && id === 'fmt ' && n >= 26) fmt.tag = v.getUint16(p + 24, true);
    if (id === 'data') data = b.subarray(p, Math.min(b.length, p + n));
    if (id === 'smpl' && n >= 36) {
      root = v.getUint32(p + 12, true);
      if (v.getUint32(p + 28, true) > 0 && n >= 60) loop = [v.getUint32(p + 44, true), v.getUint32(p + 48, true) + 1];
    }
    o = p + n + (n & 1);
  }
  if (!fmt || !data || ![1, 3].includes(fmt.tag)) return null;
  const bps = fmt.bits / 8, ch = fmt.ch, n = Math.floor(data.length / bps / ch), dv = view(data), out = [];
  for (let c = 0; c < ch; c++) out.push(new Float32Array(n));
  for (let i = 0; i < n; i++) for (let c = 0; c < ch; c++) {
    const q = (i * ch + c) * bps;
    let s;
    if (fmt.tag === 3) s = bps === 8 ? dv.getFloat64(q, true) : dv.getFloat32(q, true);
    else if (bps === 1) s = (data[q] - 128) / 128;
    else if (bps === 2) s = dv.getInt16(q, true) / 32768;
    else if (bps === 3) s = (((data[q] | data[q + 1] << 8 | data[q + 2] << 16) << 8) >> 8) / 8388608;
    else s = dv.getInt32(q, true) / 2147483648;
    out[c][i] = s;
  }
  return { chs: out.slice(0, 2), sr: fmt.sr, loop, root: root !== null && root < 128 ? root : null };
}
function wav(chs, sr, loop) {
  const ch = chs.length, n = chs[0].length, data = new Uint8Array(n * ch * 2), dv = view(data);
  for (let i = 0; i < n; i++) for (let c = 0; c < ch; c++) dv.setInt16((i * ch + c) * 2, s16(chs[c][i]), true);
  const fmt = new Uint8Array(16), fv = view(fmt);
  fv.setUint16(0, 1, true); fv.setUint16(2, ch, true); fv.setUint32(4, sr, true); fv.setUint32(8, sr * ch * 2, true); fv.setUint16(12, ch * 2, true); fv.setUint16(14, 16, true);
  const parts = [enc('WAVE'), rchunk('fmt ', fmt), rchunk('data', data)];
  if (loop) {
    const s = new Uint8Array(60), sv = view(s);
    sv.setUint32(8, Math.round(1e9 / sr), true); sv.setUint32(12, loop.root, true); sv.setUint32(28, 1, true);
    sv.setUint32(44, loop.ls, true); sv.setUint32(48, Math.max(loop.ls, loop.le - 1), true);
    parts.push(rchunk('smpl', s));
  }
  return rchunk('RIFF', concat(parts));
}
function rchunk(id, body) {
  const h = new Uint8Array(8);
  h.set(enc(id)); view(h).setUint32(4, body.length, true);
  return concat([h, body, new Uint8Array(body.length & 1)]);
}
const s16 = x => { const v = Math.round(x * 32767); return v > 32767 ? 32767 : v < -32768 ? -32768 : v; };

/* ---------- FLAC (кадры verbatim: без сжатия, но читается любым декодером) ---------- */
const CRC8 = (() => { const t = new Uint8Array(256); for (let i = 0; i < 256; i++) { let c = i; for (let k = 0; k < 8; k++) c = c & 0x80 ? ((c << 1) ^ 0x07) & 255 : (c << 1) & 255; t[i] = c; } return t; })();
const CRC16 = (() => { const t = new Uint16Array(256); for (let i = 0; i < 256; i++) { let c = i << 8; for (let k = 0; k < 8; k++) c = c & 0x8000 ? ((c << 1) ^ 0x8005) & 0xffff : (c << 1) & 0xffff; t[i] = c; } return t; })();
const SR_CODE = { 88200: 1, 176400: 2, 192000: 3, 8000: 4, 16000: 5, 22050: 6, 24000: 7, 32000: 8, 44100: 9, 48000: 10, 96000: 11 };
function flac(chs, sr) {
  const BS = 4096, n = chs[0].length, ch = chs.length, parts = [];
  const si = new Uint8Array(42);
  si.set([0x66, 0x4c, 0x61, 0x43, 0x80, 0, 0, 34, BS >> 8, BS & 255, BS >> 8, BS & 255]);
  let bits = (BigInt(sr) << 44n) | (BigInt(ch - 1) << 41n) | (15n << 36n) | BigInt(n);
  for (let i = 7; i >= 0; i--) { si[18 + i] = Number(bits & 255n); bits >>= 8n; }
  parts.push(si);
  const ints = chs.map(c => { const o = new Int16Array(c.length); for (let i = 0; i < c.length; i++) o[i] = s16(c[i]); return o; });
  for (let f = 0, s = 0; s < n; f++, s += BS) {
    const bs = Math.min(BS, n - s);
    const utf = f < 0x80 ? [f] : f < 0x800 ? [0xc0 | (f >> 6), 0x80 | (f & 63)] : [0xe0 | (f >> 12), 0x80 | ((f >> 6) & 63), 0x80 | (f & 63)];
    const hd = [0xff, 0xf8, 0x70 | (SR_CODE[sr] || 0), ((ch - 1) << 4) | 0x08, ...utf, (bs - 1) >> 8, (bs - 1) & 255];
    let c8 = 0;
    for (const x of hd) c8 = CRC8[c8 ^ x];
    const fr = new Uint8Array(hd.length + 1 + ch * (1 + bs * 2) + 2);
    fr.set(hd); fr[hd.length] = c8;
    let o = hd.length + 1;
    for (let c = 0; c < ch; c++) {
      fr[o++] = 0x02;
      const a = ints[c];
      for (let i = 0; i < bs; i++) { const v = a[s + i] & 0xffff; fr[o++] = v >> 8; fr[o++] = v & 255; }
    }
    let c16 = 0;
    for (let i = 0; i < fr.length - 2; i++) c16 = (CRC16[((c16 >> 8) ^ fr[i]) & 255] ^ (c16 << 8)) & 0xffff;
    fr[fr.length - 2] = c16 >> 8; fr[fr.length - 1] = c16 & 255;
    parts.push(fr);
  }
  return concat(parts);
}

/* ---------- запись .dwp ---------- */
function stride(frames) {
  const blocksN = Math.ceil(frames / 8192);
  let s = 1;
  while (s < blocksN) s <<= 1;
  return Math.max(4, Math.min(128, s));
}
/* inst.zones[i].audio = [Float32Array (L), Float32Array (R)?]; mono: true — встроить звук (FLAC),
   иначе в .dwp только путь, а WAV лежат в папке <имя> рядом. */
function write(inst, { monolithic = true, transpose = 0 } = {}) {
  const name = safe(inst.name) || 'Instrument';
  const zs = inst.zones.filter(z => z.audio && z.audio[0].length);
  const pre = inst.preamble ? inst.preamble.slice() : hexb(PREAMBLE);
  const parts = [pre];
  const head = inst.head && inst.head.length ? inst.head : defaultHead(name);
  for (const h of head) {
    if (h.tag === 0x66) parts.push(block(0x66, name));
    else if (h.tag === 0x67) parts.push(block(0x67, 'D:\\' + name + '.dwp'));
    else parts.push(block(h.tag, h.payload));
  }
  const files = [];
  zs.forEach((z, i) => {
    const sname = safe(z.name) || `${name}_${i + 1}`;
    const len = z.audio[0].length, frames = monolithic ? Math.ceil(len / 512) * 512 : len;
    const ch = Math.min(2, z.audio.length);
    let ls = Math.max(0, Math.min(z.ls, frames)), le = Math.max(ls, Math.min(z.le, len));
    if (z.loop && z.loop !== LOOP.ONESHOT && le - ls < 16) { ls = 0; le = len; }
    const out = [];
    const src = z.blocks && z.blocks.length ? z.blocks : blocks(hexb(CONTAINER));
    let filt = 0, hasEnd = false;
    const audioBlock = () => {
      const padded = z.audio.slice(0, ch).map(a => { const o = new Float32Array(frames + 512); o.set(a, 256); return o; });
      const fl = flac(padded, z.sr), au = new Uint8Array(8 + fl.length);
      view(au).setUint32(0, fl.length, true); au.set(fl, 8);
      return block(0x206, au);
    };
    for (const bl of src) {
      const p = bl.payload.slice(), v = view(p);
      switch (bl.tag) {
        case 0x1F4:
          p[0] = clamp(z.root, 0, 127); p[1] = clamp(z.lo, 0, 127); p[2] = clamp(z.hi, p[1], 127); p[3] = clamp(z.vlo, 0, 127); p[4] = clamp(z.vhi, 1, 127);
          if (p.length >= 17) { v.setFloat32(9, z.gain, true); v.setFloat32(13, z.pan, true); }
          break;
        case 0x1F5: out.push(block(0x1F5, sname)); continue;
        case 0x1F6: out.push(block(0x1F6, 'D:\\' + name + '\\' + sname + '.wav')); continue;
        case 0x1F7:
          v.setUint32(0, frames, true); v.setUint32(4, 0, true); v.setUint32(8, ch, true); v.setUint32(12, stride(frames), true);
          v.setFloat32(16, z.sr, true); v.setUint32(20, z.loop, true); v.setUint32(24, z.loop ? ls : 0, true); v.setUint32(28, z.loop ? le : 0, true);
          if (p.length >= 40) v.setUint32(36, 16, true);
          break;
        case 0x1F8: {
          let cents = Math.round((z.semi + transpose) * 100 + z.fine), semi = Math.round(cents / 100);
          semi = clamp(semi, -96, 96); cents -= semi * 100;
          v.setInt8(4, semi); v.setInt8(5, clamp(cents, -100, 100)); p[6] = clamp(z.kt, 0, 100);
          break;
        }
        case 0x1FB:
          if (filt++ === 0 && p.length >= 12) { v.setUint32(0, z.filter.type, true); v.setFloat32(4, z.filter.cut, true); v.setFloat32(8, z.filter.res, true); }
          break;
        case 0x1FD: z.env.forEach((x, k) => v.setFloat32(k * 4, x, true)); break;
        case 0x0004:
          hasEnd = true;
          if (monolithic) out.push(audioBlock());
          break;
      }
      out.push(block(bl.tag, p));
    }
    if (!hasEnd) { if (monolithic) out.push(audioBlock()); out.push(block(4, new Uint8Array(0))); }
    parts.push(block(3, concat(out)));
    if (!monolithic) files.push([`${name}/${sname}.wav`, wav(z.audio.slice(0, ch), z.sr, z.loop ? { root: z.root, ls, le } : null)]);
  });
  for (const t of inst.tail || []) parts.push(block(t.tag, t.payload));
  parts.push(block(2, new Uint8Array(0)));
  const out = concat(parts), v = view(out);
  if (v.getUint32(0x24, true) === 1) v.setUint32(0x28, out.length - 48, true);
  const at = inst.preamble ? inst.countAt : 0x4A;
  if (at >= 0) v.setUint32(at, zs.length, true);
  return { dwp: out, files, name };
}
function defaultHead(name) {
  const h = [{ tag: 0x66, payload: enc(name) }, { tag: 0x67, payload: enc('') }, { tag: 0x68, payload: new Uint8Array(10) }];
  for (const [t, x] of TOP) h.push({ tag: t, payload: hexb(x) });
  for (let i = 0; i < 4; i++) h.push({ tag: 0x6D, payload: new Uint8Array(4) });
  for (let i = 0; i < 100; i++) { const s = new Uint8Array(13), v = view(s); v.setUint32(0, i, true); v.setFloat32(5, 1, true); h.push({ tag: 0x6E, payload: s }); }
  return h;
}
const clamp = (x, a, b) => Math.max(a, Math.min(b, Math.round(x)));
const safe = s => (s || '').replace(/[\\/:*?"<>|\0]/g, '_').trim().slice(0, 60);

/* Новая зона по шаблону: копируем «несущие» блоки из образца (или из шаблона) */
function newZone(like) {
  const z = parseZone(new Uint8Array(0));
  z.blocks = like && like.blocks.length ? like.blocks.map(b => ({ tag: b.tag, payload: b.payload.slice() })) : blocks(hexb(CONTAINER)).map(b => ({ tag: b.tag, payload: b.payload.slice() }));
  if (like) Object.assign(z, { env: like.env.slice(), filter: { ...like.filter }, gain: like.gain, pan: like.pan, kt: like.kt, loop: like.loop, semi: like.semi, fine: like.fine, sr: like.sr });
  else Object.assign(z, { env: [0, 1, 1, 0.18], filter: { type: 0, cut: 1, res: 0 }, gain: 1, pan: 0.5, kt: 100 });
  return z;
}

/* ---------- ZIP (чтение: stored и deflate; запись: stored) ---------- */
async function unzip(bytes) {
  const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes), v = view(b), out = [];
  let e = b.length - 22;
  while (e >= 0 && v.getUint32(e, true) !== 0x06054b50) e--;
  if (e < 0) throw new Error('ZIP повреждён');
  let o = v.getUint32(e + 16, true);
  const n = v.getUint16(e + 10, true);
  for (let i = 0; i < n; i++) {
    if (v.getUint32(o, true) !== 0x02014b50) break;
    const method = v.getUint16(o + 10, true), csize = v.getUint32(o + 20, true), nl = v.getUint16(o + 28, true), xl = v.getUint16(o + 30, true), cl = v.getUint16(o + 32, true), lo = v.getUint32(o + 42, true);
    const name = new TextDecoder().decode(b.subarray(o + 46, o + 46 + nl));
    o += 46 + nl + xl + cl;
    if (name.endsWith('/')) continue;
    const ds = lo + 30 + v.getUint16(lo + 26, true) + v.getUint16(lo + 28, true), raw = b.subarray(ds, ds + csize);
    let data;
    if (method === 0) data = raw.slice();
    else if (method === 8) data = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer());
    else continue;
    out.push({ name, data });
  }
  return out;
}
const CRC32 = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
const crc32 = d => { let c = 0xFFFFFFFF; for (let i = 0; i < d.length; i++) c = CRC32[(c ^ d[i]) & 255] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; };
function zip(files) {
  const parts = [], cd = [];
  let off = 0;
  for (const [name, data] of files) {
    const nb = enc(name), c = crc32(data), h = new Uint8Array(30 + nb.length), hv = view(h), d = new Uint8Array(46 + nb.length), dv = view(d);
    hv.setUint32(0, 0x04034b50, true); hv.setUint16(4, 20, true); hv.setUint16(6, 0x800, true); hv.setUint16(12, 33, true);
    hv.setUint32(14, c, true); hv.setUint32(18, data.length, true); hv.setUint32(22, data.length, true); hv.setUint16(26, nb.length, true); h.set(nb, 30);
    dv.setUint32(0, 0x02014b50, true); dv.setUint16(4, 20, true); dv.setUint16(6, 20, true); dv.setUint16(8, 0x800, true); dv.setUint16(14, 33, true);
    dv.setUint32(16, c, true); dv.setUint32(20, data.length, true); dv.setUint32(24, data.length, true); dv.setUint16(28, nb.length, true); dv.setUint32(42, off, true); d.set(nb, 46);
    parts.push(h, data); cd.push(d); off += h.length + data.length;
  }
  const cdb = concat(cd), end = new Uint8Array(22), ev = view(end);
  ev.setUint32(0, 0x06054b50, true); ev.setUint16(8, files.length, true); ev.setUint16(10, files.length, true); ev.setUint32(12, cdb.length, true); ev.setUint32(16, off, true);
  return concat([...parts, cdb, end]);
}

return { LOOP, parse, parseZone, decodePcm, cutGuard, parseWav, wav, flac, write, newZone, unzip, zip, concat, safe };
})();
if (typeof module !== 'undefined') module.exports = DW;
