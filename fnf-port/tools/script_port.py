"""Codename stage/song HScript -> declarative timeline for the BHCore runtime.

V-Slice cannot run Codename scripts (different API, and Polymod blacklists
the reflection the scripts would need), so the scripts are *compiled* here
into a small, safe op list that BHCore interprets:

  init:  what create()/postCreate() do (script sprites, cameras, initial
         alpha/visibility/position of stage sprites and characters...);
  steps: what stepHit()/beatHit() do at a given step (switch(curStep),
         `if (curStep == N)`): property sets, FlxTween.tween/color/angle/num
         on known objects, playAnim, camera flash/shake/zoom, sounds, timers.

Anything that cannot be translated exactly is skipped (never guessed) and
listed in the port report.

Input: the JSON AST written by tools/astdump (Polymod's HScript parser).

Timeline format (all JSON):
  target T: ["p", prop] stage prop | ["a", "bf"|"dad"|"gf"] main character
            ["sa", strumline, index] strumline character | ["s", id] script sprite
            ["c", "game"|"hud"|id] camera | ["st", strumline, lane] strum
  expr   E: number | string | bool | null | ["g", T, [path]] | ["o", op, E, E]
            ["u", op, E] | ["k", name] | ["f", fn, [E...]] | ["t", E, E, E] | ["l", [E...]]
  ops:   see BHCore.runOp.
"""
import json
import os
import re
import subprocess

MAX_INLINE_DEPTH = 4
MAX_UNROLL = 64

EASES = None
FLX_COLORS = {
    'BLACK': 0xFF000000, 'WHITE': 0xFFFFFFFF, 'RED': 0xFFFF0000, 'GREEN': 0xFF008000,
    'LIME': 0xFF00FF00, 'BLUE': 0xFF0000FF, 'YELLOW': 0xFFFFFF00, 'ORANGE': 0xFFFFA500,
    'PURPLE': 0xFF800080, 'PINK': 0xFFFFC0CB, 'MAGENTA': 0xFFFF00FF, 'CYAN': 0xFF00FFFF,
    'GRAY': 0xFF808080, 'BROWN': 0xFF8B4513, 'TRANSPARENT': 0x00000000,
}
NAMED_COLORS = {k.lower(): v for k, v in FLX_COLORS.items()}

# properties a timeline may write
SET_PROPS = {
    ('alpha',), ('visible',), ('x',), ('y',), ('angle',), ('scale', 'x'), ('scale', 'y'),
    ('color',), ('flipX',), ('flipY',), ('scrollFactor', 'x'), ('scrollFactor', 'y'),
    ('antialiasing',), ('active',), ('offset', 'x'), ('offset', 'y'), ('origin', 'x'), ('origin', 'y'),
    ('blend',),
}
CAM_PROPS = {('alpha',), ('visible',), ('angle',), ('zoom',), ('scroll', 'x'), ('scroll', 'y'),
             ('x',), ('y',), ('bgColor',)}
TWEEN_PROPS = {('alpha',), ('x',), ('y',), ('angle',), ('scale', 'x'), ('scale', 'y'),
               ('scrollFactor', 'x'), ('scrollFactor', 'y'), ('offset', 'x'), ('offset', 'y')}
TWEEN_CAM_PROPS = {('alpha',), ('angle',), ('zoom',), ('scroll', 'x'), ('scroll', 'y'), ('x',), ('y',)}
BLENDS = {'ADD': 'add', 'MULTIPLY': 'multiply', 'SCREEN': 'screen', 'NORMAL': 'normal',
          'OVERLAY': 'overlay', 'LIGHTEN': 'lighten', 'DARKEN': 'darken', 'SUBTRACT': 'subtract',
          'DIFFERENCE': 'difference', 'INVERT': 'invert', 'HARDLIGHT': 'hardlight'}
SILENT_CALLS = {'trace', 'print'}
SAVE_DEFAULTS = {'mech': False, 'priv': True, 'bloom': False}
# Codename HUD objects -> V-Slice PlayState fields (score/misses/accuracy share one text there)
HUD_OBJECTS = {'healthBar': 'healthBar', 'healthBarBG': 'healthBarBG', 'iconP1': 'iconP1', 'iconP2': 'iconP2',
               'scoreTxt': 'scoreText', 'missesTxt': 'scoreText', 'accuracyTxt': 'scoreText'}


class Unsupported(Exception):
    pass


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def dump_asts(hx_files, astdump_dir, out_dir, haxe, haxe_std, mini):
    """Parse every script with Polymod's parser (tools/astdump) into JSON ASTs."""
    os.makedirs(out_dir, exist_ok=True)
    lst = os.path.join(out_dir, '_files.txt')
    with open(lst, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(hx_files))
    env = dict(os.environ, HAXE_STD_PATH=haxe_std)
    r = subprocess.run([haxe, '-cp', astdump_dir, '-cp', mini, '-D', 'hscriptPos', '--run', 'Main', out_dir, lst],
                       env=env, capture_output=True, text=True)
    fails = [l for l in r.stdout.splitlines() if l.startswith('FAIL')]
    return fails


def ast_name(path):
    return path.replace('/', '__').replace('.', '_') + '.json'


# ---------------------------------------------------------------------------
class Env:
    """Compile-time bindings: name -> ('T', target) | ('E', expr)."""

    def __init__(self, parent=None, binds=None):
        self.parent = parent
        self.binds = dict(binds or {})

    def get(self, name):
        e = self
        while e is not None:
            if name in e.binds:
                return e.binds[name]
            e = e.parent
        return None


