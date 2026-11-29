"use strict";

globalThis.RenpyLensNScripterPresentation = function (main,gdi,config,send,attach) {
    const user = Process.getModuleByName("user32.dll");
    const bind = (m,name,result,args,abi="stdcall") =>
        new NativeFunction(m.getExportByName(name),result,args,abi);
    const destination = bind(main,"NScrGetDestDC","pointer",[],"mscdecl");
    const background = bind(main,"NScrGetSrcDC","pointer",[],"mscdecl");
    const window = bind(main,"NScrGetWindow","pointer",[],"mscdecl");
    const refresh = bind(main,"NScrRefreshWindow","void",[],"mscdecl");
    const getObject = bind(gdi,"GetCurrentObject","pointer",["pointer","uint"]);
    const describe = bind(gdi,"GetObjectW","int",["pointer","int","pointer"]);
    const character = bind(Process.getModuleByName("kernel32.dll"),"MultiByteToWideChar","int",
        ["uint","uint","pointer","int","pointer","int"]);
    const post = bind(user,"PostMessageW","bool",["pointer","uint","pointer","pointer"]);
    const register = bind(user,"RegisterWindowMessageW","uint",["pointer"]);
    const workMessage = register(Memory.allocUtf16String("RenpyLens NScripter presentation "+Process.id));
    if (!workMessage) throw Error("NScripter presentation message registration failed");
    const zero=ptr(0), bitmapInfo=Memory.alloc(24), utf16=Memory.alloc(4);
    const checked=site=>{const address=main.base.add(site.rva); globalThis.RenpyLensValidateEntry(address,site); return address;};
    const glyphReturn=checked(config.glyph).add(2), boldReturn=checked(config.bold).add(2);
    const clearReturn=checked(config.clear).add(6), commitReturn=checked(config.commit).add(6);
    const incrementalReturn=config.incremental ? checked(config.incremental).add(6) : null;
    checked(config.refresh);
    let page=null, cleared=null, active=null, visit=0, version=0, work=null, hwnd=zero, blocked=false, enabled=false, ownRefresh=false;
    let pending=Promise.resolve();

    function surface(dc=destination()) {
        const bitmap=getObject(dc,7);
        if (bitmap.isNull() || describe(bitmap,24,bitmapInfo)!==24) return null;
        const width=bitmapInfo.add(4).readS32(), height=bitmapInfo.add(8).readS32(), pitch=bitmapInfo.add(12).readS32();
        const pixels=bitmapInfo.add(20).readPointer(), memory=Process.findRangeByAddress(pixels);
        if (width<1 || width>1280 || height<1 || height>960 || bitmapInfo.add(18).readU16()!==24 ||
                pitch!==Math.ceil(width*3/4)*4 || !memory?.protection.includes("w") ||
                pixels.add(pitch*height).compare(memory.base.add(memory.size))>0) return null;
        return {dc,bitmap,width,height,pitch,pixels};
    }
    function sameSurface(a,b) {
        return a && b && a.bitmap.equals(b.bitmap) && a.pixels.equals(b.pixels) &&
            a.width===b.width && a.height===b.height && a.pitch===b.pitch;
    }
    function row(surface,box,y) {
        return surface.pixels.add((surface.height-1-box[1]-y)*surface.pitch+box[0]*3);
    }
    function read(surface,box) {
        const result=new Uint8Array(box[2]*box[3]*3);
        for(let y=0;y<box[3];y++)
            result.set(new Uint8Array(row(surface,box,y).readByteArray(box[2]*3)),y*box[2]*3);
        return result;
    }
    function write(surface,box,bytes) {
        for(let y=0;y<box[3];y++)
            row(surface,box,y).writeByteArray(bytes.subarray(y*box[2]*3,(y+1)*box[2]*3));
    }
    function same(a,b) {return a.length===b.length && a.every((v,i)=>v===b[i]);}
    function inside(box,x,y,w,h) {
        return x>=box[0] && y>=box[1] && w>0 && h>0 && x+w<=box[0]+box[2] && y+h<=box[1]+box[3];
    }
    function overlaps(box,[x,y,w,h]) {
        return x<box[0]+box[2] && y<box[1]+box[3] && x+w>box[0] && y+h>box[1];
    }
    function fullWindow(target,box) {return same(box,[0,0,target.width,target.height]);}
    function waitCursor(target,rect) {
        const last=page?.lastGlyph;
        if (!last || !fullWindow(target,page.bounds)) return false;
        const [x,y,w,h]=rect;
        return inside(page.bounds,...rect) && x===last.x+last.w && y>=last.y && y<last.y+last.h &&
            w<=last.h*4 && h<=last.h*4;
    }
    function redraw() {
        ownRefresh=true;
        try {refresh();} finally {ownRefresh=false;}
    }
    function restore(repaint) {
        const item=active;
        active=null;
        if (!item || !sameSurface(surface(),item.surface)) return;
        if (item.repainting) {if (repaint) redraw();return;}
        const pixels=read(item.surface,item.box);
        for(let i=0;i<pixels.length;i+=3) {
            if (pixels[i]===item.projection[i] && pixels[i+1]===item.projection[i+1] && pixels[i+2]===item.projection[i+2])
                pixels.set(item.original.subarray(i,i+3),i);
        }
        write(item.surface,item.box,pixels);
        if (repaint) redraw();
    }
    function snapshot() {
        const unit=page?.blockedLayout?null:page?.unit;
        send({type:"presentation_snapshot",version:++version,visit:unit?.id,units:unit?[unit]:[],overlay_required:!unit});
    }
    function reset(repaint) {
        restore(repaint);
        const offered=page?.unit;
        page=null;
        cleared=null;
        if (offered) snapshot();
    }
    function block(repaint) {reset(repaint);blocked=true;}
    function nativeBox() {
        const [x,y,right,bottom]=config.box.map(field=>main.base.add(field).readS32());
        return [x,y,right-x+1,bottom-y+1];
    }
    function startPage(target,box) {
        const underlay=read(target,box);
        if (!cleared || !sameSurface(target,cleared.surface) || !same(box,cleared.box)) {
            // On initial attachment the destination may already contain part of a page.
            const base=surface(background());
            if (!base || base.pixels.equals(target.pixels) || base.width!==target.width || base.height!==target.height ||
                    !same(read(base,box),underlay)) return null;
        }
        cleared=null;
        return {surface:target,bounds:box,underlay,glyphs:new Map(),lastGlyph:null,unit:null};
    }
    function startRedraw() {
        if (!active || active.repainting) return true;
        if (!same(read(active.surface,active.box),active.projection)) return false;
        write(active.surface,active.box,active.original);
        active.repainting=true;
        return true;
    }
    function finishRedraw() {
        if (!active?.repainting) return;
        if (!sameSurface(surface(),active.surface) || !same(read(active.surface,active.box),active.original)) {
            block(false);
            return;
        }
        write(active.surface,active.box,active.projection);
        active.repainting=false;
    }
    function observeGlyph(address,args,stack,family) {
        if (address.equals(boldReturn)) return "outline";
        if (!address.equals(glyphReturn)) {
            if (page || cleared) block(true);
            return "other";
        }
        if (blocked) return "body";
        const target=surface(), box=nativeBox();
        const x=stack.add(0x30).readS32(), y=stack.add(0x2c).readS32();
        const width=main.base.add(config.glyph_width).readS32(), height=main.base.add(config.glyph_height).readS32();
        if (!target || !inside([0,0,target.width,target.height],...box) ||
                !inside(box,x,y,width,height) || height<8 || height>100) {
            block(true);
            return "body";
        }
        const count = args[4].toInt32();
        const length = character(932,8,args[3],count,utf16,2);
        if (length!==1 || page && (!sameSurface(target,page.surface) || !same(box,page.bounds))) {
            block(true);
            return "body";
        }
        if (!page && !(page=startPage(target,box))) {block(false);return "body";}
        const key=x+","+y, text=utf16.readUtf16String(1), prior=page.glyphs.get(key);
        if (prior) {
            if (prior.text===text && prior.w===width && prior.h===height && prior.family===family && startRedraw())
                return "redraw";
            block(true);
            return "body";
        }
        if (page.unit) {
            restore(true);
            page.unit=null;
            snapshot();
        }
        if (page.glyphs.size>=2048) {block(true);return "body";}
        page.lastGlyph={text,x,y,w:width,h:height,family};
        page.glyphs.set(key,page.lastGlyph);
        return "body";
    }
    function publish() {
        if (!page || page.unit || !page.glyphs.size || !sameSurface(surface(),page.surface)) return;
        const {bounds,underlay}=page, glyphs=[...page.glyphs.values()];
        const [x,y,w,h]=bounds, height=glyphs[0].h;
        const left=Math.min(...glyphs.map(g=>g.x)), top=Math.min(...glyphs.map(g=>g.y));
        // A fullscreen setwindow does not give ownership of the background or wait cursor.
        const fullscreen=fullWindow(page.surface,bounds);
        const right=fullscreen?Math.max(...glyphs.map(g=>g.x+g.w)):x+w;
        const bottom=fullscreen?Math.max(...glyphs.map(g=>g.y+g.h)):y+h-Math.max(2,Math.ceil(height/4));
        const area=[left,top,right-left,bottom-top];
        if (!inside(bounds,...area) || !glyphs.every(g=>g.h===height && inside(area,g.x,g.y,g.w,g.h))) return;
        const checkedBox=fullscreen?area:bounds, pixels=read(page.surface,checkedBox);
        const [checkX,checkY,checkWidth]=checkedBox;
        let color=null, strength=0;
        for (let i=0;i<pixels.length;i+=3) {
            const bx=checkX+(i/3)%checkWidth, by=checkY+Math.floor(i/3/checkWidth);
            const base=((by-y)*w+bx-x)*3;
            const delta=Math.abs(pixels[i]-underlay[base])+Math.abs(pixels[i+1]-underlay[base+1])+Math.abs(pixels[i+2]-underlay[base+2]);
            if (!delta) continue;
            if (!inside(area,bx,by,1,1) || !glyphs.some(g=>inside([g.x,g.y,g.w,g.h],bx,by,1,1))) return;
            if (delta>strength) {strength=delta;color=pixels.slice(i,i+3);}
        }
        if (!color) return;
        const source=glyphs.map(g=>g.text).join("").trim();
        if (!source) return;
        const id="nscripter/"+(++visit);
        const family=glyphs[0].family;
        const typography=family&&glyphs.every(g=>g.family===family)?{font:{id:"gdi:"+family,family}}:undefined;
        page.unit={id,revision:visit,source,role:"dialogue",width:area[2],height:area[3],size:height,typography};
        page.area=area;
        page.color=color;
        page.original=read(page.surface,area);
        hwnd=window();
        send({type:"nscripter_page",visit:id,source,typography});
        snapshot();
    }
    attach(gdi.getExportByName("BitBlt"),{onEnter(args) {
        if (ownRefresh) return;
        const copyTo=args[0], copyFrom=args[5];
        const rect=[1,2,3,4].map(i=>args[i].toInt32());
        if (this.returnAddress.equals(clearReturn) && copyTo.equals(destination()) && !copyFrom.equals(copyTo) &&
                args[8].toUInt32()===0xcc0020 && args[6].toInt32()===rect[0] && args[7].toInt32()===rect[1]) {
            const target=surface(), box=nativeBox();
            if (target && inside([0,0,target.width,target.height],...rect) && inside(rect,...box)) {
                block(false);
                this.cleared={surface:target,box};
            } else if (page?.area && overlaps(page.area,rect)) {
                block(true);
            } else if (target && copyFrom.equals(background()) && !blocked && waitCursor(target,rect)) {
                finishRedraw();
                this.complete=!!page;
            }
            return;
        }
        if (!page || !copyFrom.equals(page.surface.dc) || copyTo.equals(page.surface.dc) || args[8].toUInt32()!==0xcc0020 ||
                args[6].toInt32()!==rect[0] || args[7].toInt32()!==rect[1]) return;
        if (commitReturn.equals(this.returnAddress) && same(page.bounds,rect)) {
            finishRedraw();
            this.complete=!!page;
        } else if (active?.repainting && incrementalReturn?.equals(this.returnAddress)) {
            const glyph=page.glyphs.get(rect[0]+","+rect[1]);
            if (glyph && glyph.w===rect[2] && glyph.h===rect[3]) finishRedraw();
        }
    },onLeave(result) {
        if (!result.toInt32()) return;
        if (this.cleared) {cleared=this.cleared;blocked=false;}
        if (this.complete) publish();
    }});
    for(const name of ["DispatchMessageA","DispatchMessageW"]) attach(user.getExportByName(name),{onEnter(args) {
        if (!work || !args[0].readPointer().equals(hwnd) || args[0].add(4).readU32()!==workMessage) return;
        const task=work;work=null;clearTimeout(task.timer);
        try {task.resolve(task.run());} catch(error) {task.reject(error);}
    }});
    function dispatch(run) {
        const next=pending.then(()=>hwnd.isNull()?run():new Promise((resolve,reject)=>{
            const timer=setTimeout(()=>{work=null;reject(Error("NScripter display thread did not respond"));},2200);
            work={run,resolve,reject,timer};
            if (!post(hwnd,workMessage,zero,zero)) {clearTimeout(timer);work=null;reject(Error("NScripter window closed"));}
        }));
        pending=next.catch(()=>{});
        return next;
    }
    function apply(unit) {
        const {surface:target,area,original,underlay,bounds,color}=page;
        if (active?.repainting || !sameSurface(surface(),target) || !same(read(target,area),active?.projection || original))
            throw Error("The native NScripter message changed");
        const mask=unit.native_mask, [x,y,w,h]=area;
        if (!Array.isArray(mask) || mask.length!==w*h)
            throw Error("The complete translation does not fit the native NScripter window");
        const projection=new Uint8Array(original.length);
        for(let line=0;line<h;line++) for(let col=0;col<w;col++) {
            const i=line*w+col, before=((y+line-bounds[1])*bounds[2]+x+col-bounds[0])*3;
            const a=mask[i];
            for(let c=0;c<3;c++) projection[i*3+c]=Math.round((underlay[before+c]*(255-a)+color[c]*a)/255);
        }
        active={surface:target,box:area,original,projection};
        write(target,area,projection);
        redraw();
    }
    return {observeGlyph,
        input(){if(page || cleared) block(true);},
        async command(message) {
            const applied=[];
            let error="";
            try {
                await dispatch(()=>{
                    if (message.action==="mode") {
                        if (!["embedded","overlay"].includes(message.mode)) throw Error("Unknown presentation mode");
                        enabled=message.mode==="embedded";
                        if (!enabled) restore(true);
                        if (page) page.blockedLayout=false;
                        snapshot();
                    } else if (message.action==="snapshot") {if(page)page.blockedLayout=false;snapshot();}
                    else if (message.action==="clear" || message.action==="invalidate_ui") {restore(true);snapshot();}
                    else if (message.action==="apply" && enabled && page?.unit && !page.blockedLayout) {
                        const unit=(message.units||[]).find(item=>page.unit.id===item.id &&
                            page.unit.revision===item.revision && page.unit.source===item.source);
                        if (unit) {
                            try {apply(unit);applied.push(unit.id);}
                            catch (failure) {
                                error=String(failure);
                                restore(true);
                                page.blockedLayout=true;
                                snapshot();
                            }
                        }
                    }
                });
            } catch(failure) {
                error=String(failure);
            }
            if(message.request_id)send({type:"presentation_result",request_id:message.request_id,mode:enabled?"embedded":"overlay",applied_unit_ids:applied,error});
        },
        async shutdown() {
            await pending;
            if(active)await dispatch(()=>restore(true));
        },
    };
};
