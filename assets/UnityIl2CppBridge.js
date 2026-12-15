"use strict";

// Text is read on Unity's canvas thread. Timers only dispatch copied strings;
// weak GC handles keep destroyed/replaced scene objects out of later pages.
class VisibleTextPage {
    constructor(emit, schedule, cancel) {
        this.emit = emit; this.schedule = schedule; this.cancel = cancel;
        this.entries = new Map(); this.timer = null; this.signature = ""; this.visit = 0;
    }
    update(key, text, button, position = {x:0,y:0}) {
        text = cleanText(text);
        const old = this.entries.get(key);
        if (!text && !old) return;
        if (old && old.text === text && old.button === button) {
            if (old.position.x !== position.x || old.position.y !== position.y) {
                old.position = position;
                // Hover/transition animation must not indefinitely postpone
                // an otherwise complete page's copied-text dispatch.
                if (this.timer === null) this.timer = this.schedule(() => this.flush(),350);
            }
            return;
        }
        if (text) this.entries.set(key, {text, button, position});
        else this.entries.delete(key);
        if (this.timer !== null) this.cancel(this.timer);
        this.timer = this.schedule(() => this.flush(), 350);
    }
    payload() {
        const text = [], choices = [];
        const buttonTexts = new Map();
        const ordered = [...this.entries.values()].sort((a,b) => b.position.y-a.position.y || a.position.x-b.position.x);
        for (const row of ordered) {
            if (row.button) {
                if (!buttonTexts.has(row.button)) buttonTexts.set(row.button, []);
                buttonTexts.get(row.button).push(row.text);
            } else text.push(row.text);
        }
        for (const values of buttonTexts.values()) choices.push([...new Set(values)].join("\n"));
        return {text: [...new Set(text)].join("\n"), speaker: "", choices, screen_text: true};
    }
    completeFrame() {
        const page = this.payload();
        // A real empty frame separates repeated pages. Partial UI changes,
        // such as blinking indicators, still use the settled payload dedup.
        if (!page.text && !page.choices.length) this.signature = "";
    }
    flush() {
        this.timer = null;
        const page = this.payload();
        const signature = JSON.stringify(page);
        if (signature === this.signature) return;
        this.signature = signature;
        this.emit({type: "dialogue", ...page, clear: !page.text && !page.choices.length, visit: "visible/" + ++this.visit});
    }
    close() {
        if (this.timer !== null) this.cancel(this.timer);
        this.timer = null; this.entries.clear(); this.signature = "";
    }
}

class UtageStoryPage {
    constructor(emit) {
        this.emit = emit;
        this.serial = 0;
        this.current = null;
    }
    observe(frame) {
        if (!frame) {
            if (this.current) this.emit({type:"dialogue", screen_text:false, clear:true});
            this.current = null;
            return null;
        }
        const {location, position, text, speaker, character_id, choices, epoch} = frame;
        const key = JSON.stringify([location, text, speaker, character_id, epoch]);
        const previous = this.current;
        const visit = previous?.key === key ? previous.visit : "utage/" + ++this.serial;
        const menu_id = choices.length ? location : "";
        const prefetch = choices.length || frame.selectionPending ? [] : frame.prefetch || [];
        const signature = JSON.stringify(choices), forecast = JSON.stringify(prefetch);
        if (previous?.visit !== visit || previous.signature !== signature) {
            this.emit({type:"dialogue", text, speaker, character_id, choices, visit, node_id:location,
                       location:position, menu_id, screen_text:false, prefetch});
        } else if (previous.forecast !== forecast) {
            this.emit({type:"lookahead",visit,node_id:location,prefetch});
        }
        return this.current = {key, visit, menu_id, signature, forecast};
    }
    reset() {
        this.current = null;
        this.emit({type:"position_reset", reason:"load"});
    }
}

function utageNodeId(position) {
    return "utage/" + JSON.stringify([position.scenario,position.page,position.command]);
}

function utagePageFields(read, original, sparseRow) {
    const command = read("Command"), actor = read("Arg1"), pattern = read("Arg2"), pageControl = read("PageCtrl");
    if (command === "" && actor !== null && pattern !== null && !/[<>{}[\]]/.test(actor + pattern))
        return {actor, pageControl:pageControl || ""};
    if ([command, actor, pattern, pageControl].some(value => value !== null)) return null;
    // Older localized grids can omit the command columns. The base text
    // command can safely be treated as narration only if its localized line
    // is the sole populated cell and the native page control is the default.
    const {control, cells} = sparseRow();
    const populated = cells.filter(Boolean);
    return control === 0 && populated.length === 1 && populated[0] === original ?
        {actor:"", pageControl:""} : null;
}

function utageLinearPrefetch(anchor, text, speaker, characterId, limit, next) {
    const wholePage = value => value?.pageEnding && value.textCount === 1 &&
        (value.pageControl === "" || value.pageControl === "InputBrPage");
    if (!wholePage(anchor) || anchor.text !== text || Boolean(anchor.actor) !== Boolean(speaker)) return [];
    const rows = [];
    for (let index=0;index<limit;index++) {
        const candidate = next();
        if (!wholePage(candidate) || candidate.actor !== anchor.actor) break;
        rows.push({source:candidate.text,display_text:candidate.text,who:speaker,
                   character_id:characterId,location:candidate.position,node_id:utageNodeId(candidate.position)});
    }
    return rows;
}

