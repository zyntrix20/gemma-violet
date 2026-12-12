"""Codename HScript (JSON AST from tools/astdump) -> Polymod scripted Module (.hxc).

Every Codename stage/song script becomes one class `BHS_<name> extends Module`
that runs the original code through a small Codename compatibility layer
(runtime/scripts/bh/BHCne.hxc, reached as `bh` from the generated code):

  * script variables -> class fields `v_<name>`, script functions -> `f_<name>`,
    locals and parameters -> `l_<name>` (never clashes with Module fields);
  * Codename globals (boyfriend, camHUD, health, strumLines, ...) -> BHCne;
  * Codename-only methods/fields (playAnim, cameraOffset, addShader, ...) ->
    `bh.cm(obj, name, args)` / `bh.cf(obj, name)` / `bh.cfs(obj, name, v)`;
  * CustomShader uniforms (shader.iTime = x) -> `bh.shs` / `bh.shg`;
  * every callback body is wrapped in try/catch: a runtime error is logged
    once and that callback is switched off (V-Slice would show a popup).

BHCne drives the callbacks in Codename order (bhInit for all scripts, then
create, postCreate, update/postUpdate, beatHit, stepHit, onNoteHit, ...).
"""
import re

FLX_COLORS = {
    'BLACK': 0xFF000000, 'WHITE': 0xFFFFFFFF, 'RED': 0xFFFF0000, 'GREEN': 0xFF008000,
    'LIME': 0xFF00FF00, 'BLUE': 0xFF0000FF, 'YELLOW': 0xFFFFFF00, 'ORANGE': 0xFFFFA500,
    'PURPLE': 0xFF800080, 'PINK': 0xFFFFC0CB, 'MAGENTA': 0xFFFF00FF, 'CYAN': 0xFF00FFFF,
    'GRAY': 0xFF808080, 'GREY': 0xFF808080, 'BROWN': 0xFF8B4513, 'TRANSPARENT': 0x00000000,
}
BLEND = {'ADD': 0, 'ALPHA': 1, 'DARKEN': 2, 'DIFFERENCE': 3, 'ERASE': 4, 'HARDLIGHT': 5, 'INVERT': 6,
         'LAYER': 7, 'LIGHTEN': 8, 'MULTIPLY': 9, 'NORMAL': 10, 'OVERLAY': 11, 'SCREEN': 12, 'SHADER': 13,
         'SUBTRACT': 14}
AXES = {'X': 0x01, 'Y': 0x10, 'XY': 0x11, 'NONE': 0}
TWEEN_TYPES = {'PERSIST': 1, 'LOOPING': 2, 'PINGPONG': 4, 'ONESHOT': 8, 'BACKWARD': 16}
TEXT_ALIGN = {'LEFT': 'left', 'CENTER': 'center', 'RIGHT': 'right', 'JUSTIFY': 'justify'}

# classes the generated code imports and uses as they are
IMPORTS = {
    'FlxTween': 'flixel.tweens.FlxTween',
    'FlxEase': 'flixel.tweens.FlxEase',
    'FlxSprite': 'flixel.FlxSprite',
    'FlxObject': 'flixel.FlxObject',
    'FlxCamera': 'flixel.FlxCamera',
    'FlxTimer': 'flixel.util.FlxTimer',
    'FlxMath': 'flixel.math.FlxMath',
    'FlxRect': 'flixel.math.FlxRect',
    'FlxText': 'flixel.text.FlxText',
    'FlxTextBorderStyle': 'flixel.text.FlxText.FlxTextBorderStyle',
    'FlxBar': 'flixel.ui.FlxBar',
    'FlxBarFillDirection': 'flixel.ui.FlxBar.FlxBarFillDirection',
    'FlxSpriteGroup': 'flixel.group.FlxSpriteGroup',
    'FlxTypedSpriteGroup': 'flixel.group.FlxSpriteGroup.FlxTypedSpriteGroup',
    'FlxTypedGroup': 'flixel.group.FlxGroup.FlxTypedGroup',
    'FlxGroup': 'flixel.group.FlxGroup',
    'FlxBackdrop': 'flixel.addons.display.FlxBackdrop',
    'FlxStringUtil': 'flixel.util.FlxStringUtil',
    'FlxGradient': 'flixel.util.FlxGradient',
    'FlxTypedEmitter': 'flixel.effects.particles.FlxEmitter.FlxTypedEmitter',
    'FlxEmitter': 'flixel.effects.particles.FlxEmitter',
    'FlxParticle': 'flixel.effects.particles.FlxParticle',
    'FlxTypeText': 'flixel.addons.text.FlxTypeText',
    'FlxTrail': 'flixel.addons.effects.FlxTrail',
    'FlxCameraFollowStyle': 'flixel.FlxCamera.FlxCameraFollowStyle',
    'ShaderFilter': 'openfl.filters.ShaderFilter',
    'Json': 'haxe.Json',
    'StringTools': 'StringTools',
}
BUILTIN = {'Math', 'Std', 'FlxG', 'Date', 'Reflect', 'Type', 'Array', 'String', 'Int', 'Float', 'Bool',
           'Dynamic', 'StringBuf', 'EReg', 'Lambda', 'Xml'}
# `new X(...)` handled by BHCne
NEW_HELPER = {'FunkinSprite', 'FunkinText', 'CustomShader', 'Character', 'FlxVideoSprite', 'FlxVideo',
              'HudCamera', 'FlxPoint', 'FlxSound', 'FunkinShader', 'FlxAnimate', 'HealthIcon', 'Alphabet',
              'FlxRuntimeShader', 'FlxShader', 'GraphicsShader'}
