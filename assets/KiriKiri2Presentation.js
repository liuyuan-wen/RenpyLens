// Run TJS only on the existing game's GUI thread. TVP exceptions stay with
// the engine; script compilation and data errors are caught inside TJS.
(() => {
  const main=Process.enumerateThreads()[0].id, user=Process.getModuleByName('user32.dll');
  const x64=Process.arch==='x64', pointerSize=x64?8:4, winAbi=x64?'win64':'stdcall';
  if(kiriZ && Process.arch!=='ia32' && !x64) return;
  const tasks=[], hooks=[], fonts=new Map();
  let active=false, ready=false, stopped=false, timer=null;
  let exporter=null, zObserver=null;

  function belongs(address,module,permission) {
    const range=Process.findRangeByAddress(address);
    return range && range.protection.includes(permission) && address.compare(module.base)>=0 &&
      address.compare(module.base.add(module.size))<0;
  }
  function validExporter(pointer) {
    if(!belongs(pointer,image,'r')) return false;
    const table=pointer.readPointer();
    return belongs(table,image,'r') && belongs(table.readPointer(),image,'x') &&
      belongs(table.add(pointerSize).readPointer(),image,'x');
  }
  function isParser(module) {return module.name.toLowerCase()==='kagparser.dll';}
  if(kiriZ) {
    zObserver=Process.attachModuleObserver({onAdded(module) {
      if(!isParser(module)) return;
      const link=module.findExportByName('V2Link');
      if(link) hooks.push(Interceptor.attach(link,{onEnter(args) {
        if(validExporter(args[0])) exporter=args[0];
      }}));
    }});
  }
  function exporterForZ() {
    if(exporter) return exporter;
    // A running KAGParser can have linked before the observer attached.
    // Check its V2Link argument store and the player's executable query table.
    const plugin=Process.findModuleByName('KAGParser.dll');
    const link=plugin && plugin.findExportByName('V2Link');
    if(!link) return null;
    const matches=Memory.scanSync(link,96,x64?'48 89 0d ?? ?? ?? ??':'8b 4d 08 89 0d ?? ?? ?? ??');
    if(matches.length!==1) return null;
    const store=matches[0].address;
    const slot=x64?store.add(7).add(store.add(3).readS32()):store.add(5).readPointer();
    if(!belongs(slot,plugin,'w')) return null;
    const candidate=slot.readPointer();
    if(validExporter(candidate)) exporter=candidate;
    return exporter;
  }
  function query(name) {
    const table=kiriZ ? exporterForZ() :
      new NativeFunction(image.getExportByName('TVPGetFunctionExporter'),'pointer',[],'stdcall')();
    if(!table) throw new Error('KiriKiri Z KAGParser plug-in has not linked');
    const buffer=Memory.allocUtf8String(name), names=Memory.alloc(pointerSize), result=Memory.alloc(pointerSize);
    names.writePointer(buffer);result.writePointer(ptr(0));
    const fn=new NativeFunction(table.readPointer().add(pointerSize).readPointer(),'bool',
      ['pointer','pointer','pointer','uint'],kiriZ&&!x64?'mscdecl':winAbi);
    if(!fn(table,names,result,1)) throw new Error('Missing KiriKiri script API: '+name);
    const address=result.readPointer();
    if(kiriZ&&!belongs(address,image,'x')) throw new Error('Invalid KiriKiri script API: '+name);
    return address;
  }
  let construct,clear,evaluate;
  function execute(code) {
    if(!construct) {
      construct=new NativeFunction(query('tTJSString::tTJSString(const tjs_char *)'),'void',['pointer','pointer'],winAbi);
      clear=new NativeFunction(query('void tTJSVariant::Clear()'),'void',['pointer'],winAbi);
      evaluate=new NativeFunction(query('void ::TVPExecuteExpression(const ttstr &,tTJSVariant *)'),'void',['pointer','pointer'],{abi:winAbi,exceptions:'propagate'});
    }
    const type=2*pointerSize, size=type+4;
    const input=Memory.alloc(size), result=Memory.alloc(size), text=Memory.allocUtf16String(code);
    input.writeByteArray(new Uint8Array(size));result.writeByteArray(new Uint8Array(size));
    construct(input,text);
    try {
      evaluate(input,result);
      if(result.add(type).readU32()===2) return variantString(result.readPointer());
      return '';
    } finally {clear(result);input.add(type).writeU32(2);clear(input);}
  }
  function schedule(code) {
    if(stopped) return Promise.reject(new Error('KiriKiri display connection has ended'));
    return new Promise((resolve,reject)=>{
      const guarded='(function(){try{return ('+code+');}catch(e){return "!"+e.message+"\\n"+e.trace;}})()';
      tasks.push({code:guarded,resolve,reject});
      new NativeFunction(user.getExportByName('PostThreadMessageW'),'bool',['uint','uint','pointer','pointer'],winAbi)(main,0,ptr(0),ptr(0));
    });
  }
  function dispatch() {
    if(this.threadId!==main || active || !tasks.length) return;
    active=true;
    try {
      while(tasks.length) {
        const task=tasks.shift();
        try {task.resolve(execute(task.code));} catch(error) {task.reject(error);}
      }
    } finally {active=false;}
  }
  for(const name of ['PeekMessageA','PeekMessageW','GetMessageA','GetMessageW'])
    hooks.push(Interceptor.attach(user.getExportByName(name),{onLeave:dispatch}));
  function packets(value) {
    if(value.startsWith('!')) throw new Error(value.substring(1));
    for(const packet of JSON.parse(value || '[]')) {
      if(packet.type==='kag_z_tag') acceptZTag(packet);
      else if(packet.type==='kag_z_reset') resetZPosition();
      else if(packet.type==='kag_z_ready') {
        if(!hooked) {hooked=true;send({type:'hook_ready'});}
      } else send(packet);
    }
  }
  const gdi=Process.getModuleByName('gdi32.dll');
  const addFont=new NativeFunction(gdi.getExportByName('AddFontResourceExW'),'int',['pointer','uint32','pointer'],winAbi);
  const removeFont=new NativeFunction(gdi.getExportByName('RemoveFontResourceExW'),'int',['pointer','uint32','pointer'],winAbi);
  function prepare(message) {
    for(const unit of message.units || []) for(const font of unit.fallback_fonts || []) if(!fonts.has(font.path)) {
      const path=Memory.allocUtf16String(font.path);
      if(!addFont(path,0x10,ptr(0))) throw new Error('Unable to load the game display font');
      fonts.set(font.path,path);
    }
  }
  function tjs(value) {
    if(value===null || value===undefined) return 'void';
    if(typeof value==='string') return JSON.stringify(value);
    if(typeof value==='number' || typeof value==='boolean') return String(value);
    if(Array.isArray(value)) return '['+value.map(tjs).join(',')+']';
    return '%['+Object.entries(value).map(([key,item])=>JSON.stringify(key)+'=>'+tjs(item)).join(',')+']';
  }
  const previous=rpc.exports.shutdown;
  rpc.exports.presentation=async message=>{
    if(!ready) throw new Error('KiriKiri display connection is not ready');
    prepare(message);
    packets(await schedule('(global.__renpylens_display.command('+tjs(message)+'),global.__renpylens_display.poll())'));
  };
  rpc.exports.shutdown=async()=>{
    if(stopped) return true;
    if(timer) clearInterval(timer);
    if(ready) {
      const close=kiriZ?'(global.__renpylens_z_conductor.close(),global.__renpylens_display.close(),"")':
        '(global.__renpylens_display.close(),"")';
      const result=await schedule(close);
      if(result.startsWith('!')) throw new Error(result.substring(1));
    }
    stopped=true;
    if(zObserver) zObserver.detach();
    for(const hook of hooks) hook.detach();
    for(const path of fonts.values()) removeFont(path,0x10,ptr(0));
    fonts.clear();
    if(previous) previous();
    return true;
  };
  // Script classes are available once the player reaches its normal event
  // loop. The expression catches compilation failures without native dialogs.
  const poll=kiriZ?'(function(){var data=global.__renpylens_display.poll(),tags=global.__renpylens_z_conductor.poll();'+
    'return tags=="" ? data : (data=="[]" ? "["+tags+"]" : data.substring(0,data.length-1)+","+tags+"]");})()':
    'global.__renpylens_display.poll()';
  const initZ=kiriZ?'Scripts.eval('+JSON.stringify(config.kiri_z_runtime)+');':'';
  const initialize='(function(){try{Scripts.eval('+JSON.stringify(config.presentation)+');'+initZ+
    'global.__renpylens_display.dialogueLayers='+tjs(config.dialogue_layers || [])+';global.__renpylens_display.speakerLayers='+
    tjs(config.speaker_layers || [])+';return '+poll+';}catch(e){return "!"+e.message+"\\n"+e.trace;}})()';
  let pollPending=false;
  timer=setInterval(()=>{
    if(stopped || pollPending) return;
    if(kiriZ && !exporterForZ()) return;
    pollPending=true;
    schedule(ready?poll:initialize).then(value=>{
      packets(value);ready=true;
    }).catch(error=>send({type:'bridge_error',message:String(error)})).finally(()=>{pollPending=false;});
  },250);
})();
