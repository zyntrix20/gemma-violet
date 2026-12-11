"""Codename note skins -> V-Slice note styles.

Codename skins are either a Sparrow atlas (purple/blue/green/red notes, arrowLEFT
strums, "left press"/"left confirm", "<color> hold piece"/"<color> hold end") or,
for a few songs of this mod, pixel grids loaded with loadGraphic(..., true, w, h).
V-Slice needs a Sparrow atlas for notes and strums and an 8-column strip for holds.
"""
import os
import re

from PIL import Image

from cne_assets import load_sparrow

DIRS = ['left', 'down', 'up', 'right']
COLORS = ['purple', 'blue', 'green', 'red']
UPPER = ['LEFT', 'DOWN', 'UP', 'RIGHT']


def _first_prefix(frames, candidates):
    names = [f.name for f in frames]
    for c in candidates:
        for n in names:
            if n.startswith(c) and re.match(r'^\d+$', n[len(c):].replace('.png', '') or '0'):
                return c
    for c in candidates:
        if any(n.startswith(c) for n in names):
            return c
    return None


def _crop(img, xml_frames, prefix):
    """First frame of `prefix`, as an RGBA image of its source size."""
    for f in xml_frames:
        if f.name.startswith(prefix):
            return f
    return None


def _sparrow_rects(xml_path):
    text = open(xml_path, 'rb').read().decode('utf-8', errors='replace')
    out = []
    for m in re.finditer(r'<SubTexture\b([^>]*)/?>', text):
        a = dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"', m.group(1)))
        out.append(a)
    return out


def _rect_image(sheet, a):
    x, y, w, h = (int(float(a[k])) for k in ('x', 'y', 'width', 'height'))
    im = sheet.crop((x, y, x + w, y + h))
    if a.get('rotated') == 'true':
        im = im.rotate(90, expand=True)
    return im


