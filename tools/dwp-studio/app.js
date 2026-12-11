'use strict';
/* DWP Studio: редактор программ DirectWave (.dwp) на телефоне. */
const $ = id => document.getElementById(id);
const NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
const nn = m => NAMES[((m % 12) + 12) % 12] + Math.floor(m / 12); // как в FL Studio: C5 = 60
const COLORS = ['#ffb020', '#3ee0c5', '#ff6b9a', '#8f9bff', '#9be15d', '#ff8a4c', '#5cc8ff', '#e48cff'];
const SR = 44100;
const tick = () => new Promise(r => setTimeout(r, 0));
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));

/* ---------- состояние ---------- */
let inst = null;          // { name, preamble, countAt, head, tail, zones, transpose, tune }
let sel = 0;              // выбранная зона
let scopeAll = true;      // применять ко всем зонам
let undo = [];
let kbLo = 48;
let fileName = '';

const msg = (t, err) => { const m = inst ? $('msg') : $('emptyMsg'); m.textContent = t; m.className = 'msg' + (err ? ' err' : ''); };
const Z = () => inst && inst.zones[sel];
const targets = () => scopeAll ? inst.zones : [Z()].filter(Boolean);
const hasAudio = z => z && z.audio && z.audio[0] && z.audio[0].length > 0;

function busy(on, text, frac) {
  $('busy').classList.toggle('show', !!on);
  if (text) $('busyText').textContent = text;
  $('busyBar').style.width = ((frac || 0) * 100) + '%';
}

/* ---------- отмена ---------- */
function snap() {
  return {
    name: inst.name, transpose: inst.transpose, tune: inst.tune, sel, letters: inst.letters ? inst.letters.map(l => ({ ...l })) : undefined, cur: inst.cur,
    zones: inst.zones.map(z => ({ ...z, env: z.env.slice(), filter: { ...z.filter } }))
  };
}
function pushUndo() {
  if (!inst) return;
  undo.push(snap());
  if (undo.length > 30) undo.shift();
  $('undoBtn').disabled = false;
}
function doUndo() {
  const s = undo.pop();
  if (!s) return;
  inst.name = s.name; inst.transpose = s.transpose; inst.tune = s.tune; inst.letters = s.letters; inst.cur = s.cur;
  inst.zones = s.zones.map(z => ({ ...z, env: z.env.slice(), filter: { ...z.filter } }));
  sel = Math.min(s.sel, inst.zones.length - 1);
  $('undoBtn').disabled = !undo.length;
  touched(); refresh();
  msg('Отменено.');
}

/* ---------- хранение последнего проекта ---------- */
let dbp = null, saveTimer = 0;
const idb = () => dbp || (dbp = new Promise((res, rej) => {
  const r = indexedDB.open('dwp-studio', 1);
  r.onupgradeneeded = () => r.result.createObjectStore('p');
  r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
}));
function touched() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    try {
      const db = await idb();
      const data = inst ? { ...inst, zones: inst.zones.map(z => ({ ...z })), fileName } : null;
      db.transaction('p', 'readwrite').objectStore('p').put(data, 'last');
    } catch (e) { /* без автосохранения тоже работает */ }
  }, 1200);
}
async function restore() {
  try {
    const db = await idb();
    const d = await new Promise(res => { const q = db.transaction('p').objectStore('p').get('last'); q.onsuccess = () => res(q.result); q.onerror = () => res(null); });
    if (inst || incoming) return; // уже открыли файл из другого приложения
    if (d && d.zones && d.zones.length) { fileName = d.fileName || ''; delete d.fileName; simpleLoop = !!d.loopOn; setInst(d, true); msg('Открыт прошлый проект. «Открыть» — взять другой файл.'); }
  } catch (e) { }
}

/* ---------- аудио: декодирование ---------- */
let AC = null, master = null;
function ac() {
  if (!AC) {
    AC = new (window.AudioContext || window.webkitAudioContext)({ latencyHint: 'interactive' });
    master = AC.createGain(); master.gain.value = 0.8;
    const comp = AC.createDynamicsCompressor(); comp.threshold.value = -6; comp.ratio.value = 8;
    master.connect(comp).connect(AC.destination);
  }
  if (AC.state === 'suspended') AC.resume();
  return AC;
}
async function decodeAt(bytes, sr) {
  const buf = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
  const oc = new OfflineAudioContext(1, 1, sr);
  const ab = await oc.decodeAudioData(buf);
  const chs = [];
  for (let c = 0; c < Math.min(2, ab.numberOfChannels); c++) chs.push(ab.getChannelData(c).slice());
  return chs;
}
async function decodeAny(bytes) {
  const w = DW.parseWav(bytes);
  if (w) return w;
  return { chs: await decodeAt(bytes, SR), sr: SR, loop: null, root: null };
}

/* ---------- открытие файлов ---------- */
async function openBytes(name, bytes) {
  const low = name.toLowerCase();
  busy(true, 'Открываю ' + name + '…');
  await tick();
  try {
    if (low.endsWith('.zip')) {
      const files = await DW.unzip(bytes);
      const d = files.find(f => f.name.toLowerCase().endsWith('.dwp'));
      if (!d) throw new Error('В ZIP нет файла .dwp');
      await openDwp(d.name.split('/').pop(), d.data, files);
    } else if (low.endsWith('.dwp') || (bytes[0] === 0x44 && bytes[1] === 0x77)) {
      await openDwp(name, bytes, []);
    } else {
      const a = await decodeAny(bytes);
      startFromSound(name, a);
    }
  } catch (e) {
    console.error(e);
    msg('Не открылось: ' + (e.message || e), true);
  }
  busy(false);
}

async function openDwp(name, bytes, extra) {
  const p = DW.parse(bytes);
  p.transpose = 0; p.tune = 0;
  let missing = 0;
  for (let i = 0; i < p.zones.length; i++) {
    const z = p.zones[i];
    busy(true, `Читаю звук ${i + 1} из ${p.zones.length}…`, i / p.zones.length);
    if (i % 4 === 0) await tick();
    try {
      if (z.raw && z.raw.kind === 'flac') z.audio = DW.cutGuard(await decodeAt(z.raw.data, z.sr), z.frames);
      else if (z.raw && z.raw.kind === 'pcm') z.audio = DW.decodePcm(z);
      else z.audio = await findExternal(z, extra);
    } catch (e) { console.warn('zone', i, e); z.audio = null; }
    z.raw = null;
    if (!hasAudio(z)) missing++;
    else if (z.audio.length > 1 && z.audio[0].length !== z.audio[1].length) z.audio = [z.audio[0]];
  }
  fileName = name;
  setInst(p);
  if (!p.zones.length) msg('В файле нет зон. Вставь свой звук справа — он станет зоной.');
  else if (missing) msg(`У ${missing} из ${p.zones.length} зон звук лежит отдельными WAV. Нажми «Зоны» → «Добавить WAV для зон без звука» и выбери их.`, true);
  else msg(`Открыт ${name}: ${p.zones.length} зон.`);
}

async function findExternal(z, files) {
  const want = (z.path.split(/[\\/]/).pop() || z.name + '.wav').toLowerCase();
  const alt = (z.name + '.wav').toLowerCase();
  const f = files.find(x => { const n = x.name.split('/').pop().toLowerCase(); return n === want || n === alt; });
  if (!f) return null;
  const a = await decodeAny(f.data);
  return resampleTo(a.chs, a.sr, z.sr);
}
function resampleTo(chs, from, to) {
  if (from === to) return chs;
  return chs.map(c => resample(c, from / to));
}

function startFromSound(name, a) {
  const z = DW.newZone(null);
  const base = DW.safe(name.replace(/\.[^.]+$/, '')) || 'MySound';
  z.audio = resampleTo(a.chs, a.sr, SR); z.sr = SR;
  trimLead(z);
  z.root = a.root ?? (detectNote(z.audio[0], z.sr) ?? 60);
  z.name = base; z.lo = 0; z.hi = 127;
  if (a.loop) { z.loop = 2; z.ls = Math.round(a.loop[0] * SR / a.sr); z.le = Math.round(a.loop[1] * SR / a.sr); }
  else { z.loop = 2; autoLoopZone(z, 20); }
  fileName = name;
  setInst({ name: base, preamble: null, countAt: 0x4A, head: null, tail: [], zones: [z], transpose: 0, tune: 0 });
  msg(`Звук стал инструментом: корневая нота ${nn(z.root)}, одна зона на всю клавиатуру. Хочешь отдельный сэмпл на каждую ноту — «Хроматика» → «Разложить».`);
}

function setInst(p, restored) {
  inst = p;
  inst.transpose = inst.transpose || 0; inst.tune = inst.tune || 0;
  sel = 0; undo = []; $('undoBtn').disabled = true;
  $('empty').hidden = true; $('ed').hidden = false;
  $('saveTop').disabled = false;
  const z = inst.zones.find(hasAudio);
  if (z) kbLo = clamp(Math.floor((z.root - 12) / 12) * 12, 0, 96);
  if (!restored) touched();
  buildKb(); refresh();
}

/* ---------- обработка сигнала ---------- */
function resample(x, ratio) {
  // ratio > 1 — быстрее и выше. Перед сжатием режем верх, чтобы не было «звона».
  let src = x;
  if (ratio > 1.02) { const fc = clamp(0.45 / ratio, 0.01, 0.49); src = lowpass(lowpass(x, fc), fc); }
  const n = Math.max(1, Math.floor(x.length / ratio)), out = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const p = i * ratio, k = Math.floor(p), t = p - k;
    const y0 = src[k - 1] ?? src[k] ?? 0, y1 = src[k] ?? 0, y2 = src[k + 1] ?? y1, y3 = src[k + 2] ?? y2;
    const c1 = 0.5 * (y2 - y0), c2 = y0 - 2.5 * y1 + 2 * y2 - 0.5 * y3, c3 = 0.5 * (y3 - y0) + 1.5 * (y1 - y2);
    out[i] = ((c3 * t + c2) * t + c1) * t + y1;
  }
  return out;
}
function biquad(x, b0, b1, b2, a1, a2) {
  const y = new Float32Array(x.length);
  let x1 = 0, x2 = 0, y1 = 0, y2 = 0;
  for (let i = 0; i < x.length; i++) { const v = b0 * x[i] + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2; x2 = x1; x1 = x[i]; y2 = y1; y1 = v; y[i] = v; }
  return y;
}
function lowpass(x, fc) { // fc — доля частоты дискретизации
  const w = 2 * Math.PI * fc, c = Math.cos(w), al = Math.sin(w) / (2 * 0.707), a0 = 1 + al;
  return biquad(x, (1 - c) / 2 / a0, (1 - c) / a0, (1 - c) / 2 / a0, -2 * c / a0, (1 - al) / a0);
}
function highShelf(x, sr, f, dB) {
  const A = 10 ** (dB / 40), w = 2 * Math.PI * f / sr, c = Math.cos(w), s = Math.sin(w), al = s / 2 * Math.SQRT2, sq = 2 * Math.sqrt(A) * al;
  const a0 = (A + 1) - (A - 1) * c + sq;
  return biquad(x, A * ((A + 1) + (A - 1) * c + sq) / a0, -2 * A * ((A - 1) + (A + 1) * c) / a0, A * ((A + 1) + (A - 1) * c - sq) / a0, 2 * ((A - 1) - (A + 1) * c) / a0, ((A + 1) - (A - 1) * c - sq) / a0);
}
const mono = chs => { if (chs.length === 1) return chs[0]; const o = new Float32Array(chs[0].length); for (let i = 0; i < o.length; i++) o[i] = (chs[0][i] + chs[1][i]) / 2; return o; };
function peakOf(chs) { let p = 0; for (const c of chs) for (let i = 0; i < c.length; i++) { const v = Math.abs(c[i]); if (v > p) p = v; } return p; }

/* Высота звука: YIN по нескольким окнам в громкой части. */
function detectHz(x, sr) {
  const W = 2048, minP = Math.floor(sr / 1500), maxP = Math.floor(sr / 50);
  if (x.length < W + maxP + 10) return null;
  const rms = (a, b) => { let s = 0; for (let i = a; i < b; i++) s += x[i] * x[i]; return Math.sqrt(s / (b - a)); };
  const hop = Math.max(512, Math.floor((x.length - W - maxP) / 24)), cand = [];
  let loud = 0;
  const pos = [];
  for (let s = 0; s + W + maxP < x.length; s += hop) { const r = rms(s, s + W); pos.push([s, r]); loud = Math.max(loud, r); }
  const d = new Float32Array(maxP + 1);
  for (const [s, r] of pos) {
    if (r < loud * 0.3) continue;
    for (let t = 1; t <= maxP; t++) { let sum = 0; for (let i = 0; i < W; i++) { const q = x[s + i] - x[s + i + t]; sum += q * q; } d[t] = sum; }
    let run = 0, best = -1;
    for (let t = 1; t <= maxP; t++) { run += d[t]; const n = d[t] * t / (run || 1); d[t] = n; }
    for (let t = minP; t < maxP; t++) if (d[t] < 0.15 && d[t] <= d[t + 1]) { best = t; break; }
    if (best < 0) { let m = Infinity; for (let t = minP; t < maxP; t++) if (d[t] < m) { m = d[t]; best = t; } if (m > 0.4) continue; }
    const a = d[best - 1] ?? d[best], b = d[best], c = d[best + 1] ?? d[best], den = a - 2 * b + c;
    cand.push(sr / (best + (den ? 0.5 * (a - c) / den : 0)));
  }
  if (!cand.length) return null;
  cand.sort((p, q) => p - q);
  return cand[cand.length >> 1];
}
function detectNote(x, sr) { const f = detectHz(x, sr); return f ? clamp(Math.round(69 + 12 * Math.log2(f / 440)), 0, 127) : null; }

