"use strict";

class SpriteTextPages {
    constructor(emit, schedule, cancel, visible = (_id, row) => row.shown, compose = null) {
        this.emit = emit; this.schedule = schedule; this.cancel = cancel;
        this.visible = visible;this.compose = compose;
        this.sprites = new Map(); this.timer = null; this.signature = ''; this.visit = 0;
        this.closed = false;this.generation = 0;
    }
    change(id, bytes, append = true, shown = true, y = undefined, draw = null) {
        if (this.closed) return false;
        const previous = this.sprites.get(id);
        const old = previous || {bytes:[], shown:true};
        const newline = append && old.bytes.length && y !== undefined && old.y !== undefined && y !== old.y
                        && old.bytes[old.bytes.length - 1] !== 10 ? [10] : [];
        const row = {bytes:append ? old.bytes.concat(newline,bytes) : bytes.slice(), shown,
            y:y === undefined ? old.y : y,position:old.position,
            draws:draw && (!append || !old.bytes.length || old.draws) ?
                (append && old.draws ? old.draws : []).concat({...draw,bytes:bytes.slice()}) : null};
        if (!append && previous && JSON.stringify(previous) === JSON.stringify(row)) return false;
        this.sprites.set(id,row);
        this.later();
        return true;
    }
    place(id, position) {
        if (this.closed) return;
        const row = this.sprites.get(id);
        if (row && JSON.stringify(row.position) !== JSON.stringify(position)) {
            row.position = position;this.later();
        }
    }
    show(id, shown) {
        if (this.closed) return;
        const row = this.sprites.get(id);
        if (row && row.shown !== shown) {row.shown = shown; this.later();}
    }
    clear(id) {if (!this.closed && this.sprites.delete(id)) this.later();}
    later() {
        if (this.closed) return;
        if (this.timer !== null) this.cancel(this.timer);
        const generation = ++this.generation;
        this.timer = this.schedule(() => {
            if (!this.closed && this.generation === generation) this.flush();
        }, 450);
    }
    flush() {
        if (this.closed) return;
        if (this.timer !== null) this.cancel(this.timer);
        this.timer = null;
        ++this.generation;
        const rows = [...this.sprites.entries()].filter(([id,row]) => this.visible(id,row) && row.bytes.length);
        const text = this.compose ? this.compose(rows) : [];
        if (!this.compose) for (const [_id,row] of rows) {if (text.length) text.push(10);text.push(...row.bytes);}
        const signature = JSON.stringify(text);
        if (signature === this.signature) return;
        this.signature = signature;
        this.emit(text.length ? {type:'dialogue',text,screen_text:true,visit:++this.visit} : {type:'menu_end'});
    }
    close() {
        if (this.closed) return;
        this.closed = true;++this.generation;
        if (this.timer !== null) this.cancel(this.timer);
        this.timer = null;
    }
}

function system4SpriteTextLayers(rows) {
    const placed = new Set(), text = [];
    for (const [_id,row] of rows) {
        // Multiple sprite layers can paint the same glyphs at the same screen
        // positions. Only complete, matching draw placements identify that
        // visual occurrence; equal text elsewhere remains a distinct label.
        if (row.position && row.draws && row.draws.length) {
            const {x,y,width,height} = row.position;
            const key = JSON.stringify([x,y,width,height,row.draws.map(draw =>
                [draw.x,draw.y,draw.endX,draw.bytes])]);
            if (placed.has(key)) continue;
            placed.add(key);
        }
        if (text.length) text.push(10);
        text.push(...row.bytes);
    }
    return text;
}

// Validate the complete compiler branch that compares a public HLL name and
// returns its native callback. The caller must also verify executable targets
// and a common comparator across the required APIs in this loaded image.
function system4ResolverBranch(bytes, nameAddress) {
    if (bytes.length !== 21 || bytes[0] !== 0xb9 || bytes[5] !== 0xe8 ||
        bytes[10] !== 0x84 || bytes[11] !== 0xc0 || bytes[12] !== 0x74 ||
        bytes[13] !== 7 || bytes[14] !== 0xb8 || bytes[19] !== 0x5f || bytes[20] !== 0xc3) return null;
    const view = new DataView(Uint8Array.from(bytes).buffer);
    if (view.getUint32(1,true) !== nameAddress) return null;
    return {callback:view.getUint32(15,true),comparatorOffset:10+view.getInt32(6,true)};
}

