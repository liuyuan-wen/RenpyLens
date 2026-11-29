// The message window publishes its text to the renderer independently of the
// original CatScene string and the history queue. Substitute only that copy.
function catsystemMessagePresentation(image, readBytes, findObject) {
  const at=offset=>image.base.add(offset);
  const vtable=at(0x54f480), mark=[255,255,255,255];
  const program=[
    [0x2ebbe0,'8b 81 48 04 00 00 c3'],
    [0x2ec170,'55 8b ec 83 7d 08 00 56 8b f1'],
    [0x2ec340,'55 8b ec 8b 45 08 89 81 78 05 00 00'],
  ];
  if(!program.every(([offset,pattern])=>Memory.scanSync(at(offset),pattern.split(' ').length,pattern).length))return null;
  const draw=new NativeFunction(at(0x2ec340),'void',['pointer','int'],'thiscall');
  const pending=[];
  let body=null, thread=0, unit=null, revision=0, snapshotVersion=0, ready=false, enabled=false, assembled=false;
  let projection=null, awaitingDraw=null;

  function snapshot() {
    if(!ready)return;
    const units=unit?[{id:'message',revision:unit.revision,source:unit.source,role:'dialogue'}]:[];
    send({type:'presentation_snapshot',version:++snapshotVersion,units});
  }
  function reply(request,applied=[],error='') {
    send({type:'presentation_result',request_id:request.request_id,mode:enabled?'embedded':'overlay',
      applied_unit_ids:applied,error});
  }
  function redraw() {
    body.add(0x574).writeS32(1); // Request a full text update, including the end-of-page mark.
    draw(body,0);
  }
  function completeDraw(accepted) {
    const done=awaitingDraw;
    if(!done)return;
    awaitingDraw=null;
    clearTimeout(done.timeout);
    done.finish(accepted);
  }
  function retire(repaint=true) {
    if(projection && repaint)body.add(0x574).writeS32(1);
    projection=null;
    completeDraw(false);
    if(unit){unit=null;snapshot();}
  }
  function matches(address) {return body && address.equals(body);}
  function contents() {
    const buffer=body.add(0x448).readPointer(), capacity=body.add(0x444).readU32();
    if(buffer.isNull() || capacity<5 || capacity>65536)return '';
    const raw=readBytes(buffer);
    const length=raw.length-mark.length;
    if(length<1 || raw.length>=capacity || raw.slice(length).some((byte,index)=>byte!==mark[index]))return '';
    try {
      const source=buffer.readUtf8String(length).trim();
      return /[\u0000-\u0008\u000b\u000c\u000e-\u001f\\]/u.test(source)?'':source;
    } catch (_) {return '';}
  }
  function sourceAt(input) {
    const data=Memory.allocUtf8String(input), bytes=[];
    for(let i=0;i<=2048;i++) {
      const byte=data.add(i).readU8();
      if(byte)bytes.push(byte);
      else {
        const value=Memory.alloc(bytes.length+mark.length+1);
        value.writeByteArray([...bytes,...mark,0]);
        return value;
      }
    }
    return null;
  }
  function onPaint(finish) {
    awaitingDraw={finish,timeout:setTimeout(()=>completeDraw(false),2500)};
    redraw();
  }
  function schedule(action) {
    return new Promise((resolve,reject)=>{
      const request={action,resolve,reject,timeout:setTimeout(()=>{
        pending.splice(pending.indexOf(request),1);
        reject(Error('CatSystem2 did not update its message window'));
      },3000)};
      pending.push(request);
    });
  }
  function command(message) {
    if(message.action==='mode') {
      if(message.mode!=='embedded' && message.mode!=='overlay')return reply(message,[],'Unknown presentation mode');
      enabled=message.mode==='embedded';
    }
    if(!enabled || message.action==='clear') {
      if(projection) {
        projection=null;
        return new Promise(resolve=>onPaint(()=>{reply(message);snapshot();resolve();}));
      }
    } else if(message.action==='apply' && unit && contents()===unit.source) {
      const update=(message.units || []).find(row=>row.id==='message' && row.revision===unit.revision && row.source===unit.source);
      const text=update?.translation;
      if(typeof text==='string' && text.trim() && !/[\u0000-\u0008\u000b\u000c\u000e-\u001f\\]/u.test(text)) {
        if(projection?.text===text)return reply(message,['message']);
        const buffer=sourceAt(text);
        if(buffer) {
          const update={text,buffer};
          projection=update;
          return new Promise(resolve=>onPaint(accepted=>{
            if(!accepted && projection===update)projection=null;
            reply(message,accepted?['message']:[]);
            resolve();
          }));
        }
      }
    }
    reply(message);
    if(message.action==='mode' || message.action==='snapshot' || message.action==='clear')snapshot();
  }

  Interceptor.attach(at(0x2ec170),{onEnter(){
    if(!matches(this.context.ecx) || this.threadId!==thread || !this.returnAddress.equals(at(0x1f48d4)) || awaitingDraw)return;
    const request=pending.shift();
    if(request) {
      clearTimeout(request.timeout);
      try {request.resolve(request.action());}
      catch(error){request.reject(error);}
    }
  }});
  Interceptor.attach(at(0x2ebbe0),{onEnter(){
    this.target=matches(this.context.ecx) && this.threadId===thread && this.returnAddress.equals(at(0x1f48e3));
  },onLeave(result){
    if(!this.target)return;
    if(projection) {
      if(!unit || contents()!==unit.source){retire(false);return;}
      result.replace(projection.buffer);
    }
    completeDraw(true);
  }});
  for(const offset of [0x2eba30,0x2ebb10,0x2ec280,0x2ed0a0])
    Interceptor.attach(at(offset),{onEnter(){
      if(!matches(this.context.ecx))return;
      retire(offset!==0x2ed0a0);
      if(offset===0x2ed0a0){body=null;thread=0;assembled=false;}
    }});

  return {
    observe(ctx,label,threadId) {
      if(label==='MES_CLEAR'){assembled=false;retire();return;}
      if(label==='MES_SETSTRING') {
        const object=findObject(ctx,'str');
        if(!object || !object.readPointer().equals(vtable) || object.add(4).readS32()!==38)return;
        retire();body=object;thread=threadId;assembled=true;
      } else if(label==='MES_WAITINPUT' && body && threadId===thread && assembled) {
        assembled=false;
        const source=contents();
        if(!source)return;
        unit={source,revision:++revision};
        if(!ready){ready=true;send({type:'presentation_ready'});}
        snapshot();
      }
    },
    reset() {assembled=false;retire();},
    send(message) {
      if(!ready){reply(message,[],'The CatSystem2 message window is unavailable');return;}
      const redrawRequired=(message.action==='apply' && unit) ||
        (projection && (message.action==='clear' || (message.action==='mode' && message.mode==='overlay')));
      return redrawRequired ? schedule(()=>command(message)) : command(message);
    },
    close() {
      if(projection)return schedule(()=>{
        projection=null;
        return new Promise(resolve=>onPaint(resolve));
      });
    },
  };
}
