const EV = {
  ENABLED: 0, VOL: 2, PAN: 3,
  LOOP_ACTIVE: 9, SHOW_INFO: 10, MAIN_VOL: 12, ZIPPED: 15,
  PING_PONG: 20, CHAN_TYPE: 21, ROUTED_TO: 22, PAN_LAW: 23,
  PAT_LOOPED: 26, PLAY_TRUNCATED: 30,
  IS_LOCKED: 32, TM_NUMERATOR: 33, TM_DENOMINATOR: 34,
  ARR_TSNUM: 17, ARR_TSDEN: 18, LICENSED: 28,

  CHAN_NEW: 64, CUR_PATTERN: 65, TEMPO_OLD: 66, PATTERNS_CUR_SEL: 67,
  FREQ_TILT: 69, FX_FLAGS: 70, CUTOFF: 71, VOL_WORD: 72, PAN_WORD: 73,
  PREAMP: 74, FADE_OUT: 75, FADE_IN: 76, RESONANCE: 83, STEREO_DELAY: 85,
  POGO: 86, TIME_SHIFT: 89, MAIN_PITCH: 80, TEMPO_FINE: 93, CHAN_CHILDREN: 94,
  INS_ICON: 95, SWING: 97, SLOT_INDEX: 98, ARR_NEW: 99, ARR_CUR: 100,

  COLOR: 128, RING_MOD: 131, CUT_GROUP: 132, ROOT_NOTE: 135,
  DELAY_MOD_XY: 138, REVERB: 139, STRETCH_TIME: 140, FINE_TUNE: 142,
  SAMPLER_FLAGS: 143, LAYER_FLAGS: 144, GROUP_NUM: 145, CUR_GROUP_ID: 146,
  INS_OUTPUT: 147, TM_POSITION: 148, INS_COLOR: 149, PAT_COLOR: 150,
  ARR_LOOP_POS: 152, AU_SAMPLE_RATE: 153, INS_INPUT: 154, TEMPO_NEW: 156,
  FL_BUILD: 159,

  CHAN_NAME: 192, PAT_NAME: 193, TITLE: 194, COMMENT: 195, SAMPLE_PATH: 196,
  URL: 197, INTERNAL_NAME: 201, DATA_PATH: 202, PLUGIN_NAME: 203,
  INS_NAME: 204, TM_NAME: 205, GENRE: 206, ARTISTS: 207, VERSION: 199,
  LICENSEE: 200, DISPLAY_GROUP_NAME: 231, ARR_TRACK_NAME: 239, ARR_NAME: 241,

  ARR_PLSELECTION: 217, PAT_CONTROLLERS: 223, PAT_NOTES: 224,
  MIXER_PARAMS: 225, CHAN_DELAY: 209, CHAN_PARAMETERS: 215,
  CHAN_ENV_LFO: 218, CHAN_LEVELS: 219, CHAN_POLYPHONY: 221,
  CHAN_TRACKING: 228, CHAN_LEVEL_ADJUSTS: 229, CHAN_AUTOMATION: 234,
  ARR_PLAYLIST: 233, ARR_TRACK_DATA: 238, PROJECT_TIMESTAMP: 237,
  INS_ROUTING: 235, INS_FLAGS: 236,
};

const CHAN_KIND = { 0: 'Sampler', 2: 'Native', 3: 'Layer', 4: 'Instrument', 5: 'Automation' };
const MIXER_PARAM_ID = {
  SLOT_ENABLED: 0, SLOT_MIX: 1, SEND_START: 64, SEND_END: 191,
  VOLUME: 192, PAN: 193, STEREO_SEP: 194,
  LOW_GAIN: 208, MID_GAIN: 209, HIGH_GAIN: 210,
  LOW_FREQ: 216, MID_FREQ: 217, HIGH_FREQ: 218,
  LOW_Q: 224, MID_Q: 225, HIGH_Q: 226,
};

const PALETTE = ['#A855F7','#C084FC','#00D97E','#FF3B5C','#E879F9','#7C3AED','#00C2D9','#FF6AC2'];

function colorForIndex(i) { return PALETTE[i % PALETTE.length]; }

function resolveChannelIndex(channels, rackChannel) {
  const byIid = channels.findIndex(c => c.iid === rackChannel);
  if (byIid >= 0) return byIid;
  return Math.min(Math.max(0, channels.length - 1), Math.max(0, rackChannel ?? 0));
}

function rgbFromFlpColor(c) {
  if (!c) return null;
  const r = c & 0xFF, g = (c >> 8) & 0xFF, b = (c >> 16) & 0xFF;
  return `rgb(${r},${g},${b})`;
}

function escapeHtml(s) {
  return String(s ?? '').replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
}

function formatDuration(sec) {
  if (!sec || !isFinite(sec)) return '—';
  const m = Math.floor(sec / 60), s = Math.round(sec % 60);
  return `${m}:${String(s).padStart(2,'0')}`;
}

function delphiDateToJs(days) {
  if (!days || !isFinite(days)) return null;
  const epoch = Date.UTC(1899, 11, 30);
  return new Date(epoch + days * 86400000);
}

class FLPParser {
  constructor(buf) {
    this.buf = buf;
    this.dv  = new DataView(buf);
    this.pos = 0;
    this.proj = {
      version: '', versionInt: 0, title: 'Untitled', author: '', genre: '', comment: '',
      url: '', licensee: '', dataPath: '', createdOn: null, timeSpentHours: 0,
      loopActive: false, panLaw: 0, flBuild: 0,
      ppq: 96, tempo: 140, timeSigNum: 4, timeSigDen: 4,
      mainVolume: 100, mainPitch: 0, format: 0, numChannelsHeader: 0,
      channels: [], patterns: [], timeMarkers: [], arrangements: [], inserts: [],
      mixerParams: {}, effectsUsed: [], warnings: []
    };
    this.curCh      = null;
    this.curPat     = null;
    this.curArr     = null;
    this.curTrack   = null;
    this.curIns     = null;
    this.curSlot    = null;
    this.curMarker  = null;
    this.patternsByIid = new Map();
    this.inMixer    = false;
    this.pendingSlotPlugin = null;
    this.tempoCoarse = null;
    this.tempoFine   = null;
    this.tempoExact  = false;
  }

  u8()  { const v = this.dv.getUint8(this.pos); this.pos += 1; return v; }
  u16() { const v = this.dv.getUint16(this.pos, true); this.pos += 2; return v; }
  u32() { const v = this.dv.getUint32(this.pos, true); this.pos += 4; return v; }

  magic() { return String.fromCharCode(this.u8(), this.u8(), this.u8(), this.u8()); }

  varLen() {
    let n = 0, shift = 0, b;
    do { b = this.u8(); n |= (b & 0x7F) << shift; shift += 7; } while (b & 0x80);
    return n >>> 0;
  }

  decode(bytes) {
    if (bytes.length >= 2 && bytes.length % 2 === 0) {
      // FL 11.5+ stores text as UTF-16LE. Most high bytes are zero for Latin
      // text, but not all (e.g. U+2006), so use a majority rather than "all".
      let zeroOdd = 0;
      for (let i = 1; i < bytes.length; i += 2) { if (bytes[i] === 0) zeroOdd++; }
      if (zeroOdd * 4 >= (bytes.length / 2) * 3) {
        try {
          const s = new TextDecoder('utf-16le').decode(bytes);
          return s.replace(/\u0000+$/,'').trim();
        } catch (e) {}
      }
    }
    try { return new TextDecoder('utf-8').decode(bytes).replace(/\u0000+$/,'').trim(); } catch (e) {}
    return new TextDecoder('latin1').decode(bytes).replace(/\u0000+$/,'').trim();
  }

  ensureArrangement() {
    if (!this.curArr) this.switchArrangement(0);
    return this.curArr;
  }

  parse() {
    const m1 = this.magic();
    if (m1 !== 'FLhd') throw new Error(`Not a valid .flp file — header magic was "${m1}"`);
    this.u32();
    this.proj.format          = this.u16();
    this.proj.numChannelsHeader = this.u16();
    this.proj.ppq              = this.u16() || 96;

    const m2 = this.magic();
    if (m2 !== 'FLdt') throw new Error(`Expected FLdt chunk — got "${m2}"`);
    const dlen = this.u32();
    const end  = Math.min(this.pos + dlen, this.buf.byteLength);

    let safety = 0;
    this.skippedEvents = 0;
    while (this.pos < end - 1 && ++safety < 4000000) {
      const before = this.pos;
      try { this.parseEvent(end); }
      catch (e) {
        this.proj.warnings.push(`Parse stopped at offset ${before}: ${e.message}`);
        break;
      }
      if (this.pos <= before) break;
    }
    this.flushTimeMarker();
    this.finalizeTempo();
    this.finalizePatterns();
    this.finalizePlaylist();

    if (!this.proj.channels.length) this.proj.warnings.push('No channels were detected — the file may use an unsupported FLP revision.');
    if (this.skippedEvents) this.proj.warnings.push(`${this.skippedEvents} malformed event(s) were skipped without aborting the parse.`);
    return this.proj;
  }

  parseEvent(end) {
    const id = this.u8();
    if (id < 64) {
      this.safe(() => this.onByte(id, this.u8()));
    } else if (id < 128) {
      this.safe(() => this.onWord(id, this.u16()));
    } else if (id < 192) {
      this.safe(() => this.onDWord(id, this.u32()));
    } else {
      const len   = this.varLen();
      const start = this.pos;
      const safe  = Math.max(0, Math.min(len, this.buf.byteLength - this.pos));
      const bytes = new Uint8Array(this.buf, this.pos, safe);
      this.safe(() => this.onData(id, bytes, len));
      this.pos = start + len;
    }
  }

  safe(fn) {
    try { fn(); }
    catch (e) {
      this.skippedEvents++;
      if (this.skippedEvents <= 5) this.proj.warnings.push(`Ignored a malformed event: ${e.message}`);
    }
  }

  onByte(id, v) {
    switch (id) {
      case EV.MAIN_VOL:      this.proj.mainVolume = v; return;
      case EV.ARR_TSNUM:     this.proj.timeSigNum = v || 4; return;
      case EV.ARR_TSDEN:     this.proj.timeSigDen = v || 4; return;
      case EV.LOOP_ACTIVE:   this.proj.loopActive = v !== 0; return;
      case EV.PAN_LAW:       this.proj.panLaw = v; return;
      case EV.TM_NUMERATOR:  this.curMarker = this.curMarker || {}; this.curMarker.numerator = v; return;
      case EV.TM_DENOMINATOR:this.curMarker = this.curMarker || {}; this.curMarker.denominator = v; return;
      case EV.PAT_LOOPED:    if (this.curPat) this.curPat.looped = v !== 0; return;
      case EV.PLAY_TRUNCATED: this.proj.playTruncatedNotes = v !== 0; return;
    }
    const ch = this.curCh;
    if (!ch) return;
    switch (id) {
      case EV.ENABLED:   ch.enabled = v !== 0; break;
      case EV.VOL:       ch.volume  = v;       break;
      case EV.PAN:       ch.pan     = v - 64;  break;
      case EV.CHAN_TYPE: ch.type    = v; ch.kind = CHAN_KIND[v] || 'Unknown'; break;
    }
  }