class ScriptCompiler:
    def __init__(self, song, ctx):
        """ctx: dict with
             props: {cne name: vslice prop name}
             strumlines: number of strumlines, P/O/G indices
             image(key) -> runtime image key or None (copies assets)
             sound(key) -> runtime sound key or None
        """
        self.song = song
        self.ctx = ctx
        self.skipped = []
        self.scopes = {}       # script path -> its variables
        self.sprites = {}      # script var -> sprite id   (current script)
        self.cams = {}         # script var -> camera id   (current script)
        self.aliases = {}      # script var -> target      (current script)
        self.broken = set()    # script objects that could not be created
        self.partial = {}      # target -> skipped statements that changed its alpha/visibility
        self.vars = set()      # runtime variables of the current script
        self.guards = []       # non-step conditions around step code
        self.inline_stack = []
        self.depth = 0
        self.timed = {}        # ms -> ops (HScript Call events)
        self.funcs = {}        # name -> (args, body) of the script being compiled
        self.funcs_by_file = {}
        self.ops_init = []
        self.ops_start = []
        self.steps = {}        # step -> [ops]
        self.touched = []
        self._touched = set()
        self.file = None
        self.mode = 'init'
        self.consts = {}       # never reassigned top-level constants (current script)
        self.assigned = set()
        self.counter = 0

    # -------------------------------------------------------------- helpers
    def skip(self, e, why):
        line = e[1] if isinstance(e, list) and len(e) > 1 and isinstance(e[1], int) else '?'
        self.skipped.append('%s:%s %s' % (self.file, line, why))
        # objects this skipped statement would have changed visibly
        txt = json.dumps(e)
        if '"alpha"' in txt or '"visible"' in txt or 'remove' in txt or 'destroy' in txt or 'kill' in txt:
            for n in set(re.findall(r'\["EIdent", \d+, "([A-Za-z_][A-Za-z0-9_]*)"\]', txt)):
                t = None
                if n in self.sprites:
                    t = ['s', self.sprites[n]]
                elif n in self.ctx['props']:
                    t = ['p', self.ctx['props'][n]]
                if t is not None:
                    self.partial.setdefault(json.dumps(t), []).append('%s:%s' % (self.file, line))

    def touch(self, t):
        k = json.dumps(t)
        if k not in self._touched and t[0] in ('p', 'a', 'sa', 'ak', 'st', 'c', 'h'):
            self._touched.add(k)
            self.touched.append(t)

    @staticmethod
    def k(e):
        return e[0] if isinstance(e, list) and e else None

    # -------------------------------------------------------------- scanning
    def use_scope(self, path):
        sc = self.scopes.setdefault(path, {'sprites': {}, 'cams': {}, 'aliases': {}, 'broken': set(),
                                           'vars': set(), 'idx': len(self.scopes)})
        self.file = path
        self.sprites, self.cams, self.aliases, self.broken = sc['sprites'], sc['cams'], sc['aliases'], sc['broken']
        self.scope_idx = sc['idx']
        self.vars = sc['vars']

    def other_scope(self, n):
        """Codename `public var`s of the other scripts of the song."""
        for path, sc in self.scopes.items():
            if path == self.file or n in sc['broken']:
                continue
            if n in sc['sprites']:
                return ['s', sc['sprites'][n]]
            if n in sc['cams']:
                return ['c', sc['cams'][n]]
            if n in sc['aliases']:
                return sc['aliases'][n]
        return None

    def scan(self, ast, path):
        """First pass over a script: functions, script sprites, cameras, aliases."""
        self.use_scope(path)
        body = ast[2] if ast[0] == 'EBlock' else [ast]
        funcs = self.funcs_by_file.setdefault(path, {})
        for e in body:
            if e[0] == 'EFunction' and e[4]:
                funcs[e[4]] = (e[2], e[3])
        # var x = new FlxSprite / new FlxCamera / character aliases: anywhere in create/postCreate/top level
        def visit(e):
            if not isinstance(e, list) or not e or not isinstance(e[0], str):
                if isinstance(e, list):
                    for x in e:
                        visit(x)
                elif isinstance(e, dict):
                    for x in e.values():
                        visit(x)
                return
            kind = e[0]
            if kind in ('EVar', 'EFinal') and len(e) > 4 and e[4] is not None:
                self.classify_assign(e[2], e[4])
            elif kind == 'EBinop' and e[2] == '=' and self.k(e[3]) == 'EIdent':
                self.classify_assign(e[3][2], e[4])
            if kind == 'EBinop' and e[2] in ('=', '+=', '-=', '*=', '/=') and self.k(e[3]) == 'EIdent':
                self.assigned.add(e[3][2])
            if kind == 'EUnop' and e[2] in ('++', '--') and self.k(e[4]) == 'EIdent':
                self.assigned.add(e[4][2])
            for x in e[2:]:
                visit(x)
        visit(body)

    def new_class(self, e):
        """new FlxSprite(...) possibly followed by chained calls -> class name."""
        while self.k(e) == 'ECall' and self.k(e[2]) == 'EField':
            e = e[2][2]
        if self.k(e) == 'ENew':
            return e[2]
        return None

    def classify_assign(self, name, value):
        cls = self.new_class(value)
        if cls in ('FlxSprite', 'FunkinSprite', 'FlxSkewedSprite', 'FlxBackdrop'):
            if name not in self.sprites:
                self.sprites[name] = '%s_%d_%s' % (self.song, self.scope_idx, name)
        elif cls == 'FlxCamera':
            if name not in self.cams:
                self.cams[name] = name
        else:
            t = self.try_target(value, Env())
            if t is not None and name not in self.aliases and name not in self.sprites:
                if t[0] == 'sa':
                    keys = self.ctx['sl_actors']
                    if t[1] < len(keys) and t[2] < len(keys[t[1]]):
                        t = ['ak', keys[t[1]][t[2]]]
                self.aliases[name] = t

    # -------------------------------------------------------------- targets
    def strip_game(self, e):
        """game.x / PlayState.instance.x / FlxG.state.x -> x"""
        if self.k(e) == 'EField':
            base = e[2]
            if self.k(base) == 'EIdent' and base[2] in ('game', 'state'):
                return ['EIdent', e[1], e[3]]
            if (self.k(base) == 'EField' and self.k(base[2]) == 'EIdent' and
                    (base[2][2], base[3]) in (('PlayState', 'instance'), ('FlxG', 'state'))):
                return ['EIdent', e[1], e[3]]
        return e

    def const_int(self, e, env):
        try:
            v = self.expr(e, env)
        except Unsupported:
            return None
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        return int(v)

    def strumline_index(self, e, env):
        """strumLines.members[i] / playerStrums / cpuStrums -> i"""
        e = self.strip_game(e)
        if self.k(e) == 'EIdent':
            b = env.get(e[2])
            if b and b[0] == 'SL':
                return b[1]
            if e[2] == 'playerStrums':
                return self.ctx['P']
            if e[2] in ('cpuStrums', 'opponentStrums'):
                return self.ctx['O']
            return None
        if self.k(e) == 'EArray':
            base = self.strip_game(e[2])
            if self.k(base) == 'EField' and base[3] == 'members':
                base = self.strip_game(base[2])
            if self.k(base) == 'EIdent' and base[2] == 'strumLines':
                i = self.const_int(e[3], env)
                if i is not None and 0 <= i < self.ctx['nsl']:
                    return i
        return None

    def try_target(self, e, env):
        try:
            return self.target(e, env)
        except Unsupported:
            return None

    def target(self, e, env):
        e = self.strip_game(e)
        kind = self.k(e)
        if kind == 'EParent':
            return self.target(e[2], env)
        if kind == 'ECast':
            return self.target(e[2], env)
        if kind == 'EIdent':
            n = e[2]
            b = env.get(n)
            if b is not None:
                if b[0] == 'T':
                    return b[1]
                raise Unsupported('not an object: ' + n)
            if n in self.consts:
                raise Unsupported('not an object: ' + n)
            if n in self.broken:
                raise Unsupported('object not created: ' + n)
            if n in self.sprites:
                return ['s', self.sprites[n]]
            if n in self.cams:
                return ['c', self.cams[n]]
            if n in ('boyfriend', 'bf'):
                return ['a', 'bf']
            if n == 'dad':
                return ['a', 'dad']
            if n in ('gf', 'girlfriend'):
                return ['a', 'gf']
            if n == 'camGame' or (n == 'camera' and n not in self.ctx['props']):
                return ['c', 'game']
            if n in HUD_OBJECTS:
                return ['h', HUD_OBJECTS[n]]
            if n == 'camHUD':
                return ['c', 'hud']
            if n in self.aliases:
                return self.aliases[n]
            if n in self.ctx['props']:
                return ['p', self.ctx['props'][n]]
            o = self.other_scope(n)
            if o is not None:
                return o
            raise Unsupported('unknown object ' + n)
        if kind == 'EField':
            base, fld = e[2], e[3]
            if self.k(base) == 'EIdent' and base[2] == 'FlxG' and fld == 'camera':
                return ['c', 'game']
            if self.k(base) == 'EIdent' and base[2] == 'stage' and fld in self.ctx['props']:
                return ['p', self.ctx['props'][fld]]
            raise Unsupported('field target')
        if kind == 'ECall':
            fn = e[2]
            if (self.k(fn) == 'EField' and fn[3] == 'getSprite' and self.k(fn[2]) == 'EIdent' and
                    fn[2][2] == 'stage' and len(e[3]) == 1):
                nm = self.expr(e[3][0], env)
                if isinstance(nm, str) and nm in self.ctx['props']:
                    return ['p', self.ctx['props'][nm]]
            raise Unsupported('call target')
        if kind == 'EArray':
            base = self.strip_game(e[2])
            # strumLines.members[i].characters[j]
            if self.k(base) == 'EField' and base[3] == 'characters':
                si = self.strumline_index(base[2], env)
                j = self.const_int(e[3], env)
                if si is not None and j is not None:
                    return ['sa', si, j]
            # strumLines.members[i].members[j] / playerStrums.members[j]
            if self.k(base) == 'EField' and base[3] == 'members':
                si = self.strumline_index(base[2], env)
                j = self.const_int(e[3], env)
                if si is not None and j is not None and 0 <= j < 4:
                    return ['st', si, j]
            raise Unsupported('array target')
        raise Unsupported('target ' + str(kind))

    def split_path(self, e, env):
        """a.b.c -> (target(a), ['b','c']) choosing the longest resolvable prefix."""
        path = []
        cur = self.strip_game(e)
        while True:
            t = self.try_target(cur, env)
            if t is not None:
                return t, list(reversed(path))
            if self.k(cur) == 'EField':
                path.append(cur[3])
                cur = self.strip_game(cur[2])
                continue
            root = cur[2] if self.k(cur) == 'EIdent' else (cur[0] if isinstance(cur, list) else '?')
            raise Unsupported('no object in path: %s.%s' % (root, '.'.join(reversed(path))))

    # -------------------------------------------------------------- expressions
    def expr(self, e, env):
        kind = self.k(e)
        if kind == 'EConst':
            c = e[2]
            if c[0] in ('CInt', 'CFloat'):
                return c[1]
            if c[0] == 'CString':
                return c[1]
            raise Unsupported('const')
        if kind == 'EParent':
            return self.expr(e[2], env)
        if kind == 'ECast' or kind == 'ECheckType':
            return self.expr(e[2], env)
        if kind == 'EIdent':
            n = e[2]
            b = env.get(n)
            if b is not None:
                if b[0] == 'E':
                    return b[1]
                if b[0] == 'T':
                    return ['g', b[1], []]
                raise Unsupported('runtime variable ' + n)
            if n in self.consts:
                return self.consts[n]
            if n in self.vars:
                return ['v', self.var_key(n)]
            if n == 'true':
                return True
            if n == 'false':
                return False
            if n == 'null':
                return None
            if n in ('curStep',):
                return ['k', 'step']
            if n == 'curBeat':
                return ['k', 'beat']
            if n == 'defaultCamZoom':
                return ['k', 'defzoom']
            if n == 'downscroll':
                return ['k', 'down']
            if n == 'camZooming':
                return ['k', 'camzooming']
            if n == 'health':
                return ['k', 'health']
            raise Unsupported('ident ' + n)
        if kind == 'EField':
            base, fld = e[2], e[3]
            if self.k(base) == 'EIdent':
                bn = base[2]
                if bn == 'FlxColor' and fld in FLX_COLORS:
                    return s32(FLX_COLORS[fld])
                if bn == 'Conductor' and fld in ('crochet', 'stepCrochet'):
                    return ['k', fld]
                if bn == 'Conductor' and fld in ('songPosition',):
                    return ['k', 'pos']
                if bn == 'Conductor' and fld == 'bpm':
                    return ['k', 'bpm']
                if bn == 'FlxG' and fld == 'width':
                    return 1280
                if bn == 'FlxG' and fld == 'height':
                    return 720
                if bn == 'Math' and fld == 'PI':
                    return 3.141592653589793
                if bn == 'FlxEase':
                    return 'ease:' + fld
                if bn == 'BlendMode' and fld in BLENDS:
                    return BLENDS[fld]
                if bn in ('Options', 'FlxG') and fld == 'downscroll':
                    return ['k', 'down']
                if bn in ('FlxTweenType', 'FlxTween') and fld in ('ONESHOT', 'PINGPONG', 'LOOPING', 'PERSIST', 'BACKWARD'):
                    return 'type:' + fld
                if bn == 'FlxAxes' and fld in ('X', 'Y', 'XY'):
                    return 'axes:' + fld
            if self.k(base) == 'EIdent' and base[2] == 'camHUD' and fld == 'downscroll':
                return ['k', 'down']
            # the mod's options, with their default values (mechanics on, privacy on)
            if self.k(base) == 'EField' and self.k(base[2]) == 'EField' and self.k(base[2][2]) == 'EIdent' \
                    and base[2][2][2] == 'FlxG' and base[2][3] == 'save' and base[3] == 'data':
                if fld in SAVE_DEFAULTS:
                    return SAVE_DEFAULTS[fld]
                raise Unsupported('save data ' + fld)
            if self.k(base) == 'EField' and self.k(base[2]) == 'EIdent' and base[2][2] == 'FlxG' and \
                    base[3] == 'save' and False:
                pass
            t, path = self.split_path(e, env)
            return ['g', t, path]
        if kind == 'EBinop':
            op = e[2]
            if op in ('+', '-', '*', '/', '%', '==', '!=', '<', '>', '<=', '>=', '&&', '||', '&', '|', '<<', '>>'):
                a = self.expr(e[3], env)
                b = self.expr(e[4], env)
                return self.fold(['o', op, a, b])
            raise Unsupported('binop ' + op)
        if kind == 'EUnop':
            op = e[2]
            if op in ('-', '!') and e[3]:
                a = self.expr(e[4], env)
                if op == '-' and isinstance(a, (int, float)) and not isinstance(a, bool):
                    return -a
                return ['u', op, a]
            raise Unsupported('unop ' + op)
        if kind == 'ETernary':
            return ['t', self.expr(e[2], env), self.expr(e[3], env), self.expr(e[4], env)]
        if kind == 'EArrayDecl':
            out = []
            for x in e[2]:
                t = self.try_target(x, env)
                out.append(['T', t] if t is not None else self.expr(x, env))
            return ['l', out]
        if kind == 'ECall':
            return self.call_expr(e, env)
        raise Unsupported('expr ' + str(kind))

    def var_key(self, n):
        return '%d:%s' % (self.scope_idx, n)

    def fold(self, x):
        op, a, b = x[1], x[2], x[3]
        num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
        if num(a) and num(b):
            try:
                if op == '+': return a + b
                if op == '-': return a - b
                if op == '*': return a * b
                if op == '/': return a / b
            except ZeroDivisionError:
                pass
        if op == '+' and isinstance(a, str) and isinstance(b, str):
            return a + b
        return x

    def call_expr(self, e, env):
        fn, args = e[2], e[3]
        if self.k(fn) == 'EField' and self.k(fn[2]) == 'EIdent':
            cls, m = fn[2][2], fn[3]
            if cls == 'Math' and m in ('sin', 'cos', 'abs', 'floor', 'round', 'ceil', 'sqrt', 'min', 'max', 'pow', 'random'):
                return ['f', m, [self.expr(a, env) for a in args]]
            if cls == 'FlxMath' and m == 'lerp':
                return ['f', 'lerp', [self.expr(a, env) for a in args]]
            if cls == 'Std' and m in ('parseFloat', 'parseInt') and len(args) == 1:
                v = self.expr(args[0], env)
                if isinstance(v, str):
                    try:
                        return float(v) if m == 'parseFloat' else int(float(v))
                    except ValueError:
                        return None
                return ['f', 'num', [v]]
            if cls == 'Std' and m == 'string' and len(args) == 1:
                return ['o', '+', '', self.expr(args[0], env)]
            if cls == 'Std' and m == 'int':
                return ['f', 'floor', [self.expr(args[0], env)]]
            if cls == 'FlxColor' and m in ('fromRGB', 'fromRGBFloat') and len(args) >= 3:
                vals = [self.expr(a, env) for a in args]
                if all(isinstance(v, (int, float)) for v in vals):
                    if m == 'fromRGBFloat':
                        vals = [v * 255 for v in vals]
                    r, g, b = [max(0, min(255, int(v))) for v in vals[:3]]
                    al = int(vals[3]) if len(vals) > 3 and m == 'fromRGB' else 255
                    return s32((al << 24) | (r << 16) | (g << 8) | b)
            if cls == 'FlxColor' and m == 'fromString' and len(args) == 1:
                v = self.expr(args[0], env)
                if isinstance(v, str):
                    c = parse_color_string(v)
                    if c is not None:
                        return c
            if cls == 'Paths' and m == 'image' and len(args) >= 1:
                v = self.expr(args[0], env)
                if isinstance(v, str):
                    return 'img:' + v
            if cls == 'Paths' and m == 'sound' and len(args) >= 1:
                v = self.expr(args[0], env)
                if isinstance(v, str):
                    return 'snd:' + v
        if self.k(fn) == 'EField' and self.k(fn[2]) == 'EField' and self.k(fn[2][2]) == 'EIdent' \
                and fn[2][2][2] == 'FlxG' and fn[2][3] == 'random':
            m = fn[3]
            if m in ('float', 'int') and len(args) >= 2:
                return ['f', 'r' + m, [self.expr(args[0], env), self.expr(args[1], env)]]
            if m == 'bool':
                return ['f', 'rbool', [self.expr(args[0], env) if args else 50]]
        raise Unsupported('call expr')

    # -------------------------------------------------------------- statements
    def block(self, e, env, out, depth=0):
        """Compile statement e into ops appended to out."""
        kind = self.k(e)
        if kind is None:
            return
        if kind == 'EBlock':
            local = Env(env)
            for s in e[2]:
                self.block(s, local, out, depth)
            return
        if kind == 'EParent':
            return self.block(e[2], env, out, depth)
        self.depth = depth
        try:
            if kind in ('EVar', 'EFinal'):
                name, init = e[2], e[4] if len(e) > 4 else None
                if init is None:
                    return
                if name in self.sprites or name in self.cams:
                    if self.new_class(init) is None:
                        raise Unsupported('object var')
                    return self.guarded_new(name, init, env, out, e)
                t = self.try_target(init, env)
                if t is not None:
                    env.binds[name] = ('T', t)
                    return
                if self.is_action_call(init):
                    env.binds[name] = ('X', None)
                    return self.call(init, env, out, depth)
                try:
                    env.binds[name] = ('E', self.expr(init, env))
                except Unsupported:
                    env.binds[name] = ('X', None)
                    raise
                return
            if kind == 'EBinop' and e[2] in ('=', '+=', '-=', '*=', '/='):
                if 'winTitle' in json.dumps(e[3]) or 'window' in json.dumps(e[3]):
                    return   # window title: not part of the port
                return self.assign(e, env, out)
            if kind == 'EUnop' and e[2] in ('++', '--'):
                x = e[4]
                if self.k(x) == 'EIdent' and x[2] in self.vars and env.get(x[2]) is None:
                    key = self.var_key(x[2])
                    out.append(['var', key, ['o', '+' if e[2] == '++' else '-', ['v', key], 1]])
                    return
                raise Unsupported('counter')
            if kind == 'ECall':
                return self.call(e, env, out, depth)
            if kind == 'EIf':
                return self.stmt_if(e, env, out, depth)
            if kind == 'ESwitch':
                return self.stmt_switch(e, env, out, depth)
            if kind == 'EFor':
                return self.stmt_for(e, env, out, depth)
            if kind == 'EReturn':
                raise Unsupported('return')
            raise Unsupported(kind)
        except Unsupported as ex:
            self.skip(e, str(ex))

    def stmt_if(self, e, env, out, depth):
        cond = e[2]
        if self.mode == 'step':
            sts, extra = self.steps_of_cond(cond, env)
            if sts:
                if extra is False:
                    return
                if extra is not None and extra is not True:
                    self.guards.append(extra)
                for st in sts:
                    self.add_step(st, e[3], env, depth)
                if extra is not None and extra is not True:
                    self.guards.pop()
                if len(e) > 4 and e[4] is not None:
                    raise Unsupported('else of step condition')
                return
        c = self.null_check(cond, env)
        if c is None:
            try:
                c = self.expr(cond, env)
            except Unsupported:
                raise Unsupported('condition')
        if self.mode == 'step' and not isinstance(c, bool):
            # a condition around step code: `if (mix == "es") { if (curStep == 288) ... }`
            self.guards.append(c)
            self.block(e[3], env, out, depth)
            self.guards.pop()
            if len(e) > 4 and e[4] is not None:
                self.guards.append(['u', '!', c])
                self.block(e[4], env, out, depth)
                self.guards.pop()
            return
        if c is True:
            return self.block(e[3], env, out, depth)
        if c is False:
            if len(e) > 4 and e[4] is not None:
                return self.block(e[4], env, out, depth)
            return
        a, b = [], []
        self.block(e[3], env, a, depth)
        if len(e) > 4 and e[4] is not None:
            self.block(e[4], env, b, depth)
        if a or b:
            out.append(['if', c, a, b])

    def null_check(self, cond, env):
        """obj != null / obj == null on a resolvable object -> constant."""
        if self.k(cond) == 'EParent':
            cond = cond[2]
        if self.k(cond) == 'EBinop' and cond[2] in ('!=', '==') and self.k(cond[4]) == 'EIdent' \
                and cond[4][2] == 'null':
            if self.try_target(cond[3], env) is not None:
                return cond[2] == '!='
        return None

    def steps_of_cond(self, cond, env):
        """-> ([steps], extra condition or None) for `curStep == N`, `[a, b].contains(curStep)`,
        `curStep == N && other`."""
        if self.k(cond) == 'EParent':
            cond = cond[2]
        st = self.step_of_cond(cond, env)
        if st is not None:
            return [st], None
        if self.k(cond) == 'ECall' and self.k(cond[2]) == 'EField' and cond[2][3] == 'contains' \
                and self.k(cond[2][2]) == 'EArrayDecl' and len(cond[3]) == 1 \
                and self.k(cond[3][0]) == 'EIdent' and cond[3][0][2] in ('curStep', 'curBeat'):
            mul = 4 if cond[3][0][2] == 'curBeat' else 1
            vals = [self.const_int(x, env) for x in cond[2][2][2]]
            if vals and all(v is not None for v in vals):
                return [v * mul for v in vals], None
        if self.k(cond) == 'EBinop' and cond[2] == '&&':
            for a, b in ((cond[3], cond[4]), (cond[4], cond[3])):
                sts, extra = self.steps_of_cond(a, env)
                if sts:
                    other = self.expr(b, env)
                    if extra is not None:
                        other = ['o', '&&', extra, other]
                    return sts, other
        return None, None

    def step_of_cond(self, cond, env):
        """curStep == N / curBeat == N -> step number."""
        if self.k(cond) == 'EParent':
            cond = cond[2]
        if self.k(cond) == 'EBinop' and cond[2] == '==':
            for a, b in ((cond[3], cond[4]), (cond[4], cond[3])):
                if self.k(a) == 'EIdent' and a[2] in ('curStep', 'curBeat'):
                    v = self.const_int(b, env)
                    if v is not None:
                        return v * (4 if a[2] == 'curBeat' else 1)
        return None

    def add_step(self, st, body, env, depth):
        ops = []
        prev = self.mode
        self.mode = 'init'   # nested code runs once at that step
        self.block(body, env, ops, depth)
        self.mode = prev
        for g in reversed(self.guards):
            ops = [['if', g, ops, []]] if ops else ops
        if ops:
            self.steps.setdefault(st, []).extend(ops)

    def stmt_switch(self, e, env, out, depth):
        subj = e[2]
        if self.k(subj) == 'EParent':
            subj = subj[2]
        if self.k(subj) == 'EIdent' and subj[2] in ('curStep', 'curBeat') and self.mode == 'step':
            mul = 4 if subj[2] == 'curBeat' else 1
            for c in e[3]:
                for v in c['values']:
                    n = self.const_int(v, env)
                    if n is None:
                        self.skip(v, 'non-constant case')
                        continue
                    self.add_step(n * mul, c['expr'], env, depth)
            if len(e) > 4 and e[4] is not None:
                self.skip(e[4], 'switch default')
            return
        val = self.expr(subj, env)
        if isinstance(val, (int, float, str)) and not isinstance(val, list):
            for c in e[3]:
                for v in c['values']:
                    if self.expr(v, env) == val:
                        return self.block(c['expr'], env, out, depth)
            if len(e) > 4 and e[4] is not None:
                return self.block(e[4], env, out, depth)
            return
        raise Unsupported('switch')

    def stmt_for(self, e, env, out, depth):
        var, it, body = e[2], e[3], e[4]
        items = None
        if self.k(it) == 'EBinop' and it[2] == '...':
            a = self.const_int(it[3], env)
            b = self.const_int(it[4], env)
            if a is not None and b is not None and 0 <= b - a <= MAX_UNROLL:
                items = [('E', i) for i in range(a, b)]
        elif self.k(it) == 'EArrayDecl':
            items = []
            for x in it[2]:
                t = self.try_target(x, env)
                items.append(('T', t) if t is not None else ('E', self.expr(x, env)))
        else:
            itx = self.strip_game(it)
            if self.k(itx) == 'EField' and itx[3] == 'members':
                si = self.strumline_index(itx[2], env)
                if si is not None:
                    items = [('T', ['st', si, j]) for j in range(4)]
                elif self.k(self.strip_game(itx[2])) == 'EIdent' and self.strip_game(itx[2])[2] == 'strumLines':
                    items = [('SL', i) for i in range(self.ctx['nsl'])]
            elif self.k(itx) == 'EIdent' and itx[2] == 'strumLines':
                items = [('SL', i) for i in range(self.ctx['nsl'])]
            elif self.k(itx) == 'EIdent' and itx[2] in ('playerStrums', 'cpuStrums'):
                si = self.strumline_index(itx, env)
                if si is not None:
                    items = [('T', ['st', si, j]) for j in range(4)]
            elif self.k(itx) == 'EField' and itx[3] == 'notes':
                si = self.strumline_index(itx[2], env)
                if si is not None:
                    items = [('T', ['n', si])]
            elif self.k(itx) == 'EField' and itx[3] == 'characters':
                si = self.strumline_index(itx[2], env)
                if si is not None:
                    items = [('T', ['sa', si, j]) for j in range(self.ctx['nchars'][si])]
        if items is None:
            raise Unsupported('loop')
        for item in items:
            self.block(body, Env(env, {var: item}), out, depth)

    def guarded_new(self, name, init, env, out, e):
        """Creates a script object; if that fails, everything using it is skipped too."""
        tmp = []
        try:
            self.assign_new(name, init, env, tmp, e)
        except Unsupported:
            self.broken.add(name)
            raise
        self.broken.discard(name)
        out.extend(tmp)

    def assign_new(self, name, init, env, out, e):
        """name = new FlxSprite(...).chain() / new FlxCamera()"""
        chain = []
        cur = init
        while self.k(cur) == 'ECall' and self.k(cur[2]) == 'EField':
            chain.append((cur[2][3], cur[3]))
            cur = cur[2][2]
        if self.k(cur) != 'ENew':
            raise Unsupported('new')
        cls, args = cur[2], cur[3]
        if name in self.cams:
            out.append(['newcam', self.cams[name]])
            return
        sid = self.sprites[name]
        a = [self.expr(x, env) for x in args[:2]] + [0, 0]
        out.append(['new', sid, a[0], a[1]])
        if len(args) >= 3:
            g = self.expr(args[2], env)
            if isinstance(g, str) and g.startswith('img:'):
                self.load_image(sid, g[4:], out, e)
        tgt = ['s', sid]
        for m, margs in reversed(chain):
            self.method(tgt, m, margs, env, out, e)

    def load_image(self, sid, key, out, e, atlas=False):
        res = self.ctx['image'](key, atlas)
        if res is None:
            raise Unsupported('missing image ' + key)
        out.append(['atlas' if atlas else 'img', sid, res[0], res[1]])

    def assign(self, e, env, out):
        op, lhs, rhs = e[2], e[3], e[4]
        if op == '=' and self.k(rhs) == 'EBinop' and rhs[2] == '=':
            # a = b = value
            self.assign(rhs, env, out)
            rhs = rhs[4]
            while self.k(rhs) == 'EBinop' and rhs[2] == '=':
                rhs = rhs[4]
        lhs = self.strip_game(lhs)
        if self.k(lhs) == 'EIdent':
            n = lhs[2]
            if n in self.sprites or n in self.cams:
                if op == '=':
                    if self.new_class(rhs):
                        return self.guarded_new(n, rhs, env, out, e)
                    raise Unsupported('reassign sprite var')
            if n == 'defaultCamZoom':
                v = self.expr(rhs, env)
                if op != '=':
                    v = ['o', op[0], ['k', 'defzoom'], v]
                out.append(['defzoom', v])
                return
            if n == 'camZooming':
                out.append(['camzooming', self.expr(rhs, env)])
                return
            b = env.get(n)
            if b is not None and op == '=' and b[0] != 'T':
                if self.is_action_call(rhs):
                    env.binds[n] = ('X', None)
                    return self.call(rhs, env, out, self.depth)
                try:
                    env.binds[n] = ('E', self.expr(rhs, env))
                except Unsupported:
                    env.binds[n] = ('X', None)
                return
            if b is None and n in self.vars:
                if self.is_action_call(rhs):
                    # keep the tween/timer so the script can cancel it later
                    tmp = []
                    self.call(rhs, env, tmp, self.depth)
                    if tmp and tmp[-1][0] in ('tween', 'timer'):
                        tmp[-1] = tmp[-1] + [None] * (9 - len(tmp[-1])) if tmp[-1][0] == 'tween' else tmp[-1] + [None]
                        tmp[-1][-1] = self.var_key(n)
                    out.extend(tmp)
                    return
                key = self.var_key(n)
                v = self.expr(rhs, env)
                if op != '=':
                    v = ['o', op[0], ['v', key], v]
                out.append(['var', key, v])
                return
            raise Unsupported('script variable ' + n)
        t, path = self.split_path(lhs, env)
        if not path:
            raise Unsupported('object assign')
        if path == ['frames'] and t[0] == 's':
            g = self.call_frames(rhs, env)
            self.load_image(t[1], g, out, e, atlas=True)
            return
        if path in (['cameras'], ['camera']):
            v = self.expr(rhs, env)
            cams = v[1] if isinstance(v, list) and v and v[0] == 'l' else [v]
            if len(cams) >= 1 and isinstance(cams[0], list) and cams[0][0] == 'T' and cams[0][1][0] == 'c':
                out.append(['cam', t, cams[0][1][1]])
                self.touch(t)
                return
            if isinstance(v, list) and v[0] == 'g' and v[1][0] == 'c' and not v[2]:
                out.append(['cam', t, v[1][1]])
                return
            raise Unsupported('cameras')
        if t[0] == 'c' and path == ['target']:
            out.append(['camlock', self.k(rhs) == 'EIdent' and rhs[2] == 'null'])
            return
        if t[0] == 'c' and path == ['followLerp']:
            raise Unsupported('followLerp')
        allowed = CAM_PROPS if t[0] == 'c' else SET_PROPS
        if tuple(path) not in allowed:
            raise Unsupported('property ' + '.'.join(path))
        v = self.expr(rhs, env)
        if op != '=':
            v = ['o', op[0], ['g', t, path], v]
        self.touch(t)
        out.append(['set', t, path, v])

    def is_action_call(self, e):
        """x = FlxTween.tween(...) / new FlxTimer().start(...): the call matters, not the value."""
        if self.k(e) != 'ECall' or self.k(e[2]) != 'EField':
            return False
        base = e[2][2]
        if self.k(base) == 'EIdent' and base[2] == 'FlxTween':
            return True
        if self.k(base) == 'ENew' and base[2] == 'FlxTimer':
            return True
        if self.k(base) == 'EIdent' and base[2] == 'FlxTimer' and e[2][3] == 'wait':
            return True
        return False

    def call_frames(self, rhs, env):
        if self.k(rhs) == 'ECall' and self.k(rhs[2]) == 'EField' and self.k(rhs[2][2]) == 'EIdent' \
                and rhs[2][2][2] == 'Paths' and rhs[2][3] in ('getSparrowAtlas', 'getFrames') and rhs[3]:
            v = self.expr(rhs[3][0], env)
            if isinstance(v, str):
                return v
        raise Unsupported('frames')

    def tween_opts(self, e, env, depth):
        o = {'ease': None, 'delay': 0, 'type': None, 'done': []}
        if e is None or (self.k(e) == 'EIdent' and e[2] == 'null'):
            return o
        if self.k(e) != 'EObject':
            raise Unsupported('tween options')
        for fl in e[2]:
            n, v = fl['name'], fl['e']
            if n == 'ease':
                ev = self.expr(v, env)
                if not (isinstance(ev, str) and ev.startswith('ease:')):
                    raise Unsupported('ease')
                o['ease'] = ev[5:]
            elif n == 'startDelay':
                o['delay'] = self.expr(v, env)
            elif n == 'type':
                tv = self.expr(v, env)
                if isinstance(tv, str) and tv.startswith('type:'):
                    o['type'] = tv[5:]
                else:
                    raise Unsupported('tween type')
            elif n == 'onComplete':
                if self.k(v) == 'EFunction':
                    ops = []
                    self.block(v[3], Env(env), ops, depth + 1)
                    o['done'] = ops
                elif self.k(v) == 'EIdent' and v[2] == 'null':
                    pass
                else:
                    raise Unsupported('onComplete')
            elif n in ('onUpdate', 'onStart'):
                # per-frame callbacks are not ported; the tween itself and onComplete are
                self.skipped.append('%s:%s tween %s callback dropped' % (self.file, v[1] if isinstance(v, list) else '?', n))
        return o

    def call(self, e, env, out, depth):
        fn, args = e[2], e[3]
        fn = self.strip_game(fn)
        if self.k(fn) == 'EIdent':
            n = fn[2]
            if n in SILENT_CALLS:
                return
            if n in ('add', 'insert'):
                obj = args[-1]
                t = self.target(obj, env)
                if t[0] != 's':
                    return   # re-adding stage objects / characters: order only
                where = None
                if n == 'insert' and len(args) == 2:
                    where = self.insert_pos(args[0], env)
                out.append(['add', t[1], where])
                return
            if n == 'remove':
                t = self.target(args[0], env)
                self.touch(t)
                out.append(['set', t, ['visible'], False])
                return
            if n in self.funcs and n in self.inline_stack:
                raise Unsupported('recursive call ' + n)
            if n in self.funcs and depth < MAX_INLINE_DEPTH:
                fargs, body = self.funcs[n]
                binds = {}
                for i, fa in enumerate(fargs):
                    nm = fa['name']
                    if i < len(args):
                        t = self.try_target(args[i], env)
                        if t is not None:
                            binds[nm] = ('T', t)
                        else:
                            try:
                                binds[nm] = ('E', self.expr(args[i], env))
                            except Unsupported:
                                binds[nm] = ('X', None)
                    elif fa.get('value') is not None:
                        try:
                            binds[nm] = ('E', self.expr(fa['value'], env))
                        except Unsupported:
                            binds[nm] = ('X', None)
                    else:
                        binds[nm] = ('E', None)
                prev = self.mode
                self.mode = 'init'
                self.inline_stack.append(n)
                try:
                    self.block(body, Env(self.scopes[self.file]['top'], binds), out, depth + 1)
                finally:
                    self.inline_stack.pop()
                self.mode = prev
                return
            raise Unsupported('call ' + n)
        if self.k(fn) != 'EField':
            raise Unsupported('call')
        m = fn[3]
        base = fn[2]
        # static helpers
        if self.k(base) == 'EIdent' and base[2] == 'FlxTween':
            return self.tween(m, args, env, out, depth)
        if self.k(base) == 'EField' and self.k(base[2]) == 'EIdent' and base[2][2] == 'FlxG' \
                and base[3] == 'sound' and m == 'play':
            s = self.expr(args[0], env)
            if not (isinstance(s, str) and s.startswith('snd:')):
                raise Unsupported('sound')
            rk = self.ctx['sound'](s[4:])
            if rk is None:
                raise Unsupported('missing sound ' + s[4:])
            vol = self.expr(args[1], env) if len(args) > 1 else 1
            out.append(['snd', rk, vol])
            return
        if self.k(base) == 'EField' and self.k(base[2]) == 'EIdent' and base[2][2] == 'FlxG' \
                and base[3] == 'cameras' and m == 'remove' and args:
            c = self.try_target(args[0], env)
            if c is not None and c[0] == 'c' and c[1] in ('game', 'hud'):
                return
            raise Unsupported('camera remove')
        if self.k(base) == 'EField' and self.k(base[2]) == 'EIdent' and base[2][2] == 'FlxG' \
                and base[3] == 'cameras' and m in ('add', 'insert'):
            a0 = args[0]
            if self.k(a0) == 'EBinop' and a0[2] == '=':
                self.block(a0, env, out, depth)
                a0 = a0[3]
            c = self.target(a0, env)
            if c[0] != 'c':
                raise Unsupported('camera add')
            if c[1] in ('game', 'hud'):
                # remove(camHUD) + add(custom) + add(camHUD): the custom cameras end up below the HUD
                if c[1] == 'hud':
                    for lst in (out, self.ops_init):
                        for op in lst:
                            if op[0] == 'addcam' and op[2] == 'top':
                                op[2] = 'belowhud'
                return
            pos = 'top'
            if m == 'insert' and len(args) >= 2:
                idx = args[1]
                # FlxG.cameras.list.indexOf(camHUD) -> below the HUD
                if 'camHUD' in json.dumps(idx):
                    pos = 'belowhud'
                elif self.const_int(idx, env) is not None and self.const_int(idx, env) <= 1:
                    pos = 'bottom'
            out.append(['addcam', c[1], pos])
            return
        if self.k(base) == 'EIdent' and base[2] == 'FlxTimer' and m == 'wait' and len(args) >= 2:
            ops = []
            if self.k(args[1]) == 'EFunction':
                self.block(args[1][3], Env(env), ops, depth + 1)
            if ops:
                out.append(['timer', self.expr(args[0], env), ops])
            return
        if self.k(base) == 'ENew' and base[2] == 'FlxTimer' and m == 'start':
            d = self.expr(args[0], env) if args else 1
            ops = []
            if len(args) >= 2 and self.k(args[1]) == 'EFunction':
                self.block(args[1][3], Env(env), ops, depth + 1)
            loops = self.expr(args[2], env) if len(args) >= 3 else 1
            if loops != 1:
                raise Unsupported('looping timer')
            if ops:
                out.append(['timer', d, ops])
            return
        # x.cancel() on a stored tween/timer
        if self.k(base) == 'EIdent' and base[2] in self.vars and env.get(base[2]) is None and m == 'cancel':
            out.append(['vcancel', self.var_key(base[2])])
            return
        # object methods
        t, path = self.split_path(base, env)
        return self.method(t, '.'.join(path + [m]), args, env, out, e)

    def insert_pos(self, e, env):
        s = json.dumps(e)
        mm = re.search(r'"indexOf"\], \[(.*)\]\]$', s)
        if self.k(e) == 'ECall' and self.k(e[2]) == 'EField' and e[2][3] == 'indexOf' and len(e[3]) == 1:
            t = self.try_target(e[3][0], env)
            if t is not None:
                return ['before', t]
        if self.k(e) == 'EBinop' and e[2] == '+' and self.k(e[3]) == 'ECall' and self.k(e[3][2]) == 'EField' \
                and e[3][2][3] == 'indexOf':
            t = self.try_target(e[3][3][0], env)
            if t is not None:
                return ['after', t]
        v = self.const_int(e, env)
        if v is not None:
            return ['index', v]
        return None

    def method(self, t, m, args, env, out, e):
        A = lambda i, d=None: self.expr(args[i], env) if i < len(args) else d
        if m in ('playAnim', 'animation.play'):
            name = A(0)
            force = A(1, False)
            self.touch(t)
            out.append(['anim', t, name, force])
            return
        if m in ('scale.set', 'scrollFactor.set', 'setPosition', 'offset.set', 'origin.set'):
            pfx = {'scale.set': 'scale', 'scrollFactor.set': 'scrollFactor', 'offset.set': 'offset',
                   'origin.set': 'origin', 'setPosition': None}[m]
            a = A(0, 0 if m == 'setPosition' else 1)
            b = A(1, a if m in ('scale.set', 'scrollFactor.set') else 0)
            self.touch(t)
            if pfx:
                out.append(['set', t, [pfx, 'x'], a])
                out.append(['set', t, [pfx, 'y'], b])
            else:
                out.append(['set', t, ['x'], a])
                out.append(['set', t, ['y'], b])
            return
        if m == 'updateHitbox':
            out.append(['hitbox', t])
            return
        if m == 'setGraphicSize':
            out.append(['gsize', t, A(0, 0), A(1, 0)])
            return
        if m == 'screenCenter':
            ax = A(0, 'axes:XY')
            out.append(['center', t, ax[5:] if isinstance(ax, str) and ax.startswith('axes:') else 'XY'])
            return
        if m in ('kill', 'destroy'):
            self.touch(t)
            out.append(['set', t, ['visible'], False])
            return
        if m == 'revive':
            self.touch(t)
            out.append(['set', t, ['visible'], True])
            return
        if m == 'loadGraphic' and t[0] == 's':
            g = A(0)
            if isinstance(g, str) and g.startswith('img:'):
                self.load_image(t[1], g[4:], out, e)
                return
            raise Unsupported('loadGraphic')
        if m == 'makeGraphic' and t[0] == 's':
            out.append(['solid', t[1], A(0, 1), A(1, 1), A(2, s32(0xFFFFFFFF))])
            return
        if m == 'makeSolid' and t[0] == 's':
            out.append(['solid', t[1], A(0, 1), A(1, 1), A(2, s32(0xFFFFFFFF))])
            return
        if m in ('animation.addByPrefix', 'animation.addByIndices') and t[0] == 's':
            if m.endswith('Prefix'):
                out.append(['addanim', t[1], A(0), A(1), A(2, 24), A(3, True), None])
            else:
                ind = A(2)
                if not (isinstance(ind, list) and ind[0] == 'l'):
                    raise Unsupported('indices')
                out.append(['addanim', t[1], A(0), A(1), A(4, 24), A(5, True), ind[1]])
            return
        if m == 'addAnim' and t[0] == 's':
            out.append(['addanim', t[1], A(0), A(1), A(2, 24), A(3, False), None])
            return
        if t[0] == 'c' and m in ('flash', 'fade', 'shake'):
            if m == 'flash':
                out.append(['flash', t[1], A(0, s32(0xFFFFFFFF)), A(1, 1), A(3, True)])
            elif m == 'fade':
                out.append(['fade', t[1], A(0, s32(0xFF000000)), A(1, 1), A(2, False), A(4, True)])
            else:
                out.append(['shake', t[1], A(0, 0.05), A(1, 0.5)])
            return
        if m in ('dance',):
            out.append(['dance', t])
            return
        if m == 'animation.stop' or m == 'animation.pause':
            out.append(['animstop', t])
            return
        if m in ('updateHitbox',):
            return
        raise Unsupported('method ' + m)

    def tween(self, m, args, env, out, depth):
        if m == 'tween':
            t = self.target(args[0], env)
            if self.k(args[1]) != 'EObject':
                raise Unsupported('tween values')
            vals = {}
            allowed = TWEEN_CAM_PROPS if t[0] == 'c' else TWEEN_PROPS
            for fl in args[1][2]:
                p = tuple(fl['name'].split('.'))
                if p not in allowed:
                    raise Unsupported('tween property ' + fl['name'])
                vals[fl['name']] = self.expr(fl['e'], env)
            d = self.expr(args[2], env) if len(args) > 2 else 1
            o = self.tween_opts(args[3] if len(args) > 3 else None, env, depth)
            self.touch(t)
            out.append(['tween', t, vals, d, o['ease'], o['delay'], o['type'], o['done']])
            return
        if m == 'color':
            t = self.target(args[0], env)
            o = self.tween_opts(args[4] if len(args) > 4 else None, env, depth)
            self.touch(t)
            out.append(['tcolor', t, self.expr(args[1], env), self.expr(args[2], env), self.expr(args[3], env),
                        o['ease'], o['delay'], o['done']])
            return
        if m == 'angle':
            t = self.target(args[0], env)
            o = self.tween_opts(args[4] if len(args) > 4 else None, env, depth)
            self.touch(t)
            frm = self.expr(args[1], env)
            out.append(['set', t, ['angle'], frm])
            out.append(['tween', t, {'angle': self.expr(args[2], env)}, self.expr(args[3], env),
                        o['ease'], o['delay'], o['type'], o['done']])
            return
        if m == 'num':
            # FlxTween.num(from, to, dur, opts, function(v) target.prop = v)
            if len(args) < 5 or self.k(args[4]) != 'EFunction':
                raise Unsupported('tween num')
            fargs, body = args[4][2], args[4][3]
            if self.k(body) == 'EBlock' and len(body[2]) == 1:
                body = body[2][0]
            if not fargs or self.k(body) != 'EBinop' or body[2] != '=':
                raise Unsupported('tween num body')
            if not (self.k(body[4]) == 'EIdent' and body[4][2] == fargs[0]['name']):
                raise Unsupported('tween num value')
            frm, to, d = self.expr(args[0], env), self.expr(args[1], env), self.expr(args[2], env)
            o = self.tween_opts(args[3], env, depth)
            lhs = self.strip_game(body[3])
            if self.k(lhs) == 'EIdent' and lhs[2] == 'defaultCamZoom':
                out.append(['tnum', 'defzoom', frm, to, d, o['ease'], o['delay'], o['done']])
                return
            t, path = self.split_path(lhs, env)
            allowed = TWEEN_CAM_PROPS if t[0] == 'c' else TWEEN_PROPS
            if tuple(path) not in allowed:
                raise Unsupported('tween num property')
            self.touch(t)
            out.append(['set', t, path, frm])
            out.append(['tween', t, {'.'.join(path): to}, d, o['ease'], o['delay'], o['type'], o['done']])
            return
        if m in ('cancelTweensOf',):
            t = self.target(args[0], env)
            out.append(['cancel', t])
            return
        raise Unsupported('FlxTween.' + m)

    # -------------------------------------------------------------- entry
    def enter(self, path):
        self.use_scope(path)
        self.funcs = self.funcs_by_file.get(path, {})
        self.consts = self.scopes[path].setdefault('consts', {})
        self.mode = 'init'

    def run_funcs(self, path, names, out):
        self.enter(path)
        top = self.scopes[path]['top']
        for name in names:
            if name in self.funcs and self.funcs[name][1] is not None:
                self.block(self.funcs[name][1], Env(top), out)

    def compile_all(self, asts):
        """Codename order: every script's create(), then every postCreate(), ..."""
        for path, ast in asts:
            self.enter(path)
            body = ast[2] if ast[0] == 'EBlock' else [ast]
            self.scopes[path]['body'] = body
            top = Env()
            self.scopes[path]['top'] = top
            for e in body:
                if e[0] in ('EVar', 'EFinal') and len(e) > 4 and e[4] is not None and e[2] not in self.assigned \
                        and e[2] not in self.sprites and e[2] not in self.cams and e[2] not in self.aliases:
                    try:
                        v = self.expr(e[4], top)
                    except Unsupported:
                        continue
                    if not isinstance(v, list):
                        self.consts[e[2]] = v
            for e in body:
                if e[0] in ('EVar', 'EFinal') and e[2] not in self.consts and e[2] not in self.sprites \
                        and e[2] not in self.cams and e[2] not in self.aliases:
                    self.vars.add(e[2])
            for e in body:
                if e[0] in ('EVar', 'EFinal') and e[2] in self.vars:
                    v = None
                    if len(e) > 4 and e[4] is not None:
                        try:
                            v = self.expr(e[4], top)
                        except Unsupported:
                            v = None
                    self.ops_init.append(['var', self.var_key(e[2]), v])
        for path, _ in asts:
            self.enter(path)
            for e in self.scopes[path]['body']:
                if e[0] in ('EVar', 'EFinal') and len(e) > 4 and e[4] is not None and \
                        (e[2] in self.sprites or e[2] in self.cams):
                    self.block(e, self.scopes[path]['top'], self.ops_init)
            self.run_funcs(path, ('create', 'onCreate'), self.ops_init)
        for path, _ in asts:
            self.run_funcs(path, ('postCreate', 'onPostCreate'), self.ops_init)
        for path, _ in asts:
            self.run_funcs(path, ('onSongStart',), self.ops_start)
        for path, _ in asts:
            self.enter(path)
            for name, mul in (('stepHit', 1), ('beatHit', 4)):
                if name not in self.funcs:
                    continue
                self.mode = 'step'
                fargs, fbody = self.funcs[name]
                env = Env(self.scopes[path]['top'])
                # stepHit(curStep) parameter
                fbody = self.rename_param(fbody, fargs[0]['name'] if fargs else None,
                                          'curStep' if mul == 1 else 'curBeat')
                ops = []
                self.block(fbody, env, ops)
                if ops:
                    # unconditional per-step work: not a timeline action
                    self.skipped.append('%s: %d unconditional statements in %s skipped' % (path, len(ops), name))
                self.mode = 'init'

    def compile_call_event(self, ms, fname, argstr, asts):
        """Codename "HScript Call" event: calls `fname` with the comma separated string arguments."""
        args = [] if argstr is None or argstr == '' else str(argstr).split(',')
        ops = []
        found = False
        for path, _ in asts:
            self.enter(path)
            if fname not in self.funcs:
                continue
            found = True
            fargs, body = self.funcs[fname]
            binds = {}
            for i, fa in enumerate(fargs):
                binds[fa['name']] = ('E', args[i] if i < len(args) else None)
            self.inline_stack.append(fname)
            try:
                self.block(body, Env(self.scopes[path]['top'], binds), ops, 1)
            finally:
                self.inline_stack.pop()
        if not found:
            self.skipped.append('HScript Call %s: no such function' % fname)
        if ops:
            self.timed.setdefault(ms, []).extend(ops)

    def rename_param(self, e, old, new):
        if old is None or old == new:
            return e
        if isinstance(e, list):
            if len(e) == 3 and e[0] == 'EIdent' and e[2] == old:
                return ['EIdent', e[1], new]
            return [self.rename_param(x, old, new) for x in e]
        if isinstance(e, dict):
            return {k: self.rename_param(v, old, new) for k, v in e.items()}
        return e

    def prune(self, ops, created, cams):
        """Drops ops on script objects that are never created (their creation was skipped)."""
        out = []
        for op in ops:
            refs = set(re.findall(r'\["s", "([^"]+)"\]', json.dumps(op)))
            crefs = set(re.findall(r'\["c", "([^"]+)"\]', json.dumps(op)))
            if op[0] in ('img', 'atlas', 'solid', 'addanim', 'add'):
                refs.add(op[1])
            if op[0] == 'addcam':
                crefs.add(op[1])
            if op[0] in ('flash', 'fade', 'shake'):
                crefs.add(op[1])
            if op[0] == 'cam':
                crefs.add(op[2])
            if refs - created or (crefs - {'game', 'hud'}) - cams:
                self.skipped.append('op %s dropped: object never created' % op[0])
                continue
            if op[0] == 'if':
                op = [op[0], op[1], self.prune(op[2], created, cams), self.prune(op[3], created, cams)]
            elif op[0] == 'timer':
                op = [op[0], op[1], self.prune(op[2], created, cams)]
            elif op[0] == 'tween':
                op = op[:7] + [self.prune(op[7], created, cams)]
            elif op[0] in ('tcolor', 'tnum'):
                op = op[:7] + [self.prune(op[7], created, cams)]
            out.append(op)
        return out

    def result(self):
        dump = json.dumps([self.ops_init, self.ops_start, list(self.steps.values()), list(self.timed.values())])
        created = set(re.findall(r'\["new", "([^"]+)"', dump))
        cams = set(re.findall(r'\["newcam", "([^"]+)"', dump))
        self.ops_init = self.prune(self.ops_init, created, cams)
        self.ops_start = self.prune(self.ops_start, created, cams)
        self.steps = {k: self.prune(v, created, cams) for k, v in self.steps.items()}
        self.steps = {k: v for k, v in self.steps.items() if v}
        self.timed = {k: self.prune(v, created, cams) for k, v in self.timed.items()}
        self.timed = {k: v for k, v in self.timed.items() if v}
        steps = sorted(self.steps.items())
        return {
            'init': self.ops_init,
            'start': self.ops_start,
            'steps': [[s, ops] for s, ops in steps],
            'timed': [[t, ops] for t, ops in sorted(self.timed.items())],
            'touched': self.touched,
        }


def parse_color_string(s):
    s = s.strip().lower()
    if s in NAMED_COLORS:
        return s32(NAMED_COLORS[s])
    h = s[1:] if s.startswith('#') else (s[2:] if s.startswith('0x') else s)
    if re.fullmatch(r'[0-9a-f]{6}', h):
        return s32(0xFF000000 | int(h, 16))
    if re.fullmatch(r'[0-9a-f]{8}', h):
        return s32(int(h, 16))
    return None