NEW_DIRECT = {'FlxSprite', 'FlxObject', 'FlxCamera', 'FlxTimer', 'FlxRect', 'FlxText', 'FlxBar', 'FlxSpriteGroup',
              'FlxTypedSpriteGroup', 'FlxTypedGroup', 'FlxGroup', 'FlxBackdrop', 'FlxTypedEmitter', 'FlxEmitter',
              'FlxParticle', 'FlxTypeText', 'FlxTrail', 'StringBuf', 'Date', 'EReg', 'ShaderFilter'}

# Codename globals that BHCne keeps as plain fields (hot, read every frame)
FAST_GLOBALS = {'boyfriend': 'bf', 'bf': 'bf', 'dad': 'dad', 'gf': 'gf', 'girlfriend': 'gf',
                'camGame': 'camGame', 'camHUD': 'camHUD', 'camFollow': 'camFollow',
                'strumLines': 'strumLines', 'playerStrums': 'playerStrums', 'cpuStrums': 'cpuStrums',
                'stage': 'stage', 'window': 'dummy', 'WindowUtils': 'dummy', 'scripts': 'scriptsObj',
                'Options': 'options', 'camera': 'camGame'}
# Codename global functions -> BHCne methods
GLOBAL_FUNCS = {'add', 'insert', 'remove', 'gameOver', 'importScript', 'trace', 'print', 'startVideo',
                'endSong', 'nextSong', 'playCutscene', 'startCutscene', 'disableScript', 'executeEvent'}
# Codename-only members routed through bh.cm / bh.cf / bh.cfs
CNE_METHODS = {'shuffle', 'getObject', 'playAnim', 'playSingAnim', 'getSingAnim', 'addAnim', 'hasAnim', 'preventAnim', 'addShader',
               'removeShader', 'setFilters', 'getSprite', 'setIcon', 'getIcon', 'getCameraPosition',
               'addOffset', 'switchOffset', 'beatHit', 'stepHit', 'measureHit', 'loadSong', 'resetText',
               'getAnimName', 'isAnimFinished', 'getNameList', 'fixChar', 'getAvatar', 'getText', 'getDisplay',
               'setup', 'updateBar', 'getByName_cne', 'hset', 'resize', 'load', 'getObject', 'getProperty',
               'setProperty', 'addByPrefix_cne', 'centerOffsets_cne', 'getStrumOrder', 'play_video'}
CNE_FIELDS = {'copyStrumAngle', 'curCharacter', 'cameraOffset', 'globalOffset', 'isPlayer', 'stunned', 'lastHit', 'holdTime',
              'danceOnBeat', 'iconColor', 'animateAtlas', 'debugMode', 'isGF', 'playerOffsets', 'animOffsets',
              'zoomFactor', 'zoomMultiplier', 'beatInterval', 'beatOffset', 'skipNegativeBeats', 'lastAnimContext', 'singAnims',
              'strumScale', 'vocals', 'characters', 'cpu', 'animSuffix', 'downscroll', 'strumID', 'iNumber',
              'iMirror', 'extra', 'sprites', 'stageXML', 'stageSprites', 'xml', 'gapFix', 'idleSuffix',
              'onNoteUpdate', 'onHit', 'onMiss', 'ghostTapping', 'notes', 'speedFactor', 'scrollSpeed',
              'noteType', 'strumTime', 'sustainLength', 'isSustainNote', 'noteData', 'mustPress',
              'strumLine', 'wasGoodHit', 'tooLate', 'avoid', 'latePressWindow', 'earlyPressWindow',
              'nextNote', 'prevNote', 'sustainParent', 'nextSustain', 'noteTypeID', 'splash', 'strum',
              'holdCover', 'canBeHit', 'maxHealth', 'controls', 'currentMode', 'nativeAnim', 'zoom'}
# event/anon objects keep these names; only real objects need the helper
SAFE_EVENT_ROOTS = set()
SHADER_NATIVE = {'data', 'glFragmentSource', 'glVertexSource', 'bitmap', 'glProgram', 'precisionHint',
                 'setFloat', 'setInt', 'setBool', 'setFloatArray', 'setIntArray', 'setBoolArray', 'setSampler2D',
                 'getFloat', 'getInt', 'getBool', 'getFloatArray', 'getSampler2D', 'set', 'get'}
CONDUCTOR = {'songPosition': 'songPosition', 'crochet': 'beatLengthMs', 'stepCrochet': 'stepLengthMs',
             'bpm': 'bpm', 'curBeat': 'currentBeat', 'curStep': 'currentStep', 'curMeasure': 'currentMeasure',
             'curBeatFloat': 'currentBeatTime', 'curStepFloat': 'currentStepTime',
             'curMeasureFloat': 'currentMeasureTime', 'stepsPerBeat': 'stepsPerBeat',
             'beatsPerMeasure': 'beatsPerMeasure', 'songOffset': 'instrumentalOffset'}
CALLBACKS = ['create', 'postCreate', 'update', 'postUpdate', 'beatHit', 'stepHit', 'measureHit',
             'onSongStart', 'onStartSong', 'onSongEnd', 'onCountdown', 'onPostCountdown', 'onStartCountdown',
             'onNoteHit', 'onPlayerHit', 'onDadHit', 'onPlayerMiss', 'onEvent', 'onCameraMove', 'onGameOver',
             'destroy', 'onFocus', 'onFocusLost', 'onPostNoteCreation', 'onNoteCreation', 'onStrumCreation',
             'onPostStrumCreation', 'onPostGenerateStrums', 'onGenerateStrums', 'onPause', 'onResume',
             'onSubstateOpen', 'onSubstateClose', 'onPostStart', 'onInputUpdate', 'onPostInputUpdate',
             'onRatingUpdate', 'onNoteMiss', 'onGhostTap']
