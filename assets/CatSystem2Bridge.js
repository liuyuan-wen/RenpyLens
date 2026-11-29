'use strict';

// CatScene readers supply the input block and record position. Rendering only
// commits the read that the interpreter actually displays (preview reads do
// not emit dialogue). All boundaries are identified by instruction patterns.
const image = Process.enumerateModules().find(m=>/\.exe$/i.test(m.path));
const scenes = new Map(), pending = new Map(), displaying = new Map();
let hooked=false, error='', visit=0;
const config=globalThis.RENPYLENS_CAT || {menus:{},flags:[]};
const fesStates=new Map();
const stacks=new Map();
let transition=null;
let flagManager=null, stringTable=null, activeControl=null;
let presenter=null;

function ascii(p){return String.fromCharCode(...bytes(p));}
function encodedName(name){return name?Array.from(name,c=>c.charCodeAt(0)):undefined;}
function stem(name){return name.replace(/\\/g,'/').split('/').pop().replace(/\.[^.]+$/,'').toLowerCase();}
function tree(root,fn) {
  const pending=[root];
  while(pending.length) {
    const n=pending.pop();
    if(n.isNull() || n.add(13).readU8())continue;
    fn(n);pending.push(n.readPointer(),n.add(8).readPointer());
  }
}
function namedObject(ctx,name) {
  const manager=ctx.add(4).readPointer();
  let object=null;
  tree(manager.readPointer().readPointer().add(4).readPointer(),node=>{
    if(ascii(node.add(16))===name)object=node.add(52).readPointer();
  });
  return object;
}
function variables(manager=flagManager) {
  const result={};
  if(!manager)return result;
  const array=manager.readPointer(), count=manager.add(4).readU32();
  for(const i of config.flags)if(i<count)result['v'+i]=array.add(i*4).readS32();
  return result;
}
function names() {
  const result={};
  if(stringTable)tree(stringTable.readPointer().readPointer().add(4).readPointer(),n=>{
    const s=n.add(20), p=s.add(20).readU32()>=16?s.readPointer():s;
    result[String(n.add(16).readU32())]=bytes(p);
  });
  return result;
}
function registerScene(ctx, name='') {
  const key=ctx.toString(), raw=ctx.add(12).readPointer(), length=raw.readU32()+16;
  const change=transition;
  transition=null;
  if(change && name && stem(name)===stem(change.target)) {
    const caller=stacks.get(change.scene_id) || {frames:[],known:false};
    const frames=caller.frames.slice();
    if(change.call)frames.push({scene_id:change.scene_id,file:change.file,record:change.record+1});
    stacks.set(key,{frames,known:caller.known});
  } else stacks.set(key,{frames:[],known:false});
  send({type:'scene_data',scene_id:key,file:encodedName(name),bytes:Array.from(new Uint8Array(raw.readByteArray(length)))});
  scenes.set(key,name);
}
function commandFunction(name, width) {
  const pattern=Array.from(name+'\0').map(c=>c.charCodeAt(0).toString(16).padStart(2,'0')).join(' ');
  const candidates=[];
  for(const hit of Memory.scanSync(image.base,image.size,pattern)) {
    const p=hit.address;
    if(p.sub(1).readU8()!==0)continue;
    if(new Uint8Array(p.add(name.length).readByteArray(width-name.length)).some(v=>v!==0))continue;
    const fn=p.add(width).readPointer(), range=Process.findRangeByAddress(fn);
    if(range && range.protection.includes('x'))candidates.push(fn);
  }
  if(candidates.length!==1)throw new Error('No unique CatSystem2 '+name+' command');
  return candidates[0];
}

function unique(pattern, label) {
  const hits=Memory.scanSync(image.base,image.size,pattern);
  if(hits.length!==1)throw new Error('No unique CatSystem2 '+label+' boundary ('+hits.length+')');
  return hits[0].address;
}
function bytes(p) {
  if(p.isNull())return [];
  const range=Process.findRangeByAddress(p);
  if(!range || !range.protection.includes('r'))return [];
  const n=Math.min(1024*1024,range.base.add(range.size).sub(p).toInt32());
  const data=new Uint8Array(p.readByteArray(n)), end=data.indexOf(0);
  return Array.from(data.subarray(0,end<0?n:end));
}
function position(ctx,block,line) {
  if(block<0)block=ctx.add(32).readS32();
  if(line<0)line=ctx.add(36).readS32();
  const count=ctx.add(4).readS32();
  if(block<0||block>=count)return null;
  const inputs=ctx.add(16).readPointer(), size=inputs.add(block*8).readU32();
  if(line<0||line>=size)return null;
  const record=inputs.add(block*8+4).readU32()+line;
  const offset=ctx.add(20).readPointer().add(record*4).readU32();
  const p=ctx.add(24).readPointer().add(offset);
  const key=ctx.toString();
  if(!scenes.has(key)) {
    registerScene(ctx);
  }
  const stack=stacks.get(key) || {frames:[],known:false};
  return {scene_id:key,file:encodedName(scenes.get(key)),block:String(block),count:line,record,
    stack:stack.frames,stack_known:stack.known,
    kind:p.add(1).readU8(),command:p.add(1).readU8()===48?ascii(p.add(2)):''};
}

