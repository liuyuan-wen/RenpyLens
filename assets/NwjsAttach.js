"use strict";

// Use NW.js's exported V8 API at Context::Enter on the renderer thread.
// No instruction offsets, executable patches, debug port or extra process.
let source = null, probe = null, finished = false, entering = false, failure = "";
let boundary = null;
function prepare() {
    if (Process.platform !== "windows" || !["ia32", "x64"].includes(Process.arch))
        throw new Error("This NW.js attach backend requires Windows x86 or x64");
    const module = Process.enumerateModules().find(m => m.name.toLowerCase() === "nw.dll");
    if (!module) throw new Error("NW.js runtime was not found in the game renderer");
    const exports = module.enumerateExports();
    function symbol(prefix, filter = () => true) {
        const matches = exports.filter(e => e.type === "function" && e.name.startsWith(prefix) && filter(e.name));
        if (matches.length !== 1) throw new Error("Unsupported NW.js V8 API: " + prefix);
        return matches[0].address;
    }
    const memberABI = Process.arch === "ia32" ? "thiscall" : "default";
    const staticABI = Process.arch === "ia32" ? "mscdecl" : "default";
    const fn = (prefix, args, member = true, filter) => new NativeFunction(symbol(prefix, filter), "pointer", args,
        member ? memberABI : staticABI);
    const isolate = fn("?GetCurrent@Isolate@v8@@", [], false);
    const context = fn("?GetCurrentContext@Isolate@v8@@", ["pointer", "pointer"]);
    const global = fn("?Global@Context@v8@@", ["pointer", "pointer"]);
    const string = fn("?NewFromUtf8@String@v8@@", ["pointer", "pointer", "pointer", "int", "int"], false,
        n => n.includes("NewStringType") && n.includes("MaybeLocal"));
    const get = fn("?Get@Object@v8@@", ["pointer", "pointer", "pointer", "pointer"], true,
        n => n.includes("MaybeLocal") && n.includes("Local@VContext") && !n.endsWith("I@Z"));
    const call = fn("?Call@Function@v8@@", ["pointer", "pointer", "pointer", "pointer", "int", "pointer"], true,
        n => n.includes("MaybeLocal") && n.includes("Local@VContext"));
    const scope = fn("??0HandleScope@v8@@", ["pointer", "pointer"], true, n => n.includes("Isolate"));
    const leaveScope = fn("??1HandleScope@v8@@", ["pointer"]);
    const catchError = fn("??0TryCatch@v8@@", ["pointer", "pointer"], true, n => n.includes("Isolate"));
    const leaveCatch = fn("??1TryCatch@v8@@", ["pointer"]);
    const caught = new NativeFunction(symbol("?HasCaught@TryCatch@v8@@"), "bool", ["pointer"], memberABI);
    const isTrue = new NativeFunction(symbol("?IsTrue@Value@v8@@"), "bool", ["pointer"], memberABI);
    function value(invoke) {
        const out = Memory.alloc(Process.pointerSize);
        out.writePointer(ptr(0));
        invoke(out);
        return out.readPointer();
    }
    const evalName = Memory.allocUtf8String("eval");
    function evaluate(code) {
        const current = isolate();
        if (current.isNull()) return false;
        const handles = Memory.alloc(128), catcher = Memory.alloc(512);
        scope(handles, current);
        catchError(catcher, current);
        try {
            const ctx = value(out => context(current, out));
            if (ctx.isNull()) return false;
            const root = value(out => global(ctx, out));
            const key = value(out => string(out, current, evalName, 0, -1));
            const evalFunction = value(out => get(root, out, ctx, key));
            if (evalFunction.isNull() || caught(catcher)) return false;
            const text = value(out => string(out, current, code, 0, -1));
            const argv = Memory.alloc(Process.pointerSize);
            argv.writePointer(text);
            const result = value(out => call(evalFunction, out, ctx, root, 1, argv));
            if (caught(catcher)) throw new Error("NW.js rejected the attach script in its current context");
            return !result.isNull() && isTrue(result);
        } finally {
            leaveCatch(catcher);
            leaveScope(handles);
        }
    }
    boundary = Interceptor.attach(symbol("?Enter@Context@v8@@"), {
        onLeave() {
            if (!source || finished || entering) return;
            entering = true;
            try {
                if (evaluate(probe) && evaluate(source)) {
                    finished = true;
                    boundary.detach();
                }
            } catch (error) {
                failure = String(error);
                finished = true;
                boundary.detach();
            } finally { entering = false; }
        }
    });
}
rpc.exports = {
    start(check, install) { probe = Memory.allocUtf8String(check); source = Memory.allocUtf8String(install); prepare(); },
    status() { return {finished, error: failure}; }
};
