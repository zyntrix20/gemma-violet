#!/usr/bin/env python3
"""Static checks of a converted V-Slice mod folder.

usage: validate.py <mod folder>
"""
import glob
import json
import os
import re
import sys

from cne_assets import load_sparrow

KNOWN_EVENTS = {'FocusCamera', 'ZoomCamera', 'SetCameraBop', 'ScrollSpeed', 'PlayAnimation', 'SetHealthIcon',
                'BHEvent'}


OP_TARGET = {'set': 1, 'tween': 1, 'tcolor': 1, 'cancel': 1, 'anim': 1, 'animstop': 1, 'dance': 1,
             'hitbox': 1, 'gsize': 1, 'center': 1, 'cam': 1}
KNOWN_OPS = set(OP_TARGET) | {'tnum', 'defzoom', 'camzooming', 'camlock', 'if', 'timer', 'snd', 'flash', 'fade',
                              'shake', 'newcam', 'addcam', 'new', 'img', 'atlas', 'solid', 'addanim', 'add', 'var', 'vcancel'}


def check_timeline(sid, tl, prop_names, cfg, root, err):
    created = set()
    cams = set()
    nsl = len(cfg['strumlines'])

    def target(t, where):
        k = t[0]
        if k == 'p' and t[1] not in prop_names:
            err('song %s: timeline %s uses missing prop %s' % (sid, where, t[1]))
        elif k == 's' and t[1] not in created:
            err('song %s: timeline %s uses sprite %s before it is created' % (sid, where, t[1]))
        elif k == 'c' and t[1] not in ('game', 'hud') and t[1] not in cams:
            err('song %s: timeline %s uses camera %s before it is created' % (sid, where, t[1]))
        elif k in ('sa', 'st', 'n') and not (0 <= t[1] < nsl):
            err('song %s: timeline %s bad strumline %s' % (sid, where, t))
        elif k == 'ak' and t[1] not in cfg['actors']:
            err('song %s: timeline %s unknown actor %s' % (sid, where, t[1]))
        elif k not in ('p', 's', 'c', 'sa', 'st', 'n', 'ak', 'a', 'h'):
            err('song %s: timeline %s unknown target %s' % (sid, where, t))

    def expr(e, where):
        if isinstance(e, list):
            if e and e[0] == 'g':
                target(e[1], where)
            elif e and e[0] == 'T':
                target(e[1], where)
            else:
                for x in e[1:]:
                    expr(x, where)
        elif isinstance(e, dict):
            for x in e.values():
                expr(x, where)

    def ops(lst, where):
        for op in lst:
            k = op[0]
            if k not in KNOWN_OPS:
                err('song %s: timeline %s unknown op %s' % (sid, where, k))
                continue
            if k == 'new':
                created.add(op[1])
            elif k == 'newcam':
                cams.add(op[1])
            elif k in ('img', 'atlas'):
                if op[1] not in created:
                    err('song %s: timeline %s image for unknown sprite %s' % (sid, where, op[1]))
                if not os.path.exists(os.path.join(root, 'images', op[2] + '.png')):
                    err('song %s: timeline image missing %s' % (sid, op[2]))
                if k == 'atlas' and not os.path.exists(os.path.join(root, 'images', op[2] + '.xml')):
                    err('song %s: timeline atlas xml missing %s' % (sid, op[2]))
            elif k in ('solid', 'addanim', 'add'):
                if op[1] not in created:
                    err('song %s: timeline %s %s for unknown sprite %s' % (sid, where, k, op[1]))
            elif k == 'addcam':
                if op[1] not in cams:
                    err('song %s: timeline %s camera %s added before creation' % (sid, where, op[1]))
            elif k == 'snd':
                if not os.path.exists(os.path.join(root, 'sounds/bh', op[1] + '.ogg')):
                    err('song %s: timeline sound missing %s' % (sid, op[1]))
            elif k in ('flash', 'fade', 'shake'):
                target(['c', op[1]], where)
            if k in OP_TARGET:
                target(op[1], where)
            if k == 'cam':
                target(['c', op[2]], where)
            for x in op[2:]:
                if k == 'if' or k == 'timer':
                    break
                expr(x, where)
            if k == 'if':
                expr(op[1], where)
                ops(op[2], where)
                ops(op[3], where)
            elif k == 'timer':
                ops(op[2], where)
            elif k == 'tween':
                ops(op[7], where)
            elif k in ('tcolor', 'tnum'):
                ops(op[7], where)

    ops(tl.get('init', []), 'init')
    ops(tl.get('start', []), 'start')
    last = -1
    for st, lst in tl.get('steps', []):
        if st < last:
            err('song %s: timeline steps not sorted' % sid)
        last = st
        ops(lst, 'step %d' % st)
    for ms, lst in tl.get('timed', []):
        ops(lst, 'time %s' % ms)


