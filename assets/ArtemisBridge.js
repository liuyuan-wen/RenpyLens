'use strict';

// Artemis embeds Lua 5.1 without exports. Identify the standard getS reader
// and registered print function by their code/table structure, never an RVA.
const image = Process.enumerateModules().find(m => /\.exe$/i.test(m.path));
const x86 = Process.arch === 'ia32';
const layout = x86
  ? {top:8, base:12, frame:20, stack:32, globals:72, func:4, closureKind:6, closureFunction:16,
     array:12, nodes:16, nodeSize:32, nodeCount:7, stringSize:12, stringData:16}
  : {top:16, base:24, frame:40, stack:64, globals:120, func:8, closureKind:10, closureFunction:32,
     array:24, nodes:32, nodeSize:40, nodeCount:11, stringSize:16, stringData:24};
const observer = globalThis.RENPYLENS_OBSERVER || '';
let hooked = false;
let injected = 0;
let error = '';
let bootstrapped = false;
let entering = false;
let pendingInstall = true;
let stopping = false;
const controls = new Map();
const tasks = [];
let scheduleLua = null;
let presentationTimer = null;
const tagEvents = [];
let nativeTagClosure = null, nativeTagFunction = null, nativeTagListener = null;
function luaValue(value) {
  if (value === null || value === undefined) return 'nil';
  if (typeof value === 'string') return '"'+Array.from(unescape(encodeURIComponent(value)),c=>c.charCodeAt(0)).map(c=>'\\'+String(c).padStart(3,'0')).join('')+'"';
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) return '{'+value.map(luaValue).join(',')+'}';
  return '{'+Object.entries(value).map(([key,item])=>'['+luaValue(key)+']='+luaValue(item)).join(',')+'}';
}
let stopDiscovery = (keep) => {};

function readSize(address) {
  return x86 ? address.readU32() : address.readU64().toNumber();
}

function stringLength(value) {
  return readSize(value.add(layout.stringSize));
}

function luaString(value, length) {
  return value.add(layout.stringData).readUtf8String(length);
}

function tableField(table, name) {
  // Loaned Lua 5.1 Table/Node references. The observer owns these ASCII field names.
  const nodes=table.add(layout.nodes).readPointer(), size=1<<table.add(layout.nodeCount).readU8();
  for (let i=0; i<size; i++) {
    const node=nodes.add(i*layout.nodeSize);
    if (node.add(24).readS32()!==4) continue;
    const key=node.add(16).readPointer();
    if (stringLength(key)!==name.length) continue;
    const bytes=new Uint8Array(key.add(layout.stringData).readByteArray(name.length));
    if (bytes.every((v,j)=>v===name.charCodeAt(j))) return node;
  }
  throw new Error('Missing Lua observer field: '+name);
}

const registrations = new Map();
function registeredFunction(name, near) {
  const encoded = Array.from(name).map(c => c.charCodeAt(0).toString(16).padStart(2, '0')).join(' ') + ' 00';
  const functions = [];
  for (const s of Memory.scanSync(image.base, image.size, encoded)) {
    const bytes = [];
    let value = BigInt(s.address.toString());
    for (let i=0; i<Process.pointerSize; i++) { bytes.push(Number(value & 255n).toString(16).padStart(2,'0')); value >>= 8n; }
    for (const ref of Memory.scanSync(image.base, image.size, bytes.join(' '))) {
      const fn = ref.address.add(Process.pointerSize).readPointer();
      const range = Process.findRangeByAddress(fn);
      if (range && range.protection.includes('x') && fn.compare(image.base)>=0 && fn.compare(image.base.add(image.size))<0) functions.push({fn,site:ref.address});
    }
  }
  registrations.set(name, functions);
  const candidates = near ? functions.filter(p => (registrations.get(near)||[]).some(q => Math.abs(p.site.sub(q.site).toInt32()) < 512)) : functions;
  return candidates.map(p=>p.fn).filter((p,i,a) => a.findIndex(q=>q.equals(p))===i);
}

function executableAddress(address) {
  const range=Process.findRangeByAddress(address);
  return range && range.protection.includes('x') && address.compare(image.base)>=0 &&
    address.compare(image.base.add(image.size))<0;
}

