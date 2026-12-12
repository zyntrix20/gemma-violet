"""One Codename song -> V-Slice metadata/chart + runtime config for the compatibility module."""
import copy
import json

import media
import script_port
import os
import shutil

from cne_assets import find_ci, find_ci_path, fnum
from convert_chars import codename_camera

PREFIX = 'bh'

# Codename note types handled by the port.
NOANIM_TYPES = {'no anim note', 'no animation'}
ALT_TYPES = {'alt anim note'}
IGNORED_TYPES = {'note type 0', 'default', ''}
# note types whose notes are hidden (still hit by the player)
INVIS_TYPES = {'invisnote'}
# note types that hurt when hit and are ignored when missed
HURT_TYPES = {'ghostnote': -0.3, 'horrornote': -0.5}
# Money note: missing it is ignored (and the note is removed)
NOMISS_TYPES = {'money note'}

BH_EVENT = 'BHEvent'


def ease_name(ease):
    if ease is None:
        return 'CLASSIC'
    return str(ease)


def steps_of(v, default=4.0):
    x = fnum(v, default)
    return default if x is None else x


_OVERRIDES = None


def load_overrides():
    global _OVERRIDES
    if _OVERRIDES is None:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'overrides.json')
        _OVERRIDES = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
    return _OVERRIDES


# The player asked for the stock V-Slice note skin in every song (special note kinds keep their look).
SONG_STYLES = {}



ALL_DIFFS = ('hard',)  # every song: Hard only

class Actor:
    def __init__(self, key, cname, sl, slot, k, x, y, is_player, role):
        self.key = key
        self.cname = cname
        self.sl = sl
        self.slot = slot
        self.k = k
        self.x = x
        self.y = y
        self.is_player = is_player
        self.role = role          # 'bf' | 'dad' | 'gf' | 'extra'
        self.vid = None
        self.cam = (0.0, 0.0)


