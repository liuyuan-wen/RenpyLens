"use strict";

// x86 thiscall: name and complete dialogue are stack arguments 3 and 4.
// Localized printEx wrappers call one another. Keep one frame per thread so
// only the outer call produces a line, using the inner language's code page.
const signature = "@RetouchPrintManager@@QAEXHHPBD0KK0@Z";
const frames = new Map();
const captureHooks = [];
let loaded = false;
let hooked = false;
let capturedCurrent = false;

function readBytes(address) {
    if (address.isNull()) return [];
    const bytes = [];
    for (let index = 0; index < 65536; index++) {
        const value = address.add(index).readU8();
        if (value === 0) return bytes;
        bytes.push(value);
    }
    throw new Error("Retouch text exceeds 64 KiB");
}

const observer = Process.attachModuleObserver({
    onAdded(module) {
        if (module.name.toLowerCase() !== "resident.dll") return;
        loaded = true;
        if (Process.arch !== "ia32") {
            send({type: "bridge_error", message: "Unsupported Retouch architecture"});
            return;
        }
        for (const entry of module.enumerateExports()) {
            const match = /^\?printEx(?:_(jp|cns|cnt|en))?/.exec(entry.name);
            if (!match || entry.name !== match[0] + signature) continue;
            captureHooks.push(Interceptor.attach(entry.address, {
                onEnter(args) {
                    const thread = this.threadId;
                    let frame = frames.get(thread);
                    if (!frame) {
                        frame = {depth: 0, language: "", speaker: [], text: []};
                        frames.set(thread, frame);
                        try {
                            frame.speaker = readBytes(args[2]);
                            frame.text = readBytes(args[3]);
                        } catch (error) {
                            send({type: "bridge_error", message: String(error)});
                        }
                    }
                    frame.depth++;
                    if (match[1]) frame.language = match[1];
                },
                onLeave() {
                    const frame = frames.get(this.threadId);
                    if (--frame.depth !== 0) return;
                    frames.delete(this.threadId);
                    if (frame.text.length) {
                        capturedCurrent = true;
                        send({type: "dialogue", language: frame.language,
                              speaker: frame.speaker, text: frame.text});
                    }
                },
            }));
            hooked = true;
        }
        if (hooked) send({type: "hook_ready"});
        else send({type: "bridge_error", message: "No supported Retouch dialogue export"});
    },
});

rpc.exports = {
    status() { return {loaded, hooked}; },
    shutdown() {
        observer.detach();
        for (const hook of captureHooks) hook.detach();
        captureHooks.length = 0;
        frames.clear();
        hooked = false;
        return true;
    },
};