function uniqueCode(address, size, signature) {
  const matches=Memory.scanSync(address,size,signature);
  if (matches.length!==1 || !executableAddress(matches[0].address))
    throw new Error('No unique Artemis x86 Lua function boundary');
  return matches[0].address;
}

function x86CallerClean(target, count) {
  // The x86 compiler places L and the callback in ECX/EDX and retains caller cleanup.
  const page=Memory.alloc(Process.pageSize);
  Memory.patchCode(page,64,code => {
    const writer=new X86Writer(code,{pc:page});
    writer.putMovRegRegOffsetPtr('ecx','esp',4);
    writer.putMovRegRegOffsetPtr('edx','esp',8);
    for (let i=2;i<count;i++) {
      writer.putMovRegRegOffsetPtr('eax','esp',count*4);
      writer.putPushReg('eax');
    }
    writer.putCallAddress(target);
    writer.putAddRegImm('esp',(count-2)*4);
    writer.putRet();
    writer.flush();
  });
  if (!Memory.protect(page,Process.pageSize,'r-x')) throw new Error('Unable to initialize the Artemis x86 ABI adapter');
  return {page,invoke:new NativeFunction(page,'int',Array(count).fill('pointer'),'mscdecl')};
}

function x86Lua(prints) {
  const compile=registeredFunction('loadstring','print'), pcall=registeredFunction('pcall','print');
  if (prints.length!==1 || compile.length!==1 || pcall.length!==1)
    throw new Error('No unique Artemis x86 Lua base library');
  const loadSite=uniqueCode(compile[0],0xf8,
    'ba ?? ?? ?? ?? 89 44 24 14 8d 44 24 10 51 50 8b ce 89 7c 24 18 e8 ?? ?? ?? ?? 83 c4 08 85 c0');
  const reader=loadSite.add(1).readPointer();
  if (!executableAddress(reader) || !uniqueCode(reader,33,
    '55 8b ec 8b 45 0c 8b 50 04 85 d2 75 04 33 c0 5d c3 8b 4d 10 89 11 c7 40 04 00 00 00 00 8b 00 5d c3').equals(reader))
    throw new Error('No Artemis x86 Lua buffer reader');
  const loadAddress=ptr(Instruction.parse(loadSite.add(21)).operands[0].value);
  const callSite=uniqueCode(pcall[0],0xe9,
    '8b 4e 08 ba ?? ?? ?? ?? 8b c1 c7 44 24 0c ff ff ff ff 2b 46 0c 83 e0 f0 2b c8 8d 44 24 08 89 4c 24 08 2b 4e 20 6a 00 51 50 8b ce e8 ?? ?? ?? ?? 8b 56 14 83 c4 0c');
  const callback=callSite.add(4).readPointer();
  const callAddress=ptr(Instruction.parse(callSite.add(43)).operands[0].value);
  if (!executableAddress(callback) || !executableAddress(loadAddress) || !executableAddress(callAddress))
    throw new Error('Invalid Artemis x86 Lua execution boundary');
  const dispatchSite=uniqueCode(callback,24,'ff 72 04 8b 12 e8 ?? ?? ?? ?? 83 c4 04 5d c3');
  const dispatch=ptr(Instruction.parse(dispatchSite.add(5)).operands[0].value);
  if (!executableAddress(dispatch)) throw new Error('Invalid Artemis x86 Lua call dispatcher');
  const precallSite=uniqueCode(dispatch,128,'ff 75 08 8b d7 8b ce e8 ?? ?? ?? ?? 83 c4 04 85 c0');
  const precall=ptr(Instruction.parse(precallSite.add(7)).operands[0].value);
  if (!executableAddress(precall)) throw new Error('Invalid Artemis x86 Lua C function boundary');
  const compiler=x86CallerClean(loadAddress,4), executor=x86CallerClean(callAddress,5);
  return {reader,precall,
    load(L,bytes,size,chunk) {
      const buffer=Memory.alloc(8);
      buffer.writePointer(bytes);
      buffer.add(4).writeU32(size);
      return compiler.invoke(L,reader,buffer,chunk);
    },
    call(L,top,offset) {
      const args=Memory.alloc(8);
      args.writePointer(top);
      args.add(4).writeS32(0);
      return executor.invoke(L,callback,args,ptr(offset),ptr(0));
    }};
}

