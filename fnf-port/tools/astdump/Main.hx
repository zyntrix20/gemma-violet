import polymod.hscript._internal.Parser;
import polymod.hscript._internal.Expr;
class Main {
  static function conv(v:Dynamic):Dynamic {
    if (v == null) return null;
    switch (Type.typeof(v)) {
      case TEnum(_):
        var arr:Array<Dynamic> = [Type.enumConstructor(v)];
        for (p in Type.enumParameters(v)) arr.push(conv(p));
        return arr;
      case TClass(c):
        if (c == Array) { var a:Array<Dynamic> = v; return [for (x in a) conv(x)]; }
        if (c == String) return v;
        return Std.string(v);
      case TObject:
        if (Reflect.hasField(v, "e") && Reflect.hasField(v, "pmin")) {
          var r = conv(Reflect.field(v, "e"));
          if (Std.isOfType(r, Array)) { var a:Array<Dynamic> = r; a.insert(1, Reflect.field(v, "line")); }
          return r;
        }
        var o = {};
        for (f in Reflect.fields(v)) Reflect.setField(o, f, conv(Reflect.field(v, f)));
        return o;
      default: return v;
    }
  }
  static function main() {
    var args = Sys.args();
    var outDir = args.shift();
    args = sys.io.File.getContent(args[0]).split("\n").filter(function(x) return x != "");
    for (path in args) {
      var src = sys.io.File.getContent(path);
      if (src.charCodeAt(0) == 0xFEFF) src = src.substr(1);
      src = ~/^[ \t]*(import|using)[^;\n]*;/gm.replace(src, "");
      src = ~/^([ \t]*)(public|static|private|override)[ \t]+((public|static|private|override|inline)[ \t]+)*/gm.replace(src, "$1");
      var p = new Parser();
      p.allowTypes = true; p.allowMetadata = true; p.allowJSON = true;
      var name = outDir + "/" + StringTools.replace(StringTools.replace(path, "/", "__"), ".", "_") + ".json";
      try {
        var e = p.parseString(src, path);
        sys.io.File.saveContent(name, haxe.Json.stringify(conv(e)));
      } catch (err:Dynamic) {
        Sys.println('FAIL ' + path + ': ' + Std.string(err));
      }
    }
  }
}