function system4ResolverReturning(bytes, nameAddress) {
    // An older x86 dispatcher tests EAX, then restores EDI/ESI/EBP/EBX
    // and returns the selected public HLL callback in EAX.
    if (bytes.length !== 24 || bytes[0] !== 0xb9 || bytes[5] !== 0xe8 ||
        String(bytes.slice(10,18)) !== '133,192,117,10,95,94,93,184' ||
        bytes[22] !== 0x5b || bytes[23] !== 0xc3) return null;
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    if (view.getUint32(1,true) !== nameAddress) return null;
    return {callback:view.getUint32(18,true),comparatorOffset:10+view.getInt32(6,true)};
}

function system4ResolverTail(bytes,nameAddress) {
    // The final selector returns callback & -(comparison succeeded).
    if (bytes.length!==24 || bytes[0]!==0xb9 || bytes[5]!==0xe8 ||
        String(bytes.slice(10,18))!=='15,182,192,247,216,27,192,37' ||
        bytes[22]!==0x5f || bytes[23]!==0xc3) return null;
    const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
    if (view.getUint32(1,true)!==nameAddress) return null;
    return {callback:view.getUint32(18,true),comparatorOffset:10+view.getInt32(6,true)};
}

function system4ResolverAlias(start,nameAddress,executable) {
    // Optimized aliases share another selector's "mov eax, callback; ret".
    const bytes = new Uint8Array(start.readByteArray(18));
    const view = new DataView(bytes.buffer);
    if (bytes[0]!==0xb9 || view.getUint32(1,true)!==nameAddress || bytes[5]!==0xe8 ||
        String(bytes.slice(10,14))!=='132,192,15,133') return null;
    const target = start.add(18+view.getInt32(14,true));
    if (!executable(target) || target.readU8()!==0xb8 || target.add(5).readU16()!==0xc35f) return null;
    return {callback:target.add(1).readU32(),comparatorOffset:10+view.getInt32(6,true)};
}

// Some VM dispatchers inline the public part/state wrapper. Follow only this
// complete forwarding ABI: ECX receives the part, the state is pushed, and the
// callee returns directly to the public caller. No instruction/address guesses.
function system4PartStateThunk(bytes) {
    if (bytes.length !== 15 || bytes[0] !== 0x8b || bytes[1] !== 0x44 || bytes[2] !== 0x24 || bytes[3] !== 8 ||
        bytes[4] !== 0x8b || bytes[5] !== 0x4c || bytes[6] !== 0x24 || bytes[7] !== 4 ||
        bytes[8] !== 0x50 || bytes[9] !== 0xe8 || bytes[14] !== 0xc3) return null;
    return {targetOffset:14+new DataView(Uint8Array.from(bytes).buffer).getInt32(10,true)};
}

