"use strict";

// Tokens are ASCII words, individual GBK glyphs, or explicit line breaks.
// The caller checks the actual advance on a hidden sprite before publishing.
function system4SpriteLines(tokens, width, height, size, charSpace, lineSpace) {
    const lines = [];
    let line = [], advance = 0;
    const finish = () => {
        lines.push(line);
        line = [];
        advance = 0;
    };
    const cell = Math.ceil(size/2);
    for (const bytes of tokens) {
        if (bytes === null) {
            finish();
            continue;
        }
        const word = bytes.length > 1 && bytes[0] < 0x80;
        const extent = bytes.length * cell + (word ? bytes.length : 1) * charSpace;
        if (extent <= width && extent + advance > width) finish();
        if (extent <= width) {
            line.push(...bytes);
            advance += extent;
            continue;
        }
        const spacing = cell+charSpace;
        if (!word || spacing > width) return null;
        for (const value of bytes) {
            if (advance + spacing > width) finish();
            line.push(value);
            advance += spacing;
        }
    }
    finish();
    const step = Math.max(1,size+lineSpace);
    return lines.length && (lines.length-1) * step + size <= height ? {lines,step} : null;
}

function system4GbkCodec() {
    const codepage = 936;
    const kernel = Process.getModuleByName('kernel32.dll');
    const win32 = (name, types) => new NativeFunction(kernel.getExportByName(name),'int',types,'stdcall');
    const activeCodepage = win32('GetACP',[]);
    if (activeCodepage() !== codepage) return null;
    const fromBytes = win32('MultiByteToWideChar',['uint','uint','pointer','int','pointer','int']);
    const toBytes = win32('WideCharToMultiByte',['uint','uint','pointer','int','pointer','int','pointer','pointer']);
    return {
        decode(bytes) {
            if (!bytes.length) return '';
            const input = Memory.alloc(bytes.length), output = Memory.alloc(2*bytes.length+2);
            input.writeByteArray(bytes);
            const count = fromBytes(codepage,8,input,bytes.length,output,bytes.length);
            return count > 0 ? output.readUtf16String(count) : '';
        },
        encode(text) {
            const input = Memory.allocUtf16String(text), output = Memory.alloc(2*text.length+1);
            const substituted = Memory.alloc(4);
            substituted.writeS32(0);
            const count = toBytes(codepage,0x400,input,text.length,output,2*text.length,ptr(0),substituted);
            return count > 0 && !substituted.readS32() ? Array.from(new Uint8Array(output.readByteArray(count))) : null;
        },
    };
}

function system4BorrowedString() {
    const get = new NativeCallback(object=>object.add(4).readPointer(),'pointer',['pointer'],'thiscall');
    const table = Memory.alloc(4);
    return function withString(bytes,call) {
        const buffer = Memory.alloc(bytes.length+1), object = Memory.alloc(8);
        buffer.writeByteArray([...bytes,0]);
        table.writePointer(get);
        object.writePointer(table);
        object.add(4).writePointer(buffer);
        return call(object);
    };
}

