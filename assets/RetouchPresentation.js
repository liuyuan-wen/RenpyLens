// ExHIBIT's FCPrintArea retains the source glyph queue independently from its
// display bitmap. Only the bitmap is changed; script strings and glyph queues
// stay owned by the engine, including its waits, links and history.
(() => {
  const user=Process.getModuleByName('user32.dll'),gdi=Process.getModuleByName('gdi32.dll');
  const kernel=Process.getModuleByName('kernel32.dll'),main=Process.enumerateThreads()[0].id;
  const tasks=[],hooks=[],areas=new Map(),managers=new Map(),fonts=new Map(),messageThreads=new Map();
  const config=globalThis.RENPYLENS_RETOUCH || {codepage:932};
  let ready=false,stopped=false,busy=false,own=0,enabled=false,version=0,serial=0,signature='';
  let engine,areaVtables=[],managerVtable,begin,end,publish,refresh,nowMessage,messageString,nameString,nameOffset,history;
  const api=(module,name,result,args)=>new NativeFunction(module.getExportByName(name),result,args,'stdcall');
  const flush=api(gdi,'GdiFlush','bool',[]);
  const getObject=api(gdi,'GetObjectW','int',['pointer','int','pointer']);
  const getTextFace=api(gdi,'GetTextFaceW','int',['pointer','int','pointer']);
  const saveDC=api(gdi,'SaveDC','int',['pointer']);
  const restoreDC=api(gdi,'RestoreDC','bool',['pointer','int']);
  const select=api(gdi,'SelectObject','pointer',['pointer','pointer']);
  const fontCreate=api(gdi,'CreateFontIndirectW','pointer',['pointer']);
  const fontDelete=api(gdi,'DeleteObject','bool',['pointer']);
  const color=api(gdi,'SetTextColor','uint',['pointer','uint']);
  const background=api(gdi,'SetBkMode','int',['pointer','int']);
  const draw=api(user,'DrawTextW','int',['pointer','pointer','int','pointer','uint']);
  const convert=api(kernel,'MultiByteToWideChar','int',['uint','uint','pointer','int','pointer','int']);
  const stringLength=api(kernel,'lstrlenA','int',['pointer']);
  const addFont=api(gdi,'AddFontResourceExW','int',['pointer','uint','pointer']);
  const removeFont=api(gdi,'RemoveFontResourceExW','bool',['pointer','uint','pointer']);
  const post=api(user,'PostThreadMessageW','bool',['uint','uint','pointer','pointer']);
  const invalidateWindow=api(user,'InvalidateRect','bool',['pointer','pointer','bool']);
  const updateWindow=api(user,'UpdateWindow','bool',['pointer']);
  function decode(bytes) {
    if(!bytes.length)return '';
    const input=Memory.alloc(bytes.length);input.writeByteArray(bytes);
    const count=convert(config.codepage,0,input,bytes.length,ptr(0),0),output=Memory.alloc(count*2+2);
    convert(config.codepage,0,input,bytes.length,output,count);
    return output.readUtf16String(count);
  }
  function pattern(p) {return Array.from(new Uint8Array(p.readByteArray(4)),v=>v.toString(16).padStart(2,'0')).join(' ');}
  function pointerPattern(p) {const b=Memory.alloc(4);b.writePointer(p);return pattern(b);}
  function typeName(p) {return p.readPointer().sub(4).readPointer().add(12).readPointer().add(8).readCString();}
  function vtables(name) {
    const data=Array.from('.?AV'+name+'@@\0',c=>c.charCodeAt(0).toString(16).padStart(2,'0')).join(' '),out=[];
    for(const hit of Memory.scanSync(engine.base,engine.size,data)) {
      const type=hit.address.sub(8);
      for(const ref of Memory.scanSync(engine.base,engine.size,pointerPattern(type))) {
        const locator=ref.address.sub(12);
        if(locator.readU32()!==0 || locator.add(4).readU32()!==0)continue;
        for(const slot of Memory.scanSync(engine.base,engine.size,pointerPattern(locator))) {
          const vt=slot.address.add(4),fn=vt.readPointer();
          if(Process.findRangeByAddress(fn)?.protection.includes('x'))out.push(vt);
        }
      }
    }
    return out;
  }
  function instructions(start,limit=300) {
    const result=[];let p=start;
    while(p.sub(start).toUInt32()<limit) {
      const ins=Instruction.parse(p);result.push(ins);p=ins.next;
      if(ins.mnemonic.startsWith('ret'))break;
    }
    return result;
  }
  function directCalls(start,limit) {
    return instructions(start,limit).filter(i=>i.mnemonic==='call'&&i.operands[0].type==='imm').map(i=>ptr(i.operands[0].value));
  }
  function discover() {
    // Follow the exported font-preview renderer to the plain layout routine,
    // then resolve its begin/end and publish boundaries from instructions.
    const preview=engine.getExportByName('?printDefaultFontName@RetouchSystem@@QAEXAAVFCPrintArea@@@Z');
    const wrapper=directCalls(preview,600).find(p=>Memory.scanSync(p,24,'6a 02 6a 00 6a 00 6a 00 50 e8').length===1);
    if(!wrapper)throw Error('No Retouch plain text layout boundary');
    const parser=directCalls(wrapper,80)[0];
    const calls=directCalls(parser,2200);
    begin=new NativeFunction(calls[0],'pointer',['pointer'],'thiscall');
    end=new NativeFunction(calls.at(-1),'void',['pointer'],'thiscall');
    const hits=Memory.scanSync(parser,2000,'80 7d ?? 00 74 07 8b ce e8 ?? ?? ?? ??');
    if(hits.length!==1)throw Error('No unique Retouch layer publish boundary');
    publish=new NativeFunction(ptr(Instruction.parse(hits[0].address.add(8)).operands[0].value),'void',['pointer'],'thiscall');
    areaVtables=vtables('FCPrintArea');
    if(!areaVtables.length)throw Error('No Retouch text layout interface');
    managerVtable=engine.getExportByName('??_7RetouchPrintManager@@6B@');
    const viewRequest=engine.getExportByName('?windowViewRequest@UxAdvSystem@@QAEXXZ');
    const windowPath=instructions(viewRequest,40).filter(i=>i.mnemonic==='mov'&&i.operands[1]?.type==='mem').slice(0,3).map(i=>i.operands[1].value.disp);
    if(windowPath.length!==3)throw Error('No Retouch display window interface');
    refresh=owner=>{
      let window=owner;for(const offset of windowPath)window=window.add(offset).readPointer();
      invalidateWindow(window,ptr(0),0);updateWindow(window);
    };
    const method=name=>new NativeFunction(engine.getExportByName(name),'pointer',['pointer'],'thiscall');
    nowMessage=method('?getNowMessage@RetouchPrintManager@@QBEABVMessageContainer@@XZ');
    messageString=method('?message@MessageContainer@@QBEABVFCString@@XZ');
    nameString=method('?name@MessageContainer@@QBEABVFCString@@XZ');
    // Resolve the name surface from its exported destructor, just as the
    // dialogue surface is reached by getPrintAreaPtr. Do not retain the
    // previous speaker's glyph queue when the current message has no name.
    nameOffset=instructions(engine.getExportByName('?destroyName@RetouchPrintManager@@QAEXXZ'))
      .find(i=>i.mnemonic==='mov'&&i.operands[0].value==='ecx'&&i.operands[1]?.type==='mem'&&i.operands[1].value.base==='esi').operands[1].value.disp;
    hooks.push(Interceptor.attach(calls[0],{onEnter(){
      if(own)return;
      const record=areas.get(this.context.ecx.toString());
      if(record?.original){restore(record,false);record.revision=++serial;}
    }}));
    hooks.push(Interceptor.attach(parser,{
      onEnter(args){
        if(own)return;
        this.area=this.context.ecx;
        this.source=decode(Array.from(new Uint8Array(args[0].readByteArray(stringLength(args[0])))));
      },
      onLeave(){if(this.area)observe(this.area,this.source);}
    }));
    hooks.push(Interceptor.attach(engine.getExportByName('?create@RetouchPrintManager@@QAEXAAVRPM_CREATE_@1@@Z'),{
      onEnter(){this.manager=this.context.ecx;},onLeave(){managers.set(this.manager.toString(),this.manager);}
    }));
    hooks.push(Interceptor.attach(engine.getExportByName('??1RetouchPrintManager@@UAE@XZ'),{
      onEnter(){managers.delete(this.context.ecx.toString());}
    }));
    for(const vt of areaVtables)hooks.push(Interceptor.attach(vt.readPointer(),{onEnter(){
      const key=this.context.ecx.toString();areas.delete(key);
    }}));
  }
  function queueSource(area) {
    // FCXList's head is a sentinel. Nodes point to UxPrintableChar; its first
    // word retains the original packed character in the runtime code page.
    const head=area.add(0x4c).readPointer(),bytes=[],seen=new Set();
    if(head.isNull())return {source:'',stamp:''};
    let node=head.add(8).readPointer();
    while(!node.equals(head)) {
      const key=node.toString();if(seen.has(key))throw Error('Invalid Retouch glyph queue');seen.add(key);
      const ch=node.add(16).readPointer().readU32();
      if(ch){if(ch>255)bytes.push((ch>>>8)&255);bytes.push(ch&255);}
      node=node.add(8).readPointer();
    }
    return {source:decode(bytes),stamp:head.add(8).readPointer().toString()+'/'+head.add(4).readPointer()};
  }
  function bitmap(area) {
    const surface=area.add(16).readPointer();if(surface.isNull())return null;
    const bmp=surface.add(4).readPointer(),data=Memory.alloc(24);
    if(getObject(bmp,24,data)!==24 || data.add(18).readU16()!==8)return null;
    const width=data.add(4).readS32(),height=Math.abs(data.add(8).readS32()),stride=data.add(12).readS32(),bits=data.add(20).readPointer();
    if(width<=0||height<=0||stride<width||bits.isNull())return null;
    return {surface,bmp,bits,width,height,stride,length:stride*height};
  }
  function valid(record) {
    return record && areaVtables.some(v=>record.area.readPointer().equals(v)) && bitmap(record.area)?.bmp.equals(record.bitmap.bmp);
  }
  function invalidate(record) {
    own++;
    try {
      publish(record.area);
      for(const manager of managers.values()) {
        const owner=managerOwner(manager);if(!owner.isNull())refresh(owner);
      }
    }
    finally {own--;}
  }
  function restore(record,repaint=true) {
    if(!record?.original)return;
    if(valid(record)) {
      record.bitmap.bits.writeByteArray(record.original);
      if(repaint)invalidate(record);
    }
    record.original=null;record.translation='';
  }
  function observe(area,nativeSource,dialogueSource) {
    const key=area.toString(),current=queueSource(area),view=bitmap(area);
    let record=areas.get(key);
    // Plain interface layouts render a complete string without changing the
    // dialogue's typewriter queue. Keep that display source until the queue
    // itself changes, or another native layout supersedes it.
    const explicit=nativeSource!==undefined?nativeSource:
      record?.stamp===current.stamp?record.explicit:undefined;
    const dialogue=dialogueSource!==undefined?dialogueSource:
      record?.stamp===current.stamp?record.dialogue:undefined;
    if(explicit!==undefined)current.source=explicit;
    else if(dialogue!==undefined)current.source=dialogue;
    if(!view || !current.source.trim())return;
    if(!record || record.source!==current.source || record.stamp!==current.stamp || !record.bitmap.bmp.equals(view.bmp)) {
      record={area,bitmap:view,id:key+'/'+(++serial),revision:serial,...current,explicit,dialogue,original:null,translation:''};
      areas.set(key,record);
    }
    record.explicit=explicit;
    record.dialogue=dialogue;
    return record;
  }
  function scanExisting() {
    // One bounded scan at connection time recovers controls that were already
    // drawn before injection. Later areas are discovered at layout publication.
    for(const range of Process.enumerateRanges('rw-')) {
      if(range.file)continue;
      for(const vt of [...areaVtables,managerVtable]) {
        for(const hit of Memory.scanSync(range.base,range.size,pointerPattern(vt))) {
          if(!hit.address.and(3).isNull())continue;
          try {
            if(vt.equals(managerVtable)) {
              if(!managerOwner(hit.address).isNull())managers.set(hit.address.toString(),hit.address);
            }
            else if(typeName(hit.address)==='.?AVFCPrintArea@@')observe(hit.address);
          } catch(e) { /* A control can be destroyed while the scan runs. */ }
        }
      }
    }
  }
  function stringBytes(value) {
    const rep=value.add(4).readPointer(),length=rep.add(8).readU32(),p=rep.add(20).readPointer();
    return length?Array.from(new Uint8Array(p.readByteArray(length))):[];
  }
  function managerOwner(manager) {
    if(!manager.readPointer().equals(managerVtable))return ptr(0);
    const owner=manager.add(0x30).readPointer();
    return !owner.isNull() && /\.?AV(?:RetouchSystem|UxAdvSystem)@@/.test(typeName(owner))?owner:ptr(0);
  }
  function managerAreas() {
    const ids=new Set(),hidden=new Set(),get=new NativeFunction(engine.getExportByName('?getPrintAreaPtr@RetouchPrintManager@@QAEPAVFCPrintArea@@XZ'),'pointer',['pointer'],'thiscall');
    for(const manager of managers.values())if(!managerOwner(manager).isNull() && !manager.add(0x3c).readPointer().isNull()) {
      const area=get(manager);
      if(!area.isNull()) {
        const message=nowMessage(manager),text=stringBytes(messageString(message));
        observe(area,undefined,decode(text));
        ids.add(area.toString());
        // A reconnect happens after printEx returned. Recover that one current
        // occurrence from the manager, without advancing or replaying the story.
        if(!capturedCurrent && text.length) {
          capturedCurrent=true;
          send({type:'dialogue',speaker:stringBytes(nameString(message)),text});
        }
      }
      const surface=manager.add(nameOffset).readPointer();
      if(!surface.isNull()) {
        const nameArea=surface.add(20).readPointer(),name=decode(stringBytes(nameString(nowMessage(manager))));
        if(!nameArea.isNull()) {
          if(name)observe(nameArea,undefined,name);
          else hidden.add(nameArea.toString());
        }
      }
    }
    return {ids,hidden};
  }
  function snapshot(force=false) {
    const {ids:dialogue,hidden}=managerAreas(),units=[];
    for(const [key,old] of areas) {
      try {
        if(!valid(old)){areas.delete(key);continue;}
        if(hidden.has(key)){restore(old,false);continue;}
        const record=observe(old.area);
        if(!record){restore(old);areas.delete(key);continue;}
        units.push({id:record.id,revision:record.revision,source:record.source,role:dialogue.has(key)?'dialogue':'interface',
                    ...(record.typography ? {typography:record.typography} : {})});
      } catch(e) {areas.delete(key);}
    }
    if(history)units.push(...history.units());
    const next=JSON.stringify(units);
    if(force||next!==signature){signature=next;send({type:'presentation_snapshot',version:++version,units});}
  }
  function singleFace(update) {
    if(update.single_face)return update.single_face;
    return (update.fallback_fonts || []).reduce((best,face)=>
      !best || (face.coverage?.covered_count ?? -1) > (best.coverage?.covered_count ?? -1) ? face : best,null);
  }
  function render(record,unit) {
    if(!record.original){flush();record.original=record.bitmap.bits.readByteArray(record.bitmap.length);}
    const text=Memory.allocUtf16String(unit.translation),wordCount=unit.translation.length;
    own++;
    let dc=ptr(0),state=0,hf=ptr(0);
    try {
      dc=begin(record.area);state=saveDC(dc);
      const face=Memory.alloc(64);
      if(getTextFace(dc,32,face)>0) {
        const family=face.readUtf16String();
        const style=(record.area.add(0x1a4+16).readS32()>=700?'Bold ':'')+
                    (record.area.add(0x1a4+20).readU8()?'Italic':'');
        const id='retouch:'+family+':'+style.trim();
        if(family&&record.typography?.font.id!==id) {
          record.typography={font:{id,family,style:style.trim()}};
          record.revision=++serial;
        }
      }
      const fallback=unit.single_face;
      if(fallback) {
        if(!fonts.has(fallback.path)) {
          const path=Memory.allocUtf16String(fallback.path);
          if(!addFont(path,0x10,ptr(0)))throw Error('Unable to load the game display font');
          fonts.set(fallback.path,path);
        }
        const lf=Memory.alloc(92);lf.writeByteArray(new Uint8Array(92));
        Memory.copy(lf,record.area.add(0x1a4),28);lf.add(23).writeU8(1);
        lf.add(28).writeUtf16String(fallback.family.substring(0,31));
        hf=fontCreate(lf);if(hf.isNull())throw Error('Unable to create the game display font');select(dc,hf);
      }
      record.bitmap.bits.writeByteArray(new Uint8Array(record.bitmap.length));
      const rect=Memory.alloc(16),area=record.area;
      rect.writeS32(area.add(0x150).readS32());rect.add(4).writeS32(area.add(0x154).readS32()+area.add(0x174).readS32());
      rect.add(8).writeS32(area.add(0x158).readS32());rect.add(12).writeS32(area.add(0x15c).readS32());
      background(dc,1);
      if(area.add(0x184).readU32()&0x400) {
        color(dc,area.add(0x204).readU32());
        for(const [x,y] of [[-1,0],[1,0],[0,-1],[0,1]]) {
          const shadow=Memory.alloc(16);Memory.copy(shadow,rect,16);
          for(const off of [0,8])shadow.add(off).writeS32(shadow.add(off).readS32()+x);
          for(const off of [4,12])shadow.add(off).writeS32(shadow.add(off).readS32()+y);
          draw(dc,text,wordCount,shadow,0x810);
        }
      }
      color(dc,area.add(0x1e4).readU32());
      if(!draw(dc,text,wordCount,rect,0x810) && wordCount)throw Error('Unable to draw the game translation');
      flush();record.translation=unit.translation;
    } catch(error) {
      record.bitmap.bits.writeByteArray(record.original);throw error;
    } finally {
      if(state)restoreDC(dc,state);
      if(!hf.isNull())fontDelete(hf);
      if(!dc.isNull())end(record.area);
      own--;
    }
    invalidate(record);
  }
  function command(message) {
    let error='';
    const applied=[], gaps={};
    try {
      if(message.action==='mode') {
        if(message.mode!=='overlay'&&message.mode!=='embedded')throw Error('Unknown presentation mode');
        if(message.mode==='overlay') {
          if(history&&!history.restore())throw Error('The native history viewport is busy');
          for(const record of areas.values())restore(record);
        }
        enabled=message.mode==='embedded';snapshot(true);
      } else if(message.action==='snapshot')snapshot(true);
      else if(message.action==='clear'){
        if(history&&!history.restore())throw Error('The native history viewport is busy');
        for(const record of areas.values())restore(record);
        snapshot(true);
      }
      else if(message.action==='apply'&&enabled) {
        snapshot();
        for(const update of message.units||[]) {
          const unit={...update,single_face:singleFace(update)};
          if(typeof unit.id==='string'&&unit.id.startsWith('retouch-history/')) {
            if(!history?.apply(unit))continue;
          } else {
            const record=Array.from(areas.values()).find(r=>r.id===unit.id);
            if(!record||record.revision!==unit.revision||record.source!==unit.source||!valid(record))continue;
            render(record,unit);
          }
          applied.push(unit.id);
          const missing=(unit.single_face?.coverage || unit.coverage)?.missing_chars;
          if(missing?.length)gaps[unit.id]=missing;
        }
      }
    } catch(e){error=String(e);}
    send({type:'presentation_result',request_id:message.request_id,mode:enabled?'embedded':'overlay',error,
      ...(message.action==='apply'?{applied_unit_ids:applied,font_gaps:gaps}:{})});
  }
  function schedule(fn) {
    return new Promise((resolve,reject)=>{tasks.push({fn,resolve,reject});post(main,0,ptr(0),ptr(0));});
  }
  function dispatch() {
    if(this.threadId!==main||busy)return;
    busy=true;
    try {while(tasks.length){const t=tasks.shift();try{t.resolve(t.fn());}catch(e){t.reject(e);}}}
    finally {busy=false;}
  }
  for(const name of ['PeekMessageA','PeekMessageW','GetMessageA','GetMessageW'])hooks.push(Interceptor.attach(user.getExportByName(name),{
    onEnter(){messageThreads.set(this.threadId,(messageThreads.get(this.threadId)||0)+1);},
    onLeave(){
      const count=messageThreads.get(this.threadId)-1;
      if(count)messageThreads.set(this.threadId,count);else messageThreads.delete(this.threadId);
      if(!stopped)dispatch.call(this);
    }
  }));
  let pollPending=false;
  const timer=setInterval(()=>{
    if(!ready||stopped||pollPending)return;
    pollPending=true;schedule(()=>snapshot()).catch(e=>send({type:'bridge_error',message:String(e)})).finally(()=>{pollPending=false;});
  },200);
  const observer=Process.attachModuleObserver({onAdded(module){
    if(module.name.toLowerCase()!=='resident.dll')return;
    try {
      engine=module;discover();scanExisting();
      // Every subsequent plain layout publication supplies a live FCPrintArea.
      const publishAddress=publish;
      hooks.push(Interceptor.attach(publishAddress,{onEnter(){if(!own)try{observe(this.context.ecx);}catch(e){}}}));
      const nativePath=path=>path.toLowerCase().replace(/\//g,'\\');
      if(typeof createRetouchHistoryPresentation==='function' && config.historyPath &&
         nativePath(engine.path)===nativePath(config.historyPath)) {
        const ownHooks=[];
        try {
          history=createRetouchHistoryPresentation(engine,ownHooks,
            {api,gdi,decode,stringBytes,typeName,bitmap,fonts,addFont,fontCreate,fontDelete,select,color,background,draw,flush});
          hooks.push(...ownHooks);
        }catch(_){for(const hook of ownHooks)hook.detach();}
      }
      ready=true;send({type:'presentation_ready'});
    } catch(e){send({type:'bridge_error',message:String(e),stack:e.stack});}
  }});
  rpc.exports.presentation=message=>{if(!ready||stopped)throw Error('Retouch display connection is not ready');return schedule(()=>command(message));};
  const stopCapture=rpc.exports.shutdown;
  rpc.exports.shutdown=async()=>{
    if(stopped)return true;
    clearInterval(timer);
    if(ready)await schedule(()=>{
      if(history&&!history.restore())throw Error('The native history viewport is busy');
      for(const record of areas.values())restore(record);
    });
    stopped=true;
    observer.detach();
    for(const hook of hooks)hook.detach();
    // GetMessage can still be blocked on auxiliary engine threads after its
    // listener is detached. Wake those invocations so Frida can release their
    // return callbacks and disconnect without waiting for the game to exit.
    for(const thread of messageThreads.keys())post(thread,0,ptr(0),ptr(0));
    if(stopCapture)stopCapture();
    for(const path of fonts.values())removeFont(path,0x10,ptr(0));
    fonts.clear();areas.clear();managers.clear();return true;
  };
})();
