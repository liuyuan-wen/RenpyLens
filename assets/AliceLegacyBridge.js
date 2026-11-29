"use strict";

class AliceTextCanvas {
    constructor() {this.world=[];this.screen=[];this.presented=[];this.generation=0;}
    intersection(a,b) {
        const x=Math.max(a[0],b[0]),y=Math.max(a[1],b[1]);
        const width=Math.min(a[0]+a[2],b[0]+b[2])-x,height=Math.min(a[1]+a[3],b[1]+b[3])-y;
        return width>0 && height>0 ? [x,y,width,height] : null;
    }
    subtract(a,b) {
        const hit=this.intersection(a,b);
        if (!hit) return [a];
        const [x,y,w,h]=hit;
        return [[a[0],a[1],a[2],y-a[1]],[a[0],y+h,a[2],a[1]+a[3]-y-h],
            [a[0],y,x-a[0],h],[x+w,y,a[0]+a[2]-x-w,h]].filter(rect=>rect[2]>0 && rect[3]>0);
    }
    covered(rect,coverage) {
        let remaining=[rect];
        for (const part of coverage) remaining=remaining.flatMap(piece=>this.subtract(piece,part));
        return remaining.length===0;
    }
    normalize(rectangles) {
        const result=[];
        for (let rect of rectangles) {
            for (let index=0;index<result.length;) {
                const old=result[index];
                const horizontal=old[1]===rect[1] && old[3]===rect[3] && old[0]<=rect[0]+rect[2] && rect[0]<=old[0]+old[2];
                const vertical=old[0]===rect[0] && old[2]===rect[2] && old[1]<=rect[1]+rect[3] && rect[1]<=old[1]+old[3];
                if (!horizontal && !vertical) {index++;continue;}
                const x=Math.min(old[0],rect[0]),y=Math.min(old[1],rect[1]);
                rect=[x,y,Math.max(old[0]+old[2],rect[0]+rect[2])-x,Math.max(old[1]+old[3],rect[1]+rect[3])-y];
                result.splice(index,1);index=0;
            }
            result.push(rect);
        }
        return result;
    }
    eraseFrom(rows,rect) {
        return rows.map(row=>({...row,coverage:row.coverage.flatMap(part=>this.subtract(part,rect))})).filter(row=>row.coverage.length);
    }
    erase(rect) {this.world=this.eraseFrom(this.world,rect);}
    insert(rows,row) {
        const old=rows.find(item=>item.text===row.text && item.layer===row.layer && item.x===row.x && item.y===row.y &&
            item.end===row.end && item.height===row.height && item.object===row.object &&
            item.layout?.key===row.layout?.key && item.font_family===row.font_family);
        if (old) old.coverage=this.normalize([...old.coverage,...row.coverage]);else rows.push(row);
    }
    write(row) {
        this.insert(this.world,{...row,coverage:[[row.x,row.y,row.end-row.x,row.height]]});
    }
    project(rows,rect,destination) {
        const dx=destination[0]-rect[0],dy=destination[1]-rect[1];
        return rows.map(row=>({...row,x:row.x+dx,end:row.end+dx,y:row.y+dy,
            coverage:row.coverage.map(part=>this.intersection(part,rect)).filter(Boolean)
                .map(part=>[part[0]+dx,part[1]+dy,part[2],part[3]])})).filter(row=>row.coverage.length);
    }
    copy(rect,destination) {
        if (rect[0]===destination[0] && rect[1]===destination[1]) return;
        const copied=this.project(this.world,rect,destination);
        this.erase([destination[0],destination[1],rect[2],rect[3]]);
        for (const row of copied) this.insert(this.world,row);
    }
    stage(rect,destination) {
        const target=[destination[0],destination[1],rect[2],rect[3]];
        this.screen=this.eraseFrom(this.screen,target);
        for (const row of this.project(this.world,rect,destination)) this.insert(this.screen,row);
    }
    visibleFragments(row) {
        const bounds=[row.x,row.y,row.end-row.x,row.height];
        if (!row.layout?.ink) return this.covered(bounds,row.coverage) ? [row] : [];
        const characters=Array.from(row.text),ink=row.layout.ink;
        const visible=ink.map((box,index)=>{
            const bounds=box[2]>0 && box[3]>0 ? box : row.layout.cells[index];
            return this.covered([row.x+bounds[0],row.y+bounds[1],bounds[2],bounds[3]],row.coverage);
        });
        const first=visible.indexOf(true),last=visible.lastIndexOf(true);
        for (let index=first;index>=0 && index<=last;index++) if (ink[index][2]===0 || ink[index][3]===0) visible[index]=true;
        const fragments=[];
        for (let start=0;start<characters.length;) {
            if (!visible[start]) {start++;continue;}
            let end=start+1;while(end<characters.length && visible[end])end++;
            const cells=row.layout.cells.slice(start,end),offset=cells[0][0];
            const tail=cells[cells.length-1];
            fragments.push({...row,text:characters.slice(start,end).join(''),x:row.x+offset,
                end:row.x+tail[0]+tail[2],layout:{key:row.layout.key,cells:cells.map(cell=>[cell[0]-offset,...cell.slice(1)])}});
            start=end;
        }
        return fragments;
    }
    sameRun(a,b) {
        if (a.text!==b.text || a.layer!==b.layer || !a.layout || !b.layout ||
            a.layout.key!==b.layout.key || a.layout.cells.length!==b.layout.cells.length ||
            ((a.object!==undefined || b.object!==undefined) && a.object!==b.object)) return false;
        return a.layout.cells.length>0 && a.layout.cells.every((cell,index)=>{
            const other=b.layout.cells[index];
            return cell.every((value,axis)=>value===other[axis]) &&
                Math.abs(a.x-b.x)<cell[2] && Math.abs(a.y-b.y)<cell[3];
        });
    }
    commit() {
        this.generation++;
        const groups=[];
        for (const row of this.screen.flatMap(item=>this.visibleFragments(item))) {
            const group=groups.find(candidate=>this.sameRun(candidate.anchor,row));
            if (group) group.visible=row;else groups.push({anchor:row,visible:row});
        }
        this.presented=groups.map(group=>group.visible).sort((a,b)=>a.layer-b.layer || a.y-b.y || a.x-b.x);
    }
    dropLayer(layer) {
        let changed=false;
        for (const name of ['world','screen','presented']) {
            const kept=this[name].filter(row=>row.layer!==layer);
            changed=changed || kept.length!==this[name].length;this[name]=kept;
        }
        return changed;
    }
    clear() {this.world=[];this.screen=[];this.presented=[];}
    snapshot() {return this.presented.map(({text,layer,x,y,end,height,font_family})=>
        ({text,layer,x,y,end,height,...(font_family ? {font_family} : {})}));}
}