function installLegacyMessageCapture(windows) {
  const allowed = new Set(windows), pages = new Map(), queries = new Map();
  const append = commandFunction('apend',16), clear = commandFunction('clear',16);
  const isdraw = commandFunction('isdraw',16), progress = isdraw.add(0x61);
  if(!Memory.scanSync(progress,6,'50 6a 00 8b cb e8').length)
    throw new Error('CatSystem2 message drawing state is unavailable');
  let visible = '';
  function reset(args) {
    if(ascii(args[1])!=='str clear')return;
    const ctx=args[0], owner=ctx.add(24).readPointer();
    const file=owner.isNull()?'':stem(ascii(owner.add(120)));
    if(!allowed.has(file))return;
    const key=String(ctx);
    const previous=pages.get(file);
    pages.set(file,{key,visit:++visit,text:[],sent:false,blocked:false});
    if(visible===previous?.key){visible='';send({type:'cat_fes_page',visit,clear:true});}
  }
  const pageFor=key=>[...pages.values()].find(page=>page.key===key);
  Interceptor.attach(clear,{onEnter:reset});
  Interceptor.attach(append,{onEnter(args){
    const page=pageFor(String(args[0]));
    if(!page || page.blocked || ascii(args[2])!=='str')return;
    const raw=bytes(args[1]);
    const prefix='str apend ';
    if(raw.length>4096 || page.text.length+raw.length>32768 ||
        String.fromCharCode(...raw.slice(0,prefix.length))!==prefix){page.blocked=true;return;}
    if(page.sent && visible===page.key){visible='';send({type:'cat_fes_page',visit:page.visit,clear:true});}
    page.sent=false;
    page.text.push(...raw.slice(prefix.length));
  }});
  Interceptor.attach(isdraw,{onEnter(args){
    this.previous=queries.get(this.threadId);
    const key=String(args[0]);
    if(pageFor(key) && ascii(args[2])==='str' && ascii(args[1])==='str isdraw')queries.set(this.threadId,key);
    else queries.delete(this.threadId);
  },onLeave(){
    if(this.previous)queries.set(this.threadId,this.previous);
    else queries.delete(this.threadId);
  }});
  Interceptor.attach(progress,function(){
    const key=queries.get(this.threadId);
    if(key!==String(this.context.ebx) || this.context.eax.toInt32()!==0)return;
    const page=pageFor(key);
    if(!page || page.sent || page.blocked || !page.text.length)return;
    page.sent=true;
    visible=key;
    send({type:'cat_fes_page',visit:page.visit,text:page.text});
  });
}

