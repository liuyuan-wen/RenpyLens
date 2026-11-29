"use strict";

// Framework adapters feed one event assembler. The fallback observes visible
// Unity UI/TMP components, including games with their own dialogue framework.
// Only copied strings cross a timer boundary; never retain unrooted Mono objects.
function cleanText(value) {
    return String(value || "").replace(/\r\n?/g, "\n")
        .replace(/<br\s*\/?>/gi, "\n")
        .replace(/<\/?(?:b|i|u|s|color|size|font|font-weight|material|align|alpha|cspace|line-height|line-indent|indent|link|margin|mark|mspace|nobr|noparse|page|pos|rotate|space|sprite|style|sub|sup|voffset|width)(?:\s[^>]*|=[^>]*|\/?)>/gi, "")
        .trim();
}

// A whitespace-only caption is a real layout choice, unlike an absent image caption.
function choiceCaption(value) {
    if (value === null || value === undefined) return "";
    const raw = String(value);
    return raw && !raw.trim() ? raw : cleanText(raw);
}

// WorldToViewportPoint uses the camera's real near/far planes. Orthographic
// UI cameras may include negative depth, and edge-crossing widgets still draw.
function viewportIntersects(points, near, far) {
    if (points.length !== 4 || !Number.isFinite(near) || !Number.isFinite(far) || near > far ||
        points.some(p => p.length !== 3 || p.some(v => !Number.isFinite(v)))) return false;
    const axis = i => points.map(p => p[i]);
    return Math.max(...axis(0)) > 0 && Math.min(...axis(0)) < 1 &&
        Math.max(...axis(1)) > 0 && Math.min(...axis(1)) < 1 &&
        Math.max(...axis(2)) >= near && Math.min(...axis(2)) <= far;
}