  onWord(id, v) {
    switch (id) {
      case EV.TEMPO_OLD:   this.tempoCoarse = v; break;
      case EV.TEMPO_FINE:  this.tempoFine = v; break;
      case EV.CUR_PATTERN: this.switchPattern(v); break;
      case EV.MAIN_PITCH:  this.proj.mainPitch = v > 32767 ? v - 65536 : v; break;
      case EV.ARR_NEW:     this.switchArrangement(v); break;
      case EV.INS_ICON:
        this.ensureInsert().icon = v;
        break;
      case EV.SLOT_INDEX: {
        // A slot's plugin events (internal name, data, display name) come
        // *before* its SLOT_INDEX event, so the pending plugin is attached here.
        const ins = this.ensureInsert();
        const pending = this.pendingSlotPlugin || {};
        const slot = { index: v & 0xFF, pluginName: pending.name || pending.internalName || null, internalName: pending.internalName || null };
        ins.slots.push(slot);
        this.pendingSlotPlugin = null;
        break;
      }
      case EV.CUTOFF:       if (this.curCh) this.curCh.cutoff = v; break;
      case EV.RESONANCE:    if (this.curCh) this.curCh.resonance = v; break;
      case EV.PREAMP:       if (this.curCh) this.curCh.preamp = v; break;
      case EV.FADE_IN:      if (this.curCh) this.curCh.fadeIn = v; break;
      case EV.FADE_OUT:     if (this.curCh) this.curCh.fadeOut = v; break;
      case EV.STEREO_DELAY: if (this.curCh) this.curCh.stereoDelay = v; break;
      case EV.TIME_SHIFT:   if (this.curCh) this.curCh.timeShift = v; break;
      case EV.SWING:        this.proj.swing = v; break;
      case EV.CHAN_NEW:
        this.curCh = { iid: v, name: `Channel ${this.proj.channels.length + 1}`, volume: 100, pan: 0, enabled: true, muted: false, type: 0, kind: 'Sampler', color: 0, pluginName: null };
        this.proj.channels.push(this.curCh);
        this.curSlot = null;
        break;
    }
  }

  onDWord(id, v) {
    switch (id) {
      case EV.COLOR:
        if (this.curCh) this.curCh.color = v;
        break;
      case EV.PAT_COLOR:
        if (this.curPat) this.curPat.color = v;
        break;
      case EV.TEMPO_NEW:
        if (v > 0) { this.proj.tempo = v / 1000; this.tempoExact = true; }
        break;
      case EV.ROOT_NOTE:
        if (this.curCh) this.curCh.rootNote = v;
        break;
      case EV.FINE_TUNE:
        if (this.curCh) this.curCh.fineTune = v > 0x7FFFFFFF ? v - 0x100000000 : v;
        break;
      case EV.REVERB:
        if (this.curCh) this.curCh.reverb = v;
        break;
      case EV.GROUP_NUM:
        if (this.curCh) this.curCh.groupNum = v;
        break;
      case EV.RING_MOD:
        if (this.curCh) this.curCh.ringMod = v;
        break;
      case EV.CUT_GROUP:
        if (this.curCh) { this.curCh.cutGroupIn = v & 0xFFFF; this.curCh.cutGroupOut = (v >>> 16) & 0xFFFF; }
        break;
      case EV.DELAY_MOD_XY:
        if (this.curCh) this.curCh.delayModXY = v;
        break;
      case EV.STRETCH_TIME:
        if (this.curCh) this.curCh.stretchTime = v;
        break;
      case EV.SAMPLER_FLAGS:
        if (this.curCh) this.curCh.samplerFlags = v;
        break;
      case EV.LAYER_FLAGS:
        if (this.curCh) this.curCh.layerFlags = v;
        break;
      case EV.FL_BUILD:
        this.proj.flBuild = v;
        break;
      case EV.TM_POSITION:
        // POSITION opens a marker; its numerator/denominator/name follow it.
        this.flushTimeMarker();
        this.curMarker = { position: v };
        break;
      case EV.INS_OUTPUT:
        // OUTPUT is the last event of every insert.
        this.ensureInsert().output = v > 0x7FFFFFFF ? v - 0x100000000 : v;
        this.curIns = null;
        this.pendingSlotPlugin = null;
        break;
      case EV.INS_INPUT:
        this.ensureInsert().input = v > 0x7FFFFFFF ? v - 0x100000000 : v;
        break;
      case EV.INS_COLOR:
        this.ensureInsert().color = v;
        break;
    }
  }

  onData(id, bytes, len) {
    switch (id) {
      case EV.CHAN_NAME: {
        const name = this.decode(bytes);
        if (!this.curCh || this.curCh._namedAlready) {
          this.curCh = { iid: null, name: name || `Channel ${this.proj.channels.length + 1}`, volume: 100, pan: 0, enabled: true, muted: false, type: 0, kind: 'Sampler', color: 0, pluginName: null };
          this.proj.channels.push(this.curCh);
        } else if (name) {
          this.curCh.name = name;
        }
        this.curCh._namedAlready = true;
        break;
      }
      case EV.SAMPLE_PATH:
        if (this.curCh) this.curCh.samplePath = this.decode(bytes);
        break;
      case EV.PAT_NAME: {
        const name = this.decode(bytes);
        if (this.curPat && name) this.curPat.name = name;
        break;
      }
      case EV.TITLE:    { const s = this.decode(bytes); if (s) this.proj.title = s; break; }
      case EV.COMMENT:  this.proj.comment  = this.decode(bytes); break;
      case EV.ARTISTS:  this.proj.author   = this.decode(bytes); break;
      case EV.URL:      this.proj.url      = this.decode(bytes); break;
      case EV.LICENSEE: this.proj.licensee = this.decode(bytes); break;
      case EV.DATA_PATH:this.proj.dataPath = this.decode(bytes); break;
      case EV.VERSION: {
        const s = this.decode(bytes);
        this.proj.version = s;
        const parts = s.split('.').map(n => parseInt(n, 10) || 0);
        this.proj.versionInt = (parts[0] || 0) * 1000 + (parts[1] || 0) * 10 + (parts[2] || 0);
        break;
      }
      case EV.GENRE:        this.proj.genre = this.decode(bytes); break;
      case EV.PAT_NOTES:    this.parseNotes(bytes); break;
      case EV.CHAN_AUTOMATION: this.parseAutomation(bytes); break;
      case EV.PLUGIN_NAME: {
        // On a channel this is the channel's display name; in the mixer it is
        // the user-visible name of the effect in the slot that follows.
        const name = this.decode(bytes);
        if (this.inMixer) {
          this.pendingSlotPlugin = this.pendingSlotPlugin || {};
          if (name) this.pendingSlotPlugin.name = name;
        } else if (this.curCh && name) {
          this.curCh.name = name;
        }
        break;
      }
      case EV.INTERNAL_NAME: {
        // The plugin's own name ("Fruity Wrapper", "Sytrus", ...); empty for the
        // built-in Sampler / Audio Clip / Automation channels.
        const name = this.decode(bytes);
        if (this.inMixer) {
          this.pendingSlotPlugin = this.pendingSlotPlugin || {};
          if (name) this.pendingSlotPlugin.internalName = name;
        } else if (this.curCh && name) {
          this.curCh.pluginName = name;
        }
        if (name && !this.proj.effectsUsed.includes(name)) this.proj.effectsUsed.push(name);
        break;
      }
      case EV.TM_NAME:
        this.curMarker = this.curMarker || {};
        this.curMarker.name = this.decode(bytes);
        break;
      case EV.ARR_NAME:
        if (this.curArr) {
          const name = this.decode(bytes);
          if (name) this.curArr.name = name;
        }
        break;
      case EV.ARR_TRACK_NAME: {
        // A track's name follows its data event.
        const arr = this.ensureArrangement();
        const track = arr.tracks[arr.tracks.length - 1];
        const name = this.decode(bytes);
        if (track && name) track.name = name;
        break;
      }
      case EV.ARR_TRACK_DATA:
        this.parseTrackData(bytes);
        break;
      case EV.ARR_PLAYLIST:
        this.parsePlaylist(bytes);
        break;
      case EV.PROJECT_TIMESTAMP:
        this.parseTimestamp(bytes);
        break;
      case EV.INS_NAME: {
        const name = this.decode(bytes);
        if (name) this.ensureInsert().name = name;
        break;
      }
      case EV.INS_ROUTING:
        this.ensureInsert().routing = Array.from(bytes).map(b => b !== 0);
        break;
      case EV.INS_FLAGS:
        this.parseInsertFlags(bytes);
        break;
      case EV.MIXER_PARAMS:
        this.parseMixerParams(bytes);
        break;
    }
  }

  // Patterns are identified by a 1-based IID (the value of CUR_PATTERN);
  // playlist items refer to them by that IID, not by array index.
  switchPattern(iid) {
    let pat = this.patternsByIid.get(iid);
    if (!pat) {
      pat = { iid, id: iid, name: `Pattern ${iid}`, color: 0, notes: [], timeMarkers: [] };
      this.patternsByIid.set(iid, pat);
    }
    this.curPat = pat;
  }

  finalizePatterns() {
    this.proj.patterns = [...this.patternsByIid.values()].sort((a, b) => a.iid - b.iid);
    this.proj.patterns.forEach((pat, i) => { pat.id = i; });
  }

  finalizeTempo() {
    if (this.tempoExact) return;
    if (this.tempoCoarse > 0) this.proj.tempo = this.tempoCoarse + (this.tempoFine || 0) / 1000;
  }

  switchArrangement(idx) {
    while (this.proj.arrangements.length <= idx) {
      this.proj.arrangements.push({ id: this.proj.arrangements.length, name: `Arrangement ${this.proj.arrangements.length + 1}`, tracks: [], playlistItems: [], timeMarkers: [] });
    }
    this.flushTimeMarker();
    this.curArr = this.proj.arrangements[idx];
    this.curTrack = null;
  }

  ensureInsert() {
    this.inMixer = true;
    if (!this.curIns) {
      const index = this.proj.inserts.length;
      this.curIns = { index, name: index === 0 ? 'Master' : `Insert ${index}`, color: 0, icon: 0, output: -1, input: -1, enabled: true, routing: [], slots: [] };
      this.proj.inserts.push(this.curIns);
    }
    return this.curIns;
  }

