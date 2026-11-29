"use strict";

// Legacy SDL1/SDL_ttf drawChar path, selected by the host's static contract.
// A glyph is one observation, not a sentence or a cache miss. Shadow and body
// have independent font/RGB/caller streams; neither is guessed away here.
(function () {
    const config = globalThis.RENPYLENS_VISUAL_NOVEL;
    if (!config || config.engine !== "onscripter" || config.capture_contract !== "sdl1_ttf_glyph_v1" ||
            config.machine !== "ia32" || Process.arch !== "ia32" || Process.pointerSize !== 4)
        throw new Error("Unsupported ONScripter text contract");
    const main = Process.findModuleByName(config.module);
    if (!main) throw new Error("The selected ONScripter player is not loaded");
    let closed = false, modules = null, error = null, ready = false;
    const hooks = [], installed = new Set(), playerEvents = new Map();
    const stream = new NativeTextStream({emit: packet => { if (!closed) send(packet); }});
    const script = config.script_pages;
    let presentation = null, checkedPresentation = false;
    let page = null, programBase = null, matchingProgram = false, scriptVisit = 0;
    function revealPage(visit) {
        if (!page || page.visit !== visit || page.sent) return;
        page.sent = true;
        page.pending = null;
        stream.newVisit();
        send({type:'onscript_page',position:page.position,end:page.end,visit});
    }
    function releaseGlyphs(visit) {
        if (page?.visit !== visit || !page.pending) return;
        for (const [key,chunk] of page.pending) stream.push(key,chunk);
        page.pending = null;
    }
    function leavePage() {
        if (page) presentation?.invalidate(false);
        page = null;
    }
    if (script) {
        const dispatcher = main.base.add(0x9fe0);
        const entry = '83 ec 0c 53 55 56 57 8b f9 8b b7 a0 05 00 00';
        if (Memory.scanSync(dispatcher,15,entry).length) hooks.push(Interceptor.attach(dispatcher,{onEnter() {
            if (!this.returnAddress.equals(main.base.add(0xb7e7))) return;
            const owner=this.context.ecx, base=owner.add(0x598).readPointer();
            if (base.isNull()) {leavePage();return;}
            if (!programBase || !base.equals(programBase)) {
                leavePage();
                programBase=base;
                const region=Process.findRangeByAddress(base);
                matchingProgram=Boolean(region && base.add(script.length).compare(region.base.add(region.size))<=0 &&
                    Checksum.compute('sha256',base.readByteArray(script.length))===script.sha256);
            }
            const position=owner.add(0x5d0).readPointer().sub(base).toInt32();
            const end=owner.add(0x5d4).readPointer().sub(base).toInt32();
            const row=matchingProgram && script.pages[position];
            if (!row || row[0]!==end) {
                if (matchingProgram && !script.predictive && page?.owner.equals(owner) &&
                        presentation?.retainsPage(this.threadId,page.visit)) {
                    page.drawing = false;
                } else leavePage();
                return;
            }
            if (!page || !page.drawing || page.position!==position || !page.owner.equals(owner)) {
                leavePage();
                page={owner,position,end,first:row[1],source:row[2],thread:this.threadId,sent:false,drawing:true};
            }
        }}));
    }
    function fromPlayer(address) {
        return address.compare(main.base) >= 0 && address.compare(main.base.add(main.size)) < 0;
    }
    function close(wake = false) {
        if (closed) return;
        closed = true;
        playerEvents.clear();
        stream.close();
        if (modules) modules.detach();
        for (const hook of hooks) hook.detach();
        if (wake) presentation?.wakeEventLoop();
    }
    function attach(module, name, callbacks) {
        const address = module.findExportByName(name);
        if (!address) throw new Error("Missing ONScripter public API: " + name);
        const key = module.name.toLowerCase() + ":" + name;
        if (installed.has(key)) return;
        hooks.push(Interceptor.attach(address, callbacks));
        installed.add(key);
    }
    function installHooks() {
        if (closed) return;
        const ttf = Process.findModuleByName("SDL_ttf.dll");
        const typeface = ttf ? globalThis.RenpyLensSdlTypeface(ttf) : null;
        if (ttf) attach(ttf, "TTF_RenderGlyph_Blended", {
            onEnter(args) {
                if (closed || !fromPlayer(this.returnAddress)) return;
                const glyph = args[1].toUInt32() & 0xffff;
                const dialogueGlyph = this.returnAddress.equals(main.base.add(0x12360));
                const routed = page?.drawing && page.thread===this.threadId && dialogueGlyph;
                if (dialogueGlyph && !routed && presentation)
                    presentation.changed(this.context.esp.add(0x78).readPointer());
                if (routed) {
                    if (!page.visit && page.first===glyph) {
                        page.visit = ++scriptVisit;
                        if (script.predictive) revealPage(page.visit);
                        if (presentation?.observe(page.owner,this.threadId,this.context.esp,
                                page.visit,page.source,args[0]) && !script.predictive) page.pending = [];
                    }
                    if (page.sent) return;
                }
                // SDL_Color is a four-byte by-value struct on this x86 cdecl
                // ABI. The fourth byte is unused, not alpha or stream identity.
                const color = args[2].toUInt32() & 0xffffff;
                const key = ["ttf", this.returnAddress, this.threadId, args[0], color].join(":");
                const chunk = {text:String.fromCharCode(glyph),font_family:typeface(args[0])};
                if (routed && page.pending) {
                    page.pending.push([key,chunk]);
                    if (page.pending.length > page.source.length*4) presentation.invalidate(false);
                } else stream.push(key,chunk);
            },
        });
        const sdl = Process.findModuleByName("SDL.dll");
        if (!sdl) return;
        if (script && ttf && !checkedPresentation) {
            checkedPresentation = true;
            const verified = Memory.scanSync(main.base.add(0x9f70),9,'8b 44 24 08 a8 20 57 8b f9').length;
            if (verified && globalThis.RenpyLensOnscripterPresentation) {
                try {
                    presentation = globalThis.RenpyLensOnscripterPresentation(main,sdl,ttf,revealPage,releaseGlyphs);
                    for (const name of ['SDL_FreeSurface','SDL_FillRect']) {
                        const address = sdl.getExportByName(name);
                        hooks.push(Interceptor.attach(address,{onEnter(args) {
                            presentation?.changed(args[0],name === 'SDL_FillRect' ? args[1] : null);
                        }}));
                    }
                } catch (_) { presentation = null; }
            }
        }
        // WaitEvent can remain on the stack indefinitely. Both entry points
        // consume through short PeepEvents calls with the player's buffer.
        for (const name of ['SDL_WaitEvent', 'SDL_PollEvent']) attach(sdl, name, {
            onEnter(args) {
                if (!closed && fromPlayer(this.returnAddress) && !args[0].isNull())
                    playerEvents.set(this.threadId,args[0]);
            },
        });
        attach(sdl, 'SDL_PeepEvents', {
            onEnter(args) {
                if (closed || args[2].toInt32() !== 2 || args[0].isNull()) return; // SDL_GETEVENT only
                const caller = this.returnAddress;
                this.playerBuffer = playerEvents.get(this.threadId)?.equals(args[0]) &&
                    caller.compare(sdl.base) >= 0 && caller.compare(sdl.base.add(sdl.size)) < 0;
                if (!this.playerBuffer && !fromPlayer(caller)) return;
                this.event = args[0];
                this.count = args[1].toInt32();
            },
            onLeave(result) {
                if (closed) return;
                let input = false;
                if (this.event) {
                    const count = result.toInt32();
                    if (this.playerBuffer && count !== 0) playerEvents.delete(this.threadId);
                    if (count > 0 && count <= this.count) {
                        for (let i = 0; i < count; i++) {
                            const type = this.event.add(i * 20).readU8(); // SDL 1.2 x86 SDL_Event
                            if (type === 2 || type === 5) { stream.newVisit(); input = true; }
                        }
                    }
                }
                if (!input) presentation?.poll(this.threadId);
            },
        });
        if (installed.size === 4 && !ready) {
            ready = true;
            send({type:"hook_ready"});
        }
    }
    function install() {
        if (closed || error) return;
        try { installHooks(); }
        catch (failure) { error = String(failure); close(); }
    }
    modules = Process.attachModuleObserver({
        onAdded() { install(); },
        onRemoved(module) {
            if (closed) return;
            if ([config.module.toLowerCase(), "sdl.dll", "sdl_ttf.dll"].includes(module.name.toLowerCase())) close();
        },
    });
    if (closed) modules.detach(); // An observer may synchronously report loaded modules.
    install();
    rpc.exports = {
        status() {
            return {loaded:!closed && !!Process.findModuleByName("SDL_ttf.dll") && !!Process.findModuleByName("SDL.dll"),
                hooked:!closed && ready, error};
        },
        presentation(message) {
            if (!presentation || closed) throw Error('ONScripter has no writable text page');
            presentation.enqueue(message);
        },
        restorepresentation() {
            if (!closed) return presentation?.shutdown();
        },
        shutdown() { close(true); },
    };
})();
