#!/usr/bin/env python3
"""Port the songs of a Codename Engine mod (Bikini Horrors V4) to a V-Slice (FNF 0.8.x) Polymod mod.

usage: convert.py <extracted BIKINI_HORRORS folder> <output mod folder>
"""
import json
import math
import os
import tempfile
import re
import shutil
import sys

from PIL import Image
Image.MAX_IMAGE_PIXELS = None   # some Codename atlases are > 100 MPix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cne_assets import (find_ci, find_ci_path, parse_xml_lenient, load_sparrow, prefix_frames,  # noqa: E402
                        image_size, fnum, fbool)
from notestyles import sparrow_style, grid_style  # noqa: E402
from convert_chars import CneCharacter, compute_variant, codename_camera  # noqa: E402

# Largest texture side of the port. Phones guarantee 4096 and run out of memory long before that:
# bigger atlases are downscaled and every user of them (characters, props...) compensates its scale.
# 16384 = GL_MAX_TEXTURE_SIZE of current phones (Adreno 740): only textures larger than that get resampled
MAX_TEX = int(os.environ.get('BH_MAX_TEX', '16384'))

MOD_ID = 'bikini-horrors'
PREFIX = 'bh'
VSLICE_VERSION = '0.8.7'
DIFF_MAP = {'normal': 'normal', 'easy': 'easy', 'erect': 'erect', 'nightmare': 'nightmare'}

# Songs that have no playable notes at all (cutscene-only entries in the original mod).
SKIP_SONGS = {'cucarachabob', 'trigal'}


def slug(text):
    s = text.strip().lower()
    s = re.sub(r'[^a-z0-9_\-]+', '-', s)
    s = re.sub(r'-+', '-', s).strip('-')
    return s or 'x'


def rnd(v, n=3):
    if isinstance(v, float):
        r = round(v, n)
        if r == int(r):
            return int(r)
        return r
    return v


# ----------------------------------------------------------------------------
KIND_STYLES = {'ghostnote': 'bh-ghostnote', 'horrornote': 'bh-horrornote'}
VSLICE_BASE_CHARS = {'gf-car': 'gf-car', 'gf-tankmen': 'gf-tankmen'}


def fix_name(rel):
    """Undo Windows path quirks found in the mod's xml files."""
    rel = rel.replace('\\', '/')
    # 'ñ' saved through the wrong code page
    for bad in ('\u5358', 'Ã±', '\ufffd'):
        rel = rel.replace(bad, 'ñ')
    return rel


def ascii_name(rel):
    import unicodedata
    out = unicodedata.normalize('NFKD', rel).encode('ascii', 'ignore').decode('ascii')
    return out or 'img'



# Freeplay order of the original (data/states BaseFreeplay v1/v2/v3 lists, weeks/V4,
# config/bundles.json DLC); everything else goes to the extras level.
FREEPLAY_GROUPS = [
    ('v1', 'BIKINI HORRORS V1', ['guater-game', 'f-is-for-fevil', 'infinete', 'sunderwater',
                                 'catch-and-fish', 'bubbletwister']),
    ('v2', 'BIKINI HORRORS V2', ['i-am-back', 'wordle', 'fertility', 'so-retro', 'no-phone-zone',
                                 'chromosome', 'daddatel', 'try-and-trong', 'aloha-aloha', 'unheard',
                                 'go-to-eat', 'pneumonoultramicroscopicsilicovolcanoconiosis',
                                 'carmaland-retake', 'pop-a-corn', 'spotting', 'kaka', 'ayuda-por-favor',
                                 'la-playa', 'for-you-someday', 'corre-corre-que-te-pillo']),
    ('v3', 'BIKINI HORRORS V3', ['vash-a-morir', 'paracetamol', 'ups-me-caigo', 'rent-due', 'rumbeling',
                                 'powerscaling', 'barnacles', 'made-in-china', 'steamunlocked',
                                 'flintstone', 'pool-parti', 'mega-mortal-madness']),
    ('v4', 'BIKINI HORRORS V4', ['those-two-know', 'cucarachabob']),
    ('dlc', 'DLC: TERROR Y DIVERSION', ['sorry-missclick', 'miles-de-likes', 'redkiller', 'tu-puta-madre',
                                        'finister-finds', 'perdizone', 'online-bob', 'rempalago', 'abuela',
                                        'fortnite4', 'who', 'la-odisea-de-cobalea', 'kekkan-draiton',
                                        'trick-or-trouble', 'guater-game-lefa-mix']),
    ('extras', 'EXTRAS / SECRETOS', ['infinete-es-mix', 'wordle_lefa', 'those-who-know', 'realbobb',
                                     'bibibi-jibabi-ku', 'carmaland', 'spongefunkin']),
]

class ImageRef:
    def __init__(self, src, png, xml, rel):
        self.src = src
        self.png = png
        self.xml = xml
        # path relative to images/, no extension; ASCII only: V-Slice does not find 'montaña.png' on every platform
        self.rel = ascii_name(rel)
        self.vslice_path = '%s/%s' % (PREFIX, self.rel)
        src.need_image(self)
        src.path_info[self.vslice_path] = (self, 1.0)

    def max_side(self, factor=1.0):
        w, h = self.size()
        return max(w, h) * factor

    def fit(self, factor=1.0):
        """-> (path, r): the image resampled by factor*r so that it fits MAX_TEX; r<=1 is what users must undo."""
        r = min(1.0, MAX_TEX / max(1.0, self.max_side(factor)))
        f = factor * r
        if abs(f - 1.0) < 1e-4:
            return self.vslice_path, r
        return self.scaled_copy(f), r

    def size(self):
        return image_size(self.png)

    def scaled_copy(self, ratio):
        """Resampled copy of a sparrow atlas (for death sprites with another scale)."""
        tag = ('%.4f' % ratio).rstrip('0').rstrip('.').replace('.', '_')
        rel = '%s__x%s' % (self.rel, tag)
        key = (self.png, tag)
        if key not in self.src.scaled_jobs:
            self.src.scaled_jobs[key] = (self, ratio, rel)
        self.src.path_info['%s/%s' % (PREFIX, rel)] = (self, ratio)
        return '%s/%s' % (PREFIX, rel)