  flushTimeMarker() {
    const m = this.curMarker;
    this.curMarker = null;
    if (!m || m.position === undefined) return;
    // The top byte of the position is the marker's action (0 = plain marker,
    // 8 = time signature; other values are loop / pause / punch markers).
    const action = m.position >>> 24;
    const marker = {
      position: m.position & 0x00FFFFFF,
      name: m.name || '',
      type: action === 8 ? 'signature' : 'marker',
      action,
      numerator: m.numerator,
      denominator: m.denominator,
    };
    // Markers seen before the first arrangement belong to the current pattern.
    if (!this.curArr && this.curPat) this.curPat.timeMarkers.push(marker);
    else {
      this.proj.timeMarkers.push(marker);
      if (this.curArr) this.curArr.timeMarkers.push(marker);
    }
  }

  parseNotes(bytes) {
    if (!this.curPat || bytes.length < 24) return;

    if (bytes.length % 24 !== 0) {
      this.proj.warnings.push(`Note block of ${bytes.length} bytes doesn't divide evenly by 24 — this FL version may use a different note struct; notes in "${this.curPat.name}" were skipped.`);
      return;
    }

    const count = Math.floor(bytes.length / 24);
    let slideCount = 0;
    for (let i = 0; i < count; i++) {
      const o = i * 24;
      const dv = new DataView(bytes.buffer, bytes.byteOffset + o, 24);

      const position    = dv.getUint32(0, true);
      const flags       = dv.getUint16(4, true);
      const rackChannel = dv.getUint16(6, true);
      const length      = dv.getUint32(8, true);
      const key         = dv.getUint16(12, true);
      const group       = dv.getUint16(14, true);
      const finePitch   = dv.getUint8(16);
      const release     = dv.getUint8(18);
      const midiChannel = dv.getUint8(19);
      const pan         = dv.getUint8(20);
      const velocity    = dv.getUint8(21);
      const modX        = dv.getUint8(22);
      const modY        = dv.getUint8(23);
      const slide       = (flags & 0x0008) !== 0;

      if (length <= 0 || length > this.proj.ppq * 256) continue;
      if (key > 131) continue;
      if (slide) slideCount++;

      this.curPat.notes.push({ position, length, key, finePitch, release, pan, velocity, group, midiChannel, channel: rackChannel, flags, slide, modX, modY });
    }
    if (slideCount) this.curPat.slideCount = (this.curPat.slideCount || 0) + slideCount;
  }

  parseAutomation(bytes) {
    if (!this.curCh || bytes.length < 21) return;
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
    const lfoAmount = dv.getInt32(4, true);
    const pointCountOffset = 17;
    if (bytes.length < pointCountOffset + 4) return;
    const pointCount = dv.getUint32(pointCountOffset, true);
    const points = [];
    let cursor = pointCountOffset + 4;
    let position = 0;
    const maxPoints = Math.min(pointCount, Math.floor((bytes.length - cursor) / 24));
    for (let i = 0; i < maxPoints; i++) {
      if (cursor + 24 > bytes.length) break;
      const offset = dv.getFloat64(cursor, true);
      const value  = dv.getFloat64(cursor + 8, true);
      const tension = dv.getFloat32(cursor + 16, true);
      position += offset;
      points.push({ position, value, tension });
      cursor += 24;
    }
    this.curCh.automation = { lfoAmount, points };
  }

  parseTimestamp(bytes) {
    if (bytes.length < 16) return;
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
    const createdOnDays = dv.getFloat64(0, true);
    const timeSpentDays = dv.getFloat64(8, true);
    this.proj.createdOn = delphiDateToJs(createdOnDays);
    this.proj.timeSpentHours = timeSpentDays * 24;
  }

  parseTrackData(bytes) {
    const arr = this.ensureArrangement();
    if (bytes.length < 13) return;
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
    const track = {
      index: arr.tracks.length,
      _row: arr.tracks.length,
      name: `Track ${arr.tracks.length + 1}`,
      color: bytes.length >= 8 ? dv.getUint32(4, true) : 0,
      icon: bytes.length >= 12 ? dv.getUint32(8, true) : 0,
      enabled: bytes.length >= 13 ? dv.getUint8(12) !== 0 : true,
      items: [],
    };
    arr.tracks.push(track);
  }

  parsePlaylist(bytes) {
    const arr = this.ensureArrangement();
    // FL 21 grew playlist items from 32 to 60 bytes. Prefer the version, since
    // some sizes (e.g. 480 bytes) divide evenly by both.
    const byVersion = this.proj.versionInt ? (this.proj.versionInt >= 21000 ? 60 : 32) : 0;
    const stride = byVersion && bytes.length % byVersion === 0 ? byVersion
      : bytes.length % 60 === 0 ? 60 : 32;
    if (bytes.length % stride !== 0) {
      this.proj.warnings.push(`Playlist block of ${bytes.length} bytes doesn't divide evenly by ${stride} — items in arrangement "${arr.name}" were skipped.`);
      return;
    }
    const count = Math.floor(bytes.length / stride);
    for (let i = 0; i < count; i++) {
      const o = i * stride;
      const dv = new DataView(bytes.buffer, bytes.byteOffset + o, stride);
      const position    = dv.getUint32(0, true);
      const patternBase = dv.getUint16(4, true);
      const itemIndex   = dv.getUint16(6, true);
      const length      = dv.getUint32(8, true);
      const trackRvIdx  = dv.getUint16(12, true);
      const group       = dv.getUint16(14, true);
      const startOffset = dv.getFloat32(24, true);
      const endOffset   = dv.getFloat32(28, true);
      arr.playlistItems.push({ position, patternBase, itemIndex, length, trackRvIdx, group, startOffset, endOffset });
    }
  }

  finalizePlaylist() {
    const maxTrackIdx = this.proj.versionInt >= 12091 ? 499 : 198;
    for (const arr of this.proj.arrangements) {
      for (const item of arr.playlistItems) {
        const row = maxTrackIdx - item.trackRvIdx;
        let label = 'Unknown';
        let kind = 'pattern';
        let patternIid = null;
        if (item.itemIndex > item.patternBase) {
          patternIid = item.itemIndex - item.patternBase;
          const pat = this.patternsByIid.get(patternIid);
          label = pat ? pat.name : `Pattern ${patternIid}`;
          kind = 'pattern';
        } else {
          const ch = this.proj.channels.find(c => c.iid === item.itemIndex);
          label = ch ? ch.name : `Channel #${item.itemIndex}`;
          kind = 'channel';
        }
        // Track N is the N-th TRACK_DATA event of the arrangement.
        let track = arr.tracks.find(t => t._row === row);
        if (!track) {
          track = { index: arr.tracks.length, name: `Track ${row + 1}`, color: 0, icon: 0, enabled: true, items: [], _row: row };
          arr.tracks.push(track);
        }
        const startOffset = item.startOffset > 0 ? Math.round(item.startOffset) : 0;
        track.items.push({ position: item.position, length: item.length, label, kind, patternIid, startOffset, group: item.group });
      }
    }
  }

  parseInsertFlags(bytes) {
    if (!this.curIns || bytes.length < 8) return;
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
    const flags = dv.getUint32(4, true);
    this.curIns.enabled = (flags & (1 << 3)) !== 0;
    this.curIns.solo = (flags & (1 << 12)) !== 0;
    this.curIns.locked = (flags & (1 << 11)) !== 0;
  }

  parseMixerParams(bytes) {
    if (bytes.length < 12) return;
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
    const count = Math.floor(bytes.length / 12);
    const params = {};
    for (let i = 0; i < count; i++) {
      const o = i * 12;
      const paramId    = dv.getUint8(o + 4);
      const channelData = dv.getUint16(o + 6, true);
      const msg        = dv.getInt32(o + 8, true);
      const insertIdx  = (channelData >> 6) & 0x7F;
      const slotIdx    = channelData & 0x3F;
      if (!params[insertIdx]) params[insertIdx] = { slots: {}, sends: {} };
      const bucket = params[insertIdx];
      if (paramId === MIXER_PARAM_ID.SLOT_ENABLED || paramId === MIXER_PARAM_ID.SLOT_MIX) {
        if (!bucket.slots[slotIdx]) bucket.slots[slotIdx] = {};
        bucket.slots[slotIdx][paramId === MIXER_PARAM_ID.SLOT_ENABLED ? 'enabled' : 'mix'] = msg;
      } else if (paramId >= MIXER_PARAM_ID.SEND_START && paramId <= MIXER_PARAM_ID.SEND_END) {
        bucket.sends[paramId - MIXER_PARAM_ID.SEND_START] = msg;
      } else if (paramId === MIXER_PARAM_ID.VOLUME) {
        bucket.volume = msg;
      } else if (paramId === MIXER_PARAM_ID.PAN) {
        bucket.pan = msg;
      } else if (paramId === MIXER_PARAM_ID.STEREO_SEP) {
        bucket.stereoSep = msg;
      }
    }
    this.proj.mixerParams = params;
  }
}

// ---------------------------------------------------------------------------
// FL Studio Mobile (.flm) container
//
// The file is the 4-byte magic "10LF" followed by chunks: a 4-byte ASCII tag,
// a u32 little-endian payload length, then the payload. Some chunks are
// containers whose payload starts with a fixed prefix and then holds child
// chunks:
//
//   RACK  u32 channel kind + "10KR"     (instrument / effect rack)
//   CHNL  u32 channel kind + "20HC"     (channel: CHHD, SEND, TRKH...)
//   TRKH  (no prefix)                   (one lane: DESc, then CLIPs)
//   CLIP  u32 start tick + "20LC"       (CLHd, ZOOM, EVN2...)
//   RSMP  "10MS" + u32 last slot id     (drum kit)
//
// Note positions are ticks at 128 per beat. EVN2 holds a u16 record size
// (20) followed by records:
//   u32 position (ticks, relative to the clip start)
//   f64 length (beats)
//   i16 key (MIDI note; drum pad on drum lanes)
//   u8  velocity (/255)   u8 pan (/255, 127 = centre)
//   u16 pitch (0x7FFF = centre)
//   u8  repeat            u8 slide (1 = slide)
//
// Everything about this format comes from independent reverse engineering;
// Image-Line has not published it.
// ---------------------------------------------------------------------------

const FLM_PPQ = 128;
const FLM_VERSION = '4.10.15';
const FLM_KIND = { MASTER: 0x000, SEND: 0x080, INSTRUMENT: 0x100 };
const FLM_LANE = { NOTES: 0, AUTOMATION: 1, AUDIO: 2, DRUMS: 3 };
const FLM_PITCH_CENTRE = 0x7FFF;
const FLM_LEVEL_0DB = 0.8531;
const FLM_CONTAINERS = {
  RACK: { prefix: 8 }, CHNL: { prefix: 8 }, CLIP: { prefix: 8 }, RSMP: { prefix: 8 },
  TRKH: { prefix: 0 }, HDTk: { prefix: 0 },
};