class SongPort:
    def __init__(self, conv, folder, song_id, meta, chart_files, extra_events):
        self.conv = conv
        self.folder = folder
        self.song_id = song_id
        self.note_style = SONG_STYLES.get(song_id, 'funkin')
        self.meta = meta
        self.ok = False
        self.sdir = os.path.join(conv.src.mod, 'songs', folder)
        # Each converted song has exactly one chart in this mod.
        cne_diff, chart_path = sorted(chart_files.items(), key=lambda kv: kv[0] != 'hard')[0]
        self.diff = {'normal': 'normal', 'easy': 'easy'}.get(cne_diff, 'hard')
        self.cne_diff = cne_diff
        chart = json.load(open(chart_path, encoding='utf-8'))
        self.chart = chart
        events = list(chart.get('events', [])) + list(extra_events)
        # Stable sort keeps the file order for events on the same time.
        self.events = sorted(events, key=lambda e: fnum(e.get('time'), 0.0))
        self.note_types = chart.get('noteTypes', []) or []
        self.strumlines = chart.get('strumLines', [])
        self.stage = conv.stage(chart.get('stage') or 'stage')
        self.stage_id = conv.stage_json(self.stage)
        self.warn = []
        self.build()
        self.ok = True

    def log(self, msg):
        self.conv.log('[%s] %s' % (self.folder, msg))

    # ------------------------------------------------------------------
    def slot_for(self, sl_data, cname):
        st = self.stage
        if cname in st.slots and cname not in ('boyfriend', 'girlfriend', 'dad'):
            return st.slots[cname]
        pos = sl_data.get('position')
        if pos is None or pos not in st.slots:
            pos = {0: 'dad', 1: 'boyfriend', 2: 'girlfriend'}.get(sl_data.get('type', 0), 'dad')
        return st.slots[pos]

    def strum_slot_name(self, sl_data):
        pos = sl_data.get('position')
        if pos is None or pos not in self.stage.slots:
            pos = {0: 'dad', 1: 'boyfriend', 2: 'girlfriend'}.get(sl_data.get('type', 0), 'dad')
        return pos

    def build(self):
        conv = self.conv
        st = self.stage
        sls = self.strumlines
        types = [s.get('type', 0) for s in sls]
        self.P = types.index(1) if 1 in types else None
        self.O = types.index(0) if 0 in types else None
        self.G = types.index(2) if 2 in types else None

        self.actors = {}
        self.strum_actors = []   # current actor keys per strumline (initial)
        n = 0

        def new_actor(cname, si, slot, k, x, y, is_player, role):
            nonlocal n
            key = 'a%d' % n
            n += 1
            a = Actor(key, cname, si, slot, k, x, y, is_player, role)
            self.actors[key] = a
            return a

        main_roles = {}
        for si, s in enumerate(sls):
            keys = []
            for k, cname in enumerate(s.get('characters') or []):
                slot = self.slot_for(s, cname)
                x = slot.x + k * slot.spacing_x
                y = slot.y + k * slot.spacing_y
                role = 'extra'
                if k == 0 and si == self.P:
                    role = 'bf'
                elif k == 0 and si == self.O:
                    role = 'dad'
                elif k == 0 and si == self.G:
                    role = 'gf'
                a = new_actor(cname, si, slot, k, x, y, slot.flip, role)
                if role != 'extra':
                    main_roles[role] = a.key
                keys.append(a.key)
            self.strum_actors.append(keys)

        # Change Character events create more actors (replacing characters[0] of a strumline).
        cur = [list(k) for k in self.strum_actors]
        self.swaps = []  # (time, strumline, old_key, new_key)
        for ev in self.events:
            if ev.get('name') != 'Change Character':
                continue
            p = ev.get('params', [])
            if len(p) < 2:
                continue
            si = int(fnum(p[0], 0))
            new_name = str(p[1])
            if si < 0 or si >= len(sls) or not cur[si]:
                self.log('Change Character on empty strumline %s ignored' % si)
                continue
            old = self.actors[cur[si][0]]
            if conv.char(new_name).name.lower() == conv.char(old.cname).name.lower():
                continue
            s = sls[si]
            if new_name in st.slots and new_name not in ('boyfriend', 'girlfriend', 'dad'):
                slot = st.slots[new_name]
                x, y = slot.x, slot.y
                is_player = slot.flip
            else:
                slot = st.slots[self.strum_slot_name(s)]
                x, y = old.x, old.y
                is_player = old.is_player
            # re-use an existing identical actor
            found = None
            for a in self.actors.values():
                if a.cname.lower() == new_name.lower() and a.sl == si and a.x == x and a.y == y and \
                        a.role == old.role and a.is_player == is_player:
                    found = a
                    break
            if found is None:
                found = new_actor(new_name, si, slot, 0, x, y, is_player, old.role)
            self.swaps.append((fnum(ev.get('time'), 0.0), si, old.key, found.key))
            cur[si][0] = found.key

        # Characters that the mod's stage/song scripts create themselves (overrides.json).
        self.named = {}
        self.shown = set()
        ov = load_overrides().get(self.song_id, {})
        for nm, spec in (ov.get('named') or {}).items():
            slot = copy.copy(st.slots['boyfriend'])
            slot.name = 'extra'
            slot.camx = slot.camy = 0.0
            slot.angle = 0.0
            slot.scale_x = slot.scale_y = 1.0
            slot.scroll_x = slot.scroll_y = fnum(spec.get('scroll'), 1.0)
            slot.z = fnum(spec.get('z'), 1000)
            slot.alpha = fnum(spec.get('alpha'), 1.0)
            a = new_actor(spec['char'], -1, slot, 0, fnum(spec.get('x'), 0.0), fnum(spec.get('y'), 0.0),
                          bool(spec.get('player', False)), 'extra')
            self.named[nm] = a.key
            if spec.get('visible', True):
                self.shown.add(a.key)

        # Variants for every actor.
        anchors = {'bf': st.slots['boyfriend'], 'dad': st.slots['dad'], 'gf': st.slots['girlfriend']}
        for a in self.actors.values():
            ch = conv.char(a.cname)
            sscale = a.slot.scale_x
            if a.role in anchors:
                anc = anchors[a.role]
                dx, dy = a.x - anc.x, a.y - anc.y
            else:
                dx = dy = 0.0
            a.vid = conv.variant(a.cname, a.is_player, a.role == 'bf', sscale, dx, dy, a.role == 'bf')
            a.cam = codename_camera(ch, a.is_player, a.x, a.y, a.slot.camx, a.slot.camy) if ch.valid else (a.x, a.y)
            if a.vid is None:
                self.log('character %s could not be converted' % a.cname)

        def main_vid(role):
            key = main_roles.get(role)
            if key is None:
                return None
            return self.actors[key].vid

        self.player_vid = main_vid('bf')
        self.opp_vid = main_vid('dad')
        self.gf_vid = main_vid('gf')
        if self.player_vid is None:
            self.player_vid = self.conv_dummy('bf')
        if self.opp_vid is None:
            self.opp_vid = self.conv_dummy('dad')

        self.build_notes()
        self.build_events()
        self.build_vocals()

    def conv_dummy(self, role):
        """Invisible stand-in when a Codename strumline has no character."""
        conv = self.conv
        vid = '%s-none' % PREFIX
        if vid not in conv.variant_data:
            conv.variant_data[vid] = {
                'version': '1.0.2', 'name': 'Nobody', 'renderType': 'sparrow',
                'assetPath': '%s/none' % PREFIX, 'scale': 1, 'isPixel': False, 'offsets': [0, 0],
                'cameraOffsets': [0, 0], 'flipX': False, 'singTime': 4, 'danceEvery': 1,
                'startingAnimation': 'idle',
                'healthIcon': {'id': 'face', 'isPixel': False, 'flipX': False},
                'animations': [{'name': 'idle', 'prefix': 'none', 'offsets': [0, 0], 'looped': True,
                                'frameRate': 24}],
            }
            conv.need_dummy = True
        return vid

    # ------------------------------------------------------------------
    def note_kind(self, si, type_name, alt):
        """Returns the V-Slice note kind for a note (or None)."""
        tn = (type_name or '').strip().lower()
        is_main = si in (self.P, self.O)
        parts = []
        flags = {'noanim': False, 'suffix': '', 'sl': si, 'alt': bool(alt), 'type': type_name or '',
                 'main': is_main}
        if not is_main:
            parts.append('s%d' % si)
            flags['noanim'] = True
        if tn in NOANIM_TYPES:
            parts.append('noanim')
            flags['noanim'] = True
            flags['singNoAnim'] = True
        elif tn in ALT_TYPES:
            alt = True
            flags['alt'] = True
        elif tn and tn not in IGNORED_TYPES:
            parts.append('t-' + tn.replace(' ', ''))
            if tn in INVIS_TYPES:
                flags['invisible'] = True
            if tn in HURT_TYPES:
                flags['hurt'] = HURT_TYPES[tn]
                flags['noanim'] = True
                flags['scoreable'] = False
            if tn in NOMISS_TYPES:
                flags['nomiss'] = True
            if tn.endswith('sings') or tn.startswith('swand') or tn == 'bothsing':
                flags['singer'] = tn
                if tn != 'bothsing' and not tn.startswith('swand') and tn != 'everybodysings':
                    flags['noanim'] = True
            if tn == 'shootnote':
                flags['noanim'] = True
                flags['shoot'] = True
        if alt:
            parts.append('alt')
            if not flags['noanim']:
                flags['suffix'] = 'alt'
        if not parts:
            return None
        if si != self.P and si != self.O and not flags['main']:
            pass
        kind = '%s-%s' % (PREFIX, '-'.join(parts))
        flags['desc'] = kind
        self.conv.notekinds[kind] = flags
        return kind

    @staticmethod
    def fold_six(notes, window=3.0, max_chord=3):
        """6 lanes -> 4 playable lanes (V-Slice has 4 and a phone has 4 buttons).

        Notes sharing a moment form a chord. The 4 base lanes keep their place; each extra lane (4, 5)
        moves to the nearest free lane (4 -> left side, 5 -> right side) so that nothing is stacked,
        and a chord never exceeds `max_chord` notes (extra-lane notes go first). Returns
        (notes, moved, dropped); the input notes are not modified.
        """
        order = sorted(notes, key=lambda n: fnum(n.get('time'), 0.0))
        out, moved, dropped = [], 0, 0
        i = 0
        while i < len(order):
            t0 = fnum(order[i].get('time'), 0.0)
            j = i
            while j < len(order) and fnum(order[j].get('time'), 0.0) - t0 <= window:
                j += 1
            chord = order[i:j]
            i = j
            used = {}
            base = [n for n in chord if int(fnum(n.get('id'), 0)) < 4]
            extra = [n for n in chord if int(fnum(n.get('id'), 0)) >= 4]
            for n in base:
                lane = int(fnum(n.get('id'), 0))
                if lane in used:
                    dropped += 1
                    continue
                used[lane] = n
            for n in extra:
                if len(used) >= max_chord:
                    dropped += 1
                    continue
                pref = [0, 1, 2, 3] if int(fnum(n.get('id'), 0)) == 4 else [3, 2, 1, 0]
                lane = next((l for l in pref if l not in used), None)
                if lane is None:
                    dropped += 1
                    continue
                used[lane] = n
                moved += 1
            while len(used) > max_chord:
                # too many base notes: drop the ones from the middle lanes first
                for lane in (1, 2, 0, 3):
                    if lane in used:
                        del used[lane]
                        dropped += 1
                        break
            for lane, n in used.items():
                m = dict(n)
                m['id'] = lane
                out.append(m)
        return out, moved, dropped

    def build_notes(self):
        sls = self.strumlines
        # Alt animation timelines per strumline.
        alt_events = [[] for _ in sls]
        for ev in self.events:
            if ev.get('name') == 'Alt Animation Toggle':
                p = ev.get('params', [])
                si = int(fnum(p[2] if len(p) > 2 else 0, 0))
                if 0 <= si < len(sls):
                    alt_events[si].append((fnum(ev.get('time'), 0.0), bool(p[0]) if p else False))

        def alt_at(si, t):
            state = False
            for et, val in alt_events[si]:
                if et <= t + 0.5:
                    state = val
                else:
                    break
            return state

        notes = []
        remapped = 0
        chord_cut = 0
        dropped = 0
        seen = {}
        for si, s in enumerate(sls):
            player_lane = s.get('type', 0) == 1 and (si == self.P or not s.get('characters') or True)
            # type 1 strumlines are player-controlled in Codename; extra ones share the player lanes.
            kc = int(s.get('keyCount') or 4)
            src_notes = s.get('notes', [])
            if kc == 6:
                src_notes, rm, cut = self.fold_six(src_notes)
                remapped += rm
                chord_cut += cut
            for nd in src_notes:
                t = fnum(nd.get('time'), 0.0)
                lane = int(fnum(nd.get('id'), 0)) % 4
                d = lane if player_lane else lane + 4
                ti = int(fnum(nd.get('type'), 0) or 0)
                tname = self.note_types[ti - 1] if 1 <= ti <= len(self.note_types) else ''
                kind = self.note_kind(si, tname, alt_at(si, t))
                ln = fnum(nd.get('sLen'), 0.0) or 0.0
                # The player can only hit one note per lane at a time; CPU lanes keep
                # stacks that come from different strumlines (they animate other singers).
                key = (round(t, 1), d) if d < 4 else (round(t, 1), d, kind)
                if key in seen:
                    prev = seen[key]
                    if ln > prev.get('l', 0):
                        prev['l'] = round(ln, 3)
                    dropped += 1
                    continue
                n = {'t': round(t, 3), 'd': d}
                seen[key] = n
                if ln > 0:
                    n['l'] = round(ln, 3)
                if kind:
                    n['k'] = kind
                notes.append(n)
        notes.sort(key=lambda n: (n['t'], n['d']))
        self.notes = notes
        if remapped:
            self.log('6-key strumline: %d notes of the extra lanes moved to free lanes' % remapped)
        if chord_cut:
            self.log('6-key strumline: %d notes dropped to keep chords playable on 4 buttons (max 3 at once)' % chord_cut)
        if dropped:
            self.log('%d stacked notes (same time and lane after merging strumlines) dropped' % dropped)

    # ------------------------------------------------------------------
    def build_events(self):
        out = []
        bpm = fnum(self.meta.get('bpm'), 100.0)
        num = int(fnum(self.meta.get('beatsPerMeasure'), 4))
        time_changes = [{'t': 0, 'bpm': bpm, 'n': num, 'd': 4}]
        scroll = fnum(self.chart.get('scrollSpeed'), 2.0)
        self.scroll = scroll
        cur_scroll = scroll
        found_modulo = False
        unsupported = {}

        orig = [None]

        def bh(t, evname, **kw):
            v = {'n': evname}
            v.update(kw)
            # the original event, for the scripts' onEvent / HScript Call (BHCne)
            if orig[0] is not None:
                v['on'], v['op'] = orig[0]
                orig[0] = None
            out.append({'t': round(t, 3), 'e': BH_EVENT, 'v': v})

        # Codename's camera starts on the first "Camera Movement" at time < 10.
        swaps_iter = list(self.swaps)
        for ev in self.events:
            name = ev.get('name')
            p = list(ev.get('params', []) or [])
            t = fnum(ev.get('time'), 0.0)
            self.conv.used_events.add(name)
            orig[0] = (name, p) if name not in ('Unknown', None) else None
            if name == 'Camera Movement':
                tween = p[1] if len(p) > 1 else True
                bh(t, 'cam', sl=int(fnum(p[0], 0)) if p else 0,
                   tween=tween is not False,
                   steps=steps_of(p[2] if len(p) > 2 else None),
                   ease=ease_name(p[3] if len(p) > 3 else None),
                   dir=str(p[4]) if len(p) > 4 and p[4] is not None else 'In',
                   ox=fnum(p[5] if len(p) > 5 else 0, 0.0), oy=fnum(p[6] if len(p) > 6 else 0, 0.0))
            elif name == 'Camera Position':
                bh(t, 'campos', x=fnum(p[0], 0.0), y=fnum(p[1], 0.0), tween=p[2] is not False if len(p) > 2 else True,
                   steps=steps_of(p[3] if len(p) > 3 else None), ease=ease_name(p[4] if len(p) > 4 else None),
                   dir=str(p[5]) if len(p) > 5 and p[5] is not None else 'In',
                   offset=bool(p[6]) if len(p) > 6 else False)
            elif name == 'Add Camera Zoom':
                bh(t, 'addzoom', v=fnum(p[0], 0.0), cam=str(p[1]) if len(p) > 1 else 'camGame')
            elif name == 'Camera Bop':
                bh(t, 'bop', v=fnum(p[0], 0.0))
            elif name == 'Camera Zoom':
                bh(t, 'zoom', tween=p[0] is not False if p else True, v=fnum(p[1] if len(p) > 1 else 1, 1.0),
                   cam=str(p[2]) if len(p) > 2 else 'camGame', steps=steps_of(p[3] if len(p) > 3 else None),
                   ease=ease_name(p[4] if len(p) > 4 else None),
                   dir=str(p[5]) if len(p) > 5 and p[5] is not None else 'In',
                   mode=str(p[6]) if len(p) > 6 and p[6] is not None else 'stage',
                   mult=bool(p[7]) if len(p) > 7 else False)
            elif name == 'Set Default Cam Zoom':
                bh(t, 'defzoom', v=fnum(p[0], 1.0), cam=str(p[1]) if len(p) > 1 else 'camGame')
            elif name == 'Camera Modulo Change':
                found_modulo = True
                interval = fnum(p[0], 4.0)
                strength = fnum(p[1] if len(p) > 1 else 1, 1.0)
                every = str(p[2]).upper() if len(p) > 2 and p[2] is not None else 'BEAT'
                offset = fnum(p[3] if len(p) > 3 else 0, 0.0)
                mul = {'MEASURE': float(num), 'STEP': 0.25}.get(every, 1.0)
                out.append({'t': round(t, 3), 'e': 'SetCameraBop',
                            'v': {'rate': interval * mul, 'intensity': 1.0 + 0.015 * strength,
                                  'offset': offset * mul}})
                bh(t, 'hudbop', v=0.03 * strength)
            elif name == 'Camera Flash':
                bh(t, 'flash', rev=bool(p[0]) if p else False,
                   color=int(fnum(p[1], -1)) if len(p) > 1 and not isinstance(p[1], str) else p[1] if len(p) > 1 else -1,
                   steps=steps_of(p[2] if len(p) > 2 else None), cam=str(p[3]) if len(p) > 3 else 'camGame')
            elif name == 'BPM Change':
                nb = fnum(p[0], bpm)
                if nb and nb > 0:
                    time_changes.append({'t': round(t, 3), 'bpm': nb, 'n': num, 'd': 4})
                    bpm = nb
            elif name == 'Time Signature Change':
                num = int(fnum(p[0], 4))
                den = int(fnum(p[1], 4)) if len(p) > 1 else 4
                time_changes.append({'t': round(t, 3), 'bpm': bpm, 'n': num, 'd': den})
            elif name == 'Scroll Speed Change':
                tween = p[0] is not False if p else True
                sp = fnum(p[1] if len(p) > 1 else scroll, scroll)
                if len(p) > 5 and p[5]:
                    sp *= cur_scroll
                cur_scroll = sp
                ease = ease_name(p[3] if len(p) > 3 else 'linear')
                if ease in ('CLASSIC', None):
                    ease = 'linear'
                out.append({'t': round(t, 3), 'e': 'ScrollSpeed', 'v': {
                    'scroll': sp, 'duration': steps_of(p[2] if len(p) > 2 else None) if tween else 0,
                    'ease': ease if tween else 'INSTANT',
                    'easeDir': str(p[4]) if len(p) > 4 and p[4] is not None else 'In',
                    'strumline': 'both', 'absolute': True}})
            elif name == 'Alt Animation Toggle':
                si = int(fnum(p[2] if len(p) > 2 else 0, 0))
                bh(t, 'altidle', sl=si, v=bool(p[1]) if len(p) > 1 else False)
            elif name == 'Play Animation':
                bh(t, 'anim', sl=int(fnum(p[0], 0)), anim=str(p[1]) if len(p) > 1 else 'idle',
                   force=bool(p[2]) if len(p) > 2 else True,
                   ctx=str(p[3]) if len(p) > 3 and p[3] is not None else 'NONE')
            elif name == 'Change Character':
                while swaps_iter and swaps_iter[0][0] <= t + 0.001:
                    st, si, old, new = swaps_iter.pop(0)
                    bh(st, 'swap', sl=si, old=old, to=new)
            elif name == 'HScript Call':
                pass   # compiled into the timeline (build_timeline)
            elif name in ('Unknown', None):
                pass
            else:
                # Custom events of the mod (Lyrics, shaders, bars, videos...) handled by the module.
                if name == 'VideoSprite' and p:
                    self.conv.used_videos.add(str(p[0]))
                bh(t, 'custom', name=name, p=p)
            if orig[0] is not None:
                bh(t, 'raw')
        orig[0] = None
        if not found_modulo:
            out.insert(0, {'t': 0, 'e': 'SetCameraBop', 'v': {'rate': 4, 'intensity': 1.015, 'offset': 0}})
        for st, si, old, new in swaps_iter:
            bh(st, 'swap', sl=si, old=old, to=new)
        out.sort(key=lambda e: e['t'])
        self.vevents = out
        # beatTime for time changes
        tc = []
        beat = 0.0
        prev = None
        for c in sorted(time_changes, key=lambda c: c['t']):
            if prev is not None:
                beat += (c['t'] - prev['t']) / (60000.0 / prev['bpm'])
            c = dict(c)
            c['b'] = round(beat, 4)
            if tc and abs(tc[-1]['t'] - c['t']) < 0.001:
                tc[-1] = c
            else:
                tc.append(c)
            prev = c
        self.time_changes = tc
        for k, v in unsupported.items():
            self.log('%d "%s" events are song-script specific and not ported' % (v, k))

    # ------------------------------------------------------------------
    def build_vocals(self):
        sdir = os.path.join(self.sdir, 'song')
        self.audio = []  # (src, dst name)
        inst = find_ci(sdir, 'Inst.ogg')
        if inst is None:
            self.log('missing Inst.ogg')
        else:
            self.audio.append((inst, 'Inst.ogg'))
        needs = self.meta.get('needsVoices', True)
        files = {}

        def voices(suffix):
            if suffix in files:
                return files[suffix]
            f = find_ci(sdir, 'Voices%s.ogg' % suffix)
            files[suffix] = f
            return f

        def vname(suffix):
            s = suffix.lstrip('-').lower() if suffix else 'main'
            s = ''.join(ch if ch.isalnum() else '_' for ch in s) or 'main'
            return s

        player = []
        opp = []
        used = set()
        if needs:
            sls = self.strumlines
            psuf = sls[self.P].get('vocalsSuffix', '') if self.P is not None else ''
            if voices(psuf):
                player.append(vname(psuf))
                used.add(psuf)
            for si, s in enumerate(sls):
                suf = s.get('vocalsSuffix', '') or ''
                if suf in used:
                    continue
                if voices(suf):
                    opp.append(vname(suf))
                    used.add(suf)
            for suf in used:
                self.audio.append((voices(suf), 'Voices-%s.ogg' % vname(suf)))
        self.player_vocals = player
        self.opp_vocals = opp

    # ------------------------------------------------------------------
    def build_timeline(self):
        """Stage script + song scripts -> BHCore timeline (see script_port.py)."""
        conv = self.conv
        mod = conv.src.mod
        scripts = []
        st_dir = os.path.join(mod, 'data', 'stages')
        p = find_ci(st_dir, self.stage.name + '.hx') if os.path.isdir(st_dir) else None
        if p:
            scripts.append(os.path.relpath(p, mod).replace(os.sep, '/'))
        sc_dir = os.path.join(self.sdir, 'scripts')
        if os.path.isdir(sc_dir):
            for fn in sorted(os.listdir(sc_dir)):
                # titlecard.hx: the pre-song title card, done by BHIntro for every song
                if fn.endswith('.hx') and fn.lower() != 'titlecard.hx':
                    scripts.append('songs/%s/scripts/%s' % (self.folder, fn))
        asts = [(r, conv.script_ast(r)) for r in scripts]
        asts = [(r, a) for r, a in asts if a is not None]
        self.script_ids = []
        if not asts:
            return None
        props = {}
        for kind, item in self.stage.items:
            if kind == 'prop' and item.get('vs_name'):
                props[item['name']] = item['vs_name']
        # The original scripts run as generated modules (tools/cne_transpile.py); the timeline
        # compiler below only handles what could not be transpiled.
        rest = []
        queue = list(asts)
        seen = set()
        while queue:
            r, a = queue.pop(0)
            if r in seen:
                continue
            seen.add(r)
            mid = conv.transpile_script(r, a, props)
            if mid is None:
                rest.append((r, a))
                continue
            self.script_ids.append(mid)
            for imp in sorted(conv.script_imports(r)):
                ia = conv.script_ast(imp)
                if ia is not None:
                    queue.append((imp, ia))
        self.log('scripts: %d run as modules, %d compiled to the timeline' % (len(self.script_ids), len(rest)))
        asts = rest
        if not asts:
            return None

        def image(key, atlas):
            ref = conv.src.image(key)
            if ref is None or (atlas and not ref.xml):
                return None
            conv.src.need_image(ref)
            path, r = ref.fit()
            if r < 0.9999:
                conv.log('[%s] timeline image %s downscaled x%.3f' % (self.folder, key, r))
            return path, r

        def sound(key):
            for top in (mod, conv.src.base):
                f = find_ci_path(top, 'sounds/%s.ogg' % key)
                if f and os.path.isfile(f):
                    rk = 'script/' + key
                    conv.script_sounds[rk] = f
                    return rk
            return None

        ctx = {
            'props': props, 'P': self.P, 'O': self.O, 'G': self.G,
            'nsl': len(self.strumlines),
            'nchars': [len(k) for k in self.strum_actors],
            'sl_actors': self.strum_actors,
            'image': image, 'sound': sound,
        }
        comp = script_port.ScriptCompiler(self.song_id, ctx)
        for r, a in asts:
            comp.scan(a, r)
        comp.compile_all(asts)
        for ev in self.events if not self.script_ids else []:
            if ev.get('name') == 'HScript Call':
                prm = ev.get('params') or []
                if prm:
                    comp.compile_call_event(round(fnum(ev.get('time'), 0.0), 3), str(prm[0]),
                                            prm[1] if len(prm) > 1 else '', asts)
        res = comp.result()
        nops = len(res['init']) + sum(len(o) for _, o in res['steps'])
        self.log('scripts: %d ops (%d steps), %d statements skipped' % (nops, len(res['steps']), len(comp.skipped)))
        for sk in comp.skipped:
            conv.script_skips.append('[%s] %s' % (self.folder, sk))
        touched = json.dumps(res)
        for t, where in sorted(comp.partial.items()):
            if t in touched:
                conv.script_partial.append('[%s] %s: %s' % (self.folder, t, ', '.join(where[:6])))
        if nops == 0:
            return None
        return res

    def write(self, wjson):
        sid = self.song_id
        meta = self.meta
        display = meta.get('displayName') or meta.get('name') or self.folder
        metadata = {
            'version': '2.2.4',
            'songName': display,
            'artist': meta.get('artist') or 'Bikini Horrors',
            'charter': meta.get('charter') or 'Bikini Horrors',
            'timeFormat': 'ms',
            'divisions': 96,
            'looped': False,
            'offsets': {'instrumental': 0, 'altInstrumentals': {}, 'vocals': {}},
            'playData': {
                'songVariations': [],
                # Hard only, for every song (also those charted as normal/easy in the original)
                'difficulties': list(ALL_DIFFS),
                'characters': {
                    'player': self.player_vid,
                    'girlfriend': self.gf_vid or '',
                    'opponent': self.opp_vid,
                    'instrumental': '',
                    'altInstrumentals': [],
                    'playerVocals': self.player_vocals,
                    'opponentVocals': self.opp_vocals,
                },
                'stage': self.stage_id,
                'noteStyle': self.note_style,
                'ratings': {d: 0 for d in ALL_DIFFS},
                'previewStart': 0,
                'previewEnd': 15000,
            },
            'timeChanges': self.time_changes,
            'generatedBy': 'Bikini Horrors CNE->V-Slice port',
        }
        chart = {
            'version': '2.0.0',
            'scrollSpeed': {d: self.scroll for d in ALL_DIFFS},
            'events': self.vevents,
            'notes': {d: self.notes for d in ALL_DIFFS},
            'generatedBy': 'Bikini Horrors CNE->V-Slice port',
        }
        wjson('data/songs/%s/%s-metadata.json' % (sid, sid), metadata)
        wjson('data/songs/%s/%s-chart.json' % (sid, sid), chart)

        # runtime config for the module
        sls = []
        for si, s in enumerate(self.strumlines):
            sls.append({
                'type': s.get('type', 0),
                'visible': s.get('visible', True) is not False,
                'actors': self.strum_actors[si],
            })
        actors = {}
        for a in self.actors.values():
            if a.vid is None:
                continue
            actors[a.key] = {
                'id': a.vid, 'name': a.cname, 'role': a.role, 'sl': a.sl,
                'x': a.x, 'y': a.y, 'z': a.slot.z * 100 - 50 + a.k,
                'scroll': [a.slot.scroll_x, a.slot.scroll_y], 'alpha': a.slot.alpha, 'angle': a.slot.angle,
                'cam': [round(a.cam[0], 3), round(a.cam[1], 3)],
                'initial': a.key in [k for keys in self.strum_actors for k in keys],
                'show': a.key in self.shown,
            }
        cfg = {
            'song': sid,
            'folder': self.folder,
            'P': self.P, 'O': self.O, 'G': self.G,
            'strumlines': sls,
            'actors': actors,
            'startCam': list(self.stage.start_cam) if self.stage.start_cam else None,
            'anchors': {r: [self.stage.slots[n].x, self.stage.slots[n].y]
                        for r, n in (('bf', 'boyfriend'), ('dad', 'dad'), ('gf', 'girlfriend'))},
            'named': self.named,
            'stageZoom': self.stage.zoom,
        }
        cfg['timeline'] = self.build_timeline()
        cfg['scripts'] = getattr(self, 'script_ids', [])
        # images the scripts load by name: uploaded before the song starts (no mid-song hitches)
        pre = set()
        for mid in cfg['scripts']:
            pre.update(self.conv.gen_images.get(mid, []))
        cfg['preload'] = sorted(pre)
        wjson('data/%s/songs/%s.json' % (PREFIX, sid), cfg)

        out_dir = os.path.join(self.conv.out, 'songs', sid)
        os.makedirs(out_dir, exist_ok=True)
        for src, dst in self.audio:
            d = os.path.join(out_dir, dst)
            self.conv.media_jobs.append((media.audio_job, src, d))