// Glyph advance cells and font state come from the same SDL_ttf module that
// rendered this string. Missing geometry keeps paint instances separate.
function aliceGlyphLayoutReader(module) {
    function bind(name,args) {
        const address=module.findExportByName(name);
        return address ? new NativeFunction(address,'int',args) : null;
    }
    const getters=['TTF_GetFontStyle','TTF_GetFontOutline','TTF_GetFontHinting','TTF_FontHeight','TTF_GetFontKerning','TTF_FontAscent']
        .map(name=>bind(name,['pointer']));
    const outputs=['pointer','pointer','pointer','pointer','pointer'];
    const metrics16=bind('TTF_GlyphMetrics',['pointer','uint16',...outputs]);
    const metrics32=bind('TTF_GlyphMetrics32',['pointer','uint',...outputs]);
    const kern16=bind('TTF_GetFontKerningSizeGlyphs',['pointer','uint16','uint16']);
    const kern32=bind('TTF_GetFontKerningSizeGlyphs32',['pointer','uint','uint']);
    if (getters.some(getter=>!getter) || (!metrics16 && !metrics32)) return null;
    return (font,text,renderKind)=>{
        const codes=Array.from(text,char=>char.codePointAt(0)),wide=codes.some(code=>code>0xffff);
        const metrics=wide ? metrics32 : metrics16 || metrics32;
        const kern=wide ? kern32 : kern16 || kern32;
        const state=getters.map(getter=>getter(font)),height=state[3];
        if (!metrics || height<=0 || (state[4] && codes.length>1 && !kern)) return null;
        const buffer=Memory.alloc(20),cells=[],ink=[];
        let pen=0,previous=null;
        for (const code of codes) {
            if (previous!==null && state[4]) pen+=kern(font,previous,code);
            if (metrics(font,code,...[0,4,8,12,16].map(offset=>buffer.add(offset)))!==0) return null;
            const advance=buffer.add(16).readS32();
            cells.push([pen,0,advance,height]);
            const minx=buffer.readS32(),maxx=buffer.add(4).readS32(),miny=buffer.add(8).readS32(),maxy=buffer.add(12).readS32();
            ink.push([pen+minx,state[5]-maxy,maxx-minx,maxy-miny]);
            pen+=advance;previous=code;
        }
        const inset=-Math.min(0,...ink.map(box=>box[0]));
        for (const box of [...cells,...ink]) box[0]+=inset;
        return {key:[module.name,renderKind,String(font),...state].join('/'),cells,ink};
    };
}