function isTagByte(c) { return c >= 0x20 && c <= 0x7E; }

// Walks the children of [start, end). Returns null unless the chunks tile the
// range exactly, which is how containers are told apart from leaf payloads.
function readFlmChunks(bytes, dv, start, end, depth = 0) {
  if (depth > 16) return null;
  const out = [];
  let off = start;
  while (off < end) {
    if (off + 8 > end) return null;
    for (let i = 0; i < 4; i++) if (!isTagByte(bytes[off + i])) return null;
    const tag = String.fromCharCode(bytes[off], bytes[off + 1], bytes[off + 2], bytes[off + 3]);
    const len = dv.getUint32(off + 4, true);
    const payloadStart = off + 8;
    const payloadEnd = payloadStart + len;
    if (payloadEnd > end) return null;
    const node = { tag, offset: off, start: payloadStart, end: payloadEnd, length: len, children: null, prefix: null };
    const spec = FLM_CONTAINERS[tag];
    if (spec) {
      const childStart = payloadStart + spec.prefix;
      if (childStart <= payloadEnd) {
        node.children = readFlmChunks(bytes, dv, childStart, payloadEnd, depth + 1);
        if (node.children && spec.prefix) node.prefix = bytes.subarray(payloadStart, childStart);
      }
    }
    out.push(node);
    off = payloadEnd;
  }
  return out;
}

class FlmReader {
  constructor(bytes, start = 0, end = bytes.length) {
    this.bytes = bytes;
    this.dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    this.pos = start;
    this.end = end;
  }
  left() { return this.end - this.pos; }
  need(n) { if (this.pos + n > this.end) throw new Error('chunk too short'); }
  u8()  { this.need(1); return this.bytes[this.pos++]; }
  u16() { this.need(2); const v = this.dv.getUint16(this.pos, true); this.pos += 2; return v; }
  i16() { this.need(2); const v = this.dv.getInt16(this.pos, true); this.pos += 2; return v; }
  u32() { this.need(4); const v = this.dv.getUint32(this.pos, true); this.pos += 4; return v; }
  i32() { this.need(4); const v = this.dv.getInt32(this.pos, true); this.pos += 4; return v; }
  f32() { this.need(4); const v = this.dv.getFloat32(this.pos, true); this.pos += 4; return v; }
  f64() { this.need(8); const v = this.dv.getFloat64(this.pos, true); this.pos += 8; return v; }
  skip(n) { this.need(n); this.pos += n; }
  text(raw) {
    let end = raw.indexOf(0);
    if (end < 0) end = raw.length;
    return new TextDecoder('utf-8').decode(raw.subarray(0, end)).trim();
  }
  char(n) { this.need(n); const raw = this.bytes.subarray(this.pos, this.pos + n); this.pos += n; return this.text(raw); }
  vstr32() {
    const n = this.u32();
    if (n > this.left()) throw new Error('string too long');
    const raw = this.bytes.subarray(this.pos, this.pos + n); this.pos += n;
    return this.text(raw);
  }
}

class FLMParser {
  constructor(buf) {
    this.buf = buf;
    this.bytes = new Uint8Array(buf);
    this.dv = new DataView(buf);
  }

  parse() {
    const b = this.bytes;
    if (b.length < 12 || String.fromCharCode(b[0], b[1], b[2], b[3]) !== '10LF') {
      const magic = new TextDecoder('latin1').decode(b.subarray(0, 8));
      throw new Error(`Not a recognized FLM file — header magic was "${magic}" (expected "10LF")`);
    }
    const chunks = readFlmChunks(b, this.dv, 4, b.length);
    if (!chunks || !chunks.some(c => c.tag === 'HEAD')) {
      const proj = new LegacyFLMParser(this.buf).parse();
      proj.warnings.unshift('The chunk lengths in this file do not line up (it may have been written by an older version of this converter), so it was read with the tolerant legacy scanner.');
      return proj;
    }
    return this.fromChunks(chunks);
  }

  newProject() {
    return {
      version: '', versionInt: 0, title: 'Untitled', author: '', genre: '', comment: '',
      url: '', licensee: '', dataPath: '', createdOn: null, timeSpentHours: 0,
      loopActive: false, panLaw: 0, flBuild: 0,
      ppq: FLM_PPQ, tempo: 140, timeSigNum: 4, timeSigDen: 4,
      mainVolume: 100, mainPitch: 0, format: 0, numChannelsHeader: 0,
      channels: [], patterns: [], timeMarkers: [], arrangements: [], inserts: [],
      mixerParams: {}, effectsUsed: [], warnings: [], source: 'flm',
    };
  }

  fromChunks(chunks) {
    const proj = this.newProject();
    const racks = [];
    const chnls = [];
    for (const c of chunks) {
      switch (c.tag) {
        case 'HEAD': this.readHead(c, proj); break;
        case 'TDIV': if (c.length >= 2) proj.timeSigNum = this.bytes[c.start + 1] || 4; break;
        case 'META': this.readMeta(c, proj); break;
        case 'RACK': racks.push(c); break;
        case 'CHNL': chnls.push(c); break;
      }
    }

    const arrangement = { id: 0, name: 'Playlist', tracks: [], playlistItems: [], timeMarkers: [] };
    chnls.forEach((c, i) => this.readChannel(c, racks[i], proj, arrangement));
    proj.channels.sort((a, b) => a._row - b._row);
    arrangement.tracks.sort((a, b) => a._row - b._row);
    arrangement.tracks.forEach((t, i) => { t.index = i; });
    if (arrangement.tracks.length) proj.arrangements.push(arrangement);
    proj.patterns.forEach((p, i) => { p.id = i; });

    racks.forEach(r => this.collectPresets(r, proj));
    if (!proj.channels.length) proj.warnings.push('No channels were decoded — this FLM revision may differ from the ones this parser knows.');
    return proj;
  }

  readHead(c, proj) {
    const r = new FlmReader(this.bytes, c.start, c.end);
    try {
      r.i32(); r.i32();
      proj.title = r.char(256) || 'Untitled';
      const tempo = r.f64();
      if (tempo >= 10 && tempo <= 999) proj.tempo = tempo;
      const loopStart = r.f64(), loopEnd = r.f64();
      proj.loopActive = loopEnd > loopStart;
      r.f64();
      for (let i = 0; i < 4; i++) r.f64();
      r.skip(16);
      proj.keyRoot = r.i32();
      proj.keyScale = r.i32();
      r.u8(); proj.playTruncatedNotes = r.u8() !== 0;
      if (r.left() >= 4) {
        r.u32();
        if (r.left() >= 4) proj.version = 'FL Studio Mobile ' + r.vstr32();
      }
    } catch (e) {
      proj.warnings.push(`HEAD chunk was shorter than expected (${c.length} bytes).`);
    }
  }

  readMeta(c, proj) {
    const r = new FlmReader(this.bytes, c.start, c.end);
    try {
      r.char(256); // created
      proj.timeSpentHours = r.f64() / 3600;
      proj.author = r.char(256);
      const shownTitle = r.char(256);
      if (shownTitle && (!proj.title || proj.title === 'Untitled')) proj.title = shownTitle;
      r.u8();
      proj.url = r.char(2048);
    } catch (e) { /* optional chunk */ }
  }

  readChannel(c, rack, proj, arrangement) {
    const kindWord = c.prefix ? new DataView(c.prefix.buffer, c.prefix.byteOffset, 4).getUint32(0, true) : FLM_KIND.INSTRUMENT;
    const ch = {
      iid: proj.channels.length, name: `Channel ${proj.channels.length + 1}`, volume: 100, pan: 0,
      enabled: true, muted: false, type: 0, kind: kindWord === FLM_KIND.MASTER ? 'Master' : kindWord === FLM_KIND.SEND ? 'Send' : 'FLM',
      color: 0, pluginName: null, _row: proj.channels.length,
    };
    proj.channels.push(ch);
    if (rack) this.readRackParams(rack, ch);
    for (const child of c.children || []) {
      if (child.tag === 'CHHD') this.readChannelHeader(child, ch);
    }
    let laneNo = 0;
    for (const child of c.children || []) {
      if (child.tag !== 'TRKH' && child.tag !== 'HDTk') continue;
      this.readLane(child, ch, proj, arrangement, laneNo++);
    }
    if (ch.kind === 'FLM') {
      const own = proj.patterns.filter(p => p.channelIid === ch.iid);
      ch.kind = own.some(p => p.notes.length) ? 'Instrument' : own.some(p => p.audioPath) ? 'Audio' : 'Instrument';
    }
  }

  readRackParams(rack, ch) {
    const rprm = (rack.children || []).find(k => k.tag === 'RPRM');
    if (!rprm || rprm.length < 8) return;
    const r = new FlmReader(this.bytes, rprm.start, rprm.end);
    const level = r.f32(), pan = r.f32();
    if (isFinite(level)) ch.volume = Math.round(Math.max(0, Math.min(1, level)) / FLM_LEVEL_0DB * 100);
    if (isFinite(pan)) ch.pan = Math.round((Math.max(0, Math.min(1, pan)) - 0.5) * 128);
    if (rprm.length >= 12) ch.muted = r.f32() >= 0.5;
  }

  readChannelHeader(c, ch) {
    const r = new FlmReader(this.bytes, c.start, c.end);
    try {
      const display = r.char(1024);
      if (display) ch.name = display;
      r.u32();
      ch._row = r.f64();
      ch.hue = r.f32();
      r.f64(); r.f64(); r.u32(); r.u32(); r.skip(16);
      ch.flmId = r.i32();
      const names = [];
      for (let i = 0; i < 3 && r.left() >= 4; i++) names.push(r.vstr32());
      const [base = '', preset = '', custom = ''] = names;
      const best = [custom, preset, base, display].find(n => n);
      if (best) ch.name = best;
      if (preset) ch.pluginName = preset;
    } catch (e) { /* older, shorter header: keep what was read */ }
    if (ch.kind === 'Master' && (!ch.name || /^Channel /.test(ch.name))) ch.name = 'MASTER';
  }

  readLane(c, ch, proj, arrangement, laneNo) {
    const kids = c.children || [];
    const desc = kids.find(k => k.tag === 'DESc');
    let laneKind = FLM_LANE.NOTES;
    let label = '';
    if (desc && desc.length >= 1) {
      laneKind = this.bytes[desc.start];
      if (desc.length >= 1052) {
        const r = new FlmReader(this.bytes, desc.start + 28, desc.end);
        label = r.char(1024);
      }
    }
    const track = {
      index: 0, _row: ch._row + laneNo / 100, name: label || (laneNo ? `${ch.name} ${laneNo + 1}` : ch.name),
      color: 0, icon: 0, enabled: true, items: [],
    };
    for (const clip of kids) {
      if (clip.tag !== 'CLIP') continue;
      const pat = this.readClip(clip, laneKind, ch, proj);
      if (!pat) continue;
      track.items.push({ position: pat._start, length: pat._length, label: pat.name, kind: 'pattern', patternIid: pat.iid, startOffset: 0 });
    }
    if (track.items.length) arrangement.tracks.push(track);
  }

