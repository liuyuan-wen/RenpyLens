"use strict";

// Native callbacks copy their arguments before entering this assembler. Each
// publication is the accumulated visit, never just the latest character batch.
class NativeTextStream {
    constructor({emit, schedule = setTimeout, cancel = clearTimeout, interval = 300}) {
        this.emit = emit; this.schedule = schedule; this.cancel = cancel;
        this.interval = interval; this.chunks = []; this.visit = 1;
        this.generation = 0; this.timer = null; this.closed = false; this.dirty = false;
    }
    push(key, value) {
        if (this.closed) return;
        let chunk;
        if (typeof value.text === "string" && value.text.length)
            chunk = {key:String(key), text:value.text};
        else if (Array.isArray(value.bytes) && value.bytes.length)
            chunk = {key:String(key), bytes:value.bytes.slice(), encoding:value.encoding};
        else return;
        if (value.font_family) chunk.font_family = value.font_family;
        this.chunks.push(chunk); this.dirty = true;
        if (this.timer === null) {
            const generation = this.generation;
            this.timer = this.schedule(() => {
                if (!this.closed && generation === this.generation) this.flush();
            }, this.interval);
        }
    }
    flush() {
        if (this.closed) return;
        ++this.generation;
        if (this.timer !== null) this.cancel(this.timer);
        this.timer = null;
        if (!this.dirty) return;
        this.dirty = false;
        this.emit({type:"text_stream", visit:"stream/" + this.visit,
            chunks:this.chunks.map(chunk => chunk.bytes ? {...chunk, bytes:chunk.bytes.slice()} : {...chunk})});
    }
    discard() {
        ++this.generation;
        if (this.timer !== null) this.cancel(this.timer);
        this.timer = null; this.chunks = []; this.dirty = false;
    }
    newVisit() {
        if (this.closed) return;
        this.discard(); ++this.visit;
    }
    close() {
        if (this.closed) return;
        this.closed = true; this.discard();
    }
}

globalThis.NativeTextStream = NativeTextStream;
if (typeof module !== "undefined") module.exports = {NativeTextStream};