class PartsTextPages {
    constructor(emit, schedule, cancel, show, state, layout = null) {
        this.closed = false;
        this.ids = new Map();this.view = new Map();this.viewSignature = '';
        this.constructions = new Map();
        this.show = show;this.state = state;this.layout = layout;
        this.pages = new SpriteTextPages(emit,schedule,cancel,key => {
            const item = this.ids.get(key);
            const current = item && this.view.get(item.id);
            return current && current.shown && current.state === item.state &&
                (!this.layout || current.rectangle.width > 0 && current.rectangle.height > 0);
        },layout ? rows => this.compose(rows) : null);
        if (layout) this.pages.signature = '[]';
    }
    change(id,state,bytes,append=false) {
        if (this.closed) return;
        const key = id + ':' + state;
        this.ids.set(key,{id,state});
        // SetText creates the surface before the script places it. Only a
        // completed engine update may make a newly written surface visible.
        if (this.layout) {
            this.view.delete(id);
            // Even equal bytes created a new surface. Its first settled update
            // must schedule publication, including after an earlier timer ran.
            this.viewSignature = '';
        }
        this.pages.change(key,bytes,append);
        this.refresh();
    }
    clearConstruction(id,state) {if (!this.closed) this.constructions.set(id+':'+state,{id,state,rows:[]});}
    constructionText(id,state,bytes,x,y) {
        if (this.closed) return;
        const key = id+':'+state;
        if (!this.constructions.has(key)) this.clearConstruction(id,state);
        this.constructions.get(key).rows.push({bytes:bytes.slice(),x,y});
    }
    buildConstruction(id,state,succeeded) {
        if (this.closed) return;
        const program = this.constructions.get(id+':'+state);
        if (!succeeded || !program) return;
        const bytes = [];
        for (const row of program.rows.slice().sort((a,b) => a.y-b.y || a.x-b.x)) {
            if (bytes.length) bytes.push(10);
            bytes.push(...row.bytes);
        }
        this.change(id,state,bytes);
    }
    compose(rows) {
        const positioned = rows.map(([key,row]) => ({bytes:row.bytes,
            rectangle:this.view.get(this.ids.get(key).id).rectangle}));
        positioned.sort((a,b) => a.rectangle.top-b.rectangle.top || a.rectangle.left-b.rectangle.left);
        const text = [];let previous = null;
        for (const row of positioned) {
            const box = row.rectangle;
            // Touching/overlapping surfaces on the same line form one text
            // run. Gaps, different lines and different parents remain labels;
            // equal text in distinct objects is never string-deduplicated.
            const connected = previous && previous.top === box.top && previous.parent === box.parent &&
                box.left > previous.left && box.left <= previous.left+previous.width;
            if (text.length && !connected) text.push(10);
            text.push(...row.bytes);previous = box;
        }
        return text;
    }
    refresh(settled = false) {
        if (this.closed) return;
        // Called on an actual engine callback, never from the timer thread.
        // Repeated UI ticks must not keep postponing a stable text page.
        if (this.layout && !settled) return;
        const view = new Map();
        for (const {id} of this.ids.values()) if (!view.has(id)) {
            const state = this.state(id);
            view.set(id,{shown:Boolean(this.show(id)),state,
                rectangle:this.layout ? this.layout(id,state) : null});
        }
        const signature = JSON.stringify([...view]);
        this.view = view;
        if (signature !== this.viewSignature) {this.viewSignature = signature;this.pages.later();}
    }
    clear(id) {
        if (this.closed) return;
        for (const [key,item] of this.ids) if (item.id === id) {
            this.ids.delete(key);this.pages.clear(key);
        }
        for (const [key,item] of this.constructions) if (item.id === id) this.constructions.delete(key);
    }
    clearAll() {
        if (this.closed) return;
        this.ids.clear();this.view.clear();this.viewSignature='';this.constructions.clear();
        this.pages.sprites.clear();this.pages.later();
    }
    close() {this.closed = true;this.pages.close();}
}