  readClip(c, laneKind, ch, proj) {
    const start = c.prefix ? new DataView(c.prefix.buffer, c.prefix.byteOffset, 4).getUint32(0, true) : 0;
    const iid = proj.patterns.length + 1;
    const pat = {
      iid, id: iid - 1, name: `${ch.name} #${proj.patterns.filter(p => p.channelIid === ch.iid).length + 1}`,
      color: 0, notes: [], timeMarkers: [], channelIid: ch.iid, _start: start, _length: 0,
    };
    let lengthBeats = 0, offsetBeats = 0;
    for (const k of c.children || []) {
      if (k.tag === 'CLHd' && k.length >= 24) {
        const r = new FlmReader(this.bytes, k.start, k.end);
        const visible = r.f64(), loop = r.f64();
        offsetBeats = r.f64();
        lengthBeats = visible > 0 ? visible : loop;
        if (k.length >= 37) { r.u32(); r.f64(); pat.muted = r.u8() !== 0; }
      } else if (k.tag === 'EVN2' && (laneKind === FLM_LANE.NOTES || laneKind === FLM_LANE.DRUMS)) {
        this.readEvents(k.start, k.end, true, laneKind, pat, ch);
      } else if (k.tag === 'EVNT' && (laneKind === FLM_LANE.NOTES || laneKind === FLM_LANE.DRUMS)) {
        this.readEvents(k.start, k.end, false, laneKind, pat, ch);
      } else if (k.tag === 'CLSm') {
        const path = this.findSamplePath(k);
        if (path) { pat.audioPath = path; pat.name = path.split(/[\\/]/).pop() || pat.name; }
      }
    }
    const offsetTicks = Math.round(offsetBeats * FLM_PPQ);
    if (offsetTicks) pat.notes.forEach(n => { n.position -= offsetTicks; });
    pat.notes = pat.notes.filter(n => n.position >= 0);
    const lastEnd = pat.notes.reduce((m, n) => Math.max(m, n.position + n.length), 0);
    pat._length = Math.max(Math.round(lengthBeats * FLM_PPQ), lastEnd, FLM_PPQ);
    if (!pat.notes.length && !pat.audioPath) return null;
    proj.patterns.push(pat);
    return pat;
  }

  readEvents(start, end, sized, laneKind, pat, ch) {
    let size = 20, off = start;
    if (sized) {
      if (end - start < 2) return;
      size = this.dv.getUint16(start, true);
      off = start + 2;
      if (size === 0) return;
      if (size < 14) { pat.warning = `unexpected EVN2 record size ${size}`; return; }
    }
    for (; off + size <= end; off += size) {
      const r = new FlmReader(this.bytes, off, off + size);
      const position = r.u32();
      const lengthBeats = r.f64();
      const key = r.i16();
      const vel = size >= 15 ? r.u8() : 204;
      const pan = size >= 16 ? r.u8() : 127;
      const pitch = size >= 18 ? r.u16() : FLM_PITCH_CENTRE;
      if (size >= 19) r.u8();
      const slide = size >= 20 ? r.u8() !== 0 : false;
      const isDrum = laneKind === FLM_LANE.DRUMS;
      const midiKey = isDrum ? 36 + Math.max(0, key) : key;
      if (midiKey < 0 || midiKey > 131 || !(lengthBeats >= 0) || lengthBeats > 4096) continue;
      pat.notes.push({
        position,
        length: Math.max(1, Math.round(lengthBeats * FLM_PPQ)),
        key: midiKey,
        velocity: Math.max(1, Math.min(128, Math.round(vel * 128 / 255))),
        pan: Math.max(0, Math.min(128, Math.round(pan * 64 / 127))),
        release: 64, finePitch: 120, group: 0, midiChannel: 0,
        channel: ch.iid, flags: slide ? 0x08 : 0, slide,
        flmPitch: pitch,
      });
    }
  }

  findSamplePath(node) {
    const stack = [node];
    while (stack.length) {
      const n = stack.pop();
      if (n.tag === 'PTH1' && n.length > 2) {
        const raw = this.bytes.subarray(n.start, n.end);
        const txt = new TextDecoder('utf-8').decode(raw).replace(/[\u0000-\u001F]/g, ' ').trim();
        const m = txt.match(/[^\s].*$/);
        if (m) return m[0].replace(/^@[RL]@\s*/, '');
      }
      // Sample slots are containers with a magic prefix we do not model; try to
      // find their children by scanning for a tiling start.
      if (!n.children && (n.tag === 'CLSm' || n.tag === 'SMPl')) {
        for (const pre of [8, 4, 0]) {
          const kids = readFlmChunks(this.bytes, this.dv, n.start + pre, n.end, 1);
          if (kids) { kids.forEach(k => stack.push(k)); break; }
        }
      } else if (n.children) n.children.forEach(k => stack.push(k));
    }
    return null;
  }

  collectPresets(rack, proj) {
    for (const mod of rack.children || []) {
      if (mod.tag !== 'RMOd' && mod.tag !== 'RMOD') continue;
      const kids = readFlmChunks(this.bytes, this.dv, mod.start + 8, mod.end, 1) || [];
      const desc = kids.find(k => k.tag === 'DESC');
      if (!desc || desc.length < 512) continue;
      const r = new FlmReader(this.bytes, desc.start, desc.end);
      r.char(256);
      const preset = r.char(256);
      const base = preset.split(/[\\/]/).pop().replace(/\.(dwp|flmpst)$/i, '');
      if (base && base !== '<empty>' && !proj.effectsUsed.includes(base)) proj.effectsUsed.push(base);
    }
  }
}

// Byte buffer that patches chunk lengths after the payload is written, so
// every length in the file is exact by construction.
class FlmByteWriter {
  constructor() { this.buf = new Uint8Array(1024); this.len = 0; }
  grow(n) {
    if (this.len + n <= this.buf.length) return;
    let cap = this.buf.length * 2;
    while (cap < this.len + n) cap *= 2;
    const next = new Uint8Array(cap); next.set(this.buf.subarray(0, this.len)); this.buf = next;
  }
  dv() { return new DataView(this.buf.buffer); }
  u8(v)  { this.grow(1); this.buf[this.len++] = v & 0xFF; }
  u16(v) { this.grow(2); this.dv().setUint16(this.len, v & 0xFFFF, true); this.len += 2; }
  i16(v) { this.grow(2); this.dv().setInt16(this.len, v, true); this.len += 2; }
  u32(v) { this.grow(4); this.dv().setUint32(this.len, v >>> 0, true); this.len += 4; }
  i32(v) { this.grow(4); this.dv().setInt32(this.len, v | 0, true); this.len += 4; }
  f32(v) { this.grow(4); this.dv().setFloat32(this.len, v, true); this.len += 4; }
  f64(v) { this.grow(8); this.dv().setFloat64(this.len, v, true); this.len += 8; }
  raw(bytes) { this.grow(bytes.length); this.buf.set(bytes, this.len); this.len += bytes.length; }
  ascii(s) { for (let i = 0; i < s.length; i++) this.u8(s.charCodeAt(i)); }
  zeros(n) { this.grow(n); this.buf.fill(0, this.len, this.len + n); this.len += n; }
  // Fixed-size, NUL-padded UTF-8 string; truncated on a character boundary.
  char(str, size) {
    const enc = new TextEncoder().encode(String(str ?? ''));
    let n = Math.min(enc.length, size - 1);
    while (n > 0 && (enc[n] & 0xC0) === 0x80) n--;
    this.raw(enc.subarray(0, n));
    this.zeros(size - n);
  }
  vstr32(str) { const enc = new TextEncoder().encode(String(str ?? '')); this.u32(enc.length); this.raw(enc); }
  chunk(tag, fn) {
    if (tag.length !== 4) throw new Error(`bad chunk tag ${tag}`);
    this.ascii(tag);
    const at = this.len;
    this.u32(0);
    fn(this);
    this.dv().setUint32(at, this.len - at - 4, true);
  }
  bytes() { return this.buf.slice(0, this.len); }
}

class RealFlmWriter {
  constructor(proj) { this.proj = proj; }

  build(options = {}) {
    const { channelFilter = null, patternFilter = null, arrangementIndex = null } = options;
    const p = this.proj;
    const ppq = p.ppq || 96;
    const toTicks = t => Math.max(0, Math.round(t * FLM_PPQ / ppq));
    const timeline = buildTimeline(p, { channelFilter, patternFilter, arrangementIndex });

    // Channels: MASTER first (id 0), then every included non-master channel.
    const isMaster = ch => ch.kind === 'Master' || /^master$/i.test(ch.name || '');
    const masterSrc = p.channels.find(isMaster);
    const channels = [{ src: masterSrc || null, name: 'MASTER', kind: FLM_KIND.MASTER, id: 0, clips: [] }];
    p.channels.forEach((ch, i) => {
      if (isMaster(ch)) return;
      if (channelFilter && !channelFilter.has(i)) return;
      channels.push({ src: ch, srcIdx: i, name: ch.name || `Channel ${i + 1}`, kind: FLM_KIND.INSTRUMENT, id: channels.length, clips: [] });
    });
    const byIdx = new Map(channels.filter(c => c.srcIdx !== undefined).map(c => [c.srcIdx, c]));
    timeline.clips.forEach(clip => { const c = byIdx.get(clip.channelIdx); if (c) c.clips.push(clip); });

    const w = new FlmByteWriter();
    w.ascii('10LF');
    w.chunk('HEAD', w => this.writeHead(w, p, channels.length));
    w.chunk('KEYB', w => this.writeKeyboard(w));
    w.chunk('TDIV', w => { w.u8(4); w.u8(Math.max(1, Math.min(255, p.timeSigNum || 4))); });
    channels.forEach(c => w.chunk('RACK', w => this.writeRack(w, c)));
    channels.forEach((c, row) => w.chunk('CHNL', w => this.writeChannel(w, c, row, toTicks)));
    return w.bytes();
  }

  writeHead(w, p, channelCount) {
    w.i32(0);                       // selected channel
    w.i32(0);                       // last send bus
    w.char(p.title || 'Untitled', 256);
    w.f64(Math.max(10, Math.min(999, p.tempo || 140)));
    w.f64(0); w.f64(0);             // play loop (none)
    w.f64(0);                       // playhead (beats)
    [0, 0, 0.01, 0.02].forEach(v => w.f64(v)); // playlist scroll x/y, zoom x/y
    w.zeros(16);                    // GUID: zero is replaced with a random one on load
    w.i32(0); w.i32(0);             // key root, scale
    w.u8(1);                        // show sharps
    w.u8(p.playTruncatedNotes === false ? 0 : 1);
    w.i32(channelCount);            // next channel id
    w.vstr32(FLM_VERSION);
  }