NOT_MODULE = {'onScriptCreated'}


class TranspileError(Exception):
    pass


def hx_str(s):
    out = ['"']
    for ch in s:
        if ch == '\\':
            out.append('\\\\')
        elif ch == '"':
            out.append('\\"')
        elif ch == '\n':
            out.append('\\n')
        elif ch == '\r':
            out.append('\\r')
        elif ch == '\t':
            out.append('\\t')
        elif ch == '$':
            out.append('$')
        elif ord(ch) < 32:
            out.append('\\x%02x' % ord(ch))
        else:
            out.append(ch)
    out.append('"')
    return ''.join(out)


def class_name(rel):
    base = re.sub(r'\.hx$', '', rel)
    base = re.sub(r'[^A-Za-z0-9]+', '_', base).strip('_')
    return 'BHS_' + base


class Scope:
    def __init__(self, parent=None):
        self.parent = parent
        self.names = set()

    def has(self, n):
        s = self
        while s is not None:
            if n in s.names:
                return True
            s = s.parent
        return False


class Transpiler:
    def __init__(self, rel, ast, props=None, imports_src=''):
        self.rel = rel
        self.ast = ast
        self.cls = class_name(rel)
        self.mod_id = 'bhs-' + self.cls[4:].lower().replace('_', '-')
        self.props = props or {}
        self.vars = []          # script variable names, in order
        self.funcs = {}         # name -> (args, body)
        self.top_stmts = []
        self.shader_vars = set()
        self.used_imports = set()
        self.unknown = {}
        self.imports_src = imports_src
        self.imported = set(re.findall(r'^\s*import\s+[\w.]*?(\w+)\s*;', imports_src, re.M))
        self.tmp = 0
        self.literals = {}      # Paths kind -> set of literal keys (assets the converter must ship)
        self.char_news = set()  # (name, isPlayer) of `new Character(...)`
        self.imports = []       # importScript("...") targets
        self.char_names = set()  # locals/vars that hold characters (positions differ from V-Slice)

    # ------------------------------------------------------------------
    def warn(self, kind, name):
        self.unknown.setdefault(kind, set()).add(name)

    def node(self, e):
        return isinstance(e, list) and e and isinstance(e[0], str) and e[0].startswith('E') and len(e) > 1

    def scan_shaders(self, e, names):
        """Names (script vars and locals) that ever receive `new CustomShader(...)`."""
        if isinstance(e, list):
            if self.node(e):
                k = e[0]
                if k in ('EVar', 'EFinal') and len(e) > 4 and self.is_new_shader(e[4]):
                    names.add(e[2])
                # temporaries of `shader?.field = v` (and other locals copied from a shader var)
                if k in ('EVar', 'EFinal') and len(e) > 4 and e[4] and self.node(e[4]) and \
                        e[4][0] == 'EIdent' and e[4][2] in names:
                    names.add(e[2])
                if k == 'EBinop' and e[2] == '=' and e[3][0] == 'EIdent' and self.is_new_shader(e[4]):
                    names.add(e[3][2])
            for x in e:
                self.scan_shaders(x, names)
        elif isinstance(e, dict):
            for v in e.values():
                self.scan_shaders(v, names)

    def literal(self, e):
        while e and self.node(e) and e[0] == 'EParent':
            e = e[2]
        if e and self.node(e) and e[0] == 'EConst' and e[2][0] == 'CString':
            return e[2][1]
        return None

    def is_new_shader(self, e):
        while e and self.node(e) and e[0] in ('EParent', 'ECast', 'ECheckType'):
            e = e[2]
        return bool(e) and self.node(e) and e[0] == 'ENew' and e[2].split('.')[-1] in (
            'CustomShader', 'FunkinShader', 'FlxRuntimeShader')

    # ------------------------------------------------------------------
    def run(self):
        body = self.ast[2] if self.ast[0] == 'EBlock' else [self.ast]
        self.scan_shaders(self.ast, self.shader_vars)
        self.scan_shaders(self.ast, self.shader_vars)  # second pass: copies of shader vars
        for e in body:
            k = e[0]
            if k in ('EVar', 'EFinal'):
                if e[2] not in self.vars:
                    self.vars.append(e[2])
            elif k == 'EFunction' and e[4]:
                self.funcs[e[4]] = (e[2], e[3])
            elif k == 'EMeta':
                inner = e[4]
                if inner[0] == 'EFunction' and inner[4]:
                    self.funcs[inner[4]] = (inner[2], inner[3])
                elif inner[0] in ('EVar', 'EFinal'):
                    self.vars.append(inner[2])
        self.top_scope = Scope()
        lines = []
        init_body = []
        for e in body:
            if e[0] == 'EMeta':
                e = e[4]
            k = e[0]
            if k == 'EFunction' and e[4]:
                continue
            if k in ('EVar', 'EFinal'):
                if len(e) > 4 and e[4] is not None:
                    init_body.append('v_%s = %s;' % (e[2], self.expr(e[4], self.top_scope)))
                continue
            init_body.append(self.stmt(e, self.top_scope) + ';')
        fields = ['  public var v_%s:Dynamic = null;' % v for v in self.vars]
        methods = []
        for name, (args, fbody) in self.funcs.items():
            methods.append(self.function(name, args, fbody))
        # dispatch
        disp = []
        for name, (args, _) in self.funcs.items():
            params = ', '.join('a[%d]' % i for i in range(len(args)))
            disp.append('      case %s: return f_%s(%s);' % (hx_str(name), name, params))
        getters = ['      case %s: return v_%s;' % (hx_str(v), v) for v in self.vars]
        setters = ['      case %s: v_%s = v; return true;' % (hx_str(v), v) for v in self.vars]
        has_fn = ', '.join(hx_str(n) for n in self.funcs)
        has_var = ', '.join(hx_str(n) for n in self.vars)
        imports = sorted(set(IMPORTS[n] for n in self.used_imports if n in IMPORTS))
        out = []
        out.append('// Generated by tools/cne_transpile.py from the Codename script %s' % self.rel)
        out.append('import funkin.modding.module.Module;')
        out.append('import funkin.play.PlayState;')
        out.append('import funkin.Conductor;')
        for imp in imports:
            out.append('import %s;' % imp)
        out.append('')
        out.append('class %s extends Module' % self.cls)
        out.append('{')
        out.append('  var bh:Dynamic = null;')
        out.append('  public var bhFns:Array<String> = [%s];' % has_fn)
        out.append('  public var bhVars:Array<String> = [%s];' % has_var)
        out.extend(fields)
        out.append('')
        out.append('  public function new()')
        out.append('  {')
        out.append('    super(%s, 2000);' % hx_str(self.mod_id))
        out.append('    active = false;')
        out.append('  }')
        out.append('')
        out.append('  public function bhInit(core:Dynamic):Void')
        out.append('  {')
        out.append('    bh = core;')
        for v in self.vars:
            out.append('    v_%s = null;' % v)
        out.append('    try')
        out.append('    {')
        for ln in init_body:
            out.append('      ' + ln)
        out.append('    }')
        out.append('    catch (e:Dynamic)')
        out.append('    {')
        out.append('      bh.scriptError(%s, "init", e);' % hx_str(self.rel))
        out.append('    }')
        out.append('  }')
        out.append('')
        out.append('  public function bhCall(name:String, a:Array<Dynamic>):Dynamic')
        out.append('  {')
        out.append('    switch (name)')
        out.append('    {')
        out.extend(disp)
        out.append('    }')
        out.append('    return null;')
        out.append('  }')
        out.append('')
        out.append('  public function bhGet(name:String):Dynamic')
        out.append('  {')
        out.append('    switch (name)')
        out.append('    {')
        out.extend(getters)
        out.append('    }')
        out.append('    return null;')
        out.append('  }')
        out.append('')
        out.append('  public function bhSet(name:String, v:Dynamic):Bool')
        out.append('  {')
        out.append('    switch (name)')
        out.append('    {')
        out.extend(setters)
        out.append('    }')
        out.append('    return false;')
        out.append('  }')
        out.extend(methods)
        out.append('}')
        out.append('')
        return '\n'.join(out)

    def function(self, name, args, body):
        sc = Scope(self.top_scope)
        params = []
        for a in args:
            sc.names.add(a['name'])
            p = 'l_' + a['name']
            if a.get('opt') or a.get('value') is not None:
                p = '?' + p
            if a.get('value') is not None:
                p += ' = ' + self.expr(a['value'], sc)
            params.append(p)
        inner = self.block_body(body, sc)
        out = ['', '  function f_%s(%s):Dynamic' % (name, ', '.join(params)), '  {', '    try', '    {']
        for ln in inner:
            out.append('      ' + ln)
        out += ['    }', '    catch (e:Dynamic)', '    {',
                '      bh.scriptError(%s, %s, e);' % (hx_str(self.rel), hx_str(name)),
                '    }', '    return null;', '  }']
        return '\n'.join(out)

    def block_body(self, body, sc):
        if body[0] == 'EBlock':
            s2 = Scope(sc)
            return [self.stmt(x, s2) + ';' for x in body[2]]
        return ['return ' + self.expr(body, sc) + ';']

    # ------------------------------------------------------------------
    def stmt(self, e, sc):
        return self.expr(e, sc, stmt=True)

    def name_of(self, n, sc):
        """Identifier read -> code."""
        if sc.has(n):
            return 'l_' + n
        if n in ('true', 'false', 'null', 'this'):
            return 'bh' if n == 'this' else n
        if n in self.vars:
            return 'v_' + n
        if n in self.funcs:
            args = self.funcs[n][0]
            ps = ', '.join('?p%d' % i for i in range(len(args)))
            pa = ', '.join('p%d' % i for i in range(len(args)))
            return '(function(%s) { return f_%s(%s); })' % (ps, n, pa)
        if n in FAST_GLOBALS:
            return 'bh.' + FAST_GLOBALS[n]
        if n in IMPORTS:
            self.used_imports.add(n)
            return n
        if n in BUILTIN:
            return n
        if n in ('Conductor',):
            return 'Conductor.instance'
        if n in ('curStep', 'curBeat', 'curMeasure', 'curStepFloat', 'curBeatFloat', 'curMeasureFloat'):
            return 'Conductor.instance.%s' % CONDUCTOR[n]
        if n in self.props:
            return 'bh.prop(%s)' % hx_str(self.props[n])
        if n == 'members':
            return 'bh.members()'
        if n == 'FlxColor':
            return 'bh.flxColor'
        if n == 'Paths':
            return 'bh.paths'
        return 'bh.cg(%s)' % hx_str(n)

    def is_static_root(self, n, sc):
        return (n[:1].isupper() and not sc.has(n) and n not in self.vars and n not in self.funcs
                and n not in IMPORTS and n not in BUILTIN and n not in FAST_GLOBALS and n not in self.props
                and n not in ('Conductor', 'PlayState', 'FlxColor', 'Paths', 'BlendMode', 'FlxAxes', 'FlxTextAlign',
                              'CoolUtil', 'Options'))

    def lhs(self, e, sc):
        """Assignable expression -> ('plain', code) | ('set', getter, setter_fmt)."""
        k = e[0]
        if k == 'EParent':
            return self.lhs(e[2], sc)
        if k == 'EIdent':
            n = e[2]
            if sc.has(n):
                return ('plain', 'l_' + n)
            if n in self.vars:
                return ('plain', 'v_' + n)
            if n in ('curStep', 'curBeat'):
                return ('set', self.name_of(n, sc), '(%s)')
            return ('set', 'bh.cg(%s)' % hx_str(n), 'bh.cs(%s, %%s)' % hx_str(n))
        if k == 'EField':
            base, f = e[2], e[3]
            sp = self.special_field(e, sc)
            if sp is not None:
                return ('set', sp, 'bh.cs(%s, %%s)' % hx_str(f)) if sp.startswith('bh.cg(') else ('plain', sp)
            if base[0] == 'EIdent' and (self.is_static_root(base[2], sc) or base[2] in (
                    'window', 'WindowUtils', 'Note', 'PauseSubState', 'FunkinSave', 'Highscore', 'DiscordUtil',
                    'GameOverSubstate', 'Framerate', 'Main', 'Flags', 'NativeAPI', 'CoolUtil', 'ModState')):
                return ('set', 'null', '(%s)')   # engine statics the port does not have: no-op
            b = self.expr(base, sc)
            if f in ('x', 'y') and self.is_char_expr(base, sc):
                return ('set', 'bh.ch%s(%s)' % (f, b), 'bh.chs%s(%s, %%s)' % (f, b))
            if self.is_shader_expr(base, sc) and f not in SHADER_NATIVE:
                return ('set', 'bh.shg(%s, %s)' % (b, hx_str(f)), 'bh.shs(%s, %s, %%s)' % (b, hx_str(f)))
            if f in CNE_FIELDS:
                return ('set', 'bh.cf(%s, %s)' % (b, hx_str(f)), 'bh.cfs(%s, %s, %%s)' % (b, hx_str(f)))
            return ('plain', '%s.%s' % (b, f))
        if k == 'EArray':
            return ('plain', '%s[%s]' % (self.expr(e[2], sc), self.expr(e[3], sc)))
        return ('plain', self.expr(e, sc))

    CHAR_GLOBALS = ('dad', 'boyfriend', 'bf', 'gf', 'girlfriend')

    def is_char_expr(self, e, sc):
        while e and self.node(e) and e[0] in ('EParent', 'ECast', 'ECheckType'):
            e = e[2]
        if not (e and self.node(e)):
            return False
        if e[0] == 'EIdent':
            n = e[2]
            if n in self.char_names:
                return True
            return n in self.CHAR_GLOBALS and not sc.has(n) and n not in self.vars
        if e[0] == 'EArray':
            b = e[2]
            return b[0] == 'EField' and b[3] == 'characters'
        if e[0] == 'EField' and e[3] in ('character',) :
            return True
        if e[0] == 'EField' and e[2][0] == 'EField' and e[2][3] == 'instance' and e[3] in self.CHAR_GLOBALS:
            return True
        return False

    def is_char_list(self, e):
        return e and self.node(e) and e[0] == 'EField' and e[3] == 'characters'

    def is_shader_expr(self, e, sc):
        while e[0] == 'EParent':
            e = e[2]
        if e[0] == 'EIdent' and (e[2] in self.shader_vars or 'shader' in e[2].lower()):
            return True
        if e[0] == 'EField' and e[3] == 'shader':
            return True
        if e[0] == 'EArray':
            b = e[2]
            if b[0] == 'EIdent' and ('shader' in b[2].lower()):
                return True
        return False

    def special_field(self, e, sc):
        """Static/global field paths with a fixed translation, or None."""
        base, f = e[2], e[3]
        if base[0] != 'EIdent' or sc.has(base[2]) or base[2] in self.vars:
            if base[0] == 'EField' and base[2][0] == 'EIdent' and not sc.has(base[2][2]) and \
                    base[2][2] not in self.vars:
                root, mid = base[2][2], base[3]
                if root == 'PlayState' and mid == 'instance':
                    return self.name_of(f, sc) if f not in ('SONG',) else 'bh.cg("SONG")'
                if root == 'FlxG' and mid == 'save':
                    return 'bh.fsave.%s' % f
            return None
        r = base[2]
        if r == 'PlayState':
            if f == 'instance':
                return 'bh.G'
            return 'bh.cg(%s)' % hx_str(f)
        if r == 'FlxColor':
            if f in FLX_COLORS:
                v = FLX_COLORS[f]
                return str(v - 0x100000000 if v >= 0x80000000 else v)
            return 'bh.flxColor.%s' % f
        if r == 'BlendMode' and f in BLEND:
            return str(BLEND[f])
        if r == 'FlxAxes' and f in AXES:
            return str(AXES[f])
        if r == 'FlxTextAlign' and f in TEXT_ALIGN:
            return hx_str(TEXT_ALIGN[f])
        if r == 'FlxTween':
            if f in TWEEN_TYPES:
                return str(TWEEN_TYPES[f])
            if f not in ('tween', 'num', 'color', 'angle', 'cancelTweensOf', 'globalManager', 'completeTweensOf',
                         'linearMotion', 'quadMotion', 'cubicMotion', 'circularMotion', 'linearPath',
                         'quadPath', 'shake', 'flicker', 'isTweensOf'):
                self.used_imports.add('FlxEase')
                return 'FlxEase.%s' % f
        if r == 'Conductor' and f in CONDUCTOR:
            return 'Conductor.instance.%s' % CONDUCTOR[f]
        if r == 'FlxG' and f == 'save':
            return 'bh.fsave'
        if r in ('Options',):
            return 'bh.option(%s)' % hx_str(f)
        if r in ('window', 'WindowUtils', 'Note', 'PauseSubState', 'FunkinSave', 'Highscore', 'DiscordUtil',
                 'GameOverSubstate', 'MusicBeatState', 'Framerate', 'Main', 'StrumLine', 'Strum', 'Flags',
                 'NativeAPI', 'CoolUtil', 'ModState', 'MusicBeatSubstate', 'Application', 'Lib'):
            return None
        return None

    # ------------------------------------------------------------------
    def expr(self, e, sc, stmt=False):
        if e is None:
            return 'null'
        k = e[0]
        m = getattr(self, 'x_' + k, None)
        if m is None:
            raise TranspileError('unsupported node ' + k)
        return m(e, sc, stmt)

    def x_EConst(self, e, sc, stmt):
        c = e[2]
        if c[0] == 'CInt':
            return str(c[1])
        if c[0] == 'CFloat':
            v = c[1]
            s = repr(float(v))
            if 'e' in s or 'E' in s:
                s = '%.12f' % float(v)
            if s in ('inf', '-inf', 'nan'):
                return 'Math.POSITIVE_INFINITY' if s == 'inf' else ('Math.NEGATIVE_INFINITY' if s == '-inf' else 'Math.NaN')
            return s
        if c[0] == 'CString':
            return hx_str(c[1])
        raise TranspileError('const ' + str(c[0]))

    def x_EIdent(self, e, sc, stmt):
        return self.name_of(e[2], sc)

    def x_EVar(self, e, sc, stmt):
        n = e[2]
        init = e[4] if len(e) > 4 else None
        val = self.expr(init, sc) if init is not None else None
        sc.names.add(n)
        if init is not None and self.is_char_expr(init, sc):
            self.char_names.add(n)
        return 'var l_%s%s' % (n, (' = ' + val) if val is not None else ' = null')

    x_EFinal = x_EVar

    def x_EParent(self, e, sc, stmt):
        return '(%s)' % self.expr(e[2], sc)

    def x_EBlock(self, e, sc, stmt):
        s2 = Scope(sc)
        parts = [self.stmt(x, s2) + ';' for x in e[2]]
        if not parts:
            return '{}' if stmt else 'null'
        code = '{ ' + ' '.join(parts) + ' }'
        return code if stmt else '(' + code + ')'

    def x_EField(self, e, sc, stmt):
        sp = self.special_field(e, sc)
        if sp is not None:
            return sp
        base, f = e[2], e[3]
        if base[0] == 'EIdent' and not sc.has(base[2]) and base[2] not in self.vars:
            r = base[2]
            if r in ('window', 'WindowUtils', 'Note', 'PauseSubState', 'FunkinSave', 'Highscore', 'DiscordUtil',
                     'GameOverSubstate', 'Framerate', 'Main', 'Flags', 'NativeAPI', 'CoolUtil', 'ModState',
                     'Application', 'Lib', 'MusicBeatState', 'StrumLine', 'Strum') or self.is_static_root(r, sc):
                return 'bh.sf(%s, %s)' % (hx_str(r), hx_str(f))
        b = self.expr(base, sc)
        if f in ('x', 'y') and self.is_char_expr(base, sc):
            return 'bh.ch%s(%s)' % (f, b)
        if self.is_shader_expr(base, sc) and f not in SHADER_NATIVE:
            return 'bh.shg(%s, %s)' % (b, hx_str(f))
        if f in CNE_FIELDS:
            return 'bh.cf(%s, %s)' % (b, hx_str(f))
        return '%s.%s' % (b, f)

    ASSIGN_OPS = {'=', '+=', '-=', '*=', '/=', '%=', '|=', '&=', '^=', '<<=', '>>=', '>>>=', '??='}

    def x_EBinop(self, e, sc, stmt):
        op, a, b = e[2], e[3], e[4]
        if op in self.ASSIGN_OPS:
            kind = self.lhs(a, sc)
            rhs = self.expr(b, sc)
            if kind[0] == 'plain':
                if op == '??=':
                    return '%s = (%s != null ? %s : %s)' % (kind[1], kind[1], kind[1], rhs)
                return '%s %s %s' % (kind[1], op, rhs)
            getter, setter = kind[1], kind[2]
            if op == '=':
                val = rhs
            elif op == '??=':
                val = '(%s != null ? %s : %s)' % (getter, getter, rhs)
            else:
                val = '(%s %s (%s))' % (getter, op[:-1], rhs)
            return setter % val
        if op == '...':
            return '%s...%s' % (self.expr(a, sc), self.expr(b, sc))
        if op == '=>':
            return '%s => %s' % (self.expr(a, sc), self.expr(b, sc))
        if op == 'is':
            return 'Std.isOfType(%s, %s)' % (self.expr(a, sc), self.expr(b, sc))
        return '(%s %s %s)' % (self.expr(a, sc), op, self.expr(b, sc))

    def x_EUnop(self, e, sc, stmt):
        op, prefix, x = e[2], e[3], e[4]
        if op in ('++', '--'):
            kind = self.lhs(x, sc)
            if kind[0] == 'plain':
                return ('%s%s' % (op, kind[1])) if prefix else ('%s%s' % (kind[1], op))
            return kind[2] % ('(%s %s 1)' % (kind[1], op[0]))
        v = self.expr(x, sc)
        return ('%s%s' % (op, v)) if prefix else ('%s%s' % (v, op))

    def args(self, params, sc):
        return ', '.join(self.expr(p, sc) for p in params)

    def x_ECall(self, e, sc, stmt):
        fn, params = e[2], e[3]
        if fn[0] == 'EIdent':
            n = fn[2]
            if sc.has(n):
                return 'l_%s(%s)' % (n, self.args(params, sc))
            if n in self.vars:
                return 'v_%s(%s)' % (n, self.args(params, sc))
            if n in self.funcs:
                return 'f_%s(%s)' % (n, self.args(params, sc))
            if n in GLOBAL_FUNCS:
                if n == 'importScript' and params and self.literal(params[0]) is not None:
                    self.imports.append(self.literal(params[0]))
                if n in ('trace', 'print'):
                    return 'bh.log([%s])' % self.args(params, sc)
                return 'bh.%s([%s])' % ('g_' + n, self.args(params, sc))
            if n in ('Std', 'Math'):
                return '%s(%s)' % (n, self.args(params, sc))
            return 'bh.cc(%s, [%s])' % (hx_str(n), self.args(params, sc))
        if fn[0] == 'EField':
            base, m = fn[2], fn[3]
            if base[0] == 'EIdent' and not sc.has(base[2]) and base[2] not in self.vars:
                r = base[2]
                a = self.args(params, sc)
                if r == 'Paths':
                    lit = self.literal(params[0]) if params else None
                    if lit is not None:
                        self.literals.setdefault(m, set()).add(lit)
                    return 'bh.path(%s, [%s])' % (hx_str(m), a)
                if r == 'FlxColor':
                    return 'bh.color(%s, [%s])' % (hx_str(m), a)
                if r == 'CoolUtil':
                    return 'bh.cool(%s, [%s])' % (hx_str(m), a)
                if r == 'FlxTween' and m in ('tween', 'num', 'color', 'angle'):
                    return 'bh.tw_%s([%s])' % (m, a)
                if r == 'FlxG' and m in ('switchState', 'resetState', 'openURL'):
                    return 'bh.g_%s([%s])' % (m, a)
                if r in ('window', 'WindowUtils', 'Note', 'PauseSubState', 'FunkinSave', 'Highscore', 'DiscordUtil',
                         'GameOverSubstate', 'Framerate', 'Main', 'Flags', 'NativeAPI', 'ModState', 'Application',
                         'Lib', 'MusicBeatState', 'StrumLine', 'Strum', 'Sys', 'FileSystem', 'File', 'Http',
                         'Assets', 'Options', 'Process', 'HScript', 'Script', 'Video') or self.is_static_root(r, sc):
                    return 'bh.sc(%s, %s, [%s])' % (hx_str(r), hx_str(m), a)
                if r == 'PlayState':
                    return 'bh.cc(%s, [%s])' % (hx_str(m), a)
                if r == 'FlxG' and m == 'save':
                    return 'null'
            if base[0] == 'EField' and base[2][0] == 'EIdent' and base[2][2] == 'PlayState' and base[3] == 'instance' \
                    and not sc.has('PlayState'):
                return self.x_ECall(['ECall', e[1], ['EIdent', e[1], m], params], sc, stmt)
            if base[0] == 'EField' and base[2][0] == 'EIdent' and base[2][2] == 'FlxG' and base[3] == 'save':
                return 'null'
            if base[0] == 'EIdent' and base[2] in ('Reflect', 'Type') and not sc.has(base[2]) \
                    and base[2] not in self.vars:
                return 'bh.sc(%s, %s, [%s])' % (hx_str(base[2]), hx_str(m), self.args(params, sc))
            b = self.expr(base, sc)
            a = self.args(params, sc)
            if m == 'makeGraphic' and len(params) >= 2:   # sizes are Int in flixel
                rest = params[2:]
                a = ', '.join(['Std.int(%s)' % self.expr(params[0], sc), 'Std.int(%s)' % self.expr(params[1], sc)]
                              + [self.expr(x, sc) for x in rest])
            if m in CNE_METHODS or (m == 'setPosition' and self.is_char_expr(base, sc)):
                return 'bh.cm(%s, %s, [%s])' % (b, hx_str(m), a)
            if self.is_shader_expr(base, sc) and m not in SHADER_NATIVE:
                return 'bh.cm(%s, %s, [%s])' % (b, hx_str(m), a)
            return '%s.%s(%s)' % (b, m, a)
        return '%s(%s)' % (self.expr(fn, sc), self.args(params, sc))

    def x_EIf(self, e, sc, stmt):
        c = self.expr(e[2], sc)
        a = self.sub(e[3], sc)
        if len(e) > 4 and e[4] is not None:
            return 'if (%s) %s else %s' % (c, a, self.sub(e[4], sc))
        return 'if (%s) %s' % (c, a)

    def sub(self, e, sc):
        """Branch/body: always a block so `;` placement is never ambiguous."""
        if e is None:
            return '{}'
        if e[0] == 'EBlock':
            return self.x_EBlock(e, sc, True)
        s2 = Scope(sc)
        return '{ ' + self.stmt(e, s2) + '; }'

    def x_EWhile(self, e, sc, stmt):
        return 'while (%s) %s' % (self.expr(e[2], sc), self.sub(e[3], sc))

    def x_EDoWhile(self, e, sc, stmt):
        return 'do %s while (%s)' % (self.sub(e[3], sc), self.expr(e[2], sc))

    def x_EFor(self, e, sc, stmt):
        v, it, body = e[2], e[3], e[4]
        its = self.expr(it, sc)
        s2 = Scope(sc)
        s2.names.add(v)
        if self.is_char_list(it):
            self.char_names.add(v)
        if it[0] != 'EBinop' or it[2] != '...':
            its = 'bh.iter(%s)' % its   # strumline wrappers, groups, arrays alike
        return 'for (l_%s in %s) %s' % (v, its, self.sub(body, s2))

    def x_EForGen(self, e, sc, stmt):
        it, body = e[2], e[3]
        # `for (k => v in map)`: it is EBinop('in', EBinop('=>', k, v), map)
        if it[0] == 'EBinop' and it[2] == 'in':
            lhs = it[3]
            s2 = Scope(sc)
            src = self.expr(it[4], sc)
            if lhs[0] == 'EBinop' and lhs[2] == '=>':
                kn, vn = lhs[3][2], lhs[4][2]
                s2.names.update([kn, vn])
                return 'for (l_%s => l_%s in %s) %s' % (kn, vn, src, self.sub(body, s2))
            if lhs[0] == 'EIdent':
                s2.names.add(lhs[2])
                return 'for (l_%s in %s) %s' % (lhs[2], src, self.sub(body, s2))
        raise TranspileError('EForGen')

    def x_EBreak(self, e, sc, stmt):
        return 'break'

    def x_EContinue(self, e, sc, stmt):
        return 'continue'

    def x_ECast(self, e, sc, stmt):
        return '(%s)' % self.expr(e[2], sc)

    def x_ECheckType(self, e, sc, stmt):
        return '(%s)' % self.expr(e[2], sc)

    def x_EMeta(self, e, sc, stmt):
        return self.expr(e[4], sc, stmt)

    def x_EFunction(self, e, sc, stmt):
        args, body, name = e[2], e[3], e[4] if len(e) > 4 else None
        s2 = Scope(sc)
        params = []
        for a in args:
            s2.names.add(a['name'])
            p = 'l_' + a['name']
            if a.get('opt') or a.get('value') is not None:
                p = '?' + p
            if a.get('value') is not None:
                p += ' = ' + self.expr(a['value'], s2)
            params.append(p)
        if body[0] == 'EBlock':
            code = self.x_EBlock(body, s2, True)
        else:
            code = '{ return %s; }' % self.expr(body, s2)
        # closures run from native code (tweens, timers): an escaping error would crash the game
        code = '{ try %s catch (e:Dynamic) { bh.scriptError(%s, "closure", e); } return null; }' % (
            code, hx_str(self.rel))
        fn = 'function(%s) %s' % (', '.join(params), code)
        if name and stmt:
            sc.names.add(name)
            return 'var l_%s = null; l_%s = %s' % (name, name, fn)
        return '(' + fn + ')'

    def x_EReturn(self, e, sc, stmt):
        if len(e) > 2 and e[2] is not None:
            return 'return %s' % self.expr(e[2], sc)
        return 'return null'

    def x_EArray(self, e, sc, stmt):
        return '%s[%s]' % (self.expr(e[2], sc), self.expr(e[3], sc))

    def x_EArrayDecl(self, e, sc, stmt):
        items = e[2]
        if items and all(x[0] == 'EBinop' and x[2] == '=>' for x in items):
            # map literal -> StringMap through BHCne
            ks = ', '.join(self.expr(x[3], sc) for x in items)
            vs = ', '.join(self.expr(x[4], sc) for x in items)
            return 'bh.mapOf([%s], [%s])' % (ks, vs)
        return '[%s]' % ', '.join(self.expr(x, sc) for x in items)

    def x_ENew(self, e, sc, stmt):
        cl, params = e[2], e[3]
        short = cl.split('.')[-1]
        a = self.args(params, sc)
        if short == 'Character' and len(params) > 2 and self.literal(params[2]) is not None:
            pl = len(params) > 3 and params[3][0] == 'EIdent' and params[3][2] == 'true'
            self.char_news.add((self.literal(params[2]), pl))
        if short in NEW_DIRECT and short not in NEW_HELPER:
            if short in IMPORTS:
                self.used_imports.add(short)
            # parenthesised: the script parser reads `new A(x).f()` as `new (A(x).f)()`
            return '(new %s(%s))' % (short, a)
        return 'bh.newObj(%s, [%s])' % (hx_str(short), a)

    def x_EThrow(self, e, sc, stmt):
        return 'throw %s' % self.expr(e[2], sc)

    def x_ETry(self, e, sc, stmt):
        body = self.sub(e[2], sc)
        s2 = Scope(sc)
        s2.names.add(e[3])
        return 'try %s catch (l_%s:Dynamic) %s' % (body, e[3], self.sub(e[5], s2))

    def x_EObject(self, e, sc, stmt):
        fl = e[2]
        parts = []
        for f in fl:
            n = f['name']
            key = n if re.match(r'^[A-Za-z_]\w*$', n) else hx_str(n)
            parts.append('%s: %s' % (key, self.expr(f['e'], sc)))
        return '{%s}' % ', '.join(parts)

    def x_ETernary(self, e, sc, stmt):
        return '(%s ? %s : %s)' % (self.expr(e[2], sc), self.expr(e[3], sc), self.expr(e[4], sc))

    def x_ESwitch(self, e, sc, stmt):
        subj = self.expr(e[2], sc)
        out = ['switch (%s) {' % subj]
        for c in e[3]:
            vals = ', '.join(self.expr(v, sc) for v in c['values'])
            body = c['expr']
            out.append('case %s: %s;' % (vals, self.sub(body, sc)))
        if len(e) > 4 and e[4] is not None:
            out.append('default: %s;' % self.sub(e[4], sc))
        out.append('}')
        return ' '.join(out)


def transpile(rel, ast, props=None, imports_src=''):
    t = Transpiler(rel, ast, props, imports_src)
    code = t.run()
    return t, code
