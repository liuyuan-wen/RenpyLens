// The supported Retouch history renderer commits temporary print areas to an
// indexed layer. Only publish rows tied to the game's active compositor.
function createRetouchHistoryPresentation(engine, hooks, host) {
  const {api, gdi, decode, stringBytes, typeName, bitmap, fonts, addFont,
    fontCreate, fontDelete, select, color, background, draw, flush}=host;
  const kernel=Process.getModuleByName('kernel32.dll');
  const tryLock=api(kernel,'TryEnterCriticalSection','bool',['pointer']);
  const unlock=api(kernel,'LeaveCriticalSection','void',['pointer']);
  const getGdi=api(gdi,'GetObjectW','int',['pointer','int','pointer']);
  const glyphs=api(gdi,'GetGlyphIndicesW','uint',['pointer','pointer','int','pointer','uint']);
  const createDC=api(gdi,'CreateCompatibleDC','pointer',['pointer']);
  const deleteDC=api(gdi,'DeleteDC','bool',['pointer']);
  const createDib=api(gdi,'CreateDIBSection','pointer',['pointer','pointer','uint','pointer','pointer','uint']);
  const address=rva=>engine.base.add(rva);
  const invoke=(name,returns='pointer')=>new NativeFunction(engine.getExportByName(name),returns,['pointer'],'thiscall');
  const message=invoke('?message@MessageContainer@@QBEABVFCString@@XZ');
  const speaker=invoke('?name@MessageContainer@@QBEABVFCString@@XZ');
  const specialRow=['isSystemMessage','isLoadSystemMessage','isRubi','isExtendPrint']
    .map(name=>invoke('?'+name+'@MessageContainer@@QBE_NXZ','uchar'));
  const publish=new NativeFunction(address(0x230ff0),'void',['pointer','int','int'],'thiscall');
  const composing=new Map();
  let scope=null, current=null, serial=0;

  function layer(target) {
    if(typeName(target)!=='.?AVUxLayerSurface@@'||target.add(8).readS32()!==1)return null;
    const surface=target.add(4).readPointer();
    if(typeName(surface)!=='.?AVUxLayerVSurface8@@')return null;
    const header=surface.add(8).readPointer(), data=surface.add(12).readPointer();
    const width=header.add(4).readS32(),height=header.add(8).readS32(), stride=(width+3)&~3;
    const extent=stride*Math.abs(height), memory=Process.findRangeByAddress(data);
    if(header.readU32()!==40 || header.add(14).readU16()!==8 || width<=0 || !height ||
       extent>16*1024*1024 || !memory?.protection.includes('w') ||
       data.add(extent).compare(memory.base.add(memory.size))>0)return null;
    return {target,surface,data,width,height,stride};
  }
  function scanline(plane,y,x) {
    return plane.data.add((plane.height>0?plane.height-1-y:y)*plane.stride+x);
  }
  function rect(left,top,right,bottom) {
    const result=Memory.alloc(16);
    [left,top,right,bottom].forEach((number,index)=>result.add(4*index).writeS32(number));
    return result;
  }
  function originalPixels(row) {
    return Array.from({length:row.height},(_,y)=>new Uint8Array(scanline(row.page.plane,row.top+y,row.left).readByteArray(row.width)));
  }
  function restore(row) {
    const {applied,original}=row;
    if(!applied)return;
    row.applied=null;
    for(let y=0;y<original.length;y++){
      const lane=scanline(row.page.plane,row.top+y,row.left);
      const live=new Uint8Array(lane.readByteArray(row.width));
      for(let x=0;x<live.length;x++){
        if(live[x]===applied[y][x]&&live[x]!==original[y][x])lane.add(x).writeU8(original[y][x]);
      }
    }
  }
  function withViewport(page,operate,repaint=true) {
    if(!scope || current!==page || composing.size || !page.viewport)return false;
    const lock=page.viewport.add(0x86698);
    if(!Process.findRangeByAddress(lock)?.protection.includes('w'))return false;
    if(!tryLock(lock))return false;
    try {
      const view=layer(page.plane.target);
      if(!view||!view.surface.equals(page.plane.surface)||!view.data.equals(page.plane.data))return false;
      operate();
      if(repaint)publish(page.viewport,page.layerId,page.opacity);
      return true;
    }finally{unlock(lock);}
  }
  function restorePresentation() {
    const page=current;
    return !page?.rows.some(row=>row.applied) || withViewport(page,()=>page.rows.forEach(restore));
  }
  function fontFor(row,update,height) {
    const logFont=Memory.alloc(92);
    logFont.writeByteArray(row.logFont);
    const chosen=update.fallback_fonts?.[0];
    if(chosen?.path&&chosen.family&&chosen.family.toLowerCase()!==row.font.family.toLowerCase()) {
      if(!fonts.has(chosen.path)) {
        const path=Memory.allocUtf16String(chosen.path);
        if(!addFont(path,0x10,ptr(0)))return ptr(0);
        fonts.set(chosen.path,path);
      }
      logFont.add(23).writeU8(1);
      logFont.add(28).writeUtf16String(chosen.family.slice(0,31));
    }
    logFont.writeS32(height);
    // Binary glyph masks use the history layer's own foreground palette index.
    logFont.add(26).writeU8(3);
    return fontCreate(logFont);
  }
  function render(row,update) {
    const value=update.translation;
    if(typeof value!=='string'||!value.trim()||value.length>4096)return null;
    const dc=createDC(ptr(0));
    let surface=ptr(0),previousSurface=ptr(0),font=ptr(0),previousFont=ptr(0);
    try {
      if(dc.isNull())return null;
      const info=Memory.alloc(40),data=Memory.alloc(Process.pointerSize);
      info.writeByteArray(new Uint8Array(40));
      info.writeU32(40);info.add(4).writeS32(row.width);info.add(8).writeS32(-row.height);
      info.add(12).writeU16(1);info.add(14).writeU16(32);
      surface=createDib(dc,info,0,data,ptr(0),0);
      if(surface.isNull())return null;
      previousSurface=select(dc,surface);
      const text=Memory.allocUtf16String(value),required=value.replace(/[\t\r\n]/g,'');
      const format=0x810,sign=Math.sign(row.fontHeight)||-1;
      let size=Math.min(row.height,Math.abs(row.fontHeight));
      const minimum=Math.min(size,10);
      while(size>=minimum){
        font=fontFor(row,update,sign*size);
        if(font.isNull())return null;
        previousFont=select(dc,font);
        const area=rect(0,0,row.width,row.height);
        if(draw(dc,text,value.length,area,format|0x400) && area.add(8).readS32()<=row.width &&
           area.add(12).readS32()<=row.height)break;
        select(dc,previousFont);previousFont=ptr(0);
        fontDelete(font);font=ptr(0);
        size-=Math.max(1,Math.floor(size/8));
      }
      if(font.isNull())return null;
      const indices=Memory.alloc(2*required.length);
      if(glyphs(dc,Memory.allocUtf16String(required),required.length,indices,1)===0xffffffff)return null;
      for(let i=0;i<required.length;i++)if(indices.add(i*2).readU16()===0xffff)return null;
      background(dc,1);color(dc,0x00ffffff);
      const bits=data.readPointer(),length=row.width*row.height*4;
      bits.writeByteArray(new Uint8Array(length));
      if(!draw(dc,text,value.length,rect(0,0,row.width,row.height),format))return null;
      flush();
      const mask=new Uint8Array(bits.readByteArray(length));
      return mask.some((channel,index)=>index%4===0&&channel!==0)?mask:null;
    }finally{
      if(!previousFont.isNull())select(dc,previousFont);
      if(!previousSurface.isNull())select(dc,previousSurface);
      if(!surface.isNull())fontDelete(surface);
      if(!font.isNull())fontDelete(font);
      if(!dc.isNull())deleteDC(dc);
    }
  }
  function apply(update) {
    const page=current;
    const row=page?.rows.find(item=>item.id===update.id && item.revision===update.revision && item.source===update.source);
    if(!row||!page.viewport)return false;
    const mask=render(row,update);
    let applied=false;
    withViewport(page,()=>{
      restore(row);
      if(!mask)return;
      const original=originalPixels(row), count=new Uint32Array(256);
      if(original.some((line,y)=>line.some((value,x)=>value!==row.sourcePixels[y][x])))return;
      for(const line of original)for(const value of line)count[value]++;
      let ink=1;
      for(let value=2;value<256;value++)if(count[value]>count[ink])ink=value;
      if(!count[ink]||count[0]<=row.width*row.height/2)return;
      const output=original.map((line,y)=>line.map((_,x)=>mask[4*(x+row.width*y)]?ink:0));
      row.original=original;row.applied=output;
      for(let y=0;y<output.length;y++)scanline(page.plane,row.top+y,row.left).writeByteArray(output[y]);
      applied=true;
    });
    return applied;
  }
  function captureFont(area){
    const font=area.add(0x1e0).readPointer(),buffer=Memory.alloc(92);
    if(font.isNull()||getGdi(font,92,buffer)!==92)return null;
    const family=buffer.add(28).readUtf16String(32).split('\0')[0];
    if(!family)return null;
    const style=((buffer.add(16).readS32()>=700?'Bold ':'')+(buffer.add(20).readU8()?'Italic':'')).trim();
    return {font:{id:'retouch:'+family+':'+style,family,style},logFont:buffer.readByteArray(92),
      fontHeight:buffer.readS32()};
  }
  const backlog=engine.getExportByName('?backlog_1@RetouchSystem@@AAEXHH@Z');
  const exit=engine.getExportByName('?tmExitPrintHistory@UxAsyncSubsystem@@QAEXH_N@Z');
  const print=engine.getExportByName('?printHistory@RetouchPrintManager@@QAEHAAVUxLayerSurface@@AAHQAH2H_NAAVscobjPrintArea@@4PAV?$map@HHU?$less@H@std@@V?$allocator@U?$pair@$$CBHH@std@@@2@@std@@@Z');
  const rowMethod=engine.enumerateExports().find(item=>item.name.startsWith('?printHistorySub@RetouchPrintManager@@'));
  hooks.push(Interceptor.attach(backlog,{
    onEnter(){scope={thread:this.threadId};},
    onLeave(){scope=null;current=null;composing.clear();}
  }));
  hooks.push(Interceptor.attach(exit,{onEnter(args){
    if(!scope || args[0].toInt32()!==0)return;
    try {restorePresentation();} finally {current=null;}
  }}));
  hooks.push(Interceptor.attach(print,{
    onEnter(args){
      if(!scope||![0x157dc5,0x157eb9].some(rva=>this.returnAddress.equals(address(rva))))return;
      try {
        const owner=this.context.esi, plane=layer(args[0]);
        if(!plane||!owner.add(0xc).readPointer().equals(plane.target))return;
        if(current?.plane.target.equals(plane.target)&&current.plane.surface.equals(plane.surface)&&
           current.plane.data.equals(plane.data))current.rows.forEach(restore);
        current=null;
        this.page={plane,owner,rows:[],layerId:owner.add(0x14).readS32()};
        composing.set(this.threadId,this.page);
      }catch(_){}
    },
    onLeave(){if(this.page){composing.delete(this.threadId);if(scope)current=this.page;}}
  }));
  hooks.push(Interceptor.attach(rowMethod.address,{
    onEnter(args){
      const page=composing.get(this.threadId);
      if(!page)return;
      page.row=null;
      try {
        const area=args[0].add(20).readPointer();
        if(area.isNull()||typeName(area)!=='.?AVFCPrintArea@@')return;
        const view=bitmap(area);
        if(!view||view.bits.equals(page.plane.data)||specialRow.some(check=>check(args[1]))||
           stringBytes(speaker(args[1])).length)return;
        const source=decode(stringBytes(message(args[1]))).trim();
        const left=area.add(0x150).readS32(), right=area.add(0x158).readS32();
        const appearance=captureFont(area);
        if(!source||!appearance||left<0||right<=left||right>page.plane.width)return;
        page.row={page,source,left,width:right-left,bitmap:view,...appearance};
      }catch(_){}
    }
  }));
  hooks.push(Interceptor.attach(address(0x1e6d50),{onEnter(args){
    const page=composing.get(this.threadId), candidate=page?.row;
    if(!candidate?.logFont||!this.returnAddress.equals(address(0x1f03d6)))return;
    const {plane}=page, rows=args[5].toInt32(), step=-args[1].toInt32()/plane.stride;
    if(args[0].compare(plane.data)<0 ||
       args[0].compare(plane.data.add(plane.stride*Math.abs(plane.height)))>=0)return;
    const start=args[0].sub(plane.data).toInt32(), last=start/plane.stride+step*(rows-1);
    if(args[4].toInt32()!==plane.width||Math.abs(step)!==1||start<0||start%plane.stride||
       rows<=0||rows>512||last<0||Math.max(last,start/plane.stride)>=Math.abs(plane.height)||
       args[2].compare(candidate.bitmap.bits)<0||
       args[2].compare(candidate.bitmap.bits.add(candidate.bitmap.length))>=0)return;
    const top=plane.height>0?plane.height-1-Math.max(last,start/plane.stride):Math.min(last,start/plane.stride);
    if(page.rows.some(row=>top<row.top+row.height&&row.top<top+rows))return;
    const revision=++serial;
    page.rows.push({...candidate,top,height:rows,id:'retouch-history/'+revision,revision});
    page.row=null;
  }}));
  hooks.push(Interceptor.attach(address(0x230ff0),{
    onEnter(args){
      if(!scope||!current||![0x157e31,0x157f22].some(rva=>this.returnAddress.equals(address(rva))))return;
      const owner=this.context.esi, layerId=args[0].toInt32(), opacity=args[1].toInt32();
      if(!owner.equals(current.owner)||!owner.add(0xc).readPointer().equals(current.plane.target)||
         layerId!==current.layerId||layerId<0||layerId>0xdf||opacity!==255)return;
      this.page=current;this.viewport=this.context.ecx;this.opacity=opacity;
    },
    onLeave(){
      if(this.page&&current===this.page){
        for(const row of this.page.rows)row.sourcePixels=originalPixels(row);
        this.page.viewport=this.viewport;this.page.opacity=this.opacity;
      }
    }
  }));
  return {
    apply, restore:restorePresentation,
    units:()=>current?.viewport?current.rows.map(({id,revision,source,font})=>
      ({id,revision,source,role:'interface',typography:{font}})):[]
  };
}