class Source:
    def __init__(self, root):
        self.root = root
        self.mod = os.path.join(root, 'mods', MOD_ID)
        self.base = os.path.join(root, 'assets')
        self.images = {}
        self.scaled_jobs = {}
        self.path_info = {}      # runtime image path -> (ImageRef, resample factor)
        self._img_cache = {}
        self.gen_dir = tempfile.mkdtemp(prefix='bh-gen-')

    def _lookup(self, sub, rel, exts):
        for top in (self.mod, self.base):
            for ext in exts:
                p = find_ci_path(top, '%s/%s%s' % (sub, rel, ext))
                if p and os.path.isfile(p):
                    return p, top
        return None, None

    def image(self, rel):
        rel = fix_name(rel)
        if rel in self._img_cache:
            return self._img_cache[rel]
        png, top = self._lookup('images', rel, ['.png'])
        ref = None
        if png:
            xml = png[:-4] + '.xml'
            if not os.path.exists(xml):
                x2 = find_ci(os.path.dirname(png), os.path.basename(png)[:-4] + '.xml')
                xml = x2
            real_rel = os.path.relpath(png, os.path.join(top, 'images'))[:-4].replace(os.sep, '/')
            ref = ImageRef(self, png, xml, real_rel)
        self._img_cache[rel] = ref
        return ref

    def folder_images(self, rel):
        """All atlases of a Codename folder sprite (images/<rel>/*.png), sorted."""
        for top in (self.mod, self.base):
            d = find_ci_path(top, 'images/' + rel)
            if d and os.path.isdir(d):
                out = []
                for e in sorted(os.listdir(d), key=lambda n: n.lower()):
                    if e.lower().endswith('.png'):
                        r = self.image(rel + '/' + e[:-4])
                        if r is not None:
                            out.append(r)
                return out
        return []

    def single_frame_xml(self, ref, name):
        w, h = image_size(ref.png)
        d = os.path.join(self.gen_dir, os.path.dirname(ref.rel))
        os.makedirs(d, exist_ok=True)
        path = os.path.join(self.gen_dir, ref.rel + '.xml')
        with open(path, 'w') as f:
            f.write('<?xml version="1.0" encoding="utf-8"?>\n<TextureAtlas imagePath="%s.png">\n'
                    '\t<SubTexture name="%s0000" x="0" y="0" width="%d" height="%d"/>\n</TextureAtlas>\n'
                    % (os.path.basename(ref.rel), name or 'idle', w, h))
        return path

    def need_image(self, ref):
        self.images[ref.rel] = ref

    def char_xml(self, name):
        p, _ = self._lookup('data/characters', name, ['.xml'])
        return p

    def stage_xml(self, name):
        p, _ = self._lookup('data/stages', name, ['.xml'])
        return p


# ----------------------------------------------------------------------------
SLOT_ALIASES = {'boyfriend': 'boyfriend', 'bf': 'boyfriend', 'player': 'boyfriend',
                'girlfriend': 'girlfriend', 'gf': 'girlfriend',
                'dad': 'dad', 'opponent': 'dad'}
DEFAULT_SLOTS = {
    'boyfriend': dict(x=770.0, y=100.0, scroll=1.0, flip=True),
    'girlfriend': dict(x=400.0, y=130.0, scroll=0.95, flip=False),
    'dad': dict(x=100.0, y=100.0, scroll=1.0, flip=False),
}


class Slot:
    def __init__(self, name, node, z):
        d = DEFAULT_SLOTS.get(name, dict(x=0.0, y=0.0, scroll=1.0, flip=False))
        a = node.attrib if node is not None else {}
        self.name = name
        self.z = z
        self.x = fnum(a.get('x'), d['x'])
        self.y = fnum(a.get('y'), d['y'])
        self.spacing_x = fnum(a.get('spacingx'), 20.0)
        self.spacing_y = fnum(a.get('spacingy'), 0.0)
        self.camx = fnum(a.get('camxoffset'), 0.0)
        self.camy = fnum(a.get('camyoffset'), 0.0)
        self.alpha = fnum(a.get('alpha'), 1.0)
        self.angle = fnum(a.get('angle'), 0.0)
        if 'flip' in a or 'flipX' in a:
            self.flip = fbool(a.get('flip')) or fbool(a.get('flipX'))
        else:
            self.flip = d['flip']
        sc = fnum(a.get('scale'), 1.0)
        self.scale_x = fnum(a.get('scalex'), sc)
        self.scale_y = fnum(a.get('scaley'), sc)
        scr = fnum(a.get('scroll'), d['scroll'])
        self.scroll_x = fnum(a.get('scrollx'), scr)
        self.scroll_y = fnum(a.get('scrolly'), scr)
        self.zoomfactor = fnum(a.get('zoomfactor'), 1.0)


