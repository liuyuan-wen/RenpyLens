"use strict";

const sameBytes = (left, right) => left.length === right.length && left.every((byte, index) => byte === right[index]);

// Flushes are snapshots of a native page generation; time never clears rows.
class MajiroPage {
    constructor() { this.generation = 1; this.clearState(); }
    clearState() {
        this.body = []; this.bodyRows = new Map(); this.objects = new Map();
        this.storyAnchor = null; this.storyPosition = null;
    }
    clear() { this.generation++; this.clearState(); }
    drawRow(rows, key, bytes, font_family) {
        const previous = rows.get(key);
        if (font_family === undefined && previous && sameBytes(bytes, previous.bytes))
            font_family = previous.font_family;
        rows.set(key, {bytes:bytes.slice(), font_family});
    }
    drawBody(pageBytes, textBytes, position, font_family) {
        this.body = pageBytes.slice();
        this.drawRow(this.bodyRows, position, textBytes, font_family);
    }
    drawObject(key, bytes, font_family) { this.drawRow(this.objects, key, bytes, font_family); }
    snapshot() {
        const fragments = [...this.bodyRows.values()];
        const joined = fragments.flatMap(row => row.bytes);
        const complete = sameBytes(joined, this.body);
        // Restored pages can redraw the visible rows while the native append
        // buffers are empty. These rows come from the same body renderer.
        const body = complete ? fragments : this.body.length ? [{bytes:this.body}] : fragments;
        return {type: "render_page", visit: "page/" + this.generation,
                lines: [...this.objects.values(), ...body].map(({bytes, font_family}) =>
                    font_family ? {bytes, encoding:"cp932", font_family} : {bytes, encoding:"cp932"}),
                clear: !this.objects.size && !body.length, story_position: this.storyPosition};
    }
}

