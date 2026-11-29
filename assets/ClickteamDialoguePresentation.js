"use strict";

globalThis.RenpyLensClickteamDialogue = function (contract, discardCapture) {
    const hooks=[], painting=new Map(), frames=new Map();
    let installed=false, enabled=false, page=null, pending=null;
    let revision=0, version=0, announced=false;

    function reply(request, error="", ids=[]) {
        if(request?.request_id)send({type:"presentation_result",request_id:request.request_id,
            mode:enabled?"embedded":"overlay",error,applied_unit_ids:ids});
    }
    function snapshot() {
        send({type:"presentation_snapshot",version:++version,visit:page?.visit,
            units:page?[page.unit]:[],overlay_required:!page});
    }
    function restore(error="") {
        if(pending)reply(pending.request,error);
        pending=null;
        if(page)page.translation=null;
    }
    function retire() {
        const previous=page;
        restore();
        page=null;
        if(previous){
            send({type:"clickteam_dialogue",clear:true});
            snapshot();
        }
    }
    function readString(address, length=-1) {
        return address.isNull()||length>1600||length< -1||length===0?"":
            address.readUtf16String(length<0?undefined:length);
    }
    function owner(object) {
        if(object.add(0x18).readU16()!==3)return null;
        const descriptor=object.add(0x1c).readPointer();
        if(descriptor.isNull())return null;
        const name=descriptor.add(90).readUtf16String(9).split("\0")[0];
        if(!contract.objects.includes(name))return null;
        const width=object.add(0x2c0).readS32(), height=object.add(0x2c4).readS32();
        if(width<64||width>4096||height<24||height>768)return null;
        return {name, width, height, identity:`${object}/${object.add(0x1a).readU16()}`,
            raw:readString(object.add(0x2dc).readPointer())};
    }
    function presented(draws) {
        const [first,...others]=contract.objects.map(name=>draws.get(name));
        const defined=first&&others.every(item=>item&&item.surface===first.surface&&item.row.raw===first.row.raw);
        if(defined) {
            if(!announced){announced=true;send({type:"presentation_ready",overlay_required:true});}
            const source=first.row.raw.trim(), surface=first.surface;
            const identities=new Map([first,...others].map(({row})=>[row.name,row.identity]));
            if(page?.source!==source||page.surface!==surface||
                [...identities].some(([name,id])=>page.identities.get(name)!==id)) {
                restore();
                page={source,identities,surface,visit:"clickteam/"+ ++revision,
                    unit:{id:"clickteam:dialogue",role:"dialogue",source,revision}};
                discardCapture();
                send({type:"clickteam_dialogue",text:source,visit:page.visit});
                snapshot();
            }
            if(pending&&first.translation===page.translation&&others.every(item=>item.translation===page.translation)) {
                reply(pending.request,"",[page.unit.id]);
                pending=null;
            }
        } else retire();
    }
    function rectangle(x,y,width,height) {
        const value=Memory.alloc(16);
        value.writeS32(x);value.add(4).writeS32(y);
        value.add(8).writeS32(x+width);value.add(12).writeS32(y+height);
        return value;
    }

    function install(module) {
        if(installed||module.name.toLowerCase()!=="mmf2d3d9.dll")return;
        const main=Process.getModuleByName(contract.module);
        const paint=main.base.add(0x3e350), caller=main.base.add(0x3e77a), update=main.base.add(0x3f6a0);
        const frame=main.base.add(0x26e40), committed=main.base.add(0x26e96);
        const draw=module.base.add(0xb6d20);
        if(paint.readU32()!==0x6aec8b55||caller.readU32()!==0xebe44d8b||update.readU32()!==0x8b575653||
            frame.readU32()!==0x83ec8b55||committed.readU32()!==0x8b5b5e5f||
            draw.readU32()!==0x81ec8b55||draw.add(4).readU32()!==0x0000c0ec)return;
        const measure=new NativeFunction(draw,"int",new Array(14).fill("pointer"),"thiscall");
        // This scope is the game's normal scene renderer. The committed branch
        // runs after its native presentation; its inactive/resize paths bypass it.
        hooks.push(Interceptor.attach(frame,{onEnter(){
            this.previous=frames.get(this.threadId);
            frames.set(this.threadId,new Map());
        },onLeave(){
            if(this.previous)frames.set(this.threadId,this.previous);else frames.delete(this.threadId);
        }}));
        hooks.push(Interceptor.attach(committed,function(){
            const draws=frames.get(this.threadId);
            if(draws)presented(draws);
        }));
        hooks.push(Interceptor.attach(paint,{
            onEnter(args) {
                this.previous=painting.get(this.threadId);
                const row=owner(args[0]);
                painting.set(this.threadId,row);
            },
            onLeave() {
                if(this.previous)painting.set(this.threadId,this.previous);
                else painting.delete(this.threadId);
            },
        }));
        hooks.push(Interceptor.attach(update,{onEnter() {
            if(page){
                const row=owner(this.context.ecx);
                if(row&&row.raw!==readString(this.context.edx))retire();
            }
        }}));
        hooks.push(Interceptor.attach(draw,{
            onEnter(args) {
                if(!this.returnAddress.equals(caller))return;
                const row=painting.get(this.threadId), surface=this.context.ecx, bounds=args[2];
                const draws=frames.get(this.threadId);
                if(!draws||!row||!row.raw.trim()||args[3].toUInt32()!==0x850||surface.add(0x70).readU32()!==1||
                    row.raw!==readString(args[0],args[1].toInt32()))return;
                const texture=surface.add(0x60).readPointer();
                if(texture.isNull())return;
                const x=bounds.readS32(), y=bounds.add(4).readS32();
                if(bounds.add(8).readS32()-x!==row.width||bounds.add(12).readS32()-y>row.height)return;
                const key=`${surface}/${texture}`;
                if(page&&(page.source!==row.raw.trim()||page.surface!==key||page.identities.get(row.name)!==row.identity))retire();
                this.row=row;
                this.surface=key;
                this.draws=draws;
                const translation=page?.translation;
                if(!translation||!enabled)return;
                // The direct draw arrives with the cached source height. Ask the
                // same renderer to measure the replacement in the full String box.
                const available=Math.min(row.height,contract.dialogue_height);
                const drawing=[];
                for(let i=4;i<13;i++)drawing.push(args[i]);
                const layoutKey=[row.width,available,...drawing].join("/");
                if(translation.layouts.get(row.name)!==layoutKey){
                    const size=rectangle(x,y,row.width,available);
                    const height=measure(surface,translation.pointer,ptr(translation.text.length),size,ptr(0xc50),...drawing);
                    if(height<=0||height>available||size.add(8).readS32()-size.readS32()>row.width){
                        restore("The translation exceeds the game's dialogue box");
                        return;
                    }
                    translation.layouts.set(row.name,layoutKey);
                }
                this.rectangle=rectangle(x,y,row.width,available);
                args[0]=translation.pointer;args[1]=ptr(translation.text.length);args[2]=this.rectangle;
                this.translation=translation;
            },
            onLeave(result) {
                if(!this.row)return;
                if(result.toInt32()<=0){if(this.translation)restore("The game declined the translated draw");return;}
                this.draws.set(this.row.name,{row:this.row,surface:this.surface,translation:this.translation});
            },
        }));
        installed=true;
    }
    const modules=Process.attachModuleObserver({onAdded:install});
    return {
        ownsCurrent:()=>!!page,
        command(message) {
            if(!announced)return;
            if(message.action==="mode") {
                enabled=message.mode==="embedded";
                if(!enabled)restore();
                snapshot();
            } else if(message.action==="snapshot")snapshot();
            else if(message.action==="clear"||message.action==="invalidate_ui")restore();
            else if(message.action==="apply"&&enabled&&page) {
                const unit=(message.units||[]).find(item=>item.id===page.unit.id&&
                    item.revision===page.unit.revision&&item.source===page.source);
                if(unit) {
                    const text=unit.translation;
                    if(typeof text!=="string"||!text.trim()||text.length>1024||/[\u0000-\u0008]/.test(text)){
                        restore();reply(message,"The translation is not valid dialogue text");return;
                    }
                    restore();
                    page.translation={text,pointer:Memory.allocUtf16String(text),layouts:new Map()};
                    pending={request:message};
                    return;
                }
            }
            reply(message);
        },
        close() {
            retire();modules.detach();
            for(const hook of hooks)hook.detach();
        },
    };
};
