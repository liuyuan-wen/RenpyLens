"use strict";

function startVisualNovelGdiBridge() {
    const config = globalThis.RENPYLENS_VISUAL_NOVEL;
    const hooks = [];
    let closed = false, ready = false, error = "", yuris = null, nscripter = null, yurisPresentation = null;
    let prefetchLimit=config.prefetch_count || 0, nscripterAnchor=null;
    const stream = new NativeTextStream({emit:payload => {
        if(closed)return;
        send(payload);
        yurisPresentation?.current(payload);
    }});
    function install() {
        if (closed || ready) return;
        try {
            if (Process.arch !== "ia32" || config.machine !== "ia32" || config.api !== "TextOutA")
                throw new Error("Player text contract mismatch");
            // During a suspended WOW64 launch Frida's mainModule can be RPCRT4.
            const main = Process.findModuleByName(config.module);
            const gdi = Process.findModuleByName("gdi32.dll");
            if (!main || !gdi) return;
            if (config.glyph_compositor) {
                if((config.glyph_compositor.caption||config.glyph_compositor.message_image) &&
                        !Process.findModuleByName("user32.dll"))return;
                const attach=(target,callbacks)=>hooks.push(Interceptor.attach(target,callbacks));
                const story=yurisStoryObserver(main,config.glyph_compositor.story_vm,attach,()=>prefetchLimit);
                if(config.glyph_compositor.message_image){
                    yurisPresentation=globalThis.RenpyLensYurisPresentation(main,config.glyph_compositor,
                        payload=>{if(!closed)send(payload);},attach,story);
                }
                yuris = globalThis.RenpyLensYurisCapture(main,gdi,config.glyph_compositor,stream,() => closed,yurisPresentation,story);
                hooks.push(yuris);
                ready = true;
                send({type:"hook_ready"});
                if(yurisPresentation)send({type:"presentation_ready",overlay_required:true});
                return;
            }
            const address = gdi.findExportByName("TextOutA");
            if (!address) throw new Error("The declared TextOutA export is unavailable");
            const typeface = globalThis.RenpyLensGdiTypeface(gdi);
            if (config.message_window) {
                if (!Process.findModuleByName("user32.dll")) return;
                const route=config.script_cursor;
                let program=null, programMatches=false;
                if(route) {
                    // Stock 2.48, verified by the host image digest. The
                    // scenario loader's buffer and consuming cursor are read
                    // only at the interpreter's normal text-dispatch entry.
                    const draw=main.base.add(0x20f10), caller=main.base.add(0x137ed);
                    if(Memory.scanSync(draw,16,'6a ff 68 5b 9c 44 00 64 a1 00 00 00 00 50 64 89').length) {
                        hooks.push(Interceptor.attach(draw,function() {
                            nscripterAnchor=null;
                            if(!prefetchLimit || !this.context.esp.readPointer().equals(caller))return;
                            const base=main.base.add(0x197070).readPointer();
                            if(!program?.equals(base)){
                                program=base;
                                const region=Process.findRangeByAddress(base);
                                programMatches=Boolean(region?.protection.startsWith('r') &&
                                    base.add(route.length).compare(region.base.add(region.size))<=0 &&
                                    Checksum.compute('sha256',base.readByteArray(route.length))===route.sha256);
                            }
                            const offset=main.base.add(0xdd104).readU32();
                            const position=programMatches && route.positions[offset];
                            if(typeof position==='number')nscripterAnchor={thread:this.threadId,offset,position};
                        }));
                    }
                }
                nscripter = globalThis.RenpyLensNScripterPresentation(main,gdi,config.message_window,payload => {
                    if (closed) return;
                    if (payload.type==="nscripter_page") {
                        stream.discard();
                        if(prefetchLimit && nscripterAnchor?.thread===Process.getCurrentThreadId() &&
                            nscripterAnchor.offset===main.base.add(0xdd104).readU32())
                            payload.position=nscripterAnchor.position;
                        nscripterAnchor=null;
                    }
                    send(payload);
                },(target,callbacks)=>hooks.push(Interceptor.attach(target,callbacks)));
            }
            hooks.push(Interceptor.attach(address, {onEnter(args) {
                if (closed) return;
                // Restrict public text draws to the actual player's call sites.
                if (this.returnAddress.compare(main.base) < 0 || this.returnAddress.compare(main.base.add(main.size)) >= 0) return;
                const count = args[4].toInt32();
                if (count <= 0 || count > 32768 || args[3].isNull()) return;
                const family = typeface(args[0]);
                const kind=nscripter?.observeGlyph(this.returnAddress,args,this.context.esp,family);
                if (kind==="outline" || kind==="redraw") return;
                const bytes = Array.from(new Uint8Array(args[3].readByteArray(count)));
                stream.push(String(this.returnAddress) + "/" + this.threadId + "/" + args[0],
                    {bytes, encoding:"cp932",font_family:family});
            }}));
            ready = true; send({type:"hook_ready"});
            if (nscripter) send({type:"presentation_ready",overlay_required:true});
        } catch (e) { error = String(e); send({type:"bridge_error", message:error}); }
    }
    const modules = Process.attachModuleObserver({onAdded:install}); install();
    const input = globalThis.RenpyLensObserveInput(() => {
        if (closed) return;
        if (yuris) yuris.newVisit();
        else {nscripterAnchor=null;nscripter?.input();stream.newVisit();}
    });
    rpc.exports = {
        status() {return {loaded:!closed && (ready || !!error), hooked:!closed && ready, error};},
        configureprefetch(count) {prefetchLimit=count;if(!count)nscripterAnchor=null;},
        presentation(message) {return (nscripter||yurisPresentation)?.command(message);},
        shutdown() {
            if (closed) return;
            function release() {
                closed = true; stream.close(); modules.detach(); input.close();
                for (const hook of hooks) hook.detach();
            }
            if (nscripter||yurisPresentation) return (nscripter||yurisPresentation).shutdown().finally(release);
            release();
        },
    };
}

startVisualNovelGdiBridge();
