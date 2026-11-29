"use strict";

// SDL 1.2 surface layout and retained text-layer bindings for the verified
// x86 ONScripter player. Its script, cursor, wait controls and choices stay native.
globalThis.RenpyLensOnscripterPresentation = function (player, sdl, ttf, confirmed, rejected) {
    const bind = (module, name, result, args) =>
        new NativeFunction(module.getExportByName(name), result, args, 'mscdecl');
    const lock = bind(sdl, 'SDL_LockSurface', 'int', ['pointer']);
    const unlock = bind(sdl, 'SDL_UnlockSurface', 'void', ['pointer']);
    const pushEvent = bind(sdl, 'SDL_PushEvent', 'int', ['pointer']);
    const free = bind(sdl, 'SDL_FreeSurface', 'void', ['pointer']);
    const openFont = bind(ttf, 'TTF_OpenFontIndex', 'pointer', ['pointer', 'int', 'long']);
    const closeFont = bind(ttf, 'TTF_CloseFont', 'void', ['pointer']);
    const fontStyle = bind(ttf, 'TTF_FontFaceStyleName', 'pointer', ['pointer']);
    const fontHeight = bind(ttf, 'TTF_FontHeight', 'int', ['pointer']);
    const fontLineSkip = bind(ttf, 'TTF_FontLineSkip', 'int', ['pointer']);
    const sizeText = bind(ttf, 'TTF_SizeUTF8', 'int', ['pointer', 'pointer', 'pointer', 'pointer']);
    const renderText = bind(ttf, 'TTF_RenderUTF8_Blended', 'pointer', ['pointer', 'pointer', 'uint']);
    const flush = new NativeFunction(player.base.add(0x9f70), 'void', ['pointer', 'pointer', 'int'], 'thiscall');
    const familyName = globalThis.RenpyLensSdlTypeface(ttf);
    const requests = [];
    let mode = 'overlay', page = null, ownerThread = null, ready = false, busy = false, version = 0;

    function surface(pointer) {
        if (pointer.isNull()) return null;
        const format = pointer.add(4).readPointer();
        const width = pointer.add(8).readS32(), height = pointer.add(12).readS32();
        const pitch = pointer.add(16).readU16(), pixels = pointer.add(20).readPointer();
        if (width < 1 || height < 1 || width > 4096 || height > 4096 || pitch < width * 4 || pitch % 4 !== 0 ||
                pixels.isNull() || format.isNull() || format.add(4).readU8() !== 32 ||
                format.add(16).readU32() !== 0x00ff0000 || format.add(20).readU32() !== 0x0000ff00 ||
                format.add(24).readU32() !== 0x000000ff || format.add(28).readU32() !== 0xff000000) return null;
        return {pointer, pixels, width, height, pitch};
    }
    function locked(pointer, operation) {
        if (lock(pointer) !== 0) throw Error('ONScripter could not lock the text surface');
        try {
            const view = surface(pointer);
            if (!view) throw Error('The ONScripter text surface changed format');
            return operation(view);
        } finally { unlock(pointer); }
    }
    function refresh(record) {
        const {x, y, width, height} = record.bounds;
        const rect = Memory.alloc(8); // SDL 1.2 SDL_Rect
        rect.writeS16(x); rect.add(2).writeS16(y);
        rect.add(4).writeU16(width); rect.add(6).writeU16(height);
        // Background, text window and text. The engine composites its planes.
        flush(record.owner, rect, 1 | 4 | 8);
    }
    function textProgress(record) {
        const native = record.owner.add(0x2bc).readPointer();
        if (!native.equals(record.nativePage)) return -1;
        const count = native.add(0x14).readS32();
        if (count < 0 || count > record.source.length) return -1;
        if (!count) return 0;
        const bytes = new Uint8Array(native.add(8).readPointer().readByteArray(count));
        return bytes.every((value, index) => value === record.source.charCodeAt(index)) ? count : -1;
    }
    function currentText(record) { return textProgress(record) === record.source.length; }
    function snapshot() {
        if (!ready) return;
        const units = page?.complete && !page.failed ? [{
            id: 'onscripter:dialogue', revision: page.visit, source: page.source, role: 'dialogue',
            typography: page.family ? {font: {id:'sdl_ttf:' + page.family, family:page.family, style:page.style}} : undefined,
        }] : [];
        send({type:'presentation_snapshot', version:++version, visit:page?.visit,
            units, overlay_required:!units.length});
    }
    function observe(owner, thread, stack, visit, source, originalFont) {
        // drawGlyph's verified ttf call records the owner and receives the
        // retained cache surface independently of the accumulation surface.
        if (!source || !stack.add(0x3c).readPointer().equals(owner)) return;
        const info = stack.add(0x64).readPointer(), layer = stack.add(0x78).readPointer();
        const view = surface(layer);
        if (!view || !(layer.readU32() & 0x10000) || layer.equals(owner.add(0xba4).readPointer())) return;
        const x = info.add(0x18).readS32(), y = info.add(0x1c).readS32();
        // The configured text grid can extend beyond the native visible layer.
        const width = Math.min(view.width-x, info.add(0x20).readS32() * info.add(0x30).readS32());
        const height = Math.min(view.height-y, info.add(0x24).readS32() * info.add(0x34).readS32());
        const size = info.add(0x14).readS32(), lineHeight = info.add(0x34).readS32();
        if (x < 0 || y < 0 || width < 1 || height < 1 ||
                size < 8 || size > 160 || lineHeight < size) return;
        const nativePage = owner.add(0x2bc).readPointer();
        if (nativePage.isNull()) return;
        const style = fontStyle(originalFont);
        const shadow = info.add(0x3d).readU8() ? [owner.add(0x428).readS32(), owner.add(0x42c).readS32()] : [0,0];
        page = {owner, nativePage, layer, visit, source, bounds:{x,y,width,height}, size, lineHeight,
            family:familyName(originalFont), style:style.isNull() ? '' : style.readUtf8String(),
            color: info.add(4).readU8() | (info.add(5).readU8() << 8) | (info.add(6).readU8() << 16),
            shadow: shadow.every(value => value >= 0 && value <= 8) ? shadow : [0,0],
            complete:false, drawn:0, lastProgress:Date.now(), pixelIdentity:view.pixels};
        ownerThread = thread;
        return true;
    }
    function textPixels(record, bytes, expected) {
        return locked(record.layer, view => {
            if (!view.pixels.equals(record.pixelIdentity)) throw Error('The native text bitmap changed');
            const {x,y,width,height} = record.bounds;
            if (x+width > view.width || y+height > view.height) throw Error('The native text window moved');
            const rowBytes = width*4, previous = new Uint8Array(rowBytes*height);
            const start = view.pixels.add(y*view.pitch+x*4);
            for (let row=0; row<height; row++)
                previous.set(new Uint8Array(start.add(row*view.pitch).readByteArray(rowBytes)),row*rowBytes);
            if (!bytes) return previous.buffer;
            if (Checksum.compute('sha256', previous.buffer) !== expected) return false;
            const next = new Uint8Array(bytes);
            for (let row=0; row<height; row++)
                start.add(row*view.pitch).writeByteArray(next.subarray(row*rowBytes,(row+1)*rowBytes));
            if (!record.original) record.original = previous.buffer;
            return true;
        });
    }
    function restore(repaint) {
        if (!page?.original) return;
        const restored = textPixels(page, page.original, page.applied);
        page.original = page.applied = null;
        if (restored && repaint && currentText(page)) refresh(page);
    }
    function invalidate(repaint) {
        if (!page) return;
        if (!page.complete) rejected(page.visit);
        restore(repaint);
        page = null;
        snapshot();
    }
    function wrap(font, text, width) {
        const lines = [], advance = Memory.alloc(4), height = Memory.alloc(4);
        for (const paragraph of text.split('\n')) {
            let line = '';
            for (const char of paragraph) {
                const candidate = line + char;
                if (sizeText(font, Memory.allocUtf8String(candidate), advance, height) !== 0)
                    throw Error('ONScripter could not measure the translation');
                if (advance.readS32() <= width) { line = candidate; continue; }
                if (!line) return null;
                const boundary = line.lastIndexOf(' ');
                if (boundary > 0 && /^[\x20-\x7e]+$/.test(candidate)) {
                    lines.push(line.slice(0, boundary));
                    line = line.slice(boundary + 1);
                } else if (line.length > 1 && (/[、。，．？！：；）］｝〉》」』】]/u.test(char) ||
                        /[（［｛〈《「『【]$/u.test(line))) {
                    lines.push(line.slice(0, -1));
                    line = line.slice(-1);
                } else {
                    lines.push(line);
                    line = '';
                }
                if (sizeText(font, Memory.allocUtf8String(line + char), advance, height) !== 0 ||
                        advance.readS32() > width) return null;
                line += char;
            }
            lines.push(line);
        }
        return lines;
    }
    function translationPixels(record, update) {
        const text = update.translation;
        if (!text || text.length > 2048) throw Error('The complete translation cannot fit this native page');
        const face = update.native_font;
        if (!face) throw Error('No single SDL font covers the complete translation');
        const view = surface(record.layer);
        if (!view || !view.pixels.equals(record.pixelIdentity)) throw Error('The native text bitmap changed');
        const {width,height} = record.bounds, [dx,dy] = record.shadow;
        for (let size = record.size; size >= Math.max(8, Math.floor(record.size * .6)); size--) {
            const font = openFont(Memory.allocUtf8String(face.path), size, face.face);
            if (font.isNull()) throw Error('ONScripter could not open the translation font');
            try {
                const lines = wrap(font, text, width - dx);
                const stride = Math.max(fontLineSkip(font), Math.round(record.lineHeight * size / record.size));
                if (!lines || !stride || (lines.length - 1) * stride + fontHeight(font) + dy > height) continue;
                const image = new Uint32Array(width * height);
                for (let row = 0; row < lines.length; row++) {
                    if (!lines[row]) continue;
                    const ink = renderText(font, Memory.allocUtf8String(lines[row]), record.color);
                    if (ink.isNull()) throw Error('ONScripter could not render the translation');
                    try {
                        const glyph = surface(ink), top = row * stride;
                        if (!glyph || glyph.width + dx > width || top + glyph.height + dy > height)
                            throw Error('The font ink exceeds the native text window');
                        const pixels = new Uint32Array(glyph.pixels.readByteArray(glyph.pitch * glyph.height));
                        if (dx || dy) for (let iy = 0; iy < glyph.height; iy++) for (let ix = 0; ix < glyph.width; ix++) {
                            const off = (top + dy + iy) * width + dx + ix;
                            image[off] = pixels[iy * (glyph.pitch / 4) + ix] & 0xff000000;
                        }
                        for (let iy = 0; iy < glyph.height; iy++) for (let ix = 0; ix < glyph.width; ix++) {
                            const color = pixels[iy * (glyph.pitch / 4) + ix];
                            if (color >>> 24) image[(top + iy) * width + ix] = color;
                        }
                    } finally { free(ink); }
                }
                return image.buffer;
            } finally { closeFont(font); }
        }
        throw Error('The complete translation cannot fit this native page');
    }
    function command(message) {
        const applied = [];
        let error = '';
        try {
            if (message.action === 'mode') {
                if (message.mode !== 'overlay' && message.mode !== 'embedded') throw Error('Unknown presentation mode');
                if (message.mode === 'overlay') restore(true);
                mode = message.mode;
                snapshot();
            } else if (message.action === 'snapshot') snapshot();
            else if (message.action === 'clear' || message.action === 'invalidate_ui') {
                restore(true);
                if (page) page.failed = false;
                snapshot();
            } else if (message.action === 'apply' && mode === 'embedded') {
                const unit = message.units.find(item => page?.complete && item.id === 'onscripter:dialogue' &&
                    item.revision === page.visit && item.source === page.source);
                if (unit && currentText(page)) {
                    const pixels = translationPixels(page, unit);
                    if (!textPixels(page, pixels, page.applied || page.sourcePixels)) throw Error('The native text layer changed');
                    page.applied = Checksum.compute('sha256', pixels);
                    page.failed = false;
                    refresh(page);
                    applied.push(unit.id);
                }
            }
        } catch (failure) {
            error = String(failure);
            if (page && message.action === 'apply') {
                try { restore(true); }
                catch (restoreError) { error += ' / ' + String(restoreError); }
                page.failed = true;
                snapshot();
            }
        }
        send({type:'presentation_result', request_id:message.request_id, mode, error, applied_unit_ids:applied});
        message.finish?.(error);
    }
    return {
        observe, invalidate,
        retainsPage(thread, visit) {
            // Some scripts perform the native wait inside textgosub. Keep only
            // the exact displayed page when its dispatcher enters the helper.
            return thread === ownerThread && page?.visit === visit && currentText(page);
        },
        enqueue(message) { requests.push(message); },
        poll(thread) {
            if (thread !== ownerThread || busy) return;
            busy = true;
            try {
                if (page) {
                    const count = textProgress(page);
                    if (count < 0 || count < page.drawn) invalidate(false);
                    else if (!page.complete) {
                        if (count !== page.drawn) {
                            page.drawn = count;
                            page.lastProgress = Date.now();
                        }
                        if (count === page.source.length) {
                            page.sourcePixels = Checksum.compute('sha256', textPixels(page));
                            page.complete = true;
                            confirmed(page.visit);
                            if (!ready) { ready = true; send({type:'presentation_ready', overlay_required:true}); }
                            snapshot();
                        } else if (Date.now()-page.lastProgress > 2000) invalidate(false);
                    }
                }
                while (requests.length) command(requests.shift());
            } finally { busy = false; }
        },
        changed(surfacePointer, rect) {
            if (busy || !page?.layer.equals(surfacePointer)) return;
            if (rect && !rect.isNull()) {
                const x=rect.readS16(), y=rect.add(2).readS16();
                const w=rect.add(4).readU16(), h=rect.add(6).readU16();
                const bounds=page.bounds;
                if (x+w <= bounds.x || y+h <= bounds.y ||
                        x >= bounds.x+bounds.width || y >= bounds.y+bounds.height) return;
            }
            invalidate(false);
        },
        wakeEventLoop() {
            const event = Memory.alloc(20); // SDL 1.2 x86 SDL_Event
            event.writeByteArray(new Uint8Array(20));
            event.writeU8(17); // SDL_VIDEOEXPOSE redraws without advancing the script.
            pushEvent(event);
        },
        shutdown() {
            requests.length = 0;
            if (!page?.original) return Promise.resolve();
            return new Promise((resolve,reject) => {
                const timeout = setTimeout(() => reject(Error('ONScripter did not restore its text layer')), 3000);
                requests.push({action:'mode', mode:'overlay', finish(error) {
                    clearTimeout(timeout);
                    setImmediate(() => error ? reject(Error(error)) : resolve());
                }});
            });
        },
    };
};