  writeKeyboard(w) {
    // The default chord pad set: the diatonic triads of C major (I ii iii IV V vi).
    const chords = [0, 2, 4, 5, 7, 9].map((baseNote, i) => ({ baseNote, extensions: [], octave: 3, quality: [0, 1, 1, 0, 0, 1][i] }));
    w.vstr32(JSON.stringify({ chords }, null, 4));
    w.u32(0);          // vertical mode: chords
    w.u32(0);          // chord set state: default
    w.vstr32('Major');
    w.i32(0);          // octave shift
    w.f32(0.5);        // velocity
    w.f32(0);          // timing
    w.u8(0);           // hold
  }

  writeRack(w, c) {
    w.u32(c.kind);
    w.ascii('10KR');
    w.chunk('RHED', w => { w.i32(-1); w.i32(1); w.i32(0); w.i32(0); });
    w.chunk('RPRM', w => {
      const vol = c.src ? (c.src.volume ?? 100) : 100;
      const pan = c.src ? (c.src.pan ?? 0) : 0;
      w.f32(Math.max(0, Math.min(1, FLM_LEVEL_0DB * vol / 100)));
      w.f32(Math.max(0, Math.min(1, 0.5 + pan / 128)));
      w.f32(c.src && (c.src.muted || c.src.enabled === false) ? 1 : 0); // mute
      w.f32(0);   // solo
      w.f32(0.5); // pitch bend
      w.f32(0);   // aftertouch
    });
  }

  writeChannel(w, c, row, toTicks) {
    w.u32(c.kind);
    w.ascii('20HC');
    const base = c.kind === FLM_KIND.MASTER ? 'MASTER' : `Instrument ${c.id}`;
    w.chunk('CHHD', w => {
      w.char(c.name, 1024);
      w.u32(0);                    // zipped
      w.f64(row);                  // playlist row
      w.f32(c.kind === FLM_KIND.MASTER ? 0 : (0.6 + c.id * 0.618034) % 1); // hue
      w.f64(0); w.f64(0);          // view
      w.u32(0); w.u32(0);          // input monitoring, record armed
      w.zeros(16);                 // GUID
      w.i32(c.id);
      w.vstr32(base);
      w.vstr32('');                // preset name
      w.vstr32(c.name === base ? '' : c.name);
    });
    if (c.kind !== FLM_KIND.MASTER) {
      w.chunk('SEND', w => { w.i32(0); w.f32(1); w.f32(1); w.f32(1); w.f32(FLM_LEVEL_0DB); w.f32(FLM_LEVEL_0DB); });
      w.chunk('TRKH', w => this.writeLane(w, c, toTicks));
    }
  }

  writeLane(w, c, toTicks) {
    w.chunk('DESc', w => {
      w.u8(FLM_LANE.NOTES); w.u8(0); w.u16(0);
      w.i32(-1); w.i32(-1);        // automation target: none
      w.f64(0);                    // swing
      w.u32(c.clips.length);       // last clip id
      w.u32(c.clips.length ? 1 : 0);
      w.char('', 1024);
      w.vstr32('');
    });
    c.clips.forEach((clip, i) => {
      const lengthBeats = toTicks(clip.length) / FLM_PPQ;
      w.chunk('CLIP', w => {
        w.u32(toTicks(clip.start));
        w.ascii('20LC');
        w.chunk('CLHd', w => {
          w.f64(lengthBeats); w.f64(lengthBeats); w.f64(0);
          w.u32(i + 1);
          w.f64(lengthBeats);
          w.u8(0);
        });
        w.chunk('ZOOM', w => { [0, 0, 1 / 192, 1 / 96].forEach(v => w.f64(v)); });
        w.chunk('EVN2', w => {
          w.u16(20);
          clip.notes.forEach(n => {
            w.u32(toTicks(n.position));
            w.f64(Math.max(1, toTicks(n.length)) / FLM_PPQ);
            w.i16(Math.max(0, Math.min(127, n.key ?? 60)));
            w.u8(Math.max(1, Math.min(255, Math.round((n.velocity ?? 100) * 255 / 128))));
            w.u8(Math.max(0, Math.min(255, Math.round((n.pan ?? 64) * 127 / 64))));
            w.u16(FLM_PITCH_CENTRE);
            w.u8(0);
            w.u8(n.slide ? 1 : 0);
          });
        });
      });
    });
  }
}

// The tolerant scanner from earlier versions, kept as a fallback for files
// whose chunk lengths do not tile (for example .flm files written by older
// versions of this tool).
class LegacyFLMParser {
  constructor(buf) {
    this.buf = buf;
    this.bytes = new Uint8Array(buf);
    this.dv = new DataView(buf);
    this.proj = {
      version: '', versionInt: 0, title: 'Untitled', author: '', genre: '', comment: '',
      url: '', licensee: '', dataPath: '', createdOn: null, timeSpentHours: 0,
      loopActive: false, panLaw: 0, flBuild: 0,
      ppq: 96, tempo: 140, timeSigNum: 4, timeSigDen: 4,
      mainVolume: 100, mainPitch: 0, format: 0, numChannelsHeader: 0,
      channels: [], patterns: [], timeMarkers: [], arrangements: [], inserts: [],
      mixerParams: {}, effectsUsed: [], warnings: []
    };
  }

  decodeAscii(bytes) {
    let end = bytes.indexOf(0);
    if (end < 0) end = bytes.length;
    return new TextDecoder('ascii').decode(bytes.subarray(0, end));
  }

  isUpperTag(off) {
    if (off + 4 > this.bytes.length) return false;
    for (let i = 0; i < 4; i++) {
      const c = this.bytes[off + i];
      const isUpper = c >= 65 && c <= 90;
      const isDigit = c >= 48 && c <= 57;
      if (!isUpper && !isDigit) return false;
    }
    return true;
  }

  parse() {
    const magic = this.decodeAscii(this.bytes.subarray(0, 8));
    if (magic !== '10LFHEAD') {
      throw new Error(`Not a recognized FLM file — header magic was "${magic}" (expected "10LFHEAD")`);
    }
    this.proj.title = this.decodeAscii(this.bytes.subarray(20, 20 + 256)) || 'Untitled';

    const tempoOffset = 276;
    if (tempoOffset + 8 <= this.bytes.length) {
      const t = this.dv.getFloat64(tempoOffset, true);
      if (t > 20 && t < 999) this.proj.tempo = t;
    }

    let scanStart = tempoOffset + 8;
    let chunkStart = -1;
    for (let i = scanStart; i < this.bytes.length - 4; i++) {
      if (this.isUpperTag(i)) { chunkStart = i; break; }
    }

    this.proj.warnings.push('This project was reconstructed from a reverse-engineered, unofficial reading of the real FLM format — some data (effects, mixer levels, automation) is not decoded yet.');

    if (chunkStart < 0) {
      this.proj.warnings.push('Could not locate the chunk section of this file — only title/tempo were recovered.');
      return this.proj;
    }

    const ctx = { channel: null, pattern: null };
    this.walkChunks(chunkStart, this.bytes.length, ctx, 0);

    this.proj.channels.forEach(ch => {
      if (ch.name === 'MASTER') { ch.kind = 'Master'; return; }
      const ownPatterns = this.proj.patterns.filter(p => p.channelIid === ch.iid);
      const hasNotes = ownPatterns.some(p => p.notes.length > 0);
      const hasAudio = ownPatterns.some(p => p.audioPath);
      ch.kind = hasNotes ? 'Instrument' : hasAudio ? 'Audio' : 'FLM';
    });

    const flmSlideCount = this.proj.patterns.reduce((s, p) => s + p.notes.filter(n => n.slide).length, 0);
    if (flmSlideCount) this.proj.warnings.push(`${flmSlideCount} note(s) were flagged as slide/portamento — this is inferred by analogy with the FLP flag byte and hasn't been confirmed against a real FLM file that actually contains slides.`);

    if (!this.proj.channels.length) this.proj.warnings.push('No channels were decoded — this FLM revision may differ from the one this parser was built from.');
    return this.proj;
  }

  walkChunks(offset, end, ctx, depth) {
    if (depth > 12) return;
    let safety = 0;
    while (offset + 8 <= end && ++safety < 200000) {
      if (!this.isUpperTag(offset)) { offset++; continue; }
      const tag = this.decodeAscii(this.bytes.subarray(offset, offset + 4));
      let length;
      try { length = this.dv.getUint32(offset + 4, true); } catch (e) { offset++; continue; }
      const payloadStart = offset + 8;
      const payloadEnd = payloadStart + length;
      if (length < 0 || payloadEnd > end || payloadEnd > this.bytes.length || payloadEnd <= payloadStart) {
        offset++;
        continue;
      }

      this.handleChunk(tag, payloadStart, payloadEnd, ctx);

      if (tag === 'CHNL' || tag === 'CLIP' || tag === 'RACK' || tag === 'TRKH') {
        const childCtx = tag === 'CHNL' ? { channel: ctx.channel, pattern: null }
          : tag === 'CLIP' ? { channel: ctx.channel, pattern: ctx.pattern }
          : ctx;
        const recurseStart = tag === 'RACK' ? Math.min(payloadEnd, payloadStart + 8) : payloadStart;
        this.walkChunks(recurseStart, payloadEnd, childCtx, depth + 1);
      }

      offset = payloadEnd;
    }
  }