function x64Lua(prints) {
  const readers = Memory.scanSync(image.base, image.size, '48 8b 42 08 48 85 c0 75 01 c3 49 89 00 48 8b 02 48 c7 42 08 00 00 00 00 c3');
  if (readers.length !== 1 || prints.length !== 1) throw new Error('No unique Artemis Lua reader/print boundary');
  const loaders = Memory.scanSync(image.base, image.size,
    '4c 8b dc 49 89 5b 08 49 89 73 10 57 48 81 ec 90 00 00 00 48 8b d9 49 89 4b f0 33 c9 49 89 53 98 4d 85 c9 4d 89 43 a0');
  const pcalls = registeredFunction('pcall', 'print');
  const types = registeredFunction('type', 'print');
  if (loaders.length !== 1 || pcalls.length !== 1 || types.length !== 1)
    throw new Error('No unique Artemis Lua attach boundary (load='+loaders.length+', pcall='+pcalls.length+', type='+types.length+')');
  const load = new NativeFunction(loaders[0].address, 'int', ['pointer','pointer','uint64','pointer']);
  // luaB_pcall inlines the public API. Resolve its protected-call callback and
  // luaD_pcall from instructions, and use that API without changing L.base.
  let at = pcalls[0], callback = null, protectedCall = null;
  for (let i=0; i<65; i++) {
    const ins = Instruction.parse(at), operands = ins.operands;
    if (ins.mnemonic==='lea' && operands[0].value==='rdx' && operands[1].value.base==='rip')
      callback = ins.next.add(operands[1].value.disp);
    if (callback && ins.mnemonic==='call' && operands[0].type==='imm') { protectedCall=ptr(operands[0].value); break; }
    at=ins.next;
  }
  if (!callback || !protectedCall) throw new Error('No Artemis protected Lua call boundary');
  // Resolve luaD_precall through f_call -> luaD_call. Observe that dispatcher
  // only to discover a Lua C function that the running game actually invokes.
  // Installation happens when that C function returns, with a valid Lua frame.
  let dispatch = null;
  at = callback;
  for (let i=0; i<8; i++) {
    const ins = Instruction.parse(at);
    if (ins.mnemonic==='jmp' && ins.operands[0].type==='imm') {
      dispatch=ptr(ins.operands[0].value); break;
    }
    at=ins.next;
  }
  if (!dispatch) throw new Error('No Artemis Lua dispatch boundary');
  let precall = null;
  at = dispatch;
  for (let i=0; i<70; i++) {
    const ins=Instruction.parse(at), next=Instruction.parse(ins.next);
    if (ins.mnemonic==='call' && ins.operands[0].type==='imm' &&
        next.mnemonic==='test' && next.opStr==='eax, eax') {
      precall=ptr(ins.operands[0].value); break;
    }
    at=ins.next;
  }
  if (!precall) throw new Error('No Artemis Lua C function boundary');
  const call = new NativeFunction(protectedCall, 'int', ['pointer','pointer','pointer','int64','int64']);
  return {reader:readers[0].address,precall,load,
    call(L,top,offset) {
      const args=Memory.alloc(16);
      args.writePointer(top);
      args.add(8).writeS32(0);
      return call(L,callback,args,offset,0);
    }};
}