def hold_strip(pieces, ends, pixel):
    """pieces/ends: 4 RGBA images each (left, down, up, right)."""
    cw = max(max(p.width for p in pieces), max(e.width for e in ends))
    eh = max(e.height for e in ends)
    # V-Slice draws the cap from the top of the column down to bottomClip (0.9),
    # or the whole column for pixel styles.
    h = eh if pixel else max(int(round(eh / 0.9)), max(p.height for p in pieces))
    strip = Image.new('RGBA', (cw * 8, h), (0, 0, 0, 0))
    for i in range(4):
        p = pieces[i]
        px = i * 2 * cw + (cw - p.width) // 2
        y = 0
        while y < h:
            strip.paste(p, (px, y))
            y += p.height
        e = ends[i]
        strip.paste(e, ((i * 2 + 1) * cw + (cw - e.width) // 2, 0))
    return strip


def sparrow_style(png, xml, out_dir, name, title, scale=0.7, fallback='funkin', note_only=False,
                  splashes=True):
    """Returns (style json, list of written files)."""
    frames = load_sparrow(xml)
    rel = 'bh/notes/%s' % name
    os.makedirs(os.path.join(out_dir, 'images/bh/notes'), exist_ok=True)
    sheet = Image.open(png).convert('RGBA')
    sheet.save(os.path.join(out_dir, 'images', rel + '.png'))
    with open(xml, 'rb') as f:
        data = f.read()
    with open(os.path.join(out_dir, 'images', rel + '.xml'), 'wb') as f:
        f.write(data)
    note_data = {}
    for d, c in zip(DIRS, COLORS):
        p = _first_prefix(frames, [c + ' head', c + '0', c])
        if p is None:
            p = c
        note_data[d] = {'prefix': p}
    assets = {'note': {'assetPath': rel, 'scale': scale, 'data': note_data}}
    if not note_only:
        sdata = {}
        for d, up in zip(DIRS, UPPER):
            st = _first_prefix(frames, ['arrow' + up]) or ('arrow' + up)
            pr = _first_prefix(frames, [d + ' press']) or (d + ' press')
            cf = _first_prefix(frames, [d + ' confirm']) or (d + ' confirm')
            sdata[d + 'Static'] = {'prefix': st}
            sdata[d + 'Press'] = {'prefix': pr}
            sdata[d + 'Confirm'] = {'prefix': cf}
            sdata[d + 'ConfirmHold'] = {'prefix': cf}
        assets['noteStrumline'] = {'assetPath': rel, 'scale': scale, 'offsets': [0, 0], 'data': sdata}
        rects = _sparrow_rects(xml)

        def rect_for(prefixes):
            for pfx in prefixes:
                for a in rects:
                    if a.get('name', '').startswith(pfx):
                        return _rect_image(sheet, a)
            return None
        pieces, ends = [], []
        for c in COLORS:
            pieces.append(rect_for([c + ' hold piece']))
            ends.append(rect_for([c + ' hold end', 'pruple end hold' if c == 'purple' else c + ' end hold']))
        if all(pieces) and all(ends):
            strip = hold_strip(pieces, ends, False)
            strip.save(os.path.join(out_dir, 'images', rel + '_hold.png'))
            assets['holdNote'] = {'assetPath': rel + '_hold', 'scale': scale, 'data': {}}
    if not splashes:
        assets['noteSplash'] = {'assetPath': '', 'data': {'enabled': False}}
    return {'version': '1.1.0', 'name': title, 'author': 'Bikini Horrors (port)',
            'fallback': fallback, 'assets': assets}


def grid_style(png, end_png, out_dir, name, title, fw, fh, efw, efh, scale, fallback='funkin',
               splashes=True):
    """Codename pixel grids: strums [id], press [4+id,8+id], confirm [12+id,16+id],
    note [4+id]; hold piece [id] and end [4+id] in the _END sheet."""
    rel = 'bh/notes/%s' % name
    os.makedirs(os.path.join(out_dir, 'images/bh/notes'), exist_ok=True)
    sheet = Image.open(png).convert('RGBA')
    sheet.save(os.path.join(out_dir, 'images', rel + '.png'))
    cols = sheet.width // fw

    def cell(i):
        return (i % cols) * fw, (i // cols) * fh

    lines = ['<?xml version="1.0" encoding="utf-8"?>', '<TextureAtlas imagePath="%s.png">' % name]

    def sub(nm, idx):
        x, y = cell(idx)
        lines.append('\t<SubTexture name="%s" x="%d" y="%d" width="%d" height="%d"/>' % (nm, x, y, fw, fh))
    for i, up in enumerate(UPPER):
        sub('bhnote%s0000' % up, 4 + i)
        sub('bhstatic%s0000' % up, i)
        sub('bhpress%s0000' % up, 4 + i)
        sub('bhpress%s0001' % up, 8 + i)
        sub('bhconfirm%s0000' % up, 12 + i)
        sub('bhconfirm%s0001' % up, 16 + i)
    lines.append('</TextureAtlas>')
    with open(os.path.join(out_dir, 'images', rel + '.xml'), 'w') as f:
        f.write('\n'.join(lines) + '\n')
    note_data = {d: {'prefix': 'bhnote%s' % up} for d, up in zip(DIRS, UPPER)}
    sdata = {}
    for d, up in zip(DIRS, UPPER):
        sdata[d + 'Static'] = {'prefix': 'bhstatic%s' % up}
        sdata[d + 'Press'] = {'prefix': 'bhpress%s' % up, 'frameRate': 14}
        sdata[d + 'Confirm'] = {'prefix': 'bhconfirm%s' % up}
        sdata[d + 'ConfirmHold'] = {'prefix': 'bhconfirm%s' % up}
    assets = {
        'note': {'assetPath': rel, 'scale': scale, 'isPixel': True, 'data': note_data},
        'noteStrumline': {'assetPath': rel, 'scale': scale, 'isPixel': True,
                          'offsets': [0, 0], 'data': sdata},
    }
    if end_png and os.path.exists(end_png):
        ends_sheet = Image.open(end_png).convert('RGBA')
        ecols = ends_sheet.width // efw

        def ecell(i):
            x, y = (i % ecols) * efw, (i // ecols) * efh
            return ends_sheet.crop((x, y, x + efw, y + efh))
        strip = hold_strip([ecell(i) for i in range(4)], [ecell(4 + i) for i in range(4)], True)
        strip.save(os.path.join(out_dir, 'images', rel + '_hold.png'))
        assets['holdNote'] = {'assetPath': rel + '_hold', 'scale': scale, 'isPixel': True, 'data': {}}
    if not splashes:
        assets['noteSplash'] = {'assetPath': '', 'data': {'enabled': False}}
    return {'version': '1.1.0', 'name': title, 'author': 'Bikini Horrors (port)',
            'fallback': fallback, 'assets': assets}
