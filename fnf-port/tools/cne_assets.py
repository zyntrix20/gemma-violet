"""Helpers to read a Codename Engine mod (XML characters/stages, sparrow atlases)."""
import os
import re
import xml.etree.ElementTree as ET

from PIL import Image


def find_ci(directory, name):
    """Case-insensitive file lookup (Codename mods are made on Windows)."""
    if not os.path.isdir(directory):
        return None
    exact = os.path.join(directory, name)
    if os.path.exists(exact):
        return exact
    low = name.lower()
    for entry in os.listdir(directory):
        if entry.lower() == low:
            return os.path.join(directory, entry)
    return None


def find_ci_path(root, rel):
    """Resolve a relative path (with folders) case-insensitively under root."""
    cur = root
    for part in rel.replace('\\', '/').split('/'):
        if part in ('', '.'):
            continue
        nxt = find_ci(cur, part)
        if nxt is None:
            return None
        cur = nxt
    return cur


def parse_xml_lenient(path):
    """Parse an XML file, tolerating the small errors Codename's parser accepts."""
    with open(path, 'rb') as f:
        raw = f.read()
    text = raw.decode('utf-8', errors='replace')
    if text.startswith('﻿'):
        text = text[1:]
    try:
        return ET.fromstring(text)
    except ET.ParseError:
        pass
    # Common issues: bare '&', duplicated attributes, stray characters in tags.
    fixed = re.sub(r'&(?!(amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)', '&amp;', text)
    fixed = re.sub(r'<!--.*?-->', '', fixed, flags=re.S)
    try:
        return ET.fromstring(fixed)
    except ET.ParseError:
        pass

    # Remove duplicate attributes inside tags.
    def dedupe(m):
        tag = m.group(0)
        seen = set()
        out = []
        for am in re.finditer(r'([\w:.-]+)\s*=\s*("[^"]*"|\'[^\']*\')', tag):
            if am.group(1) in seen:
                continue
            seen.add(am.group(1))
            out.append('%s=%s' % (am.group(1), am.group(2)))
        head = re.match(r'<\s*([\w:.-]+)', tag)
        if not head:
            return tag
        close = '/>' if tag.rstrip().endswith('/>') else '>'
        return '<%s %s%s' % (head.group(1), ' '.join(out), close)
    fixed2 = re.sub(r'<\s*[\w:.-]+[^<>]*>', lambda m: m.group(0) if m.group(0).startswith('</') or m.group(0).startswith('<?') else dedupe(m), fixed)
    return ET.fromstring(fixed2)


class Frame:
    __slots__ = ('name', 'w', 'h', 'fx', 'fy', 'fw', 'fh')

    def __init__(self, name, w, h, fx, fy, fw, fh):
        self.name = name
        self.w = w
        self.h = h
        self.fx = fx
        self.fy = fy
        self.fw = fw
        self.fh = fh


_atlas_cache = {}


def load_sparrow(xml_path):
    """Returns the list of frames of a sparrow atlas, in file order."""
    if xml_path in _atlas_cache:
        return _atlas_cache[xml_path]
    frames = []
    with open(xml_path, 'rb') as f:
        text = f.read().decode('utf-8', errors='replace')
    for m in re.finditer(r'<SubTexture\b([^>]*)/?>', text):
        attrs = dict(re.findall(r'([\w]+)\s*=\s*"([^"]*)"', m.group(1)))
        try:
            w = float(attrs.get('width', 0))
            h = float(attrs.get('height', 0))
        except ValueError:
            continue
        rotated = attrs.get('rotated', 'false') == 'true'
        if 'frameWidth' in attrs:
            fw = float(attrs['frameWidth'])
            fh = float(attrs['frameHeight'])
        else:
            fw, fh = (h, w) if rotated else (w, h)
        frames.append(Frame(attrs.get('name', ''), w, h,
                            float(attrs.get('frameX', 0)), float(attrs.get('frameY', 0)), fw, fh))
    _atlas_cache[xml_path] = frames
    return frames


_num_re = re.compile(r'^(.*?)(\d+)$')


def prefix_frames(frames, prefix):
    """Frames an addByPrefix call would use, in the order flixel plays them."""
    sel = [f for f in frames if f.name.startswith(prefix)]

    def key(f):
        name = f.name
        if name.endswith('.png'):
            name = name[:-4]
        m = _num_re.match(name)
        return int(m.group(2)) if m else 0
    sel.sort(key=key)
    return sel


def indices_frames(frames, prefix, indices, postfix=''):
    out = []
    for idx in indices:
        for f in frames:
            n = f.name
            if n.startswith(prefix) and n.endswith(postfix):
                mid = n[len(prefix):len(n) - len(postfix)] if postfix else n[len(prefix):]
                try:
                    if int(mid) == idx:
                        out.append(f)
                        break
                except ValueError:
                    pass
    return out


def parse_number_range(text):
    """Port of CoolUtil.parseNumberRange."""
    result = []
    for part in text.split(','):
        part = part.strip()
        if '..' in part:
            a, b = part.split('..', 1)
            try:
                a = int(a.strip())
                b = int(b.strip())
            except ValueError:
                continue
            if a < b:
                result.extend(range(a, b + 1))
            else:
                result.extend(range(a, b - 1, -1))
        elif part:
            try:
                result.append(int(float(part)))
            except ValueError:
                pass
    return result


_img_size_cache = {}


def image_size(png_path):
    if png_path not in _img_size_cache:
        with Image.open(png_path) as im:
            _img_size_cache[png_path] = im.size
    return _img_size_cache[png_path]


def fnum(v, default=None):
    if v is None:
        return default
    try:
        x = float(v)
        if x != x:  # NaN
            return default
        return x
    except (TypeError, ValueError):
        return default


def fbool(v, default=False):
    if v is None:
        return default
    return str(v).strip().lower() == 'true'