function system4SpritePresentation(library) {
    const codec = system4GbkCodec();
    if (!codec) return null;
    const {decode,encode} = codec;

    // This SACT2 ABI calls IStruct::Get(0) through slot 3 and IString::Get
    // through slot 0. A different HLL wrapper must keep its capture-only path.
    const drawProgram = '83 ec 1c 8b 4c 24 28 8b 01 53 56 57 6a 00 ff 50 0c';
    const copyProgram = 'a1 ?? ?? ?? ?? 8b 88 94 00 00 00 8b 44 24 08 8b 11 53 8b 5c 24 08 56 57 50 53 ff 52 60';
    for (const [name,pattern] of [['SP_TextDraw',drawProgram],['SP_TextCopy',copyProgram]]) {
        const entry = library.findExportByName(name);
        if (!entry || !Memory.scanSync(entry,pattern.split(' ').length,pattern).length) return null;
    }
    const signatures = {
        Update:[], SP_Create:['int','int','int','int','int','int','int'],
        SP_GetUnuseNum:['int'], SP_IsUsing:['int'], SP_Delete:['int'],
        SP_SetShow:['int','int'], SP_GetShow:['int'], SP_GetWidth:['int'], SP_GetHeight:['int'],
        SP_GetTextPosX:['int'], SP_GetTextLineSpace:['int'], SP_SetTextPos:['int','int','int'],
        SP_SetTextCharSpace:['int','int'], SP_TextDraw:['int','pointer','pointer'],
        SP_TextCopy:['int','int'],
    };
    const api = {};
    for (const [name,signature] of Object.entries(signatures)) {
        const entry = library.findExportByName(name);
        if (!entry) return null;
        api[name] = new NativeFunction(entry,'int',signature,'mscdecl');
    }
    // Only the getter methods used by the checked wrapper are implemented.
    const withString = system4BorrowedString();
    const styleGet = new NativeCallback(object=>object.add(4).readPointer(),'pointer',['pointer','int'],'thiscall');
    const styles = Memory.alloc(16);
    function nativeDraw(id, bytes, style, x, y, charSpace, size) {
        const metrics = Memory.alloc(52);
        metrics.writeByteArray(style);
        if (size !== undefined) metrics.add(12).writeS32(size);
        const format = Memory.alloc(8);
        styles.add(12).writePointer(styleGet);
        format.writePointer(styles); format.add(4).writePointer(metrics);
        api.SP_SetTextPos(id,x,y);
        api.SP_SetTextCharSpace(id,charSpace);
        return withString(bytes,string=>Boolean(api.SP_TextDraw(id,string,format)));
    }

    let owned = false, enabled = false, ready = false, version = 0, revision = 0;
    let main = 0, processing = false, snapshotAt = Infinity, signature = '';
    const records = new Map(), spaces = new Map(), styleHooks = new Map(), tasks = [];
    const settle = () => { snapshotAt = Date.now()+450; };
    function scratch(record, populate) {
        const id = api.SP_GetUnuseNum(1);
        if (id < 1 || api.SP_IsUsing(id)) return false;
        owned = true;
        let created = false;
        try {
            created = Boolean(api.SP_Create(id,record.width,record.height,0,0,0,0));
            if (!created) return false;
            api.SP_SetShow(id,0);
            // Copy only the native glyph layer into the live sprite. The
            // script keeps its original cursor, metrics, background and ID.
            return populate(id) && Boolean(api.SP_TextCopy(record.id,id));
        } finally {
            if (created) api.SP_Delete(id);
            owned = false;
        }
    }
    function restore(record) {
        if (!record.translation) return;
        const restored = scratch(record,id => record.draws.every(run =>
            nativeDraw(id,run.bytes,run.style,run.x,run.y,run.charSpace) &&
            api.SP_GetTextPosX(id) === run.endX));
        if (!restored) throw Error('Could not restore the System 4 sprite text');
        record.translation = '';
    }
    function reset(id, created) {
        if (id < 1) return;
        const previous = records.get(id);
        if (created) spaces.set(id,0);
        records.set(id,{id,revision:++revision,draws:[],source:'',translation:''});
        if (previous?.source) settle();
    }
    function forget(id, keepText = false) {
        const record = records.get(id);
        if (!record) return;
        if (keepText) restore(record);
        records.delete(id);
        if (record.source) settle();
    }
    function begin(scope, object, activeScope) {
        const record = records.get(scope.id);
        if (!record) return;
        restore(record);
        scope.styleObject = object;
        const getter = object.readPointer().add(12).readPointer();
        const key = String(getter);
        if (styleHooks.has(key)) return;
        const range = Process.findRangeByAddress(getter);
        if (!range || !range.protection.includes('x')) return;
        styleHooks.set(key,Interceptor.attach(getter,{onEnter(){
            const current = activeScope(this.threadId);
            this.target = current?.styleObject && this.context.ecx.equals(current.styleObject) ? current : null;
        },onLeave(result){
            if (!this.target || result.isNull()) return;
            const range = Process.findRangeByAddress(result);
            if (range?.protection.includes('r') && result.add(52).compare(range.base.add(range.size)) <= 0)
                this.target.style = Array.from(new Uint8Array(result.readByteArray(52)));
        }}));
        Interceptor.flush();
    }
    function finish(scope, endX, succeeded) {
        const record = records.get(scope.id);
        if (!record || !succeeded || !scope.bytes.length) return;
        const space = spaces.get(scope.id);
        if (!scope.style || space === undefined || space < 0 || endX <= scope.x || record.draws.length === 4096) {
            forget(scope.id);
            return;
        }
        const source = decode(scope.bytes), last = record.draws[record.draws.length-1];
        const first = record.draws[0];
        const connected = !last || (scope.y === last.y ? scope.x === last.endX : scope.y > last.y && scope.x === first.x);
        if (!source || !connected || (first && (String(first.style) !== String(scope.style) || first.charSpace !== space))) {
            forget(scope.id);
            return;
        }
        record.draws.push({bytes:scope.bytes,style:scope.style,x:scope.x,y:scope.y,endX,charSpace:space});
        record.source += (last && scope.y !== last.y ? '\n' : '') + source;
        record.revision = ++revision;
        settle();
    }
    function render(record,text) {
        text = text.replace(/\r\n?/g,'\n');
        if (record.translation === text) return true;
        if (!text || text.length > 8192 || /[\u0000-\u0009\u000b-\u001f]/u.test(text)) return false;
        const tokens = [];
        for (const token of text.match(/\n|[A-Za-z0-9]+|[^\n]/gu)) {
            const bytes = token === '\n' ? null : encode(token);
            if (token !== '\n' && !bytes) return false;
            tokens.push(bytes);
        }
        const first = record.draws[0];
        const metrics = new DataView(Uint8Array.from(first.style).buffer);
        const originalSize = metrics.getInt16(12,true);
        if (originalSize < 6 || originalSize > 144) return false;
        const lineSpace = api.SP_GetTextLineSpace(record.id);
        const right = record.width - metrics.getUint16(32,true);
        const bottom = record.height - metrics.getUint16(36,true);
        const minimum = Math.min(12,originalSize);
        const sizes = [];
        for (let size = originalSize; size > minimum; size -= 2) sizes.push(size);
        sizes.push(minimum);
        for (const size of sizes) {
            const rows = system4SpriteLines(tokens,right-first.x,bottom-first.y,size,first.charSpace,lineSpace);
            if (rows && scratch(record,id => rows.lines.every((line,index) => !line.length ||
                (nativeDraw(id,line,first.style,first.x,first.y+index*rows.step,first.charSpace,size) &&
                 api.SP_GetTextPosX(id)<=right)))) {
                record.translation = text;
                return true;
            }
        }
        return false;
    }
    function visible(record) {
        if (!record.source || !api.SP_GetShow(record.id)) return false;
        const width = api.SP_GetWidth(record.id), height = api.SP_GetHeight(record.id);
        const first = record.draws[0];
        if (width <= 0 || height <= 0 || width > 4096 || height > 4096 || first.x < 0 || first.y < 0 ||
            record.draws.some(run=>run.endX > width || run.y >= height)) return false;
        if (record.translation && (record.width !== width || record.height !== height)) return false;
        record.width = width; record.height = height;
        return true;
    }
    function snapshot(force = false) {
        const units = [...records.values()].filter(visible).map(record=>({
            id:'sprite:'+record.id,revision:record.revision,role:'interface',source:record.source}));
        if (!ready && units.length) { ready = true; send({type:'presentation_ready'}); }
        if (!ready) return;
        const next = JSON.stringify(units);
        if (!force && next === signature) return;
        signature = next;
        send({type:'presentation_snapshot',version:++version,units});
    }
    const restoreAll = () => { for (const record of records.values()) restore(record); };
    function command(message) {
        const applied = [];
        let error = '';
        try {
            if (message.action === 'mode') {
                if (!['embedded','overlay'].includes(message.mode)) throw Error('Unknown presentation mode');
                if (message.mode === 'overlay') restoreAll();
                enabled = message.mode === 'embedded';
                snapshot(true);
            } else if (message.action === 'snapshot' || message.action === 'clear') {
                if (message.action === 'clear') restoreAll();
                snapshot(true);
            } else if (message.action === 'apply' && enabled) {
                for (const unit of message.units || []) {
                    const record = records.get(Number(String(unit.id).slice(7)));
                    if (record && unit.id === 'sprite:'+record.id && unit.revision === record.revision &&
                        unit.source === record.source && visible(record) && render(record,unit.translation))
                        applied.push(unit.id);
                }
            }
        } catch (failure) {
            error = String(failure);
        }
        send({type:'presentation_result',request_id:message.request_id,mode:enabled?'embedded':'overlay',
            applied_unit_ids:applied,error});
    }

    function schedule(action) {
        return new Promise((resolve,reject)=>{
            const request = {action,resolve,reject,timeout:null};
            tasks.push(request);
            request.timeout = setTimeout(()=>{
                tasks.splice(tasks.indexOf(request),1);
                reject(Error('The System 4 renderer stopped updating'));
            },3000);
        });
    }
    const update = Interceptor.attach(api.Update,{onLeave(){
        if (!main) main = this.threadId;
        if (this.threadId !== main || processing || owned) return;
        if (!tasks.length && Date.now() < snapshotAt) return;
        processing = true;
        try {
            for (const task of tasks.splice(0)) {
                clearTimeout(task.timeout);
                try { task.resolve(task.action()); }
                catch (failure) { task.reject(failure); }
            }
            if (Date.now() >= snapshotAt) { snapshotAt = Infinity; snapshot(); }
        } finally { processing = false; }
    }});
    return {
        get owned() { return owned; }, begin, finish, reset, forget,
        drop(id) { forget(id); spaces.delete(id); },
        spacing(id,space) { if (id > 0) spaces.set(id,space); },
        show(id,value) {
            if (records.get(id)?.source && Boolean(api.SP_GetShow(id)) !== value) settle();
        },
        send(message) {
            if (!ready) throw Error('The System 4 sprite renderer is not ready');
            return schedule(()=>command(message));
        },
        async close() {
            try {
                if ([...records.values()].some(record=>record.translation)) await schedule(restoreAll);
            } finally {
                update.detach();
                for (const hook of styleHooks.values()) hook.detach();
            }
        },
    };
}