function trimLead(z) {
  const x = mono(z.audio), p = peakOf([x]) || 1;
  let i = 0;
  while (i < x.length && Math.abs(x[i]) < p * 0.02) i++;
  i = Math.max(0, i - Math.round(z.sr * 0.004));
  let j = x.length - 1;
  while (j > i && Math.abs(x[j]) < p * 0.003) j--;
  j = Math.min(x.length, j + Math.round(z.sr * 0.02));
  if (i > 0 || j < x.length) {
    z.audio = z.audio.map(c => c.slice(i, j));
    z.ls = clamp(z.ls - i, 0, j - i); z.le = clamp(z.le - i, 0, j - i);
  }
}

/* Автолуп: конец — у затихания, начало — где волна совпадает лучше всего, затем сглаживание шва. */
function findLoop(x, sr) {
  const n = x.length;
  if (n < sr * 0.05) return [0, n];
  const W = 256, env = [], hop = 256;
  for (let i = 0; i + hop <= n; i += hop) { let s = 0; for (let k = 0; k < hop; k++) s += x[i + k] * x[i + k]; env.push(Math.sqrt(s / hop)); }
  const top = Math.max(...env) || 1;
  let a = env.findIndex(e => e >= top * 0.7); a = Math.max(0, a) * hop;
  let b = env.length - 1; while (b > 0 && env[b] < top * 0.35) b--; b = (b + 1) * hop;
  if (b - a < sr * 0.08) { a = Math.floor(n * 0.3); b = Math.floor(n * 0.92); }
  a = Math.max(a, Math.floor(sr * 0.03), W); b = Math.min(b, n - W - 1);
  if (b - a < 2 * W) return [Math.floor(n * 0.4), n - 1];
  const up = (from, to) => { const r = []; for (let i = Math.max(1, from); i < to; i++) if (x[i - 1] < 0 && x[i] >= 0) r.push(i); return r; };
  const ends = up(b - Math.floor(sr * 0.04), b);
  const le = ends.length ? ends[ends.length - 1] : b;
  const minLen = Math.floor(sr * 0.06);
  let starts = up(a, Math.max(a + 1, le - minLen));
  if (starts.length > 600) { const st = starts.length / 600; starts = Array.from({ length: 600 }, (_, i) => starts[Math.floor(i * st)]); }
  let best = starts[0] ?? a, bestC = Infinity;
  for (const s of starts) {
    let c = 0;
    for (let k = -W; k < W; k += 2) { const q = x[le + k] - x[s + k]; c += q * q; if (c > bestC) break; }
    c *= 1 - 0.15 * (le - s) / (le - a); // чуть предпочитаем длинные лупы
    if (c < bestC) { bestC = c; best = s; }
  }
  return [best, le];
}
function crossfade(z, ms) {
  const n = Math.min(Math.round(z.sr * ms / 1000), Math.floor((z.le - z.ls) / 2), z.ls);
  if (n < 8) return;
  z.audio = z.audio.map(c => {
    const o = c.slice();
    for (let i = 0; i < n; i++) { const t = i / n, p = z.le - n + i, q = z.ls - n + i; o[p] = c[p] * Math.cos(t * Math.PI / 2) + c[q] * Math.sin(t * Math.PI / 2); }
    return o;
  });
}
function autoLoopZone(z, ms) {
  if (!hasAudio(z)) return;
  const [ls, le] = findLoop(mono(z.audio), z.sr);
  z.ls = ls; z.le = le;
  if (!z.loop || z.loop === 1) z.loop = 2;
  crossfade(z, ms);
}

/* ---------- воспроизведение ---------- */
const knobSec = k => 9.07 * Math.pow(clamp(k, 0, 1), 3.96);
const cutHz = k => 45 * Math.pow(20000 / 45, clamp(k, 0, 1));
const bufCache = new WeakMap();
function zoneBuffer(z) {
  const key = z.audio[0], c = bufCache.get(key);
  const bounce = z.loop === 4 && z.le - z.ls > 8;
  const sig = `${z.loop}|${z.ls}|${z.le}|${z.audio.length}|${z.sr}`;
  if (c && c.sig === (bounce ? sig : 'plain' + z.audio.length + z.sr)) return c.buf;
  const len = z.audio[0].length, ext = bounce ? z.le - z.ls : 0;
  const buf = new AudioBuffer({ numberOfChannels: z.audio.length, length: Math.max(1, (bounce ? z.le : len) + ext), sampleRate: z.sr });
  z.audio.forEach((a, ch) => {
    if (!bounce) { buf.copyToChannel(a, ch); return; }
    const d = buf.getChannelData(ch);
    d.set(a.subarray(0, z.le));
    for (let i = 0; i < ext; i++) d[z.le + i] = a[z.le - 1 - i];
  });
  bufCache.set(key, { sig: bounce ? sig : 'plain' + z.audio.length + z.sr, buf });
  return buf;
}
function zoneRate(z, key) { return 2 ** (((key - z.root) * z.kt / 100 + z.semi + z.fine / 100 + inst.transpose + inst.tune / 100) / 12); }
function startZone(ctx, dest, z, key, t) {
  const src = ctx.createBufferSource();
  src.buffer = zoneBuffer(z);
  const rate = zoneRate(z, key);
  src.playbackRate.value = rate;
  const looping = (z.loop === 2 || z.loop === 3 || z.loop === 4) && z.le - z.ls > 8;
  if (looping) { src.loop = true; src.loopStart = z.ls / z.sr; src.loopEnd = (z.loop === 4 ? 2 * z.le - z.ls : z.le) / z.sr; }
  let node = src;
  if (z.filter.type >= 1 && z.filter.type <= 4) {
    const f = ctx.createBiquadFilter();
    f.type = ['', 'lowpass', 'highpass', 'bandpass', 'notch'][z.filter.type];
    f.frequency.value = cutHz(z.filter.cut); f.Q.value = 0.7 + z.filter.res * 14;
    node.connect(f); node = f;
  }
  const g = ctx.createGain(), peak = z.gain, [A, D, S] = z.env, at = knobSec(A);
  g.gain.setValueAtTime(at > 0.003 ? 0 : peak, t);
  if (at > 0.003) g.gain.linearRampToValueAtTime(peak, t + at);
  g.gain.setTargetAtTime(peak * S, t + at, Math.max(0.005, knobSec(D) / 4.6));
  node.connect(g);
  const p = ctx.createStereoPanner(); p.pan.value = clamp((z.pan - 0.5) * 2, -1, 1);
  g.connect(p).connect(dest);
  src.start(t);
  return { src, g, z, t0: t, rate, looping };
}
function stopVoice(v, t) {
  if (v.z.loop === 1) return; // one-shot звучит до конца
  if (v.z.loop === 3) v.src.loop = false; // «пока держишь»: доигрываем остаток
  const r = Math.max(0.01, knobSec(v.z.env[3]));
  const gp = v.g.gain;
  if (gp.cancelAndHoldAtTime) gp.cancelAndHoldAtTime(t); else { gp.cancelScheduledValues(t); gp.setValueAtTime(gp.value, t); }
  gp.setTargetAtTime(0, t, r / 4.6);
  try { v.src.stop(t + r + 0.05); } catch (e) { }
}
function zonesFor(key) {
  const zs = inst.zones.filter(z => hasAudio(z) && key >= z.lo && key <= z.hi);
  const byVel = zs.filter(z => 100 >= z.vlo && 100 <= z.vhi);
  return byVel.length ? byVel : zs.slice(0, 1);
}
const voices = new Map();
function noteOn(key) {
  if (!inst) return;
  const ctx = ac();
  noteOff(key, true);
  if (key >= 0) setNoteKey(key);
  const zs = zonesFor(key);
  const vs = zs.map(z => startZone(ctx, master, z, key, ctx.currentTime + 0.005));
  voices.set(key, vs);
  const i = inst.zones.indexOf(zs[0]);
  if (i >= 0 && i !== sel) { sel = i; refreshZone(); }
  markKeys(); playhead();
}
function noteOff(key, quick) {
  const vs = voices.get(key);
  if (!vs) return;
  voices.delete(key);
  const t = AC.currentTime;
  for (const v of vs) { if (quick) { v.g.gain.cancelScheduledValues(t); v.g.gain.setTargetAtTime(0, t, 0.01); try { v.src.stop(t + 0.06); } catch (e) { } } else stopVoice(v, t); }
  markKeys();
}
function allOff() { for (const k of [...voices.keys()]) noteOff(k); }

/* ---------- клавиатура ---------- */
const isBlack = m => [1, 3, 6, 8, 10].includes(m % 12);
let kbKeys = [], hold = false;
function kbSpan() { const w = $('kb').clientWidth || 360; return clamp(Math.round(w / 40), 7, 36); } // белых клавиш
function buildKb() {
  const kb = $('kb'), whites = kbSpan();
  kb.innerHTML = '';
  kbKeys = [];
  let m = kbLo, wi = 0;
  const W = 100 / whites;
  while (wi < whites && m <= 127) {
    const el = document.createElement('div');
    el.dataset.m = m;
    if (isBlack(m)) { el.className = 'key b'; el.style.left = (wi * W - W * 0.32) + '%'; el.style.width = (W * 0.64) + '%'; }
    else { el.className = 'key w'; el.style.left = (wi * W) + '%'; el.style.width = W + '%'; if (m % 12 === 0) el.innerHTML = `<span>${nn(m)}</span>`; wi++; }
    kb.appendChild(el); kbKeys.push(el); m++;
  }
  $('kbRange').textContent = `${nn(kbLo)} – ${nn(m - 1)}`;
  drawStrip(); markKeys();
}
function keyAt(x, y) {
  const el = document.elementFromPoint(x, y);
  return el && el.dataset && el.dataset.m !== undefined ? +el.dataset.m : null;
}
let grpKeys = new Set();
function markKeys() {
  grpKeys = new Set(inst ? groupFor(noteKey) : []);
  const z = Z();
  for (const el of kbKeys) {
    const m = +el.dataset.m;
    el.classList.toggle('on', voices.has(m));
    el.classList.toggle('tgt', m === noteKey);
    el.classList.toggle('grp', grpKeys.has(m) && m !== noteKey);
    el.classList.toggle('root', curL() ? curL().root === m : inst.zones.some(q => q.root === m && hasAudio(q)));
  }
}
const ptr = new Map();
$('kb').addEventListener('pointerdown', e => {
  e.preventDefault();
  const k = keyAt(e.clientX, e.clientY);
  if (k === null) return;
  $('kb').setPointerCapture?.(e.pointerId);
  if (hold && voices.has(k)) { noteOff(k); ptr.set(e.pointerId, null); return; }
  ptr.set(e.pointerId, k); noteOn(k);
});
$('kb').addEventListener('pointermove', e => {
  if (!ptr.has(e.pointerId) || hold) return;
  const k = keyAt(e.clientX, e.clientY), old = ptr.get(e.pointerId);
  if (k === null || k === old) return;
  if (old !== null) noteOff(old);
  ptr.set(e.pointerId, k); noteOn(k);
});
const up = e => { if (!ptr.has(e.pointerId)) return; const k = ptr.get(e.pointerId); ptr.delete(e.pointerId); if (k !== null && !hold) noteOff(k); };
$('kb').addEventListener('pointerup', up);
$('kb').addEventListener('pointercancel', up);
$('octDn').onclick = () => { kbLo = Math.max(0, kbLo - 12); buildKb(); };
$('octUp').onclick = () => { kbLo = Math.min(108, kbLo + 12); buildKb(); };
$('holdBtn').onclick = () => { hold = !hold; $('holdBtn').setAttribute('aria-pressed', hold); $('holdBtn').classList.toggle('on', hold); if (!hold) allOff(); };
const PCKEYS = 'awsedftgyhujkolp;';
const downKeys = new Set();
document.addEventListener('keydown', e => {
  if (!inst || e.target.closest('input,select,textarea') || e.ctrlKey || e.metaKey) return;
  if (e.key === 'z' && !e.repeat) { kbLo = Math.max(0, kbLo - 12); buildKb(); return; }
  if (e.key === 'x' && !e.repeat) { kbLo = Math.min(108, kbLo + 12); buildKb(); return; }
  const i = PCKEYS.indexOf(e.key.toLowerCase());
  if (i < 0 || e.repeat) return;
  const m = kbLo + 12 + i; downKeys.add(e.key.toLowerCase()); noteOn(m);
});
document.addEventListener('keyup', e => { const i = PCKEYS.indexOf(e.key.toLowerCase()); if (i >= 0 && inst) { downKeys.delete(e.key.toLowerCase()); noteOff(kbLo + 12 + i); } });

