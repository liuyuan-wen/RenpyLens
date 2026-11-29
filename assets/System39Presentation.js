"use strict";

// The engine owns the text sprite. Only its validated color and alpha rows are
// replaced, and they are restored before the engine writes the next source.
globalThis.createSystem39Presentation = function (contract, module, readMeta) {
    const user = Process.getModuleByName('user32.dll');
    const api = (name, result, args) => new NativeFunction(user.getExportByName(name), result, args, 'stdcall');
    const getWindow = api('GetActiveWindow','pointer',[]);
    const post = api('PostMessageW','bool',['pointer','uint','pointer','pointer']);
    const register = api('RegisterWindowMessageW','uint',['pointer']);
    const privateMessage = register(Memory.allocUtf16String('RenpyLens SACT presentation ' + Process.id));
    if (!privateMessage) throw Error('SACT presentation message registration failed');
    globalThis.RenpyLensValidateEntry(module.base.add(contract.set_show.rva), contract.set_show);
    const show = new NativeFunction(module.base.add(contract.set_show.rva),'void',['int','int','int'],'mscdecl');
    const draw = new NativeFunction(module.getExportByName('Draw'),'void',[],'mscdecl');
    const hooks = [];
    let factory = null, page = null, active = null, enabled = false, hwnd = null, task = null, version = 0;
    let menuOpen = false, latest = null, blockedVisit = null, unfitVisit = null;
    let pending = Promise.resolve();

    function fits(pointer, size, access) {
        const range = Process.findRangeByAddress(pointer);
        return range && range.protection.includes(access) && pointer.add(size).compare(range.base.add(range.size)) <= 0;
    }

    function view(owner) {
        if (!factory) {
            const loaded = Process.findModuleByName(contract.factory.module);
            if (!loaded) return null;
            globalThis.RenpyLensValidateEntry(loaded.base.add(contract.factory.rva), contract.factory);
            factory = loaded;
        }
        if (!fits(owner,0x48,'r') || !owner.readPointer().equals(factory.base.add(contract.factory.vtable))) return null;
        const width=owner.add(4).readU32(), height=owner.add(8).readU32(),
            colorPitch=owner.add(0x14).readU32(), alphaPitch=owner.add(0x18).readU32();
        if (width<1 || width>1280 || height<1 || height>480 || owner.add(12).readU32()!==24 ||
                colorPitch<width*3 || alphaPitch<width || owner.add(0x34).readU32()!==height || owner.add(0x3c).readU32()!==height)
            return null;
        const color=owner.add(0x30).readPointer(), alpha=owner.add(0x38).readPointer();
        if (!fits(color,height*4,'r') || !fits(alpha,height*4,'r')) return null;
        const rows=[];
        for (let y=0; y<height; y++) {
            const rgb=color.add(y*4).readPointer(), mask=alpha.add(y*4).readPointer();
            if (!fits(rgb,width*3,'w') || !fits(mask,width,'w')) return null;
            rows.push([rgb,mask]);
        }
        return {width,height,rows};
    }

    function current(record, visible = true) {
        const meta=readMeta(record.sprite);
        if (!meta || meta.id!==record.object || meta.kind!==record.kind ||
                (visible && (!meta.show || meta.alpha<=0 || meta.x!==record.x || meta.y!==record.y))) return null;
        const surface=view(record.owner);
        if (surface?.width!==record.width || surface.height!==record.height) return null;
        if (!surface.rows.every(([rgb,alpha],i)=>rgb.equals(record.rows[i][0]) && alpha.equals(record.rows[i][1]))) return null;
        return surface;
    }

    function redraw(record) {
        show(record.object,1,0);
        show(record.object,1,1);
        if (!readMeta(record.sprite)?.show) throw Error('SACT sprite invalidation failed');
        draw();
    }

    function readRows(surface) {
        return surface.rows.map(([rgb,alpha])=>[
            new Uint8Array(rgb.readByteArray(surface.width*3)),new Uint8Array(alpha.readByteArray(surface.width))]);
    }

    function sameRows(actual, expected) {
        return actual.every(([rgb,alpha],y)=>rgb.every((byte,x)=>byte===expected[y][0][x]) &&
            alpha.every((byte,x)=>byte===expected[y][1][x]));
    }

    function samePixel(rgb,alpha,expected,x) {
        const offset=x*3;
        return alpha[x]===expected[1][x] && rgb[offset]===expected[0][offset] &&
            rgb[offset+1]===expected[0][offset+1] && rgb[offset+2]===expected[0][offset+2];
    }

    function restore(repaint) {
        const record=active;
        if (!record) return null;
        active=null;
        const surface=current(record,false);
        if (!surface) {
            blockedVisit=record.visit;
            return null;
        }
        let changed=false;
        readRows(surface).forEach(([rgb,alpha],y)=>{
            const [rgbRow,alphaRow]=surface.rows[y], original=record.original[y], projected=record.projected[y];
            for (let x=0;x<surface.width;x++) {
                if (!samePixel(rgb,alpha,projected,x)) {
                    blockedVisit=record.visit;
                    continue;
                }
                if (samePixel(rgb,alpha,original,x)) continue;
                rgbRow.add(x*3).writeByteArray(original[0].subarray(x*3,x*3+3));
                alphaRow.add(x).writeByteArray(original[1].subarray(x,x+1));
                changed=true;
            }
        });
        if (repaint && changed && readMeta(record.sprite)?.show) redraw(record);
        return changed ? record : null;
    }

    function paint(record, mask) {
        const surface=current(record);
        if (!surface) throw Error('The SACT text sprite changed');
        const {width,height,rows}=surface;
        const original=record.original;
        if (!sameRows(readRows(surface),active?.projected || original)) {
            restore(true);
            throw Error('The game rewrote the SACT text sprite');
        }
        if (!Array.isArray(mask) || mask.length!==width*height) {
            restore(true);
            return false;
        }
        let inkColor=null;
        for (const [rgb,alpha] of original) {
            const x=alpha.findIndex(value=>value===255);
            if (x>=0){inkColor=rgb.slice(x*3,x*3+3);break;}
        }
        if (!inkColor) throw Error('The original SACT text has no opaque foreground sample');
        const projected=original.map(([rgb],y)=>{
            const color=rgb.slice(), line=new Uint8Array(mask.slice(y*width,(y+1)*width));
            for (let x=0;x<width;x++) if (line[x]) color.set(inkColor,x*3);
            return [color,line];
        });
        active={...record,projected};
        try {
            rows.forEach(([rgb,alpha],y)=>{rgb.writeByteArray(projected[y][0]);alpha.writeByteArray(projected[y][1]);});
            redraw(record);
            if (active?.revision!==record.revision) throw Error('The SACT composition changed during display');
        } catch(error) { restore(true);throw error; }
        return true;
    }

    function snapshot() {
        const offer=page?.visit===unfitVisit ? null : page;
        const units=offer ? [{id:offer.visit,revision:offer.revision,role:'dialogue',
            width:offer.width,height:offer.height,size:offer.size}] : [];
        send({type:'presentation_snapshot',version:++version,units,visit:offer?.visit,overlay_required:!offer});
    }

    function retryLayout() {
        if (page?.visit===unfitVisit) page={...page,revision:version+1};
        unfitVisit=null;
    }

    function revoke(repaint) {
        if (!page) return;
        page=null;
        const restored=restore(false);
        snapshot();
        if (repaint && restored) {
            // A native copy can be in progress. Submit the original draw after
            // that call returns, never from inside its compositor stack.
            dispatch(()=>{
                if (!active && current(restored,false) && readMeta(restored.sprite)?.show) redraw(restored);
            }).catch(()=>{});
        }
    }

    function invalidate(matches) {
        if (latest?.rows.some(matches)) latest=null;
        if (page && matches(page)) revoke(false);
    }

    function sameOwner(member, record) {
        return member.source===String(record.owner) && member.object===record.object &&
            member.generation===record.generation && member.object_pointer===String(record.sprite) &&
            member.object_position[0]===record.x && member.object_position[1]===record.y &&
            member.destination_rect[0]-member.source_rect[0]===record.x &&
            member.destination_rect[1]-member.source_rect[1]===record.y;
    }

    function ownsVisibleLayer(record,members) {
        // The composition holds only currently visible destinations. Retained
        // rectangles outside the dirty region preserve their painter order.
        if (members.some(member=>member.source===String(record.owner) && !sameOwner(member,record))) return false;
        let missing=[[record.x,record.y,record.width,record.height]];
        members.forEach((item,index)=>{
            if (!sameOwner(item,record) || !missing.length) return;
            let visible=[item.destination_rect];
            for (const above of members.slice(index+1)) {
                if (!sameOwner(above,record)) visible=visible.flatMap(rect=>subtract(rect,above.destination_rect));
                if (!visible.length) return;
            }
            for (const clip of visible) missing=missing.flatMap(rect=>subtract(rect,clip));
        });
        return !missing.length;
    }

    function copying(member) {
        // Revoke before a second object can copy the replaced pixels.
        if (page && member.source===String(page.owner) && !sameOwner(member,page)) revoke(true);
    }

    function presented(payload,members) {
        if (payload) {
            if (page?.visit!==payload.visit) revoke(true);
            latest=payload;
        }
        if (!latest || menuOpen || latest.visit===blockedVisit) return;
        if (page && ownsVisibleLayer(page,members) && current(page)) return;
        revoke(true);
        const {rows,visit}=latest, first=rows.find(row=>row.surface);
        if (!first || visit===blockedVisit || !rows.every(row=>row.object===first.object &&
                row.generation===first.generation && row.surface===first.surface)) return;
        const member=members.find(item=>item.object===first.object && item.generation===first.generation &&
            item.source===first.surface);
        if (!member) return;
        const owner=ptr(first.surface), surface=view(owner), window=getWindow();
        const sprite=ptr(member.object_pointer), meta=readMeta(sprite);
        if (!surface || !meta || window.isNull()) return;
        const offer={visit,revision:version+1,object:first.object,generation:first.generation,owner,sprite,kind:meta.kind,
            x:member.object_position[0],y:member.object_position[1],size:Math.max(8,Math.min(100,first.height)),
            width:surface.width,height:surface.height,rows:surface.rows};
        if (!meta.show || meta.alpha<=0 || meta.x!==offer.x || meta.y!==offer.y || !ownsVisibleLayer(offer,members)) return;
        page={...offer,original:readRows(surface)};
        hwnd=window;
        snapshot();
    }

    function postWork(run) {
        if (hwnd===null) return Promise.resolve(run());
        return new Promise((resolve,reject)=>{
            const timer=setTimeout(()=>{task=null;reject(Error('SACT display thread did not respond'));},2500);
            task={run,resolve,reject,timer};
            if (!post(hwnd,privateMessage,ptr(0),ptr(0))) {
                clearTimeout(timer);task=null;reject(Error('SACT display window closed'));
            }
        });
    }

    function dispatch(run) {
        const work = pending.then(()=>postWork(run));
        pending = work.catch(()=>{});
        return work;
    }

    for (const name of ['DispatchMessageA','DispatchMessageW']) hooks.push(Interceptor.attach(user.getExportByName(name),{
        onEnter(args) {
            if (!task || !args[0].readPointer().equals(hwnd) || args[0].add(4).readU32()!==privateMessage) return;
            const next=task;task=null;clearTimeout(next.timer);
            try { next.resolve(next.run()); } catch (error) { next.reject(error); }
        },
    }));

    for (const [name,entry] of Object.entries(contract.menu)) {
        const address=module.base.add(entry.rva);
        globalThis.RenpyLensValidateEntry(address,entry);
        hooks.push(Interceptor.attach(address,{onEnter() {
            menuOpen=name!=='MenuClear';
            if (menuOpen) invalidate(()=>true);
        }}));
    }

    async function command(message) {
        const applied=[];
        let error='',attempt=null;
        try {
            await dispatch(()=>{
                if (message.action==='mode') {
                    if (!['overlay','embedded'].includes(message.mode)) throw Error('Unknown SACT presentation mode');
                    if (message.mode==='overlay') restore(true);
                    if (page?.visit===blockedVisit) page=null;
                    retryLayout();
                    enabled=message.mode==='embedded';snapshot();
                } else if (message.action==='snapshot') {
                    retryLayout();snapshot();
                } else if (message.action==='clear') {
                    restore(true);
                    if (page?.visit===blockedVisit) page=null;
                    retryLayout();
                    snapshot();
                } else if (message.action==='apply' && enabled && page && page.visit!==unfitVisit) {
                    const unit=(message.units||[]).find(unit=>unit.id===page.visit && unit.revision===page.revision);
                    if (!unit) return;
                    attempt=page;
                    if (paint(attempt,unit.native_mask)) applied.push(unit.id);
                    else {
                        unfitVisit=attempt.visit;
                        error='The complete translation does not fit the SACT text sprite';
                        snapshot();
                    }
                }
            });
        } catch (failure) {
            error=String(failure);
            if (attempt && page===attempt) {
                blockedVisit=page.visit;
                revoke(true);
            }
        }
        send({type:'presentation_result',request_id:message.request_id,mode:enabled?'embedded':'overlay',applied_unit_ids:applied,error});
    }

    return {presented,copying,invalidate,command,async shutdown() {
        await pending;
        if(active) await dispatch(()=>restore(true));
        for(const hook of hooks) hook.detach();
    }};
};
