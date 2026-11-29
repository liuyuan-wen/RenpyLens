"use strict";

function startUnrealBridge() {
    const config = globalThis.RENPYLENS_UNREAL;
    const pending = new Map();
    let timer = null, visit = 0, last = "", error = "", hook = null, generation = 0, closed = false;
    let dialogue = null;
    function flush(batch) {
        if (closed || batch !== generation) return;
        timer = null;
        const values = [...pending.values()];pending.clear();
        if (dialogue?.active()) return;
        // Different native text buffers can contain identical labels or one
        // choice can be a prefix of another; never delete real choices by text.
        const text = values.join("\n");
        if (text && text !== last) {
            last = text;send({type:"dialogue",text,screen_text:true,visit:"layout/" + ++visit,speaker:"",choices:[]});
        }
    }
    try {
        const main = Process.getModuleByName(config.module);
        const address = main.base.add(config.rva);
        globalThis.RenpyLensValidateEntry(address,config);
        if (config.dialogue) dialogue = globalThis.RenpyLensUnrealDialogue(main,config.dialogue,
            config.dialogue_vtables,config.prefetch_count);
        hook = Interceptor.attach(address,{onEnter(args) {
            if (closed || dialogue?.active()) return;
            try {
                const data = args[0];
                const size = config.text_argument ? args[2].toInt32() : data.add(config.length_offset).readS32();
                if (size < 1 || size > 32768) return;
                const pointer = config.text_argument ? args[1] : data.add(config.text_offset).readPointer();
                if (pointer.isNull()) return;
                const text = pointer.readUtf16String(size).replace(/\u0000+$/u,"").trim();
                if (!text || /[\u0000-\u0008\u000b\u000e-\u001f]/u.test(text)) return;
                pending.set(String(pointer),text);
                if (timer === null) {
                    const batch = generation;
                    timer = setTimeout(() => flush(batch),160);
                }
            } catch(e) {
                const value = String(e);
                if (value !== error) { error = value;send({type:"bridge_error",message:"Unreal text layout: " + value}); }
            }
        }});
        send({type:"hook_ready"});
        if(dialogue)send({type:"presentation_ready",overlay_required:true});
    } catch(e) { error = String(e);send({type:"bridge_error",message:error}); }
    const input = globalThis.RenpyLensObserveInput(() => {
        if (closed) return;
        generation++;
        if (timer !== null) clearTimeout(timer);
        timer = null;last = "";pending.clear();
    });
    rpc.exports = {
        status() { return {loaded:true,hooked:hook !== null,error}; },
        configureprefetch(count) { dialogue?.setPrefetchCount(count); },
        presentation(message) {return dialogue?.command(message);},
        async shutdown() {
            if (closed) return dialogue?.shutdown();
            closed = true;generation++;
            if (timer !== null) clearTimeout(timer);
            timer = null;pending.clear();
            input.close();if (hook) hook.detach();hook = null;
            return await dialogue?.shutdown();
        },
        finishshutdown() {return dialogue?.finished();},
    };
}

startUnrealBridge();