/* карта зон над клавишами */
function drawStrip() {
  const cv = $('strip'), W = cv.clientWidth, H = cv.clientHeight, dpr = devicePixelRatio || 1;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, H);
  if (!inst || !kbKeys.length) return;
  const rect = $('kb').getBoundingClientRect();
  const geo = m => { const el = kbKeys[m - kbLo]; if (!el) return null; const r = el.getBoundingClientRect(); return [r.left - rect.left, r.width]; };
  const lanes = [];
  inst.zones.forEach((z, i) => {
    let lane = 0;
    while ((lanes[lane] || []).some(([a, b]) => !(z.hi < a || z.lo > b))) lane++;
    (lanes[lane] = lanes[lane] || []).push([z.lo, z.hi]);
    const nL = 3, h = (H - 4) / nL, y = 2 + (lane % nL) * h;
    const a = Math.max(z.lo, kbLo), b = Math.min(z.hi, kbLo + kbKeys.length - 1);
    if (a > b) return;
    const ga = geo(a), gb = geo(b);
    if (!ga || !gb) return;
    g.globalAlpha = hasAudio(z) ? (i === sel ? 1 : 0.55) : 0.2;
    g.fillStyle = COLORS[i % COLORS.length];
    g.fillRect(ga[0] + 1, y, gb[0] + gb[1] - ga[0] - 2, h - 2);
    const r = geo(z.root);
    if (r) { g.globalAlpha = 1; g.fillStyle = '#0b0c0f'; g.beginPath(); g.arc(r[0] + r[1] / 2, y + h / 2 - 1, Math.min(4, h / 2 - 1), 0, 7); g.fill(); }
  });
  g.globalAlpha = 1;
}
$('strip').addEventListener('pointerdown', e => {
  if (!inst) return;
  const rect = $('kb').getBoundingClientRect();
  const el = kbKeys.find(k => { const r = k.getBoundingClientRect(); return e.clientX >= r.left && e.clientX < r.right && k.classList.contains('w'); }) || null;
  if (!el) return;
  const m = +el.dataset.m, i = inst.zones.findIndex(z => m >= z.lo && m <= z.hi);
  if (i >= 0) { sel = i; refreshZone(); }
  void rect;
});

/* ---------- волна и луп ---------- */
let drag = null, phRaf = 0;
function drawWave() {
  const cv = $('wave'), W = cv.clientWidth, H = cv.clientHeight, dpr = devicePixelRatio || 1;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, H);
  const z = Z();
  if (!hasAudio(z)) { g.fillStyle = '#a3a8b6'; g.font = '13px system-ui'; g.fillText('У этой зоны нет звука', 10, H / 2); drawSeam(); return; }
  const x = z.audio, n = x[0].length, mid = H / 2, amp = H * 0.45 / Math.max(0.05, peakOf([x[0]]));
  const X = i => i / n * W;
  if (z.loop) { g.fillStyle = '#3ee0c522'; g.fillRect(X(z.ls), 0, X(z.le) - X(z.ls), H); }
  g.fillStyle = '#ffb020';
  const per = n / W;
  for (let px = 0; px < W; px++) {
    let lo = 1, hi = -1;
    const a = Math.floor(px * per), b = Math.min(n, Math.floor((px + 1) * per) + 1);
    for (let c = 0; c < x.length; c++) for (let i = a; i < b; i += Math.max(1, Math.floor((b - a) / 64))) { const v = x[c][i]; if (v < lo) lo = v; if (v > hi) hi = v; }
    if (hi >= lo) g.fillRect(px, mid - hi * amp, 1, Math.max(1, (hi - lo) * amp));
  }
  if (z.loop) {
    g.strokeStyle = '#3ee0c5'; g.lineWidth = 2;
    for (const m of [z.ls, z.le]) { g.beginPath(); g.moveTo(X(m), 0); g.lineTo(X(m), H); g.stroke(); }
    g.fillStyle = '#3ee0c5';
    for (const m of [z.ls, z.le]) { g.beginPath(); g.arc(X(m), H - 12, 7, 0, 7); g.fill(); }
  }
  $('waveTag').textContent = `${(n / z.sr).toFixed(2)} с · ${z.sr} Гц · ${z.audio.length === 2 ? 'стерео' : 'моно'}` + (z.loop ? ' · тяни бирюзовые метки' : '');
  drawSeam();
}
function drawSeam() {
  const cv = $('seam'), W = cv.clientWidth, H = cv.clientHeight, dpr = devicePixelRatio || 1;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, H);
  const z = Z();
  if (!hasAudio(z) || !z.loop || z.le - z.ls < 8) return;
  const x = z.audio[0], half = Math.min(600, z.le - z.ls), mid = H / 2, amp = H * 0.45 / Math.max(0.05, peakOf([x]));
  g.strokeStyle = '#ffb020'; g.lineWidth = 1.5; g.beginPath();
  for (let i = 0; i < 2 * half; i++) {
    const idx = i < half ? z.le - half + i : z.ls + (i - half);
    const y = mid - (x[idx] || 0) * amp, px = i / (2 * half) * W;
    i ? g.lineTo(px, y) : g.moveTo(px, y);
  }
  g.stroke();
  g.strokeStyle = '#3ee0c5'; g.beginPath(); g.moveTo(W / 2, 0); g.lineTo(W / 2, H); g.stroke();
}
function playhead() {
  cancelAnimationFrame(phRaf);
  const step = () => {
    const z = Z(), vs = [...voices.values()].flat().filter(v => v.z === z);
    drawWave();
    if (!vs.length || !hasAudio(z)) return;
    const v = vs[vs.length - 1], cv = $('wave'), g = cv.getContext('2d'), W = cv.clientWidth, H = cv.clientHeight;
    let p = (AC.currentTime - v.t0) * v.rate * z.sr;
    if (v.looping && p > z.le) { const L = z.le - z.ls; p = z.loop === 4 ? (() => { const q = (p - z.ls) % (2 * L); return q < L ? z.ls + q : z.le - (q - L); })() : z.ls + (p - z.ls) % L; }
    if (p < z.audio[0].length) { g.fillStyle = '#ffffff'; g.fillRect(p / z.audio[0].length * W - 1, 0, 2, H); }
    phRaf = requestAnimationFrame(step);
  };
  phRaf = requestAnimationFrame(step);
}
$('waveBox').addEventListener('pointerdown', e => {
  const z = Z();
  if (!hasAudio(z) || !z.loop) return;
  const r = $('wave').getBoundingClientRect(), n = z.audio[0].length, px = e.clientX - r.left;
  const dS = Math.abs(px - z.ls / n * r.width), dE = Math.abs(px - z.le / n * r.width);
  if (Math.min(dS, dE) > 30) return;
  pushUndo();
  drag = dS < dE ? 'ls' : 'le';
  $('waveBox').setPointerCapture(e.pointerId);
});
$('waveBox').addEventListener('pointermove', e => {
  if (!drag) return;
  const z = Z(), r = $('wave').getBoundingClientRect(), n = z.audio[0].length;
  let v = Math.round(clamp((e.clientX - r.left) / r.width, 0, 1) * n);
  // прилипание к переходу через ноль вверх — шов тише
  const x = z.audio[0];
  for (let d = 0; d < 400; d++) { if (x[v + d - 1] < 0 && x[v + d] >= 0) { v += d; break; } if (x[v - d - 1] < 0 && x[v - d] >= 0) { v -= d; break; } }
  if (drag === 'ls') z.ls = clamp(v, 0, z.le - 16); else z.le = clamp(v, z.ls + 16, n);
  fillLoop(); drawWave();
});
const endDrag = () => { if (drag) { drag = null; touched(); } };
$('waveBox').addEventListener('pointerup', endDrag);
$('waveBox').addEventListener('pointercancel', endDrag);

/* ---------- элементы управления ---------- */
function noteOptions(sel_, lo = 0, hi = 127) {
  return Array.from({ length: hi - lo + 1 }, (_, i) => `<option value="${i + lo}">${nn(i + lo)} (${i + lo})</option>`).join('');
}
for (const id of ['root', 'lo', 'hi', 'insRoot', 'chLo', 'chHi']) $(id).innerHTML = noteOptions();
$('chLo').value = 48; $('chHi').value = 84; $('insRoot').value = 60;

const fmtSec = s => s < 1 ? Math.round(s * 1000) + ' мс' : s.toFixed(2) + ' с';
function refreshCtl() {
  const z = Z();
  if (!z) return;
  const semi = scopeAll ? inst.transpose : z.semi, fine = scopeAll ? inst.tune : z.fine;
  $('semi').value = semi; $('v_semi').textContent = (semi > 0 ? '+' : '') + semi;
  $('fine').value = fine; $('v_fine').textContent = (fine > 0 ? '+' : '') + fine;
  const db = z.gain > 0 ? 20 * Math.log10(z.gain) : -60;
  $('gain').value = clamp(db, -30, 12); $('v_gain').textContent = (db > 0 ? '+' : '') + db.toFixed(1) + ' дБ';
  const pan = Math.round((z.pan - 0.5) * 100);
  $('pan').value = pan; $('v_pan').textContent = pan === 0 ? 'центр' : pan < 0 ? `${-pan} L` : `${pan} R`;
  $('root').value = z.root; $('lo').value = z.lo; $('hi').value = z.hi; $('kt').value = z.kt;
  $('pitchSum').textContent = (inst.transpose || inst.tune) ? `весь инструмент ${inst.transpose > 0 ? '+' : ''}${inst.transpose} пт ${inst.tune ? inst.tune + ' ц' : ''}` : '';
  $('loopMode').value = z.loop;
  fillLoop();
  const [A, D, S, R] = z.env;
  $('ea').value = A; $('v_ea').textContent = fmtSec(knobSec(A));
  $('ed').value = D; $('v_ed').textContent = fmtSec(knobSec(D));
  $('es').value = S; $('v_es').textContent = Math.round(S * 100) + '%';
  $('er').value = R; $('v_er').textContent = fmtSec(knobSec(R));
  $('ftype').value = z.filter.type <= 4 ? z.filter.type : 0;
  $('fcut').value = z.filter.cut; const hz = cutHz(z.filter.cut); $('v_fcut').textContent = hz < 1000 ? Math.round(hz) + ' Гц' : (hz / 1000).toFixed(1) + ' кГц';
  $('fres').value = z.filter.res; $('v_fres').textContent = Math.round(z.filter.res * 100) + '%';
  $('zoneOnly').style.opacity = '1';
}
function fillLoop() {
  const z = Z();
  $('ls').value = z.ls; $('le').value = z.le;
  $('loopSum').textContent = z.loop && hasAudio(z) ? `${(z.ls / z.sr).toFixed(3)}–${(z.le / z.sr).toFixed(3)} с` : 'выкл';
}
function refreshZone() {
  const z = Z();
  if (!z) { $('zName').textContent = 'Нет зон'; drawWave(); return; }
  $('zName').innerHTML = '';
  $('zName').append(document.createTextNode(z.name || 'Зона ' + (sel + 1)));
  const s = document.createElement('small');
  s.textContent = `${sel + 1}/${inst.zones.length} · корень ${nn(z.root)} · ${nn(z.lo)}–${nn(z.hi)}`;
  $('zName').append(s);
  refreshCtl(); drawWave(); drawStrip(); markKeys(); listZones();
}
function refresh() {
  $('fname').textContent = fileName || inst.name;
  $('instName').value = inst.name;
  $('zCount').textContent = `${inst.zones.length} шт.`;
  sel = clamp(sel, 0, Math.max(0, inst.zones.length - 1));
  refreshZone();
  const own = !!(inst.letters && inst.letters.length);
  $('lettersBlock').hidden = !own && !!inst.zones.length;
  $('saveMix').hidden = !own; $('simpleSave').className = own ? '' : 'main';
  if (!own) $('simpleSave').textContent = 'Сохранить .dwp';
  $('pitchOn').setAttribute('aria-pressed', pitchOn()); $('pitchOff').setAttribute('aria-pressed', !pitchOn());
  $('loopOff').setAttribute('aria-pressed', !simpleLoop); $('loopOn').setAttribute('aria-pressed', simpleLoop);
  setNoteKey(noteKey);
  showLetters();
  if (!own) $('simpleInfo').innerHTML = inst.zones.length ? `Открыт <b>${esc(fileName || inst.name)}</b> (${inst.zones.length} зон). Нажимай клавиши, чтобы слушать.` : 'Нажми «+ голос», чтобы записать.';
  if (!inst.letters && !$('simpleInfo').innerHTML) $('simpleInfo').textContent = inst.zones.length > 1 ? `Открыто ${inst.zones.length} зон. Жми клавиши. «Перезаписать ноту» поставит твою ноту во все зоны с нужной высотой.` : 'Жми клавиши — тон меняется сам.';
}
function listZones() {
  const box = $('zlist');
  box.innerHTML = '';
  inst.zones.forEach((z, i) => {
    const d = document.createElement('div');
    d.className = 'zi' + (i === sel ? ' sel' : '');
    d.innerHTML = `<i style="background:${COLORS[i % COLORS.length]}"></i><span class="n"></span><span class="r">${nn(z.lo)}–${nn(z.hi)} · ${nn(z.root)}${hasAudio(z) ? '' : ' · нет звука'}</span>`;
    d.querySelector('.n').textContent = z.name || 'Зона ' + (i + 1);
    d.onclick = () => { sel = i; refreshZone(); };
    box.appendChild(d);
  });
}