function install() {
  if(Process.arch!=='ia32')throw new Error('CatSystem2 requires the 32-bit runtime');
  if(config.legacy_message_windows?.length){
    installLegacyMessageCapture(config.legacy_message_windows);
    hooked=true;send({type:'hook_ready'});return;
  }
  const loader=unique('55 8d ac 24 d0 fb ff ff 81 ec 30 04 00 00 6a ff 68 ?? ?? ?? ?? 64 a1 00 00 00 00 50 83 ec 10 a1 ?? ?? ?? ?? 33 c5 89 85 2c 04 00 00','scene loader');
  const reader=unique('55 8b ec 6a ff 68 ?? ?? ?? ?? 64 a1 00 00 00 00 50 83 ec 50 a1 ?? ?? ?? ?? 33 c5 89 45 f0 53 56 57 50 8d 45 f4 64 a3 00 00 00 00 8b d9 83 7b 0c 00 8b 7d 08 8b 4d 0c 8b 45 14','record reader');
  const render=unique('38 08 0f 84 ?? ?? ?? ?? 66 66 0f 1f 84 00 ?? ?? ?? ?? 4f c7 85 ?? ?? ?? ?? ?? ?? ?? ?? 33 f6 c7 85 ?? ?? ?? ?? ?? ?? ?? ?? 85 ff','full string');
  if(config.message_presentation)presenter=catsystemMessagePresentation(image,bytes,namedObject);
  Interceptor.attach(loader,{
    onEnter(a){this.ctx=this.context.ecx;this.name=bytes(a[0]);},
    onLeave(r){if(r.toInt32()){
      registerScene(this.ctx,String.fromCharCode(...this.name));
      activeControl=null;fesStates.clear();
      presenter?.reset();
      pending.clear();displaying.clear();send({type:'position_reset'});
    }}
  });
  Interceptor.attach(reader,{
    onEnter(a){this.ctx=this.context.ecx;this.block=a[1].toInt32();this.line=a[2].toInt32();},
    onLeave(r){if(!r.toInt32())return;const p=position(this.ctx,this.block,this.line);
      if(p && p.kind===32)pending.set(this.threadId,p);
      if(p && /^fex\s+sel\s+/i.test(p.command))activeControl={...p,visit:++visit};
      // A call/next read is committed only if the engine subsequently loads
      // that destination. Preview reads alone never change the return stack.
      const jump=p && /(?:^|\)\s*)(call|next)\s+(\S+)\s*$/i.exec(p.command);
      if(jump) {
        const strings=names();
        const target=jump[2].replace(/\$str(\d+)/gi,(token,id)=>
          id in strings?String.fromCharCode(...strings[id]):token);
        transition={...p,target,call:jump[1].toLowerCase()==='call'};
      } else transition=null;
    }
  });
  // The enclosing display routine carries the already expanded speaker. Its
  // invocation is an event, so revisiting the same input block is still new.
  const outer=unique('55 8b ec 6a ff 68 ?? ?? ?? ?? 64 a1 00 00 00 00 50 81 ec 00 01 00 00 a1 ?? ?? ?? ?? 33 c5 89 45 f0 56 57 50 8d 45 f4 64 a3 00 00 00 00 8b f1 83','display routine');
  Interceptor.attach(outer,{
    onEnter(a){const p=pending.get(this.threadId);if(p)displaying.set(this.threadId,{...p,visit:++visit,speaker:bytes(a[2]),sent:false});},
    onLeave(){displaying.delete(this.threadId);}
  });
  Interceptor.attach(render,{onEnter(){
    const p=displaying.get(this.threadId);
    if(!p || p.sent)return;
    p.sent=true;
    send({...p,type:'dialogue',text:bytes(this.context.eax),variables:variables(),names:names()});
  }});
  const evaluate=unique('55 8b ec 81 ec 3c 08 00 00 a1 ?? ?? ?? ?? 33 c5 89 45 fc 8b 45 08 53 56 8b f1 50 8b 5e 0c','expression state');
  Interceptor.attach(evaluate,{onEnter(){flagManager=this.context.ecx;}});
  const expand=unique('55 8b ec 83 ec 14 8b 55 08 53 57 33 db 89 4d f0 33 ff 38 1a','string variables');
  Interceptor.attach(expand,{onEnter(){stringTable=this.context.ecx;}});
  const label=unique('55 8b ec b8 d4 10 00 00 e8 ?? ?? ?? ?? a1 ?? ?? ?? ?? 33 c5 89 45 fc 8b 45 08 8b 55 14 53 8b 5d 10','FES execution');
  Interceptor.attach(label,{
    onEnter(a) {
      this.ctx=this.context.ecx;this.label=ascii(a[0]);
      const owner=this.ctx.add(24).readPointer();
      if(owner.isNull())return;
      this.fes=stem(ascii(owner.add(120)));
      if(this.fes==='meswnd')presenter?.observe(this.ctx,this.label,this.threadId);
      if(!(this.fes in config.menus))return;
      if(this.label.endsWith('.PUSH_L')) {
        const mgr=this.ctx.add(36).readPointer();
        send({type:'fes_selected',fes:this.fes,button:this.label.slice(0,-7),object_index:mgr.add(20).readS32()});
      }
    },
    onLeave() {
      if(!(this.fes in config.menus) || !activeControl)return;
      const buttons=[],manager=this.ctx.add(4).readPointer(),mgr=this.ctx.add(36).readPointer();
      tree(manager.readPointer().readPointer().add(4).readPointer(),n=>{
        const object=n.add(52).readPointer();
        if(object.add(4).readU32()===6 && object.add(0x128).readS32())
          buttons.push({button:ascii(n.add(16)),object_index:n.add(48).readS32(),disabled:!object.add(20).readS32()});
      });
      const identity=JSON.stringify(buttons),key=this.ctx.toString();
      if(fesStates.get(key)===identity)return;
      fesStates.set(key,identity);
      const locals={},array=mgr.add(36).readPointer();
      for(const i of config.menus[this.fes])locals['l'+i]=array.add(i*4).readS32();
      send({...activeControl,type:'fes_state',fes:this.fes,buttons,control_visit:activeControl.visit,
        visit:++visit,variables:variables(mgr),names:names(),local_variables:locals});
    }
  });
  const exit=commandFunction('exit',32);
  Interceptor.attach(exit,{onEnter(a){const owner=a[0].add(24).readPointer();if(!owner.isNull() && stem(ascii(owner.add(120))) in config.menus){activeControl=null;fesStates.delete(a[0].toString());}}});
  hooked=true;send({type:'hook_ready'});
}
rpc.exports={
  status(){return {loaded:true,hooked,error,message_presentation:Boolean(presenter)};},
  presentation(message){return presenter?.send(message);},
  shutdown(){return presenter?.close();},
};
try{install();}catch(e){error=String(e);send({type:'bridge_error',message:error});}
