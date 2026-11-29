"use strict";

class YurisGlyphs {
    constructor(stream, radius) {
        this.stream = stream;
        this.radius = radius;
        this.layers = new Map();
    }

    newVisit() {
        this.layers.clear();
        this.stream.newVisit();
    }

    add(glyph) {
        const {owner, pixels, x, y, advance, bytes, font} = glyph;
        let layer = this.layers.get(owner);
        if (layer && layer.pixels !== pixels) {
            this.newVisit();
            layer = undefined;
        }
        if (!layer) {
            layer = {pixels, positions:new Map()};
            this.layers.set(owner, layer);
        }
        // The outline repaints the same bytes within a few pixels of one
        // cell. Distinct cells remain distinct, including consecutive equal
        // characters whose source address has been reused for the next byte.
        const text = String(bytes);
        const distance = Math.min(this.radius, Math.floor((advance-1) / 2));
        for (let dy=-distance;dy<=distance;dy++) {
            for (let dx=-distance;dx<=distance;dx++) {
                if (layer.positions.get((x+dx)+"/"+(y+dy))?.has(text)) return;
            }
        }
        const position = x+"/"+y;
        let colors = layer.positions.get(position);
        if (!colors) {
            colors = new Set();
            layer.positions.set(position, colors);
        }
        colors.add(text);
        this.stream.push(owner,{bytes,encoding:"cp932",font_family:font});
    }
}

class YurisVisibleGlyphs {
    constructor(glyphs) {
        this.glyphs = glyphs;
        this.pending = [];
    }

    add(glyph) {
        if (this.pending.length<4096) this.pending.push(glyph);
    }

    present(read) {
        this.pending = this.pending.filter(glyph=>{
            if (!read.has(glyph.layer+"/"+glyph.pixels)) return true;
            this.glyphs.add(glyph);
            return false;
        });
    }

    newVisit() {
        this.pending = [];
        this.glyphs.newVisit();
    }
}

function yurisJapaneseRaster(gdi, address, accepts, observe) {
    const kernel=Process.getModuleByName("kernel32.dll");
    const api=(module,name,result,args)=>new NativeFunction(module.getExportByName(name),result,args,"stdcall");
    const signature=["pointer","int","int","pointer","int"];
    const call=new NativeFunction(address,"int",signature,"stdcall");
    const wide=api(gdi,"TextOutW","int",signature);
    const convert=api(kernel,"MultiByteToWideChar","int",["uint","uint","pointer","int","pointer","int"]);
    const charset=api(gdi,"GetTextCharset","int",["pointer"]);
    const get=api(gdi,"GetCurrentObject","pointer",["pointer","uint"]);
    const describe=api(gdi,"GetObjectW","int",["pointer","int","pointer"]);
    const create=api(gdi,"CreateFontIndirectW","pointer",["pointer"]);
    const select=api(gdi,"SelectObject","pointer",["pointer","pointer"]);
    const remove=api(gdi,"DeleteObject","int",["pointer"]);
    const typeface=globalThis.RenpyLensGdiTypeface(gdi);
    const fonts=new Map();
    function japanese(dc, bytes, length) {
        if ((length!==1 && length!==2) || charset(dc)!==134 || typeface(dc)!=="System") return null;
        if (length===1 && (bytes.readU8()<0xa1 || bytes.readU8()>0xdf)) return null;
        const shiftJis=Memory.alloc(4);
        const chars=convert(932,8,bytes,length,shiftJis,2);
        if (!chars) return null;
        const info=Memory.alloc(92);
        if (describe(get(dc,6),92,info)!==92) return null;
        info.add(23).writeU8(128);
        info.add(28).writeUtf16String("MS PGothic");
        const key=String(new Uint8Array(info.readByteArray(92)));
        let font=fonts.get(key);
        if (!font) {
            if (fonts.size>=32) return null;
            font=create(info);
            if (font.isNull()) return null;
            fonts.set(key,font);
        }
        const previous=select(dc,font);
        if (previous.isNull() || previous.toInt32()===-1) return null;
        return {shiftJis,chars,previous};
    }
    const replacement=new NativeCallback(function(dc,x,y,bytes,length) {
        if (!accepts(this)) return call(dc,x,y,bytes,length);
        const font=japanese(dc,bytes,length);
        if (font) {
            try {
                if (charset(dc)===128 && typeface(dc)!=="System") {
                    const result=wide(dc,x,y,font.shiftJis,font.chars);
                    if (result) {observe(this,dc);return result;}
                }
            } finally {select(dc,font.previous);}
        }
        observe(this,dc);
        return call(dc,x,y,bytes,length);
    },"int",signature,"stdcall");
    Interceptor.replace(address,replacement);
    return {detach(){Interceptor.revert(address);for (const font of fonts.values()) remove(font);fonts.clear();}};
}