  handleChunk(tag, start, end, ctx) {
    const bytes = this.bytes.subarray(start, end);
    switch (tag) {
      case 'CHNL': {
        let name = `Channel ${this.proj.channels.length + 1}`;
        if (bytes.length > 17) {
          const decoded = this.decodeAscii(bytes.subarray(16, Math.min(bytes.length, 16 + 128)));
          if (decoded && /^[\x20-\x7E]+$/.test(decoded)) name = decoded;
        }
        const ch = { iid: this.proj.channels.length, name, volume: 100, pan: 0, enabled: true, muted: false, type: 0, kind: 'FLM', color: 0 };
        this.proj.channels.push(ch);
        ctx.channel = ch;
        break;
      }
      case 'CLIP': {
        const idx = this.proj.patterns.length;
        const chName = ctx.channel ? ctx.channel.name : 'Clip';
        const pat = { id: idx, name: `${chName} #${idx + 1}`, color: 0, notes: [], channelIid: ctx.channel ? ctx.channel.iid : null };
        this.proj.patterns.push(pat);
        ctx.pattern = pat;
        break;
      }
      case 'EVN2': {
        if (!ctx.pattern) break;
        this.parseEvn2(bytes, ctx.pattern, ctx.channel ? ctx.channel.iid : 0);
        break;
      }
      case 'PTH1': {
        if (!ctx.pattern || bytes.length <= 6) break;
        const decoded = this.decodeAscii(bytes.subarray(6));
        if (decoded && /^[\x20-\x7E]+$/.test(decoded) && decoded.length > 2) {
          ctx.pattern.audioPath = decoded;
          const base = decoded.split(/[\\/]/).pop();
          if (base) ctx.pattern.name = base;
        }
        break;
      }
      case 'PRST': {
        if (bytes.length < 4) break;
        const pdv = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
        const len1 = pdv.getUint32(0, true);
        let off2 = 4 + len1;
        if (len1 < 0 || off2 + 4 > bytes.length) break;
        const len2 = pdv.getUint32(off2, true);
        off2 += 4;
        if (len2 <= 0 || len2 > 300 || off2 + len2 > bytes.length) break;
        const decoded = this.decodeAscii(bytes.subarray(off2, off2 + len2));
        if (decoded && /^[\x20-\x7E]+$/.test(decoded)) {
          const base = decoded.split(/[\\/]/).pop().replace(/\.(dwp|flmpst)$/i, '');
          if (base && base !== '<empty>' && base.length > 1 && !this.proj.effectsUsed.includes(base)) this.proj.effectsUsed.push(base);
        }
        break;
      }
    }
  }

  parseEvn2(bytes, pattern, channelIid) {
    if (bytes.length < 4) return;
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
    const recordSize = dv.getUint32(0, true);
    if (recordSize <= 0 || recordSize > 64) return;
    const notesBytes = bytes.subarray(4);
    const count = Math.floor(notesBytes.length / recordSize);
    for (let i = 0; i < count; i++) {
      const o = i * recordSize;
      if (o + 20 > notesBytes.length) break;
      const rdv = new DataView(notesBytes.buffer, notesBytes.byteOffset + o, 20);
      const lengthBeats = rdv.getFloat32(6, true);
      const key = notesBytes[o + 10];
      const velocityRaw = rdv.getUint16(12, true);
      const releaseRaw = rdv.getUint16(14, true);
      const flagByte = notesBytes[o + 16];
      const slide = (flagByte & 0x08) !== 0;
      const posRaw = notesBytes[o + 17] | (notesBytes[o + 18] << 8) | (notesBytes[o + 19] << 16);
      const positionBeats = posRaw / 16384;

      if (!(lengthBeats > 0) || lengthBeats > 256 || key > 131) continue;

      const position = Math.round(positionBeats * this.proj.ppq);
      const length = Math.max(1, Math.round(lengthBeats * this.proj.ppq));
      const velocity = Math.max(1, Math.min(127, Math.round((velocityRaw / 32767) * 127)));
      const release = Math.max(0, Math.min(127, Math.round((releaseRaw / 32767) * 127)));

      pattern.notes.push({ position, length, key, finePitch: 120, release, pan: 64, velocity, group: 0, midiChannel: 0, channel: channelIid, flags: flagByte, slide });
    }
  }
}

class FLMWriter {
  constructor(proj) {
    this.proj = proj;
    this.bytes = [];
  }

  u8(v)  { this.bytes.push(v & 0xFF); }
  u16(v) { this.bytes.push(v & 0xFF, (v >> 8) & 0xFF); }
  u32(v) { this.bytes.push(v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF); }
  magic(s) { for (let i = 0; i < 4; i++) this.u8(s.charCodeAt(i)); }

  varLen(n) {
    n = n >>> 0;
    do {
      let b = n & 0x7F;
      n >>>= 7;
      if (n > 0) b |= 0x80;
      this.u8(b);
    } while (n > 0);
  }

  text(id, str) {
    const body = [];
    const s = String(str ?? '');
    for (const ch of s) {
      const code = ch.codePointAt(0);
      body.push(code & 0xFF, (code >> 8) & 0xFF);
    }
    body.push(0, 0);
    this.u8(id);
    this.varLen(body.length);
    for (const b of body) this.u8(b);
  }

  byteEv(id, v)  { this.u8(id); this.u8(v); }
  wordEv(id, v)  { this.u8(id); this.u16(v); }
  dwordEv(id, v) { this.u8(id); this.u32(v); }

  build(options = {}) {
    const { channelFilter = null, patternFilter = null, arrangementIndex = null } = options;
    const p = this.proj;

    this.text(EV.TITLE, p.title || 'Untitled');
    this.text(EV.ARTISTS, p.author || '');
    this.text(EV.GENRE, p.genre || '');
    this.text(EV.COMMENT, p.comment || '');
    this.text(EV.VERSION, p.version || '20.9.2');

    this.dwordEv(EV.TEMPO_NEW, Math.round((p.tempo || 140) * 1000));
    this.byteEv(EV.ARR_TSNUM, p.timeSigNum || 4);
    this.byteEv(EV.ARR_TSDEN, p.timeSigDen || 4);
    this.byteEv(EV.MAIN_VOL, Math.max(0, Math.min(255, p.mainVolume ?? 100)));
    this.wordEv(EV.MAIN_PITCH, ((p.mainPitch ?? 0) + 65536) & 0xFFFF);
    this.byteEv(EV.LOOP_ACTIVE, p.loopActive ? 1 : 0);
    this.byteEv(EV.PAN_LAW, p.panLaw || 0);

    p.channels.forEach((ch, i) => {
      if (channelFilter && !channelFilter.has(i)) return;
      this.wordEv(EV.CHAN_NEW, ch.iid ?? i);
      this.text(EV.CHAN_NAME, ch.name || `Channel ${i + 1}`);
      this.byteEv(EV.ENABLED, ch.enabled === false ? 0 : 1);
      this.byteEv(EV.VOL, Math.max(0, Math.min(255, Math.round(ch.volume ?? 100))));
      this.byteEv(EV.PAN, Math.max(0, Math.min(255, Math.round((ch.pan ?? 0) + 64))));
      this.byteEv(EV.CHAN_TYPE, ch.type ?? 0);
      this.dwordEv(EV.COLOR, ch.color || 0);
    });

    p.patterns.forEach((pat, idx) => {
      if (patternFilter && !patternFilter.has(idx)) return;
      this.wordEv(EV.CUR_PATTERN, idx);
      this.text(EV.PAT_NAME, pat.name || `Pattern ${idx + 1}`);
      this.dwordEv(EV.PAT_COLOR, pat.color || 0);

      if (pat.notes && pat.notes.length) {
        const noteBytes = new Uint8Array(pat.notes.length * 24);
        pat.notes.forEach((n, i) => {
          const o = i * 24;
          const dv = new DataView(noteBytes.buffer, o, 24);
          dv.setUint32(0, n.position >>> 0, true);
          dv.setUint16(4, n.flags ?? (n.slide ? 0x0008 : 0), true);
          dv.setUint16(6, n.channel || 0, true);
          dv.setUint32(8, n.length >>> 0, true);
          dv.setUint16(12, n.key ?? 60, true);
          dv.setUint16(14, n.group || 0, true);
          dv.setUint8(16, n.finePitch ?? 120);
          dv.setUint8(17, 0);
          dv.setUint8(18, n.release ?? 64);
          dv.setUint8(19, n.midiChannel ?? 0);
          dv.setUint8(20, n.pan ?? 64);
          dv.setUint8(21, n.velocity ?? 100);
          dv.setUint8(22, n.modX ?? 128);
          dv.setUint8(23, n.modY ?? 128);
        });
        this.u8(EV.PAT_NOTES);
        this.varLen(noteBytes.length);
        for (const b of noteBytes) this.u8(b);
      }
    });

    p.timeMarkers.forEach(tm => {
      if (tm.numerator !== undefined) this.byteEv(EV.TM_NUMERATOR, tm.numerator);
      if (tm.denominator !== undefined) this.byteEv(EV.TM_DENOMINATOR, tm.denominator);
      if (tm.name) this.text(EV.TM_NAME, tm.name);
      this.dwordEv(EV.TM_POSITION, tm.position >>> 0);
    });

    p.inserts.forEach((ins, i) => {
      this.wordEv(EV.INS_ICON, ins.icon || 0);
      this.text(EV.INS_NAME, ins.name || `Insert ${i + 1}`);
      this.dwordEv(EV.INS_COLOR, ins.color || 0);
      this.dwordEv(EV.INS_OUTPUT, (ins.output ?? -1) >>> 0);
      this.dwordEv(EV.INS_INPUT, (ins.input ?? -1) >>> 0);
    });

    const arrangementsToWrite = arrangementIndex === null ? p.arrangements : p.arrangements.filter((a, i) => i === arrangementIndex);
    arrangementsToWrite.forEach((arr, ai) => {
      this.wordEv(EV.ARR_NEW, ai);
      this.text(EV.ARR_NAME, arr.name || `Arrangement ${ai + 1}`);
      arr.tracks.forEach(track => {
        this.text(EV.ARR_TRACK_NAME, track.name || `Track ${track.index + 1}`);
        const trackBytes = new Uint8Array(13);
        const dv = new DataView(trackBytes.buffer);
        dv.setUint32(4, track.color >>> 0, true);
        dv.setUint32(8, track.icon >>> 0, true);
        dv.setUint8(12, track.enabled === false ? 0 : 1);
        this.u8(EV.ARR_TRACK_DATA);
        this.varLen(trackBytes.length);
        for (const b of trackBytes) this.u8(b);
      });
      const allItems = arr.tracks.flatMap(t => t.items.map(it => ({ ...it, row: t._row ?? t.index })));
      if (allItems.length) {
        const itemBytes = new Uint8Array(allItems.length * 32);
        allItems.forEach((it, i) => {
          const o = i * 32;
          const dv = new DataView(itemBytes.buffer, o, 32);
          dv.setUint32(0, it.position >>> 0, true);
          dv.setUint16(4, 20480, true);
          dv.setUint16(6, 0, true);
          dv.setUint32(8, it.length >>> 0, true);
          dv.setUint16(12, (499 - (it.row || 0)) & 0xFFFF, true);
          dv.setUint16(14, it.group || 0, true);
          dv.setFloat32(24, 0, true);
          dv.setFloat32(28, 0, true);
        });
        this.u8(EV.ARR_PLAYLIST);
        this.varLen(itemBytes.length);
        for (const b of itemBytes) this.u8(b);
      }
    });

    const dataBytes = this.bytes;
    this.bytes = [];
    this.magic('FLhd');
    this.u32(6);
    this.u16(p.format || 0);
    this.u16(p.channels.length || 0);
    this.u16(p.ppq || 96);
    this.magic('FLdt');
    this.u32(dataBytes.length);
    for (const b of dataBytes) this.u8(b);

    return new Uint8Array(this.bytes);
  }
}