class CneStage:
    def __init__(self, src, name):
        self.src = src
        self.name = name
        path = src.stage_xml(name)
        self.missing = path is None
        self.items = []  # ('prop', dict) | ('slot', Slot)
        self.slots = {}
        self.zoom = 1.05
        self.start_cam = None
        self.warnings = []
        if path is None:
            self.warnings.append('stage xml missing: %s' % name)
            root = None
        else:
            root = parse_xml_lenient(path)
        folder = ''
        if root is not None:
            a = root.attrib
            self.zoom = fnum(a.get('zoom'), 1.05)
            folder = fix_name(a.get('folder', '') or '')
            if folder and not folder.endswith('/'):
                folder += '/'   # Codename appends the slash itself
            if 'startCamPosX' in a or 'startCamPosY' in a:
                self.start_cam = (fnum(a.get('startCamPosX'), 0.0), fnum(a.get('startCamPosY'), 0.0))
        self.folder = folder
        z = 0
        if root is not None:
            for node in root:
                tag = node.tag
                z += 1
                if tag in ('sprite', 'spr', 'sparrow'):
                    if 'sprite' not in node.attrib or 'name' not in node.attrib:
                        continue
                    self.items.append(('prop', self._sprite(node, z)))
                elif tag in ('box', 'solid'):
                    p = self._box(node, z, tag == 'solid')
                    if p:
                        self.items.append(('prop', p))
                elif tag in SLOT_ALIASES:
                    nm = SLOT_ALIASES[tag]
                    sl = Slot(nm, node, z)
                    self.slots[nm] = sl
                    self.items.append(('slot', sl))
                elif tag in ('char', 'character'):
                    if 'name' not in node.attrib:
                        continue
                    sl = Slot(node.attrib['name'], node, z)
                    self.slots[sl.name] = sl
                    self.items.append(('slot', sl))
        for nm in ('girlfriend', 'dad', 'boyfriend'):
            if nm not in self.slots:
                z += 1
                sl = Slot(nm, None, z)
                self.slots[nm] = sl
                self.items.append(('slot', sl))

    # -- props ---------------------------------------------------------------
    def _common(self, node, prop):
        a = node.attrib
        sc = fnum(a.get('scale'), 1.0)
        prop['sx'] = fnum(a.get('scalex'), sc)
        prop['sy'] = fnum(a.get('scaley'), sc)
        prop['x'] = fnum(a.get('x'), 0.0)
        prop['y'] = fnum(a.get('y'), 0.0)
        scr = fnum(a.get('scroll'), 1.0)
        prop['scroll'] = [fnum(a.get('scrollx'), scr), fnum(a.get('scrolly'), scr)]
        prop['alpha'] = fnum(a.get('alpha'), 1.0)
        prop['angle'] = fnum(a.get('angle'), 0.0)
        prop['antialiasing'] = fbool(a.get('antialiasing'), True)
        prop['flipX'] = fbool(a.get('flipX'), False)
        prop['flipY'] = fbool(a.get('flipY'), False)
        prop['color'] = a.get('color')
        prop['blend'] = a.get('blend')
        prop['updateHitbox'] = fbool(a.get('updateHitbox'), False)
        prop['zoomfactor'] = fnum(a.get('zoomfactor'), 1.0)
        prop['visible'] = a.get('visible', 'true') != 'false'
        for p in node.findall('property'):
            nm = p.attrib.get('name')
            val = p.attrib.get('value')
            if nm == 'visible':
                prop['visible'] = (val or '').lower() == 'true'
            elif nm == 'alpha':
                prop['alpha'] = fnum(val, prop['alpha'])
            elif nm == 'flipX':
                prop['flipX'] = (val or '').lower() == 'true'

    def _sprite(self, node, z):
        a = node.attrib
        prop = {'kind': 'sprite', 'name': a['name'], 'z': z}
        self._common(node, prop)
        img = self.src.image(self.folder + a['sprite'])
        prop['image'] = img
        if img is None:
            self.warnings.append('missing image %s%s' % (self.folder, a['sprite']))
            return prop
        anim_type = (a.get('type') or 'loop').lower()
        if anim_type in ('beat', 'onbeat'):
            anim_type = 'beat'
        elif anim_type != 'loop':
            anim_type = 'none'
        prop['animType'] = anim_type
        interval = a.get('beatInterval') or a.get('interval')
        prop['interval'] = int(fnum(interval, 2)) if interval else 2
        prop['beatOffset'] = int(fnum(a.get('beatOffset'), 0))
        anims = []
        frames = load_sparrow(img.xml) if img.xml else None
        prop['frames'] = frames
        for an in node.findall('anim'):
            aa = an.attrib
            if 'name' not in aa:
                continue
            at = (aa.get('type') or anim_type).lower()
            if at in ('beat', 'onbeat'):
                at = 'beat'
            elif at != 'loop':
                at = 'none' if 'type' in aa else anim_type
            from cne_assets import parse_number_range
            anims.append({
                'name': aa['name'],
                'prefix': aa.get('anim'),
                'fps': fnum(aa.get('fps'), 24.0) or 24.0,
                'loop': fbool(aa.get('loop'), at == 'loop') if 'loop' in aa else (at == 'loop'),
                'x': fnum(aa.get('x'), 0.0),
                'y': fnum(aa.get('y'), 0.0),
                'indices': parse_number_range(aa['indices']) if aa.get('indices') else [],
                'type': at,
            })
        if not anims and frames:
            # Codename adds an "idle" animation with every frame of the atlas.
            anims.append({'name': 'idle', 'prefix': None, 'fps': 24.0, 'loop': anim_type == 'loop',
                          'x': 0.0, 'y': 0.0, 'indices': list(range(len(frames))), 'type': anim_type,
                          'allframes': True})
        prop['anims'] = anims
        return prop

    def _box(self, node, z, solid):
        a = node.attrib
        if 'name' not in a or 'width' not in a or 'height' not in a:
            return None
        prop = {'kind': 'box', 'name': a['name'], 'z': z}
        self._common(node, prop)
        prop['w'] = fnum(a.get('width'), 1.0)
        prop['h'] = fnum(a.get('height'), 1.0)
        prop['fill'] = a.get('color', '#FFFFFF')
        prop['solid'] = solid
        if solid:
            prop['updateHitbox'] = True
        return prop


def color_to_hex(c, default='#FFFFFF'):
    if c is None:
        return default
    if isinstance(c, (int, float)):
        v = int(c) & 0xFFFFFF
        return '#%06X' % v
    s = str(c).strip()
    if s.startswith('0x') or s.startswith('0X'):
        try:
            v = int(s, 16) & 0xFFFFFF
            return '#%06X' % v
        except ValueError:
            return default
    if s.startswith('#'):
        h = s[1:]
        if len(h) == 8:
            h = h[2:]
        if len(h) == 6:
            return '#' + h.upper()
        return default
    named = {'black': '#000000', 'white': '#FFFFFF', 'red': '#FF0000', 'green': '#008000', 'blue': '#0000FF',
             'yellow': '#FFFF00', 'cyan': '#00FFFF', 'magenta': '#FF00FF', 'gray': '#808080', 'grey': '#808080',
             'purple': '#800080', 'orange': '#FFA500', 'pink': '#FFC0CB', 'lime': '#00FF00', 'brown': '#8B4513'}
    return named.get(s.lower(), default)


def color_to_int(c, default=0xFFFFFFFF):
    if c is None:
        return default
    if isinstance(c, bool):
        return default
    if isinstance(c, (int, float)):
        v = int(c)
        if v < 0:
            v &= 0xFFFFFFFF
        if v <= 0xFFFFFF:
            v |= 0xFF000000
        return v
    h = color_to_hex(c, None)
    if h is None:
        return default
    return 0xFF000000 | int(h[1:], 16)


