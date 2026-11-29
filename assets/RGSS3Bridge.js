'use strict';
const config = globalThis.RENPYLENS_RGSS3;
let loaded = false, hooked = false, error = '';
let stopping = false;
// This page belongs to the game process, so Ruby wrappers can still read the
// disabled flag after Frida detaches. It is reclaimed when the process exits.
const kernel = Process.getModuleByName('kernel32.dll');
const allocate = new NativeFunction(kernel.getExportByName('VirtualAlloc'), 'pointer',
  ['pointer','uint32','uint32','uint32'], 'stdcall');
const control = allocate(ptr(0), 4096, 0x3000, 0x40);
if (control.isNull()) throw new Error('Unable to allocate RGSS3 observer control');
control.writeU32(1);
control.add(4).writeU32(config.limit);
const ruby = config.observer.replace('__RENPYLENS_CONTROL__', control.toUInt32().toString());
// Only data crosses the public RPC. Hex bytes avoid Ruby interpolation and
// preserve UTF-8 on the runtime's legacy Windows code page.
function rubyValue(value) {
  if (value === null || value === undefined) return 'nil';
  if (typeof value === 'string')
    return '"' + Array.from(unescape(encodeURIComponent(value)), ch => '\\x'+ch.charCodeAt(0).toString(16).padStart(2,'0')).join('') + '".force_encoding("UTF-8")';
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) return '['+value.map(rubyValue).join(',')+']';
  return '{'+Object.entries(value).map(([key,item])=>rubyValue(key)+'=>'+rubyValue(item)).join(',')+'}';
}
const source = Memory.allocUtf8String('# encoding: UTF-8\nbegin; eval(' + rubyValue(ruby) + ', TOPLEVEL_BINDING, "RenpyLens"); rescue Exception => e; Win32API.new("kernel32", "OutputDebugStringA", "p", "v").call("RENPYLENS_RGSS3_ERROR:" + e.message + e.backtrace.join(";")); end');
const release = new NativeFunction(kernel.getExportByName('VirtualFree'),'int',['pointer','uint32','uint32'],'stdcall');
const fontModule = Process.getModuleByName('gdi32.dll');
const addFont = new NativeFunction(fontModule.getExportByName('AddFontResourceExW'),'int',['pointer','uint32','pointer'],'stdcall');
const removeFont = new NativeFunction(fontModule.getExportByName('RemoveFontResourceExW'),'int',['pointer','uint32','pointer'],'stdcall');
const fonts = new Map(), tasks = [];
let activeTask = null, timer = null;
function pump() {
  if (activeTask && control.add(8).readU32() === 0) {
    release(activeTask.memory,0,0x8000);
    activeTask.resolve(true);
    activeTask = null;
  }
  if (!activeTask && tasks.length) {
    activeTask = tasks.shift();
    control.add(12).writeU32(activeTask.length);
    control.add(8).writePointer(activeTask.memory);
  }
  if (!activeTask && !tasks.length && timer) { clearInterval(timer); timer=null; }
}
function scheduleRuby(code) {
  if (stopping) return Promise.reject(new Error('RGSS3 display connection has ended'));
  const bytes=unescape(encodeURIComponent(code));
  const memory=allocate(ptr(0),bytes.length+1,0x3000,0x04);
  if (memory.isNull()) throw new Error('Unable to queue RGSS3 display change');
  memory.writeUtf8String(code);
  return new Promise((resolve,reject)=>{
    tasks.push({memory,length:bytes.length,resolve,reject});
    if (!timer) timer=setInterval(pump,10);
    pump();
  });
}
function prepareFonts(message) {
  for (const unit of message.units || []) for (const font of unit.fallback_fonts || []) {
    if (fonts.has(font.path)) continue;
    const path=Memory.allocUtf16String(font.path);
    if (!addFont(path,0x10,ptr(0))) throw new Error('Unable to load the game display font');
    fonts.set(font.path,path);
  }
}
const output = kernel.getExportByName('OutputDebugStringA');
Interceptor.attach(output, {onEnter(args) {
  const value = args[0].readCString();
  if (value.indexOf('RENPYLENS_RGSS3:') === 0)
    send({type:'ruby_event', data:value.substring('RENPYLENS_RGSS3:'.length)});
  else if (value.indexOf('RENPYLENS_RGSS3_ERROR:') === 0)
    send({type:'bridge_error', message:value.substring('RENPYLENS_RGSS3_ERROR:'.length)});
}});
// Install at the launcher's export lookup, after the runtime has initialized
// its protection. The RGSS image itself is never patched.
const callbacks = [];
const lookup = Interceptor.attach(kernel.getExportByName('GetProcAddress'), {
  onEnter(args) {
    this.main = false;
    if (args[1].compare(ptr(65536)) < 0) return;
    if (args[1].readCString() !== 'RGSSGameMain') return;
    const module = Process.findModuleByAddress(args[0]);
    if (module && module.name.toLowerCase() === config.library.toLowerCase()) {
      this.main = true;
      this.module = module;
    }
  },
  onLeave(result) {
    if (!this.main || stopping || result.isNull()) return;
    loaded = true;
    try {
      if (Process.arch !== 'ia32') throw new Error('RGSS3 requires the 32-bit native runtime');
      const evaluate = new NativeFunction(this.module.getExportByName('RGSSEval'), 'int', ['pointer'], {abi:'mscdecl',traps:'all'});
      const callback = new NativeCallback(function() {
        if (!stopping) {
          const status = evaluate(source);
          if (status !== 0) send({type:'bridge_error', message:'RGSS3 observer evaluation failed: '+status});
        }
      }, 'void', [], 'mscdecl');
      callbacks.push(callback);
      // Preserve the launcher's calling convention and leave no JavaScript
      // callback on the stack while the game runs (including after detach).
      const stub = control.add(16 + callbacks.length * 64);
      const bytes = [0x9c,0x60,0xa1];
      function word(value) {for(let i=0;i<4;i++) bytes.push((value >>> (i*8)) & 255);}
      word(control.toUInt32());
      bytes.push(0x85,0xc0,0x74,0x07,0xb8);word(callback.toUInt32());
      bytes.push(0xff,0xd0,0x61,0x9d,0x68);word(result.toUInt32());bytes.push(0xc3);
      stub.writeByteArray(bytes);
      result.replace(stub);
      hooked = true;
    } catch (e) {error=String(e);send({type:'bridge_error',message:error});}
  }
});
rpc.exports = {
  status() {return {loaded,hooked,error};},
  setlimit(value) {control.add(4).writeU32(value);},
  presentation(message) {
    if (!hooked || stopping) throw new Error('RGSS3 display connection is not ready');
    prepareFonts(message);
    return scheduleRuby('RenpyLensPresentation.command('+rubyValue(message)+')');
  },
  async shutdown() {
    if (stopping) return true;
    if (hooked) await scheduleRuby('RenpyLensPresentation.close if defined?(RenpyLensPresentation)');
    stopping=true;
    control.writeU32(0);
    for (const path of fonts.values()) removeFont(path,0x10,ptr(0));
    fonts.clear();
    return true;
  }
};
