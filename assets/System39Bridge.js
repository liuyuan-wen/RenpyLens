"use strict";

function intersection(a,b){const x=Math.max(a[0],b[0]),y=Math.max(a[1],b[1]);
    const right=Math.min(a[0]+a[2],b[0]+b[2]),bottom=Math.min(a[1]+a[3],b[1]+b[3]);
    return right>x&&bottom>y?[x,y,right-x,bottom-y]:null;}
function subtract(a,b){const i=intersection(a,b);if(!i)return [a];
    return [[a[0],a[1],a[2],i[1]-a[1]],[a[0],i[1]+i[3],a[2],a[1]+a[3]-i[1]-i[3]],
        [a[0],i[1],i[0]-a[0],i[3]],[i[0]+i[2],i[1],a[0]+a[2]-i[0]-i[2],i[3]]].filter(r=>r[2]>0&&r[3]>0);}

function validateSpriteHookSpans(instructions,sites){
    const byAddress=new Map(instructions.map(i=>[i.rva,i]));
    for(const site of sites){
        let end=site;
        while(end-site<5){const instruction=byAddress.get(end);
            if(!instruction||instruction.mnemonic==='ret')throw Error('Sprite hook lacks a safe instruction span');
            end+=instruction.size;
        }
        if(instructions.some(i=>i.target>site&&i.target<end))throw Error('Incoming jump enters the sprite hook patch span');
    }
}

class System39Composition {
    constructor(){this.targets=new Map();}
    update(target,rect,operations){
        if(rect.length!==4||rect.some(n=>!Number.isFinite(n))||rect[2]<=0||rect[3]<=0)throw Error('Invalid native dirty rectangle');
        const next=[];
        for(const value of this.targets.get(target)||[])for(const fragment of subtract(value.destination_rect,rect)){
            const [x,y,w,h]=fragment;
            next.push({...value,destination_rect:fragment,source_rect:[value.source_rect[0]+x-value.destination_rect[0],
                value.source_rect[1]+y-value.destination_rect[1],w,h]});
        }
        for(const value of operations){
            if(value.destination!==target)throw Error('Sprite copy target differs from its composition');
            const clip=intersection(value.destination_rect,rect);
            if(!clip||JSON.stringify(clip)!==JSON.stringify(value.destination_rect))throw Error('Sprite copy exceeds native dirty clip');
            next.push(value);
        }
        this.targets.set(target,next);
    }
    members(target){return this.targets.get(target)||[];}
}

