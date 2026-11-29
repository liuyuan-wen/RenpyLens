"use strict";

globalThis.RenpyLensValidateEntry = function (address, config) {
    const count = config.entry_bytes.length / 2;
    const actual = new Uint8Array(address.readByteArray(count));
    for (let i=0;i<count;i++) {
        const expected = parseInt(config.entry_bytes.slice(i*2,i*2+2),16);
        const mask = config.entry_mask ? parseInt(config.entry_mask.slice(i*2,i*2+2),16) : 255;
        if ((actual[i] & mask) !== (expected & mask)) throw new Error("The running renderer differs from the selected player");
    }
};

globalThis.RenpyLensGdiTypeface = function (gdi) {
    const address = gdi.findExportByName("GetTextFaceW");
    if (!address) return () => "";
    const read = new NativeFunction(address, "int", ["pointer", "int", "pointer"],
        Process.pointerSize === 4 ? "stdcall" : "win64");
    return dc => {
        const size = 64, name = Memory.alloc(size * 2);
        const count = read(dc, size, name);
        return count > 0 && count < size ? name.readUtf16String().trim() : "";
    };
};

globalThis.RenpyLensSdlTypeface = function (ttf) {
    const address = ttf.findExportByName("TTF_FontFaceFamilyName");
    if (!address) return () => "";
    const read = new NativeFunction(address, "pointer", ["pointer"]);
    return font => {
        if (font.isNull()) return "";
        const name = read(font);
        if (name.isNull()) return "";
        try { return name.readUtf8String().trim(); }
        catch (_) { return ""; }
    };
};

// A consumed OS input message is a new visit even when two pages say the same
// words. Observing input never injects a game event or changes the message.
globalThis.RenpyLensObserveInput = function (onInput) {
    const hooks = [], installed = new Set();
    let closed = false;
    function install() {
        if (closed) return;
        const user = Process.findModuleByName("user32.dll");
        if (!user) return;
        // Observe consumed input without waiting for message retrieval.
        // TranslateMessage covers the usual GetMessage event loop without
        // wrapping DispatchMessage, which can enter a modal window procedure.
        // Peek(PM_REMOVE) covers SDL's nonblocking polling loops.
        for (const name of ["PeekMessageA","PeekMessageW","TranslateMessage"]) {
            const address = user.findExportByName(name);
            if (!address || installed.has(String(address))) continue;
            installed.add(String(address));
            function observe(message) {
                if (closed) return;
                if (message.isNull()) return;
                const type = message.add(Process.pointerSize).readU32();
                if ([0x100,0x104,0x201,0x204,0x20a].includes(type)) onInput();
            }
            const callbacks = name === "TranslateMessage" ? {onEnter(args) { if (closed) return;observe(args[0]); }} : {
                onEnter(args) { if (closed) return;this.message = args[0];this.removed = !!(args[4].toUInt32() & 1); },
                onLeave(result) { if (closed) return;if (this.removed && result.toInt32() > 0) observe(this.message); },
            };
            hooks.push(Interceptor.attach(address,callbacks));
        }
    }
    const modules = Process.attachModuleObserver({onAdded: install});install();
    return { close() { closed = true;modules.detach();for (const hook of hooks) hook.detach(); } };
};