function xsystem35Following(bytes, position, read, mode, maxRows, limit, prompt, decodeInline) {
    // Statically numbered AIN dialogue and inline SCO strings only.
    const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength), items=[];
    let cursor=0;
    while(cursor<bytes.length && items.length<limit) {
        while(cursor+3<bytes.length && bytes[cursor+3]===0x7f) {
            const value=bytes[cursor+2];
            if(bytes[cursor]===0x45 && bytes[cursor+1]===0x43 && value>=0x40 && value<=0x7e) cursor+=4;
            else if(bytes[cursor]===0x5a && bytes[cursor+1]===0x48 && (value===0x41 || value===0x42)) {
                mode=value-0x40;cursor+=4;
            } else break;
        }
        const lines=[];
        while(cursor+2<bytes.length && bytes[cursor]===0x2f && lines.length<maxRows) {
            const opcode=bytes[cursor+1];
            let raw=null,next=cursor;
            if(opcode===0x7c && cursor+6<bytes.length) {
                raw=read(view.getUint32(cursor+2,true));next=cursor+6;
            } else if(opcode===0x21 && decodeInline) {
                const end=bytes.subarray(cursor+2,cursor+1026).indexOf(0);
                if(end<1)break;
                next=cursor+3+end;
                raw=decodeInline(bytes.subarray(cursor+2,next-1));
            }
            if(!raw || /[\x00-\x1f\x7f]/u.test(raw) || mode!==1 && mode!==2) break;
            // Unknown kana/width substitutions are deliberately left to the
            // runtime. The supported width conversion agrees for this subset.
            const line=mode===1 ? raw.replace(/[’”　、。「」\uff01\uff03-\uff06\uff08-\uff3a\uff3b\uff3d-\uff5d]/gu,
                char=>({'’':"'",'”':'"','　':' ','、':'､','。':'｡','「':'｢','」':'｣'}[char] ??
                    String.fromCharCode(char.charCodeAt(0)-0xfee0))) : raw;
            if(mode===1 && /[\u309b-\u30ff\uff01-\uff60]/u.test(line)) break;
            if(!line.trim()) break;
            lines.push(line);
            cursor=next;
            if(bytes[cursor]!==0x52) break;
            cursor++;
        }
        if(!lines.length || bytes[cursor]!==0x41) break;
        const source=lines.concat(prompt ? [prompt] : []).join('\n').trim();
        items.push({source,display_text:source,location:{position:position+cursor}});
        cursor++;
    }
    return items;
}