class TextEvents {
    constructor(emit, schedule, cancel, now = Date.now, requestObservation = null) {
        this.emit = emit; this.schedule = schedule; this.cancel = cancel;
        this.now = now; this.requestObservation = requestObservation;
        this.pending = new Map(); this.last = new Map(); this.choices = new Map();
        this.current = {text: "", speaker: ""};
        this.semantic = false; this.timer = null; this.choiceOnlyPublished = false;
        this.visit = 0;
        this.visiblePage = null; this.visibleSignature = ""; this.visibleGeneration = 0;
        this.visibleMembers = new Map(); this.visibleConfirmation = null;
        this.visiblePublished = []; this.visibleEmptySince = 0; this.visibleEmptyVersion = 0;
    }
    later() {
        if (this.timer !== null) this.cancel(this.timer);
        this.timer = this.schedule(() => this.flush(), 350);
    }
    generic(key, value) {
        if (this.semantic) return;
        const text = cleanText(value);
        if (this.last.get(key) === text) return;
        this.last.delete(key); this.last.set(key, text);
        // Components can be created for every message in a long conversation.
        if (this.last.size > 2048) this.last.delete(this.last.keys().next().value);
        if (text) this.pending.set(key, {text, changed: this.now()});
        else this.pending.delete(key);
        if (this.timer === null) this.timer = this.schedule(() => this.flush(), 350);
    }
    visibleSnapshot(entries, confirmation = null) {
        if (this.semantic) return;
        const page = entries.map(([key, text]) => [String(key), cleanText(text)])
            .filter(([, text]) => text);
        const members = new Map();
        for (const [key, text] of page) {
            const previous = this.visibleMembers.get(key);
            members.set(key, previous?.text === text ? previous :
                {text, changed:this.now(), version:++this.visibleGeneration, confirmed:false});
        }
        if (!page.length && (!this.visiblePage || this.visiblePage.page.length)) {
            this.visibleEmptySince = this.now(); this.visibleEmptyVersion = ++this.visibleGeneration;
            // Even an observed short absence gives equal-text reentry a fresh
            // confirmation. A transient, unconfirmed replacement is not a page.
            this.visibleSignature = "";
        }
        this.visibleMembers = members; this.visiblePage = {page}; this.pending.clear();
        const request = this.visibleConfirmation;
        if (request && confirmation === request.id) {
            for (const [key, version] of request.versions) {
                const member = members.get(key);
                if (member?.version === version && this.now() - member.changed >= 350) member.confirmed = true;
            }
            if (!page.length && request.empty === this.visibleEmptyVersion) this.publishVisiblePage([]);
            this.visibleConfirmation = null;
        }
        const confirmed = page.filter(([key]) => members.get(key).confirmed);
        // Every entry comes from this render. An old version never fills a gap
        // left by a changed/removed component, even while its replacement settles.
        if (confirmed.length) this.publishVisiblePage(confirmed);
        this.scheduleVisible();
    }
    scheduleVisible() {
        if (this.timer !== null) return;
        const waits = [...this.visibleMembers.values()].filter(member => !member.confirmed)
            .map(member => 350 - (this.now() - member.changed));
        if (!this.visiblePage.page.length && this.visibleSignature !== "[]")
            waits.push(350 - (this.now() - this.visibleEmptySince));
        if (waits.length) this.timer = this.schedule(() => this.flush(), Math.max(0, Math.min(...waits)));
    }
    dialogue(value, speaker, metadata = {}) {
        const text = cleanText(value);
        if (!text) return;
        this.semantic = true; this.pending.clear(); this.choices.clear();
        this.visiblePage = null; this.visibleSignature = ""; this.visibleGeneration++;
        this.visibleMembers.clear(); this.visibleConfirmation = null; this.visiblePublished = [];
        if (this.timer !== null) { this.cancel(this.timer); this.timer = null; }
        this.choiceOnlyPublished = false;
        this.current = {text, speaker: cleanText(speaker), visit:"observed/" + ++this.visit, ...metadata};
        if (!this.current.visit) this.current.visit = "observed/" + this.visit;
        // Complete framework lines are emitted immediately, even if two
        // consecutive script commands happen to contain the same sentence.
        this.emit({type: "dialogue", ...this.current, choices: [], screen_text: false});
    }
    choice(key, value) {
        const text = choiceCaption(value);
        if (!text) return;
        this.semantic = true; this.pending.clear(); this.visiblePage = null; this.visibleGeneration++;
        this.visibleMembers.clear(); this.visibleConfirmation = null; this.visiblePublished = [];
        this.choices.set(key, text); this.later();
    }
    replaceChoices(entries) {
        const next = new Map(entries.map(([key, value]) => [key, choiceCaption(value)]));
        if (JSON.stringify([...next]) === JSON.stringify([...this.choices])) return;
        const hadCaptions = [...this.choices.values()].some(Boolean);
        this.choices = next;
        const hasCaptions = [...next.values()].some(Boolean);
        if (hasCaptions) {
            this.semantic = true; this.pending.clear(); this.visiblePage = null; this.visibleGeneration++;
            this.visibleMembers.clear(); this.visibleConfirmation = null; this.visiblePublished = [];
        }
        if (hasCaptions || hadCaptions) this.later();
    }
    clearChoices(key) {
        const changed = key === undefined ? this.choices.size > 0 : this.choices.has(key);
        if (key === undefined) this.choices.clear(); else this.choices.delete(key);
        if (changed) this.later();
    }
    endDialogue() {
        if (this.choiceOnlyPublished)
            this.emit({type:"dialogue", text:"", speaker:"", choices:[], screen_text:false, clear:true});
        this.choiceOnlyPublished = false;
        if (this.timer !== null) this.cancel(this.timer);
        this.timer = null; this.semantic = false;
        this.current = {text: "", speaker: ""};
        this.choices.clear(); this.pending.clear(); this.last.clear();
        this.visiblePage = null; this.visibleSignature = ""; this.visibleGeneration++;
        this.visibleMembers.clear(); this.visibleConfirmation = null; this.visiblePublished = [];
    }
    publishVisiblePage(page) {
        const signature = JSON.stringify(page);
        if (signature === this.visibleSignature) return;
        this.visibleSignature = signature; this.visiblePublished = page;
        this.emit({type:"dialogue", text:page.map(([, text]) => text).join("\n"),
            speaker:"", choices:[], screen_text:true, clear:page.length === 0});
        this.pending.clear();
    }
    flush() {
        this.timer = null;
        if (this.semantic) {
            const hasCaptions = [...this.choices.values()].some(Boolean);
            if (this.current.text || hasCaptions || this.choiceOnlyPublished) {
                this.emit({type: "dialogue", ...this.current,
                           choices: [...this.choices.values()], screen_text: false, prefetch: [],
                           clear: !this.current.text && !hasCaptions});
                this.choiceOnlyPublished = !this.current.text && hasCaptions;
            }
            this.pending.clear();
        } else {
            if (this.visiblePage) {
                // Returning from an unconfirmed transient to the already sent
                // page needs no new packet or observation request. Versions
                // remain unconfirmed if a later different page needs them.
                if (JSON.stringify(this.visiblePage.page) === this.visibleSignature) return;
                const versions = new Map([...this.visibleMembers].filter(([, member]) =>
                    !member.confirmed && this.now() - member.changed >= 350).map(([key, member]) => [key, member.version]));
                const empty = !this.visiblePage.page.length && this.now() - this.visibleEmptySince >= 350;
                if (this.requestObservation) {
                    if (versions.size || (empty && this.visibleSignature !== "[]")) {
                        const id = ++this.visibleGeneration;
                        this.visibleConfirmation = {id, versions, empty:empty ? this.visibleEmptyVersion : null};
                        this.requestObservation(id);
                    }
                } else {
                    for (const key of versions.keys()) this.visibleMembers.get(key).confirmed = true;
                    const page = this.visiblePage.page.filter(([key]) => this.visibleMembers.get(key).confirmed);
                    if (page.length || empty || this.visiblePublished.length) this.publishVisiblePage(page);
                }
                // Do not spin a zero-delay timer for versions waiting on render.
                const waits = [...this.visibleMembers.values()].filter(member => !member.confirmed && this.now()-member.changed < 350)
                    .map(member => 350 - (this.now()-member.changed));
                if (waits.length) this.timer = this.schedule(() => this.flush(), Math.min(...waits));
                return;
            }
            const ready = [];
            for (const [key, value] of this.pending) {
                if (this.now() - value.changed < 350) continue;
                ready.push(value.text); this.pending.delete(key);
            }
            if (ready.length)
                this.emit({type: "dialogue", text: ready.join("\n"),
                           speaker: "", choices: [], screen_text: true});
            if (this.pending.size) this.timer = this.schedule(() => this.flush(), 350);
        }
    }
}


if (typeof module !== "undefined") module.exports = {cleanText, TextEvents, viewportIntersects};