// ---------------------------------------------------------------------------
// Song timeline: where every note actually plays.
//
// When the project has an arrangement with pattern clips on the playlist, the
// notes are placed exactly where the playlist puts them (respecting each clip's
// start offset and length). Otherwise patterns are laid end to end, each one
// rounded up to a whole bar, as a fallback.
//
// Returns { clips: [{ channelIdx, start, length, notes: [...] }], end } with
// positions in project ticks (proj.ppq per beat); note positions are relative
// to their clip.
// ---------------------------------------------------------------------------
function buildTimeline(proj, options = {}) {
  const { channelFilter = null, patternFilter = null, arrangementIndex = null } = options;
  const ppq = proj.ppq || 96;
  const bar = ppq * (proj.timeSigNum || 4);
  const patIndex = new Map(proj.patterns.map((pat, i) => [pat, i]));
  const patternAllowed = pat => !patternFilter || patternFilter.has(patIndex.get(pat));
  const clips = [];

  const addClip = (pat, start, length, from) => {
    const byChannel = new Map();
    pat.notes.forEach(n => {
      const rel = n.position - from;
      if (rel < 0 || rel >= length) return;
      const idx = resolveChannelIndex(proj.channels, n.channel ?? 0);
      if (channelFilter && !channelFilter.has(idx)) return;
      if (!byChannel.has(idx)) byChannel.set(idx, []);
      byChannel.get(idx).push({ ...n, position: rel, length: Math.max(1, Math.min(n.length, length - rel)) });
    });
    byChannel.forEach((notes, channelIdx) => {
      notes.sort((a, b) => a.position - b.position || a.key - b.key);
      clips.push({ channelIdx, start, length, notes, patternName: pat.name });
    });
  };

  const arrangements = proj.arrangements || [];
  const hasPatternItems = a => a && a.tracks.some(t => t.items.some(it => it.kind === 'pattern' && it.patternIid != null));
  const arr = arrangementIndex != null && hasPatternItems(arrangements[arrangementIndex])
    ? arrangements[arrangementIndex]
    : arrangements.find(hasPatternItems);

  if (arr) {
    arr.tracks.forEach(track => {
      if (track.enabled === false) return;
      track.items.forEach(it => {
        if (it.kind !== 'pattern' || it.patternIid == null) return;
        const pat = proj.patterns.find(p => p.iid === it.patternIid);
        if (!pat || !patternAllowed(pat)) return;
        const span = it.length > 0 ? it.length : patternSpan(pat, bar);
        addClip(pat, it.position, span, it.startOffset || 0);
      });
    });
  } else {
    let offset = 0;
    proj.patterns.forEach(pat => {
      const span = patternSpan(pat, bar);
      if (patternAllowed(pat)) addClip(pat, offset, span, 0);
      offset += span;
    });
  }

  clips.sort((a, b) => a.start - b.start || a.channelIdx - b.channelIdx);
  const end = clips.reduce((m, c) => Math.max(m, c.start + c.length), 0);
  return { clips, end, fromArrangement: !!arr };
}

function patternSpan(pat, bar) {
  const maxEnd = pat.notes.reduce((m, n) => Math.max(m, n.position + n.length), 0);
  return Math.max(bar, Math.ceil(maxEnd / bar) * bar);
}

class MidiWriter {
  constructor(proj) {
    this.proj = proj;
  }

  static vlq(n) {
    n = Math.max(0, Math.floor(n)) >>> 0;
    const groups = [n & 0x7F];
    n = Math.floor(n / 128);
    while (n > 0) { groups.push(n & 0x7F); n = Math.floor(n / 128); }
    groups.reverse();
    return groups.map((g, i) => i < groups.length - 1 ? (g | 0x80) : g);
  }

  static textBytes(str) {
    const out = [];
    for (const ch of String(str)) {
      const code = ch.codePointAt(0);
      out.push(code <= 255 ? code : 0x3F);
    }
    return out;
  }

  static trackChunk(events) {
    events.sort((a, b) => (a.tick - b.tick) || (a.priority || 0) - (b.priority || 0));
    const body = [];
    let prevTick = 0;
    for (const ev of events) {
      const delta = Math.max(0, ev.tick - prevTick);
      body.push(...MidiWriter.vlq(delta));
      body.push(...ev.bytes);
      prevTick = ev.tick;
    }
    body.push(0, 0xFF, 0x2F, 0x00);
    const out = [0x4D,0x54,0x72,0x6B];
    out.push((body.length>>>24)&0xFF,(body.length>>>16)&0xFF,(body.length>>>8)&0xFF,body.length&0xFF);
    out.push(...body);
    return out;
  }

  build(options = {}) {
    const { onlyChannelIndex = null, channelFilter = null, patternFilter = null, arrangementIndex = null } = options;
    const p = this.proj;
    const ppq = Math.max(1, Math.min(0x7FFF, p.ppq || 96));

    const events = [];
    const usPerBeat = Math.round(60000000 / (p.tempo || 140));
    events.push({ tick: 0, priority: -2, bytes: [0xFF,0x51,0x03, (usPerBeat>>16)&0xFF, (usPerBeat>>8)&0xFF, usPerBeat&0xFF] });
    const denPow = Math.max(0, Math.round(Math.log2(p.timeSigDen || 4)));
    events.push({ tick: 0, priority: -1, bytes: [0xFF,0x58,0x04, p.timeSigNum || 4, denPow, 24, 8] });
    const titleSrc = onlyChannelIndex !== null && p.channels[onlyChannelIndex]
      ? p.channels[onlyChannelIndex].name
      : (p.title || 'Untitled');
    const titleBytes = MidiWriter.textBytes(titleSrc);
    events.push({ tick: 0, priority: -3, bytes: [0xFF,0x03, ...MidiWriter.vlq(titleBytes.length), ...titleBytes] });

    p.timeMarkers.forEach(tm => {
      if (!tm.name) return;
      const nameBytes = MidiWriter.textBytes(tm.name);
      events.push({ tick: tm.position || 0, priority: -4, bytes: [0xFF,0x06, ...MidiWriter.vlq(nameBytes.length), ...nameBytes] });
    });

    const timeline = buildTimeline(p, { channelFilter, patternFilter, arrangementIndex });
    timeline.clips.forEach(clip => {
      const idx = clip.channelIdx;
      if (onlyChannelIndex !== null && idx !== onlyChannelIndex) return;
      const midiCh = onlyChannelIndex !== null ? 0 : (idx % 15 >= 9 ? (idx % 15) + 1 : idx % 15); // skip GM drum channel 10
      clip.notes.forEach(n => {
        const tick = clip.start + n.position;
        const length = Math.max(1, n.length);
        const key = Math.max(0, Math.min(127, n.key));
        const velocity = Math.max(1, Math.min(127, n.velocity ?? 100));
        if (n.slide) {
          events.push({ tick, priority: 0.4, bytes: [0xB0 | midiCh, 5, 20] });
          events.push({ tick, priority: 0.5, bytes: [0xB0 | midiCh, 65, 127] });
        }
        events.push({ tick, priority: 1, bytes: [0x90 | midiCh, key, velocity] });
        if (n.slide) events.push({ tick, priority: 1.5, bytes: [0xB0 | midiCh, 65, 0] });
        events.push({ tick: tick + length, priority: 0, bytes: [0x80 | midiCh, key, 0] });
      });
    });

    const track = MidiWriter.trackChunk(events);
    const header = [0x4D,0x54,0x68,0x64, 0,0,0,6, 0,0, 0,1, (ppq>>8)&0xFF, ppq&0xFF];
    return new Uint8Array([...header, ...track]);
  }
}

class FLMWriterJSON {
  constructor(proj) { this.proj = proj; }

  build(options = {}) {
    const { channelFilter = null, patternFilter = null, arrangementIndex = null } = options;
    const p = this.proj;
    const channels = p.channels.filter((c, i) => !channelFilter || channelFilter.has(i));
    const patterns = p.patterns.filter((pat, i) => !patternFilter || patternFilter.has(i));
    const arrangements = arrangementIndex === null ? p.arrangements : p.arrangements.filter((a, i) => i === arrangementIndex);
    const payload = {
      title: p.title, author: p.author, genre: p.genre, comment: p.comment,
      url: p.url, licensee: p.licensee, dataPath: p.dataPath,
      createdOn: p.createdOn ? p.createdOn.toISOString() : null, timeSpentHours: p.timeSpentHours,
      tempo: p.tempo, ppq: p.ppq, timeSigNum: p.timeSigNum, timeSigDen: p.timeSigDen,
      mainVolume: p.mainVolume, mainPitch: p.mainPitch, loopActive: p.loopActive, panLaw: p.panLaw,
      channels: channels.map(c => ({
        name: c.name, volume: c.volume, pan: c.pan, color: c.color, kind: c.kind,
        muted: !!c.muted, enabled: c.enabled !== false, rootNote: c.rootNote,
        fineTune: c.fineTune, reverb: c.reverb, groupNum: c.groupNum, samplePath: c.samplePath,
        cutoff: c.cutoff, resonance: c.resonance, preamp: c.preamp, fadeIn: c.fadeIn, fadeOut: c.fadeOut,
        stereoDelay: c.stereoDelay, timeShift: c.timeShift, ringMod: c.ringMod, stretchTime: c.stretchTime,
        pluginName: c.pluginName || null,
        automation: c.automation || null,
      })),
      patterns: patterns.map(pat => ({
        name: pat.name, color: pat.color,
        notes: pat.notes.map(n => ({ position: n.position, length: n.length, key: n.key, velocity: n.velocity, pan: n.pan, channel: n.channel, slide: !!n.slide }))
      })),
      timeMarkers: p.timeMarkers,
      inserts: p.inserts.map(i => ({
        name: i.name, color: i.color, output: i.output, input: i.input, enabled: i.enabled, solo: i.solo, routing: i.routing,
        effects: (i.slots || []).filter(s => s.pluginName).map(s => s.pluginName),
      })),
      mixerParams: p.mixerParams,
      effectsUsed: p.effectsUsed || [],
      arrangements: arrangements.map(a => ({
        name: a.name,
        tracks: a.tracks.map(t => ({
          name: t.name, color: t.color, enabled: t.enabled,
          items: t.items.map(it => ({ position: it.position, length: it.length, label: it.label, kind: it.kind }))
        }))
      })),
    };
    const json = JSON.stringify(payload);
    const jsonBytes = new TextEncoder().encode(json);
    const tag = [0x46,0x4C,0x4D,0x31];
    const len = jsonBytes.length;
    const lenBytes = [(len>>>24)&0xFF,(len>>>16)&0xFF,(len>>>8)&0xFF,len&0xFF];
    return new Uint8Array([...tag, ...lenBytes, ...jsonBytes]);
  }
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {
    EV, CHAN_KIND, resolveChannelIndex, FLPParser, FLMParser, RealFlmWriter, FLMWriter, MidiWriter, FLMWriterJSON,
    buildTimeline,
  };
}