// Observer only: neither code execution nor the game's input/page state is changed.
function startAliceLegacyBridge() {
    const config = globalThis.RENPYLENS_ALICE_LEGACY;
    let closed = false, error = "", ready = false, visit = 0, timer = null;
    let rows = [], last = "", canvas = null, writer = null;
    let menuVisible = false, menuBounds = null, route = null, routeDelivered = false;
    let prefetchLimit = config.prefetch_count || 0;
    const listeners = [], frames = new Map(), savedWindows = new Map();
    function report(e) {
        const value = String(e);
        if (value !== error) { error = value;send({type:"bridge_error",message:"Legacy Alice: " + value}); }
    }
    function flush() {
        timer = null;
        if (closed) return;
        const visibleRows = canvas ? canvas.snapshot() : rows.filter(row =>
            row.layer !== 2 || (menuVisible && menuBounds && overlaps(row,menuBounds,2)));
        const unit = writer?.unit(visibleRows);
        const prediction = unit && route && prefetchLimit && route(unit, visibleRows);
        const signature = JSON.stringify([unit?.revision, prediction?.location, canvas ?
            visibleRows.map(row=>[row.layer,row.text,row.font_family]) : visibleRows]);
        if (signature !== last) {
            last = signature;
            const location = "page/" + ++visit;
            routeDelivered=Boolean(prediction?.items?.length);
            send({type:"render_page",rows:visibleRows,visit:location,...(prediction ? {route:prediction}:{})});
            writer?.publish(unit,location);
        }
    }
    function schedule() {
        if (timer === null) timer = setTimeout(flush,180);
    }
    function clearPage() {
        if (timer !== null) clearTimeout(timer);
        timer = null;rows = [];if (canvas) canvas.clear();last = "";route=null;routeDelivered=false;
    }
    function attach(address, callbacks) { listeners.push(Interceptor.attach(address,callbacks)); }
    function retain(row) {
        if (canvas) {canvas.write(row);return;}
        rows = rows.filter(old => old.layer !== row.layer || old.y !== row.y || old.x >= row.end || old.end <= row.x);
        rows.push(row);schedule();
    }
    function erase(sx,sy,ex,ey,layer) {
        if (canvas) {canvas.erase([sx,sy,ex-sx,ey-sy]);return;}
        rows = rows.filter(row => !overlaps(row,[sx,sy,ex,ey],layer));
        last = "";
    }
    function overlaps(row,rect,layer) {
        return (layer === undefined || row.layer === layer) && row.x <= rect[2] && row.end > rect[0] && row.y <= rect[3] && row.y + row.height > rect[1];
    }
    function restore(rect,snapshot) {
        erase(...rect,0);rows.push(...snapshot);schedule();
    }
    function install() {
        if (ready || closed || error) return;
        const main = Process.findModuleByName(config.module);
        if (!main) return;
        if (config.family === "xsystem35") {
            // COFF identifies the real display ABI and page lifecycle. The
            // message notification is deliberately not used: it can run with
            // display disabled and does not include selection labels.
            const names = config.symbols;
            for (const name of Object.keys(names)) {
                const address = main.base.add(names[name]);
                const range = Process.findRangeByAddress(address);
                if (!range || !range.protection.includes("x")) return;
            }
            const drawing = new Map();
            const address = main.base.add(config.renderer);
            globalThis.RenpyLensValidateEntry(address,config);
            if(config.route) {
                const spec=config.route;
                try {
                    for(const entry of [spec.wait,spec.messages,spec.mode])
                        globalThis.RenpyLensValidateEntry(main.base.add(entry.rva),entry);
                    const wait=main.base.add(spec.wait.rva);
                    if(Instruction.parse(wait).mnemonic!=='call') throw Error('Unexpected script wait instruction');
                    let inline=false,anchor=null;
                    function cursor() {
                        const base=main.base.add(spec.program).readPointer();
                        const region=Process.findRangeByAddress(base);
                        const end=region && region.base.add(region.size);
                        if(!end || region.protection[0]!=='r' || base.add(16).compare(end)>0 ||
                            base.readU32()!==0x30383353)return null; // S380
                        const start=base.add(4).readU32(),size=base.add(8).readU32();
                        const page=base.add(12).readU32(),position=main.base.add(spec.position).readU32();
                        if(start<18 || size>0x1000000 || base.add(size).compare(end)>0 || position<=start ||
                            position>=size || page!==main.base.add(spec.page).readU32())return null;
                        return {base,start,size,page,position};
                    }
                    let decode=null;
                    if(spec.inline)try {
                        for(const entry of [spec.inline.command,spec.inline.reader,spec.inline.encoding])
                            globalThis.RenpyLensValidateEntry(main.base.add(entry.rva),entry);
                        const address=Process.getModuleByName('kernel32.dll').getExportByName('MultiByteToWideChar');
                        const convert=new NativeFunction(address,'int',['uint','uint','pointer','int','pointer','int'],'stdcall');
                        const raw=Memory.alloc(1024),wide=Memory.alloc(2048);
                        decode=(bytes,encoding)=>{
                            if(!(bytes.length>0 && bytes.length<=1024) || (encoding!==0 && encoding!==1))return null;
                            try {
                                raw.writeByteArray(bytes);
                                const length=convert(encoding===0 ? 932 : 65001,8,raw,bytes.length,wide,1024);
                                const text=length>0 ? wide.readUtf16String(length) : null;
                                return text && !/[\ufffd\ue000-\uf8ff]/u.test(text) ? text : null;
                            } catch (_) {return null;}
                        };
                        attach(main.base.add(spec.inline.command.rva),function () {
                            if(anchor!==null||!prefetchLimit)return;
                            const active=cursor();
                            anchor=active && active.position>=active.start+2 &&
                                active.base.add(active.position-2).readU16()===0x212f ? active : false;
                        });
                        inline=true;
                    } catch (_) {decode=null;}
                    attach(wait,function () {
                        const observed=anchor;
                        anchor=null;
                        route=null;
                        if(!prefetchLimit)return;
                        const active=cursor();
                        if(!active)return;
                        const {base,size,page,position}=active;
                        if(base.add(position-1).readU8()!==0x41)return;
                        const owner=main.base.add(spec.messages.owner).readPointer();
                        if(owner.isNull())return;
                        const count=owner.add(spec.messages.count).readU32(), table=owner.add(spec.messages.table).readPointer();
                        if(count>0x100000 || !inline && (!count || table.isNull()))return;
                        const encoding=inline ? owner.add(spec.inline.encoding.field).readU32() : null;
                        const inlineText=inline && (encoding===0 || encoding===1) ? value=>decode(value,encoding) : null;
                        const mode=main.base.add(spec.mode.field).readU32();
                        const bytes=new Uint8Array(base.add(position).readByteArray(Math.min(2048,size-position)));
                        const location={resource:'SCO',page,position:position-1};
                        let first,currentBytes;
                        if(observed!==null) {
                            if(!observed || !inlineText || observed.page!==page || !observed.base.equals(base))return;
                            first=observed.position-2;
                            if(first>=position || position-first>2048)return;
                            currentBytes=new Uint8Array(base.add(first).readByteArray(position-first));
                        }
                        function read(index) {
                            if(index>=count||table.isNull())return null;
                            try {
                                const text=table.add(index*4).readPointer(), range=Process.findRangeByAddress(text);
                                if(!range || range.protection[0]!=='r')return null;
                                const bytes=new Uint8Array(text.readByteArray(Math.min(1024,
                                    range.base.add(range.size).sub(text).toUInt32())));
                                const length=bytes.indexOf(0);
                                if(length<=0)return null;
                                return inlineText ? inlineText(bytes.subarray(0,length)) : text.readUtf8String(length);
                            } catch (_) {return null;}
                        }
                        route=(unit,visible)=>{
                            if(visible.some(row=>row.layer!==0))return null;
                            const maxRows=visible.length-(unit.prompt ? 1 : 0);
                            if(currentBytes) {
                                const [current]=xsystem35Following(currentBytes,first,read,mode,maxRows,1,unit.prompt,inlineText);
                                if(!current || current.location.position!==location.position || current.source!==unit.source)return null;
                            }
                            const items=xsystem35Following(bytes,position,read,mode,
                                maxRows,prefetchLimit,unit.prompt,inlineText);
                            return {location,items:items.map(item=>({...item,location:{...location,...item.location}}))};
                        };
                    });
                    for(const rva of spec.navigation)attach(main.base.add(rva),function () {
                        anchor=null;
                        route=null;
                        if(routeDelivered) send({type:'position_reset',reason:'script_navigation'});
                        routeDelivered=false;
                    });
                } catch (_) {route=null;}
            }
            function decodedCalls(ranges,target,after=false) {
                const sites=new Map();
                for (const [start,end] of ranges) {
                    const limit=main.base.add(end);
                    for (let cursor=main.base.add(start);cursor.compare(limit)<0;) {
                        const instruction=Instruction.parse(cursor);
                        if (instruction.mnemonic==='call' && instruction.operands[0].type==='imm' &&
                            ptr(instruction.operands[0].value).compare(target)===0) {
                            const site=after ? instruction.next : cursor;sites.set(String(site),site);
                        }
                        cursor=instruction.next;
                    }
                }
                return [...sites.values()];
            }
            const boundaryProbes = [];
            for (const [name, ranges] of Object.entries(config.boundary_callers)) {
                const target = main.base.add(names[name]);
                const sites=decodedCalls(ranges,target);
                if (!sites.length) throw new Error("No decoded xsystem35 " + name + " notification call");
                for (const site of sites) boundaryProbes.push({name,site});
            }
            const graphics=config.graphics;
            for (const name of ['copy','stage']) globalThis.RenpyLensValidateEntry(main.base.add(graphics[name]),graphics.entries[name]);
            const commits=decodedCalls(graphics.present_ranges,main.base.add(graphics.render_present),true);
            if (!commits.length) throw new Error('No decoded native SDL frame commit');
            canvas=new AliceTextCanvas();
            for (const module of Process.enumerateModules()) {
                const targets=['TTF_RenderUTF8_Solid','TTF_RenderUTF8_Blended'].map(name=>[name,module.findExportByName(name)]).filter(([,target])=>target);
                if (!targets.length) continue;
                const readLayout=aliceGlyphLayoutReader(module);
                const typeface=globalThis.RenpyLensSdlTypeface(module);
                for (const [name,target] of targets) attach(target,{onEnter(args) {
                        const frame=frames.get(this.threadId);
                        if (frame && args[1].readUtf8String()===frame.text) {this.frame=frame;this.font=args[0];}
                    },onLeave() {
                        if (this.frame) {
                            this.frame.layout=readLayout ? readLayout(this.font,this.frame.text,name) : null;
                            this.frame.font_family=typeface(this.font);
                        }
                    }});
            }
            const style = new Map();
            attach(main.base.add(config.draw),{onEnter(args) {
                this.previous = drawing.get(this.threadId);
                this.priorStyle=style.get(this.threadId);
                if(writer)style.set(this.threadId,args[4].toInt32());
                const menu = config.menu_callers.some(([start,end]) =>
                    this.returnAddress.compare(main.base.add(start)) >= 0 && this.returnAddress.compare(main.base.add(end)) < 0);
                drawing.set(this.threadId,menu);
            },onLeave() {
                if (this.previous !== undefined) drawing.set(this.threadId,this.previous);
                else drawing.delete(this.threadId);
                if(this.priorStyle!==undefined) style.set(this.threadId,this.priorStyle);
                else style.delete(this.threadId);
            }});
            // Never instrument sel_select: even an entry-only hook can pin
            // detach during its player wait. Classify its short draw calls;
            // the script jump observes actual menu removal, including cancel.
            attach(main.base.add(config.selection_end),{onEnter() {
                if (canvas.dropLayer(2)) last = "";
            }});
            attach(address,{onEnter(args) {
                try {
                    this.output = args[0];this.text = args[3].readUtf8String();
                    this.layer = drawing.get(this.threadId) ? 2 : 0;
                    this.previous=frames.get(this.threadId);this.frame={text:this.text,layout:null};
                    frames.set(this.threadId,this.frame);
                }
                catch(e) { report(e); }
            },onLeave() {
                try {
                    if (!this.text) return;
                    const x = this.output.readS32(), y = this.output.add(4).readS32();
                    const width = this.output.add(8).readS32(), height = this.output.add(12).readS32();
                    if (width > 0 && height > 0) {
                        const row={text:this.text,layer:this.layer,x,y,end:x+width,height,layout:this.frame.layout,
                            font_family:this.frame.font_family,...(this.layer===2 ? {object:x+':'+y} : {})};
                        retain(row);
                        if(this.layer===0 && style.has(this.threadId))writer?.draw(this.threadId,row,style.get(this.threadId));
                    }
                } catch(e) { report(e); }
                finally {if(this.previous)frames.set(this.threadId,this.previous);else frames.delete(this.threadId);}
            }});
            attach(main.base.add(config.erase),{onEnter(args) {
                const x = args[0].toInt32(), y = args[1].toInt32();
                erase(x,y,x + args[2].toInt32(),y + args[3].toInt32());
            }});
            attach(main.base.add(graphics.copy),{onEnter(args) {
                this.rect=[0,1,2,3].map(index=>args[index].toInt32());
                this.destination=[args[4].toInt32(),args[5].toInt32()];
            },onLeave() {canvas.copy(this.rect,this.destination);}});
            attach(main.base.add(graphics.stage),{onEnter(args) {
                this.rect=[0,4,8,12].map(offset=>args[0].add(offset).readS32());
                this.destination=[args[1].readS32(),args[1].add(4).readS32()];
            },onLeave() {
                canvas.stage(this.rect,this.destination);
                if(!writer&&config.presentation&&globalThis.RenpyLensXSystem35Presentation)
                    writer=globalThis.RenpyLensXSystem35Presentation(main,config.presentation,send,attach);
            }});
            for (const site of commits) attach(site,function () {canvas.commit();schedule();});
            // RET-only notification stubs cannot hold an interceptor. Probe
            // their verified call instructions directly: callbacks objects
            // would add native return tracking inside the caller's input wait.
            for (const {name,site} of boundaryProbes) attach(site,function () {
                if (name === "nextpage") clearPage();
                else flush();
            });
        } else {
            const address = main.base.add(config.renderer);
            globalThis.RenpyLensValidateEntry(address,config);
            const layout = config.layout;
            const glyphTargets = [];
            for (const module of Process.enumerateModules()) {
                for (const name of ["TTF_RenderGlyph_Solid","TTF_RenderGlyph_Shaded"]) {
                    const target = module.findExportByName(name);
                    if (target) glyphTargets.push([target,globalThis.RenpyLensSdlTypeface(module)]);
                }
            }
            if (glyphTargets.length < 2) return;
            if(config.presentation && globalThis.RenpyLensSystem3Presentation) {
                const sdl=Process.findModuleByName('SDL2.dll');
                const apis=['SDL_UpdateTexture','SDL_QueryTexture','SDL_RenderClear','SDL_RenderCopy','SDL_RenderPresent',
                    'SDL_DestroyRenderer','SDL_DestroyTexture','SDL_Delay'];
                if(sdl && apis.every(name=>sdl.findExportByName(name)))
                    writer=globalThis.RenpyLensSystem3Presentation(main,config,sdl,send,attach,schedule);
            }
            if(writer && config.route?.pages) {
                const spec=config.route, returns=spec.prompt_return.map(rva=>main.base.add(rva));
                attach(main.base.add(config.presentation.prompt),{onEnter() {
                    route=null;
                    if(!prefetchLimit || !returns.some(address=>this.returnAddress.equals(address)))return;
                    const owner=this.context.esi;
                    const layer=this.context.ecx;
                    if(!owner.add(4).readPointer().equals(layer) || layer.add(spec.halfwidth).readU8())return;
                    const length=owner.add(spec.length).readU32(), pc=owner.add(spec.position).readU32()-1;
                    const files=spec.pages[length], program=owner.add(spec.program).readPointer();
                    if(!files || pc<2 || pc>=length)return;
                    const region=Process.findRangeByAddress(program);
                    if(!region?.protection.startsWith('r') || program.add(length).compare(region.base.add(region.size))>0 ||
                        program.add(pc).readU8()!==0x41)return;
                    const page=files[Checksum.compute('sha256',program.readByteArray(length))];
                    if(Number.isInteger(page))
                        route=()=>({location:{resource:'ADISK.DAT',page,position:pc}});
                }});
            }
            for (const [target,typeface] of glyphTargets) {
                    attach(target,{onEnter(args) {
                        const frame = frames.get(this.threadId);
                        if (frame && args[1].toUInt32() > 0) {
                            const font=typeface(args[0]);
                            frame.font_family=!frame.text || frame.font_family===font ? font : '';
                            frame.text += String.fromCharCode(args[1].toUInt32());
                        }
                    }});
            }
            attach(address,{onEnter(args) {
                this.previous = frames.get(this.threadId);
                const object = this.context.ecx;
                const menu = object.add(layout.draw_menu).readU8() !== 0;
                this.frame = {text:"",object,layer:menu ? 2 : object.add(layout.screen).readS32(),
                    x:object.add(menu ? layout.menu_x : layout.text_x).readS32(),
                    y:object.add(menu ? layout.menu_y : layout.text_y).readS32(),
                    height:object.add(menu ? layout.menu_font : layout.text_font).readS32()};
                this.draw=writer?.beginDraw(this.threadId,this.frame);
                frames.set(this.threadId,this.frame);
            },onLeave() {
                try {
                    const frame = this.frame;
                    if (frame.text && (frame.layer === 0 || frame.layer === 2)) {
                        const end = frame.object.add(frame.layer === 2 ? layout.menu_x : layout.text_x).readS32();
                        // Keep separately positioned fragments. Rewrites replace only
                        // the old overlapping run, not every line on the screen.
                        const row={text:frame.text,layer:frame.layer,x:frame.x,y:frame.y,end,height:frame.height,
                            owner:String(frame.object),font_family:frame.font_family};
                        retain(row);
                        this.row=row;
                    }
                } catch(e) { report(e); }
                writer?.endDraw(this.threadId,this.draw,this.row);
                if (this.previous) frames.set(this.threadId,this.previous);else frames.delete(this.threadId);
            }});
            attach(main.base.add(layout.clear_text.address),{onEnter(args) {
                if (args[1].toInt32() === 0) return;
                route=null;
                const index = args[0].toInt32();
                if (index < 1 || index > 10) return;
                const rect = this.context.ecx.add(layout.clear_text.rect + index * layout.clear_text.stride);
                const sx = rect.readS32(), sy = rect.add(4).readS32(), ex = rect.add(8).readS32(), ey = rect.add(12).readS32();
                erase(sx,sy,ex,ey,0);
            }});
            const windows = layout.text_windows;
            function windowEntry(call,args) {
                const index = args[0].toInt32();
                if (index < 1 || index > 10) return;
                const rect = call.context.ecx.add(layout.clear_text.rect + index * layout.clear_text.stride);
                const border = rect.add(windows.frame).readU8() ? 8 : 0;
                call.rect = rect;call.bounds = [rect.readS32()-border,rect.add(4).readS32()-border,
                    rect.add(8).readS32()+border,rect.add(12).readS32()+border];
                call.push = rect.add(windows.push).readU8() !== 0;
                const key = String(rect);
                call.saved = savedWindows.get(key) || {};
                if (call.push) savedWindows.set(key,call.saved);
            }
            function bufferRect(rect,offset) {
                const x = rect.add(offset+4).readS32(), y = rect.add(offset+8).readS32();
                return [x,y,x+rect.add(offset+12).readS32()-1,y+rect.add(offset+16).readS32()-1];
            }
            attach(main.base.add(windows.open),{onEnter(args) {
                windowEntry(this,args);if (!this.rect) return;
                this.erase = args[1].toInt32() !== 0;
                if (this.push) this.saved.screen = rows.filter(row => overlaps(row,this.bounds,0));
            },onLeave() {
                if (!this.rect) return;
                if (this.erase) { erase(...this.bounds,0);schedule(); }
                else if (this.push && !this.rect.add(windows.window).readPointer().isNull()) {
                    restore(bufferRect(this.rect,windows.window),this.saved.content || []);
                }
            }});
            attach(main.base.add(windows.close),{onEnter(args) {
                windowEntry(this,args);if (!this.rect || !this.push) return;
                this.saved.content = rows.filter(row => overlaps(row,this.bounds,0));
            },onLeave() {
                if (this.rect && this.push && !this.rect.add(windows.screen).readPointer().isNull()) {
                    restore(bufferRect(this.rect,windows.screen),this.saved.screen || []);
                }
            }});
            attach(main.base.add(layout.clear_menu),{onEnter() {
                rows = rows.filter(row => row.layer !== 2);menuVisible = false;menuBounds = null;last = "";
            }});
            attach(main.base.add(layout.open_menu),{onEnter(args) {
                const index = args[0].toInt32();
                if (index < 1 || index > 10) throw new Error("Invalid native System3 menu window");
                const object = this.context.ecx;
                const rect = object.add(layout.menu_rect + index * layout.clear_text.stride);
                const sx = rect.readS32(), sy = rect.add(4).readS32();
                const ey = object.add(layout.menu_fixed).readU8() ? rect.add(12).readS32() :
                    sy + object.add(layout.menu_y).readS32() - 1;
                this.bounds = [0,0,rect.add(8).readS32()-sx,ey-sy];
            },onLeave() { menuBounds = this.bounds;menuVisible = true;schedule(); }});
            attach(main.base.add(layout.close_menu),{onLeave() {
                menuVisible = false;menuBounds = null;last = "";schedule();
            }});
        }
        ready = true;send({type:"hook_ready"});
    }
    const observer = Process.attachModuleObserver({onAdded() { if (!ready) { try { install(); } catch(e) { report(e); } } }});
    try { install(); } catch(e) { report(e); }
    const input = config.family === "system3_sdl" ? globalThis.RenpyLensObserveInput(() => { last = ""; }) : null;
    function stop() {
        closed = true;observer.detach();if (input) input.close();if (timer !== null) clearTimeout(timer);
        for (const listener of listeners) listener.detach();frames.clear();savedWindows.clear();rows = [];if (canvas)canvas.clear();
    }
    rpc.exports = {
        status() { return {loaded:ready || !!error,hooked:ready,error}; },
        configureprefetch(count) {prefetchLimit=count;if(!count){route=null;routeDelivered=false;}},
        presentation(message) {
            if(!writer)throw Error('No writable Alice message surface');
            writer.enqueue(message);
        },
        shutdown() {if(writer)return writer.shutdown().finally(stop);stop();},
    };
}

if (typeof module!=='undefined') module.exports={AliceTextCanvas,xsystem35Following};else startAliceLegacyBridge();
