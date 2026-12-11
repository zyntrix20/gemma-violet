"""Codename Engine character XML -> V-Slice character JSON.

Positioning math (see fnf-port/NOTES.md for the derivation):

Codename draws a character placed at stage position (xc, yc) with
  screen(u) = xc + gx + c*(1-s) + s*F(u) - s*fo                    (normal)
  screen(u) = xc - gx + c*(1+s) + s*F(u) - s*fw_cur + s*fo          (mirrored offsets)
where gx = xml x, c = half of the atlas' first frame, s = scale, fo = anim offset,
F(u) = the frame pixel after flipX.  V-Slice draws
  screen(u) = x_vs + s*F(u) - s*ao,   x_vs = P - s*fw_i/2  (feet origin)
so with the stage slot P = (xc, yc) the V-Slice animation offset `ao` is solved
for every animation.  The same is done on the Y axis (feet = bottom).
"""
import os

from cne_assets import (find_ci, parse_xml_lenient, load_sparrow, prefix_frames,
                        indices_frames, parse_number_range, fnum, fbool)


class CneAnim:
    def __init__(self, node):
        a = node.attrib
        self.name = a.get('name')
        self.prefix = a.get('anim')
        self.fps = fnum(a.get('fps'), 24.0)
        if self.fps <= 0:
            self.fps = 24.0
        self.loop = fbool(a.get('loop'), False)
        self.x = fnum(a.get('x'), 0.0)
        self.y = fnum(a.get('y'), 0.0)
        self.indices = parse_number_range(a['indices']) if a.get('indices') else []
        self.forced = a.get('forced')


class CneCharacter:
    """A parsed Codename character."""

    def __init__(self, src, name):
        self.src = src
        self.requested = name
        path = src.char_xml(name)
        self.fallback = False
        if path is None:
            # Codename falls back to its default character.
            path = src.char_xml('bf')
            self.fallback = True
        self.xml_path = path
        self.name = os.path.splitext(os.path.basename(path))[0]
        root = parse_xml_lenient(path)
        a = root.attrib
        self.attrs = a
        self.player_offsets = fbool(a.get('isPlayer'), False)
        self.gx = fnum(a.get('x'), 0.0)
        self.gy = fnum(a.get('y'), 0.0)
        self.camx = fnum(a.get('camx'), 0.0)
        self.camy = fnum(a.get('camy'), 0.0)
        self.hold_time = fnum(a.get('holdTime'), 4.0)
        self.flip_attr = fbool(a.get('flipX'), False)
        self.icon = a.get('icon') or self.name
        self.color = a.get('color')
        self.game_over_char = a.get('gameOverChar') or 'bf-dead'
        self.scale = fnum(a.get('scale'), 1.0)
        self.antialiasing = fbool(a.get('antialiasing'), True)
        self.interval = int(fnum(a.get('interval'), 0) or 0)
        self.centercam = fbool(a.get('centercam'), True) if 'centercam' in a else True
        self.sprite = a.get('sprite') or self.name
        def_fps = fnum(a.get('defFps'), 24.0)
        self.anims = []
        for node in root:
            if node.tag != 'anim':
                continue
            an = CneAnim(node)
            if an.name is None:
                continue
            if 'fps' not in node.attrib and def_fps != 24.0:
                an.fps = def_fps
            self.anims.append(an)
        self.image = src.image('characters/' + self.sprite)
        self.frames = []
        self.sheets = []          # extra ImageRefs (Codename folder atlases)
        self.frame_sheet = {}     # id(frame) -> ImageRef
        if self.image and self.image.png and not self.image.xml:
            # Plain picture: Codename shows it as a single frame.
            self.image.xml = src.single_frame_xml(self.image, self.anims[0].prefix if self.anims else 'idle')
        if self.image and self.image.xml:
            self.frames = load_sparrow(self.image.xml)
        elif not (self.image and self.image.png):
            # Codename loads every atlas inside a folder named like the sprite.
            refs = src.folder_images('characters/' + self.sprite)
            for ref in refs:
                if not ref.xml:
                    continue
                for fr in load_sparrow(ref.xml):
                    self.frames.append(fr)
                    self.frame_sheet[id(fr)] = ref
                self.sheets.append(ref)
            if self.sheets:
                self.image = self.sheets[0]
        self.valid = bool(self.frames)
        if self.valid:
            self.fw0 = self.frames[0].fw
            self.fh0 = self.frames[0].fh
        else:
            self.fw0 = self.fh0 = 0.0
        names = [an.name for an in self.anims]
        self.dancer = 'danceLeft' in names and 'danceRight' in names

    # ------------------------------------------------------------------
    def anim_by_name(self, name):
        for an in self.anims:
            if an.name == name:
                return an
        return None

    def anim_sheet(self, an):
        """ImageRef holding the frames of `an` (None = the main atlas)."""
        if not self.sheets:
            return None
        fr = self.anim_first_frame(an)
        ref = self.frame_sheet.get(id(fr)) if fr is not None else None
        if ref is None or ref is self.sheets[0]:
            return None
        return ref

    def anim_first_frame(self, an):
        if an.indices:
            if an.prefix is None:
                idx = an.indices[0]
                return self.frames[idx] if 0 <= idx < len(self.frames) else None
            fr = indices_frames(self.frames, an.prefix, an.indices[:1])
            return fr[0] if fr else None
        if an.prefix is None:
            return None
        fr = prefix_frames(self.frames, an.prefix)
        return fr[0] if fr else None

    def swapped_anims(self, swap):
        """Animation list as Codename has it after swapLeftRightAnimations()."""
        result = []
        names = {an.name for an in self.anims}
        for an in self.anims:
            src_an = an
            if swap:
                n = an.name
                other = None
                if n.startswith('singLEFT'):
                    other = 'singRIGHT' + n[len('singLEFT'):]
                elif n.startswith('singRIGHT'):
                    other = 'singLEFT' + n[len('singRIGHT'):]
                if other is not None and other in names:
                    src_an = self.anim_by_name(other)
            result.append((an.name, src_an))
        return result