/* слайдеры: первое движение — точка отмены */
let editing = false;
function bind(id, fn) {
  const el = $(id);
  el.addEventListener('input', () => { if (!inst || !Z()) return; if (!editing) { pushUndo(); editing = true; } fn(+el.value); refreshCtl(); drawStrip(); markKeys(); touched(); });
  el.addEventListener('change', () => { editing = false; if (el.tagName === 'SELECT' || el.type === 'number') refreshZone(); });
}
bind('semi', v => { if (scopeAll) inst.transpose = v; else Z().semi = v; });
bind('fine', v => { if (scopeAll) inst.tune = v; else Z().fine = v; });
bind('gain', v => {
  const z = Z(), now = z.gain > 0 ? 20 * Math.log10(z.gain) : -60, d = v - now;
  for (const t of targets()) t.gain = clamp(t.gain * 10 ** (d / 20), 0, 8);
});
bind('pan', v => { for (const t of targets()) t.pan = 0.5 + v / 100; });
bind('root', v => { Z().root = v; });
bind('lo', v => { const z = Z(); z.lo = v; if (z.hi < v) z.hi = v; });
bind('hi', v => { const z = Z(); z.hi = v; if (z.lo > v) z.lo = v; });
bind('kt', v => { for (const t of targets()) t.kt = clamp(Math.round(v), 0, 100); });
bind('loopMode', v => {
  for (const t of targets()) { t.loop = v; if (v && v !== 1 && hasAudio(t) && t.le - t.ls < 16) autoLoopZone(t, +$('xf').value); }
  drawWave();
});
bind('ls', v => { const z = Z(); z.ls = clamp(Math.round(v), 0, Math.max(0, z.le - 16)); drawWave(); });
bind('le', v => { const z = Z(); z.le = clamp(Math.round(v), z.ls + 16, hasAudio(z) ? z.audio[0].length : v); drawWave(); });
['ea', 'ed', 'es', 'er'].forEach((id, k) => bind(id, v => { for (const t of targets()) t.env[k] = v; }));
bind('ftype', v => { for (const t of targets()) t.filter.type = v; });
bind('fcut', v => { for (const t of targets()) t.filter.cut = v; });
bind('fres', v => { for (const t of targets()) t.filter.res = v; });
$('xf').addEventListener('input', () => { $('v_xf').textContent = $('xf').value + ' мс'; });
$('drive').addEventListener('input', () => { $('v_drive').textContent = $('drive').value + '%'; });
$('bright').addEventListener('input', () => { const v = +$('bright').value; $('v_bright').textContent = (v > 0 ? '+' : '') + v + ' дБ'; });

function setScope(all) {
  scopeAll = all;
  $('scAll').setAttribute('aria-pressed', all); $('scOne').setAttribute('aria-pressed', !all);
  refreshCtl();
}
$('scAll').onclick = () => setScope(true);
$('scOne').onclick = () => setScope(false);
$('zPrev').onclick = () => { if (!inst.zones.length) return; sel = (sel - 1 + inst.zones.length) % inst.zones.length; refreshZone(); };
$('zNext').onclick = () => { if (!inst.zones.length) return; sel = (sel + 1) % inst.zones.length; refreshZone(); };
$('zPlay').onclick = () => {
  const z = Z();
  if (!hasAudio(z)) return;
  const ctx = ac(), v = startZone(ctx, master, { ...z, loop: 0 }, z.root, ctx.currentTime + 0.01);
  v.z = z; voices.set(-1, [v]); playhead();
  setTimeout(() => { if (voices.get(-1) && voices.get(-1)[0] === v) voices.delete(-1); }, z.audio[0].length / z.sr * 1000 / v.rate + 100);
};
function shift(d) {
  pushUndo();
  if (scopeAll) inst.transpose = clamp(inst.transpose + d, -48, 48); else Z().semi = clamp(Z().semi + d, -48, 48);
  refreshCtl(); touched();
}
$('octM').onclick = () => shift(-12);
$('octP').onclick = () => shift(12);
$('pitchReset').onclick = () => { pushUndo(); if (scopeAll) { inst.transpose = 0; inst.tune = 0; } else { Z().semi = 0; Z().fine = 0; } refreshCtl(); touched(); };
$('detectRoot').onclick = () => {
  const z = Z();
  if (!hasAudio(z)) return;
  const f = detectHz(mono(z.audio), z.sr);
  if (!f) { $('detectMsg').textContent = 'Не слышу ровной ноты.'; return; }
  const m = 69 + 12 * Math.log2(f / 440), r = clamp(Math.round(m), 0, 127), c = Math.round((m - r) * 100);
  pushUndo(); z.root = r; z.fine = clamp(-c, -100, 100);
  $('detectMsg').textContent = `${f.toFixed(1)} Гц = ${nn(r)}${c ? (c > 0 ? ' +' : ' ') + c + ' ц (подстроил центы)' : ''}`;
  refreshZone(); touched();
};

/* луп */
$('autoLoop').onclick = () => {
  pushUndo();
  for (const z of targets()) autoLoopZone(z, +$('xf').value);
  refreshZone(); touched();
  msg(scopeAll ? 'Автолуп во всех зонах.' : 'Автолуп в этой зоне.');
};
$('loopAll').onclick = () => { pushUndo(); for (const z of targets()) if (hasAudio(z)) { z.ls = 0; z.le = z.audio[0].length; if (!z.loop || z.loop === 1) z.loop = 2; } refreshZone(); touched(); };
$('loopTail').onclick = () => {
  pushUndo();
  for (const z of targets()) if (hasAudio(z)) {
    const n = z.audio[0].length; z.le = Math.floor(n * 0.97); z.ls = Math.floor(n * 0.75);
    if (!z.loop || z.loop === 1) z.loop = 2;
    crossfade(z, +$('xf').value);
  }
  refreshZone(); touched();
};

/* обработка */
function fx(kind) {
  const zs = targets().filter(hasAudio);
  if (!zs.length) return;
  pushUndo();
  for (const z of zs) {
    if (kind === 'norm') { const p = peakOf(z.audio); if (p > 0) z.audio = z.audio.map(c => c.map(v => v * 0.98 / p)); }
    if (kind === 'rev') {
      const n = z.audio[0].length;
      z.audio = z.audio.map(c => c.slice().reverse());
      const ls = n - z.le, le = n - z.ls; z.ls = ls; z.le = le;
    }
    if (kind === 'trim') trimLead(z);
    if (kind === 'fadeout') { const n = z.audio[0].length, f = Math.floor(n * 0.3); z.audio = z.audio.map(c => { const o = c.slice(); for (let i = 0; i < f; i++) o[n - f + i] *= (1 - i / f) ** 2; return o; }); if (z.loop === 2 || z.loop === 4) z.loop = 0; }
    if (kind === 'mono') z.audio = [mono(z.audio)];
    if (kind === 'drive') { const k = +$('drive').value / 100 * 12 + 1, n = Math.tanh(k); z.audio = z.audio.map(c => c.map(v => Math.tanh(v * k) / n * 0.9)); }
    if (kind === 'bright') { const dB = +$('bright').value; z.audio = z.audio.map(c => highShelf(c, z.sr, 2500, dB)); const p = peakOf(z.audio); if (p > 0.99) z.audio = z.audio.map(c => c.map(v => v * 0.98 / p)); }
    if (kind === 'crush') { const st = 1 / 128, hold = Math.max(1, Math.round(z.sr / 11025)); z.audio = z.audio.map(c => { const o = new Float32Array(c.length); for (let i = 0; i < c.length; i++) o[i] = Math.round(c[i - (i % hold)] / st) * st; return o; }); }
  }
  refreshZone(); touched();
  msg(`Готово (${zs.length === 1 ? 'одна зона' : zs.length + ' зон'}).`);
}
document.querySelectorAll('[data-fx]').forEach(b => b.onclick = () => fx(b.dataset.fx));

/* ---------- вставка звука ---------- */
let ins = null, recState = null;
async function loadIns(name, bytes) {
  try {
    const a = await decodeAny(bytes);
    setIns(name, resampleTo(a.chs, a.sr, SR), a.root);
  } catch (e) { msg('Не получилось прочитать звук: ' + (e.message || e), true); }
}
function setIns(name, chs, root) {
  ins = { name, chs };
  const n = detectNote(mono(chs), SR);
  const r = root ?? n ?? (Z() ? Z().root : 60);
  $('insRoot').value = r;
  $('insInfo').textContent = `${name}: ${(chs[0].length / SR).toFixed(2)} с. ${n !== null ? 'Похоже на ноту ' + nn(n) + '.' : 'Ровную ноту не нашёл — выбери вручную.'}`;
  $('insGo').disabled = !inst; $('insPlay').disabled = false;
}
$('insFile').onclick = () => $('fileIns').click();
$('fileIns').onchange = async e => { const f = e.target.files[0]; e.target.value = ''; if (f) await loadIns(f.name, new Uint8Array(await f.arrayBuffer())); };
$('insPlay').onclick = () => {
  if (!ins) return;
  const ctx = ac(), s = ctx.createBufferSource(), b = new AudioBuffer({ numberOfChannels: ins.chs.length, length: ins.chs[0].length, sampleRate: SR });
  ins.chs.forEach((c, i) => b.copyToChannel(c, i)); s.buffer = b; s.connect(master); s.start();
};
$('insRec').onclick = async () => {
  if (recState) { recState.rec.stop(); return; }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
    const rec = new MediaRecorder(stream), parts = [];
    rec.ondataavailable = e => e.data.size && parts.push(e.data);
    rec.onstop = async () => {
      stream.getTracks().forEach(t => t.stop());
      clearInterval(recState.timer); recState = null;
      $('insRec').textContent = '● Записать'; $('insRec').classList.remove('rec');
      const bytes = new Uint8Array(await new Blob(parts).arrayBuffer());
      try {
        const chs = await decodeAt(bytes, SR);
        const z = { audio: [mono(chs)], sr: SR, ls: 0, le: 0 };
        trimLead(z);
        setIns('Запись', z.audio, null);
      } catch (e) { msg('Запись не прочиталась: ' + (e.message || e), true); }
    };
    rec.start();
    const t0 = Date.now();
    recState = { rec, timer: setInterval(() => { $('insRec').textContent = `■ Стоп ${((Date.now() - t0) / 1000).toFixed(1)} с`; }, 100) };
    $('insRec').classList.add('rec'); $('insRec').textContent = '■ Стоп';
  } catch (e) { msg('Нет доступа к микрофону: ' + (e.message || e), true); }
};

async function insertSound() {
  if (!ins || !inst) return;
  const to = document.querySelector('input[name=insTo]:checked').value;
  const srcRoot = +$('insRoot').value, wantLoop = $('insLoop').checked, xf = +$('xf').value;
  const base = { audio: ins.chs.map(c => c.slice()), sr: SR, ls: 0, le: 0, loop: 0 };
  if ($('insTrim').value === '1') trimLead(base);
  let L = null;
  if (wantLoop) { L = findLoop(mono(base.audio), SR); base.ls = L[0]; base.le = L[1]; crossfade(base, xf); }
  pushUndo();
  const fill = (z, ratio, root) => {
    z.audio = ratio === 1 ? base.audio.map(c => c.slice()) : base.audio.map(c => resample(c, ratio));
    z.sr = SR; z.root = root;
    const n = z.audio[0].length;
    if (wantLoop) { z.ls = clamp(Math.round(base.ls / ratio), 0, n); z.le = clamp(Math.round(base.le / ratio), z.ls, n); if (!z.loop || z.loop === 1) z.loop = 2; }
    else { z.loop = 0; z.ls = 0; z.le = 0; }
  };
  const nice = DW.safe(ins.name.replace(/\.[^.]+$/, '')) || 'Sound';
  if (to === 'new' || !inst.zones.length) {
    const z = DW.newZone(Z() || null);
    fill(z, 1, srcRoot); z.lo = 0; z.hi = 127; z.semi = 0; z.fine = 0; z.name = nice;
    inst.zones.push(z); sel = inst.zones.length - 1;
    msg(`Добавлена зона «${nice}» на всю клавиатуру.`);
  } else if (to === 'one') {
    const z = Z();
    // в этой зоне звук сразу настраиваем на её корневую ноту
    fill(z, 2 ** ((z.root - srcRoot) / 12), z.root);
    msg(`Звук вставлен в зону ${z.name || sel + 1} и подстроен под ${nn(z.root)}.`);
  } else {
    busy(true, 'Подстраиваю звук под каждую ноту…');
    for (let i = 0; i < inst.zones.length; i++) {
      const z = inst.zones[i];
      busy(true, `Зона ${i + 1} из ${inst.zones.length}…`, i / inst.zones.length);
      if (i % 3 === 0) await tick();
      fill(z, 2 ** ((z.root - srcRoot) / 12), z.root);
    }
    busy(false);
    msg(`Звук вставлен во все ${inst.zones.length} зон, каждая подстроена под свою ноту.`);
  }
  touched(); refresh();
}
$('insGo').onclick = () => insertSound();

