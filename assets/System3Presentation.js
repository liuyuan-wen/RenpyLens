"use strict";

globalThis.RenpyLensSystem3Presentation = function (main, config, sdl, send, attach, schedule) {
    const {layout,presentation:contract}=config;
    const address=name=>sdl.getExportByName(name);
    const bind=(name,type,args)=>new NativeFunction(address(name),type,args,'mscdecl');
    const update=bind('SDL_UpdateTexture','int',['pointer','pointer','pointer','int']);
    const query=bind('SDL_QueryTexture','int',['pointer','pointer','pointer','pointer','pointer']);
    const clear=bind('SDL_RenderClear','int',['pointer']);
    const copy=bind('SDL_RenderCopy','int',['pointer','pointer','pointer','pointer']);
    const present=bind('SDL_RenderPresent','void',['pointer']);
    const zero=ptr(0), queue=[], scopes=new Map();
    let page=null, output=null, active=null, offered=null, visit=null;
    let internal=false, ready=false, version=0, revision=0, mode='overlay';

    function rect(pointer) {return [0,4,8,12].map(offset=>pointer.add(offset).readS32());}
    function inside(a,b) {
        return b[2]>0&&b[3]>0&&b[0]>=a[0]&&b[1]>=a[1]&&b[0]+b[2]<=a[0]+a[2]&&b[1]+b[3]<=a[1]+a[3];
    }
    function crosses(a,b) {
        return a[0]<b[0]+b[2]&&b[0]<a[0]+a[2]&&a[1]<b[1]+b[3]&&b[1]<a[1]+a[3];
    }
    function region(view,box) {
        const [x,y,w,h]=box;
        const bytes=new Uint8Array(w*h*4);
        for(let j=0;j<h;j++) bytes.set(new Uint8Array(view.base.add((y+j)*view.pitch+x*4).readByteArray(w*4)),j*w*4);
        return bytes;
    }
    function view(texture, area, source, pitch) {
        const out=Memory.alloc(12);
        if(query(texture,out,zero,out.add(4),out.add(8))!==0) return null;
        const format=out.readU32(),w=out.add(4).readS32(),h=out.add(8).readS32();
        if(![0x16161804,0x16362004].includes(format)||w>1280||h>480||pitch!==w*4||
                !inside([0,0,w,h],area)) return null;
        return {texture,pitch,base:source.sub(area[1]*pitch+area[0]*4)};
    }
    function paint(data,translated) {
        const {page,box,mask}=data;
        const [x,y,w,h]=box, bytes=region(page.view,box), size=w*4;
        if(translated){
            for(const [sx,sy,sw,sh] of page.painted) {
                const source=(sy-page.bounds[1])*page.bounds[2]*4+(sx-page.bounds[0])*4;
                const target=(sy-y)*size+(sx-x)*4;
                for(let j=0;j<sh;j++) bytes.set(page.base.subarray(source+j*page.bounds[2]*4,
                    source+j*page.bounds[2]*4+sw*4),target+j*size);
            }
            for(let j=0;j<h;j++) for(let i=0;i<w;i++) {
                const alpha=mask[j*w+i],at=j*size+i*4;
                if(alpha) for(let channel=0;channel<3;channel++)
                    bytes[at+channel]=Math.round((bytes[at+channel]*(255-alpha)+page.ink[channel]*alpha)/255);
            }
        }
        const area=Memory.alloc(16), buffer=Memory.alloc(bytes.length);
        box.forEach((value,index)=>area.add(index*4).writeS32(value));
        buffer.writeByteArray(bytes);
        if(update(page.view.texture,area,buffer,size)!==0) throw Error('System3 rejected the native message rectangle');
    }
    function redraw() {
        if(!output || clear(output.renderer)!==0 || copy(output.renderer,output.texture,zero,zero)!==0)
            throw Error('System3 rejected the native render commit');
        present(output.renderer);
    }
    function snapshot(unit, location) {
        send({type:'presentation_snapshot',version:++version,units:unit?[unit]:[],visit:location,overlay_required:!unit});
    }
    function restore() {
        if(!active)return;
        const old=active;
        active=null;
        internal=true;
        try {paint(old,false);} finally {internal=false;}
    }
    function invalidate() {
        restore();
        if(page&&ready) snapshot(null);
        page=offered=null;
    }
    function scoped(rva,begin,finish) {
        attach(main.base.add(rva),{onEnter(args) {
            const previous=scopes.get(this.threadId);
            this.previous=previous;
            const current=begin.call(this,args);
            if(current) scopes.set(this.threadId,current);
        },onLeave() {
            if(this.previous) scopes.set(this.threadId,this.previous);else scopes.delete(this.threadId);
            finish?.call(this);
        }});
    }
    scoped(layout.clear_text.address,function(args) {
        invalidate();
        const index=args[0].toInt32();
        if(index<1||index>10||!args[1].toInt32())return null;
        const object=this.context.ecx;
        const [left,top,right,bottom]=rect(object.add(layout.clear_text.rect+index*layout.clear_text.stride));
        page={id:++revision,index,object,bounds:[left,top,right-left+1,bottom-top+1],rows:[],painted:[]};
        return 'clear';
    });
    scoped(contract.prompt,function(args) {
        if(page?.base&&page.object.equals(this.context.ecx)&&page.index===args[0].toInt32())return 'prompt';
    });
    for(const rva of [layout.text_windows.open,layout.text_windows.close,layout.open_menu])
        attach(main.base.add(rva),function(){invalidate();});

    attach(address('SDL_UpdateTexture'),{onEnter(args) {
        if(internal||!page)return;
        if(args[1].isNull()) {
            if(page.view?.texture.equals(args[0]))invalidate();
            return;
        }
        const area=rect(args[1]),phase=scopes.get(this.threadId);
        if(phase==='clear' && area.every((value,index)=>value===page.bounds[index])) {
            this.background={page,observed:view(args[0],area,args[2],args[3].toInt32())};
            return;
        }
        if(!page.view?.texture.equals(args[0])||!crosses(page.bounds,area))return;
        if(!inside(page.bounds,area)||!page.view.base.add(area[1]*page.view.pitch+area[0]*4).equals(args[2])||
                page.view.pitch!==args[3].toInt32()) {invalidate();return;}
        if(phase?.page===page) this.draw={scope:phase,area};
        else if(phase==='prompt'&&area[2]===16&&area[3]===16) this.prompt={page,area};
        else invalidate();
    },onLeave(result) {
        if(result.toInt32()!==0)return;
        if(this.draw?.scope.page===page) this.draw.scope.painted.push(this.draw.area);
        if(this.prompt?.page===page) page.prompt=this.prompt.area;
        if(!this.background||this.background.page!==page||!this.background.observed)return;
        page.view=this.background.observed;
        page.base=region(page.view,page.bounds);
    }});
    attach(address('SDL_RenderCopy'),{onEnter(args) {
        if(internal||!page?.view||!args[1].equals(page.view.texture)||!args[2].isNull()||!args[3].isNull()||
                !this.returnAddress.equals(main.base.add(contract.copy_return))) return;
        output=null;
        this.commit={texture:args[1],renderer:args[0],thread:this.threadId};
    },onLeave(result) {
        if(this.commit&&result.toInt32()===0) output=this.commit;
    }});
    attach(address('SDL_RenderPresent'),{onEnter(args) {
        if(!internal&&page?.prompt&&output?.renderer.equals(args[0])&&output.texture.equals(page.view.texture)&&
                this.returnAddress.equals(main.base.add(contract.present_return))) {page.committed=true;schedule();}
    }});
    for(const [name,field] of [['SDL_DestroyRenderer','renderer'],['SDL_DestroyTexture','texture']])
        attach(address(name),{onEnter(args) {
            if(output?.[field].equals(args[0])) {active=null;output=null;invalidate();}
        }});

    function command(message) {
        const applied=[];
        let error='';
        try {
            if(message.action==='mode'||message.action==='clear'||message.action==='invalidate_ui'){
                if(message.action==='mode'&&message.mode!=='overlay'&&message.mode!=='embedded') throw Error('Unknown mode');
                if(message.mode!=='embedded'&&active){restore();redraw();}
                if(message.action==='mode')mode=message.mode;
            } else if(message.action==='snapshot') snapshot(offered,visit);
            else if(message.action==='apply'&&mode==='embedded'){
                const item=message.units.find(unit=>offered?.id===unit.id&&offered.revision===unit.revision&&offered.source===unit.source);
                if(item) {
                    const [x,y]=page.bounds, mask=item.native_mask;
                    if(!Array.isArray(mask)||mask.length!==offered.width*offered.height) {
                        if(active){restore();redraw();}
                        throw Error('The complete translation does not fit the native message window');
                    }
                    active={page,mask,box:[x,y,offered.width,offered.height]};
                    try {
                        internal=true;
                        try {paint(active,true);} finally {internal=false;}
                        redraw();
                    } catch(failure) {
                        restore();
                        redraw();
                        throw failure;
                    }
                    applied.push(item.id);
                }
            }
        } catch(failure){error=String(failure);}
        if(error&&message.action==='apply')snapshot(null);
        if(message.request_id)send({type:'presentation_result',request_id:message.request_id,mode,error,applied_unit_ids:applied});
        message.finish?.(error);
    }
    attach(address('SDL_Delay'),{onEnter(){
        if(!output||output.thread!==this.threadId||internal)return;
        while(queue.length)command(queue.shift());
    }});
    return {
        beginDraw(thread,frame) {
            if(!page?.base||frame.layer!==0)return;
            if(page.prompt){invalidate();return;}
            const owned=page.object.equals(frame.object)&&inside(page.bounds,[frame.x,frame.y,1,frame.height]);
            const scope={page:owned?page:null,previous:scopes.get(thread),painted:[]};
            scopes.set(thread,scope);
            return scope;
        },
        endDraw(thread,scope,row) {
            if(!scope)return;
            if(scope.previous)scopes.set(thread,scope.previous);else scopes.delete(thread);
            if(!page||page!==scope.page||!scope.painted.length)return;
            if(!row){invalidate();return;}
            const bounds=[row.x,row.y,row.end-row.x,row.height];
            if(inside(page.bounds,bounds)&&scope.painted.some(area=>inside(area,bounds))) {
                page.rows.push(row);
                page.painted.push(...scope.painted);
            } else invalidate();
        },
        unit(visible) {
            if(!page?.committed||!page.rows.length||!page.painted.length||visible.length!==page.rows.length||
                    visible.some(row=>row.layer!==0||!page.rows.some(other=>row.owner===other.owner&&
                        row.text===other.text&&row.x===other.x&&row.y===other.y))) return null;
            const [,y,w]=page.bounds,h=page.prompt[1]-y;
            const box=[page.bounds[0],y,w,h];
            const size=page.rows[0].height;
            if(size<8||size>72||h<size||page.rows.some(row=>row.height!==size)||page.painted.some(area=>!inside(box,area)))return null;
            if(!page.ink){
                const current=region(page.view,page.bounds);
                let strongest=0;
                for(const [x,y,w,h] of page.painted) for(let j=0;j<h;j++) for(let i=0;i<w;i++){
                    const at=((y-page.bounds[1]+j)*page.bounds[2]+x-page.bounds[0]+i)*4;
                    const delta=[0,1,2].reduce((sum,c)=>sum+Math.abs(current[at+c]-page.base[at+c]),0);
                    if(delta>strongest){strongest=delta;page.ink=Array.from(current.subarray(at,at+3));}
                }
            }
            if(!page.ink)return null;
            if(new Set(visible.map(row=>row.y)).size!==visible.length)return null;
            const source=[...visible].sort((a,b)=>a.y-b.y).map(row=>row.text).join('\n').trim();
            const family=visible[0].font_family;
            return source ? {id:'system3_sdl:message',revision:page.id,source,role:'dialogue',width:w,height:h,size,
                typography:family&&visible.every(row=>row.font_family===family)?{font:{id:'sdl_ttf:'+family,family}}:undefined} : null;
        },
        publish(unit,location){
            if(!unit&&active)queue.push({action:'clear'});
            offered=unit||null;visit=location;
            if(unit&&!ready){ready=true;send({type:'presentation_ready',overlay_required:true});}
            if(ready)snapshot(unit,location);
        },
        enqueue(message){queue.push(message);},
        shutdown(){
            queue.length=0;
            if(!active)return Promise.resolve();
            return new Promise((resolve,reject)=>{
                const timeout=setTimeout(()=>reject(Error('System3 did not restore its message rectangle')),2000);
                queue.push({action:'mode',mode:'overlay',finish(error){clearTimeout(timeout);error?reject(Error(error)):resolve();}});
            });
        },
    };
};