# ----------------------------------------------------------------------------
class Converter:
    def __init__(self, root, out):
        self.src = Source(root)
        self.out = out
        self.chars = {}
        self.variants = {}       # key -> id
        self.variant_data = {}   # id -> json
        self.variant_meta = {}
        self.stages = {}
        self.stage_out = {}
        self.icons = {}          # icon name -> vslice id
        self.report = []
        self.notekinds = {}      # kind -> dict(noanim, suffix)
        self.used_events = set()
        self.songs = []
        self.need_dummy = False
        self.freeplay_icons = {}
        self.used_videos = set()  # icon id -> [character ids shown in freeplay]
        self.script_sounds = {}   # runtime key -> source file
        self.media_jobs = []      # (fn, src, dst): audio/video re-encoded once everything is collected
        self.script_skips = []
        self.script_partial = []
        self.ast_dir = None
        self.gen_scripts = {}     # Codename script rel -> generated module id (None: not transpiled)
        self.gen_code = {}        # class name -> .hxc source
        self.cne_chars = {}       # `new Character(name)` -> V-Slice id
        self.cne_images = {}      # literal image key -> runtime path (when not just bh/<key>)
        self.cne_literals = {}    # Paths kind -> literal keys
        self.gen_images = {}      # script module id -> runtime image keys it loads by name
        self.gen_imports = {}     # script rel -> importScript() targets

    def dump_script_asts(self):
        """Parse every stage/song script once with Polymod's HScript parser (tools/astdump)."""
        haxe_dir = os.environ.get('BH_HAXE')
        if not haxe_dir:
            self.log('BH_HAXE not set: stage/song scripts are not converted')
            return
        mod = self.src.mod
        files = []
        for sub in ('data/stages', 'songs', 'data/scripts'):
            for dp, _, fs in os.walk(os.path.join(mod, sub)):
                for f in fs:
                    if f.endswith('.hx'):
                        files.append(os.path.relpath(os.path.join(dp, f), mod).replace(os.sep, '/'))
        self.ast_dir = os.path.join(self.src.gen_dir, 'ast')
        here = os.path.dirname(os.path.abspath(__file__))
        cwd = os.getcwd()
        os.chdir(mod)
        try:
            fails = script_port.dump_asts(sorted(files), os.path.join(here, 'astdump'), self.ast_dir,
                                          os.path.join(haxe_dir, 'haxe'), os.path.join(haxe_dir, 'std'),
                                          os.path.join(here, 'astdump'))
        finally:
            os.chdir(cwd)
        for f in fails:
            self.log('script not parsed: ' + f)

    def script_ast(self, rel):
        if self.ast_dir is None:
            return None
        p = os.path.join(self.ast_dir, script_port.ast_name(rel))
        if not os.path.exists(p):
            return None
        return json.load(open(p, encoding='utf-8'))

    def log(self, msg):
        self.report.append(msg)

    def transpile_script(self, rel, ast, props):
        """Codename script -> generated BHS_* module (tools/cne_transpile.py); its module id or None."""
        if rel in self.gen_scripts:
            return self.gen_scripts[rel]
        src_path = find_ci_path(self.src.mod, rel)
        src = ''
        if src_path and os.path.isfile(src_path):
            with open(src_path, encoding='utf-8', errors='replace') as fh:
                src = fh.read()
        try:
            t, code = cne_transpile.transpile(rel, ast, props, src)
        except Exception as e:  # noqa: BLE001 - any failure falls back to the timeline compiler
            self.log('script %s not transpiled: %s' % (rel, e))
            self.gen_scripts[rel] = None
            return None
        self.gen_code[t.cls] = code
        self.gen_scripts[rel] = t.mod_id
        imgs = set()
        for kind, keys in t.literals.items():
            self.cne_literals.setdefault(kind, set()).update(keys)
            if kind in ('image', 'getSparrowAtlas', 'getPackerAtlas', 'getFrames'):
                for k in keys:
                    ref = self.src.image(k)
                    if ref is not None:
                        imgs.add(ref.vslice_path)
                    if ref is not None and ref.vslice_path != '%s/%s' % (PREFIX, k):
                        self.cne_images[k] = ref.vslice_path
            if kind == 'video':
                for k in keys:
                    self.used_videos.add(k)
        self.gen_images[t.mod_id] = sorted(imgs)
        for name, pl in sorted(t.char_news):
            try:
                vid = self.variant(name, pl, pl, 1.0, 0.0, 0.0, False)
            except Exception as e:  # noqa: BLE001
                self.log('script character %s not converted: %s' % (name, e))
                vid = None
            if vid:
                self.cne_chars.setdefault(name, vid)
        self.gen_imports[rel] = ['%s.hx' % i if not i.endswith('.hx') else i for i in t.imports]
        return t.mod_id

    def script_imports(self, rel):
        return self.gen_imports.get(rel, [])

    # -- characters -----------------------------------------------------------
    def char(self, name):
        key = name.lower()
        if key not in self.chars:
            ch = CneCharacter(self.src, name)
            if ch.fallback:
                self.log('character "%s" not found, Codename falls back to bf' % name)
            if not ch.valid:
                self.log('character "%s" has no usable spritesheet (%s)' % (name, ch.sprite))
            self.chars[key] = ch
        return self.chars[key]

    def icon_id(self, icon):
        if icon in self.icons:
            return self.icons[icon]
        ref = self.src.image('icons/' + icon)
        if ref is None:
            self.icons[icon] = ('face', 1.0)
            return self.icons[icon]
        self.src.images.pop(ref.rel, None)
        vid = '%s-%s' % (PREFIX, slug(icon))
        w, h = ref.size()
        amt = max(1, int(round(w / float(h)))) if h else 1
        size = int(math.floor(w / float(amt)))
        if size * amt > w:
            amt = int(math.floor(w / float(size)))
        self.icons[icon] = (vid, size / 150.0, ref, amt, size)
        return self.icons[icon]

    def variant(self, cname, is_player, vslot_bf, slot_scale, dx, dy, with_death):
        ch = self.char(cname)
        key = (ch.name.lower(), bool(is_player), bool(vslot_bf), round(slot_scale, 4), round(dx, 2), round(dy, 2),
               bool(with_death))
        if key in self.variants:
            return self.variants[key]
        if not ch.valid:
            # Base-game animate atlases that V-Slice ships itself.
            return VSLICE_BASE_CHARS.get(ch.name.lower())
        base = '%s-%s' % (PREFIX, slug(ch.name))
        vid = base + ('-p' if is_player else '-o') + ('b' if vslot_bf else '')
        if abs(slot_scale - 1.0) > 1e-4:
            vid += '-s%s' % slug(('%.3f' % slot_scale).rstrip('0').rstrip('.'))
        if abs(dx) > 0.01 or abs(dy) > 0.01:
            vid += '-at%d_%d' % (int(round(dx)), int(round(dy)))
        if with_death:
            vid += '-d'
        n = 2
        while vid in self.variant_data:
            vid = '%s-%d' % (vid, n)
            n += 1
        death = self.char(ch.game_over_char) if with_death else None
        data, meta = compute_variant(ch, is_player, vslot_bf, slot_scale, dx, dy, death)
        self.fit_character(data)
        ic = self.icon_id(ch.icon)
        data['healthIcon'] = {'id': ic[0], 'isPixel': False, 'flipX': False, 'scale': rnd(ic[1], 4)}
        data['name'] = ch.name
        self.variant_data[vid] = data
        self.variant_meta[vid] = meta
        self.variants[key] = vid
        return vid

    def fit_character(self, data):
        """Downscale the atlases of a character to MAX_TEX; scale and animation offsets compensate."""
        paths = {data['assetPath']} | {a['assetPath'] for a in data['animations'] if a.get('assetPath')}
        r = 1.0
        for pth in paths:
            info = self.src.path_info.get(pth)
            if info:
                r = min(r, MAX_TEX / max(1.0, info[0].max_side(info[1])))
        r = min(r, 1.0)
        if r >= 0.9999:
            return
        remap = {}
        for pth in paths:
            ref, f = self.src.path_info[pth]
            remap[pth] = ref.scaled_copy(f * r)
        data['assetPath'] = remap[data['assetPath']]
        for a in data['animations']:
            if a.get('assetPath'):
                a['assetPath'] = remap[a['assetPath']]
            a['offsets'] = [rnd(a['offsets'][0] * r), rnd(a['offsets'][1] * r)]
        sc = data['scale']
        data['scale'] = rnd(sc / r, 4)
        self.log('texture fit: character %s downscaled x%.3f' % (data['name'], r))

    # -- stages ---------------------------------------------------------------
    def stage(self, name):
        if name not in self.stages:
            self.stages[name] = CneStage(self.src, name)
            for w in self.stages[name].warnings:
                self.log('stage %s: %s' % (name, w))
        return self.stages[name]

    def stage_json(self, st):
        sid = '%s-%s' % (PREFIX, slug(st.name))
        if sid in self.stage_out:
            return sid
        props = []
        prop_meta = []
        for kind, item in st.items:
            if kind != 'prop':
                continue
            p = self.prop_json(st, item)
            if p is not None:
                base_name = p['name']
                k = 2
                while any(q['name'] == p['name'] for q in props):
                    p['name'] = '%s_%d' % (base_name, k)
                    k += 1
                item['vs_name'] = p['name']
                props.append(p)
                prop_meta.append({'name': p['name'], 'zoomfactor': item.get('zoomfactor', 1.0), 'r': item.get('r', 1.0),
                                  'visible': item.get('visible', True), 'beat': item.get('beatInfo')})
        def slot_json(nm):
            sl = st.slots[nm]
            return {
                'zIndex': sl.z * 100,
                'position': [rnd(sl.x), rnd(sl.y)],
                'scale': 1,
                'cameraOffsets': [rnd(sl.camx), rnd(sl.camy)],
                'scroll': [rnd(sl.scroll_x), rnd(sl.scroll_y)],
                'alpha': rnd(sl.alpha),
                'angle': rnd(sl.angle),
            }
        data = {
            'version': '1.0.2',
            'name': st.name,
            'cameraZoom': st.zoom,
            'props': props,
            'characters': {'bf': slot_json('boyfriend'), 'dad': slot_json('dad'), 'gf': slot_json('girlfriend')},
        }
        self.stage_out[sid] = (data, prop_meta)
        return sid

    def prop_json(self, st, p):
        z = p['z'] * 100
        common = {
            'name': p['name'],
            'zIndex': z,
            'scroll': [rnd(p['scroll'][0]), rnd(p['scroll'][1])],
            'alpha': rnd(p['alpha']),
            'angle': rnd(p['angle']),
            'flipX': p['flipX'],
            'flipY': p['flipY'],
            'isPixel': not p['antialiasing'],
        }
        if p.get('blend'):
            common['blend'] = p['blend'].lower()
        if p['kind'] == 'box':
            w = p['w'] * (p['sx'] if not p['solid'] else 1.0)
            h = p['h'] * (p['sy'] if not p['solid'] else 1.0)
            x, y = p['x'], p['y']
            if not p['updateHitbox']:
                x += p['w'] / 2.0 * (1 - p['sx'])
                y += p['h'] / 2.0 * (1 - p['sy'])
            out = dict(common)
            out.update({'assetPath': color_to_hex(p['fill']), 'position': [rnd(x), rnd(y)],
                        'scale': [rnd(w), rnd(h)], 'danceEvery': 0, 'animations': []})
            return out
        img = p.get('image')
        if img is None:
            return None
        sx, sy = p['sx'], p['sy']
        frames = p.get('frames')
        if frames:
            fw0, fh0 = frames[0].fw, frames[0].fh
        else:
            fw0, fh0 = img.size()
        x, y = p['x'], p['y']
        if not p['updateHitbox']:
            x += fw0 / 2.0 * (1 - sx)
            y += fh0 / 2.0 * (1 - sy)
        out = dict(common)
        out['assetPath'], r = img.fit()
        p['r'] = r
        sx, sy = sx / r, sy / r
        out['position'] = [rnd(x), rnd(y)]
        out['scale'] = [rnd(sx, 4), rnd(sy, 4)] if sx != sy else rnd(sx, 4)
        if p.get('color'):
            out['color'] = color_to_hex(p['color'])
        out['animType'] = 'sparrow'
        anims_out = []
        danceEvery = 0
        start = None
        beat_names = []
        if frames:
            anims = p['anims']
            for an in anims:
                e = {'name': an['name'], 'offsets': [rnd(an['x'] * r), rnd(an['y'] * r)], 'looped': bool(an['loop']),
                     'frameRate': an['fps']}
                if an.get('allframes'):
                    pref = common_prefix([f.name for f in frames])
                    e['prefix'] = pref
                elif an['prefix'] is None:
                    # raw frame indices: express as a prefix of those frames when possible
                    sel = [frames[i] for i in an['indices'] if 0 <= i < len(frames)]
                    e['prefix'] = common_prefix([f.name for f in sel]) if sel else ''
                else:
                    e['prefix'] = an['prefix']
                    if an['indices']:
                        e['frameIndices'] = an['indices']
                anims_out.append(e)
                if an['type'] == 'beat':
                    beat_names.append(an['name'])
                elif an['type'] == 'loop':
                    start = an['name']
            if beat_names:
                danceEvery = p.get('interval', 2)
                if len(beat_names) == 1:
                    for e in anims_out:
                        if e['name'] == beat_names[0]:
                            e['name'] = 'idle'
                    start = start or 'idle'
                else:
                    # V-Slice bops alternate danceLeft/danceRight; more than two are cycled by the module.
                    ren = {beat_names[0]: 'danceLeft', beat_names[1]: 'danceRight'}
                    for e in anims_out:
                        if e['name'] in ren:
                            e['name'] = ren[e['name']]
                    if len(beat_names) > 2:
                        p['beatInfo'] = beat_names
                    start = start or 'danceLeft'
            if start is None and anims_out:
                start = anims_out[-1]['name']
        out['animations'] = anims_out
        out['danceEvery'] = danceEvery
        if start:
            out['startingAnimation'] = start
        return out

    # -- songs ----------------------------------------------------------------
    def convert_song(self, folder):
        sdir = os.path.join(self.src.mod, 'songs', folder)
        meta_path = os.path.join(sdir, 'meta.json')
        if not os.path.exists(meta_path):
            return
        meta = json.load(open(meta_path, encoding='utf-8'))
        song_id = slug(folder).replace('.', '-')
        if song_id in SKIP_SONGS:
            self.log('song %s skipped (no playable notes)' % folder)
            return
        charts_dir = os.path.join(sdir, 'charts')
        diffs = [d.lower() for d in meta.get('difficulties', [])] or ['hard']
        chart_files = {}
        for d in diffs:
            p = find_ci(charts_dir, d + '.json')
            if p:
                chart_files[d] = p
        if not chart_files:
            self.log('song %s has no charts' % folder)
            return
        extra_events = []
        ep = find_ci(sdir, 'events.json')
        if ep:
            extra_events = json.load(open(ep, encoding='utf-8')).get('events', [])
        song = SongPort(self, folder, song_id, meta, chart_files, extra_events)
        if song.ok:
            self.songs.append(song)

    # -- output ---------------------------------------------------------------
    def write_all(self):
        out = self.out
        os.makedirs(out, exist_ok=True)

        def wjson(rel, data):
            path = os.path.join(out, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=1, ensure_ascii=False)

        for vid, data in self.variant_data.items():
            wjson('data/characters/%s.json' % vid, data)
        for sid, (data, _) in self.stage_out.items():
            wjson('data/stages/%s.json' % sid, data)
        level_songs = []
        for song in self.songs:
            ic = self.variant_data.get(song.opp_vid, {}).get('healthIcon', {}).get('id')
            if ic:
                self.freeplay_icons.setdefault(ic, []).append(song.opp_vid)
        for song in self.songs:
            song.write(wjson)
            level_songs.append(song.song_id)
        for vid, data in self.variant_data.items():   # characters the scripts create
            wjson('data/characters/%s.json' % vid, data)
        # Freeplay lists levels in id order, then each level's songs in order: one level per
        # version of the mod, in the original's order (BaseFreeplay lists + DLC bundle).
        placed = set()
        for i, (lid, title, ids) in enumerate(FREEPLAY_GROUPS):
            songs = [x for x in ids if x in level_songs and x not in placed]
            if lid == 'extras':
                songs += sorted(x for x in level_songs if x not in placed and x not in songs)
            placed.update(songs)
            if not songs:
                continue
            wjson('data/levels/%s-%d-%s.json' % (MOD_ID, i + 1, lid), {
                'version': '1.0.1',
                'name': title,
                'titleAsset': 'storymenu/titles/week1',
                'props': [],
                'background': '#1A0B2E',
                'songs': songs,
                'visible': False,
            })
        # runtime config for the module
        stage_cfg = {}
        for sid, (_, prop_meta) in self.stage_out.items():
            zf = [m for m in prop_meta if abs(m['zoomfactor'] - 1.0) > 1e-6 or not m['visible'] or m['beat']]
            if zf:
                stage_cfg[sid] = zf
        wjson('data/%s/stages.json' % PREFIX, stage_cfg)
        notekinds = sorted(self.notekinds.items())
        wjson('data/%s/notekinds.json' % PREFIX, {k: v for k, v in notekinds})
        self.write_notekind_script(notekinds)
        self.write_notestyles(wjson)
        self.write_runtime(wjson)
        self.copy_images()
        fell_back = media.run_all(self.media_jobs)
        self.log('media: %d files re-encoded (mobile=%s), %d copied unchanged' % (
            len(self.media_jobs) - fell_back, media.MOBILE, fell_back))
        self.write_icons()
        if self.need_dummy:
            d = os.path.join(out, 'images', PREFIX)
            os.makedirs(d, exist_ok=True)
            Image.new('RGBA', (1, 1), (0, 0, 0, 0)).save(os.path.join(d, 'none.png'))
            with open(os.path.join(d, 'none.xml'), 'w') as f:
                f.write('<?xml version="1.0" encoding="utf-8"?>\n<TextureAtlas imagePath="none.png">\n'
                        '  <SubTexture name="none0000" x="0" y="0" width="1" height="1"/>\n</TextureAtlas>\n')
        with open(os.path.join(out, '..', 'port-report.txt'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(self.report) + '\n')
        with open(os.path.join(out, '..', 'script-skips.txt'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(self.script_skips) + '\n')
        with open(os.path.join(out, '..', 'script-partial.txt'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(self.script_partial) + '\n')

    # pre-song cutscene videos of the mod's freeplay (data/states/FreeplayV2.hx + shop_data/behaviour.hx)
    SONG_CUTSCENES = {'pool-parti': 'pizza_tower', 'for-you-someday': 'for-you-someday', 'fertility': 'fertility-5',
                      'kaka': 'vent-art', 'steamunlocked': 'sirope/cinematicaintrosirope',
                      'online.bob': 'SiNoLesGustaComanPito', 'la-odisea-de-cobalea': 'rika-era-el-impostor',
                      'perdizone': 'perdizone_intro'}

    def write_intro(self, wjson, copy):
        """The mod's loading screen (data/states/StartCredits.hx): title card, credits, intro music, cutscene."""
        mod = self.src.mod
        cards = {}
        tp = find_ci_path(mod, 'data/config/tcards.json')
        if tp:
            try:
                cards = {k.lower(): v for k, v in json.load(open(tp, encoding='utf-8')).items()}
            except Exception as e:
                self.log('tcards.json: %s' % e)
        intro = {}
        for song in self.songs:
            names = [str(song.meta.get('name', '')).lower(), song.folder.lower(), song.song_id.lower()]
            entry = {}
            for n in names:
                if not n:
                    continue
                if 'credits' not in entry and n in cards:
                    entry['credits'] = cards[n]
                if 'img' not in entry:
                    ip = find_ci_path(mod, 'images/tcards/%s.png' % n)
                    if ip and os.path.isfile(ip):
                        copy('images/tcards/%s.png' % os.path.basename(ip)[:-4], 'images/bh/tcards/%s.png' % song.song_id)
                        entry['img'] = 'bh/tcards/%s' % song.song_id
                if 'music' not in entry:
                    mp = find_ci_path(mod, 'music/intros/%s.ogg' % n)
                    if mp and os.path.isfile(mp):
                        self.media_jobs.append((media.audio_job, mp, os.path.join(self.out, 'music', 'bhintros', song.song_id + '.ogg')))
                        entry['music'] = 'bhintros/' + song.song_id
                if 'cutscene' not in entry and n in self.SONG_CUTSCENES:
                    v = self.SONG_CUTSCENES[n]
                    vp = find_ci_path(mod, 'videos/%s.mp4' % v)
                    if vp and os.path.isfile(vp):
                        self.media_jobs.append((media.video_job, vp, os.path.join(self.out, 'videos', 'videos', 'bhcut', song.song_id + '.mp4')))
                        entry['cutscene'] = 'bhcut/' + song.song_id
            if entry.get('img') or entry.get('credits'):
                intro[song.song_id] = entry
        for img in ('bg', 'guater'):
            copy('images/tcards/%s.png' % img, 'images/bh/tcards/%s.png' % img)
        copy('sounds/bubbles.ogg', 'sounds/bh/bubbles.ogg')
        copy('shaders/waterDistortion.frag', 'shaders/bh_water.frag')
        copy('shaders/NebulaGreenscreen.frag', 'shaders/bh_green.frag')
        vp = find_ci_path(mod, 'videos/bubbleTrans.mp4')
        if vp:
            self.media_jobs.append((media.video_job, vp, os.path.join(self.out, 'videos', 'videos', 'bhcut', 'bubbleTrans.mp4')))
        wjson('data/bh/intro.json', intro)
        self.log('intro screens: %d songs (%d with a cutscene)' % (len(intro), sum(1 for e in intro.values() if 'cutscene' in e)))

    def write_runtime(self, wjson):
        """Scripts of the port, plus the sounds/fonts/shaders/videos/images they use."""
        out = self.out
        rt = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'runtime')
        for dirpath, _, files in os.walk(rt):
            for fn in files:
                srcf = os.path.join(dirpath, fn)
                dst = os.path.join(out, os.path.relpath(srcf, rt))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copyfile(srcf, dst)
        mod = self.src.mod

        def copy(rel_src, rel_dst):
            p = find_ci_path(mod, rel_src)
            if p is None or not os.path.isfile(p):
                self.log('runtime asset missing: %s' % rel_src)
                return
            dst = os.path.join(out, rel_dst)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if not os.path.exists(dst):
                shutil.copyfile(p, dst)
        for snd in ('gunShot', 'ghost_hit', 'bubblepop'):
            copy('sounds/%s.ogg' % snd, 'sounds/bh/%s.ogg' % snd)
        fdir = os.path.join(mod, 'fonts')
        for fn in sorted(os.listdir(fdir)) if os.path.isdir(fdir) else []:
            copy('fonts/' + fn, 'fonts/' + fn)
        copy('shaders/saturation.frag', 'shaders/bh_saturation.frag')
        copy('shaders/bloom.frag', 'shaders/bh_bloom.frag')
        for img in ('vignette', 'jumpscare'):
            copy('images/%s.png' % img, 'images/bh/%s.png' % img)
        for name in sorted(self.used_videos):
            vp = find_ci_path(mod, 'videos/%s.mp4' % name)
            if vp and os.path.isfile(vp):
                self.media_jobs.append((media.video_job, vp, os.path.join(out, 'videos', 'videos', name + '.mp4')))  # V-Slice reads videos:assets/videos/videos/
            else:
                self.log('runtime asset missing: videos/%s.mp4' % name)
        for key, srcf in sorted(self.script_sounds.items()):
            self.media_jobs.append((media.audio_job, srcf, os.path.join(out, 'sounds', 'bh', key + '.ogg')))
        self.write_intro(wjson, copy)
        self.write_cne_scripts(wjson)
        wjson('data/bh/config.json', {'mobile': media.MOBILE, 'maxTexture': MAX_TEX})
        icon = find_ci_path(mod, 'images/menus/icon.png')
        if icon:
            with Image.open(icon) as im:
                im.convert('RGBA').resize((150, 150), Image.LANCZOS).save(os.path.join(out, '_polymod_icon.png'))
        wjson('_polymod_meta.json', {
            'title': 'BIKINI HORRORS V4: TERROR Y DIVERSION (songs)',
            'description': 'Port of the Codename Engine mod BIKINI HORRORS V4 by Chezzar and team to Friday Night Funkin\' '
                           '(V-Slice 0.8.x). Songs only: play them from Freeplay.',
            'contributors': [{'name': 'Chezzar & the Bikini Horrors team', 'role': 'Original mod'},
                             {'name': 'Codename -> V-Slice converter', 'role': 'Port'}],
            'api_version': '0.8.7',
            'mod_version': '4.0.0',
            'license': 'All rights to the original authors',
        })

    # images the scripts may build paths to at runtime: everything but the menus
    SCRIPT_IMAGE_SKIP = ('menus/', 'states/', 'credits/', 'logos/', 'tcards/', 'icons/', 'title-bg')

    def write_cne_scripts(self, wjson):
        """Generated script modules + every asset a Codename script can reach through Paths."""
        out = self.out
        mod = self.src.mod
        gdir = os.path.join(out, 'scripts', 'bh', 'gen')
        os.makedirs(gdir, exist_ok=True)
        for cls, code in sorted(self.gen_code.items()):
            with open(os.path.join(gdir, cls + '.hxc'), 'w', encoding='utf-8') as fh:
                fh.write(code)
        if not self.gen_code:
            return
        # data/config/*.json|txt the scripts read (Paths.json('config/x'), Assets.getText)
        cfg_src = find_ci_path(mod, 'data/config')
        if cfg_src and os.path.isdir(cfg_src):
            for dp, _, fs in os.walk(cfg_src):
                for fn in fs:
                    if fn.lower().endswith(('.json', '.txt')):
                        sp = os.path.join(dp, fn)
                        dst = os.path.join(out, 'data/bh/cne/config', os.path.relpath(sp, cfg_src))
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        shutil.copyfile(sp, dst)
        wjson('data/bh/imagemap.json', self.cne_images)
        wjson('data/bh/chars.json', self.cne_chars)
        idir = os.path.join(mod, 'images')
        n = 0
        for dp, _, fs in os.walk(idir):
            for fn in fs:
                if not fn.lower().endswith('.png'):
                    continue
                rel = os.path.relpath(os.path.join(dp, fn), idir)[:-4].replace(os.sep, '/')
                if rel.lower().startswith(self.SCRIPT_IMAGE_SKIP):
                    continue
                if self.src.image(rel) is not None:
                    n += 1
        self.log('script images available: %d' % n)
        for sub, dst_sub, ext in (('sounds', 'sounds/bh/script', '.ogg'), ('music', 'music/bh', '.ogg'),
                                  ('shaders', 'shaders/bh', '.frag'), ('shaders', 'shaders/bh', '.vert')):
            d = os.path.join(mod, sub)
            for dp, _, fs in os.walk(d):
                for fn in fs:
                    if not fn.endswith(ext):
                        continue
                    srcf = os.path.join(dp, fn)
                    rel = os.path.relpath(srcf, d).replace(os.sep, '/')
                    dst = os.path.join(out, dst_sub, rel)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    if not os.path.exists(dst):
                        shutil.copyfile(srcf, dst)

    def write_notestyles(self, wjson):
        nd = os.path.join(self.src.mod, 'images', 'game', 'notes')

        def f(n):
            return os.path.join(nd, n)
        styles = {
            'bh-default': lambda: sparrow_style(f('default.png'), f('default.xml'), self.out, 'default',
                                                'Bikini Horrors'),
            'bh-ghostnote': lambda: sparrow_style(f('GhostNote.png'), f('GhostNote.xml'), self.out, 'ghostnote',
                                                  'Bikini Horrors Ghost Note', fallback='bh-default',
                                                  note_only=True),
            'bh-horrornote': lambda: sparrow_style(f('HorrorNote.png'), f('HorrorNote.xml'), self.out,
                                                   'horrornote', 'Bikini Horrors Horror Note',
                                                   fallback='bh-default', note_only=True),
            'bh-combat': lambda: sparrow_style(f('combat.png'), f('combat.xml'), self.out, 'combat',
                                               'Bikini Horrors Combat'),
            'bh-flintstone': lambda: sparrow_style(f('notes_flintstone.png'), f('notes_flintstone.xml'), self.out,
                                                   'flintstone', 'Bikini Horrors Flintstone'),
            'bh-rempalago': lambda: sparrow_style(f('rempalago.png'), f('rempalago.xml'), self.out, 'rempalago',
                                                  'Bikini Horrors Rempalago'),
            'bh-carma': lambda: grid_style(f('carma_noteskin.png'), f('carma_noteskin_END.png'), self.out,
                                           'carma', 'Bikini Horrors Carma', 32, 32, 8, 8, 6 * 0.65,
                                           splashes=False),
        }
        # V-Slice reads several blocks (hold note covers, splash animations, popups) only from the style
        # itself, not from its fallback: a style missing them crashes the game ("Could not load spritesheet").
        # Every style therefore carries all blocks: its own, else bh-default's (note kinds), else base funkin's.
        base = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data',
                                           'funkin_notestyle.json'), encoding='utf-8'))['assets']
        built = {}
        for sid, make in styles.items():
            data = make()
            parents = [built['bh-default']['assets']] if sid != 'bh-default' and 'bh-default' in built else []
            for src_assets in parents + [base]:
                for k, v in src_assets.items():
                    if k not in data['assets']:
                        data['assets'][k] = json.loads(json.dumps(v))
            built[sid] = data
            wjson('data/notestyles/%s.json' % sid, data)

    def write_notekind_script(self, kinds):
        lines = ['import funkin.play.notes.notekind.NoteKind;', '']
        for i, (k, v) in enumerate(kinds):
            cls = 'BHNoteKind%d' % i
            lines.append('class %s extends NoteKind {' % cls)
            lines.append('  public function new() {')
            style = KIND_STYLES.get((v.get('type') or '').lower())
            lines.append('    super("%s", "Bikini Horrors: %s", %s, null, %s, "%s");' % (
                k, v.get('desc', k), '"%s"' % style if style else 'null',
                'true' if v['noanim'] else 'false', v['suffix']))
            if not v.get('scoreable', True):
                lines.append('    scoreable = false;')
            lines.append('  }')
            lines.append('}')
            lines.append('')
        path = os.path.join(self.out, 'scripts', PREFIX, 'notekinds.hxc')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))

    def copy_images(self):
        for rel, ref in self.src.images.items():
            if ref.max_side() > MAX_TEX:
                continue   # only its downscaled copies are used
            dst = os.path.join(self.out, 'images', PREFIX, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if not os.path.exists(dst + '.png'):
                shutil.copyfile(ref.png, dst + '.png')
            if ref.xml and not os.path.exists(dst + '.xml'):
                shutil.copyfile(ref.xml, dst + '.xml')
        def scale_job(job):
            (png, tag), (ref, ratio, rel) = job
            dst = os.path.join(self.out, 'images', PREFIX, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with Image.open(ref.png) as im:
                im = im.convert('RGBA')
                nw = max(1, int(round(im.width * ratio)))
                nh = max(1, int(round(im.height * ratio)))
                im.resize((nw, nh), Image.LANCZOS if ratio < 1 else Image.BICUBIC).save(dst + '.png', optimize=False)
            if not ref.xml:
                return
            with open(ref.xml, 'rb') as f:
                txt = f.read().decode('utf-8', errors='replace')

            def sc(m):
                return '%s="%d"' % (m.group(1), int(round(float(m.group(2)) * ratio)))
            txt = re.sub(r'\b(x|y|width|height|frameX|frameY|frameWidth|frameHeight)="(-?[\d.]+)"', sc, txt)
            with open(dst + '.xml', 'w', encoding='utf-8') as f:
                f.write(txt)

        # only copies that some data file really references (fit_character supersedes the first guess)
        blob = []
        for dp, _, fs in os.walk(os.path.join(self.out, 'data')):
            for fn in fs:
                if fn.endswith('.json'):
                    with open(os.path.join(dp, fn), encoding='utf-8') as fh:
                        blob.append(fh.read())
        blob = '\n'.join(blob)
        jobs = [j for j in self.src.scaled_jobs.items() if '"%s/%s"' % (PREFIX, j[1][2]) in blob]
        self.log('scaled copies: %d of %d referenced' % (len(jobs), len(self.src.scaled_jobs)))
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max(2, os.cpu_count() or 2)) as ex:
            list(ex.map(scale_job, jobs))

    def write_icons(self):
        for icon, info in self.icons.items():
            if info[0] == 'face':
                continue
            vid, scale, ref, amt, size = info
            with Image.open(ref.png) as im:
                im = im.convert('RGBA')
                fh = min(size, im.height)
                frames = []
                for i in range(amt):
                    fr = im.crop((i * size, 0, i * size + size, fh))
                    canvas = Image.new('RGBA', (size, size), (0, 0, 0, 0))
                    canvas.paste(fr, (0, 0))
                    frames.append(canvas.resize((150, 150), Image.LANCZOS))
                if len(frames) < 2:
                    frames.append(frames[0])
                sheet = Image.new('RGBA', (150 * len(frames), 150), (0, 0, 0, 0))
                for i, fr in enumerate(frames):
                    sheet.paste(fr, (150 * i, 0))
                dst = os.path.join(self.out, 'images', 'icons', 'icon-%s.png' % vid)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                sheet.save(dst)
                # Freeplay capsule icons (pixel style, 32x32 of the neutral frame), named after the
                # opponent character ids that use this icon.
                pix = frames[0].resize((32, 32), Image.LANCZOS)
                for cid in self.freeplay_icons.get(vid, []):
                    pdst = os.path.join(self.out, 'images', 'freeplay', 'icons', '%spixel.png' % cid)
                    os.makedirs(os.path.dirname(pdst), exist_ok=True)
                    pix.save(pdst)


def common_prefix(names):
    if not names:
        return ''
    stripped = [re.sub(r'\d+$', '', n) for n in names]
    first = stripped[0]
    if all(s == first for s in stripped):
        return first
    pre = os.path.commonprefix(names)
    return pre


from song_port import SongPort  # noqa: E402
import script_port  # noqa: E402
import cne_transpile  # noqa: E402
import media  # noqa: E402


def main():
    root, out = sys.argv[1], sys.argv[2]
    conv = Converter(root, out)
    conv.dump_script_asts()
    songs_dir = os.path.join(conv.src.mod, 'songs')
    only = set(sys.argv[3].split(',')) if len(sys.argv) > 3 else None
    for folder in sorted(os.listdir(songs_dir)):
        if not os.path.isdir(os.path.join(songs_dir, folder)):
            continue
        if only and folder not in only:
            continue
        conv.convert_song(folder)
    conv.write_all()
    print('songs:', len(conv.songs), 'characters:', len(conv.variant_data), 'stages:', len(conv.stage_out),
          'images:', len(conv.src.images))


if __name__ == '__main__':
    main()