function install() {
  if (Process.platform!=='windows' || (!x86 && Process.arch!=='x64'))
    throw new Error('Artemis requires a supported Windows Lua 5.1 runtime');
  const prints=registeredFunction('print');
  const vm=x86 ? x86Lua(prints) : x64Lua(prints);
  const source = Memory.allocUtf8String(observer + '\nif __renpylens_snapshot then __renpylens_snapshot() end');
  const sourceSize = unescape(encodeURIComponent(observer + '\nif __renpylens_snapshot then __renpylens_snapshot() end')).length;
  const chunk = Memory.allocUtf8String('@RenpyLens/observer');
  const boundaries=new Map();
  let discovery=null;
  stopDiscovery = (keep) => {
    if (discovery) { discovery.detach(); discovery=null; }
    for (const [key,listener] of boundaries) {
      if (key !== keep) { listener.detach(); boundaries.delete(key); }
    }
  };
  function executeLua(L, code) {
    code += "; __renpylens_presentation_packets='[]'; if __renpylens_presentation then __renpylens_presentation_packets=__renpylens_presentation.take() end";
    const top=L.add(layout.top), stack=L.add(layout.stack);
    const offset=top.readPointer().sub(stack.readPointer()).toInt32();
    const bytes = Memory.allocUtf8String(code);
    try {
      if (vm.load(L, bytes, unescape(encodeURIComponent(code)).length, chunk) !== 0)
        throw new Error('Artemis display command compilation failed');
      if (vm.call(L,stack.readPointer().add(offset),offset) !== 0) {
        const value=top.readPointer().sub(16);
        throw new Error(value.add(8).readS32()===4 ? luaString(value.readPointer()) : 'Artemis display command failed');
      }
      const globals=L.add(layout.globals).readPointer();
      const packet=tableField(globals,'__renpylens_presentation_packets').readPointer();
      const encoded=luaString(packet,stringLength(packet));
      for (const event of JSON.parse(encoded))
        send({type:'lua_event',bytes:Array.from(event,c=>c.charCodeAt(0))});
      try {
        const field=tableField(globals,'__renpylens_native_tag');
        if (field.add(8).readS32()===6) {
          nativeTagClosure=field.readPointer();
          const address=nativeTagClosure.add(layout.closureFunction).readPointer();
          if (!nativeTagFunction || !nativeTagFunction.equals(address)) {
            if (nativeTagListener) nativeTagListener.detach();
            nativeTagFunction=address;
            nativeTagListener=Interceptor.attach(address,{onEnter(args) {
              if (entering || stopping) return;
              const state=args[0],frame=state.add(layout.frame).readPointer();
              if (frame.isNull()) return;
              const functionSlot=frame.add(layout.func).readPointer();
              if (functionSlot.isNull() || !functionSlot.readPointer().equals(nativeTagClosure)) return;
              const value=state.add(layout.base).readPointer().add(16);
              if (value.add(8).readS32()!==5) return;
              const table=value.readPointer(),first=table.add(layout.array).readPointer();
              if (first.isNull() || first.add(8).readS32()!==4) return;
              const name=luaString(first.readPointer());
              if (!['chgmsg','lyprop','lydel','lyedit'].includes(name)) return;
              try {
                const id=tableField(table,'id');
                if (id.add(8).readS32()===4)
                  tagEvents.push({name,id:luaString(id.readPointer())});
              } catch (_) {} // Closing chgmsg restores its stack without an id.
            }});
          }
        }
      } catch (_) {} // e is published after the first script state starts.
    } finally { top.writePointer(stack.readPointer().add(offset)); }
  }
  scheduleLua = code => new Promise((resolve,reject) => {
    tasks.push({code,resolve,reject});
    // A startup C function may never run again while a dialogue waits. Find
    // a live Lua boundary for each batch instead of pinning work to that call.
    awaitBoundary();
  });
  function observeBoundary(boundary) {
    const key=boundary.toString();
    if (boundaries.has(key)) return;
    boundaries.set(key,Interceptor.attach(boundary, {
    onEnter(args) { this.L = args[0]; },
    onLeave() {
      if (stopping || entering || (!pendingInstall && !tasks.length)) return;
      if (!pendingInstall) {
        entering = true;
        try {
          while (tasks.length) {
            const task = tasks.shift();
            try { executeLua(this.L, task.code); task.resolve(true); }
            catch (failure) { task.reject(failure); }
          }
        } finally { entering = false; stopDiscovery(key); }
        return;
      }
      entering = true;
      pendingInstall = false;
      const L=this.L, top=L.add(layout.top), stack=L.add(layout.stack);
      const topOffset=top.readPointer().sub(stack.readPointer()).toInt32();
      const globals=L.add(layout.globals).readPointer(), controlKey=globals.toString();
      // The previous control is rooted in _G until this installation replaces
      // it. Stop retaining that address before any Lua allocation or GC.
      controls.delete(controlKey);
      try {
        if (vm.load(L, source, sourceSize, chunk) !== 0) throw new Error('Observer compilation failed');
        if (vm.call(L,stack.readPointer().add(topOffset),topOffset)!==0) {
          const value=top.readPointer().sub(16);
          const message=value.add(8).readS32()===4 ? luaString(value.readPointer()) : 'unknown error';
          throw new Error('Observer failed: '+message);
        }
        const state=tableField(globals,'__renpylens_state').readPointer();
        const control=tableField(state,'control').readPointer();
        const slot=control.add(layout.array).readPointer();
        if (slot.add(8).readS32()!==1) throw new Error('Invalid Lua observer control flag');
        if (stopping) slot.writeS32(0);
        else controls.set(controlKey,slot);
        bootstrapped = true;
        injected++;
      } catch (e) { error = String(e); send({type:'bridge_error',message:error}); }
      // Observer calls can grow Lua's stack. Restore an offset, never a stale
      // pointer into the old allocation.
      finally {
        top.writePointer(stack.readPointer().add(topOffset));
        entering = false;
        stopDiscovery(key);
      }
    }
    }));
  }
  function awaitBoundary() {
    if (discovery || stopping) return;
    discovery=Interceptor.attach(vm.precall, {
      onEnter(args) {
        if ((!pendingInstall && !tasks.length) || stopping || entering) return;
        const value=x86 ? this.context.edx : args[1];
        if (value.add(8).readS32()!==6) return;
        const closure=value.readPointer();
        if (closure.add(layout.closureKind).readU8()===1) observeBoundary(closure.add(layout.closureFunction).readPointer());
      }
    });
  }
  awaitBoundary();
  Interceptor.attach(prints[0], {
    onEnter(args) {
      const base=args[0].add(layout.base).readPointer();
      if (base.add(8).readS32() !== 4) return;
      const str = base.readPointer();
      const size=stringLength(str);
      if (size < 11 || size > 4*1024*1024) return;
      if (str.add(layout.stringData).readU8()===30 && luaString(str,10) === '\x1eRENPYLENS')
        send({type:'lua_event', bytes:Array.from(new Uint8Array(str.add(layout.stringData+10).readByteArray(size-10)))});
    }
  });
  Interceptor.attach(vm.reader, {
    onEnter(args) { this.size = args[2]; },
    onLeave(result) {
      if (!stopping && !entering && !result.isNull()) {
        const size=readSize(this.size);
        const prefix=String.fromCharCode(...new Uint8Array(result.readByteArray(Math.min(size,256))));
        if (/^\s*(?:--[^\n]*\n\s*)*astver\s*=\s*2/.test(prefix))
          send({type:'script_data',bytes:Array.from(new Uint8Array(result.readByteArray(size)))});
        pendingInstall = true;
        awaitBoundary();
      }
    }
  });
  const render = x86 ? [] : Memory.scanSync(image.base, image.size,
    '48 89 5c 24 20 55 56 57 48 83 ec ?? 48 8b 05 ?? ?? ?? ?? 48 33 c4 48 89 44 24 ?? 48 8b fa 48 8b d9 48 8b 01 80 3a 0a 75 0d');
  if (render.length === 1) Interceptor.attach(render[0].address, {
    onEnter(args) { send({type:'render_check',text:args[1].readUtf8String()}); }
  });
  presentationTimer = setInterval(() => {
    if (bootstrapped && !stopping && !tasks.length)
      scheduleLua('if __renpylens_presentation then __renpylens_presentation.observe('+luaValue(tagEvents.splice(0))+'); __renpylens_presentation.poll() end').catch(failure => {
        send({type:'bridge_error',message:String(failure)});
      });
  },250);
  hooked = true;
  send({type:'hook_ready'});
}

rpc.exports = {
  status(){ return {loaded:true,hooked,injected,bootstrapped,controls:controls.size,error}; },
  presentation(message) {
    if (!bootstrapped || !scheduleLua) throw new Error('Artemis display connection is not ready');
    return scheduleLua('if __renpylens_presentation then __renpylens_presentation.command('+luaValue(message)+') end');
  },
  async shutdown() {
    if (presentationTimer) clearInterval(presentationTimer);
    if (bootstrapped && scheduleLua)
      await scheduleLua('if __renpylens_presentation then __renpylens_presentation.close() end; if __renpylens_disable then __renpylens_disable() end');
    stopping = true;
    pendingInstall = false;
    stopDiscovery();
    if (nativeTagListener) nativeTagListener.detach();
    for (const slot of controls.values()) slot.writeS32(0);
    bootstrapped=false;
    return true;
  }
};
try { install(); } catch(e) { error=String(e);send({type:'bridge_error',message:error}); }