/* ---------- хроматика ---------- */
$('chBuild').onclick = async () => {
  const z = Z();
  if (!hasAudio(z)) return;
  let lo = +$('chLo').value, hi = +$('chHi').value;
  if (lo > hi) [lo, hi] = [hi, lo];
  const step = +$('chStep').value, notes = [];
  for (let m = lo; m <= hi; m += step) notes.push(m);
  if (notes.length > 128) return;
  pushUndo();
  const made = [];
  for (let i = 0; i < notes.length; i++) {
    const m = notes[i];
    busy(true, `Нота ${nn(m)} (${i + 1} из ${notes.length})…`, i / notes.length);
    if (i % 3 === 0) await tick();
    const ratio = 2 ** ((m - z.root) / 12), nz = DW.newZone(z);
    nz.audio = z.audio.map(c => resample(c, ratio)); nz.sr = z.sr;
    const n = nz.audio[0].length;
    nz.ls = clamp(Math.round(z.ls / ratio), 0, n); nz.le = clamp(Math.round(z.le / ratio), nz.ls, n);
    nz.root = m;
    nz.lo = i === 0 ? 0 : m;
    nz.hi = i === notes.length - 1 ? 127 : m + Math.ceil(step / 2) - 1;
    nz.name = `${(z.name || inst.name).replace(/_[A-G]#?-?\d+$/, '')}_${nn(m).replace('#', 's')}`;
    made.push(nz);
  }
  for (let i = 1; i < made.length; i++) made[i].lo = made[i - 1].hi + 1;
  busy(false);
  inst.zones = made; sel = 0;
  touched(); refresh();
  msg(`Хроматика готова: ${made.length} нот от ${nn(lo)} до ${nn(hi)}, у каждой свой сэмпл и луп.`);
};
$('chOne').onclick = () => {
  const z = Z();
  if (!hasAudio(z)) return;
  pushUndo();
  z.lo = 0; z.hi = 127; inst.zones = [z]; sel = 0;
  touched(); refresh();
  msg('Оставлена одна зона на всю клавиатуру: DirectWave сам растянет её по высоте.');
};
$('chFill').onclick = () => {
  if (!inst.zones.length) return;
  pushUndo();
  const zs = inst.zones.filter(hasAudio).sort((a, b) => a.root - b.root);
  // слои по velocity не трогаем: закрываем дыры по корневым нотам
  const roots = [...new Set(zs.map(z => z.root))];
  for (const z of zs) {
    const i = roots.indexOf(z.root);
    z.lo = i === 0 ? 0 : Math.floor((roots[i - 1] + z.root) / 2) + 1;
    z.hi = i === roots.length - 1 ? 127 : Math.floor((z.root + roots[i + 1]) / 2);
  }
  touched(); refresh();
  msg('Диапазоны зон сомкнуты: каждая клавиша звучит.');
};
async function renderChromatic() {
  let lo = +$('chLo').value, hi = +$('chHi').value;
  if (lo > hi) [lo, hi] = [hi, lo];
  const dur = clamp(+$('chDur').value || 0.6, 0.1, 10), gap = 0.15, slot = dur + gap, n = hi - lo + 1;
  const tail = Math.max(...inst.zones.map(z => knobSec(z.env[3]))) + 0.1;
  const oc = new OfflineAudioContext(2, Math.ceil((n * slot + tail) * SR), SR);
  for (let i = 0; i < n; i++) {
    const t = i * slot;
    for (const z of zonesFor(lo + i)) { const v = startZone(oc, oc.destination, z, lo + i, t); stopVoice(v, t + dur); }
  }
  return { buf: await oc.startRendering(), lo, hi };
}
$('chPlay').onclick = async () => {
  if (!inst.zones.some(hasAudio)) return;
  busy(true, 'Собираю хроматику…'); await tick();
  const { buf } = await renderChromatic();
  busy(false);
  const ctx = ac(), s = ctx.createBufferSource(); s.buffer = buf; s.connect(master); s.start();
};
$('chWav').onclick = async () => {
  if (!inst.zones.some(hasAudio)) return;
  busy(true, 'Собираю хроматику…'); await tick();
  const { buf, lo, hi } = await renderChromatic();
  const w = DW.wav([buf.getChannelData(0), buf.getChannelData(1)], SR, null);
  busy(false);
  await saveFile(`${DW.safe(inst.name) || 'Instrument'}_chromatic_${nn(lo).replace('#', 's')}-${nn(hi).replace('#', 's')}.wav`, w, false);
};

/* ---------- зоны ---------- */
$('zDup').onclick = () => {
  const z = Z();
  if (!z) return;
  pushUndo();
  const c = DW.newZone(z);
  Object.assign(c, { audio: z.audio, root: z.root, lo: z.lo, hi: z.hi, vlo: z.vlo, vhi: z.vhi, ls: z.ls, le: z.le, name: (z.name || 'Zone') + '_copy' });
  inst.zones.splice(sel + 1, 0, c); sel++;
  touched(); refresh();
};
$('zDel').onclick = () => {
  if (!Z()) return;
  pushUndo();
  inst.zones.splice(sel, 1);
  touched(); refresh();
};
$('zWavs').onclick = () => $('fileWavs').click();
$('fileWavs').onchange = async e => {
  const fs = [...e.target.files]; e.target.value = '';
  if (!fs.length) return;
  busy(true, 'Подбираю WAV к зонам…');
  const files = [];
  for (const f of fs) files.push({ name: f.name, data: new Uint8Array(await f.arrayBuffer()) });
  let got = 0;
  for (const z of inst.zones) if (!hasAudio(z)) { try { z.audio = await findExternal(z, files); if (hasAudio(z)) got++; } catch (er) { } }
  busy(false);
  const left = inst.zones.filter(z => !hasAudio(z)).length;
  touched(); refresh();
  msg(`Подобрано ${got} файлов.` + (left ? ` Без звука ещё ${left} зон (нужны файлы с именами как в .dwp).` : ''), !!left);
};

/* ---------- сохранение ---------- */
$('instName').addEventListener('change', () => { pushUndo(); inst.name = DW.safe($('instName').value) || 'Instrument'; $('instName').value = inst.name; touched(); });
function build(monolithic) {
  const t = inst.transpose + inst.tune / 100;
  return DW.write(inst, { monolithic, transpose: t });
}
async function saveDwp() {
  if (!inst || !inst.zones.some(hasAudio)) { msg('Нечего сохранять: нет зон со звуком.', true); return; }
  busy(true, 'Собираю .dwp…'); await tick();
  try {
    const r = build(true);
    await saveFile(r.name + '.dwp', r.dwp, $('shareChk').checked);
  } catch (e) { msg('Ошибка: ' + (e.message || e), true); }
  busy(false);
}
$('saveDwp').onclick = saveDwp;
$('saveTop').onclick = saveDwp;
$('saveZip').onclick = async () => {
  if (!inst.zones.some(hasAudio)) return;
  busy(true, 'Собираю ZIP…'); await tick();
  const r = build(false);
  await saveFile(r.name + '.zip', DW.zip([[r.name + '.dwp', r.dwp], ...r.files]), $('shareChk').checked);
  busy(false);
};
$('saveWav').onclick = async () => {
  const z = Z();
  if (!hasAudio(z)) return;
  await saveFile(`${DW.safe(z.name) || 'zone'}.wav`, DW.wav(z.audio, z.sr, z.loop ? { root: z.root, ls: z.ls, le: z.le } : null), false);
};

async function saveFile(name, bytes, share) {
  const B = window.AndroidBridge;
  if (B) {
    const step = 786432;
    B.begin(name);
    for (let o = 0; o < bytes.length; o += step) {
      const part = bytes.subarray(o, o + step);
      let s = '';
      for (let i = 0; i < part.length; i += 32768) s += String.fromCharCode.apply(null, part.subarray(i, i + 32768));
      B.chunk(btoa(s));
      busy(true, 'Сохраняю…', Math.min(1, (o + step) / bytes.length));
      await tick();
    }
    B.end(!!share);
    busy(false);
    msg('Сохраняю ' + name + '…');
    return;
  }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([bytes], { type: 'application/octet-stream' }));
  a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  msg('Скачано: ' + name);
}
window.__nativeSaved = t => msg(t);
if (window.AndroidBridge) $('shareRow').hidden = false;

/* открытие из «Открыть с помощью» на Android: файл приходит кусками base64 */
let incoming = null;
window.__openBegin = name => { incoming = { name, parts: [] }; busy(true, 'Получаю файл…'); };
window.__openChunk = b64 => { const s = atob(b64), u = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i); incoming.parts.push(u); };
window.__openEnd = () => { const f = incoming; incoming = null; busy(false); if (f) openBytes(f.name, DW.concat(f.parts)); };

/* ---------- кнопки открытия ---------- */
const pick = () => $('fileDwp').click();
$('openBtn').onclick = pick;
$('openBig').onclick = pick;
$('fromSound').onclick = pick;
$('fileDwp').onchange = async e => { const f = e.target.files[0]; e.target.value = ''; if (f) await openBytes(f.name, new Uint8Array(await f.arrayBuffer())); };
$('undoBtn').onclick = doUndo;
$('demoBtn').onclick = () => {
  const n = Math.round(SR * 1.6), a = new Float32Array(n), f = 261.63;
  for (let i = 0; i < n; i++) {
    const t = i / SR; let s = 0;
    for (let h = 1; h <= 14; h++) s += Math.sin(2 * Math.PI * f * h * t + h) / h * (h % 2 ? 1 : 0.6) * Math.exp(-t * h * 0.35);
    a[i] = s * 0.32 * Math.min(1, t / 0.01) * (0.75 + 0.25 * Math.exp(-t * 4));
  }
  startFromSound('Demo.wav', { chs: [a], sr: SR, loop: null, root: 60 });
};