function yurisCaption(main,config,receive) {
    const user=Process.getModuleByName("user32.dll");
    const call=main.base.add(config.rva);
    globalThis.RenpyLensValidateEntry(call,config);
    const returned=call.add(6);
    return Interceptor.attach(user.getExportByName("CreateWindowExA"),{onEnter(args){
        if(!this.returnAddress.equals(returned)||!args[8].isNull()||args[2].isNull()||
                (args[3].toUInt32()&0xc00000)!==0xc00000)return;
        let n=0;
        while(n<240&&args[2].add(n).readU8())n++;
        if(n&&n<240)this.caption=Array.from(new Uint8Array(args[2].readByteArray(n)));
    },onLeave(hwnd) {
        if(this.caption&&!hwnd.isNull())receive({type:"yuris_caption",hwnd:hwnd.toUInt32(),bytes:this.caption});
    }});
}

function yurisLinearPages(read, position, limit) {
    function page(end) {
        const word=read(end-1), wait=read(end);
        if(word?.opcode!==0x6a || wait?.opcode!==0x4f || word.line!==wait.line ||
                !word.bytes?.length || !Number.isInteger(wait.ordinal))return null;
        return {bytes:word.bytes,line:word.line,ordinal:wait.ordinal,position:end};
    }
    const current=page(position);
    if(!current)return null;
    const next=[];
    let prior=current;
    for(let i=0;i<limit;i++){
        const candidate=page(prior.position+2);
        if(!candidate || candidate.line<=prior.line || candidate.ordinal!==prior.ordinal+1)break;
        next.push(candidate);
        prior=candidate;
    }
    return {current,next};
}

function yurisSourceKey(path) {
    return path.replace(/[A-Z]/g,letter=>letter.toLowerCase()).replaceAll('\\','/');
}

function yurisSourceCursor(title) {
    // The native author caption contains 【デバッグモード】 and the
    // scenario task's current file and line, encoded in CP932.
    const debug='\x81\x79\x83\x66\x83\x6f\x83\x62\x83\x4f\x83\x82\x81\x5b\x83\x68\x81\x7a';
    const prefix=title.lastIndexOf(debug);
    if(prefix<0)return null;
    const match=/^ (data\\script\\userscript\\.+\.txt) +([1-9]\d{0,8}) \x8d\x73\x96\xda$/i.exec(title.slice(prefix+debug.length));
    return match ? {file:yurisSourceKey(match[1]),line:Number(match[2])} : null;
}

