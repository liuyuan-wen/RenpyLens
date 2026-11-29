"use strict";

// GUIEngine's direct single-line text states. The construction API can draw
// other content onto the same surface and is handled by the capture bridge.
function system4PartsPresentation(address, layout, view) {
    const getterCall = '8b 4c 24 44 8b 01 8b 10 ff d2';
    if (!Memory.scanSync(address.add(0x31),10,getterCall).length) return null;
    const codec = system4GbkCodec();
    if (!codec) return null;
    const withString = system4BorrowedString();
    const setText = new NativeFunction(address,'bool',['int','pointer','int'],'mscdecl');
    const records = new Map(), tasks = [];
    let owned = false, enabled = false, ready = false, revision = 0, version = 0, signature = '';
    let thread = 0, running = false;
    const key = (part,state) => 'parts:'+part+':'+state;
    const rectFields = ['left','top','width','height','parent'];
    const sameRect = (a,b) => rectFields.every(field=>a[field]===b[field]);

    function write(record,bytes) {
        owned = true;
        try { return Boolean(withString(bytes,object=>setText(record.part,object,record.state))); }
        finally { owned = false; }
    }
    function restore(record) {
        if (!record.applied) return;
        if (!write(record,record.bytes)) throw Error('Could not restore the System 4 part text');
        record.applied = null;
    }
    function retire(part,state,keep = false) {
        for (const [id,record] of records) {
            if ((part !== undefined && record.part !== part) || (state !== undefined && record.state !== state)) continue;
            const wasApplied = Boolean(record.applied);
            restore(record);
            if (!keep) records.delete(id);
            else if (wasApplied) record.revision = ++revision;
        }
    }
    function capture(part,state,bytes) {
        const id = key(part,state), previous = records.get(id), source = codec.decode(bytes);
        if (!source || /[\u0000-\u001f]/u.test(source)) {
            records.delete(id);
            return;
        }
        if (previous && previous.source === source && String(previous.bytes) === String(bytes)) {
            // The game's own redraw restored the source. Its cached translated
            // drawing can be republished while this same call is still live.
            const applied = previous.applied;
            previous.applied = null;
            if (enabled && applied && sameRect(layout(part,state),applied.rectangle)) {
                if (write(previous,applied.bytes) && sameRect(layout(part,state),applied.rectangle))
                    previous.applied = applied;
                else if (!write(previous,previous.bytes)) throw Error('Could not roll back the System 4 part redraw');
            }
            if (applied && !previous.applied) previous.revision = ++revision;
            return;
        }
        records.set(id,{part,state,id,source,bytes,revision:++revision,applied:null});
    }
    function visible(record) {
        const current = view(record.part);
        return current && current.shown && current.state === record.state &&
            current.rectangle.width>0 && current.rectangle.height>0;
    }
    function snapshot(force = false) {
        const units = [...records.values()].filter(visible).map(record=>({
            id:record.id,revision:record.revision,role:'interface',source:record.source}));
        if (!ready && units.length) { ready = true; send({type:'presentation_ready'}); }
        if (!ready) return;
        const next = JSON.stringify(units);
        if (!force && next===signature) return;
        signature=next;
        send({type:'presentation_snapshot',version:++version,units});
    }
    function render(record,text) {
        if (record.applied?.text === text) return true;
        if (typeof text!=='string' || !text || text.length>2048 || /[\u0000-\u001f]/u.test(text)) return false;
        const encoded=codec.encode(text);
        if (!encoded) return false;
        const rectangle=layout(record.part,record.state);
        const backup=record.applied?.bytes || record.bytes;
        let bytes=encoded, committed=false;
        try {
            if (!write(record,bytes)) return false;
            const drawn=layout(record.part,record.state);
            if (!sameRect(rectangle,drawn)) {
                // Spaces can preserve the original layout's full logical hit
                // rectangle without changing the game's font or its origin.
                if (drawn.height!==rectangle.height || drawn.width>=rectangle.width ||
                    !write(record,encoded.concat(32))) return false;
                const advance=layout(record.part,record.state).width-drawn.width;
                const count=(rectangle.width-drawn.width)/advance;
                if (!Number.isInteger(count) || count<1 || count>512) return false;
                bytes=encoded.concat(new Array(count).fill(32));
                if (!write(record,bytes) || !sameRect(rectangle,layout(record.part,record.state))) return false;
            }
            record.applied={text,bytes,rectangle};
            committed=true;
            return true;
        } finally {
            if (!committed && !write(record,backup)) throw Error('Could not roll back the System 4 part layout');
        }
    }
    function command(message) {
        let error = '';
        const applied = [];
        try {
            if (message.action==='mode') {
                if (message.mode!=='overlay' && message.mode!=='embedded') throw Error('Unknown presentation mode');
                if (message.mode==='overlay') restoreAll();
                enabled=message.mode==='embedded';
                snapshot(true);
            } else if (message.action==='snapshot' || message.action==='clear') {
                if (message.action==='clear') restoreAll();
                snapshot(true);
            } else if (message.action==='apply' && enabled) {
                for (const unit of message.units || []) {
                    const record=records.get(unit.id);
                    if (record && record.revision===unit.revision && record.source===unit.source &&
                        visible(record) && render(record,unit.translation)) applied.push(unit.id);
                }
            }
        } catch (failure) { error=String(failure); }
        send({type:'presentation_result',request_id:message.request_id,mode:enabled?'embedded':'overlay',
            applied_unit_ids:applied,error});
    }
    function restoreAll() {
        for (const record of records.values()) restore(record);
    }
    function schedule(action) {
        return new Promise((resolve,reject)=>{
            const request={action,resolve,reject,timeout:null};
            tasks.push(request);
            request.timeout=setTimeout(()=>{
                tasks.splice(tasks.indexOf(request),1);
                reject(Error('The System 4 Parts renderer stopped updating'));
            },3000);
        });
    }
    return {
        get owned() { return owned; }, capture, retire,
        update(threadId) {
            if (!thread) thread=threadId;
            if (owned || running || threadId!==thread) return;
            running=true;
            try {
                for (const task of tasks.splice(0)) {
                    clearTimeout(task.timeout);
                    try { task.resolve(task.action()); }
                    catch (failure) { task.reject(failure); }
                }
                snapshot();
            } finally { running=false; }
        },
        send(message) {
            if (!ready) throw Error('The System 4 Parts renderer is not ready');
            return schedule(()=>command(message));
        },
        async close() {
            if ([...records.values()].some(record=>record.applied)) await schedule(restoreAll);
        },
    };
}
