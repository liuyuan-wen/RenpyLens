"use strict";

globalThis.RenpyLensUnrealDialogue = function (main, bindings, vtables = {}, count) {
    const entries={};
    for(const [name,contract] of Object.entries(bindings)) {
        const entry=main.base.add(contract.rva);
        globalThis.RenpyLensValidateEntry(entry,contract);
        entries[name]=entry;
    }
    const method=(name,result,args)=>new NativeFunction(entries[name],result,args);
    const toString=method("to_string","pointer",["pointer"]);
    const fromString=method("from_string","pointer",["pointer","pointer"]);
    const copyText=method("copy_text","pointer",["pointer","pointer"]);
    const destroyText=method("destroy_text","void",["pointer"]);
    const setText=method("set_text","void",["pointer","pointer"]);
    const requestRender=method("request_render","void",["pointer"]);
    const setPlain=method("plain_set","void",["pointer","pointer"]);
    const wizardLayout=method("wizard_fix","void",["pointer"]);
    const prepass=method("prepass","void",["pointer"]);
    const desired=method("desired","pointer",["pointer","pointer"]);
    const cached=method("cached","pointer",["pointer"]);
    const panelCalls=new Map(), wizardCalls=new Map(), hooks=[];
    let current=null, version=0, revision=0, enabled=false, pending=null, closing=null;
    const speechType=vtables.speech?main.base.add(vtables.speech):null;
    const sequenceType=vtables.sequence?main.base.add(vtables.sequence):null;
    const limit=value=>Number.isSafeInteger(value)?Math.min(Math.max(value,0),200):0;
    let prefetchCount=limit(count);

    function plain(text) {
        try {
            const string=toString(text);
            const length=string.add(8).readS32(), data=string.readPointer();
            return length>1&&length<4096&&!data.isNull()?data.readUtf16String(length-1):"";
        } catch (_) {return "";}
    }
    function offer() {
        const unit=current?.unit;
        send({type:"presentation_snapshot",version:++version,visit:unit?current.visit:undefined,
            units:unit?[unit]:[],overlay_required:!unit});
    }
    function textSlot(page) {return page.widget.add(0x138);}
    function wizardActive(box) {return !!box.add(0x300).readU8()&&!box.add(0x2f8).readPointer().isNull();}
    function wizardWidget(box) {return box.add(box.add(0x2f0).readU8()?0x250:0x258).readPointer();}
    function dialoguePosition(page) {
        if(!page.wizard||!(speechType||sequenceType))return {};
        // Only read this widget's live DlgContext and the author asset it owns.
        try {
            const context=page.box.add(0x2f8).readPointer();
            const dialogue=context.add(0x30).readPointer(), nodeIndex=context.add(0x88).readS32();
            const nodes=dialogue.add(0x108), nodeCount=nodes.add(8).readS32();
            if(nodeIndex<0||nodeIndex>=nodeCount||nodeCount>65536)return {};
            const items=nodes.readPointer(), nodeAt=index=>items.add(index*8).readPointer();
            const node=nodeAt(nodeIndex), type=node.readPointer();
            const guid=[0,4,8,12].map(offset=>dialogue.add(0x3c+offset).readU32());
            if(!guid.some(Boolean))return {};
            const resource="dlg:"+guid.map(value=>value.toString(16).padStart(8,"0")).join("");
            const position=(index,entry)=>({
                location:{resource,node:index,entry},
                node_id:`${resource}/${index}/${entry}`,
            });
            const prefetch=[], available=context.add(0x90);
            const soleEdge=available.add(8).readS32()===1?available.readPointer().readPointer():null;
            const staticText=text=>!!text&&!/[<>\u0000-\u0008]/.test(text);
            if(speechType&&type.equals(speechType)) {
                function ordinary(speech) {
                    return speech.readPointer().equals(speechType)&&!speech.add(0x88).readU8()&&
                        speech.add(0xb0).readS32()===0;
                }
                if(!ordinary(node)||plain(node.add(0x90)).trim()!==page.source)return {};
                let active=node;
                const seen=new Set([nodeIndex]);
                while(soleEdge&&prefetch.length<prefetchCount) {
                    const edges=active.add(0x78);
                    if(edges.add(8).readS32()!==1)break;
                    const edge=edges.readPointer();
                    if(!prefetch.length&&!edge.equals(soleEdge))break;
                    if(edge.add(0x10).readS32()!==0)break;
                    const targetIndex=edge.readS32();
                    if(targetIndex<0||targetIndex>=nodeCount||seen.has(targetIndex))break;
                    const target=nodeAt(targetIndex);
                    if(!ordinary(target)||target.add(0x50).readU8()||
                        target.add(0x60).readS32()!==0||target.add(0x70).readS32()!==0)break;
                    const source=plain(target.add(0x90)).trim();
                    if(!staticText(source))break;
                    prefetch.push({source,...position(targetIndex,0)});
                    seen.add(targetIndex);
                    active=target;
                }
                return {...position(nodeIndex,0),prefetch};
            }
            if(!sequenceType||!type.equals(sequenceType))return {};
            const sequence=node.add(0x88), size=sequence.add(8).readS32(), index=node.add(0xa8).readS32();
            if(index<0||index>=size||size>4096)return {};
            const lines=sequence.readPointer();
            const text=ordinal=>plain(lines.add(ordinal*0x60+8)).trim();
            if(text(index)!==page.source)return {};
            const edges=node.add(0x98),edgeCount=edges.add(8).readS32();
            // OptionSelected can increment within the sequence. Its final
            // entry delegates to the authored graph, which is out of scope.
            if(soleEdge&&prefetchCount&&index+1<size&&edgeCount<4096&&index<edgeCount&&
                soleEdge.equals(edges.readPointer().add(index*0x68))) {
                for(let entry=index+1;entry<size&&entry<=edgeCount&&prefetch.length<prefetchCount;entry++){
                    const source=text(entry);
                    if(!staticText(source))break;
                    prefetch.push({source,...position(nodeIndex,entry)});
                }
            }
            return {...position(nodeIndex,index),prefetch};
        }catch(_){return {};}
    }
    function active(page) {return page.wizard?wizardActive(page.box):page.box.add(0x2d8).readU8()===1;}
    function widget(page) {
        if(page.wizard)return wizardWidget(page.box).equals(page.widget)&&!page.widget.add(0x2a0).readPointer().isNull();
        const rich=page.box.add(0x268).readPointer();
        return !rich.isNull()&&rich.equals(page.widget)&&!rich.add(0x3f0).readPointer().isNull();
    }
    function write(page,text) {
        // UTextBlock takes FText by value and destroys its argument, so give
        // it a native copy. URichTextBlock borrows a const reference instead.
        if(page.wizard){
            const value=Memory.alloc(24);
            copyText(value,text);
            setPlain(page.widget,value);
        }
        else setText(page.widget,text);
    }
    function layout(page) {
        if(page.wizard)wizardLayout(page.box);
        else {
            const retainer=page.box.add(0x260).readPointer();
            if(!retainer.isNull())requestRender(retainer);
        }
    }
    function fits(page) {
        const size=cached(page.box), shape=Memory.alloc(8);
        desired(page.widget,shape);
        const width=size.readFloat(),height=size.add(4).readFloat();
        const textWidth=shape.readFloat(),textHeight=shape.add(4).readFloat();
        if(!(width>0&&height>0&&textWidth>0&&textHeight>0&&textWidth<=width&&textHeight<=height))
            throw Error(`The dialogue measures ${textWidth}×${textHeight} in the ${width}×${height} game box`);
    }
    function restore(page) {
        if(!page?.original)return;
        try {
            if(page.replacement&&widget(page)&&textSlot(page).readPointer().equals(page.replacement)){
                write(page,page.original);layout(page);
            }
        } finally {
            destroyText(page.original);
            page.original=null;
            page.replacement=null;
        }
    }
    function retire() {
        if(!current)return;
        restore(current);
        current=null;
        offer();
    }
    function apply(page,unit) {
        const text=unit.translation;
        if(typeof text!=="string"||!text.trim()||text.length>1024||/[<>\u0000-\u0008]/.test(text))
            throw Error("The translation does not fit the game's plain dialogue contract");
        if(!widget(page)||page.widget.add(0x108).readS32()||!active(page)||
            (page.original?!textSlot(page).readPointer().equals(page.replacement):plain(textSlot(page))!==page.raw))
            throw Error("The dialogue widget changed before the translation arrived");
        if(!page.original){
            const original=Memory.alloc(24);
            copyText(original,textSlot(page));
            page.original=original;
            if(plain(original)!==page.raw)throw Error("The native dialogue text could not be retained");
        }
        const string=Memory.alloc(16);
        const characters=Memory.allocUtf16String(text);
        string.writePointer(characters);
        string.add(8).writeS32(text.length+1);
        string.add(12).writeS32(text.length+1);
        const value=Memory.alloc(24);
        fromString(value,string);
        let stage="text conversion";
        try {
            if(plain(value)!==text)throw Error("The game did not construct the requested Unicode text");
            stage="text setter";
            write(page,value);
            page.replacement=textSlot(page).readPointer();
            stage="dialogue layout";
            layout(page);
            prepass(page.box);
            if(plain(textSlot(page))!==text)throw Error("The game changed the translated text during layout");
            fits(page);
        } catch(error) {throw Error(`${stage}: ${error.message}`);}
        finally {destroyText(value);}
    }
    function respond(message,error="",ids=[]) {
        if(message.request_id)send({type:"presentation_result",request_id:message.request_id,
            mode:enabled?"embedded":"overlay",error,applied_unit_ids:ids});
    }
    function execute(message) {
        try {
            if(message.action==="mode") {
                if(!["embedded","overlay"].includes(message.mode))throw Error("Unknown presentation mode");
                enabled=message.mode==="embedded";
                if(!enabled)restore(current);
                offer();
            } else if(message.action==="snapshot")offer();
            else if(message.action==="clear")restore(current);
            else if(message.action==="apply"&&enabled&&current?.unit) {
                const accepted=(message.units||[]).find(unit=>unit.id===current.unit.id&&
                    unit.revision===current.unit.revision&&unit.source===current.unit.source);
                if(accepted){apply(current,accepted);respond(message,"",[accepted.id]);return;}
            }
            respond(message);
        } catch(error) {
            try {restore(current);}
            finally {respond(message,String(error));}
        }
    }
    function onGameThread(run,expire) {
        if(pending) {expire();return Promise.resolve();}
        return new Promise(resolve=>{
            const finish=action=>{clearTimeout(timeout);pending=null;try{action();}finally{resolve();}};
            const timer=()=>finish(expire);
            const timeout=setTimeout(timer,1200);
            pending={run:()=>finish(run),cancel:timer};
        });
    }
    function listen(name,callbacks) {hooks.push(Interceptor.attach(entries[name],callbacks));}
    listen("engine_tick",{onLeave(){
        // A modal pause can stop the UMG activity while the game thread is
        // still running. A pending restore must be able to reach that thread.
        if(pending&&(pending.thread??current?.thread)===this.threadId)pending.run();
    }});
    function publish(page) {
        if(closing)return;
        page.published=true;
        send({type:"author_dialogue",text:page.source,visit:page.visit,...dialoguePosition(page)});
        if(!page.widget.add(0x108).readS32()&&!/[<>]/.test(page.source))
            page.unit={id:"author:dialogue",role:"dialogue",source:page.source,revision};
        offer();
    }
    for(const name of ["wizard_open","wizard_input"])listen(name,{onEnter(args){
        this.box=args[0];this.previous=wizardCalls.get(this.threadId);wizardCalls.set(this.threadId,this.box);
        if(name==="wizard_open"&&!args[2].toInt32()&&current?.wizard&&current.box.equals(this.box))retire();
    },onLeave(){
        if(this.previous)wizardCalls.set(this.threadId,this.previous);else wizardCalls.delete(this.threadId);
        if(current?.wizard&&current.box.equals(this.box)&&!wizardActive(this.box))retire();
    }});
    listen("plain_set",{onEnter(args){
        const box=wizardCalls.get(this.threadId);
        if(!box||!wizardActive(box)||
            ![0x250,0x258].some(offset=>box.add(offset).readPointer().equals(args[0])))return;
        if(current?.wizard&&current.box.equals(box))retire();
    }});
    listen("wizard_destruct",{onEnter(args){
        if(current?.wizard&&current.box.equals(args[0]))retire();
    }});
    listen("wizard_tick",{onEnter(args){this.box=args[0];},onLeave(){
        const box=this.box;
        if(!wizardActive(box)){
            if(current?.wizard&&current.box.equals(box))retire();
            return;
        }
        const target=wizardWidget(box);
        if(target.isNull()||target.add(0x2a0).readPointer().isNull())return;
        if(current?.wizard&&current.box.equals(box)&&current.widget.equals(target)){
            pending?.run();
            return;
        }
        const raw=plain(target.add(0x138)),source=raw.trim();
        if(!source)return;
        retire();
        current={wizard:true,box,widget:target,raw,source,thread:this.threadId,visit:"author/"+ ++revision};
        publish(current);
        pending?.run();
    }});
    listen("panel",{onEnter(){
        panelCalls.set(this.threadId,(panelCalls.get(this.threadId)||0)+1);
    },onLeave(){
        const depth=panelCalls.get(this.threadId)-1;
        if(depth)panelCalls.set(this.threadId,depth);else panelCalls.delete(this.threadId);
    }});
    listen("display",{onEnter(args){
        if(!panelCalls.has(this.threadId))return;
        const state=args[0].add(0x2d8).readU8();
        if(state>1)return;
        this.box=args[0];
        this.raw=plain(args[1]);
    },onLeave(result){
        if(!this.box||!(result.toInt32()&255))return;
        retire();
        const source=this.raw.trim();
        if(source)current={box:this.box,raw:this.raw,source,thread:this.threadId,visit:"author/"+ ++revision};
    }});
    for(const name of ["hide","force_hide"])listen(name,{onEnter(args){this.box=args[0];},onLeave(){
        if(current?.box.equals(this.box)&&this.box.add(0x2d8).readU8()!==1)retire();
    }});
    listen("tick",{onEnter(args){this.box=args[0];},onLeave(){
        const page=current;
        if(!page?.box.equals(this.box))return;
        const state=page.box.add(0x2d8).readU8();
        if(page.published && state!==1) {retire();pending?.run();return;}
        if(!page.published&&state===1) {
            page.widget=page.box.add(0x268).readPointer();
            if(widget(page)&&plain(textSlot(page))===page.raw) {
                publish(page);
            }
        }
        pending?.run();
    }});
    return {
        active:()=>!!current,
        setPrefetchCount(value) {prefetchCount=limit(value);},
        command(message) {
            if(closing){respond(message,"The native dialogue bridge is closing");return;}
            if(message.action==="invalidate_ui"||message.action==="snapshot"){execute(message);return;}
            if(message.action==="mode"&&message.mode==="overlay")pending?.cancel();
            if(message.action!=="apply"&&!current?.original){execute(message);return;}
            if(!current){respond(message);return;}
            return onGameThread(()=>execute(message),()=>respond(message,"The dialogue is no longer active"));
        },
        async shutdown() {
            if(!closing){
                pending?.cancel();enabled=false;
                closing=new Promise((resolve,reject)=>{
                    const complete=()=>{
                        pending=null;
                        try {
                            restore(current);
                            hooks.forEach(hook=>hook.detach());
                            resolve(true);
                        } catch(error) {reject(error);}
                    };
                    if(current?.original)pending={run:complete,thread:current.thread};else complete();
                });
            }
            let deadline;
            try {return await Promise.race([closing,new Promise(resolve=>{deadline=setTimeout(()=>resolve(false),1200);})]);}
            finally {clearTimeout(deadline);}
        },
        finished:()=>closing,
    };
};
