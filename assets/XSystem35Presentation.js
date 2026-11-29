"use strict";

// The game retains its indexed scene and message pixels. Translation is
// supplied to the verified SDL texture upload only, on its render thread.
globalThis.RenpyLensXSystem35Presentation = function (main, api, send, attach) {
    const address=name=>main.base.add(api[name]);
    const call=(name, type, args)=>new NativeFunction(address(name),type,args,'mscdecl');
    const update=call('SDL_UpdateTexture','int',['pointer','pointer','pointer','int']);
    const clear=call('SDL_RenderClear','int',['pointer']);
    const copy=call('SDL_RenderCopy','int',['pointer','pointer','pointer','pointer']);
    const present=call('SDL_RenderPresent','void',['pointer']);
    const zero=ptr(0);
    const scopes=new Map(), queue=[];
    let page=null, input=null, upload=null, output=null, active=null, offered=null, visit=null;
    let pumping=false, mode='overlay', ready=false, version=0, revision=0, nativeSize=0;

    function rect(pointer) {return [0,4,8,12].map(offset=>pointer.add(offset).readS32());}
    function contains(outer,inner) {
        return outer && inner && inner[2]>0 && inner[3]>0 && inner[0]>=outer[0] && inner[1]>=outer[1] &&
            inner[0]+inner[2]<=outer[0]+outer[2] && inner[1]+inner[3]<=outer[1]+outer[3];
    }
    function overlaps(a,b) {
        return a && b && a[0]<b[0]+b[2] && b[0]<a[0]+a[2] && a[1]<b[1]+b[3] && b[1]<a[1]+a[3];
    }
    function format(surface) {
        const colors=surface.add(4).readPointer();
        return colors.isNull() ? null : colors;
    }
    function frame(pointer) {
        const pixelFormat=format(pointer);
        if (!pixelFormat || pixelFormat.add(8).readU8()!==32 || pixelFormat.add(12).readU32()!==0xff0000 ||
                pixelFormat.add(16).readU32()!==0xff00 || pixelFormat.add(20).readU32()!==0xff) return null;
        const shape={surface:pointer, width:pointer.add(8).readS32(), height:pointer.add(12).readS32(),
            pitch:pointer.add(16).readS32(), pixels:pointer.add(20).readPointer()};
        return shape.width>0 && shape.width<=1280 && shape.height>0 && shape.height<=960 &&
                shape.pitch>=shape.width*4 && shape.pitch<=shape.width*4+128 && !shape.pixels.isNull() ? shape : null;
    }
    function readColor(index) {
        const f=input && format(input);
        if (!f || f.add(8).readU8()!==8) return null;
        const palette=f.add(4).readPointer();
        if (palette.isNull()||index<0||index>=palette.readS32()) return null;
        const color=palette.add(4).readPointer().add(index*4);
        return [color.add(2).readU8(),color.add(1).readU8(),color.readU8()];
    }
    function clearPage() {
        if (!page && !offered) return;
        page=active=offered=null;
        if (ready) send({type:'presentation_snapshot',version:++version,units:[],overlay_required:true});
    }
    function phase(name, thread) {return (scopes.get(thread)||[]).includes(name);}
    function scoped(name, before, after) {
        attach(address(name),{
            onEnter(args) {
                this.previous=scopes.get(this.threadId)||[];
                scopes.set(this.threadId,[...this.previous,name]);
                before?.call(this,args);
            },
            onLeave() {
                if(this.previous.length) scopes.set(this.threadId,this.previous);
                else scopes.delete(this.threadId);
                after?.call(this);
            },
        });
    }
    scoped('msg_nextPage',function(args) {
        clearPage();
        if(args[0].toInt32()===1) page={number:++revision,rows:[],body:null,target:null,base:null,waited:false};
    });
    scoped('msg_putMessage',function() {
        if(page?.waited) clearPage();
    });
    scoped('msg_hitAnyKey',null,function() {
        if(page?.rows.length && page.prompt) page.waited=true;
    });
    scoped('msg_openWindow',function() {clearPage();});
    attach(address('msg_setFontSize'),{onEnter(args){nativeSize=args[0].toInt32();}});
    attach(address('ags_fillRectangle'),{onEnter(args) {
        if(page && phase('msg_nextPage',this.threadId) && !page.body)
            page.body=[0,1,2,3].map(i=>args[i].toInt32());
    }});
    attach(address('SDL_UpperBlit'),{
        onEnter(args) {
            if(!page?.body || args[0].isNull() || args[2].isNull()) return;
            const observed=frame(args[2]);
            if(!observed) return;
            const src=args[1].isNull()?[0,0,args[0].add(8).readS32(),args[0].add(12).readS32()]:rect(args[1]);
            const dst=args[3].isNull()?[0,0]:rect(args[3]);
            const aligned=src[0]===dst[0]&&src[1]===dst[1];
            const bounds=[dst[0],dst[1],src[2],src[3]];
            if(aligned && phase('msg_nextPage',this.threadId) && contains(bounds,page.body)) {
                this.background={page,observed,bounds,source:args[0]};
                return;
            }
            if(page.base && observed.surface.equals(page.target.surface) && overlaps(bounds,page.bounds)) {
                if(aligned && input.equals(args[0]) && phase('msg_hitAnyKey',this.threadId)) {
                    if(page.rows.some(row=>overlaps(row.rect,bounds))) clearPage();
                    else page.prompt=bounds;
                } else if(!aligned || !input.equals(args[0]) || !phase('msg_putMessage',this.threadId)) clearPage();
            }
        },
        onLeave(result) {
            if(!this.background || result.toInt32()!==0 || page!==this.background.page) return;
            const {observed,bounds,source}=this.background;
            if(!contains([0,0,observed.width,observed.height],bounds)) return;
            input=source;
            page.target=observed;
            page.bounds=bounds;
            page.base=new Uint8Array(observed.pixels.readByteArray(observed.pitch*observed.height));
        },
    });
    attach(address('SDL_UpdateTexture'),{onEnter(args) {
        if(pumping || !page?.target?.pixels.equals(args[2]) || !args[1].isNull() ||
                page.target.pitch!==args[3].toInt32()) return;
        upload={texture:args[0],frame:page.target};
        if(active && active.page===page) {
            this.data=withTranslation(active,upload.frame);
            args[2]=this.data;
        }
    }});
    attach(address('SDL_RenderCopy'),{onEnter(args) {
        if(!pumping && upload?.texture.equals(args[1]) && args[2].isNull() && args[3].isNull())
            output={renderer:args[0],thread:this.threadId,...upload};
    }});
    for(const [name,field] of [['SDL_FreeSurface','surface'],['SDL_DestroyTexture','texture'],['SDL_DestroyRenderer','renderer']])
        attach(address(name),{onEnter(args){
            const current=field==='surface'?output?.frame.surface:output?.[field];
            if(current?.equals(args[0])) {output=upload=null;clearPage();}
        }});
    function withTranslation(update, view) {
        const {page, mask, box}=update, bytes=view.pixels.readByteArray(view.pitch*view.height);
        const pixels=new Uint8Array(bytes);
        for(const {rect:[x,y,w,h]} of page.rows) {
            for(let j=0;j<h;j++) {
                const start=(y+j)*view.pitch+x*4;
                pixels.set(page.base.subarray(start,start+w*4),start);
            }
        }
        const [x,y,w,h]=box, ink=page.ink;
        for(let j=0;j<h;j++) for(let i=0;i<w;i++) {
            const alpha=mask[j*w+i];
            if(!alpha) continue;
            const off=(y+j)*view.pitch+(x+i)*4;
            for(let c=0;c<3;c++) pixels[off+c]=Math.round((pixels[off+c]*(255-alpha)+ink[c]*alpha)/255);
        }
        const buffer=Memory.alloc(pixels.length);
        buffer.writeByteArray(pixels);
        return buffer;
    }
    function repaint() {
        if(!output || (active && !active.page.target.pixels.equals(output.frame.pixels)))
            throw Error('The original SDL texture is unavailable');
        const {renderer,texture,frame}=output;
        const data=active ? withTranslation(active,frame) : frame.pixels;
        if(update(texture,zero,data,frame.pitch)!==0 || clear(renderer)!==0 || copy(renderer,texture,zero,zero)!==0)
            throw Error('The original SDL renderer rejected the complete page');
        present(renderer);
    }
    function snapshot(unit, visit) {
        send({type:'presentation_snapshot',version:++version,units:unit?[unit]:[],visit,overlay_required:!unit});
    }
    function command(message) {
        const applied=[];
        let error='';
        try {
            if(message.action==='mode'){
                if(message.mode!=='overlay'&&message.mode!=='embedded') throw Error('Unknown presentation mode');
                if(message.mode==='overlay' && active){active=null;repaint();}
                mode=message.mode;
            } else if(message.action==='clear'||message.action==='invalidate_ui'){
                if(active){active=null;repaint();}
            } else if(message.action==='snapshot'){
                snapshot(offered,visit);
            } else if(message.action==='apply'&&mode==='embedded'){
                const item=message.units.find(unit=>offered?.revision===unit.revision &&
                    offered?.source===unit.source&&offered?.id===unit.id);
                if(item) {
                    if(!Array.isArray(item.native_mask)||item.native_mask.length!==offered.width*offered.height) {
                        if(active){active=null;repaint();}
                        throw Error('The complete translation does not fit the native message window');
                    }
                    active={page,mask:item.native_mask,box:[page.body[0],page.body[1],offered.width,offered.height]};
                    try {repaint();}
                    catch(failure){active=null;repaint();throw failure;}
                    applied.push(item.id);
                }
            }
        } catch(failure){error=String(failure);}
        if(error && message.action==='apply') snapshot(null);
        if(message.request_id)send({type:'presentation_result',request_id:message.request_id,mode,error,applied_unit_ids:applied});
        message.finish?.(error);
    }
    attach(address('SDL_Delay'),{onEnter() {
        if(pumping||!output||output.thread!==this.threadId||!queue.length)return;
        pumping=true;
        try {while(queue.length) command(queue.shift());}finally{pumping=false;}
    }});
    return {
        draw(thread,value,colorIndex) {
            if(!page?.base || !phase('msg_putMessage',thread)) return;
            const area=[value.x,value.y,value.end-value.x,value.height];
            const size=nativeSize||value.height;
            const ink=readColor(colorIndex);
            if(!contains(page.bounds,area)||!ink||size<8||size>72||
                    (page.ink && (page.ink.join()!==ink.join()||page.fontSize!==size))) {
                clearPage();
                return;
            }
            page.ink=ink;
            page.fontSize=size;
            page.rows.push({...value,rect:area});
        },
        unit(visible) {
            if(!page?.waited || !output?.frame.pixels.equals(page.target.pixels) ||
                    visible.some(row=>row.layer===2)) return null;
            const same=(a,b)=>a.text===b.text&&a.x===b.x&&a.y===b.y;
            const rows=page.rows.filter(row=>visible.some(current=>same(current,row)));
            if(rows.length!==page.rows.length||new Set(rows.map(row=>row.y)).size!==rows.length) return null;
            const other=visible.filter(current=>!rows.some(row=>same(current,row)));
            let prompt='';
            if(other.length) {
                const marker=other[0];
                if(other.length!==1||marker!==visible.at(-1)||marker.text!=='▼'||
                        !contains(page.prompt,[marker.x,marker.y,marker.end-marker.x,marker.height])) return null;
                prompt=marker.text;
            }
            const [,y,width,height]=page.body;
            // The native next-page prompt is rendered separately. Its top
            // edge is the last usable pixel row for the translated message.
            const heightForText=Math.min(height,page.prompt[1]-y);
            if(heightForText<page.fontSize) return null;
            const family=rows[0].font_family;
            const source=visible.map(row=>row.text).join('\n').trim();
            if(!source) return null;
            offered={id:'xsystem35:message',revision:page.number,source,role:'dialogue',
                width,height:heightForText,size:page.fontSize,prompt,
                typography:family&&rows.every(row=>row.font_family===family)?
                    {font:{id:'sdl_ttf:'+family,family}}:undefined};
            return offered;
        },
        publish(unit,currentVisit) {
            if(!unit&&active)queue.push({action:'clear'});
            offered=unit||null;
            visit=currentVisit;
            if(unit&&!ready){ready=true;send({type:'presentation_ready',overlay_required:true});}
            if(ready) snapshot(unit,visit);
        },
        enqueue(message) {queue.push(message);},
        shutdown() {
            queue.length=0;
            if(!active) return Promise.resolve();
            return new Promise((resolve,reject)=>{
                const timeout=setTimeout(()=>reject(Error('xsystem35 did not restore its native texture')),2000);
                queue.push({action:'mode',mode:'overlay',finish(error){
                    clearTimeout(timeout);
                    setImmediate(()=>error?reject(Error(error)):resolve());
                }});
            });
        },
    };
};
