"use strict";

function startGdiTextBridge() {
    const hooks = [], pending = new Map(), depth = new Map();
    let timer = null, visit = 0, last = "", error = "", closed = false, ready = false;
    let generation = 0;
    let charset = null, getAcp = null, typeface = null;
    const dialogue=globalThis.RENPYLENS_CLICKTEAM_DIALOGUE ?
        globalThis.RenpyLensClickteamDialogue(globalThis.RENPYLENS_CLICKTEAM_DIALOGUE,discardPending) : null;
    function report(e) {
        if (closed) return;
        const value = String(e);
        if (value !== error) { error = value;send({type:"bridge_error",message:"Native text draw: " + value}); }
    }
    function flush() {
        if (closed) return;
        timer = null;
        ++generation;
        const rows = [...pending.values()];pending.clear();
        const signature = JSON.stringify(rows);
        if (!closed && !dialogue?.ownsCurrent() && rows.length && signature !== last) {
            last = signature;send({type:"render_page",rows,visit:"draw/" + ++visit});
        }
    }
    function capture(dc, x, y, source, count, wide) {
        if (closed) return;
        if (source.isNull() || count === 0 || count > 32768 || count < -1) return;
        const row = {dc:String(dc),x,y};
        if (wide) row.text = source.readUtf16String(count < 0 ? undefined : count);
        else {
            if (count < 0) {
                count = 0;while (count < 32768 && source.add(count).readU8() !== 0) count++;
                if (count === 32768) return;
            }
            row.bytes = Array.from(new Uint8Array(source.readByteArray(count)));row.charset = charset(dc);
            if (row.charset === 1) row.encoding = "cp" + getAcp();
        }
        if (row.text !== undefined && !row.text.trim()) return;
        row.font_family = typeface(dc);
        pending.set(String(dc) + "/" + x + "/" + y,row);
        if (timer === null) {
            const current = ++generation;
            timer = setTimeout(() => {if (!closed && generation === current) flush();},250);
        }
    }
    function attach(moduleName,name,read) {
        const address = Process.getModuleByName(moduleName).findExportByName(name);
        if (!address) return;
        hooks.push(Interceptor.attach(address,{onEnter(args) {
            if (closed) return;
            this.owner = !depth.get(this.threadId);depth.set(this.threadId,(depth.get(this.threadId) || 0) + 1);
            if (this.owner) { try { read(args); } catch(e) { report(e); } }
        },onLeave() { if (closed) return;const n = depth.get(this.threadId) - 1;if (n) depth.set(this.threadId,n);else depth.delete(this.threadId); }}));
    }
    function install() {
      if (ready || closed) return;
      const gdi = Process.findModuleByName("gdi32.dll"), user = Process.findModuleByName("user32.dll");
      if (!gdi || !user) return;
      try {
        const abi = Process.pointerSize === 4 ? "stdcall" : "win64";
        charset = new NativeFunction(gdi.getExportByName("GetTextCharset"),"int",["pointer"],abi);
        typeface = globalThis.RenpyLensGdiTypeface(gdi);
        getAcp = new NativeFunction(Process.getModuleByName("kernel32.dll").getExportByName("GetACP"),"uint",[],abi);
        for (const suffix of ["A","W"]) {
            const wide = suffix === "W";
            attach("gdi32.dll","TextOut" + suffix,a => capture(a[0],a[1].toInt32(),a[2].toInt32(),a[3],a[4].toInt32(),wide));
            attach("gdi32.dll","ExtTextOut" + suffix,a => {
                if (!(a[3].toUInt32() & 0x10)) capture(a[0],a[1].toInt32(),a[2].toInt32(),a[5],a[6].toInt32(),wide);
            });
            for (const name of ["DrawText","DrawTextEx"]) attach("user32.dll",name + suffix,a => {
                if (a[4].toUInt32() & 0x400) return; // DT_CALCRECT measures, never draws.
                capture(a[0],a[3].readS32(),a[3].add(4).readS32(),a[1],a[2].toInt32(),wide);
            });
        }
        ready = true;send({type:"hook_ready"});
      } catch(e) { report(e); }
    }
    const modules = Process.attachModuleObserver({onAdded: install});install();
    function discardPending() {
        ++generation;if (timer !== null) clearTimeout(timer);
        timer = null;pending.clear();
    }
    const input = globalThis.RenpyLensObserveInput(() => {
        if (closed) return;
        discardPending();last = "";
    });
    rpc.exports = {
        status() { return {loaded:ready || !!error,hooked:ready,error}; },
        presentation(message) {dialogue?.command(message);},
        shutdown() {
            if (closed) return;
            closed = true;discardPending();
            modules.detach();input.close();dialogue?.close();for (const hook of hooks) hook.detach();pending.clear();depth.clear();
        },
    };
}

startGdiTextBridge();