def main(root):
    errors = []
    warns = []

    def err(m):
        errors.append(m)

    def warn(m):
        warns.append(m)

    def img(path):
        if ':' in path:
            return None  # base game library asset
        return os.path.join(root, 'images', path)

    atlas_cache = {}

    def frames_of(path):
        p = img(path)
        if p is None:
            return None
        if p not in atlas_cache:
            xml = p + '.xml'
            atlas_cache[p] = [f.name for f in load_sparrow(xml)] if os.path.exists(xml) else None
        return atlas_cache[p]

    def has_prefix(names, prefix):
        return any(n.startswith(prefix) for n in names)

    # characters
    chars = {}
    for f in glob.glob(os.path.join(root, 'data/characters/*.json')):
        cid = os.path.basename(f)[:-5]
        d = json.load(open(f))
        chars[cid] = d
        ap = d.get('assetPath')
        if not os.path.exists(img(ap) + '.png'):
            err('character %s: missing image %s' % (cid, ap))
            continue
        main_names = frames_of(ap)
        if main_names is None:
            err('character %s: missing atlas xml %s' % (cid, ap))
            continue
        names_all = {a['name'] for a in d['animations']}
        start = d.get('startingAnimation', 'idle')
        if start not in names_all and not ({'danceLeft', 'danceRight'} <= names_all):
            err('character %s: no starting animation %s' % (cid, start))
        for a in d['animations']:
            path = a.get('assetPath') or ap
            if a.get('assetPath') and d.get('renderType') != 'multisparrow':
                err('character %s: per-animation assetPath without multisparrow' % cid)
            names = frames_of(path)
            if names is None:
                err('character %s: animation %s atlas missing %s' % (cid, a['name'], path))
                continue
            if a.get('frameIndices'):
                if a['prefix'] and not has_prefix(names, a['prefix']):
                    err('character %s: anim %s prefix "%s" not in atlas' % (cid, a['name'], a['prefix']))
            elif not has_prefix(names, a['prefix']):
                warn('character %s: anim %s prefix "%s" not in atlas (Codename skipped it too)'
                     % (cid, a['name'], a['prefix']))
        hi = (d.get('healthIcon') or {}).get('id')
        if hi and hi != 'face' and not os.path.exists(os.path.join(root, 'images/icons/icon-%s.png' % hi)):
            err('character %s: missing health icon %s' % (cid, hi))

    # stages
    stages = {}
    for f in glob.glob(os.path.join(root, 'data/stages/*.json')):
        sid = os.path.basename(f)[:-5]
        d = json.load(open(f))
        stages[sid] = d
        names = set()
        for p in d.get('props', []):
            if p['name'] in names:
                err('stage %s: duplicate prop name %s' % (sid, p['name']))
            names.add(p['name'])
            ap = p.get('assetPath', '')
            if ap.startswith('#'):
                continue
            if not os.path.exists(img(ap) + '.png'):
                err('stage %s: prop %s missing image %s' % (sid, p['name'], ap))
                continue
            if p.get('animations'):
                fr = frames_of(ap)
                if fr is None:
                    err('stage %s: prop %s animated but no xml' % (sid, p['name']))
                    continue
                for a in p['animations']:
                    if a.get('prefix') and not has_prefix(fr, a['prefix']):
                        warn('stage %s: prop %s anim %s prefix "%s" missing' % (sid, p['name'], a['name'], a['prefix']))
        for slot in ('bf', 'dad', 'gf'):
            if slot not in d.get('characters', {}):
                err('stage %s: no %s slot' % (sid, slot))

    # note kinds
    kinds = set(re.findall(r'super\("([^"]+)"', open(os.path.join(root, 'scripts/bh/notekinds.hxc')).read()))
    styles = {os.path.basename(f)[:-5] for f in glob.glob(os.path.join(root, 'data/notestyles/*.json'))}
    for f in glob.glob(os.path.join(root, 'data/notestyles/*.json')):
        d = json.load(open(f))
        for k, a in d['assets'].items():
            ap = a.get('assetPath')
            if ap and ':' not in ap and not os.path.exists(img(ap) + '.png'):
                err('notestyle %s: %s missing %s' % (f, k, ap))
        # V-Slice reads these without falling back to the parent style; missing ones crash the game.
        A = d['assets']
        for k in ('note', 'noteStrumline', 'holdNote', 'noteSplash', 'holdNoteCover',
                  'countdownThree', 'countdownTwo', 'countdownOne', 'countdownGo',
                  'judgementSick', 'judgementGood', 'judgementBad', 'judgementShit') + \
                tuple('comboNumber%d' % i for i in range(10)):
            if k not in A:
                err('notestyle %s: no %s block' % (f, k))
        hc = A.get('holdNoteCover', {}).get('data', {})
        if hc.get('enabled', True):
            for dname in ('left', 'down', 'up', 'right'):
                dd = hc.get(dname) or {}
                if not dd.get('assetPath') or not all((dd.get(x) or {}).get('prefix') for x in ('start', 'hold', 'end')):
                    err('notestyle %s: holdNoteCover %s incomplete' % (f, dname))
        sp = A.get('noteSplash', {}).get('data', {})
        if sp.get('enabled', True):
            for dname in ('left', 'down', 'up', 'right'):
                if not sp.get(dname + 'Splashes'):
                    err('notestyle %s: noteSplash %sSplashes missing' % (f, dname))
        fb = d.get('fallback')
        if fb and fb not in styles and fb not in ('funkin', 'pixel'):
            err('notestyle %s: unknown fallback %s' % (f, fb))

    # songs
    songs = []
    for f in glob.glob(os.path.join(root, 'data/songs/*/*-metadata.json')):
        sid = os.path.basename(os.path.dirname(f))
        songs.append(sid)
        m = json.load(open(f))
        pd = m['playData']
        c = pd['characters']
        for k in ('player', 'opponent', 'girlfriend'):
            v = c.get(k)
            if v and v not in chars and v not in ('gf-car', 'gf-tankmen'):
                err('song %s: %s character %s missing' % (sid, k, v))
        if pd['stage'] not in stages:
            err('song %s: stage %s missing' % (sid, pd['stage']))
        if pd.get('noteStyle') not in styles and pd.get('noteStyle') not in ('funkin', 'pixel'):
            err('song %s: note style %s missing' % (sid, pd.get('noteStyle')))
        sdir = os.path.join(root, 'songs', sid)
        if not os.path.exists(os.path.join(sdir, 'Inst.ogg')):
            err('song %s: no Inst.ogg' % sid)
        for v in (c.get('playerVocals') or []) + (c.get('opponentVocals') or []):
            if not os.path.exists(os.path.join(sdir, 'Voices-%s.ogg' % v)):
                err('song %s: missing Voices-%s.ogg' % (sid, v))
        chart = json.load(open(f.replace('-metadata.json', '-chart.json')))
        for diff in pd['difficulties']:
            notes = chart['notes'].get(diff)
            if not notes:
                err('song %s: no notes for %s' % (sid, diff))
                continue
            if not any(n['d'] < 4 for n in notes):
                err('song %s: no player notes' % sid)
            for n in notes:
                if n.get('k') and n['k'] not in kinds:
                    err('song %s: unknown note kind %s' % (sid, n['k']))
                    break
            if diff not in chart['scrollSpeed']:
                err('song %s: no scroll speed for %s' % (sid, diff))
        for e in chart['events']:
            if e['e'] not in KNOWN_EVENTS:
                err('song %s: unknown event %s' % (sid, e['e']))
        cfgp = os.path.join(root, 'data/bh/songs/%s.json' % sid)
        if not os.path.exists(cfgp):
            err('song %s: no bh config' % sid)
        else:
            cfg = json.load(open(cfgp))
            for k, a in cfg['actors'].items():
                if a['id'] not in chars and a['id'] not in ('gf-car', 'gf-tankmen'):
                    err('song %s: actor %s uses missing character %s' % (sid, k, a['id']))
            tl = cfg.get('timeline')
            if tl:
                stage_id = pd['stage']
                sp = os.path.join(root, 'data/stages/%s.json' % stage_id)
                prop_names = {p['name'] for p in json.load(open(sp))['props']} if os.path.exists(sp) else set()
                check_timeline(sid, tl, prop_names, cfg, root, err)
            for e in chart['events']:
                if e['e'] == 'BHEvent' and e['v']['n'] == 'swap':
                    for k in (e['v']['old'], e['v']['to']):
                        if k not in cfg['actors']:
                            err('song %s: swap references unknown actor %s' % (sid, k))
    in_levels = []
    for lf in sorted(glob.glob(os.path.join(root, 'data/levels/bikini-horrors-*.json'))):
        in_levels += json.load(open(lf))['songs']
    for s in songs:
        if in_levels.count(s) != 1:
            err('song %s is in %d freeplay levels' % (s, in_levels.count(s)))
        d = json.load(open(os.path.join(root, 'data/songs/%s/%s-metadata.json' % (s, s))))['playData']['difficulties']
        if d != ['hard']:
            err('song %s: difficulties %s (expected hard only)' % (s, d))

    for w in warns[:40]:
        print('warn:', w)
    if len(warns) > 40:
        print('... %d more warnings' % (len(warns) - 40))
    for e in errors:
        print('ERROR:', e)
    print('%d songs, %d characters, %d stages: %d errors, %d warnings'
          % (len(songs), len(chars), len(stages), len(errors), len(warns)))
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