function yurisStoryObserver(main,config,attach,limit) {
    if(!config)return null;
    const at=field=>main.base.add(config[field]);
    const readable=(pointer,size)=>{
        const range=Process.findRangeByAddress(pointer);
        return range?.protection.startsWith('r')&&size>0&&pointer.add(size).compare(range.base.add(range.size))<=0;
    };
    function ansi(pointer) {
        const range=Process.findRangeByAddress(pointer);
        if(!range?.protection.startsWith('r'))return '';
        const data=new Uint8Array(pointer.readByteArray(Math.min(260,range.base.add(range.size).sub(pointer).toUInt32())));
        const end=data.indexOf(0);
        return end>0?String.fromCharCode(...data.subarray(0,end)):'';
    }
    let pending=null,lastConsumed=null;
    const user=Process.getModuleByName('user32.dll');
    attach(user.getExportByName('SendMessageA'),{onEnter(args){
        if(!this.returnAddress.equals(at('caption_return'))||args[1].toUInt32()!==12)return;
        const cursor=limit()&&yurisSourceCursor(ansi(args[3]));
        pending=cursor?{...cursor,hwnd:args[0]}:null;
    }});
    function take(hwnd) {
        const cursor=pending;
        pending=null;
        if(!cursor?.hwnd.equals(hwnd)||!limit())return null;
        if(lastConsumed?.hwnd.equals(hwnd)&&lastConsumed.file===cursor.file&&lastConsumed.line===cursor.line)
            return null;
        const total=at('script_count').readU32(), names=at('script_names').readPointer(),scripts=at('scripts').readPointer();
        if(total>4096||!readable(names,total*4)||!readable(scripts,total*4))return null;
        let script=-1;
        for(let i=0;i<total;i++)if(yurisSourceKey(ansi(names.add(i*4).readPointer()))===cursor.file){
            if(script!==-1)return null;
            script=i;
        }
        if(script<0)return null;
        const program=scripts.add(script*4).readPointer();
        if(!readable(program,0x20))return null;
        const count=program.readU32(), dispatch=program.add(4).readPointer();
        if(count>16384||!readable(dispatch,8))return null;
        const operations=dispatch.add(4).readPointer(), argCount=program.add(0x10).readPointer();
        const arguments_=program.add(0x14).readPointer(), expr=program.add(0x18).readPointer();
        const lines=program.add(0x1c).readPointer();
        if(!readable(operations,count*4)||!readable(arguments_,count*4)||
                !readable(argCount,count)||!readable(lines,count*4)||expr.compare(lines)>=0)return null;
        const words=at('operations').add(0x6a*4).readPointer(),pause=at('operations').add(0x4f*4).readPointer();
        if(words.equals(pause)||[words,pause].some(target=>target.compare(main.base)<0||
            target.compare(main.base.add(main.size))>=0||!Process.findRangeByAddress(target)?.protection.includes('x')))return null;
        function read(index) {
            if(index<0||index>=count||argCount.add(index).readU8()!==1)return null;
            const opcode=operations.add(index*4).readPointer();
            const arg=arguments_.add(index*4).readPointer(), line=lines.add(index*4).readU32();
            if(!readable(arg,12))return null;
            const length=arg.add(4).readU32(),offset=arg.add(8).readU32();
            if(opcode.equals(pause)&&arg.readU16()&&!arg.add(2).readU16()&&!length&&!offset)
                return {opcode:0x4f,line,ordinal:arg.readU16()};
            if(!opcode.equals(words)||arg.readU32()||!length||length>384)return null;
            const bytes=expr.add(offset);
            if(bytes.compare(expr)<0||bytes.add(length).compare(lines)>0||!readable(bytes,length))return null;
            return {opcode:0x6a,line,bytes:Array.from(new Uint8Array(bytes.readByteArray(length)))};
        }
        let anchored=null;
        for(let at=1;at<count;at++)if(lines.add(at*4).readU32()===cursor.line){
            const story=yurisLinearPages(read,at,limit());
            if(story){
                if(anchored)return null;
                anchored={script,...story};
            }
        }
        if(anchored)lastConsumed=cursor;
        return anchored;
    }
    return {
        clear(){pending=null;},
        take,
    };
}