function startIl2CppBridge() {
    const page = new VisibleTextPage(send, setTimeout, clearTimeout);
    const story = new UtageStoryPage(send);
    const strings = new Map(), images = new Map(), methodCache = new Map(), hooks = new Map();
    const objects = new Map(), textClasses = [];
    const zero = ptr(0);
    let api = null, loaded = false, hooked = false, error = "", inspecting = false;
    let nextSnapshot = 0, nextSweep = 0, nextDirtySweep = 0, sweepDirty = true, stopped = false, canvases = 0;
    let raycastState = null;
    let presentation = null, presentationProbed = false, presentationReady = false;
    let visiblePresentationObjects = [];
    let storyWidgets = new Map(), overlayRequired = false, rejectedStoryScope = "";
    const utageObjects = new Map();
    let utageEngine = zero, utageChoice = zero, utageWindow = zero, utageEpoch = 0;
    let utageReset = false;
    let prefetchLimit = Math.max(0,Number(globalThis.RENPYLENS_UNITY_PREFETCH_LIMIT) || 0);
    let previousForecast = null;
    function utf8(value) {
        if (!strings.has(value)) strings.set(value, Memory.allocUtf8String(value));
        return strings.get(value);
    }
    function report(e) {
        const message = String(e);
        if (message !== error) { error = message; send({type:"bridge_error", message:"Unity IL2CPP: " + message}); }
    }
    function connect(module) {
        const bind = (name, result, args) => new NativeFunction(module.getExportByName("il2cpp_" + name), result, args, {exceptions:"propagate"});
        const optional = (name, result, args) => module.findExportByName("il2cpp_" + name) ? bind(name, result, args) : null;
        api = {
            domain:bind("domain_get","pointer",[]), attach:bind("thread_attach","pointer",["pointer"]),
            detach:bind("thread_detach","void",["pointer"]),
            assemblies:bind("domain_get_assemblies","pointer",["pointer","pointer"]),
            image:bind("assembly_get_image","pointer",["pointer"]),
            imageName:bind("image_get_name","pointer",["pointer"]),
            imageClassCount:bind("image_get_class_count",Process.pointerSize === 8 ? "uint64" : "uint",["pointer"]),
            imageClass:bind("image_get_class","pointer",["pointer","uint"]),
            klass:bind("class_from_name","pointer",["pointer","pointer","pointer"]),
            objectClass:bind("object_get_class","pointer",["pointer"]),
            assignable:bind("class_is_assignable_from","bool",["pointer","pointer"]),
            method:bind("class_get_method_from_name","pointer",["pointer","pointer","int"]),
            invoke:bind("runtime_invoke","pointer",["pointer","pointer","pointer","pointer"]),
            param:bind("method_get_param","pointer",["pointer","uint"]),
            returnType:bind("method_get_return_type","pointer",["pointer"]),
            typeKind:bind("type_get_type","int",["pointer"]),
            classFromType:bind("class_from_type","pointer",["pointer"]),
            allocate:bind("object_new","pointer",["pointer"]),
            unbox:bind("object_unbox","pointer",["pointer"]),
            classType:bind("class_get_type","pointer",["pointer"]), typeObject:bind("type_get_object","pointer",["pointer"]),
            chars:bind("string_chars","pointer",["pointer"]), length:bind("string_length","int",["pointer"]),
            arrayLength:bind("array_length","uint",["pointer"]), arrayHeader:bind("array_object_header_size","uint",[]),
            newArray:optional("array_new","pointer",["pointer",Process.pointerSize === 8 ? "uint64" : "uint"]),
            writeReference:optional("gc_wbarrier_set_field","void",["pointer","pointer","pointer"]),
            weak:bind("gchandle_new_weakref","uint",["pointer","int"]),
            retain:bind("gchandle_new","uint",["pointer","int"]),
            target:bind("gchandle_get_target","pointer",["uint"]), free:bind("gchandle_free","void",["uint"]),
            newString:optional("string_new_utf16","pointer",["pointer","int"]),
            className:optional("class_get_name","pointer",["pointer"]),
            methods:optional("class_get_methods","pointer",["pointer","pointer"]),
            methodName:optional("method_get_name","pointer",["pointer"]),
            paramCount:optional("method_get_param_count","uint",["pointer"]),
            resolveInternalCall:optional("resolve_icall","pointer",["pointer"]),
            field:optional("class_get_field_from_name","pointer",["pointer","pointer"]),
            fieldType:optional("field_get_type","pointer",["pointer"]),
            fieldObject:optional("field_get_value_object","pointer",["pointer","pointer"]),
        };
    }
    function klass(image, namespace, name) {
        const found = images.get(image + ".dll") || images.get(image);
        return found ? api.klass(found, utf8(namespace), utf8(name)) : zero;
    }
    function method(type, name, count) {
        if (type.isNull()) return zero;
        const key = type + ":" + name + ":" + count;
        if (!methodCache.has(key)) methodCache.set(key, api.method(type, utf8(name), count));
        return methodCache.get(key);
    }
    function invoke(target, object, args = [], strict = false) {
        if (target.isNull()) {
            if (strict) throw new Error("Unity text method is unavailable");
            return zero;
        }
        const exception = Memory.alloc(Process.pointerSize); exception.writePointer(zero);
        let params = zero;
        if (args.length) {
            params = Memory.alloc(Process.pointerSize * args.length);
            args.forEach((value,index) => params.add(index * Process.pointerSize).writePointer(value));
        }
        const result = api.invoke(target, object, params, exception);
        if (!exception.readPointer().isNull()) {
            if (strict) throw new Error("Unity rejected the text update");
            return zero;
        }
        return result;
    }
    function call(object, name, args = []) {
        if (object.isNull()) return zero;
        return invoke(method(api.objectClass(object),name,args.length),object,args);
    }
    function boolean(object, name) {
        const value = call(object,name);
        return !value.isNull() && api.unbox(value).readU8() !== 0;
    }
    function text(object) {
        const type = api.objectClass(object);
        let getter = method(type,"get_text",0);
        if (getter.isNull()) getter = method(type,"get_Text",0);
        return managedString(invoke(getter,object));
    }
    function managedString(value) {
        if (value.isNull()) return "";
        const length = api.length(value);
        return length >= 0 && length <= 131072 ? api.chars(value).readUtf16String(length) : "";
    }
    function typeObject(type) {
        return api.typeObject(api.classType(type));
    }
    function findStringMethod(type, name, count) {
        if (type.isNull()) return zero;
        const iterator = Memory.alloc(Process.pointerSize);
        iterator.writePointer(zero);
        for (let target = api.methods(type,iterator); !target.isNull(); target = api.methods(type,iterator)) {
            if (api.methodName(target).readUtf8String() === name && api.paramCount(target) === count &&
                    api.typeKind(api.param(target,0)) === 0x0e) return target;
        }
        return zero;
    }
    function initializePathFont(type, font, path) {
        const value = api.newString(Memory.allocUtf16String(path),path.length);
        const managed = method(type,"Internal_CreateFontFromPath",2);
        if (!managed.isNull()) {
            invoke(managed,zero,[font,value],true);
            return;
        }
        // Stripping can remove the public Font loader while UnityPlayer still
        // registers its native binding. Use only this exact native signature.
        const address = api.resolveInternalCall?.(utf8("UnityEngine.Font::Internal_CreateFontFromPath(UnityEngine.Font,System.String)"));
        if (!address || address.isNull()) throw new Error("Unity's font path loader is unavailable");
        const loadFont = new NativeFunction(address,"void",["pointer","pointer"],{exceptions:"propagate"});
        loadFont(font,value);
    }
    function createDynamicFont(type, family) {
        if (type.isNull()) return zero;
        const name = api.newString(Memory.allocUtf16String(family),family.length);
        const size = Memory.alloc(4); size.writeS32(24);
        const managed = findStringMethod(type,"CreateDynamicFontFromOSFont",2);
        if (!managed.isNull()) return invoke(managed,zero,[name,size],true);
        const stringType = klass("mscorlib","System","String");
        if (!api.newArray || !api.writeReference || stringType.isNull()) return zero;
        const internal = method(type,"Internal_CreateDynamicFont",3);
        const address = internal.isNull() ? api.resolveInternalCall?.(
            utf8("UnityEngine.Font::Internal_CreateDynamicFont(UnityEngine.Font,System.String[],System.Int32)")) : null;
        if (internal.isNull() && (!address || address.isNull())) return zero;
        const names = api.newArray(stringType,1);
        if (names.isNull()) return zero;
        const handles = [api.retain(names,0)];
        try {
            const font = api.allocate(type);
            if (font.isNull()) return zero;
            handles.push(api.retain(font,0));
            const familyName = api.newString(Memory.allocUtf16String(family),family.length);
            api.writeReference(names,names.add(api.arrayHeader()),familyName);
            if (!internal.isNull()) invoke(internal,zero,[font,names,size],true);
            else new NativeFunction(address,"void",["pointer","pointer","int"],{exceptions:"propagate"})(font,names,24);
            return font;
        } finally { for (const handle of handles) api.free(handle); }
    }
    function scalar(value) {
        return value.isNull() ? 0 : api.unbox(value).readFloat();
    }
    function integer(value) {
        return value.isNull() ? 0 : api.unbox(value).readS32();
    }
    function releaseRaycastState() {
        if (raycastState) for (const handle of raycastState.handles) api.free(handle);
        raycastState = null;
    }
    function raycasts() {
        const type = klass("UnityEngine.UI","UnityEngine.EventSystems","EventSystem");
        if (type.isNull()) return null;
        const current = invoke(method(type,"get_current",0),zero);
        if (current.isNull()) { releaseRaycastState();return null; }
        if (raycastState && raycastState.current.equals(current)) return raycastState;
        releaseRaycastState();
        const raycast = method(type,"RaycastAll",2);
        const eventType = klass("UnityEngine.UI","UnityEngine.EventSystems","PointerEventData");
        if (raycast.isNull() || eventType.isNull()) return null;
        const listType = api.classFromType(api.param(raycast,1));
        const data = api.allocate(eventType), list = api.allocate(listType);
        const handles = [api.retain(current,0),api.retain(data,0),api.retain(list,0)];
        invoke(method(eventType,".ctor",1),data,[current]);
        invoke(method(listType,".ctor",0),list);
        raycastState = {current,raycast,data,list,handles};
        return raycastState;
    }
    function aboveOccluders(object,canvas,renderer) {
        const state = raycasts();
        if (!state) return true;
        const transform = call(object,"get_transform"), bounds = call(transform,"get_rect");
        if (bounds.isNull()) return false;
        const rect = api.unbox(bounds), center = Memory.alloc(12);
        center.writeFloat(rect.readFloat()+rect.add(8).readFloat()/2);
        center.add(4).writeFloat(rect.add(4).readFloat()+rect.add(12).readFloat()/2);
        center.add(8).writeFloat(0);
        const world = call(transform,"TransformPoint",[center]);
        const utility = klass("UnityEngine.UIModule","UnityEngine","RectTransformUtility");
        if (world.isNull() || utility.isNull()) return false;
        const point = invoke(method(utility,"WorldToScreenPoint",2),zero,[call(canvas,"get_worldCamera"),api.unbox(world)]);
        if (point.isNull()) return false;
        call(state.data,"set_position",[api.unbox(point)]);
        invoke(state.raycast,state.current,[state.data,state.list]);
        if (integer(call(state.list,"get_Count")) === 0) return true;
        const index = Memory.alloc(4);index.writeS32(0);
        const result = call(state.list,"get_Item",[index]);
        if (result.isNull()) return false;
        // RaycastResult's first field is its GameObject in Unity's public
        // UI structure. It is read synchronously while the boxed result lives.
        const hit = api.unbox(result).readPointer();
        if (hit.isNull()) return true;
        const graphic = klass("UnityEngine.UI","UnityEngine.UI","Graphic");
        const hitGraphic = call(hit,"GetComponent",[api.typeObject(api.classType(graphic))]);
        if (hitGraphic.isNull()) return true;
        const hitCanvas = call(hitGraphic,"get_canvas");
        if (hitCanvas.isNull()) return true;
        const root = call(canvas,"get_rootCanvas"), hitRoot = call(hitCanvas,"get_rootCanvas");
        if (root.equals(hitRoot))
            return integer(call(renderer,"get_absoluteDepth")) >= integer(call(hitGraphic,"get_depth"));
        const layers = klass("UnityEngine.CoreModule","UnityEngine","SortingLayer");
        const order = value => {
            const layerId = call(value,"get_sortingLayerID");
            const layerOrder = layerId.isNull() || layers.isNull() ? 0 : integer(invoke(method(layers,"GetLayerValueFromID",1),zero,[api.unbox(layerId)]));
            return [layerOrder,integer(call(value,"get_sortingOrder")),integer(call(value,"get_renderOrder"))];
        };
        const ownOrder = order(root), hitOrder = order(hitRoot);
        for (let i=0;i<ownOrder.length;i++) if (ownOrder[i] !== hitOrder[i]) return ownOrder[i] > hitOrder[i];
        return false;
    }
    function visible(object) {
        if (!boolean(object,"get_isActiveAndEnabled")) return false;
        const canvas = call(object,"get_canvas");
        if (canvas.isNull() || !boolean(canvas,"get_isActiveAndEnabled")) return false;
        const renderer = call(object,"get_canvasRenderer");
        if (renderer.isNull() || boolean(renderer,"get_cull")) return false;
        if (scalar(call(renderer,"GetInheritedAlpha")) < 0.01) return false;
        const color = call(object,"get_color");
        return !color.isNull() && api.unbox(color).add(12).readFloat() >= 0.01 && aboveOccluders(object,canvas,renderer);
    }
    function position(object) {
        const transform = call(object,"get_transform");
        const value = transform.isNull() ? zero : call(transform,"get_position");
        if (value.isNull()) return {x:0,y:0};
        const coords = api.unbox(value);
        return {x:coords.readFloat(),y:coords.add(4).readFloat()};
    }
    function remember(object, registry = objects) {
        if (object.isNull()) return;
        const key = String(object), previous = registry.get(key);
        if (previous !== undefined) {
            if (api.target(previous).equals(object)) return;
            api.free(previous);
        }
        registry.set(key, api.weak(object,0));
        sweepDirty = true;
    }
    function rememberText(object) {
        if (object.isNull()) return;
        const previous = objects.get(String(object));
        if (previous !== undefined && api.target(previous).equals(object)) return;
        const actual = api.objectClass(object);
        if (textClasses.some(type => api.assignable(type,actual))) remember(object);
    }
    function activate(args) {
        if (inspecting || args[0].isNull()) return;
        const object = args[0], actual = api.objectClass(object);
        if ([utageEngine,utageChoice].some(type => !type.isNull() && api.assignable(type,actual)))
            remember(object,utageObjects);
        else rememberText(object);
        sweepDirty = true;
    }
    function forget(args) {
        const object = args[0], key = String(object);
        for (const registry of [objects,utageObjects]) {
            const handle = registry.get(key);
            if (handle === undefined || !api.target(handle).equals(object)) continue;
            api.free(handle);
            registry.delete(key);
            if (registry === objects) page.update(key,"","");
            sweepDirty = true;
        }
    }
    function hook(type, name, count, callback) {
        if (type.isNull()) return false;
        const info = method(type,name,count);
        if (info.isNull()) return false;
        // MethodInfo begins with the AOT entry point in the supported IL2CPP ABI.
        const address = info.readPointer(), range = Process.findRangeByAddress(address);
        if (!range || !range.protection.includes("x")) return false;
        const key = String(address);
        if (!hooks.has(key)) hooks.set(key, Interceptor.attach(address,{onEnter:callback}));
        return true;
    }
    function objectsOf(type) {
        const resources = klass("UnityEngine.CoreModule","UnityEngine","Resources");
        const find = resources.isNull() ? zero : method(resources,"FindObjectsOfTypeAll",1);
        if (find.isNull() || type.isNull()) return [];
        const array = invoke(find,zero,[typeObject(type)]);
        if (array.isNull()) return [];
        const count = api.arrayLength(array), header = api.arrayHeader();
        if (count > 100000) throw new Error("Unexpected Unity object array length");
        return Array.from({length:count}, (_, i) => array.add(header+i*Process.pointerSize).readPointer());
    }
    function snapshot() {
        for (const type of textClasses) for (const object of objectsOf(type)) remember(object);
        for (const type of [utageEngine, utageChoice])
            for (const object of objectsOf(type)) remember(object,utageObjects);
        nextSnapshot = Date.now() + 2000;
    }
    function componentField(object, owner, name) {
        if (!api.field || !api.fieldType || !api.fieldObject) return zero;
        const field = api.field(owner,utf8(name));
        if (field.isNull() || api.typeKind(api.fieldType(field)) !== 0x12) return zero;
        return api.fieldObject(field,object);
    }
    function storyRenderer(object, property, owner, field) {
        let child = call(object,property);
        if (child.isNull()) child = componentField(object,owner,field);
        const tmp = call(child,"get_TextMeshPro");
        return tmp.isNull() ? child : tmp;
    }
    function utageRoute(engine, advPage, command, position, text, speaker, characterId) {
        if (!prefetchLimit || !position.scenario || position.page < 0 || position.command < 0) return [];
        const commandType = klass("Utage","Utage","AdvCommandText");
        const thread = call(call(engine,"get_ScenarioPlayer"),"get_MainThread");
        let label = call(thread,"get_CurrentLabelData"), scenario = position.scenario;
        let activePage = call(advPage,"get_CurrentData"), pageIndex = position.page;
        if (commandType.isNull() || label.isNull() || activePage.isNull() || command.isNull() ||
                !call(thread,"get_CurrentCommand").equals(command) ||
                managedString(call(label,"get_ScenarioLabel")) !== position.scenario) return null;
        const listSize = list => utageIndex(call(list,"get_Count"));
        const index = Memory.alloc(4);
        const item = (list, at) => {index.writeS32(at);return call(list,"get_Item",[index]);};
        let pages = call(label,"get_PageDataList"), pageCount = listSize(pages);
        if (pageIndex >= pageCount || !item(pages,pageIndex).equals(activePage)) return [];

        const parameter = name => api.newString(Memory.allocUtf16String(name),name.length);
        function plain(command, pageData) {
            if (command.isNull() || !api.objectClass(command).equals(commandType) ||
                    !call(command,"get_PageData").equals(pageData)) return null;
            const row = call(command,"get_RowData");
            const grid = call(row,"get_Grid");
            const cells = call(row,"get_Strings");
            if (grid.isNull() || cells.isNull()) return null;
            const gridType = api.objectClass(grid);
            const inherited = method(gridType,"GetColumnIndex",1);
            const column = !inherited.isNull() && api.typeKind(api.param(inherited,0)) === 0x0e
                ? inherited : findStringMethod(gridType,"GetColumnIndex",1);
            const length = api.arrayLength(cells), header = api.arrayHeader();
            if (!length || length > 128) return null;
            const value = at => managedString(cells.add(header+at*Process.pointerSize).readPointer()).trim();
            function cell(name) {
                const at = utageIndex(invoke(column,grid,[parameter(name)]));
                return at < 0 || at >= length ? null : value(at);
            }
            const original = managedString(call(command,"ParseCellLocalizedText")).replace(/\r\n?/g,"\n").trim();
            if (!original || /[<>{}[\]]/.test(original)) return null;
            const fields = utagePageFields(cell, original, () => ({
                control:utageIndex(call(command,"get_PageCtrlType")),
                cells:Array.from({length}, (_, at) => value(at).replace(/\r\n?/g,"\n")),
            }));
            if (!fields) return null;
            const number = utageIndex(call(command,"get_IndexPageData"));
            const textCommands = call(pageData,"get_TextDataList");
            const textCount = listSize(textCommands);
            if (number !== 0 || textCount !== 1 || !item(textCommands,0).equals(command)) return null;
            return {...fields,text:original,pageEnding:boolean(command,"get_IsPageEnd"),textCount,
                    position:{scenario,page:pageIndex,command:number}};
        }
        function hasNoJumps(pageData) {
            for (const getter of ["get_JumpLabelList","get_AutoJumpLabelList"]) {
                let list;
                try {
                    list = invoke(method(api.objectClass(pageData),getter,0),pageData,[],true);
                } catch (_) { return false; }
                // Utage can leave unused jump lists unallocated.
                if (!list.isNull() && listSize(list) !== 0) return false;
            }
            return true;
        }

        const current = call(activePage,"get_CommandList"), size = listSize(current);
        if (size <= 0 || !item(current,size-1).equals(command)) return [];
        const presentationOnly = ["AdvCommandSe","AdvCommandEndPage"].map(name => klass("Utage","Utage",name));
        const visitedLabels = new Set([String(label)]);
        return utageLinearPrefetch(plain(command,activePage),text,speaker,characterId,prefetchLimit,() => {
            for (let skipped=0;skipped<=16;skipped++) {
                if (!hasNoJumps(activePage)) return null;
                if (++pageIndex >= pageCount) {
                    // Use the engine's sequential successor, never a guessed label or jump target.
                    label = call(label,"get_Next");
                    if (label.isNull() || visitedLabels.has(String(label))) return null;
                    visitedLabels.add(String(label));
                    scenario = managedString(call(label,"get_ScenarioLabel"));
                    pages = call(label,"get_PageDataList");
                    pageCount = listSize(pages);
                    pageIndex = 0;
                    if (!scenario || pageCount <= 0) return null;
                }
                activePage = item(pages,pageIndex);
                if (utageIndex(call(activePage,"get_PageNo")) !== pageIndex ||
                        !call(activePage,"get_ScenarioLabelData").equals(label)) return null;
                const rows = call(activePage,"get_CommandList"), rowCount = listSize(rows);
                const textCount = listSize(call(activePage,"get_TextDataList"));
                if (rowCount === 1 && textCount === 1) return plain(item(rows,0),activePage);
                if (textCount !== 0 || rowCount <= 0 || rowCount > 16) return null;
                for (let at=0;at<rowCount;at++) {
                    const row = item(rows,at);
                    if (row.isNull() || !presentationOnly.some(type => type.equals(api.objectClass(row)))) return null;
                }
            }
            return null;
        });
    }
    function utageIndex(value) {
        return value.isNull() ? -1 : integer(value);
    }
    function readUtage() {
        if (utageEngine.isNull()) return {frame:null,writableWindow:false};
        if (utageReset) { story.reset(); previousForecast = null; utageReset = false; }
        const live = [];
        for (const [key,handle] of utageObjects) {
            const object = api.target(handle);
            if (object.isNull()) { api.free(handle); utageObjects.delete(key); }
            else if (boolean(object,"get_isActiveAndEnabled")) live.push(object);
        }
        const frames = [];
        let writableWindow = false;
        for (const engine of live) {
            if (!api.assignable(utageEngine,api.objectClass(engine)) || boolean(engine,"get_IsLoading")) continue;
            const manager = call(engine,"get_MessageWindowManager");
            const message = call(manager,"get_CurrentWindow");
            const window = call(message,"get_MessageWindow");
            const advPage = call(engine,"get_Page");
            if (window.isNull() || !api.assignable(utageWindow,api.objectClass(window))) continue;
            const body = storyRenderer(window,"get_TextPro",utageWindow,"textPro");
            const bodyWidget = body.isNull() ? call(window,"get_Text") : body;
            if (writableText(bodyWidget) && !call(bodyWidget,"get_gameObject").isNull()) writableWindow = true;
            let nameWidget = storyRenderer(window,"get_NameTextPro",utageWindow,"nameTextPro");
            if (nameWidget.isNull()) nameWidget = componentField(window,utageWindow,"nameText");
            const windowVisible = !bodyWidget.isNull() ? visible(bodyWidget) :
                boolean(window,"get_isActiveAndEnabled") && boolean(window,"get_IsCurrent") && boolean(advPage,"get_IsShowingText");
            const data = call(message,"get_Text");
            const bodyText = windowVisible ? cleanText(managedString(call(data,"get_NoneMetaString"))) : "";
            const speaker = bodyText ? cleanText(managedString(call(message,"get_NameText"))) : "";
            const label = speaker ? managedString(call(message,"get_CharacterLabel")) : "";
            const command = call(advPage,"get_CurrentTextDataInPage");
            const position = {scenario:managedString(call(advPage,"get_ScenarioLabel")),
                page:utageIndex(call(advPage,"get_PageNo")),command:utageIndex(call(command,"get_IndexPageData"))};
            const location = utageNodeId(position);
            const choices = [], choiceWidgets = [];
            const selectionManager = call(engine,"get_SelectionManager");
            const selections = call(selectionManager,"get_Selections");
            const count = integer(call(selections,"get_Count"));
            const selectionPending = count > 0 && !boolean(selectionManager,"get_IsSelected");
            if (selectionPending && count <= 256) {
                const byData = new Map();
                for (const object of live) {
                    if (!api.assignable(utageChoice,api.objectClass(object))) continue;
                    const widget = storyRenderer(object,"get_TextMeshPro",utageChoice,"textMeshPro");
                    const renderer = widget.isNull() ? componentField(object,utageChoice,"text") : widget;
                    if (!renderer.isNull() && visible(renderer)) byData.set(String(call(object,"get_Data")),renderer);
                }
                for (let index=0;index<count;index++) {
                    const value = Memory.alloc(4); value.writeS32(index);
                    const selection = call(selections,"get_Item",[value]);
                    const widget = byData.get(String(selection));
                    const caption = cleanText(managedString(call(selection,"get_Text")));
                    if (widget && caption) { choices.push(caption); choiceWidgets.push(widget); }
                }
            }
            if (bodyText || choices.length) {
                const character_id = speaker ? "utage:"+(label || speaker) : "";
                const revealed = integer(call(advPage,"get_CurrentTextLength")) >= integer(call(advPage,"get_CurrentTextLengthMax"));
                let prefetch = [];
                if (revealed && bodyText && !selectionPending && prefetchLimit) {
                    const forecastKey = JSON.stringify([String(engine),location,bodyText,speaker,character_id,utageEpoch,prefetchLimit]);
                    const planned = previousForecast?.key === forecastKey ? previousForecast.rows
                        : utageRoute(engine,advPage,command,position,bodyText,speaker,character_id);
                    if (planned !== null) previousForecast = {key:forecastKey,rows:planned};
                    prefetch = planned || [];
                } else previousForecast = null;
                frames.push({location,position,text:bodyText,speaker,character_id,prefetch,
                    choices,selectionPending,choiceWidgets,bodyWidget,nameWidget,epoch:utageEpoch,revealed});
            }
        }
        return {frame:frames.length === 1 ? frames[0] : null,writableWindow};
    }
    function setupPresentation() {
        if (!api.newString || !api.className || !api.methods || !api.methodName || !api.paramCount) return [];
        const types = [
            klass("UnityEngine.UI","UnityEngine.UI","Text"),
            klass("Unity.TextMeshPro","TMPro","TMP_Text")
        ].filter(type => {
            if (type.isNull() || !textClasses.some(candidate => api.assignable(candidate,type))) return false;
            const setter = method(type,"set_text",1);
            return !setter.isNull() && api.typeKind(api.param(setter,0)) === 0x0e;
        });
        if (!types.length) return types;
        const unityObject = klass("UnityEngine.CoreModule","UnityEngine","Object");
        const alive = unityObject.isNull() ? zero : method(unityObject,"op_Implicit",1);
        const isLive = object => {
            if (object.isNull()) return false;
            if (alive.isNull()) return true;
            const valid = invoke(alive,zero,[object]);
            return !valid.isNull() && api.unbox(valid).readU8() !== 0;
        };
        const fontNamesBinding = api.resolveInternalCall?.(utf8("UnityEngine.Font::get_fontNames()"));
        const nativeFontNames = fontNamesBinding && !fontNamesBinding.isNull()
            ? new NativeFunction(fontNamesBinding,"pointer",["pointer"],{exceptions:"propagate"}) : null;
        presentation = createUnityPresentation({
            api: {...api, release:api.free}, nullPtr:zero, method, call:invoke,
            arrayObjects: array => Array.from({length:Number(api.arrayLength(array))},
                (_,i) => array.add(api.arrayHeader()+i*Process.pointerSize).readPointer()),
            invoke: (object,name) => object.isNull() ? zero : call(object,name),
            invokeValue: (object,name) => invoke(method(api.objectClass(object),name,0),api.unbox(object)),
            firstArrayString: array => array.isNull() || !api.arrayLength(array) ? ""
                : managedString(array.add(api.arrayHeader()).readPointer()),
            readFontNames: font => {
                const names = call(font,"get_fontNames");
                return names.isNull() && nativeFontNames ? nativeFontNames(font) : names;
            },
            string:managedString, getClass:klass, typeObject, allocate:api.allocate,
            newString: value => api.newString(Memory.allocUtf16String(value),value.length),
            findStringMethod, visibleTextObjects: () => overlayRequired
                ? visiblePresentationObjects.filter(object => !storyWidgets.has(String(object)))
                : visiblePresentationObjects,
            role: () => "interface", isLive, initializePathFont, createDynamicFont,
            describe: object => storyWidgets.get(String(object)),
            snapshotMetadata: () => utageEngine.isNull() ? {} : {visit:story.current?.visit || "", overlay_required:overlayRequired},
            onUnavailable: scope => { rejectedStoryScope = scope; overlayRequired = true; },
            canApply: object => !(overlayRequired && storyWidgets.has(String(object)))
                && visiblePresentationObjects.some(candidate => candidate.equals(object))
        });
        return types;
    }
    let presentationTypes = [];
    function writableText(object) {
        return !object.isNull() && presentationTypes.some(type => api.assignable(type,api.objectClass(object)));
    }
    function sweep() {
        const now = Date.now();
        if (stopped || inspecting || (now < nextSweep && !presentation?.pending &&
            (!sweepDirty || now < nextDirtySweep))) return;
        inspecting = true; nextSweep = now + 250; nextDirtySweep = now + 32; canvases++;
        try {
            if (!presentationProbed) {
                presentationProbed = true;
                presentationTypes = setupPresentation();
            }
            if (now >= nextSnapshot) snapshot();
            sweepDirty = false;
            visiblePresentationObjects = [];
            storyWidgets = new Map();
            overlayRequired = false;
            const utage = readUtage();
            const frame = utage.frame;
            if (frame) {
                page.close();
                const {visit,menu_id,signature} = story.observe(frame);
                const scope = visit+signature;
                overlayRequired = scope === rejectedStoryScope;
                const slot = (object, source, role, metadata = {}) => {
                    if (!source) return;
                    if (object.isNull()) {
                        overlayRequired = true;
                        return;
                    }
                    if (!writableText(object)) overlayRequired = true;
                    remember(object);
                    storyWidgets.set(String(object),{scope,source,role,...metadata});
                };
                const tmp = !frame.bodyWidget.isNull() &&
                    !method(api.objectClass(frame.bodyWidget),"set_maxVisibleCharacters",1).isNull();
                slot(frame.bodyWidget,frame.text,"dialogue",{binding:{node_id:frame.location},waiting:!frame.revealed,
                     revealProperty:tmp ? "maxVisibleCharacters" : "LengthOfView"});
                if (!frame.nameWidget.isNull() && visible(frame.nameWidget))
                    slot(frame.nameWidget,frame.speaker,"speaker",{character_id:frame.character_id});
                frame.choiceWidgets.forEach((object,index) => slot(object,frame.choices[index],"choice",
                    {binding:{menu_id,choice_index:index}}));
            } else story.observe(null);
            const buttonClass = klass("UnityEngine.UI","UnityEngine.UI","Button");
            const buttonType = buttonClass.isNull() ? zero : api.typeObject(api.classType(buttonClass));
            for (const [key,handle] of objects) {
                const object = api.target(handle);
                if (object.isNull()) { api.free(handle);objects.delete(key);page.update(key,"","");continue; }
                if (!visible(object)) { page.update(key,"","");continue; }
                const current = text(object);
                const descriptor = storyWidgets.get(key);
                if (presentation && !descriptor?.waiting && cleanText(current) && writableText(object))
                    visiblePresentationObjects.push(object);
                if (frame) continue;
                let button = "";
                if (!buttonType.isNull()) {
                    const parent = call(object,"GetComponentInParent",[buttonType]);
                    if (!parent.isNull() && boolean(parent,"get_isActiveAndEnabled") && boolean(parent,"IsInteractable"))
                        button = String(parent);
                }
                page.update(key,presentation ? presentation.originalText(object,current) : current,button,position(object));
            }
            page.completeFrame();
            if (presentation) {
                // Utage can show a sprite-only title or an unrevealed line even
                // though its live message window already owns a writable control.
                if (!presentationReady && (visiblePresentationObjects.length || utage.writableWindow)) {
                    presentationReady = true;
                    send({type:"presentation_ready", ...(utageEngine.isNull() ? {} : {overlay_required:true})});
                }
                presentation.process();
                if (presentation.embedded) {
                    presentation.snapshot();
                    presentation.refit();
                }
            }
        } catch(e) { report(e); }
        finally { visiblePresentationObjects = []; inspecting = false; }
    }
    function discover() {
        if (stopped || hooked) return;
        let thread = zero;
        try {
            if (!api) {
                const module = Process.findModuleByName("GameAssembly.dll");
                if (!module) return;
                connect(module);
                // Unity may still be inside il2cpp_init when its DLL appears.
                return;
            }
            const domain = api.domain();
            if (domain.isNull()) return;
            thread = api.attach(domain);
            const length = Memory.alloc(Process.pointerSize);length.writePointer(zero);
            const list = api.assemblies(domain,length);
            const count = Process.pointerSize === 8 ? Number(length.readU64()) : length.readU32();
            for (let i=0;i<count;i++) {
                const image = api.image(list.add(i*Process.pointerSize).readPointer());
                images.set(api.imageName(image).readUtf8String(),image);
            }
            const graphic = klass("UnityEngine.UI","UnityEngine.UI","Graphic"), candidates = [];
            if (graphic.isNull()) return;
            utageEngine = klass("Utage","Utage","AdvEngine");
            utageWindow = klass("Utage","Utage","AdvUguiMessageWindow");
            utageChoice = klass("Utage","Utage","AdvUguiSelection");
            const dirty = () => { if (!inspecting) sweepDirty = true; };
            hook(klass("Utage","Utage","AdvPage"),"BeginPage",1,() => { utageEpoch++; dirty(); });
            hook(klass("Utage","Utage","AdvMessageWindowManager"),"OnPageTextChange",1,dirty);
            hook(utageChoice,"Init",2,activate);
            hook(utageEngine,"LoadSaveData",1,args => { utageReset = true; activate(args); });
            hook(utageEngine,"EndScenario",0,dirty);
            for (const type of [utageEngine,utageChoice]) {
                hook(type,"OnEnable",0,activate);
                hook(type,"OnDisable",0,dirty);
                hook(type,"OnDestroy",0,forget);
            }
            // Custom UI text renderers (for example a novel-text Graphic)
            // need the same live canvas contract as Text/TMP. Discover the
            // actual string property on Graphic subclasses, not game names.
            for (const image of new Set(images.values())) {
                const count = Number(api.imageClassCount(image));
                if (count > 100000) throw new Error("Unexpected Unity image class count");
                for (let i=0;i<count;i++) {
                    const type = api.imageClass(image,i);
                    if (type.isNull() || !api.assignable(graphic,type)) continue;
                    let getter = method(type,"get_text",0);
                    if (getter.isNull()) getter = method(type,"get_Text",0);
                    // IL2CPP_TYPE_STRING; a data model's Text object is not
                    // itself a displayed string and must not be flattened.
                    if (!getter.isNull() && api.typeKind(api.returnType(getter)) === 0x0e) candidates.push(type);
                }
            }
            for (const type of candidates) {
                if (candidates.some(other => !other.equals(type) && api.assignable(other,type))) continue;
                if (!textClasses.some(value => value.equals(type))) textClasses.push(type);
                for (const setter of ["set_text","set_Text"])
                    hook(type,setter,1,function(args) {
                        if (inspecting) return;
                        rememberText(args[0]);
                        sweepDirty = true;
                        // Setters may clear and restore an unchanged label in
                        // one frame. Only a completed canvas snapshot defines
                        // visible text identity, not those private mutations.
                    });
                hook(type,"OnPopulateMesh",1,function(args) { if (!inspecting) rememberText(args[0]); });
                hook(type,"OnEnable",0,activate);
                hook(type,"OnDisable",0,dirty);
                hook(type,"OnDestroy",0,forget);
            }
            const canvas = klass("UnityEngine.UIModule","UnityEngine","Canvas");
            const canvasHook = hook(canvas,"SendWillRenderCanvases",0,sweep);
            if (textClasses.length && canvasHook) {
                loaded = hooked = true; send({type:"hook_ready"});
            }
        } catch(e) { report(e); }
        finally { if (!thread.isNull()) api.detach(thread); }
    }
    const timer = setInterval(discover,1000);
    rpc.exports = {
        configureprefetch(count) {
            prefetchLimit = Math.max(0,Number(count) || 0); previousForecast = null; nextSweep = 0;
        },
        status() { return {loaded,hooked,error,objects:objects.size,visible:page.entries.size,
                            textTypes:textClasses.length,raycastReady:raycastState !== null,hooks:hooks.size,canvases}; },
        snapshot() { nextSnapshot = nextSweep = 0; },
        presentation(message) {
            if (!presentationReady) throw new Error("Unity IL2CPP presentation is unavailable");
            presentation.enqueue(message);
            nextSweep = 0;
        },
        async shutdown() {
            clearInterval(timer);
            try {
                // The Canvas callback must remain attached until restoration.
                await presentation?.shutdown();
            } finally {
                stopped = true;
                page.close();
                for (const hook of hooks.values()) hook.detach();
                for (const handle of objects.values()) api.free(handle);
                for (const handle of utageObjects.values()) api.free(handle);
                utageObjects.clear();
                releaseRaycastState();
                hooks.clear();
                objects.clear();
                visiblePresentationObjects = [];
            }
        },
    };
    discover();
}

if (typeof module !== "undefined") module.exports = {VisibleTextPage,UtageStoryPage,utageLinearPrefetch,utagePageFields};
else startIl2CppBridge();