if (typeof module !== 'undefined') module.exports = {SpriteTextPages,PartsTextPages,system4SpriteTextLayers,system4ResolverBranch,system4ResolverReturning,system4PartStateThunk};
else {
// System4 x86 string-assignment boundary. Resolve instructions in the loaded
// image, including code made executable by a packer after process startup.
const image = Process.enumerateModules().find(m => /\.exe$/i.test(m.path));
// Instruction contracts of the System4 render/copy implementations, including
// the separate Sys42VM runtime. Addresses are always resolved in this process.
// Reference: LunaHook engine32/System4x.cpp (instruction descriptions).
const boundaries = [
    {name:"string-assignment", pattern:"c7 46 10 ?? ?? ?? ?? 72 02 8b 36 8b 4c 24 14 57 c6 06 00",
     read:context => context.edx},
    {name:"message-copy", pattern:"e8 ?? ?? ?? ?? 83 c4 0c 5f 5e b0 01 5b c2 04 00 cc cc",
     read:context => context.esp.add(4).readPointer()},
    {name:"sys42-render", module:"sys42vm.dll", pattern:"8b 46 04 57 52 50 e8 ?? ?? ?? ??",
     read:context => context.edx},
];
let hooked = false, loaded = false, error = "", attempts = 0, visit = 0;
let boundary = "";
let listener = null;
const spriteListeners = [], spriteGetters = new Set(), drawScopes = new Map();
const scriptConfig = globalThis.RENPYLENS_SCRIPT || {};
const spriteLibraries = scriptConfig.sprite_libraries || [];
const partsLibraries = scriptConfig.parts_libraries || [];
let spritePages = null;
let spritePresenter = null;
let partsPages = null;
let partsPresenter = null;

function resolvePartsApis(config) {
    const construction = config.construction;
    const guards = new Set(Object.values(config.presentation || {}).flat());
    const apis = [config.show,config.state,...config.text.map(row => row.name),...config.change,...config.reset,
        config.release,config.update,...Object.values(config.layout || {}),
        ...guards,
        ...(construction ? [construction.clear,construction.build,...construction.create,...construction.text.map(row => row.name)] : [])].filter(Boolean);
    const ranges = image.enumerateRanges('r--');
    const groups = new Map();
    const pattern = values => values.map(value => value.toString(16).padStart(2,'0')).join(' ');
    function executable(address) {
        const owner = Process.findModuleByAddress(address), range = Process.findRangeByAddress(address);
        return owner && owner.base.equals(image.base) && range && range.protection.includes('x');
    }
    for (const name of new Set(apis)) {
        const names = [];
        for (const range of ranges) {
            try {
                for (const hit of Memory.scanSync(range.base,range.size,pattern([...name].map(c => c.charCodeAt(0)).concat([0]))))
                    names.push(hit.address);
            } catch (_) { /* A packed image can replace its pages during discovery. */ }
        }
        for (const address of names) {
            const value = address.toUInt32();
            const reference = pattern([value&255,(value>>>8)&255,(value>>>16)&255,(value>>>24)&255]);
            for (const range of ranges) {
                try {
                    for (const hit of Memory.scanSync(range.base,range.size,reference)) {
                        const start = hit.address.sub(1);
                        const decoded = system4ResolverBranch(new Uint8Array(start.readByteArray(21)),value) ||
                            system4ResolverReturning(new Uint8Array(start.readByteArray(24)),value) ||
                            (guards.has(name) && (system4ResolverTail(new Uint8Array(start.readByteArray(24)),value) ||
                                system4ResolverAlias(start,value,executable)));
                        if (!decoded) continue;
                        const callback = ptr(decoded.callback), comparator = start.add(decoded.comparatorOffset);
                        if (!executable(callback) || !executable(comparator)) continue;
                        const key = String(comparator);
                        if (!groups.has(key)) groups.set(key,new Map());
                        const group = groups.get(key);
                        if (!group.has(name)) group.set(name,new Map());
                        group.get(name).set(String(callback),callback);
                    }
                } catch (_) { /* Ignore an incomplete/unpacked candidate; never patch it. */ }
            }
        }
    }
    const complete = [];
    for (const group of groups.values()) {
        const required = [config.show,config.state,config.text[0].name,
            ...(config.layout ? [config.update,...Object.values(config.layout)] : []),
            ...(construction ? [construction.clear,construction.build,...construction.text.map(row => row.name)] : [])];
        if (!required.every(name => group.has(name) && group.get(name).size === 1)) continue;
        const ordinary = [...group].filter(([name])=>!guards.has(name));
        if (ordinary.some(([,callbacks])=>callbacks.size!==1)) continue;
        complete.push({
            apis:new Map(ordinary.map(([name,callbacks])=>[name,[...callbacks.values()][0]])),
            guards:new Map([...group].filter(([name])=>guards.has(name))
                .map(([name,callbacks])=>[name,[...callbacks.values()]])),
        });
    }
    return complete.length === 1 ? complete[0] : null;
}

function installParts(config, {apis,guards}) {
    const construction = config.construction;
    function stateEntry(name) {
        const address = apis.get(name);
        const thunk = system4PartStateThunk(new Uint8Array(address.readByteArray(15)));
        if (!thunk) return {address,internal:false};
        const target = address.add(thunk.targetOffset), owner = Process.findModuleByAddress(target), range = Process.findRangeByAddress(target);
        if (!owner || !owner.base.equals(image.base) || !range || !range.protection.includes('x'))
            throw new Error('Invalid System4 part-state forwarding target: '+name);
        return {address:target,internal:true};
    }
    const completion = construction ? {clear:stateEntry(construction.clear),build:stateEntry(construction.build)} : null;
    // This public API returns C++ bool in AL on x86, unlike SACT's int
    // SP_GetShow. Reading a full EAX would treat pointer high bits as "shown".
    const isShown = new NativeFunction(apis.get(config.show),'bool',['int']);
    const inputState = new NativeFunction(apis.get(config.state),'int',['int']);
    let layout = null;
    if (config.layout) {
        const getters = Object.fromEntries(Object.entries(config.layout).map(([key,name]) =>
            [key,new NativeFunction(apis.get(name),'int',key === 'parent' ? ['int'] : ['int','int'])]));
        layout = (id,state) => Object.fromEntries(Object.entries(getters).map(([key,get]) =>
            [key,key === 'parent' ? get(id) : get(id,state)]));
    }
    const pages = new PartsTextPages(send,setTimeout,clearTimeout,id => Boolean(isShown(id)),id => inputState(id),layout);
    partsPages = pages;
    const presentation = config.presentation;
    if (layout && presentation && Object.values(presentation).flat().every(name=>guards.has(name))) {
        partsPresenter = system4PartsPresentation(apis.get(config.text[0].name),layout,id=>pages.view.get(id));
        if (partsPresenter) {
            const protect = (names,action) => {
                const targets = new Map(names.flatMap(name=>guards.get(name)).map(address=>[String(address),address]));
                for (const address of targets.values()) spriteListeners.push(Interceptor.attach(address,{onEnter(args) {
                    if (!partsPresenter.owned) action(args);
                }}));
            };
            protect(presentation.save,()=>partsPresenter.retire(undefined,undefined,true));
            protect(presentation.load,()=>{
                partsPresenter.retire();
                pages.clearAll();
            });
            protect(presentation.read.concat(presentation.replace),args=>partsPresenter.retire(args[0].toInt32()));
            protect(presentation.style,args=>partsPresenter.retire(args[0].toInt32(),undefined,true));
        }
    }
    const scopes = new Map(), getters = new Set();
    for (const api of config.text.concat(construction ? construction.text : [])) {
        if (!apis.has(api.name)) continue;
        spriteListeners.push(Interceptor.attach(apis.get(api.name),{onEnter(args) {
            if (partsPresenter?.owned) return;
            this.previous = scopes.get(this.threadId);
            const scope = {id:args[0].toInt32(),state:args[api.state_arg].toInt32(),
                object:args[api.string_arg],bytes:[],captured:false,
                x:api.construction ? args[1].toInt32() : 0,y:api.construction ? args[2].toInt32() : 0};
            this.scope = scope;scopes.set(this.threadId,scope);
            if (partsPresenter && (api.construction || api.append)) partsPresenter.retire(scope.id,scope.state);
            const getter = scope.object.readPointer().readPointer(), key = String(getter);
            if (!getters.has(key)) {
                const range = Process.findRangeByAddress(getter);
                if (!range || !range.protection.includes('x')) return;
                getters.add(key);
                spriteListeners.push(Interceptor.attach(getter,{onEnter() {
                    const active = scopes.get(this.threadId);
                    this.scope = active && this.context.ecx.equals(active.object) ? active : null;
                },onLeave(result) {
                    if (this.scope) {this.scope.bytes = bytesAt(result);this.scope.captured = true;}
                }}));
                Interceptor.flush();
            }
        },onLeave(result) {
            if (!this.scope) return;
            if (this.previous) scopes.set(this.threadId,this.previous);else scopes.delete(this.threadId);
            if (this.scope && this.scope.captured && (result.toUInt32() & 255)) {
                const scope = this.scope;
                if (api.construction) pages.constructionText(scope.id,scope.state,scope.bytes,scope.x,scope.y);
                else {
                    pages.change(scope.id,scope.state,scope.bytes,api.append);
                    if (partsPresenter && !api.append) partsPresenter.capture(scope.id,scope.state,scope.bytes);
                }
            }
        }}));
    }
    if (completion) {
        for (const [kind,entry] of Object.entries(completion)) spriteListeners.push(Interceptor.attach(entry.address,{
            onEnter(args) {
                this.id = entry.internal ? this.context.ecx.toInt32() : args[0].toInt32();
                this.state = args[entry.internal ? 0 : 1].toInt32();
                if (partsPresenter) partsPresenter.retire(this.id,this.state);
            },onLeave(result) {
                if (!(result.toUInt32() & 255)) return;
                if (kind === 'clear') pages.clearConstruction(this.id,this.state);
                else pages.buildConstruction(this.id,this.state,true);
            }
        }));
        for (const name of construction.create) if (apis.has(name)) spriteListeners.push(Interceptor.attach(apis.get(name),{
                onEnter(args) {
                    this.id=args[0].toInt32();this.state=args[3].toInt32();
                    if (partsPresenter) partsPresenter.retire(this.id,this.state);
                },
            onLeave(result) {if (result.toUInt32() & 255) pages.clearConstruction(this.id,this.state);}
        }));
    }
    for (const name of config.change) if (apis.has(name))
        spriteListeners.push(Interceptor.attach(apis.get(name),{onLeave() {pages.refresh();}}));
    if (config.release && apis.has(config.release))
        spriteListeners.push(Interceptor.attach(apis.get(config.release),{onEnter(args) {
            const id=args[0].toInt32();
            if (partsPresenter) partsPresenter.retire(id);
            pages.clear(id);
        }}));
    for (const name of config.reset) if (apis.has(name))
        spriteListeners.push(Interceptor.attach(apis.get(name),{onEnter() {
            if (partsPresenter) partsPresenter.retire();
            pages.clearAll();
        }}));
    if (config.update && apis.has(config.update)) {
        let next = 0;
        spriteListeners.push(Interceptor.attach(apis.get(config.update),{onLeave() {
            if (Date.now() < next) return;
            next = Date.now()+100;pages.refresh(true);
            if (partsPresenter) partsPresenter.update(this.threadId);
        }}));
    }
}

function bytesAt(p) {
    if (p.isNull()) return [];
    const range = Process.findRangeByAddress(p);
    if (!range || !range.protection.includes("r")) return [];
    const length = Math.min(65536, range.base.add(range.size).sub(p).toUInt32());
    const result = [];
    for (let offset = 0; offset < length; offset += 256) {
        const bytes = new Uint8Array(p.add(offset).readByteArray(Math.min(256, length - offset)));
        const end = bytes.indexOf(0);
        result.push(...bytes.subarray(0, end < 0 ? bytes.length : end));
        if (end >= 0) return result;
    }
    return [];
}

function observeVmMessages(config) {
    if (!config || Process.arch !== 'ia32') return null;
    // Sys42VM's MSG dispatch case passes the VM context in ECX. The host
    // selected the matching DLL, and the loaded CODE must match the AIN.
    return Process.attachModuleObserver({onAdded(module) {
        if (module.name.toLowerCase() !== 'sys42vm.dll') return;
        const start = module.base.add(0x23c50), returnAddress = module.base.add(0x160ab);
        const program = '64 a1 00 00 00 00 6a ff 68 ?? ?? ?? ?? 50 64 89 25 00 00 00 00 83 ec 1c 53 8b d9 8b 83 04 01 00 00';
        if (!Memory.scanSync(start,33,program).length) return;
        let checkedBase = null, matchingCode = false;
        spriteListeners.push(Interceptor.attach(start,{onEnter() {
            if (!this.returnAddress.equals(returnAddress)) return;
            const vm = this.context.ecx;
            const operand = vm.add(0x104).readPointer(), base = vm.add(0x108).readPointer();
            const limit = vm.add(0x10c).readPointer(), opcode = operand.sub(2);
            if (base.isNull() || !base.add(config.length).equals(limit) ||
                opcode.compare(base)<0 || operand.add(4).compare(limit)>0) return;
            if (!checkedBase || !base.equals(checkedBase)) {
                checkedBase = base;
                matchingCode = Checksum.compute('sha256',base.readByteArray(config.length)) === config.sha256;
            }
            if (!matchingCode || opcode.readU16() !== 0x59) return;
            send({type:'vm_message',pc:opcode.sub(base).toInt32(),message_index:operand.readU32(),
                opcode:Array.from(new Uint8Array(opcode.readByteArray(6)))});
        }}));
    }});
}

function install() {
    if (hooked) return;
    if (Process.arch !== "ia32") {
        loaded = true; error = "System4 capture requires an x86 player";
        clearInterval(timer); return;
    }
    if (spriteLibraries.length) {
        for (const name of spriteLibraries) {
            const module = Process.enumerateModules().find(m => m.name.toLowerCase() === (name + '.dll').toLowerCase());
            if (!module) continue;
            const draw = module.findExportByName('SP_TextDraw');
            const clear = module.findExportByName('SP_TextClear');
            const show = module.findExportByName('SP_GetShow');
            if (!draw || !clear || !show) continue;
            const isShown = new NativeFunction(show,'int',['int']);
            const positionY = module.findExportByName('SP_GetTextPosY');
            const textY = positionY ? new NativeFunction(positionY,'int',['int']) : null;
            const getters = {};
            for (const name of ['SP_GetTextPosX','SP_GetPosX','SP_GetPosY','SP_GetWidth','SP_GetHeight']) {
                const address = module.findExportByName(name);
                if (address) getters[name] = new NativeFunction(address,'int',['int']);
            }
            const placed = textY && Object.keys(getters).length === 5;
            const position = id => ({x:getters.SP_GetPosX(id),y:getters.SP_GetPosY(id),
                width:getters.SP_GetWidth(id),height:getters.SP_GetHeight(id)});
            spritePages = new SpriteTextPages(send,setTimeout,clearTimeout,undefined,system4SpriteTextLayers);
            if (placed && scriptConfig.sprite_presentation_libraries?.includes(name))
                spritePresenter = system4SpritePresentation(module);
            const observe = (name, callback) => {
                const address = module.findExportByName(name);
                if (address) spriteListeners.push(Interceptor.attach(address,{onEnter(args) {
                    if (!spritePresenter?.owned) callback(args);
                }}));
            };
            spriteListeners.push(Interceptor.attach(draw,{onEnter(args) {
                if (spritePresenter?.owned) return;
                this.previous = drawScopes.get(this.threadId);
                const id = args[0].toInt32();
                const scope = {id, object:args[1], bytes:[], y:textY ? textY(id) : undefined,
                    x:placed ? getters.SP_GetTextPosX(id) : undefined};
                drawScopes.set(this.threadId,scope);
                this.scope = scope;
                if (spritePresenter) spritePresenter.begin(scope,args[2],thread=>drawScopes.get(thread));
                // IString's first virtual method returns its borrowed byte
                // buffer. Observe that real call; never invoke the VM/getter.
                const getter = args[1].readPointer().readPointer();
                const key = String(getter);
                if (!spriteGetters.has(key)) {
                    spriteGetters.add(key);
                    spriteListeners.push(Interceptor.attach(getter,{onEnter() {
                        const active = drawScopes.get(this.threadId);
                        this.scope = active && this.context.ecx.equals(active.object) ? active : null;
                    },onLeave(result) {
                        if (this.scope) this.scope.bytes = bytesAt(result);
                    }}));
                    Interceptor.flush();
                }
            },onLeave(result) {
                const scope = this.scope;
                if (!scope) return;
                if (this.previous) drawScopes.set(this.threadId,this.previous);
                else drawScopes.delete(this.threadId);
                if (scope.bytes.length) {
                    const endX = placed ? getters.SP_GetTextPosX(scope.id) : undefined;
                    const draw = placed && endX > scope.x ? {x:scope.x,y:scope.y,endX} : null;
                    if (spritePresenter) spritePresenter.finish(scope,endX,result.toInt32() !== 0);
                    spritePages.change(scope.id,scope.bytes,true,Boolean(isShown(scope.id)),scope.y,draw);
                    if (placed) spritePages.place(scope.id,position(scope.id));
                }
            }}));
            observe('SP_TextNewLine',function(args) {spritePages.change(args[0].toInt32(),[10],true,Boolean(isShown(args[0].toInt32())));});
            for (const name of ['SP_TextClear','SP_Delete','SP_Create','SP_CreateCopy','SP_CreateCustom','SP_CreatePixelOnly'])
                observe(name,function(args) {spritePages.clear(args[0].toInt32());});
            observe('SP_SetShow',function(args) {spritePages.show(args[0].toInt32(),Boolean(args[1].toInt32()));});
            if (spritePresenter) {
                observe('SP_TextClear',args=>spritePresenter.reset(args[0].toInt32(),false));
                observe('SP_Delete',args=>spritePresenter.drop(args[0].toInt32()));
                observe('SP_SetShow',args=>spritePresenter.show(args[0].toInt32(),Boolean(args[1].toInt32())));
                observe('SP_SetTextCharSpace',args=>spritePresenter.spacing(args[0].toInt32(),args[1].toInt32()));
                for (const name of ['SP_SetCG','SP_SetCGFromFile','SP_TextBackSpace'])
                    observe(name,args=>spritePresenter.forget(args[0].toInt32(),true));
                for (const name of ['SP_CreateCopy','SP_TextCopy']) observe(name,args=>{
                    spritePresenter.forget(args[0].toInt32(),true);
                    spritePresenter.forget(args[1].toInt32(),true);
                });
                for (const name of ['SP_Create','SP_CreateCustom','SP_CreatePixelOnly']) {
                    const address = module.findExportByName(name);
                    if (!address) continue;
                    spriteListeners.push(Interceptor.attach(address,{
                        onEnter(args) {
                            if (spritePresenter.owned) return;
                            this.id = args[0].toInt32();
                            spritePresenter.forget(this.id,true);
                        },
                        onLeave(result) {
                            if (this.id > 0 && result.toInt32()) spritePresenter.reset(this.id,true);
                        },
                    }));
                }
            }
            if (placed) for (const name of ['SP_SetPos','SP_SetX','SP_SetY']) {
                const address = module.findExportByName(name);
                if (address) spriteListeners.push(Interceptor.attach(address,{
                    onEnter(args) {this.id=args[0].toInt32();},
                    onLeave() {spritePages.place(this.id,position(this.id));}
                }));
            }
            hooked = loaded = true; boundary = 'sprite-text';
            clearInterval(timer);send({type:'hook_ready'});return;
        }
        if (++attempts < 80) return;
        loaded = true;error = 'System4 sprite drawing exports were not loaded';
        clearInterval(timer);send({type:'bridge_error',message:error});return;
    }
    let selected = null, matches = [];
    for (const candidate of boundaries) {
        const found = [];
        for (const range of Process.enumerateRanges("r-x")) {
            const owner = Process.findModuleByAddress(range.base);
            if (candidate.module ? !owner || owner.name.toLowerCase() !== candidate.module :
                owner && !owner.base.equals(image.base)) continue;
            try {
                for (const hit of Memory.scanSync(range.base, range.size, candidate.pattern)) found.push(hit.address);
            } catch (e) {
                // The unpacker can replace a page between enumeration and scanning.
            }
        }
        if (found.length === 1) { selected = candidate; matches = found; break; }
    }
    if (selected) {
        // Use the seven-byte instruction before the short branch. Patching the
        // later three-byte store would overwrite an incoming branch target.
        // A direct callback is an instruction probe. A callbacks object also
        // installs native return tracking, which is invalid at this boundary.
        listener = Interceptor.attach(matches[0], function () {
            try {
                const text = bytesAt(selected.read(this.context));
                if (text.length) send({type:"dialogue", text, visit:++visit});
            } catch (e) {
                // A transient/non-string assignment is not dialogue.
            }
        });
        hooked = true; loaded = true;
        boundary = selected.name;
        clearInterval(timer);
        send({type:"hook_ready"});
    } else {
        for (const config of partsLibraries) {
            const apis = resolvePartsApis(config);
            if (!apis) continue;
            installParts(config,apis);
            hooked = loaded = true;boundary = 'parts-text';
            clearInterval(timer);send({type:'hook_ready'});return;
        }
        if (++attempts < 80) return;
        loaded = true;
        error = "No unique supported System4 x86 text boundary (" + matches.length + " matches)";
        clearInterval(timer);
        send({type:"bridge_error", message:error});
    }
}
const timer = setInterval(install, 250);
const vmObserver = observeVmMessages(scriptConfig.vm_cursor);
const spriteObserver = spriteLibraries.length ? Process.attachModuleObserver({onAdded(module){
    if (spriteLibraries.some(name=>(name+'.dll').toLowerCase()===module.name.toLowerCase())) install();
}}) : null;
install();
let shuttingDown = false;
rpc.exports = {
    status() { return {loaded, hooked, error, boundary, sprite_presentation:Boolean(spritePresenter),
        parts_presentation:Boolean(partsPresenter)}; },
    presentation(message) {
        const presenter = spritePresenter || partsPresenter;
        if (!presenter) throw Error('The System 4 player has no supported text renderer');
        return presenter.send(message);
    },
    async shutdown() {
        if (shuttingDown) return;
        shuttingDown = true;
        try {
            if (spritePresenter) await spritePresenter.close();
            if (partsPresenter) await partsPresenter.close();
        } finally {
            clearInterval(timer); if (listener) listener.detach();
            if (spriteObserver) spriteObserver.detach();
            if (vmObserver) vmObserver.detach();
            if (spritePages) spritePages.close();
            if (partsPages) partsPages.close();
            for (const item of spriteListeners) item.detach();
            drawScopes.clear();
        }
    },
};
}