/* ---------- простой режим: записал одну ноту — играет вся клавиатура ---------- */
let rec1 = null;
let recMode = 'letter';
async function recordNote(mode) {
  if (rec1) { rec1.stop(); return; }
  recMode = mode || (inst ? 'letter' : 'letter');
  const fnfM = recMode === 'fnf', big = !inst && !fnfM;
  const btn = fnfM ? $('fnfRec') : big ? $('recBig') : recMode === 'note' ? $('recNote') : $('recAgain');
  const txt = fnfM ? $('fnfRecText') : big ? $('recBigText') : recMode === 'note' ? $('recNoteText') : $('recAgainText');
  const meter = (fnfM ? $('fnfMeter') : big ? $('meterBig') : $('meterSmall')).firstElementChild;
  const label = txt.textContent;
  const maxMs = fnfM ? 3500 : recMode === 'note' && recLimit() ? recLimit() * 1000 + 700 : 10000;
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
  } catch (e) { msg('Нет доступа к микрофону. Разреши его в настройках телефона.', true); return; }
  allOff();
  const ctx = ac(), srcN = ctx.createMediaStreamSource(stream), an = ctx.createAnalyser();
  an.fftSize = 1024; srcN.connect(an);
  const mr = new MediaRecorder(stream), parts = [], t0 = Date.now(), buf = new Float32Array(an.fftSize);
  mr.ondataavailable = e => e.data.size && parts.push(e.data);
  let raf = 0;
  const loop = () => {
    an.getFloatTimeDomainData(buf);
    let p = 0; for (const v of buf) p = Math.max(p, Math.abs(v));
    meter.style.width = Math.min(100, p * 140) + '%';
    txt.textContent = `Стоп ${((Date.now() - t0) / 1000).toFixed(1)} с`;
    if (Date.now() - t0 > maxMs) { rec1 && rec1.stop(); return; }
    raf = requestAnimationFrame(loop);
  };
  mr.onstop = async () => {
    cancelAnimationFrame(raf); meter.style.width = '0';
    stream.getTracks().forEach(t => t.stop()); srcN.disconnect();
    rec1 = null; btn.classList.remove('live');
    txt.textContent = label;
    try {
      const chs = await decodeAt(new Uint8Array(await new Blob(parts).arrayBuffer()), SR);
      useNote(mono(chs));
    } catch (e) { msg('Запись не прочиталась, попробуй ещё раз.', true); }
  };
  rec1 = mr; mr.start(); btn.classList.add('live'); loop();
}
/* Буквы: у каждой своя запись и своя хроматика только из неё. Буквы друг на друга не влияют. */
let simpleLoop = false;
const TR = { 'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'yo', 'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u', 'ф': 'f', 'х': 'h', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sch', 'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya' };
const tr = t => { const r = [...(t || '').toLowerCase()].map(c => TR[c] ?? (/[a-z0-9]/.test(c) ? c : '')).join(''); return r ? r[0].toUpperCase() + r.slice(1) : 'X'; };
const curL = () => inst && inst.letters ? inst.letters[inst.cur] : null;
function range() {
  let lo = +$('rngLo').value, hi = +$('rngHi').value;
  if (lo > hi) [lo, hi] = [hi, lo];
  return [lo, hi];
}
/* pick(m) — какой голос стоит на ноте m; голос пересчитывается со своей ноты на m */
function buildZones(pick, lo, hi, prefix) {
  const prep = new Map(), like = inst.zones[0] || null, made = [];
  const srcOf = L => {
    const key = L.audio;
    if (!prep.has(key)) {
      if (simpleLoop) { const t = { audio: [L.audio], sr: SR, ls: 0, le: 0, loop: 2 }; autoLoopZone(t, 20); prep.set(key, [t.audio[0], t.ls, t.le]); }
      else prep.set(key, [L.audio, 0, 0]);
    }
    return prep.get(key);
  };
  const over = inst.over || {};
  for (let m = lo; m <= hi; m++) {
    let L = pick(m);
    if (over[m]) L = over[m].audio ? { name: 'note', root: over[m].root, audio: over[m].audio, key: over[m] } : { name: 'note', root: m, audio: over[m] };
    const [src, ls, le] = srcOf(L), ratio = pitchOn() ? 2 ** ((m - L.root) / 12) : 1, z = DW.newZone(like);
    z.audio = [ratio === 1 ? src : resample(src, ratio)]; z.sr = SR;
    const n = z.audio[0].length;
    Object.assign(z, { root: m, lo: m, hi: m, semi: 0, fine: 0, kt: pitchOn() ? 100 : 0, loop: simpleLoop ? 2 : 0 });
    z.ls = simpleLoop ? clamp(Math.round(ls / ratio), 0, n) : 0; z.le = simpleLoop ? clamp(Math.round(le / ratio), z.ls, n) : 0;
    z.name = `${prefix}_${over[m] ? 'Rec' : tr(L.name)}_${nn(m).replace('#', 's')}`;
    made.push(z);
  }
  made[0].lo = 0; made[made.length - 1].hi = 127;
  if (!pitchOn()) { made[0].lo = made[0].root; made[made.length - 1].hi = made[made.length - 1].root; }
  return made;
}
function letterZones(L) { let [lo, hi] = range(); lo = Math.min(lo, L.root); hi = Math.max(hi, L.root); return buildZones(() => L, lo, hi, 'Chromatic'); }
/* как в ФНФ: на нотах снизу вверх голоса идут по очереди */
const mixPick = lo => m => inst.letters[((m - lo) % inst.letters.length + inst.letters.length) % inst.letters.length];
function mixZones() { const [lo, hi] = range(); return buildZones(mixPick(lo), lo, hi, 'FNF'); }
async function rebuild() {
  const L = curL();
  if (!L) { inst.zones = []; refresh(); return; }
  busy(true, inst.mix ? 'Собираю все голоса вместе…' : `Растягиваю «${L.name}» на все питчи…`); await tick();
  if (inst.mix) { inst.zones = mixZones(); sel = 0; inst.name = inst.fnfName ? 'FNF_' + DW.safe(inst.fnfName) : 'FNF_Chromatic'; }
  else { inst.zones = letterZones(L); sel = Math.max(0, inst.zones.findIndex(z => z.root === L.root)); inst.name = 'Chromatic_' + tr(L.name); }
  busy(false);
  touched(); refresh();
}
function showLetters() {
  const box = $('letters'), L = curL();
  box.innerHTML = '';
  (inst.letters || []).forEach((l, i) => {
    const b = document.createElement('button');
    b.className = 'chip'; b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', i === inst.cur);
    b.textContent = l.name;
    b.onclick = () => { if (i === inst.cur && !inst.mix) return; allOff(); inst.cur = i; inst.mix = false; rebuild(); };
    box.appendChild(b);
  });
  const add = document.createElement('button');
  add.className = 'chip add'; add.textContent = '+ голос';
  add.onclick = () => {
    const name = (prompt('Какой голос (букву) записать?', '') || '').trim().slice(0, 12);
    if (!name) return;
    pendingLetter = { name, root: L ? L.root : +$('startNote').value };
    recordNote();
  };
  box.appendChild(add);
  if (!L) { $('simpleInfo').textContent = inst.zones.length ? `Открыто ${inst.zones.length} зон. Чтобы сделать свою хроматику — «+ голос».` : 'Нажми «+ голос», чтобы записать.'; return; }
  $('curNote').value = L.root;
  $('loopOff').setAttribute('aria-pressed', !simpleLoop); $('loopOn').setAttribute('aria-pressed', simpleLoop);
  const zs = inst.zones;
  $('mixOne').setAttribute('aria-pressed', !inst.mix); $('mixAll').setAttribute('aria-pressed', !!inst.mix);
  $('mixOne').textContent = `Только «${L.name}»`;
  $('simpleInfo').innerHTML = !zs.length ? '' : inst.mix
    ? `Играют <b>все голоса вместе</b>: ${nn(zs[0].root)}–${nn(zs[zs.length - 1].root)}, ${zs.length} нот${simpleLoop ? ', с лупом' : ', без лупа'}.`
    : `Голос <b>${esc(L.name)}</b> (записан на ${nn(L.root)}) растянут на все питчи: ${nn(zs[0].root)}–${nn(zs[zs.length - 1].root)}${simpleLoop ? ', с лупом' : ', без лупа'}.`;
  const [lo] = range(), pk = mixPick(lo), seq = [];
  for (let m = lo; m < lo + Math.min(12, 6 * inst.letters.length); m++) seq.push(`${nn(m)}=${pk(m).name}`);
  $('orderInfo').textContent = `В общем .dwp голоса идут по нотам по очереди: ${seq.join(', ')}…`;
  $('simpleSave').textContent = `.dwp только «${L.name}»`;
}
const esc = t => t.replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
let pendingLetter = null;
async function useNote(x) {
  const z0 = { audio: [x], sr: SR, ls: 0, le: 0 };
  trimLead(z0);
  const a = z0.audio[0];
  if (a.length < SR * 0.08 || peakOf([a]) < 0.01) { msg('Слишком тихо или коротко. Подойди ближе и запиши ещё раз.', true); pendingLetter = null; return; }
  const g = 0.9 / peakOf([a]), audio = a.map(v => v * g);
  if (recMode === 'fnf') { fnfTake(audio); return; }
  if (recMode === 'note' && inst) { await replaceNote(audio); return; }
  if (!inst || !inst.letters) {
    const name = pendingLetter ? pendingLetter.name : (($('startName').value || 'а').trim().slice(0, 12) || 'а'), root = pendingLetter ? pendingLetter.root : +$('startNote').value;
    fileName = 'Хроматика';
    const fresh = { name: 'Chromatic', preamble: null, countAt: 0x4A, head: null, tail: [], zones: [], transpose: 0, tune: 0, letters: [{ name, root, audio }], cur: 0 };
    if (!inst) { $('rngLo').value = clamp(root - 12, 0, 127); $('rngHi').value = clamp(root + 12, 0, 127); setInst(fresh); }
    else { pushUndo(); Object.assign(inst, fresh); }
  } else if (pendingLetter) {
    pushUndo();
    inst.letters.push({ ...pendingLetter, audio }); inst.cur = inst.letters.length - 1; inst.mix = false;
  } else {
    pushUndo();
    inst.letters[inst.cur] = { ...curL(), audio };
  }
  pendingLetter = null;
  await rebuild();
  msg('');
  const r = curL().root;
  if (r < kbLo || r >= kbLo + kbKeys.length) { kbLo = clamp(Math.floor(r / 12) * 12, 0, 108); buildKb(); }
  setTimeout(() => noteOn(r), 50); setTimeout(() => noteOff(r), 700);
}
for (const id of ['rngLo', 'rngHi', 'startNote', 'curNote']) $(id).innerHTML = noteOptions();
$('rngLo').value = 48; $('rngHi').value = 84; $('startNote').value = 60;
for (const id of ['rngLo', 'rngHi']) $(id).onchange = () => { if (curL()) { pushUndo(); rebuild(); } };
$('curNote').onchange = () => { const L = curL(); if (!L) return; pushUndo(); L.root = +$('curNote').value; rebuild(); };
function setLoop(on) { simpleLoop = on; if (inst) inst.loopOn = on; if (curL()) { pushUndo(); rebuild(); } else if (inst) { for (const z of inst.zones) { z.loop = on ? 2 : 0; if (on && z.le - z.ls < 16) autoLoopZone(z, 20); } touched(); refresh(); } $('loopOff').setAttribute('aria-pressed', !on); $('loopOn').setAttribute('aria-pressed', on); }
$('loopOff').onclick = () => setLoop(false);
$('loopOn').onclick = () => setLoop(true);
$('delLetter').onclick = () => {
  if (!curL()) return;
  pushUndo(); inst.letters.splice(inst.cur, 1); inst.cur = Math.max(0, inst.cur - 1);
  rebuild();
};
$('recBig').onclick = () => recordNote('letter');
$('recAgain').onclick = () => recordNote('letter');
async function saveZones(name, zones) {
  busy(true, 'Собираю .dwp…'); await tick();
  try {
    const r = DW.write({ ...inst, name, zones }, { transpose: inst.transpose + inst.tune / 100 });
    await saveFile(r.name + '.dwp', r.dwp, $('shareChk').checked);
  } catch (e) { msg('Ошибка: ' + (e.message || e), true); }
  busy(false);
}
$('simpleSave').onclick = async () => { const L = curL(); if (!L || !(inst.letters && inst.letters.length)) return saveDwp(); busy(true, 'Готовлю…'); await tick(); await saveZones('Chromatic_' + tr(L.name), letterZones(L)); };
$('saveMix').onclick = async () => {
  if (!inst.letters || !inst.letters.length) return saveDwp();
  busy(true, 'Собираю все голоса…'); await tick();
  await saveZones(inst.fnfName ? 'FNF_' + DW.safe(inst.fnfName) : 'FNF_Chromatic', mixZones());
  msg(`Общий .dwp: ${inst.letters.length} голос(а), на нотах по очереди, каждый со своим питчем.`);
};
$('mixOne').onclick = () => { if (!curL() || !inst.mix) return; inst.mix = false; rebuild(); };
$('mixAll').onclick = () => { if (!curL() || inst.mix) return; inst.mix = true; rebuild(); };
$('advBtn').onclick = () => {
  const open = $('adv').hidden;
  $('adv').hidden = !open;
  $('advBtn').textContent = open ? 'Скрыть расширенные настройки ▴' : 'Расширенные настройки ▾';
  if (open) { drawWave(); }
};