globalThis.RenpyLensYurisCapture = function (main, gdi, config, stream, closed, presentation, story) {
    const entry = main.base.add(config.compositor.rva);
    const raster = main.base.add(config.raster.rva);
    globalThis.RenpyLensValidateEntry(entry,config.compositor);
    globalThis.RenpyLensValidateEntry(raster,config.raster);
    const typeface = globalThis.RenpyLensGdiTypeface(gdi);
    const rasterReturn = raster.add(6);
    const glyphs = new YurisVisibleGlyphs(new YurisGlyphs(stream,config.outline_radius));
    const inDraw = new Map();
    const layout = config.layout;
    const hooks = [];
    let caption=null;
    try {
        if(config.caption)hooks.push(yurisCaption(main,config.caption,event=>{caption=event;}));
        const scene=main.base.add(config.scene.entry.rva), read=main.base.add(config.scene.read.rva);
        const windowReturn=main.base.add(config.scene.window_return);
        globalThis.RenpyLensValidateEntry(scene,config.scene.entry);
        globalThis.RenpyLensValidateEntry(read,config.scene.read);
        const composing=new Map();
        hooks.push(Interceptor.attach(scene,{
            onEnter() {
                if (!closed() && this.returnAddress.equals(windowReturn)) {
                    this.layers=new Map();
                    this.root=layout.surface?this.context.eax:this.context.esp.add(4).readPointer();
                    composing.set(this.threadId,this.layers);
                }
            },
            onLeave(result) {
                if (!this.layers) return;
                composing.delete(this.threadId);
                if (!closed() && !(result.toInt32()&255)) {
                    if(caption){send(caption);caption=null;}
                    glyphs.present(this.layers);
                    presentation?.presented(this.layers,this.root,()=>stream.flush());
                }
            },
        }));
        hooks.push(Interceptor.attach(read,function() {
            const layers=composing.get(this.threadId);
            if (!layers || closed()) return;
            const surface=this.context.ebx;
            const node=layout.surface?this.context.ebp:surface.readPointer();
            layers.set(surface+"/"+surface.add(layout.pixels).readPointer(),String(node));
        }));
        hooks.push(Interceptor.attach(entry, {
            onEnter() {
                if (closed()) return;
                const stack = this.context.esp;
                const source = this.context.eax;
                const owner = stack.add(layout.owner).readPointer();
                if (owner.isNull() || source.isNull()) return;
                const surface = layout.surface ? owner.add(layout.surface).readPointer() : owner;
                if (surface.isNull()) return;
                const w = surface.add(layout.width).readS32();
                const h = surface.add(layout.height).readS32();
                const pixels = surface.add(layout.pixels).readPointer();
                const x = stack.add(layout.x).readS32(), y = stack.add(layout.y).readS32();
                if (x<0 || y<0 || x>=w || y>=h || w>4096 || h>4096 || pixels.isNull()) return;
                const lead = source.readU8();
                if (lead<0x20 || lead===0x7f) return;
                const count = (lead>=0x81 && lead<=0x9f) || (lead>=0xe0 && lead<=0xfc) ? 2 : 1;
                const bytes = Array.from(new Uint8Array(source.readByteArray(count)));
                this.previous = inDraw.get(this.threadId);
                this.glyph = {owner:String(owner),pixels:String(pixels),layer:String(surface),x,y,bytes};
                inDraw.set(this.threadId,this.glyph);
                if(presentation) {
                    const node=layout.surface?owner:surface.readPointer();
                    this.draw=presentation.begin({...this.glyph,surface,node,bits:pixels,width:w,height:h,color:this.context.edx.toUInt32()});
                }
            },
            onLeave(result) {
                if (!this.glyph) return;
                if (this.previous) inDraw.set(this.threadId,this.previous);
                else inDraw.delete(this.threadId);
                const advance = result.toInt32();
                if (!closed() && advance>0 && advance<=256) {
                    if(this.draw)presentation.finish(this.draw);
                    glyphs.add({...this.glyph,advance});
                }
            },
        }));
        const textOut=gdi.getExportByName("TextOutA");
        const accepts = call => call.returnAddress.equals(rasterReturn) && inDraw.has(call.threadId) && !closed();
        const observe = (call,dc) => {
            const glyph = inDraw.get(call.threadId);
            if (glyph) glyph.font = typeface(dc);
        };
        if (config.japanese_raster) hooks.push(yurisJapaneseRaster(gdi,textOut,accepts,observe));
        else hooks.push(Interceptor.attach(textOut,{onEnter(args){if(accepts(this))observe(this,args[0]);}}));
    } catch (error) {
        for (const hook of hooks) hook.detach();
        throw error;
    }
    return {
        newVisit(){story?.clear();presentation?.input();glyphs.newVisit();},
        detach(){for (const hook of hooks) hook.detach(); inDraw.clear();},
    };
};

if (typeof module !== "undefined") module.exports = {YurisGlyphs,YurisVisibleGlyphs,yurisLinearPages,yurisSourceCursor};
