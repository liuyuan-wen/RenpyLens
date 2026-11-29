"use strict";

// Observe resolved tags, after KAG has processed conditions, macros and emb.
const config = globalThis.RENPYLENS_SCRIPT;
const kiriZ = Boolean(config.kiri_z_runtime);
const image = Process.enumerateModules().find(m => /\.exe$/i.test(m.path));
const pattern = "66 8b 06 66 83 f8 3b 0f ?? ?? ?? ?? ?? 66 83 f8 2a 0f";
let hooked = false, error = "", visit = 0, renderedPages = 0, parsedPages = 0;
let activeState = null;
const listeners = [], states = new Map();

function clean(value) { return value.replace(/\r\n?/g, "\n").trim(); }
function caption(value) { const raw = value.replace(/\r\n?/g, "\n");return raw.trim() || raw; }
function variantString(p) {
    if (p.isNull()) return "";
    // KiriKiri Z keeps this engine string packed on both Windows architectures.
    const short = 4 + (Process.arch === "x64" ? 8 : 4);
    const length = p.add(short + 44).readU32();
    if (length > 65536) throw new Error("Unsupported TJS string layout");
    const long = p.add(4).readPointer();
    return (long.isNull() ? p.add(short) : long).readUtf16String(length);
}
function dictionary(p) {
    // KiriKiri 2 x86 tTJSCustomObject/tTJSSymbolData layout.
    const size = p.add(20).readU32(), table = p.add(24).readPointer(), result = {};
    if (!size || size > 4096 || (size & (size - 1))) throw new Error("Unsupported TJS dictionary layout");
    for (let i = 0; i < size; ++i) {
        let symbol = table.add(i * 32), chain = 0;
        while (!symbol.isNull()) {
            if (++chain > 256) throw new Error("Invalid TJS dictionary chain");
            if (symbol.add(8).readU32() & 1) {
                const name = variantString(symbol.readPointer()), type = symbol.add(24).readU32();
                if (type === 2) result[name] = variantString(symbol.add(16).readPointer());
                else if (type === 4) result[name] = String(symbol.add(16).readS64());
            }
            symbol = symbol.add(28).readPointer();
        }
    }
    return result;
}
// Standard KAG3 Conductor.owner.historyLayer. Borrow ordinary dictionary
// fields; array dispatch reads balance the references returned by TJS.
function member(object, key) {
    if (!object || object.isNull()) return null;
    const size = object.add(20).readU32(), table = object.add(24).readPointer();
    if (!size || size > 4096 || (size & (size - 1))) return null;
    for (let i = 0; i < size; i++) {
        let symbol = table.add(i * 32), chain = 0;
        while (!symbol.isNull() && chain++ < 256) {
            if ((symbol.add(8).readU32() & 1) && variantString(symbol.readPointer()) === key) {
                const value = symbol.add(16), type = value.add(8).readU32();
                if (type === 1) return value.readPointer();
                if (type === 2) return variantString(value.readPointer());
                if (type === 4) return Number(value.readS64());
                return null;
            }
            symbol = symbol.add(28).readPointer();
        }
    }
    return null;
}
function arrayValue(object, index, consume) {
    const result = Memory.alloc(12); result.writeByteArray(new Uint8Array(12));
    const get = new NativeFunction(object.readPointer().add(5 * 4).readPointer(), "int",
        ["pointer", "uint", "int", "pointer", "pointer"], "stdcall");
    if (get(object, 0, index, result, object) < 0) return null;
    const type = result.add(8).readU32();
    try {
        return consume(type === 1 ? result.readPointer() : type === 2 ? variantString(result.readPointer()) :
            type === 4 ? Number(result.readS64()) : null, result.readPointer());
    } finally {
        if (type === 1) {
            for (const pointer of [result.readPointer(), result.add(4).readPointer()]) {
                if (!pointer.isNull()) new NativeFunction(pointer.readPointer().add(4).readPointer(), "uint", ["pointer"], "stdcall")(pointer);
            }
        } else if (type === 2) {
            // The array retains its string; only release the temporary copy.
            const string = result.readPointer();
            if (!string.isNull()) string.writeS32(string.readS32() - 1);
        }
    }
}
function arrayCount(object) {
    // Count is a built-in array property, with a scalar result.
    const result = Memory.alloc(12); result.writeByteArray(new Uint8Array(12));
    const get = new NativeFunction(object.readPointer().add(4 * 4).readPointer(), "int",
        ["pointer", "uint", "pointer", "pointer", "pointer", "pointer"], "stdcall");
    return get(object, 0, Memory.allocUtf16String("count"), ptr(0), result, object) >= 0 && result.add(8).readU32() === 4 ? Number(result.readS64()) : 0;
}
function nativeHistory(s) {
    if (!s.parser) return {aligned:false, complete:false, entries:[]};
    try {
        const conductor = s.parser.add(4).readPointer();
        const owner = member(conductor, "owner"), layer = member(owner, "historyLayer");
        const data = member(layer, "data"), entries = [];
        if (!data) return {aligned:false, complete:false, entries:[]};
        const start = member(layer, "dataStart") || 0;
        const pages = !!member(layer, "everypage");
        const count = pages ? member(layer, "dataPages") : Math.max(0, (member(layer, "dataLines") || 0) - 1);
        const capacity = member(layer, pages ? "maxPages" : "maxLines");
        if (!capacity || count < 0 || count > capacity) return {aligned:false, complete:false, entries:[]};
        let paragraph = null;
        function flush() {
            if (paragraph) {
                paragraph.what = paragraph.display_text = clean(paragraph.what);
                entries.push(paragraph);
            }
            paragraph = null;
        }
        // Line mode inserts an empty native line at page/paragraph boundaries;
        // auto-wrapped physical lines belong to the same logical record.
        for (let i = 0; i < count; i++) {
            const slot = (start + i) % capacity;
            arrayValue(data, slot, (value, address) => {
                let text = "", identity = address.toString();
                if (pages && value && typeof value !== "string") {
                    const lines = Math.min(4096, arrayCount(value));
                    const parts = [];
                    for (let j = 0; j < lines; j++) arrayValue(value, j, line => { if (typeof line === "string") parts.push(line); });
                    text = parts.join("\n");
                } else if (typeof value === "string") text = value;
                if (pages) {
                    text = clean(text);
                    if (text) entries.push({what:text, display_text:text, who:"", entry_type:"dialogue", native_id:"kag/"+slot+"/"+identity});
                } else if (!text.trim()) flush();
                else if (paragraph) paragraph.what = paragraph.display_text += text;
                else paragraph = {what:text, display_text:text, who:"", entry_type:"dialogue", native_id:"kag/"+slot+"/"+identity};
            });
        }
        // An unterminated paragraph can contain the currently displayed page.
        // Page mode already excludes dataPage; line mode keeps only boundaries.
        return {aligned:!!member(layer, "storeState") && (pages || !paragraph), complete:false, entries:entries.slice(-256)};
    } catch (_) { return {aligned:false, complete:false, entries:[]}; }
}
function state(parser) {
    const key = String(parser);
    if (!states.has(key)) states.set(key, {text:"", speaker:"", layer:"", page:"fore", visible:{},
        choice:false, choiceText:"", choices:[], menu:false, storage:"", position:-1, drawn:false});
    return states.get(key);
}
function publish(s, boundary = "") {
    const text = clean(s.text);
    const captions = s.choices.some(value => value !== "");
    if (text || captions) {
        activeState = s;
        if (text) { ++parsedPages; if (s.drawn) ++renderedPages; }
        send({type:"dialogue", text, speaker:s.speaker, choices:s.choices.slice(), visit:++visit,
              location:{storage:s.storage, position:s.position}, native_history:nativeHistory(s),
              linear_boundary:boundary === "p" || boundary === "l"});
        s.menu = captions;
    }
    s.text = ""; s.drawn = false;
}
function clearMenu(s) {
    if (s.menu && activeState === s) send({type:"menu_end", visit:++visit});
    s.menu = false; s.choices = [];
}
function accept(s, t) {
    const name = t.tagname;
    if (name === "current") {
        if (config.speaker_layers.includes(t.layer)) s.speaker = "";
        s.layer = t.layer || s.layer; s.page = t.page || "fore";
    } else if (name === "position" || name === "layopt") {
        if (t.layer && t.visible !== undefined) s.visible[t.layer] = t.visible !== "false" && t.visible !== "0";
        if (t.layer && config.speaker_layers.includes(t.layer) && s.visible[t.layer] === false) s.speaker = "";
    } else if (name === "ch") {
        if (s.page === "back" || s.visible[s.layer] === false) return;
        const text = t.text || "";
        if (config.speaker_layers.includes(s.layer)) { s.speaker += text; return; }
        if (s.choice) { s.choiceText += text; return; }
        if (config.dialogue_layers.length && !config.dialogue_layers.includes(s.layer)) return;
        clearMenu(s); s.text += text;
    } else if (name === "r" && t.eol !== "true") {
        if (s.choice) s.choiceText += "\n";
        else if (!config.speaker_layers.includes(s.layer)) s.text += "\n";
    } else if (name === "link") {
        if (clean(s.text)) publish(s);
        s.choice = true; s.choiceText = "";
    } else if (name === "endlink") {
        s.choices.push(caption(s.choiceText));
        s.choice = false; s.choiceText = "";
    } else if (name === "button" || name === "glink") {
        s.choices.push(caption(t.text || t.caption || ""));
    } else if (["p", "l", "s"].includes(name)) {
        publish(s, name);
    } else if (["er", "cm", "ct"].includes(name)) {
        if (name === "er" && config.speaker_layers.includes(s.layer)) s.speaker = "";
        else { s.text = ""; clearMenu(s); }
    }
}