/* ---------- питч вкл/выкл и перезапись одной ноты ---------- */
const pitchOn = () => !inst || inst.pitchOn !== false;
let noteKey = 60;
function setNoteKey(m) {
  noteKey = clamp(m, 0, 127);
  if (!inst) return;
  $('nkName').textContent = nn(noteKey);
  const own = !!(inst.letters && inst.letters.length), g = groupFor(noteKey);
  $('resetNote').hidden = !(own && inst.over && inst.over[noteKey]);
  $('fitRow').hidden = own;
  const lim = recLimit();
  $('fitDur').textContent = lim ? `(${lim.toFixed(2)} с — запись сама остановится)` : '';
  $('grpInfo').textContent = !zoneAt(noteKey) && !own ? 'На этой клавише нет звука — выбери другую.' : g.length > 1 ? `Поменяются ${g.length} нот: ${g.slice(0, 10).map(nn).join(', ')}${g.length > 10 ? '…' : ''} (подсвечены на клавиатуре).` : `Поменяется только ${nn(noteKey)}.`;
  $('recNoteText').textContent = 'Записать на ' + nn(noteKey);
  markKeys();
}
function setPitch(on) {
  if (!inst) return;
  pushUndo();
  inst.pitchOn = on;
  $('pitchOn').setAttribute('aria-pressed', on); $('pitchOff').setAttribute('aria-pressed', !on);
  if (inst.letters && inst.letters.length) { rebuild(); return; }
  for (const z of inst.zones) z.kt = on ? 100 : 0;
  touched(); refresh();
  msg(on ? 'Питч включён: на каждой ноте своя высота.' : 'Питч выключен: на всех нотах звук повторяется без изменения высоты.');
}
$('pitchOn').onclick = () => setPitch(true);
$('pitchOff').onclick = () => setPitch(false);
const noteScope = () => (document.querySelector('input[name=nScope]:checked') || {}).value || 'oct';
document.querySelectorAll('input[name=nScope]').forEach(r => r.onchange = () => setNoteKey(noteKey));
$('fitLen').onchange = () => setNoteKey(noteKey);
/* Зона, которая звучит на клавише m */
const zoneAt = m => inst.zones.find(z => hasAudio(z) && m >= z.lo && m <= z.hi && 100 >= z.vlo && 100 <= z.vhi) || inst.zones.find(z => hasAudio(z) && m >= z.lo && m <= z.hi);
/* «Тот же звук»: зоны с одинаковым именем без ноты на конце (FNF_A_C3, FNF_A_C4 …) или с одним и тем же сэмплом */
/* Отпечаток звука: длина, приведённая к одной высоте, и форма громкости.
   Сэмплы, сделанные из одной записи с разным питчем, дают почти одинаковый отпечаток. */