// Only completed text paints are retained. A completed native graphics copy makes
// them current; string parameters and hidden sprite buffers are never pages.
class System39Page {
    constructor(textType) {
        this.textType=textType;this.objects=new Map();this.generations=new Map();
        this.dimensions=new Map();this.serial=0;this.last=null;this.visit=0;
        this.visibleSerial=0;
        this.supported=true;this.episode=0;this.limitation=null;this.diagnostics=[];
    }
    create(id,width,height) {
        this.objects.delete(id);
        this.generations.set(id,(this.generations.get(id)||0)+1);
        this.dimensions.set(id,{width,height});
    }
    remove(id,count=1) {
        if (!Number.isInteger(count)||count<0) throw new Error("Invalid native sprite deletion range");
        for(const key of this.objects.keys()) if(key>=id&&key<id+count) this.objects.delete(key);
        for(const key of this.dimensions.keys()) if(key>=id&&key<id+count) this.dimensions.delete(key);
    }
    object(meta) {
        if(!meta||meta.kind!==this.textType) return null;
        let value=this.objects.get(meta.id);
        if(!value||value.pointer!==meta.pointer) {
            value={id:meta.id,pointer:meta.pointer,generation:this.generations.get(meta.id)||0,rows:new Map()};
            this.objects.set(meta.id,value);
        }
        return value;
    }
    paint(meta,row) {
        const value=this.object(meta);
        if(!value||!row.bytes.length) return;
        value.rows.set(row.y+"/"+row.x,{...row,bytes:Array.from(row.bytes),serial:++this.serial});
    }
    clear(meta) { const value=this.object(meta);if(value)value.rows.clear(); }
    unsupported(details){
        this.visibleSerial=0;
        if(!this.supported){this.limitation.count++;return null;}
        this.supported=false;this.last=null;
        this.limitation={reason:'partial_clip',episode:++this.episode,count:1,...details};
        this.diagnostics.push({type:'system39_diagnostic',event:'unsupported',...this.limitation});
        return {type:'render_page',rows:[],visit:'sact/'+ ++this.visit};
    }
    takeDiagnostics(){return this.diagnostics.splice(0);}
    supportStatus(){return {supported:this.supported,episodes:this.episode,last_limitation:this.limitation};}
    present(readMeta,members) {
        if(!Array.isArray(members))throw Error('Actual completed composition membership is required');
        const rows=[];
        for(const value of this.objects.values()) {
            const meta=readMeta(value.pointer);
            if(!meta||meta.id!==value.id||meta.kind!==this.textType||!meta.show||meta.alpha<=0)continue;
            const size=this.dimensions.get(value.id);
            for(const row of value.rows.values()) {
                const owned=members.filter(m=>m.object_pointer===value.pointer&&m.generation===value.generation);
                if(!owned.length)continue;
                if(!(row.height>0))throw Error('Actual displayed font height was not observed');
                const rect=[row.x,row.y,row.end_x-row.x,row.height];
                const clips=owned.map(m=>m.source_rect).filter(r=>intersection(rect,r));
                if(!clips.length)continue;
                let missing=[rect];for(const clip of clips)missing=missing.flatMap(r=>subtract(r,clip));
                const details={object:value.id,generation:value.generation,target:owned[0].destination,
                    source_rect:rect,regions:owned.map(m=>({source:m.source,source_rect:m.source_rect,destination_rect:m.destination_rect})),missing};
                if(missing.length)return this.unsupported(details);
                if(size&&(row.y<0||row.y>=size.height||row.x>=size.width||row.end_x<=0))continue;
                if(size&&(row.x<0||row.end_x>size.width))return this.unsupported({...details,size,
                    missing:subtract(rect,[0,0,size.width,size.height])});
                rows.push({...row,dc:String(value.id)+"/"+value.generation,
                    object:value.id,generation:value.generation,priority:meta.priority,
                    x:meta.x+row.x,y:meta.y+row.y});
            }
        }
        rows.sort((a,b)=>a.y-b.y||a.x-b.x||a.priority-b.priority||a.object-b.object);
        this.visibleSerial=rows.length===1?rows[0].serial:0;
        if(!this.supported){this.supported=true;this.diagnostics.push({type:'system39_diagnostic',event:'restored',
            reason:'partial_clip',episode:this.episode,count:this.limitation.count});}
        const signature=JSON.stringify(rows);
        if(signature===this.last||this.last===null&&!rows.length)return null;
        this.last=signature;
        return {type:"render_page",rows:rows.map(({serial,...row})=>row),visit:"sact/"+ ++this.visit};
    }
}

