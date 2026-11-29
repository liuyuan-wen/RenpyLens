"use strict";

globalThis.RenpyLensYurisPresentation = function(main,config,send,attach,story) {
    const {layout,message_image:contract}=config;
    const user=Process.getModuleByName("user32.dll");
    const kernel=Process.getModuleByName("kernel32.dll");
    const api=(m,name,result,args)=>new NativeFunction(m.getExportByName(name),result,args,"stdcall");
    const post=api(user,"PostMessageW","bool",["pointer","uint","pointer","pointer"]);
    const register=api(user,"RegisterWindowMessageW","uint",["pointer"]);
    const getWindow=api(user,"GetActiveWindow","pointer",[]);
    const decode=api(kernel,"MultiByteToWideChar","int",["uint","uint","pointer","int","pointer","int"]);
    const zero=ptr(0), utf16=Memory.alloc(4), scratch=Memory.alloc(2);
    const privateMessage=register(Memory.allocUtf16String("RenpyLens ERIS presentation "+Process.id));
    if(!privateMessage)throw Error("ERIS message registration failed");
    const entry=site=>{
        const p=main.base.add(site.rva);
        globalThis.RenpyLensValidateEntry(p,site);
        return p;
    };
    const dirty=new NativeFunction(entry(contract.dirty),"int",["pointer"],"mscdecl");
    const bodyNodes=new Map(),waitNodes=new Map(),waitName=new RegExp(contract.wait_names);
    let page=null,active=null,hwnd=zero,job=null,visit=null,enabled=false,version=0,revision=0,frameAck=null;
    let waitingGroups=new Set(),sceneRoot=zero;
    let pending=Promise.resolve();

    attach(entry(contract.lookup),{onEnter(){
        const id=this.context.edx;
        if(id.isNull())return;
        let name="";
        for(let i=0;i<96;i++){
            const byte=id.add(i).readU8();
            if (!byte || byte===61) break;
            if(byte<32 || byte>126)return;
            name+=String.fromCharCode(byte);
        }
        name=name.toUpperCase();
        this.parsedLabel=true;
        if(name.endsWith("/"+contract.body_end)||name.endsWith("."+contract.body_end))
            this.bodyGroup=name.slice(0,-contract.body_end.length-1);
        this.waitGroup=waitName.exec(name)?.[1];
    },onLeave(result) {
        if(result.isNull()||!this.parsedLabel)return;
        const key=String(result);
        if (this.bodyGroup) {
            if(bodyNodes.size>=128)bodyNodes.clear();
            bodyNodes.set(key,this.bodyGroup);
        } else bodyNodes.delete(key);
        if(this.waitGroup) {
            if(waitNodes.size>=128)waitNodes.clear();
            waitNodes.set(key,{node:result,group:this.waitGroup});
        } else waitNodes.delete(key);
    }});

    function readable(pointer,count,access) {
        const range=Process.findRangeByAddress(pointer);
        return range?.protection.includes(access) && pointer.add(count).compare(range.base.add(range.size))<=0;
    }
    function image(glyph) {
        const {surface,node,bits,width,height}=glyph;
        if (!readable(node,0x38,"r") || !node.add(0x34).readPointer().equals(surface) ||
                !readable(surface,layout.pixels+4,"r") || !surface.add(layout.pixels).readPointer().equals(bits) ||
                surface.add(layout.width).readS32()!==width || surface.add(layout.height).readS32()!==height ||
                !readable(bits,width*height*4,"w"))return false;
        return true;
    }
    function onScreen(node,root) {
        for(let depth=0;depth<8&&!node.isNull();depth++) {
            if(node.equals(root))return depth>0;
            if(!readable(node,0x38,"r"))return false;
            const layer=node.add(0x34).readPointer();
            if(!readable(layer,contract.visible+1,"r")||!layer.add(contract.visible).readU8()||
                    !layer.add(contract.alpha).readU16())return false;
            node=node.add(0x10).readPointer();
        }
        return false;
    }
    function rows(record,box) {
        const {width,height,bits}=record, [x,y,w,h]=box;
        return Array.from({length:h},(_,row)=>{
            const index=contract.bottom_up ? height-y-row-1 : y+row;
            return bits.add((index*width+x)*4);
        });
    }
    function read(record,box) {
        return rows(record,box).map(line=>new Uint8Array(line.readByteArray(box[2]*4)));
    }
    function same(a,b) {return a.every((line,y)=>line.every((byte,x)=>byte===b[y][x]));}
    function write(record,box,data) {
        rows(record,box).forEach((line,y)=>line.writeByteArray(data[y]));
    }
    function invalidate(record) {
        let flag=record.surface.add(contract.changed);
        if(contract.bottom_up)flag=flag.readPointer();
        flag.writeU8(1);
        if(dirty(record.node)!==0)throw Error("ERIS rejected message layer invalidation");
    }
    function restore() {
        frameAck?.resolve(false);
        const saved=active;
        active=null;
        if(!saved || !image(saved.record))return;
        const {record,box,original,projection}=saved, current=read(record,box);
        for(let y=0;y<current.length;y++) for(let x=0;x<current[y].length;x+=4) {
            if(current[y].subarray(x,x+4).every((byte,c)=>byte===projection[y][x+c]))
                current[y].set(original[y].subarray(x,x+4),x);
        }
        write(record,box,current);
        invalidate(record);
    }
    function snapshot() {
        const unit=page?.blocked?null:page?.unit;
        send({type:"presentation_snapshot",version:++version,visit,units:unit?[unit]:[],overlay_required:!unit});
    }
    function reset() {
        restore();
        const offered=page?.unit;
        page=null;
        if(offered)snapshot();
    }
    function begin(glyph) {
        const {node,width,height}=glyph;
        const group=bodyNodes.get(String(node));
        if (!group || width<40 || width>1280 || height<24 || height>300 || !image(glyph))return;
        if (!page || page.group!==group || !page.bits.equals(glyph.bits) || !page.surface.equals(glyph.surface)) {
            reset();
            const baseline=pixels(glyph);
            page={...glyph,group,baseline,underGlyph:baseline.slice(),glyphPixels:baseline.slice(),
                ownsPixel:new Uint8Array(width*height),lastCommit:false,finished:false,waitCleared:!waitingGroups.has(group),
                payload:null,positions:[],colors:[]};
        }
        if(page.unit) {
            restore();
            page.unit=null;
            snapshot();
        }
        page.lastCommit=false;
        if(page.finished&&waitingGroups.has(group))page.waitCleared=false;
        page.finished=false;
        page.payload=null;
        return {record:page, before:pixels(page),glyph};
    }
    function pixels(record) {
        return new Uint32Array(record.bits.readByteArray(record.width*record.height*4));
    }
    function finish(draw) {
        const {record,before,glyph}=draw;
        if(record!==page||!image(record))return;
        const after=pixels(record);
        for(let i=0;i<after.length;i++) {
            if(after[i]===before[i])continue;
            if(!record.ownsPixel[i]||before[i]!==record.glyphPixels[i])record.underGlyph[i]=before[i];
            record.glyphPixels[i]=after[i];
            record.ownsPixel[i]=1;
        }
        if(record.positions.length<4096) {
            record.positions.push([glyph.x,glyph.y]);
            if (!record.colors.includes(glyph.color))record.colors.push(glyph.color);
        }
    }
    function presented(layers,root,flush) {
        sceneRoot=root;
        const composedWait=new Set();
        for(const node of layers.values()) {
            const wait=waitNodes.get(node);
            if(wait)composedWait.add(wait.group);
        }
        const visibleWait=new Set(composedWait);
        for(const {node,group} of waitNodes.values()) {
            if(waitingGroups.has(group)&&onScreen(node,root))visibleWait.add(group);
        }
        waitingGroups=visibleWait;
        if(!page)return;
        if(bodyNodes.get(String(page.node))!==page.group){reset();return;}
        if(!layers.has(page.surface+"/"+page.bits)) {
            // A dirty rectangle elsewhere may omit the visible body. Require
            // the same body node, layer and visible ancestry to keep its offer.
            if(!image(page)||!onScreen(page.node,root)||[...layers.values()].some(node=>bodyNodes.has(node)))reset();
            return;
        }
        page.lastCommit=true;
        const current=getWindow();
        if(!current.isNull())hwnd=current;
        if(!waitingGroups.has(page.group))page.waitCleared=true;
        if(!page.finished&&page.waitCleared&&composedWait.has(page.group)) {
            page.finished=true;
            // If the scenario ends while its message is still visible,
            // a missing route must not suppress its ordinary capture.
            try {page.route=story?.take(hwnd);} catch (_) {page.route=null;}
            flush();
        }
        if(frameAck && active?.record===page)frameAck.resolve(true);
        offer();
    }
    function current(payload) {
        visit=payload.visit;
        if(!page)return;
        page.payload=payload;
        offer();
    }
    function offer() {
        if(!page.finished||!page.lastCommit||!page.payload||!image(page)||!page.positions.length||page.unit)return;
        const payload=page.payload;
        const streams=new Map();
        for(const {key,bytes} of payload.chunks){
            scratch.writeByteArray(bytes);
            const n=decode(932,8,scratch,bytes.length,utf16,2);
            if(n!==1)return;
            streams.set(key,(streams.get(key)||"")+utf16.readUtf16String(1));
        }
        const keys=[...streams.keys()];
        if (keys.length>2 || keys.at(-1)!==page.owner)return;
        const used=payload.chunks.filter(chunk=>chunk.key===page.owner);
        const x=Math.max(0,Math.min(...page.positions.map(p=>p[0]))-config.outline_radius);
        const y=Math.max(0,Math.min(...page.positions.map(p=>p[1]))-config.outline_radius);
        const h=page.height-y-5,w=page.width-x-5;
        if(w<20||h<20||hwnd.isNull())return;
        const original=read(page,[x,y,w,h]);
        const family=used[0].font_family;
        const sizes=page.positions.map((p,i,a)=>i&&p[1]===a[i-1][1]?p[0]-a[i-1][0]:0)
            .filter(dx=>dx>=12&&dx<=40);
        const size=sizes.length?Math.round(sizes.reduce((sum,dx)=>sum+dx,0)/sizes.length):Math.min(22,h);
        page.box=[x,y,w,h];
        page.original=original;
        page.unit={id:"yuris:message",revision:++revision,source:[...streams.values()].join("\n").trim(),
            role:"dialogue",speaker_row:keys.length===2,width:w,height:h,size,
            typography:family&&used.every(chunk=>chunk.font_family===family)?{font:{id:"gdi:"+family,family}}:undefined};
        snapshot();
        const route=page.route;
        if(route && keys.length===1){
            const raw=used.flatMap(chunk=>chunk.bytes);
            if(raw.length===route.current.bytes.length&&raw.every((byte,i)=>byte===route.current.bytes[i]))
                send({type:'yuris_route',visit,source:page.unit.source,script:route.script,
                    position:route.current.position,next:route.next});
        }
    }
    function color(value) {return [value&255,(value>>>8)&255,(value>>>16)&255];}
    function blend(bytes,offset,alpha,ink) {
        if(!alpha)return;
        const background=bytes[offset+3]*(255-alpha)/255;
        for(let c=0;c<3;c++)bytes[offset+c]=Math.round((ink[c]*alpha+bytes[offset+c]*background)/(alpha+background));
        bytes[offset+3]=Math.round(alpha+background);
    }
    function paint(unit) {
        const record=page, {box,original}=record, [x,y,w,h]=box;
        if(bodyNodes.get(String(record.node))!==record.group || !image(record) || !onScreen(record.node,sceneRoot) ||
                !same(read(record,box),active?.projection||original))throw Error("ERIS message image changed");
        const mask=unit.native_mask;
        if(!Array.isArray(mask) || mask.length!==w*h || !mask.some(alpha=>alpha>0))
            throw Error("The complete translation does not fit the ERIS message image");
        const fill=color(record.colors.at(-1)), outline=color(record.colors[0]);
        const projection=original.map((_,line)=>{
            const output=original[line].slice(), raw=new Uint32Array(output.buffer);
            for(let col=0;col<w;col++){
                const row=contract.bottom_up?record.height-y-line-1:y+line;
                const p=row*record.width+x+col;
                const index=line*w+col, a=mask[index];
                const edge=record.colors.length>1?Math.max(a,col?mask[index-1]:0,col+1<w?mask[index+1]:0,
                    line?mask[index-w]:0,line+1<h?mask[index+w]:0):0;
                if(record.ownsPixel[p]&&raw[col]===record.glyphPixels[p])raw[col]=record.underGlyph[p];
                if((raw[col]>>>24)||raw[col]!==record.baseline[p]) {
                    if(a||edge)throw Error("ERIS translation overlaps another element in the message image");
                    continue;
                }
                blend(output,col*4,edge,outline);
                blend(output,col*4,a,fill);
            }
            return output;
        });
        active={record,box,projection,original};
        write(record,box,projection);
        invalidate(record);
    }

    for(const name of ["DispatchMessageA","DispatchMessageW"])attach(user.getExportByName(name),{onEnter(args){
        if(!job||!args[0].readPointer().equals(hwnd)||args[0].add(4).readU32()!==privateMessage)return;
        const next=job;job=null;clearTimeout(next.timer);
        try{next.resolve(next.run());}catch(error){next.reject(error);}
    }});
    function dispatch(run) {
        const result=pending.then(()=>hwnd.isNull()?run():new Promise((resolve,reject)=>{
            const timer=setTimeout(()=>{job=null;reject(Error("ERIS display thread did not respond"));},2200);
            job={run,resolve,reject,timer};
            if(!post(hwnd,privateMessage,zero,zero)){clearTimeout(timer);job=null;reject(Error("ERIS window closed"));}
        }));
        pending=result.catch(()=>{});
        return result;
    }
    async function command(message) {
        let error="",applied=[],attempted=null;
        try {
            const chosen=await dispatch(()=>{
                if(message.action==="mode") {
                    if(!["embedded","overlay"].includes(message.mode))throw Error("Unknown ERIS presentation mode");
                    enabled=message.mode==="embedded";
                    if(!enabled)restore();
                    if(page)page.blocked=false;
                    snapshot();
                } else if(message.action==="snapshot"){
                    if(page)page.blocked=false;
                    snapshot();
                } else if(message.action==="clear"||message.action==="invalidate_ui"){restore();snapshot();}
                else if(message.action==="apply"&&enabled&&page?.unit&&!page.blocked) {
                    const unit=(message.units||[]).find(one=>one.id===page.unit.id&&one.revision===page.unit.revision&&one.source===page.unit.source);
                    if(unit){
                        attempted=page;
                        frameAck?.resolve(false);
                        const painted=new Promise(resolve=>{
                            const timer=setTimeout(()=>frameAck?.resolve(false),1500);
                            frameAck={resolve(value){clearTimeout(timer);frameAck=null;resolve(value);}};
                        });
                        try{paint(unit);}catch(error){frameAck?.resolve(false);throw error;}
                        return {id:unit.id,painted};
                    }
                }
            });
            if(chosen) {
                if(!await chosen.painted)throw Error("ERIS did not compose the translated image");
                applied=[chosen.id];
            }
        } catch(failure) {
            error=String(failure);
            if(attempted)await dispatch(()=>{
                if(page!==attempted)return;
                restore();page.blocked=true;snapshot();
            }).catch(()=>{});
        }
        if(message.request_id)send({type:"presentation_result",request_id:message.request_id,mode:enabled?"embedded":"overlay",error,applied_unit_ids:applied});
    }
    return {begin,finish,presented,current,input:reset,command,async shutdown(){await pending;if(active)await dispatch(restore);}};
};