const printCache = new WeakMap();
function soundPrint(z) {
  const a = z.audio[0];
  let p = printCache.get(a);
  if (!p) {
    let end = a.length; const pk = peakOf([a]) || 1;
    while (end > 1 && Math.abs(a[end - 1]) < pk * 0.01) end--;
    const N = 24, env = new Float32Array(N);
    for (let k = 0; k < N; k++) { let s = 0; const f = Math.floor(k * end / N), t = Math.max(f + 1, Math.floor((k + 1) * end / N)); for (let i = f; i < t; i++) s += a[i] * a[i]; env[k] = Math.sqrt(s / (t - f)); }
    const mx = Math.max(...env) || 1;
    p = { len: end / z.sr, env: env.map(v => v / mx) };
    printCache.set(a, p);
  }
  return { dur: p.len * 2 ** ((z.root - 60) * z.kt / 100 / 12), env: p.env };
}
function sameSound(a, b) {
  if (a.audio === b.audio) return true;
  const p = soundPrint(a), q = soundPrint(b);
  if (Math.abs(p.dur - q.dur) / Math.max(p.dur, q.dur) > 0.06) return false;
  let d = 0;
  for (let k = 0; k < p.env.length; k++) d += Math.abs(p.env[k] - q.env[k]);
  return d / p.env.length < 0.08;
}
const stem = n => (n || '').replace(/[_\s-]+([A-G](#|s|b)?-?\d{1,2})([_\s-]+\d{1,3})?$/i, '');
/* пределы, где у инструмента есть ноты */
function keySpan() {
  const zs = inst.zones.filter(hasAudio);
  if (!zs.length) return [0, 127];
  const roots = zs.map(z => z.root);
  let lo = Math.min(...roots), hi = Math.max(...roots);
  if (lo === hi) { lo = Math.max(0, lo - 24); hi = Math.min(127, hi + 24); }
  return [lo, hi];
}
/* клавиши, на которые встанет запись (для «эта нота» и «во всех октавах»), или зоны целиком */
function scopeKeys(m) {
  const sc = noteScope();
  if (sc === 'one') return [m];
  if (sc === 'oct') { const [lo, hi] = keySpan(), r = []; for (let k = m % 12; k <= 127; k += 12) if ((k >= lo && k <= hi) || k === m) r.push(k); return r.filter(k => zoneAt(k)); }
  return null;
}
function groupZones(m) {
  const z = zoneAt(m);
  if (!z) return [];
  const sc = noteScope();
  if (sc === 'one' || sc === 'oct') return [...new Set(scopeKeys(m).map(zoneAt).filter(Boolean))];
  if (sc === 'all') return inst.zones.filter(hasAudio);
  const st = stem(z.name), byName = st !== (z.name || '') ? inst.zones.filter(q => hasAudio(q) && stem(q.name) === st) : [];
  const bySound = inst.zones.filter(q => hasAudio(q) && sameSound(q, z));
  const all = new Set([z, ...byName, ...bySound]);
  return inst.zones.filter(q => all.has(q));
}
/* какие клавиши поменяются (для подсветки и подсказки) */
function groupFor(m) {
  if (!inst) return [];
  const sc = noteScope();
  if (inst.letters && inst.letters.length) {
    const [lo, hi] = range(), r = [];
    if (sc === 'one') return [m];
    if (sc === 'oct') { for (let k = lo; k <= hi; k++) if ((k - m) % 12 === 0) r.push(k); return r.length ? r : [m]; }
    if (sc === 'all') { for (let k = lo; k <= hi; k++) r.push(k); return r; }
    const pick = inst.mix ? mixPick(lo) : () => curL(), L = pick(m);
    for (let k = lo; k <= hi; k++) if (pick(k) === L && !(inst.over && inst.over[k])) r.push(k);
    return r.length ? r : [m];
  }
  const ks = scopeKeys(m);
  if (ks) return ks;
  return [...new Set(groupZones(m).map(z => z.root))].sort((a, b) => a - b);
}
/* сколько секунд можно записать, чтобы попасть в длину оригинала */
function recLimit() {
  if (!inst || (inst.letters && inst.letters.length) || !$('fitLen').checked) return 0;
  const z = zoneAt(noteKey);
  if (!z) return 0;
  return z.audio[0].length / z.sr / 2 ** ((noteKey - z.root) * z.kt / 100 / 12);
}
function fitTo(a, n) {
  const o = new Float32Array(n);
  o.set(a.subarray(0, n));
  const f = Math.min(Math.round(SR * 0.012), a.length, n);
  if (a.length >= n) for (let i = 0; i < f; i++) o[n - f + i] *= 1 - i / f;
  return o;
}
/* Выделяет клавишу k в отдельную зону (если зона покрывала несколько клавиш) */
function isolateKey(k) {
  const old = zoneAt(k);
  if (!old) return null;
  if (old.lo === k && old.hi === k) return old;
  const i = inst.zones.indexOf(old), parts = [], cp = o => ({ ...old, env: old.env.slice(), filter: { ...old.filter }, ...o });
  if (old.lo < k) parts.push(cp({ hi: k - 1 }));
  const z = cp({ lo: k, hi: k, name: (old.name || 'Zone') + '_' + nn(k).replace('#', 's') });
  parts.push(z);
  if (old.hi > k) parts.push(cp({ lo: k + 1 }));
  inst.zones.splice(i, 1, ...parts);
  return z;
}
async function replaceNote(audio) {
  const m = noteKey, sc = noteScope();
  pushUndo();
  if (inst.letters && inst.letters.length) {
    if (sc === 'group') {
      const [lo] = range(), L = inst.mix ? mixPick(lo)(m) : curL();
      L.audio = audio; L.root = m;
    } else {
      const o = { ...(inst.over || {}) }, rec = { audio, root: m };
      for (const k of groupFor(m)) o[k] = rec;
      inst.over = o;
    }
    await rebuild();
    const n = groupFor(m).length;
    msg(n > 1 || sc === 'group' ? `Готово: запись стоит на ${n} нотах, у каждой свой питч.` : `Нота ${nn(m)} перезаписана.`);
  } else {
    const fit = $('fitLen').checked;
    const ks = scopeKeys(m);
    const targets_ = ks ? ks.map(isolateKey).filter(Boolean) : groupZones(m);
    if (!targets_.length) { msg('На этой клавише нет звука — выбери другую.', true); return; }
    for (const z of targets_) {
      const ratio = pitchOn() ? 2 ** ((z.root - m) * z.kt / 100 / 12) : 1;
      let a = ratio === 1 ? audio : resample(audio, ratio);
      if (z.sr !== SR) a = resample(a, SR / z.sr);
      if (fit) a = fitTo(a, z.audio[0].length);
      z.audio = [a];
      if (!fit) { z.loop = simpleLoop ? 2 : 0; z.ls = 0; z.le = 0; if (simpleLoop) autoLoopZone(z, 20); }
      else { z.ls = Math.min(z.ls, a.length); z.le = Math.min(z.le, a.length); }
    }
    inst.zones.sort((p, q) => p.lo - q.lo);
    sel = inst.zones.indexOf(targets_[0]);
    touched(); refresh();
    const notes = targets_.map(z => nn(z.lo === z.hi ? z.lo : z.root));
    msg(`Готово: запись стоит на ${targets_.length} нот${targets_.length === 1 ? 'е' : 'ах'} (${notes.slice(0, 10).join(', ')}${notes.length > 10 ? '…' : ''}), у каждой свой питч${fit ? ', длина как у оригинала' : ''}.`);
  }
  setNoteKey(m);
  setTimeout(() => noteOn(m), 50); setTimeout(() => noteOff(m), 900);
}
$('recNote').onclick = () => recordNote('note');
$('playNote').onclick = () => { noteOn(noteKey); setTimeout(() => noteOff(noteKey), 900); };
$('resetNote').onclick = () => { if (!inst.over || !inst.over[noteKey]) return; pushUndo(); const o = { ...inst.over }; delete o[noteKey]; inst.over = o; rebuild().then(() => setNoteKey(noteKey)); };

/* ---------- режим FNF: подсказка слогов, запись по одному, подгонка высоты, раскладка по нотам ---------- */
/* Слоги Boyfriend: «beep», «bop», «bap», «skee/skdoo», «doo»; его официальная хроматика — от C3 до F#5.
   В хроматике FNF слоги идут по нотам по очереди: нижняя нота — первый слог, следующая — второй и т. д. */
const FNF_PRESETS = [
  { id: 'fnf', name: '★ Как надо в FNF: 5 букв A E I O U', items: null },
  { id: 'fnf6', name: 'FNF + 6-я буква: A E I O U Aw', items: null },
  { id: 'bf', name: 'Как у Boyfriend: Beep Bop Bap Bep Skee Doo', items: [['Beep', 'бип', '«бип»: «б» короткая, «и» чуть протяни'], ['Bop', 'боп', '«боп»: округли губы на «о», «п» коротко'], ['Bap', 'бап', '«бап»: рот открыт на «а»'], ['Bep', 'беп', '«беп»: как «бэп», коротко'], ['Skee', 'ски', '«ски»: «с» совсем короткая, тяни «и»'], ['Doo', 'ду', '«ду»: губы трубочкой, «у»']] },
  { id: 'bf4', name: 'Коротко: Beep Bop Bap Skee', items: [['Beep', 'бип', '«бип»: «б» короткая, «и» чуть протяни'], ['Bop', 'боп', '«боп»: округли губы на «о»'], ['Bap', 'бап', '«бап»: рот открыт на «а»'], ['Skee', 'ски', '«ски»: «с» совсем короткая, тяни «и»']] },
  { id: 'vow', name: 'Гласные: А О И Э У', items: [['A', 'а', '«а»: рот открыт, как в «мама»'], ['O', 'о', '«о»: губы округлые'], ['I', 'и', '«и»: улыбка, не пищи'], ['E', 'э', '«э»: как в «это»'], ['U', 'у', '«у»: губы трубочкой, чуть громче']] },
  { id: 'syl', name: 'Слоги: Ба Бо Би Па Ду Ски', items: [['Ba', 'ба', '«ба»'], ['Bo', 'бо', '«бо»'], ['Bi', 'би', '«би»'], ['Pa', 'па', '«па»: не дуй в микрофон'], ['Du', 'ду', '«ду»'], ['Ski', 'ски', '«ски»: «с» короткая']] },
  { id: 'ru', name: 'Буквы: русский алфавит А Б В … Я (30)', items: null },
  { id: 'en', name: 'Буквы: английский алфавит A B C … Z (26)', items: null },
  { id: 'word', name: 'Буквы из слова (например, имя)', items: null },
  { id: 'custom', name: 'Свои слоги', items: null }
];
/* как называть буквы вслух */
const RU_ABC = [['А', 'а'], ['Б', 'бэ'], ['В', 'вэ'], ['Г', 'гэ'], ['Д', 'дэ'], ['Е', 'е'], ['Ё', 'ё'], ['Ж', 'жэ'], ['З', 'зэ'], ['И', 'и'], ['К', 'ка'], ['Л', 'эль'], ['М', 'эм'], ['Н', 'эн'], ['О', 'о'], ['П', 'пэ'], ['Р', 'эр'], ['С', 'эс'], ['Т', 'тэ'], ['У', 'у'], ['Ф', 'эф'], ['Х', 'ха'], ['Ц', 'цэ'], ['Ч', 'че'], ['Ш', 'ша'], ['Щ', 'ща'], ['Ы', 'ы'], ['Э', 'э'], ['Ю', 'ю'], ['Я', 'я']];
const EN_ABC = [['A', 'эй'], ['B', 'би'], ['C', 'си'], ['D', 'ди'], ['E', 'и'], ['F', 'эф'], ['G', 'джи'], ['H', 'эйч'], ['I', 'ай'], ['J', 'джей'], ['K', 'кей'], ['L', 'эл'], ['M', 'эм'], ['N', 'эн'], ['O', 'оу'], ['P', 'пи'], ['Q', 'кью'], ['R', 'ар'], ['S', 'эс'], ['T', 'ти'], ['U', 'ю'], ['V', 'ви'], ['W', 'дабл-ю'], ['X', 'экс'], ['Y', 'уай'], ['Z', 'зи']];
/* так делают хроматики в FNF: записывают 5 гласных, режут и подгоняют каждую под ноту */
const FNF_VOW = [['A', 'а', 'Ah — открой рот, как в «мама»'], ['E', 'э', 'Eh — как в «это»'], ['I', 'и', 'Ee — с улыбкой, не пищи'], ['O', 'о', 'Oh — губы круглые'], ['U', 'у', 'Ooh — губы трубочкой']];
const FNF_AW = ['Aw', 'оа', 'Aw — между «о» и «а», рот широко'];
const vowItem = ([L, say, how]) => ({ name: L, label: L, say, hint: `Буква «${L}»: ${how}, 0.5–1 сек, без «х» в начале` });
const letterItem = ([L, say]) => ({ name: L, label: L, say, hint: `Буква «${L}»: скажи «${say}» один раз, коротко` });
function wordLetters(w) {
  const r = [], seen = new Set();
  for (const ch of (w || '').toUpperCase()) {
    if (seen.has(ch)) continue;
    const f = RU_ABC.find(x => x[0] === ch) || EN_ABC.find(x => x[0] === ch) || (ch === 'Й' ? ['Й', 'и краткое'] : ch === 'Ъ' || ch === 'Ь' ? null : null);
    if (f) { seen.add(ch); r.push(letterItem(f)); }
  }
  return r;
}
let fnf = null;
$('fnfPreset').innerHTML = FNF_PRESETS.map(p => `<option value="${p.id}">${p.name}</option>`).join('');
for (const id of ['fnfLo', 'fnfHi']) $(id).innerHTML = noteOptions();
$('fnfLo').value = 36; $('fnfHi').value = 66; // C3–F#5 (как в FL: C5 = MIDI 60)
const FNF_SPAN = { voice: 12, small: 7 };
function fnfItems() {
  const p = FNF_PRESETS.find(x => x.id === $('fnfPreset').value);
  if (p.items) return p.items.map(([name, say, hint]) => ({ name, say, hint }));
  if (p.id === 'fnf') return FNF_VOW.map(vowItem);
  if (p.id === 'fnf6') return [...FNF_VOW, FNF_AW].map(vowItem);
  if (p.id === 'ru') return RU_ABC.map(letterItem);
  if (p.id === 'en') return EN_ABC.map(letterItem);
  if (p.id === 'word') return wordLetters($('fnfCustom').value);
  return $('fnfCustom').value.split(/[\s,;]+/).filter(Boolean).slice(0, 16).map(t => ({ name: t, say: t, hint: `«${t}»: коротко и ровно` }));
}
function fnfPlan() {
  const pid = $('fnfPreset').value;
  $('fnfCustomRow').hidden = pid !== 'custom' && pid !== 'word';
  $('fnfCustomLabel').textContent = pid === 'word' ? 'Слово (каждая буква — отдельная запись)' : 'Свои слоги через пробел';
  if (pid === 'word' && /\s/.test($('fnfCustom').value)) $('fnfCustom').value = $('fnfName').value;
  const rm = $('fnfRange').value;
  $('fnfManual').hidden = rm !== 'manual';
  if (rm === 'bf') { $('fnfLo').value = 36; $('fnfHi').value = 66; }
  const it = fnfItems(), lo = +$('fnfLo').value, hi = +$('fnfHi').value, seq = [];
  if (!it.length) { $('fnfPlan').textContent = 'Впиши хотя бы один слог.'; return; }
  if (FNF_SPAN[rm]) {
    const sp = FNF_SPAN[rm];
    $('fnfPlan').innerHTML = `Запишешь <b>${it.length}</b> ${it[0].label ? 'букв' : 'слог(ов)'} по одному разу, обычным голосом. Приложение услышит твою высоту и поставит буквы по очереди на ${2 * sp + 1} нот вокруг неё: максимум на ${sp} полутонов ниже и выше, чтобы голос не пищал и не хрипел. Каждая буква подгоняется под свою ноту.`;
    return;
  }
  for (let m = lo; m < lo + Math.min(hi - lo + 1, it.length + 2, 14); m++) seq.push(`${nn(m)} — ${it[(m - lo) % it.length].label || it[(m - lo) % it.length].say}`);
  $('fnfPlan').innerHTML = `Запишешь <b>${it.length}</b> ${it[0].label ? 'букв' : 'слог(ов)'} по одному разу. Они встанут на ноты ${nn(lo)}–${nn(hi)} (${hi - lo + 1} шт.) по очереди: ${seq.join(', ')}… ${it[0].label ? 'Каждая буква подгоняется' : 'Каждый слог подгоняется'} под высоту своей ноты.`;
}
['fnfPreset', 'fnfRange', 'fnfLo', 'fnfHi'].forEach(id => $(id).onchange = fnfPlan);
$('fnfCustom').oninput = fnfPlan;
$('fnfName').oninput = () => { if ($('fnfPreset').value === 'word') { $('fnfCustom').value = $('fnfName').value; fnfPlan(); } };
$('fnfStart').onclick = () => { $('fnf').hidden = false; $('fnfCta').hidden = true; $('empty').hidden = true; $('ed').hidden = true; $('fnfSetup').hidden = false; $('fnfRecBox').hidden = true; fnfPlan(); $('fnf').scrollIntoView({ block: 'start' }); };
$('fnfClose').onclick = () => { if (rec1) return; $('fnf').hidden = true; $('fnfCta').hidden = false; if (inst) $('ed').hidden = false; else $('empty').hidden = false; };
$('fnfGo').onclick = () => {
  const items = fnfItems();
  if (!items.length) return;
  fnf = { items, cur: 0, name: DW.safe($('fnfName').value) || 'MyChar', lo: Math.min(+$('fnfLo').value, +$('fnfHi').value), hi: Math.max(+$('fnfLo').value, +$('fnfHi').value) };
  $('fnfSetup').hidden = true; $('fnfRecBox').hidden = false;
  fnfShow();
};
function fnfShow() {
  const box = $('fnfChips');
  box.innerHTML = '';
  fnf.items.forEach((it, i) => {
    const b = document.createElement('button');
    b.className = 'chip' + (it.audio ? ' ok' : ''); b.setAttribute('aria-selected', i === fnf.cur);
    b.textContent = it.label || it.say;
    b.onclick = () => { if (rec1) return; fnf.cur = i; fnfShow(); };
    box.appendChild(b);
  });
  const it = fnf.items[fnf.cur];
  $('fnfSay').textContent = it.label || it.say;
  $('fnfSayHow').textContent = it.label ? `говори: «${it.say}»` : '';
  $('fnfHint').textContent = it.hint + '. Скажи один раз, ровно, на удобной высоте (не пищи и не рычи).' + (it.audio ? ` Записано: ${nn(it.root)}.` : '');
  $('fnfRecText').textContent = it.audio ? 'Перезаписать' : 'Записать';
  $('fnfPlay').disabled = !it.audio;
  const done = fnf.items.filter(x => x.audio).length;
  $('fnfBuild').disabled = done < fnf.items.length;
  $('fnfBuild').textContent = done < fnf.items.length ? `Записано ${done} из ${fnf.items.length}` : 'Готово — собрать хроматику';
}
$('fnfRec').onclick = () => recordNote('fnf');
$('fnfPlay').onclick = () => {
  const it = fnf.items[fnf.cur];
  if (!it.audio) return;
  const ctx = ac(), b = new AudioBuffer({ numberOfChannels: 1, length: it.audio.length, sampleRate: SR }), s = ctx.createBufferSource();
  b.copyToChannel(it.audio, 0); s.buffer = b; s.connect(master); s.start();
};
/* Слог записан: обрезаем тишину, ищем высоту и подтягиваем ровно на ближайшую ноту */
function fnfTake(x) {
  const z0 = { audio: [x], sr: SR, ls: 0, le: 0 };
  trimLead(z0);
  let a = z0.audio[0];
  if (a.length < SR * 0.08 || peakOf([a]) < 0.01) { $('fnfMsg').textContent = 'Слишком тихо или коротко — скажи ещё раз чуть громче.'; $('fnfMsg').className = 'msg err'; return; }
  const g = 0.9 / peakOf([a]);
  a = a.map(v => v * g);
  const f = detectHz(a, SR);
  let root = 60, note = 'высоту не расслышал, считаю C5';
  if (f) {
    const mf = 69 + 12 * Math.log2(f / 440);
    root = clamp(Math.round(mf), 0, 127);
    const cents = (mf - root) * 100;
    if (Math.abs(cents) > 3) a = resample(a, 2 ** (-cents / 1200));
    note = `${nn(root)}${Math.abs(cents) > 3 ? `, подтянул на ${Math.round(-cents)} ц` : ''}`;
  }
  const it = fnf.items[fnf.cur];
  it.audio = a; it.root = root;
  $('fnfMsg').className = 'msg'; $('fnfMsg').textContent = `«${it.label || it.say}» записан (${note}).`;
  const next = fnf.items.findIndex((q, i) => !q.audio && i > fnf.cur);
  const any = next >= 0 ? next : fnf.items.findIndex(q => !q.audio);
  if (any >= 0) fnf.cur = any;
  fnfShow();
  const c = ac(), b = new AudioBuffer({ numberOfChannels: 1, length: a.length, sampleRate: SR }), s = c.createBufferSource();
  b.copyToChannel(a, 0); s.buffer = b; s.connect(master); s.start();
}
$('fnfBuild').onclick = async () => {
  if (!fnf || fnf.items.some(x => !x.audio)) return;
  simpleLoop = false;
  const letters = fnf.items.map(it => ({ name: it.name, root: it.root, audio: it.audio }));
  const sp = FNF_SPAN[$('fnfRange').value];
  if (sp) { // диапазон вокруг средней высоты записей
    const rs = letters.map(l => l.root).sort((a, b) => a - b), mid = rs[rs.length >> 1];
    fnf.lo = clamp(mid - sp, 0, 127); fnf.hi = clamp(mid + sp, 0, 127);
  }
  if (fnf.lo + letters.length - 1 > fnf.hi) fnf.hi = Math.min(127, fnf.lo + letters.length - 1); // каждой букве — хотя бы одна нота
  const fresh = { name: 'FNF_' + fnf.name, preamble: null, countAt: 0x4A, head: null, tail: [], zones: [], transpose: 0, tune: 0, letters, cur: 0, mix: true, pitchOn: true, loopOn: false, over: {}, fnfName: fnf.name };
  $('rngLo').value = fnf.lo; $('rngHi').value = fnf.hi;
  fileName = 'FNF ' + fnf.name;
  $('fnf').hidden = true; $('fnfCta').hidden = false;
  if (inst) { pushUndo(); Object.assign(inst, fresh); $('empty').hidden = true; $('ed').hidden = false; } else setInst(fresh);
  await rebuild();
  kbLo = clamp(Math.floor(fnf.lo / 12) * 12, 0, 108); buildKb();
  msg(`Готово! ${letters.length} ${fnf.items[0].label ? 'букв' : 'слогов'} стоят на нотах ${nn(fnf.lo)}–${nn(fnf.hi)} по очереди, каждый подогнан по высоте. Жми клавиши или «Собрать общий .dwp» / «Хроматика .wav».`);
};
$('saveChromWav').onclick = async () => {
  if (!inst || !inst.zones.some(hasAudio)) return;
  const [lo, hi] = inst.letters && inst.letters.length ? range() : keySpan();
  $('chLo').value = lo; $('chHi').value = hi;
  busy(true, 'Собираю хроматику…'); await tick();
  const { buf } = await renderChromatic();
  busy(false);
  const nm = DW.safe(inst.fnfName ? inst.fnfName : inst.name) || 'Chromatic';
  await saveFile(`${nm}_chromatic.wav`, DW.wav([buf.getChannelData(0), buf.getChannelData(1)], SR, null), false);
};

let rt = 0;
window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(() => { if (inst) { buildKb(); drawWave(); } }, 150); });
document.addEventListener('visibilitychange', () => { if (document.hidden && inst) allOff(); });

window.__studio = { fnfTake, get fnf() { return fnf; }, useNote, get inst() { return inst; }, openBytes, insertSound, setIns, findLoop, detectNote, resample, build, noteOn, noteOff, get sel() { return sel; }, set sel(v) { sel = v; refreshZone(); } };
restore();