function acceptZTag(packet) {
    const s = state('mainConductor');
    if (s.storage && (packet.storage !== s.storage || packet.position < s.position)) {
        s.text = ""; s.speaker = ""; s.choice = false; s.choiceText = ""; clearMenu(s);
        if (activeState === s) { activeState = null; send({type:"position_reset"}); }
    }
    s.storage = packet.storage; s.position = packet.position;
    if (packet.layer && packet.tag.tagname === 'current') {
        packet.tag.layer = packet.layer; packet.tag.page = packet.page;
    } else if (packet.layer) {
        s.layer = packet.layer; s.page = packet.page; s.visible[s.layer] = packet.visible;
    }
    if (packet.tag.tagname === 'ch') s.drawn = true;
    accept(s, packet.tag);
}

function resetZPosition() {
    const current = states.get('mainConductor');
    states.delete('mainConductor');
    if (activeState === current) activeState = null;
    send({type:'position_reset', reason:'load'});
}

function prologue(address) {
    const start = address.sub(4096).compare(image.base) < 0 ? image.base : address.sub(4096);
    const hits = Memory.scanSync(start, address.sub(start).toUInt32(), "55 8b ec");
    if (!hits.length) throw new Error("Unsupported KAG function entry");
    return hits[hits.length - 1].address;
}
function parserEntry(boundary) {
    const skip = prologue(boundary), callers = [];
    for (const range of image.enumerateRanges("r-x")) {
        const data = new Uint8Array(range.base.readByteArray(range.size));
        for (let i = 0; i + 5 <= data.length; ++i) {
            if (data[i] !== 0xe8) continue;
            const displacement = data[i+1] | data[i+2]<<8 | data[i+3]<<16 | data[i+4]<<24;
            const address = range.base.add(i);
            if (address.add(5).add(displacement).equals(skip)) callers.push(prologue(address));
        }
    }
    if (callers.length !== 1) throw new Error("No unique KAG tag reader");
    return callers[0];
}
try {
    if (Process.arch !== "ia32" && !(kiriZ && Process.arch === "x64"))
        throw new Error("Unsupported KiriKiri player architecture");
    if (!kiriZ) {
    const hits = [];
    for (const range of image.enumerateRanges("r-x")) hits.push(...Memory.scanSync(range.base, range.size, pattern));
    if (hits.length !== 1) throw new Error("No unique KAG parser boundary (" + hits.length + " matches)");
    listeners.push(Interceptor.attach(parserEntry(hits[0].address), {
        onEnter() { this.parser = this.context.eax; },
        onLeave(result) {
            if (result.isNull()) return;
            try {
                const parser = this.parser, s = state(parser);
                s.parser = parser;
                const storage = variantString(parser.add(0x6c).readPointer());
                const position = parser.add(0x74).readU32();
                if (s.storage && (s.storage !== storage || position < s.position)) {
                    s.text = ""; s.speaker = ""; s.choice = false; s.choiceText = ""; clearMenu(s);
                    // Independent KAG parsers also drive looping animations.
                    // Only the parser owning the published page invalidates it.
                    if (activeState === s) { activeState = null; send({type:"position_reset"}); }
                }
                s.storage = storage; s.position = position;
                accept(s, dictionary(result));
            } catch (e) {
                if (!error) { error = String(e); send({type:"bridge_error", message:error}); }
            }
        }
    }));
    // Cached glyphs can bypass GDI; resolved foreground ch tags are authoritative.
    const gdi = Process.getModuleByName("gdi32.dll");
    listeners.push(Interceptor.attach(gdi.getExportByName("GetTextExtentPoint32W"), {
        onEnter(args) {
            if (this.returnAddress.compare(image.base) < 0 || this.returnAddress.compare(image.base.add(image.size)) >= 0) return;
            try {
                const value = args[1].readUtf16String(args[2].toInt32());
                for (const s of states.values()) if (value && s.text.includes(value)) s.drawn = true;
            } catch (e) {}
        }
    }));
    hooked = true; send({type:"hook_ready"});
    }
} catch (e) { error = String(e); }
rpc.exports = {
    status() { return {loaded:!kiriZ || hooked || Boolean(error), hooked, error, parsed_pages:parsedPages, rendered_pages:renderedPages}; },
    shutdown() { listeners.forEach(l=>l.detach()); states.clear(); activeState = null; }
};