def vslice_anim_entry(name, an, offsets, asset_path=None):
    e = {
        'name': name,
        'prefix': an.prefix if an.prefix is not None else '',
        'offsets': [round(offsets[0], 3), round(offsets[1], 3)],
        'looped': bool(an.loop),
        'frameRate': an.fps,
    }
    if an.indices:
        e['frameIndices'] = list(an.indices)
    if asset_path:
        e['assetPath'] = asset_path
    return e


def compute_variant(ch, is_player, vslot_bf, slot_scale, dx, dy, death_char=None):
    """Build the V-Slice character JSON for one placement of a Codename character.

    is_player: Codename `isPlayer` (= stage slot flip) for this placement.
    vslot_bf:  whether V-Slice puts it in the `bf` slot (V-Slice inverts flipX there).
    slot_scale: Codename stage position scale multiplier.
    dx, dy:    Codename position minus the V-Slice anchor position.
    """
    s = ch.scale * slot_scale
    flip_final = ch.flip_attr != is_player
    flipped_offsets = is_player != ch.player_offsets
    anims = ch.swapped_anims(flipped_offsets)

    # Frame V-Slice uses when computing its hitbox (dance(true) -> idle/danceRight).
    hit_name = 'danceRight' if ch.dancer else 'idle'
    hit_an = None
    for n, an in anims:
        if n == hit_name:
            hit_an = an
            break
    if hit_an is None and anims:
        hit_an = anims[0][1]
    fr_i = ch.anim_first_frame(hit_an) if hit_an else None
    fw_i = fr_i.fw if fr_i else ch.fw0
    fh_i = fr_i.fh if fr_i else ch.fh0
    c_x = ch.fw0 / 2.0
    c_y = ch.fh0 / 2.0

    def offsets_for(an, gx=ch.gx, gy=ch.gy, cx=c_x, cy=c_y, fw_cur=None):
        if fw_cur is None:
            fr = ch.anim_first_frame(an)
            fw_cur = fr.fw if fr else fw_i
        if flipped_offsets:
            ox = fw_cur - an.x - fw_i / 2.0 + (gx - cx * (1 + s)) / s
        else:
            ox = an.x - fw_i / 2.0 - (gx + cx * (1 - s)) / s
        oy = an.y - fh_i - (gy + cy * (1 - s)) / s
        return [ox - dx / s, oy - dy / s]

    out_anims = []
    for name, an in anims:
        if an.prefix is None and not an.indices:
            continue
        sheet = ch.anim_sheet(an)
        out_anims.append(vslice_anim_entry(name, an, offsets_for(an),
                                           asset_path=sheet.vslice_path if sheet else None))

    render_type = 'multisparrow' if ch.sheets[1:] else 'sparrow'
    death_cam = None
    if death_char is not None and death_char.valid:
        have = {e['name'] for e in out_anims}
        dc = death_char
        # Codename: new Character(char.x, char.y, gameOverChar, char.isPlayer), no stage scale.
        d_flipped = is_player != dc.player_offsets
        d_anims = dc.swapped_anims(d_flipped)
        d_c_x = dc.fw0 / 2.0
        d_c_y = dc.fh0 / 2.0
        d_s = dc.scale
        # V-Slice draws every animation with this character's scale `s`, so the
        # death atlas is resampled by d_s / s when the two differ.
        ratio = d_s / s
        death_path = dc.image.vslice_path
        if abs(ratio - 1.0) > 1e-4:
            death_path = dc.image.scaled_copy(ratio)
        added = False
        for name, an in d_anims:
            if name not in ('firstDeath', 'deathLoop', 'deathConfirm') or (name in have and dc is ch):
                continue
            fr = dc.anim_first_frame(an)
            if fr is None:
                continue
            a_path = death_path
            sheet = dc.anim_sheet(an) or (dc.sheets[0] if dc.sheets else None)
            if sheet is not None:
                a_path = sheet.vslice_path if abs(ratio - 1.0) <= 1e-4 else sheet.scaled_copy(ratio)
            fw_cur = fr.fw
            # Codename screen = xc + ox_screen + d_s*F(u)
            if d_flipped:
                ox_screen = -dc.gx + d_c_x * (1 + d_s) - d_s * fw_cur + d_s * an.x
            else:
                ox_screen = dc.gx + d_c_x * (1 - d_s) - d_s * an.x
            oy_screen = dc.gy + d_c_y * (1 - d_s) - d_s * an.y
            # V-Slice screen = x_vs + s*F'(u) - s*ao with x_vs = xc - dx - s*fw_i/2
            ox = (-(s * fw_i / 2.0) - ox_screen) / s
            oy = (-(s * fh_i) - oy_screen) / s
            # remove the character's own death anim if the game over char replaces it
            out_anims = [e for e in out_anims if e['name'] != name]
            out_anims.append(vslice_anim_entry(name, an, [ox - dx / s, oy - dy / s],
                                               asset_path=a_path))
            added = True
        if added:
            render_type = 'multisparrow'
            death_cam = codename_camera(dc, is_player, 0.0, 0.0, 0.0, 0.0)

    # V-Slice applies `!flipX` for characters in the bf slot.
    data_flip = (not flip_final) if vslot_bf else flip_final

    side = -100.0 if is_player else 150.0
    mid_x = c_x if ch.centercam else 0.0
    mid_y = c_y if ch.centercam else 0.0
    cam_off = [mid_x + side + ch.gx + ch.camx + dx,
               mid_y - 100.0 + ch.gy + ch.camy + s * fh_i / 2.0 + dy]

    death_offsets = [0, 0]
    if death_cam is not None:
        normal_cam = codename_camera(ch, is_player, 0.0, 0.0, 0.0, 0.0)
        death_offsets = [round(death_cam[0] - normal_cam[0], 3), round(death_cam[1] - normal_cam[1], 3)]

    danceEvery = 1 if ch.dancer else 2
    if ch.interval > 0:
        danceEvery = ch.interval

    names = [e['name'] for e in out_anims]
    if ch.dancer:
        starting = 'danceRight'
    elif 'idle' in names or not names:
        starting = 'idle'
    else:
        # Codename shows the first animation of characters without an idle.
        starting = names[0]
    data = {
        'version': '1.0.2',
        'name': ch.name,
        'renderType': render_type,
        'assetPath': ch.image.vslice_path,
        'scale': s,
        'isPixel': not ch.antialiasing,
        'offsets': [0, 0],
        'cameraOffsets': [round(cam_off[0], 3), round(cam_off[1], 3)],
        'flipX': data_flip,
        'singTime': ch.hold_time,
        'danceEvery': danceEvery,
        'startingAnimation': starting,
        'healthIcon': {'id': None, 'isPixel': False, 'flipX': False},
        'death': {'cameraOffsets': death_offsets, 'cameraZoom': 1.0},
        'animations': out_anims,
    }
    meta = {
        'fw0': ch.fw0, 'fh0': ch.fh0, 'fw_i': fw_i, 'fh_i': fh_i, 's': s,
        'flip_final': flip_final,
    }
    return data, meta


def codename_camera(ch, is_player, x_c, y_c, slot_camx, slot_camy):
    """Codename getCameraPosition() for a character placed at (x_c, y_c)."""
    mid_x = ch.fw0 / 2.0 if ch.centercam else 0.0
    mid_y = ch.fh0 / 2.0 if ch.centercam else 0.0
    side = -100.0 if is_player else 150.0
    return (x_c + mid_x + side + ch.gx + ch.camx + slot_camx,
            y_c + mid_y - 100.0 + ch.gy + ch.camy + slot_camy)