function startMajiroBridge() {
    const contract = globalThis.RENPYLENS_MAJIRO;
    const image = Process.getModuleByName(contract.module), address = image.base.add(contract.rva);
    const pageAddress = image.base.add(contract.page_buffer_rva);
    const bodyFont = image.base.add(contract.body_font_rva);
    const bodyReturn = image.base.add(contract.body_return_rva);
    const clearAddress = image.base.add(contract.clear_rva);
    let error = "", timer = null, dialogTimer = null, lastPage = null, modalDepth = 0, modalVisit = 0, dialogCodePage = 0;
    let closed = false, epoch = 0, observingTypeface = false;
    const hooks = [], page = new MajiroPage(), renders = new Map();
    function flush(observedEpoch) {
        if (closed || observedEpoch !== epoch) return;
        timer = null;
        if (modalDepth) return;
        const snapshot = page.snapshot();
        const samePage = lastPage && lastPage.visit === snapshot.visit && lastPage.clear === snapshot.clear &&
            lastPage.lines.length === snapshot.lines.length &&
            snapshot.lines.every((row, index) => sameBytes(row.bytes, lastPage.lines[index].bytes));
        const newStoryPosition = snapshot.story_position && snapshot.story_position !== lastPage?.story_position;
        const newTypography = samePage && snapshot.lines.some((row, index) => row.font_family !== lastPage.lines[index].font_family);
        lastPage = snapshot;
        if (!samePage) send(snapshot);
        else {
            if (newTypography) send({...snapshot, type:"render_typography"});
            if (newStoryPosition) send({...snapshot, type:"render_lookahead"});
        }
    }
    function changed() {
        if (closed) return;
        if (timer === null) {
            const observedEpoch = epoch;
            timer = setTimeout(() => flush(observedEpoch), 350);
        }
    }
    function report(e) {
        if (closed) return;
        const value = String(e);
        if (value !== error) { error = value;send({type:"bridge_error",message:"Majiro: " + value}); }
    }
    function bytes(source) {
        const result = [];
        for (let i = 0; i < 32768; i++) {
            const value = source.add(i).readU8();
            if (!value) return result;
            result.push(value);
        }
        throw new Error("Unterminated Majiro display text");
    }
    function validate(pointer, expected) {
        const data = new Uint8Array(pointer.readByteArray(expected.length / 2));
        const actual = Array.from(data, value => value.toString(16).padStart(2, "0")).join("");
        if (actual !== expected) throw new Error("The running Majiro display lifecycle differs from the selected player");
    }
    function validateClear() {
        // The two absolute operands are loader-relocated in ASLR players.
        // Validate their resolved targets instead of comparing preferred VAs.
        if (clearAddress.readU16() !== 0x05c6 || clearAddress.add(6).readU8() !== 0 ||
            clearAddress.add(7).readU16() !== 0x05c6 || clearAddress.add(13).readU8() !== 0 ||
            !clearAddress.add(2).readPointer().equals(pageAddress) ||
            !clearAddress.add(9).readPointer().equals(image.base.add(contract.line_buffer_rva)))
            throw new Error("The running Majiro page-clear targets differ from the selected player");
    }
    function observeStory(assets) {
        // The legacy x86 dispatcher advances the VM PC past the opcode before
        // calling the text/processing handlers. The loader owns each code span.
        const at = rva => image.base.add(rva);
        const vm = at(0x1c5ba4), scripts = at(0xd0fdc);
        function readable(pointer, length) {
            const range = Process.findRangeByAddress(pointer);
            return range?.protection.includes("r") && pointer.add(length).compare(range.base.add(range.size)) <= 0;
        }
        function scopedPC() {
            const frame = vm.readPointer();
            if (!readable(frame, 4)) return null;
            const pc = frame.readPointer();
            let entry = scripts.readPointer();
            for (let i = 0; i < 192 && readable(entry, 0xac); i++, entry = entry.add(0xa8).readPointer()) {
                const start = entry.add(0xa4).readPointer();
                const size = entry.add(0x90).readU32();
                if (pc.compare(start) < 0 || pc.compare(start.add(size)) >= 0) continue;
                const name = new Uint8Array(entry.readByteArray(128));
                const end = name.indexOf(0);
                if (end < 1) return null;
                const asset = String.fromCharCode(...name.subarray(0, end)).toLowerCase();
                return assets[asset] === size ? {start, size, asset, offset:pc.sub(start).toUInt32()} : null;
            }
            return null;
        }
        function isPause(pointer) {
            return pointer.readU32() === 0x00020842 && pointer.add(4).readU16() === 0x70;
        }
        hooks.push(Interceptor.attach(at(0x24a60), {onEnter() {
            if (closed || page.generation < 2 || page.storyAnchor || !this.returnAddress.equals(at(0x16b3f))) return;
            const current = scopedPC();
            if (!current || current.offset < 2 || current.start.add(current.offset - 2).readU16() !== 0x0840) return;
            page.storyAnchor = {...current, offset:current.offset - 2, thread:this.threadId};
        }}));
        hooks.push(Interceptor.attach(at(0x24b90), {onEnter() {
            const first = page.storyAnchor;
            if (closed || first?.thread !== this.threadId || page.storyPosition ||
                !this.returnAddress.equals(at(0x16b48))) return;
            const current = scopedPC();
            if (!current || current.asset !== first.asset || !current.start.equals(first.start) ||
                current.offset <= first.offset || current.offset > first.offset + 2042) return;
            const start = first.start.add(first.offset), pause = current.offset - first.offset;
            const limit = Math.min(2048, first.size - first.offset);
            if (pause + 6 > limit || !readable(start, limit) || !isPause(start.add(pause))) return;
            const checksums = {};
            let seen = 0;
            // Match only bounded ranges of an asset whose on-disk script is
            // plaintext. The host confirms the exact range through each page.
            for (let cursor = pause; cursor + 6 <= limit && seen < 12; cursor++) {
                if (!isPause(start.add(cursor))) continue;
                const length = cursor + 6;
                checksums[length] = Checksum.compute("sha256", start.readByteArray(length));
                seen++;
            }
            page.storyPosition = {asset:first.asset, size:first.size, offset:first.offset,
                pause:current.offset, checksums};
            changed();
        }}));
    }
    function observeTypeface() {
        const gdi = Process.findModuleByName("gdi32.dll");
        if (!gdi) return;
        const typeface = globalThis.RenpyLensGdiTypeface(gdi);
        const selected = new NativeFunction(gdi.getExportByName("GetCurrentObject"), "pointer",
            ["pointer", "uint"], "stdcall");
        hooks.push(Interceptor.attach(gdi.getExportByName("TextOutA"), {onEnter(args) {
            const render = renders.get(this.threadId);
            if (closed || !render) return;
            try {
                const font = selected(args[0], 6);  // OBJ_FONT
                const key = String(font);
                if (!render.faces.has(key)) render.faces.set(key, font.isNull() ? "" : typeface(args[0]));
            } catch (_) { render.faces.set("", ""); }
        }}));
        observingTypeface = true;
    }
    function observeDialogs() {
        const user = Process.getModuleByName("user32.dll"), kernel = Process.getModuleByName("kernel32.dll");
        const wide = new NativeFunction(kernel.getExportByName("MultiByteToWideChar"),"int",
            ["uint","uint","pointer","int","pointer","int"],"stdcall");
        const ansi = new NativeFunction(kernel.getExportByName("WideCharToMultiByte"),"int",
            ["uint","uint","pointer","int","pointer","int","pointer","pointer"],"stdcall");
        const acp = new NativeFunction(kernel.getExportByName("GetACP"),"uint",[],"stdcall")();
        const heap = new NativeFunction(kernel.getExportByName("GetProcessHeap"),"pointer",[],"stdcall")();
        const allocate = new NativeFunction(kernel.getExportByName("HeapAlloc"),"pointer",["pointer","uint","uint"],"stdcall");
        const free = new NativeFunction(kernel.getExportByName("HeapFree"),"bool",["pointer","uint","pointer"],"stdcall");
        const enumerate = new NativeFunction(user.getExportByName("EnumThreadWindows"),"bool",["uint","pointer","pointer"],"stdcall");
        const window = new NativeFunction(user.getExportByName("IsWindow"),"bool",["pointer"],"stdcall");
        const owner = new NativeFunction(user.getExportByName("GetWindow"),"pointer",["pointer","uint"],"stdcall");
        const className = new NativeFunction(user.getExportByName("GetClassNameW"),"int",["pointer","pointer","int"],"stdcall");
        const caption = new NativeFunction(user.getExportByName("GetWindowTextW"),"int",["pointer","pointer","int"],"stdcall");
        const dialogs = [];
        const buffer = Memory.alloc(2048);
        function string(api, handle) { const length = api(handle,buffer,1024);return buffer.readUtf16String(length); }
        function release(record) { for (const address of record.keep) free(heap,0,address);record.keep.length = 0; }
        function observeClosedDialogs(observedEpoch) {
            if (closed || observedEpoch !== epoch) return;
            try {
                for (let i = dialogs.length - 1; i >= 0; i--) {
                    const record = dialogs[i];
                    if (record.window === null) {
                        const candidates = [];
                        const callback = new NativeCallback(handle => {
                            if (closed) return 0;
                            if (string(className,handle) === "#32770" && owner(handle,4).equals(record.owner) &&
                                string(caption,handle) === record.caption && !dialogs.some(other => other.window && other.window.equals(handle)))
                                candidates.push(handle);
                            return 1;
                        },"bool",["pointer","pointer"],"stdcall");
                        enumerate(record.thread,callback,ptr(0));
                        if (candidates.length === 1) record.window = candidates[0];
                        else if (candidates.length > 1) throw new Error("Ambiguous native dialog lifetime");
                    } else if (!window(record.window)) {
                        release(record);dialogs.splice(i,1);modalDepth--;lastPage = null;changed();
                    }
                }
            } catch(e) { report(e); }
        }
        dialogCodePage = acp;
        function converted(source, keep) {
            if (source.isNull()) return {text: "", address: source};
            const raw = bytes(source), length = raw.length;
            if (!length) return {text: "", address: source};
            const count = wide(932,8,source,length,ptr(0),0);
            if (!count) throw new Error("Invalid CP932 system-dialog text");
            const unicode = Memory.alloc((count+1)*2);
            if (wide(932,8,source,length,unicode,count) !== count) throw new Error("Cannot decode system-dialog text");
            unicode.add(count*2).writeU16(0);
            const text = unicode.readUtf16String(count);
            if (acp === 932) return {text,address:source};
            const used = Memory.alloc(4);used.writeU32(0);
            const utf8 = acp === 65001, flags = utf8 ? 0 : 0x400;
            const usedPointer = utf8 ? ptr(0) : used;
            const needed = ansi(acp,flags,unicode,count,ptr(0),0,ptr(0),usedPointer);
            if (!needed || used.readU32()) throw new Error("The system code page cannot display the CP932 dialog losslessly");
            // Native heap storage remains valid if the observer disconnects
            // while MessageBoxA is still using its arguments.
            const target = allocate(heap,0,needed+1);
            if (target.isNull()) throw new Error("Cannot allocate native dialog text");
            keep.push(target);
            used.writeU32(0);
            if (ansi(acp,flags,unicode,count,target,needed,ptr(0),usedPointer) !== needed || used.readU32())
                throw new Error("Lossless system-dialog conversion failed");
            target.add(needed).writeU8(0);
            return {text,address:target};
        }
        const messageBox = user.getExportByName("MessageBoxA");
        for (const probe of contract.dialog_probes || []) {
            const getter = image.base.add(probe.rva), ownerAddress = image.base.add(probe.owner_rva);
            const iat = image.base.add(probe.iat_rva);
            if (getter.readU8() !== 0xa1 || getter.add(5).readU8() !== 0xc3 ||
                !getter.add(1).readPointer().equals(ownerAddress) || !iat.readPointer().equals(messageBox))
                throw new Error("The running Majiro dialog-argument contract differs from the selected player");
            hooks.push(Interceptor.attach(getter,{
            onEnter(args) {
                if (closed) return;
                // This no-argument accessor returns HWND in EAX; the next
                // instructions push that result then call MessageBoxA. Its
                // caller has already pushed text/caption/style below our own
                // return address. No blocking API is intercepted.
                const after = this.returnAddress;
                if (after.readU8() !== 0x50 || after.add(1).readU16() !== 0x15ff ||
                    !after.add(3).readPointer().equals(iat)) return;
                const record = {keep:[],thread:this.threadId,owner:ownerAddress.readPointer(),window:null};
                let text, caption;
                try {
                    text = converted(args[0],record.keep);caption = converted(args[1],record.keep);
                } catch(e) { release(record);report(e);return; }
                args[0] = text.address;args[1] = caption.address;
                record.caption = caption.text;dialogs.push(record);modalDepth++;
                send({type:"dialogue",text:text.text,speaker:"",choices:[],screen_text:true,visit:"modal/" + ++modalVisit});
            },
            }));
        }
        // No return callback is retained across this blocking native API.
        // Unobserved/active arguments deliberately live until player exit if
        // the bridge is unloaded; freeing them on disconnect would be unsafe.
        const observedEpoch = epoch;
        dialogTimer = setInterval(() => observeClosedDialogs(observedEpoch),100);
    }
    try {
        validate(address,contract.entry_bytes);validateClear();
        hooks.push(Interceptor.attach(clearAddress,{onEnter() { if (closed) return;page.clear();changed(); }}));
        hooks.push(Interceptor.attach(address,{onEnter(args) {
            if (closed) return;
            try {
                const source = args[contract.text_argument];
                if (source.isNull()) return;
                const text = bytes(source);
                if (!text.length) return;
                const font = args[0], surface = args[1];
                const position = font.add(0x48).readS32() + ":" + font.add(0x4c).readS32();
                const body = font.equals(bodyFont) && this.returnAddress.equals(bodyReturn);
                this.render = {position, text, body, pageBytes:body ? bytes(pageAddress) : null,
                    key:String(font) + "/" + surface + "/" + position, generation:page.generation, faces:new Map()};
                this.prior = renders.get(this.threadId);
                renders.set(this.threadId,this.render);
                if (!observingTypeface) observeTypeface();
            } catch(e) { report(e); }
        },onLeave() {
            const render = this.render;
            if (closed || !render) return;
            if (this.prior) renders.set(this.threadId,this.prior);
            else renders.delete(this.threadId);
            if (render.generation !== page.generation) return;
            const faces = new Set(render.faces.values());
            const family = faces.size === 1 ? faces.values().next().value : faces.size ? "" : undefined;
            if (render.body) page.drawBody(render.pageBytes,render.text,render.position,family);
            else page.drawObject(render.key,render.text,family);
            changed();
        }}));
        if (contract.story_assets) observeStory(contract.story_assets);
        observeDialogs();send({type:"hook_ready"});
    } catch(e) { report(e); }
    rpc.exports = {
        status() { return {loaded:true,hooked:hooks.length > 0,error,renderer:String(address),page:page.generation,modalDepth,dialogCodePage}; },
        configureprefetch() { return true; }, // The host applies the current limit to the verified route.
        shutdown() {
            if (closed) return;
            closed = true;epoch++;
            if (timer !== null) clearTimeout(timer);
            if (dialogTimer !== null) clearInterval(dialogTimer);
            timer = null;dialogTimer = null;
            for (const hook of hooks) hook.detach();hooks.length = 0;renders.clear();page.clearState();
        },
    };
}

if (typeof module !== "undefined" && module.exports) module.exports = {MajiroPage};
else startMajiroBridge();