function startSystem39Bridge() {
    const config=globalThis.RENPYLENS_SYSTEM39, page=new System39Page(config.layout.text_type);
    const hooks=[],frames=new Map(),clears=new Map(),knownCharsets=new Set(),compositions=new Map(),operations=new Map();
    const canvas=new System39Composition(),submissions=new Map();
    let compositionSerial=0,operationSerial=0;
    let installed=false,closed=false,error="",glyphHook=false,getCharset=null,getAcp=null,module=null;
    let presentation=null;
    let routeAtView=null,routeSeen=false,routeLimit=config.route?.limit||0;
    function report(value) {
        const message=String(value);
        if(error!==message){error=message;send({type:"bridge_error",message:"SACT text sprites: "+message});}
    }
    function guarded(fn) { return function(){try{fn.call(this);}catch(e){report(e);}}; }
    function trace(value){if(typeof globalThis.RENPYLENS_SYSTEM39_TRACE==='function')globalThis.RENPYLENS_SYSTEM39_TRACE(value);}
    function installRoute(main) {
        const spec=config.route;
        if(routeSeen||!spec||main.name.toLowerCase()!==spec.module.toLowerCase())return;
        routeSeen=true;
        let first=null,current=null,view=null;
        function read(vm) {
            const stream=vm.add(8),range=Process.findRangeByAddress(stream);
            if(!range?.protection.startsWith('r')||stream.add(0x40).compare(range.base.add(range.size))>0)return null;
            const base=stream.add(0x38).readPointer(),position=stream.add(0x3c).readU32();
            const memory=Process.findRangeByAddress(base),end=memory?.base.add(memory.size);
            if(!memory?.protection.startsWith('r')||base.add(16).compare(end)>0||base.readU32()!==0x30383353)return null;
            const start=base.add(4).readU32(),size=base.add(8).readU32(),page=base.add(12).readU32();
            const expected=spec.pages[page];
            if(!expected||expected.size!==size||start<18||position<start||position>=size||base.add(size).compare(end)>0)return null;
            return {base,position,start,size,page,expected};
        }
        try {
            for(const part of [spec.fetch,spec.literal,spec.wait])
                globalThis.RenpyLensValidateEntry(main.base.add(part.rva),part);
            hooks.push(Interceptor.attach(main.base.add(spec.literal.rva),function () {
                current=null;
                if(closed||!routeLimit||first)return;
                view=null;
                try {
                    const cursor=read(this.context.ecx);
                    if(cursor&&cursor.position>=cursor.start+2&&cursor.base.add(cursor.position-2).readU16()===0x212f)
                        first={...cursor,vm:this.context.ecx,serial:page.serial};
                } catch (_) {first=null;}
            }));
            hooks.push(Interceptor.attach(main.base.add(spec.wait.rva),function () {
                const anchor=first;
                first=null;current=null;
                if(closed||!routeLimit||!anchor)return;
                try {
                    const vm=this.context.ecx,cursor=read(vm);
                    if(!cursor||!anchor.vm.equals(vm)||!anchor.base.equals(cursor.base)||anchor.page!==cursor.page||
                        cursor.position<=anchor.position||cursor.position-anchor.position>1025||cursor.base.add(cursor.position-1).readU8()!==0x41)return;
                    const sha256=Checksum.compute('sha256',cursor.base.readByteArray(cursor.size));
                    if(sha256!==cursor.expected.sha256)return;
                    const proof={page:cursor.page,first:anchor.position-2,position:cursor.position,sha256};
                    current={proof,vm,base:cursor.base,serial:anchor.serial};
                    trace({type:'system39_dialogue_wait',...proof});
                    const committed=view;
                    view=null;
                    if(committed?.anchor!==anchor||frames.size||compositions.size||submissions.size||
                        committed.serial!==page.serial||committed.members!==canvas.members(committed.target))return;
                    const owner=page.objects.get(committed.row.object);
                    const meta=owner&&readMeta(ptr(owner.pointer));
                    const row=owner&&[...owner.rows.values()].find(row=>row.serial===page.visibleSerial);
                    if(!meta?.show||meta.alpha<=0||meta.kind!==config.layout.text_type||
                        meta.id!==committed.row.object||owner.generation!==committed.row.generation||
                        !row||row.x+meta.x!==committed.row.x||row.y+meta.y!==committed.row.y)return;
                    send({type:'system39_lookahead',visit:committed.visit,route:proof});
                } catch (_) {current=null;}
            }));
            routeAtView=(payload,target,members)=>{
                if(!payload){
                    if(view&&(view.target!==target||view.members!==members))view=null;
                    return null;
                }
                const row=payload.rows?.length===1?payload.rows[0]:null;
                view=row&&first&&page.visibleSerial>first.serial?
                    {anchor:first,visit:payload.visit,row,target,members,serial:page.serial}:null;
                if(!routeLimit||!current)return null;
                const {proof,vm,base,serial}=current;
                if(!row||page.visibleSerial<=serial)return null;
                try {
                    const active=read(vm);
                    if(!active||!active.base.equals(base)||active.page!==proof.page||active.position!==proof.position)return null;
                    return Checksum.compute('sha256',base.readByteArray(active.size))===proof.sha256 ? proof : null;
                } catch (_) {return null;}
            };
        } catch (_) {routeAtView=null;}
    }
    function readMeta(pointer) {
        if(pointer.isNull())return null;
        const l=config.layout, range=Process.findRangeByAddress(pointer);
        if(!range||!range.protection.includes("r")||pointer.add(l.cursor_y+4).compare(range.base.add(range.size))>0)return null;
        return {pointer:String(pointer),id:pointer.add(l.identity).readS32(),kind:pointer.add(l.kind).readS32(),
            show:!!pointer.add(l.show).readU8(),alpha:pointer.add(l.alpha).readS32(),
            x:pointer.add(l.x).readS32(),y:pointer.add(l.y).readS32(),priority:pointer.add(l.priority).readS32()};
    }
    function bytes(pointer) {
        const range=Process.findRangeByAddress(pointer);
        if(!range||!range.protection.includes("r"))throw new Error("Unreadable native display string");
        const count=Math.min(32768,Number(range.base.add(range.size).sub(pointer)));
        const values=new Uint8Array(pointer.readByteArray(count));
        const end=values.indexOf(0);
        if(end<0)throw new Error("Native display string has no bounded terminator");
        return Array.from(values.slice(0,end));
    }
    function top(thread) {const values=frames.get(thread);return values&&values[values.length-1];}
    function callSite(site,target) {
        const address=module.base.add(site), instruction=Instruction.parse(address);
        if(instruction.mnemonic!=="call"||instruction.operands[0]?.type!=="imm"||
            !ptr(instruction.operands[0].value).equals(module.base.add(target)))throw new Error("Native SACT call boundary differs");
        return instruction.next;
    }
    function validateFunctionSites(spec,sites){
        const decoded=[];let cursor=module.base.add(spec.rva),end=cursor.add(spec.size);
        while(cursor.compare(end)<0){const instruction=Instruction.parse(cursor);
            decoded.push({rva:cursor.sub(module.base).toUInt32(),size:instruction.size,mnemonic:instruction.mnemonic,
                target:instruction.mnemonic.startsWith('j')&&instruction.operands[0]?.type==='imm'?
                    ptr(instruction.operands[0].value).sub(module.base).toUInt32():undefined});
            cursor=instruction.next;
        }
        if(!cursor.equals(end)||decoded[decoded.length-1]?.mnemonic!=='ret')throw Error('Native consumer boundary differs');
        validateSpriteHookSpans(decoded,sites);
    }
    function installGlyph() {
        if(glyphHook||closed)return;
        const gdi=Process.findModuleByName("gdi32.dll"),kernel=Process.findModuleByName("kernel32.dll");
        if(!gdi||!kernel)return;
        getCharset=new NativeFunction(gdi.getExportByName("GetTextCharset"),"int",["pointer"],"stdcall");
        getAcp=new NativeFunction(kernel.getExportByName("GetACP"),"uint",[],"stdcall");
        const typeface=globalThis.RenpyLensGdiTypeface(gdi);
        hooks.push(Interceptor.attach(gdi.getExportByName("TextOutA"),{onEnter(args){try{
            const caller=Process.findModuleByAddress(this.returnAddress);
            if(!caller||caller.name.toLowerCase()!=="drawtext.dll")return;
            const charset=getCharset(args[0]);
            if(charset<0)return;
            knownCharsets.add(charset);
            const frame=top(this.threadId);
            if(frame) {
                if(frame.charset!==undefined&&frame.charset!==charset)throw new Error("A display run mixes font encodings");
                frame.charset=charset;
                frame.faces.add(typeface(args[0]));
            }
        }catch(e){report(e);}}}));
        glyphHook=true;
    }
    function install(m) {
        installGlyph();
        if(installed||closed||m.name.toLowerCase()!==config.module.toLowerCase())return;
        if(Process.pointerSize!==4)throw new Error("SACT requires its verified ia32 ABI");
        module=m;
        for(const value of Object.values(config.exports))globalThis.RenpyLensValidateEntry(m.base.add(value.rva),value);
        for(const value of [config.renderer,config.clear,config.composition,config.sprite_paint,config.operation_complete,config.update_presenter])globalThis.RenpyLensValidateEntry(m.base.add(value.rva),value);
        validateFunctionSites(config.sprite_paint,[...config.operations.map(value=>value.call),config.operation_complete.rva]);
        validateFunctionSites(config.update_presenter,[config.update_presenter.copy_prepare,config.update_presenter.copy_call+3]);
        const returns=new Set(config.renderer_calls.map(site=>String(callSite(site,config.renderer.rva))));
        hooks.push(Interceptor.attach(m.base.add(config.renderer.rva),guarded(function(){
            const x=this.context,ret=x.esp.readPointer();
            if(!returns.has(String(ret)))throw new Error("An unsupported caller entered the SACT text renderer");
            const meta=readMeta(x.ecx);
            if(!meta||meta.kind!==config.layout.text_type)return;
            presentation?.invalidate(record=>record.object===meta.id);
            page.object(meta);
            const values=frames.get(this.threadId)||[];
            values.push({pointer:x.ecx,meta,source:x.esp.add(4).readPointer(),
                bytes:bytes(x.esp.add(4).readPointer()),x:x.ecx.add(config.layout.cursor_x).readS32(),
                y:x.ecx.add(config.layout.cursor_y).readS32(),align:x.esp.add(32).readS32(),ret:String(ret),anchor:false,faces:new Set()});
            frames.set(this.threadId,values);
        })));
        const metric=m.base.add(config.font_height);
        if(metric.sub(3).readU8()!==0xff||metric.sub(2).readU8()!==0x50||metric.sub(1).readU8()!==0x24)
            throw Error('SACT font measurement result differs');
        hooks.push(Interceptor.attach(metric,guarded(function(){const frame=top(this.threadId);if(frame)frame.height=this.context.eax.toInt32();})));
        const anchor=Instruction.parse(m.base.add(config.anchor_call));
        if(anchor.mnemonic!=="call")throw new Error("SACT actual string paint call differs");
        hooks.push(Interceptor.attach(anchor.address,guarded(function(){
            const frame=top(this.threadId),x=this.context;
            if(!frame||!x.edi.equals(frame.pointer)||!x.esp.add(12).readPointer().equals(frame.source))return;
            frame.x=x.esp.add(4).readS32();frame.y=x.esp.add(8).readS32();frame.surface=String(x.esp.readPointer());frame.anchor=true;
        })));
        for(const site of config.renderer_calls) {
            const address=callSite(site,config.renderer.rva);
            hooks.push(Interceptor.attach(address,guarded(function(){
                const values=frames.get(this.threadId),frame=values&&values[values.length-1];
                if(!frame||frame.ret!==String(address))return;
                values.pop();if(!values.length)frames.delete(this.threadId);
                if(frame.align===1&&!frame.anchor)throw new Error("The actual aligned text position was not observed");
                const charset=frame.charset!==undefined?frame.charset:knownCharsets.size===1?[...knownCharsets][0]:undefined;
                if(frame.bytes.length&&charset===undefined)throw new Error("The displayed font encoding is not known");
                page.paint(frame.meta,{bytes:frame.bytes,charset,
                    surface:frame.surface,font_family:frame.faces.size===1?[...frame.faces][0]:undefined,
                    encoding:charset===1?"cp"+getAcp():undefined,x:frame.x,y:frame.y,
                    height:frame.height,end_x:frame.pointer.add(config.layout.cursor_x).readS32()});
                trace({type:'text_paint_complete',writer:'normal',object:frame.meta.id,object_pointer:frame.meta.pointer,
                    generation:page.generations.get(frame.meta.id)||0,surface:frame.surface||null,
                    position:[frame.x,frame.y],height:frame.height,charset,bytes:frame.bytes});
            })));
        }
        const compositionReturns=new Set(config.composition_calls.map(site=>String(callSite(site,config.composition.rva))));
        function values(pointer,count){const out=[];for(let i=0;i<count;i++)out.push(pointer.add(i*4).readS32());return out;}
        function current(thread){const list=compositions.get(thread)||[];return list[list.length-1];}
        hooks.push(Interceptor.attach(m.base.add(config.composition.rva),guarded(function(){
            const x=this.context,ret=String(x.esp.readPointer());if(!compositionReturns.has(ret))throw Error('Unknown SACT composition caller');
            const list=compositions.get(this.threadId)||[];
            const frame={composition:++compositionSerial,ret,target:String(x.ecx.readPointer()),manager:String(x.ecx.add(4).readPointer()),rect:values(x.esp.add(4),4),members:[]};
            list.push(frame);compositions.set(this.threadId,list);trace({type:'composition_begin',...frame});
        })));
        for(const site of config.composition_calls){const after=callSite(site,config.composition.rva);
            hooks.push(Interceptor.attach(after,guarded(function(){
                const list=compositions.get(this.threadId),frame=current(this.threadId);
                if(!frame||frame.ret!==String(after))return;list.pop();if(!list.length)compositions.delete(this.threadId);
                canvas.update(frame.target,frame.rect,frame.members);
                trace({type:'composition_complete',...frame});
            })));
        }
        for(const operation of config.operations){const after=callSite(operation.call,operation.target);
            hooks.push(Interceptor.attach(m.base.add(operation.call),guarded(function(){
                const x=this.context,frame=current(this.threadId);if(!frame)throw Error('Actual sprite copy outside known composition');
                const meta=readMeta(x.esi);if(!meta)return;
                const owner=page.objects.get(meta.id);
                const member={order:++operationSerial,composition:frame.composition,call:operation.call,
                    ret:String(after),destination:String(x.esp.readPointer()),source:String(x.esp.add(12).readPointer()),
                    object:meta.id,object_pointer:meta.pointer,kind:meta.kind,priority:meta.priority,
                    object_position:[meta.x,meta.y],generation:owner&&owner.pointer===meta.pointer?owner.generation:null,
                    destination_rect:[...values(x.esp.add(4),2),...values(x.esp.add(24),2)],source_rect:values(x.esp.add(16),4)};
                presentation?.copying(member);
                operations.set(this.threadId,member);
            })));
        }
        // All six completed copies join here before releasing their source.
        // A hook on the final add-esp would overwrite this incoming jump target.
        hooks.push(Interceptor.attach(m.base.add(config.operation_complete.rva),guarded(function(){
            const value=operations.get(this.threadId),frame=current(this.threadId);
            if(!value||!frame||value.composition!==frame.composition)return;
            operations.delete(this.threadId);frame.members.push(value);trace({type:'composition_member',...value,return_value:this.context.eax.toInt32()});
        })));
        const clearReturns=new Set(config.clear_calls.map(site=>String(callSite(site,config.clear.rva))));
        hooks.push(Interceptor.attach(m.base.add(config.clear.rva),guarded(function(){
            const x=this.context,ret=x.esp.readPointer();
            if(clearReturns.has(String(ret))){
                const meta=readMeta(x.ecx);
                if(meta)presentation?.invalidate(record=>record.object===meta.id);
                clears.set(this.threadId,{pointer:x.ecx,ret:String(ret)});
            }
        })));
        for(const site of config.clear_calls){
            const address=callSite(site,config.clear.rva);
            hooks.push(Interceptor.attach(address,guarded(function(){
                const value=clears.get(this.threadId);
                if(value&&value.ret===String(address)){
                    clears.delete(this.threadId);const meta=readMeta(value.pointer);page.clear(meta);
                    if(meta)trace({type:'text_clear_complete',object:meta.id,object_pointer:meta.pointer,generation:page.generations.get(meta.id)||0});
                }
            })));
        }
        for(const name of ["CreateTextSprite","CreateSprite","Delete","SpriteDeleteCount"]){
            hooks.push(Interceptor.attach(m.base.add(config.exports[name].rva),guarded(function(){
                const stack=this.context.esp,id=stack.add(4).readS32();
                const count=name==='SpriteDeleteCount'?stack.add(8).readS32():1;
                presentation?.invalidate(record=>record.object>=id&&record.object<id+count);
                if(name==="CreateTextSprite")page.create(id,stack.add(16).readS32(),stack.add(20).readS32());
                else if(name==="CreateSprite")page.create(id);
                else page.remove(id,name==="Delete"?1:stack.add(8).readS32());
                trace(name==='CreateTextSprite'||name==='CreateSprite'?
                    {type:'sprite_create',api:name,object:id,generation:page.generations.get(id)||0}:
                    {type:'sprite_delete',api:name,object:id,count:name==='Delete'?1:stack.add(8).readS32()});
            })));
        }
        const publishers=[{name:'draw',call:config.copy_call,prepare:config.copy_prepare,register:'ebp',opcode:0xcd},
            {name:'update_loop',call:config.update_presenter.copy_call,prepare:config.update_presenter.copy_prepare,register:'ebx',opcode:0xcb}];
        for(const publisher of publishers){
        const copy=m.base.add(publisher.call),copyInstruction=Instruction.parse(copy);
        if(copy.readU8()!==0xff||copy.add(1).readU8()!==0x52||copy.add(2).readU8()!==0x2c||copyInstruction.mnemonic!=="call")
            throw new Error("SACT native graphics submission differs");
        const prepare=m.base.add(publisher.prepare);
        if(!prepare.add(2).equals(copy)||prepare.readU8()!==0x8b||prepare.add(1).readU8()!==publisher.opcode)
            throw Error('SACT graphics target preparation differs');
        // The two-byte mov plus three-byte call form one safe five-byte span;
        // intercepting the call itself would overlap the completed-copy hook.
        hooks.push(Interceptor.attach(prepare,guarded(function(){submissions.set(this.threadId+'/'+publisher.call,
            {presenter:publisher.name,copy_call:publisher.call,target:String(this.context[publisher.register]),rect:values(this.context.esp,4)});}))); 
        hooks.push(Interceptor.attach(copyInstruction.next,guarded(function(){
            // A renderer may run a typewriter animation with intermediate Draw
            // calls. Its complete future string cannot be published then.
            const key=this.threadId+'/'+publisher.call,completed=submissions.get(key);submissions.delete(key);
            // The presenter also branches to this common epilogue when its
            // dirty union is empty. No graphics copy completed on that path.
            if(!completed)return;
            trace({type:'composition_present',...completed,members:canvas.members(completed.target),text_inflight:frames.size});
            if(frames.size)return;
            const members=canvas.members(completed.target);
            const payload=page.present(pointer=>readMeta(ptr(pointer)),members);
            for(const diagnostic of page.takeDiagnostics())send(diagnostic);
            const route=routeAtView?.(payload,completed.target,members);
            if(payload)send(route ? {...payload,route} : payload);
            presentation?.presented(payload,members);
        })));
        }
        installed=true;send({type:"hook_ready"});
        if(config.presentation){
            presentation=globalThis.createSystem39Presentation(config.presentation,m,readMeta);
            send({type:'presentation_ready',overlay_required:true});
        }
    }
    const modules=Process.attachModuleObserver({onAdded(m){try{installRoute(m);install(m);}catch(e){report(e);}}});
    rpc.exports={status(){return {loaded:installed||!!error,hooked:installed,error,objects:page.objects.size,support:page.supportStatus()};},
        configureprefetch(count){routeLimit=count;},
        presentation(message){if(!presentation)throw Error('SACT presentation is unavailable');return presentation.command(message);},
        async shutdown(){await presentation?.shutdown();closed=true;modules.detach();for(const hook of hooks)hook.detach();hooks.length=0;
            frames.clear();clears.clear();compositions.clear();operations.clear();submissions.clear();canvas.targets.clear();page.objects.clear();}};
}

if(typeof module!=="undefined")module.exports={System39Page,System39Composition,validateSpriteHookSpans};
if(typeof Process!=="undefined")startSystem39Bridge();
