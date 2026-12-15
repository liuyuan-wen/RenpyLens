"use strict";

// Native hooks keep addresses, not JavaScript references. Retain their backing
// code until the script unloads, including while shutdown drains the queue.
const unityNativeResources = [];
function startUnityBridge() {
    let snapshotConfirmation = null;
    const events = new TextEvents(send, setTimeout, clearTimeout, Date.now, generation => {
        snapshotConfirmation = generation; snapshotNeeded = true;
    });
    let loaded = false, hooked = false, error = "", api = null, monoModule = null;
    let legacyEntry = null, discovering = false, stopped = false;
    let attempts = 0, snapshotNeeded = true, runtimeDomain = null, snapshots = 0, nextSnapshot = 0;
    let naninovelActive = false, lastNaninovelVisit = "", lastNativeSignature = "";
    let narrativeEpoch = 0, backlogAligned = false, backlogSerial = 0;
    const backlogVisits = new Map();
    let prefetchLimit = prefetchCount(globalThis.RENPYLENS_UNITY_PREFETCH_LIMIT);
    const naninovelNames = new Map();
    let renderFilter = null, renderCallback = null, renderSlot = null;
    const renderedBatches = new Map();
    let textDomain = null;
    let screenMembership = {tested:0, excluded:0, unknown:0};
    const hookNames = [];
    const installed = new Set(), images = new Map(), names = new Map(), methods = new Map(), classes = new Map();
    const scopes = new Map();
    const objectSets = new Map(), hookedTextTypes = new Set();
    let presentation = null;
    let chatTypes = null, chatPage = null, chatVisit = 0, chatEpoch = 0;
    let advPage = null, advLayout = null, advSeen = 0, nextAdvRead = 0, advForecastLimit = -1;
    let advControls = null, advFrame = null, advVisit = 0, advFallback = true, rejectedAdvVisit = "";
    const advWidgets = new Map();
    const chatWidgets = new Map();
    const nullPtr = ptr(0);
    function report(e) {
        const message = String(e);
        if (message === error) return;
        error = message; send({type: "bridge_error", message: "Unity Mono: " + message});
    }
    function utf8(value) {
        if (!names.has(value)) names.set(value, Memory.allocUtf8String(value));
        return names.get(value);
    }
    function connect(module) {
        monoModule = module;
        // Mono uses native exception handlers internally (including during GC).
        // Let its own handlers process those exceptions across embedding calls.
        const bind = (name, result, args) => new NativeFunction(module.getExportByName("mono_" + name), result, args,
                                                               {exceptions: "propagate"});
        const optional = (name, result, args, fallback) => module.findExportByName("mono_" + name) ?
            bind(name, result, args) : fallback;
        api = {
            domain: bind("get_root_domain", "pointer", []),
            currentDomain: bind("domain_get", "pointer", []),
            domains: bind("domain_foreach", "void", ["pointer", "pointer"]),
            setDomain: bind("domain_set", "int", ["pointer", "int"]),
            attach: bind("thread_attach", "pointer", ["pointer"]),
            detach: bind("thread_detach", "void", ["pointer"]),
            assemblies: bind("assembly_foreach", "void", ["pointer", "pointer"]),
            image: bind("assembly_get_image", "pointer", ["pointer"]),
            imageName: bind("image_get_name", "pointer", ["pointer"]),
            klass: bind("class_from_name", "pointer", ["pointer", "pointer", "pointer"]),
            method: bind("class_get_method_from_name", "pointer", ["pointer", "pointer", "int"]),
            methods: bind("class_get_methods", "pointer", ["pointer", "pointer"]),
            methodName: bind("method_get_name", "pointer", ["pointer"]),
            signature: bind("method_signature", "pointer", ["pointer"]),
            paramCount: bind("signature_get_param_count", "uint", ["pointer"]),
            params: bind("signature_get_params", "pointer", ["pointer", "pointer"]),
            type: bind("type_get_type", "int", ["pointer"]),
            compile: bind("compile_method", "pointer", ["pointer"]),
            objectClass: bind("object_get_class", "pointer", ["pointer"]),
            className: bind("class_get_name", "pointer", ["pointer"]),
            valueType: bind("class_is_valuetype", "int", ["pointer"]),
            parentClass: bind("class_get_parent", "pointer", ["pointer"]),
            field: bind("class_get_field_from_name", "pointer", ["pointer", "pointer"]),
            fieldOffset: bind("field_get_offset", "uint", ["pointer"]),
            chars: optional("string_chars", "pointer", ["pointer"], value => value.add(Process.pointerSize * 2 + 4)),
            length: optional("string_length", "int", ["pointer"], value => value.add(Process.pointerSize * 2).readS32()),
            invoke: bind("runtime_invoke", "pointer", ["pointer", "pointer", "pointer", "pointer"]),
            unbox: bind("object_unbox", "pointer", ["pointer"]),
            arrayLength: optional("array_length", Process.pointerSize === 8 ? "uint64" : "uint", ["pointer"],
                value => value.add(Process.pointerSize * 3).readPointer().toUInt32()),
            arrayAddress: bind("array_addr_with_size", "pointer", ["pointer", "int", Process.pointerSize === 8 ? "uint64" : "uint"]),
            newArray: optional("array_new", "pointer", ["pointer", "pointer", Process.pointerSize === 8 ? "uint64" : "uint"], null),
            valueSize: optional("class_value_size", "int", ["pointer", "pointer"], null),
            classType: bind("class_get_type", "pointer", ["pointer"]),
            classFromType: optional("class_from_mono_type", "pointer", ["pointer"], null),
            typeObject: bind("type_get_object", "pointer", ["pointer", "pointer"]),
            newString: bind("string_new", "pointer", ["pointer", "pointer"]),
            allocate: bind("object_new", "pointer", ["pointer", "pointer"]),
            weak: bind("gchandle_new_weakref", "uint", ["pointer", "int"]),
            retain: bind("gchandle_new", "uint", ["pointer", "int"]),
            target: bind("gchandle_get_target", "pointer", ["uint"]),
            release: bind("gchandle_free", "void", ["uint"]),
        };
    }
    function string(object) {
        if (object.isNull()) return "";
        const count = api.length(object);
        if (count < 0 || count > 131072) throw new Error("Invalid managed text length");
        return count ? api.chars(object).readUtf16String(count) : "";
    }
    function fieldAddress(object, name) {
        if (object.isNull()) return nullPtr;
        let klass = api.objectClass(object), found = nullPtr;
        while (!klass.isNull() && found.isNull()) {
            found = api.field(klass, utf8(name));
            klass = api.parentClass(klass);
        }
        return found.isNull() ? nullPtr : object.add(api.fieldOffset(found));
    }
    function field(object, name) {
        const address = fieldAddress(object,name);
        return address.isNull() ? nullPtr : address.readPointer();
    }
    function fieldInt(object, name) {
        const address = fieldAddress(object,name);
        return address.isNull() ? -1 : address.readS32();
    }
    function method(klass, name, count) {
        const key = klass + ":" + name + ":" + count;
        if (!methods.has(key)) {
            let found = nullPtr;
            while (!klass.isNull() && found.isNull()) {
                found = api.method(klass, utf8(name), count);
                klass = api.parentClass(klass);
            }
            methods.set(key, found);
        }
        return methods.get(key);
    }
    function call(target, object, args = [], strict = false) {
        if (target.isNull()) {
            if (strict) throw new Error("Unity text method is unavailable");
            return nullPtr;
        }
        const parameters = args.length ? Memory.alloc(Process.pointerSize * args.length) : nullPtr;
        args.forEach((arg, index) => parameters.add(Process.pointerSize * index).writePointer(arg));
        const exception = Memory.alloc(Process.pointerSize); exception.writePointer(nullPtr);
        const value = api.invoke(target, object, parameters, exception);
        if (!exception.readPointer().isNull() && strict) throw new Error("Unity rejected the text update");
        return exception.readPointer().isNull() ? value : nullPtr;
    }
    function invoke(object, name) {
        if (object.isNull()) return nullPtr;
        const klass = api.objectClass(object);
        const target = method(klass, name, 0);
        if (target.isNull()) return nullPtr;
        return call(target, api.valueType(klass) ? api.unbox(object) : object);
    }
    function textMeshClass() {
        return getClass("UnityEngine.TextRenderingModule", "UnityEngine", "TextMesh");
    }
    function textMeshRenderer(object) {
        const renderer = getClass("UnityEngine.CoreModule", "UnityEngine", "MeshRenderer");
        const lookup = method(api.objectClass(object), "GetComponent", 1);
        if (renderer.isNull() || lookup.isNull()) return nullPtr;
        return call(lookup, object, [api.typeObject(runtimeDomain, api.classType(renderer))]);
    }
    function textMeshMaterial(object) {
        const renderer = textMeshRenderer(object);
        const material = invoke(invoke(object, "get_font"), "get_material");
        if (material.isNull() || !invoke(renderer, "get_sharedMaterial").equals(material)) return nullPtr;
        return string(invoke(invoke(material, "get_shader"), "get_name")) === "GUI/Text Shader" ? renderer : nullPtr;
    }
    function visible(object) {
        const gameObject = invoke(object, "get_gameObject");
        const scene = invoke(gameObject, "get_scene");
        const valid = invoke(scene, "IsValid");
        // FindObjectsOfTypeAll also returns prefab assets. Their components
        // can be enabled in serialized data without belonging to a live scene.
        if (valid.isNull() || api.unbox(valid).readU8() === 0) return false;
        if (api.objectClass(object).equals(textMeshClass())) {
            const renderer = textMeshRenderer(object);
            const states = [invoke(gameObject, "get_activeInHierarchy"), invoke(renderer, "get_enabled"),
                invoke(renderer, "get_isVisible")];
            return states.every(value => !value.isNull() && api.unbox(value).readU8() !== 0);
        }
        const active = invoke(object, "get_isActiveAndEnabled");
        if (active.isNull() || api.unbox(active).readU8() === 0) return false;
        const shown = invoke(object, "get_Visible");
        if (!shown.isNull() && api.unbox(shown).readU8() === 0) return false;
        const canvas = invoke(object, "get_canvas");
        if (!canvas.isNull()) {
            const enabled = invoke(canvas, "get_isActiveAndEnabled");
            if (enabled.isNull() || api.unbox(enabled).readU8() === 0) return false;
        }
        const scale = invoke(invoke(object, "get_transform"), "get_lossyScale");
        if (!scale.isNull()) {
            const value = api.unbox(scale);
            if (Math.abs(value.readFloat()) < 0.0001 || Math.abs(value.add(4).readFloat()) < 0.0001) return false;
        }
        const renderer = invoke(object, "get_canvasRenderer");
        if (!renderer.isNull()) {
            const alpha = invoke(renderer, "GetInheritedAlpha");
            if (!alpha.isNull() && api.unbox(alpha).readFloat() <= 0) return false;
            const culled = invoke(renderer, "get_cull");
            if (!culled.isNull() && api.unbox(culled).readU8() !== 0) return false;
        }
        return true;
    }
    function toolkitClass(name) {
        return getClass("UnityEngine.UIElementsModule", "UnityEngine.UIElements", name);
    }
    function toolkitTextSetter(klass) {
        const setter=method(klass,"SetValueWithoutNotify",1);
        return setter.isNull() ? method(klass,"UnityEngine.UIElements.INotifyValueChanged<System.String>.SetValueWithoutNotify",1) : setter;
    }
    function toolkitScope(object) {
        const panel=invoke(object,"get_panel");
        const generation=invoke(panel,"get_hierarchyVersion");
        return generation.isNull() ? undefined : "toolkit/"+panel+"/"+api.unbox(generation).readS32();
    }
    function toolkitStyleAccess(object,resolved,property,value) {
        const style=invoke(object,resolved?"get_resolvedStyle":"get_style");
        if (style.isNull()) return nullPtr;
        const access=(value===undefined?"get_":"set_")+property;
        const klass=api.objectClass(style),arity=value===undefined?0:1;
        let target=method(klass,"UnityEngine.UIElements."+(resolved?"IResolvedStyle":"IStyle")+"."+access,arity);
        if (target.isNull()) target=method(klass,access,arity);
        return call(target,style,value===undefined?[]:[value],value!==undefined);
    }
    function toolkitDefinitionAsset(definition) {
        return invoke(definition,"get_fontAsset");
    }
    function toolkitInlineAsset(object) {
        return toolkitDefinitionAsset(invoke(toolkitStyleAccess(object,false,"unityFontDefinition"),"get_value"));
    }
    function toolkitSourceFont(object,unit) {
        const owned=unit?.toolkitFont;
        if (owned && toolkitInlineAsset(object).equals(api.target(owned.asset))) {
            return owned.font ? api.target(owned.font) : nullPtr;
        }
        const definition=toolkitStyleAccess(object,true,"unityFontDefinition");
        const asset=toolkitDefinitionAsset(definition);
        if (!asset.isNull()) return asset;
        const font=invoke(definition,"get_font");
        return font.isNull()?toolkitStyleAccess(object,true,"unityFont"):font;
    }
    function clearToolkitFont(object,unit,attempt) {
        const owned=unit.toolkitFont;
        if (!owned) return;
        unit.toolkitFont=null;
        const asset=api.target(owned.asset);
        try {
            if (!object.isNull() && toolkitInlineAsset(object).equals(asset))
                attempt(()=>toolkitStyleAccess(object,false,"unityFontDefinition",api.unbox(api.target(owned.definition))));
        } finally {
            for (const handle of Object.values(owned)) {
                if (handle) api.release(handle);
            }
        }
    }
    function toolkitHasGlyphs(object,value) {
        // Windows Font.HasCharacter can report a system fallback that TextCore cannot draw.
        const lookup=toolkitMethodWithClass(toolkitClass("TextUtilities"),"GetFontAsset",toolkitClass("VisualElement"));
        const font=call(lookup,nullPtr,[object]);
        if (font.isNull()) return false;
        const has=method(api.objectClass(font),"HasCharacter",1), argument=Memory.alloc(4);
        if (has.isNull()) return false;
        for (const char of value) {
            if (/\s/u.test(char)) continue;
            argument.writeU32(char.codePointAt(0));
            const match=call(has,font,[argument]);
            if (match.isNull() || !api.unbox(match).readU8()) return false;
        }
        return true;
    }
    function toolkitMethodWithClass(klass,name,paramClass) {
        if (klass.isNull() || paramClass.isNull() || !api.classFromType) return nullPtr;
        const iterator=Memory.alloc(Process.pointerSize);iterator.writePointer(nullPtr);
        const params=Memory.alloc(Process.pointerSize);
        for (let item=api.methods(klass,iterator); !item.isNull(); item=api.methods(klass,iterator)) {
            const signature=api.signature(item);
            if (api.methodName(item).readUtf8String()!==name || api.paramCount(signature)!==1) continue;
            params.writePointer(nullPtr);
            if (api.classFromType(api.params(signature,params)).equals(paramClass)) return item;
        }
        return nullPtr;
    }
    function prepareToolkitFont(object,unit,value,fonts,adapted) {
        const original=toolkitSourceFont(object);
        if (!adapted && toolkitHasGlyphs(object,value)) return;
        const selected=fonts[0];
        const base=getClass("UnityEngine.TextRenderingModule","UnityEngine","Font");
        const assetType=getClass("UnityEngine.TextCoreTextEngineModule","UnityEngine.TextCore.Text","FontAsset");
        const definitionType=toolkitClass("StyleFontDefinition");
        const create=toolkitMethodWithClass(assetType,"CreateFontAsset",base);
        const makeDefinition=toolkitMethodWithClass(definitionType,".ctor",assetType);
        const add=assetType.isNull()?nullPtr:findStringMethod(assetType,"TryAddCharacters",2);
        const setMode=assetType.isNull()?nullPtr:method(assetType,"set_atlasPopulationMode",1);
        const previous=toolkitStyleAccess(object,false,"unityFontDefinition");
        if (!selected?.path || selected.face || create.isNull() || makeDefinition.isNull() ||
            add.isNull() || setMode.isNull() || previous.isNull())
            throw Error("Unity UI Toolkit cannot load the requested glyphs");
        const source=api.allocate(runtimeDomain,base);
        if (source.isNull()) throw Error("Unity UI Toolkit could not create a font");
        unit.createdFonts.push(api.retain(source,0));
        call(method(base,"Internal_CreateFontFromPath",2),nullPtr,[source,api.newString(runtimeDomain,utf8(selected.path))],true);
        const asset=call(create,nullPtr,[source],true);
        if (asset.isNull()) throw Error("Unity UI Toolkit could not create a font asset");
        unit.createdFonts.push(api.retain(asset,0));
        const includeFeatures=Memory.alloc(1);includeFeatures.writeU8(0);
        const glyphs=call(add,asset,[api.newString(runtimeDomain,utf8(value.replace(/[\n\r\t]/g,""))),includeFeatures],true);
        if (glyphs.isNull() || !api.unbox(glyphs).readU8()) throw Error("Unity UI Toolkit font is missing requested glyphs");
        // The preloaded atlas is private to this label. Dynamic atlases can enqueue updates
        // during measurement, even when a translation is rejected before it is painted.
        const staticMode=Memory.alloc(4);staticMode.writeS32(0);
        call(setMode,asset,[staticMode],true);
        const current=api.allocate(runtimeDomain,definitionType);
        if (current.isNull()) throw Error("Unity UI Toolkit font definition is unavailable");
        call(makeDefinition,api.unbox(current),[asset],true);
        unit.toolkitFont={definition:api.retain(previous,0),asset:api.weak(asset,0),
            font:original.isNull()?0:api.retain(original,0)};
        toolkitStyleAccess(object,false,"unityFontDefinition",api.unbox(current));
    }
    function toolkitTranslationFits(object,value) {
        const rect=invoke(object,"get_contentRect");
        const space=toolkitStyleAccess(object,true,"whiteSpace");
        const measure=method(api.objectClass(object),"MeasureTextSize",5);
        if (rect.isNull() || space.isNull() || measure.isNull()) return false;
        const content=api.unbox(rect), width=content.add(8).readFloat(), height=content.add(12).readFloat();
        if (!(width>0 && height>0)) return false;
        const wrap=api.unbox(space).readS32()===0;
        const available=Memory.alloc(4); available.writeFloat(width);
        const widthMode=Memory.alloc(4); widthMode.writeS32(wrap?2:0); // AtMost or Undefined
        const zero=Memory.alloc(4); zero.writeU32(0);
        const measured=call(measure,object,[api.newString(runtimeDomain,utf8(value)),available,widthMode,zero,zero],true);
        if (measured.isNull()) return false;
        const size=api.unbox(measured), actualWidth=size.readFloat(), actualHeight=size.add(4).readFloat();
        return actualWidth>0 && actualWidth<=width+0.5 && actualHeight>0 && actualHeight<=height+0.5;
    }
    function toolkitRectangle(object, getter) {
        const boxed = invoke(object, getter);
        if (boxed.isNull()) return null;
        const rect = api.unbox(boxed);
        const [x, y, width, height] = [0, 4, 8, 12].map(offset => rect.add(offset).readFloat());
        return [x, y, width, height].every(Number.isFinite) && width > 0 && height > 0
            ? {left:x, top:y, right:x+width, bottom:y+height} : null;
    }
    let toolkitAttached = false;
    function toolkitWriteableLabel(object) {
        if (!toolkitAttached || object.isNull() || !api.objectClass(object).equals(toolkitClass("Label"))) return false;
        if (!toolkitScope(object) || !invoke(object,"get_binding").isNull() || string(invoke(object,"get_bindingPath")) ||
            string(invoke(object,"get_viewDataKey"))) return false;
        // UI Toolkit's world clip already intersects the panel and its clipping ancestors.
        const bounds = toolkitRectangle(object, "get_worldBound");
        const clip = toolkitRectangle(object, "get_worldClip");
        if (!bounds || !clip || Math.max(bounds.left, clip.left) >= Math.min(bounds.right, clip.right) ||
            Math.max(bounds.top, clip.top) >= Math.min(bounds.bottom, clip.bottom)) return false;
        for (let node=object; !node.isNull(); node=invoke(node,"get_parent")) {
            const shown=invoke(node,"get_visible");
            const display=toolkitStyleAccess(node,true,"display");
            if (shown.isNull() || api.unbox(shown).readU8()===0 ||
                display.isNull() || api.unbox(display).readS32()===1) return false;
            for (let type=api.objectClass(node); !type.isNull(); type=api.parentClass(type)) {
                const name=api.className(type).readUtf8String();
                if (/^(?:Button|BaseField`1|TextInputBase)$/.test(name)) return false;
            }
        }
        return true;
    }
    function* toolkitLabels() {
        if (!toolkitAttached) return;
        const document = toolkitClass("UIDocument");
        for (const owner of objects(document)) {
            if (!visible(owner)) continue;
            for (const node of toolkitTree(invoke(owner,"get_rootVisualElement"))) {
                if (toolkitWriteableLabel(node)) yield node;
            }
        }
    }
    function* toolkitTree(root) {
        const pending=[root];
        const index=Memory.alloc(4);
        while (pending.length) {
            const node=pending.pop();
            if (node.isNull()) continue;
            yield node;
            const count=invoke(node,"get_childCount");
            const child=method(api.objectClass(node),"ElementAt",1);
            if (count.isNull() || child.isNull()) continue;
            for (let value=api.unbox(count).readS32()-1; value>=0; value--) {
                index.writeS32(value);
                pending.push(call(child,node,[index]));
            }
        }
    }
    function installToolkit() {
        if (toolkitAttached || toolkitClass("UIDocument").isNull()) return;
        const label=toolkitClass("Label");
        if (toolkitTextSetter(label).isNull() || method(label,"get_childCount",0).isNull()) return;
        toolkitAttached=!method(toolkitClass("UIElementsRuntimeUtility"),"UpdateRuntimePanels",0).isNull();
    }
    function getClass(assembly, namespace, name) {
        const image = images.get(assembly) || (assembly.startsWith("UnityEngine.") ? images.get("UnityEngine") : undefined);
        if (!image) return nullPtr;
        const key = image + ":" + namespace + ":" + name;
        if (!classes.has(key)) classes.set(key, api.klass(image, utf8(namespace), utf8(name)));
        return classes.get(key);
    }
    function vectorValue(value) {
        if (value.isNull()) return null;
        const p = api.unbox(value), values = [p.readFloat(), p.add(4).readFloat(), p.add(8).readFloat()];
        return values.every(Number.isFinite) ? values : null;
    }
    function overlayMembership(object, kind) {
        // Missing/unsupported geometry preserves the existing visibility rule.
        // RectTransform alone is not an upper bound for overflowing text.
        if (kind !== "TMP_Text" || !api.newArray || !api.valueSize) return null;
        try {
            const canvas = invoke(object, "get_canvas"), root = invoke(canvas, "get_rootCanvas");
            const mode = invoke(root, "get_renderMode"), display = invoke(root, "get_targetDisplay");
            if (mode.isNull() || display.isNull() || api.unbox(mode).readS32() !== 0 || api.unbox(display).readS32() !== 0) return null;
            const vector = getClass("UnityEngine.CoreModule", "UnityEngine", "Vector3");
            const rectClass = getClass("UnityEngine.CoreModule", "UnityEngine", "Rect");
            if (vector.isNull() || rectClass.isNull()) return null;
            const alignment = Memory.alloc(4);
            if (api.valueSize(vector, alignment) !== 12 || alignment.readU32() !== 4 ||
                api.valueSize(rectClass, alignment) !== 16 || alignment.readU32() !== 4) return null;
            const screen = getClass("UnityEngine.CoreModule", "UnityEngine", "Screen");
            const width = call(method(screen, "get_width", 0), nullPtr);
            const height = call(method(screen, "get_height", 0), nullPtr);
            const rect = invoke(root, "get_pixelRect");
            if (width.isNull() || height.isNull() || rect.isNull()) return null;
            const w = api.unbox(width).readS32(), h = api.unbox(height).readS32(), r = api.unbox(rect);
            const viewport = [r.readFloat(), r.add(4).readFloat(), r.add(8).readFloat(), r.add(12).readFloat()];
            if (!(w > 0 && h > 0) || viewport.some(v => !Number.isFinite(v)) ||
                viewport[0] !== 0 || viewport[1] !== 0 || viewport[2] !== w || viewport[3] !== h) return null;
            const transform = invoke(object, "get_transform");
            if (transform.isNull()) return null;
            const target = method(api.objectClass(transform), "GetWorldCorners", 1);
            if (target.isNull()) return null;
            const array = api.newArray(runtimeDomain, vector, 4);
            if (array.isNull()) return null;
            const handle = api.retain(array, 1);
            if (!handle) return null;
            const points = [];
            try {
                const rooted = api.target(handle);
                if (rooted.isNull() || Number(api.arrayLength(rooted)) !== 4) return null;
                call(target, transform, [rooted], true);
                for (let i = 0; i < 4; i++) {
                    const p = api.arrayAddress(api.target(handle), 12, i);
                    points.push([p.readFloat(), p.add(4).readFloat(), p.add(8).readFloat()]);
                }
            } finally { api.release(handle); }
            if (points.flat().some(v => !Number.isFinite(v))) return null;
            const intersects = values => Math.max(...values.map(p => p[0])) >= 0 && Math.min(...values.map(p => p[0])) <= w &&
                Math.max(...values.map(p => p[1])) >= 0 && Math.min(...values.map(p => p[1])) <= h;
            if (intersects(points)) return true;
            // Mesh.bounds is local-space. Include its transformed eight corners
            // so glyphs extending beyond the layout rectangle remain eligible.
            // Multiple materials can have other submeshes; their extent is unknown.
            const materials = invoke(object, "get_fontSharedMaterials"), dirty = invoke(object, "get_havePropertiesChanged");
            if (materials.isNull() || Number(api.arrayLength(materials)) !== 1 || dirty.isNull() || api.unbox(dirty).readU8()) return null;
            const mesh = invoke(object, "get_mesh"), bounds = invoke(mesh, "get_bounds");
            const min = vectorValue(invoke(bounds, "get_min")), max = vectorValue(invoke(bounds, "get_max"));
            if (!min || !max || min.some((v, i) => v > max[i])) return null;
            const project = method(api.objectClass(transform), "TransformPoint", 1);
            if (project.isNull()) return null;
            const point = Memory.alloc(12);
            for (let i = 0; i < 8; i++) {
                for (let axis = 0; axis < 3; axis++) point.add(axis * 4).writeFloat((i & (1 << axis)) ? max[axis] : min[axis]);
                const world = vectorValue(call(project, transform, [point]));
                if (!world) return null;
                points.push(world);
            }
            return intersects(points);
        } catch (_) { return null; }
    }
    function frameworkClass(namespace, name) {
        for (const assembly of images.keys()) {
            if (namespace.startsWith("Naninovel") && !/Naninovel|Assembly-CSharp/i.test(assembly)) continue;
            const klass = getClass(assembly, namespace, name);
            if (!klass.isNull()) return klass;
        }
        return nullPtr;
    }
    function objects(klass) {
        if (klass.isNull()) return [];
        const key = String(klass), now = Date.now();
        let entry = objectSets.get(key);
        if (!entry || now >= entry.nextDiscovery) {
            const resources = getClass("UnityEngine.CoreModule", "UnityEngine", "Resources");
            const target = method(resources, "FindObjectsOfTypeAll", 1);
            const type = api.typeObject(runtimeDomain, api.classType(klass));
            const array = call(target, nullPtr, [type]);
            if (!array.isNull()) {
                const previous = entry?.handles ?? new Map(), handles = new Map();
                for (let i = 0, count = Number(api.arrayLength(array)); i < count; i++) {
                    const object = api.arrayAddress(array, Process.pointerSize, i).readPointer();
                    if (object.isNull()) continue;
                    const id = String(object), handle = previous.get(id);
                    if (handle !== undefined && api.target(handle).equals(object)) {
                        handles.set(id,handle);
                        previous.delete(id);
                    } else handles.set(id,api.weak(object,0));
                }
                for (const handle of previous.values()) api.release(handle);
                entry = {handles,nextDiscovery:now + 2000};
                objectSets.set(key,entry);
            }
        }
        const result = [];
        if (!entry) return result;
        for (const [id,handle] of entry.handles) {
            const object = api.target(handle);
            if (!object.isNull()) result.push(object);
            else { api.release(handle); entry.handles.delete(id); }
        }
        return result;
    }
    function clearObjectSets() {
        for (const {handles} of objectSets.values())
            for (const handle of handles.values()) api.release(handle);
        objectSets.clear();
    }
    function trackTextObject(object, destroyed = false) {
        if (object.isNull() || presentation?.writing) return;
        for (let type = api.objectClass(object); !type.isNull(); type = api.parentClass(type)) {
            const key = String(type);
            if (!hookedTextTypes.has(key)) continue;
            const handles = objectSets.get(key)?.handles;
            if (!handles) continue; // The next read seeds the full class.
            const id = String(object), handle = handles.get(id);
            if (handle !== undefined) {
                if (!destroyed && api.target(handle).equals(object)) continue;
                api.release(handle);
                handles.delete(id);
            }
            if (!destroyed) handles.set(id,api.weak(object,0));
        }
    }
    function childText(object) {
        const target = method(api.objectClass(object), "GetComponentInChildren", 1);
        for (const [assembly, namespace, name] of [
            ["Unity.TextMeshPro", "TMPro", "TMP_Text"], ["UnityEngine.UI", "UnityEngine.UI", "Text"],
        ]) {
            const klass = getClass(assembly, namespace, name);
            if (klass.isNull()) continue;
            const type = api.typeObject(runtimeDomain, api.classType(klass));
            const child = call(target, object, [type]);
            const text = originalText(child,string(invoke(child, "get_text")));
            if (text) return text;
        }
        return "";
    }
    function naninovelVisit(player, command) {
        if (command.isNull() || api.className(api.objectClass(command)).readUtf8String() !== "PrintText") return "";
        const count = invoke(player, "get_PlayedCommandsCount");
        return count.isNull() ? "" : narrativeEpoch + ":" + command + ":" + api.unbox(count).readS32();
    }
    function naninovelLocation(command) {
        if (command.isNull()) return null;
        const line = invoke(command, "get_PlaybackSpot");
        if (line.isNull()) return null;
        const script = string(invoke(line, "get_ScriptName")) || string(invoke(line, "get_ScriptPath"));
        const index = invoke(line, "get_LineIndex");
        const inline = invoke(line, "get_InlineIndex");
        return script && !index.isNull() ? {script, line:api.unbox(index).readS32(),
            inline:inline.isNull() ? 0 : api.unbox(inline).readS32()} : null;
    }
    function naninovelLiteral(parameter, type) {
        if (parameter.isNull()) return nullPtr;
        const expected = frameworkClass("Naninovel", type);
        if (expected.isNull() || !api.objectClass(parameter).equals(expected)) return nullPtr;
        // Both supported CommandParameter implementations read the dynamic
        // flag from their data. Never evaluate an expression for lookahead.
        const dynamic = invoke(parameter, "get_DynamicValue");
        if (dynamic.isNull() || api.unbox(dynamic).readU8()) return nullPtr;
        return invoke(parameter, "get_Value");
    }
    function naninovelStaticString(parameter) {
        return parameter.isNull() ? "" : string(naninovelLiteral(parameter, "StringParameter")) || null;
    }
    function naninovelText(command) {
        const parameter = field(command, "Text");
        if (parameter.isNull()) return "";
        const plain = naninovelStaticString(parameter);
        if (plain !== null) return plain;
        const localized = naninovelLiteral(parameter, "LocalizableTextParameter");
        if (localized.isNull()) return "";
        const localizer = invoke(command,"get_TextLocalizer");
        const type = frameworkClass("Naninovel", "TextLocalizer");
        if (localizer.isNull() || type.isNull() || !api.objectClass(localizer).equals(type)) return "";
        // This overload resolves existing script/document text in the current
        // game locale. It does not load other scripts or run game commands.
        return string(call(method(type,"Resolve",1),localizer,[api.unbox(localized)]));
    }
    function naninovelPrefetch(player, anchor, location, source, author, speaker) {
        if (!prefetchLimit || !cleanText(source) || !location || location.inline !== 0) return [];
        const print = frameworkClass("Naninovel.Commands", "PrintText");
        if (print.isNull() || anchor.isNull() || !api.objectClass(anchor).equals(print) ||
            cleanText(naninovelText(anchor)) !== cleanText(source) ||
            naninovelStaticString(field(anchor,"AuthorId")) !== author) return [];
        const playlist = invoke(player, "get_Playlist"), playedIndex = invoke(player, "get_PlayedIndex");
        if (playlist.isNull() || playedIndex.isNull()) return [];
        const type = frameworkClass("Naninovel", "ScriptPlaylist");
        if (type.isNull() || !api.objectClass(playlist).equals(type)) return [];
        const byIndex = method(type, "GetCommandByIndex", 1);
        const index = Memory.alloc(4), current = api.unbox(playedIndex).readS32();
        const readCommand = value => {index.writeS32(value); return call(byIndex,playlist,[index]);};
        if (current < 0 || !readCommand(current).equals(anchor)) return [];
        const printer = naninovelStaticString(field(anchor,"PrinterId"));
        if (printer === null) return [];
        if (author && speaker) {
            naninovelNames.set(author,speaker);
            if (naninovelNames.size > 256) naninovelNames.delete(naninovelNames.keys().next().value);
        }
        return linearNaninovelPrefetch(location, prefetchLimit, offset => {
            const command = readCommand(current+offset);
            if (command.isNull() || !api.objectClass(command).equals(print) ||
                !field(command,"ConditionalExpression").isNull() ||
                naninovelStaticString(field(command,"PrinterId")) !== printer) return null;
            for (const flag of ["ResetPrinter", "WaitForInput", "Wait"]) {
                const parameter = field(command,flag);
                if (parameter.isNull()) continue;
                const value = naninovelLiteral(parameter,"BooleanParameter");
                if (value.isNull() || !api.unbox(value).readU8()) return null;
            }
            const id = naninovelStaticString(field(command,"AuthorId"));
            if (id === null || (id && !naninovelNames.has(id))) return null;
            return {source:cleanText(naninovelText(command)), location:naninovelLocation(command),
                    who:naninovelNames.get(id) || "", character_id:id ? "naninovel:"+id : ""};
        });
    }
    function observeNaninovel(panel, text, speaker, player, command, visit, history) {
        const author = string(invoke(panel,"get_AuthorId"));
        const location = naninovelLocation(command);
        const prefetch = naninovelPrefetch(player,command,location,text,author,cleanText(speaker));
        events.dialogue(text,speaker,{visit:visit || undefined, character_id:author ? "naninovel:"+author : "",
                                     location, node_id:location ? naninovelNodeId(location) : undefined,
                                     native_history:history, prefetch});
    }
    function naninovelHistory(currentVisit) {
        // Standard BacklogPanel serializes BacklogMessage.GetState(). Read its
        // ordered data collection even when the panel is hidden, never its
        // rendered child text. Both contracts are optional on custom UIs.
        for (const object of objects(frameworkClass("Naninovel.UI", "BacklogPanel"))) {
            const scene = invoke(invoke(object, "get_gameObject"), "get_scene");
            const valid = invoke(scene, "IsValid");
            if (valid.isNull() || !api.unbox(valid).readU8()) continue;
            const messages = field(object, "messages");
            if (messages.isNull()) continue;
            const entries = [];
            let node = invoke(messages, "get_First");
            for (let i = 0; !node.isNull() && i < 4096; i++, node = invoke(node, "get_Next")) {
                const row = invoke(node, "get_Value");
                const state = invoke(row, "GetState");
                if (state.isNull()) return {aligned:false, complete:false, entries:[]};
                const what = cleanText(string(invoke(state, "get_MessageText")));
                if (!what) continue;
                const who = cleanText(string(invoke(state, "get_ActorNameText")));
                const key = row.toString();
                if (!backlogVisits.has(key)) backlogVisits.set(key, {id:"nani/" + narrativeEpoch + "/" + ++backlogSerial});
                const identity = backlogVisits.get(key);
                entries.push({what, display_text:what, who, entry_type:"dialogue",
                              native_id:identity.id, current:identity.visit === currentVisit});
            }
            if (entries.length && entries[entries.length-1].current) entries.pop();
            for (const row of entries) delete row.current;
            return {aligned:backlogAligned, complete:false, entries:entries.slice(-256)};
        }
        return {aligned:false, complete:false, entries:[]};
    }
    function installAdvReader() {
        if (advLayout || !renderSlot) return;
        const loader = getClass("Assembly-CSharp", "", "ADV_Loader");
        if (loader.isNull() || method(loader, "LineLoad", 0).isNull()) return;
        const target = method(loader, "Update", 0);
        if (target.isNull()) return;
        const offsets = {};
        for (const name of ["LoadWait", "LoadComplete", "WClose", "ConfigView", "LogView", "Comand",
                            "i", "ii", "QS_View", "SQList", "process", "Text", "Name", "DebugMode"]) {
            const member = api.field(loader, utf8(name));
            if (member.isNull()) return;
            offsets[name] = api.fieldOffset(member);
        }
        advLayout = offsets;
        if (monoModule.name.toLowerCase() === "mono.dll") {
            const label = frameworkClass("", "UILabel"), button = frameworkClass("", "UIButton");
            const gameObject = getClass("UnityEngine.CoreModule","UnityEngine","GameObject");
            const get = typeParameterMethod(gameObject,"GetComponent"), children = typeParameterMethod(gameObject,"GetComponentsInChildren");
            if (![label,button,get,children].some(p => p.isNull()) &&
                ["LabelTxt","LabelName","Wind_Main","m_textPos","m_textPosSkip"].every(name => !api.field(loader,utf8(name)).isNull()) &&
                !method(label,"set_ambigiousFont",1).isNull()) advControls = {label,button,get,children};
        }
        renderSlot.add(2 * Process.pointerSize).writePointer(target);
    }
    function typeParameterMethod(klass, name) {
        if (klass.isNull()) return nullPtr;
        const iterator = Memory.alloc(Process.pointerSize); iterator.writePointer(nullPtr);
        for (let target = api.methods(klass,iterator); !target.isNull(); target = api.methods(klass,iterator)) {
            if (api.methodName(target).readUtf8String() !== name) continue;
            const sig = api.signature(target);
            if (api.paramCount(sig) !== 1) continue;
            const parameter = Memory.alloc(Process.pointerSize); parameter.writePointer(nullPtr);
            if (api.type(api.params(sig,parameter)) === 0x12) return target;
        }
        return nullPtr;
    }
    function endAdv() {
        if (advPage === null) return;
        if (advFrame?.choices) send({type:"dialogue",screen_text:false,clear:true});
        events.endDialogue();
        advPage = advFrame = null;
        snapshotNeeded = true;
    }
    function observeAdv(object) {
        const now = Date.now();
        if (!advLayout || object.isNull() || (now < nextAdvRead && !presentation?.pending)) return;
        nextAdvRead = now + 100;
        try {
            // Update already owns the live component. Read its fields on the
            // engine thread and keep only copied values after the callback.
            const address = name => object.add(advLayout[name]);
            const flag = name => address(name).readU8() !== 0;
            if (!flag("LoadWait") || !flag("LoadComplete") || !flag("WClose") ||
                flag("ConfigView") || flag("LogView")) {
                endAdv();
                return;
            }
            const array = address("Comand").readPointer(), first = address("i").readS32();
            if (array.isNull() || first < 0) { endAdv(); return; }
            const count = Number(api.arrayLength(array));
            if (first >= count) { endAdv(); return; }
            const script = "adv/" + array + "/" + count;
            if (flag("QS_View")) {
                const key = script + "/choice/" + first;
                if (advPage !== key) {
                    const options = address("SQList").readPointer();
                    const items = field(options, "_items"), size = fieldInt(options, "_size");
                    if (items.isNull() || (size !== 3 && size !== 4) || Number(api.arrayLength(items)) < size) { endAdv(); return; }
                    // The last list entry immediately precedes the branch marker.
                    const choices = Array.from({length:size-1}, (_, i) =>
                        choiceCaption(string(api.arrayAddress(items, Process.pointerSize, i).readPointer())));
                    events.endDialogue();
                    advFrame = {visit:"adv/"+ ++advVisit, node_id:key, menu_id:key, choices};
                    send({type:"dialogue", text:"", speaker:"", screen_text:false, ...advFrame});
                    advPage = key;
                }
                advSeen = now;
                return;
            }
            if (!flag("process")) { endAdv(); return; }
            const body = address("Text").readPointer(), name = address("Name").readPointer();
            const row = advPosition(script, first);
            const key = row.node_id + "/" + body + "/" + name;
            const nextPage = advPage !== key;
            if (nextPage || advForecastLimit !== prefetchLimit) {
                const text = cleanText(string(body));
                if (!text) { endAdv(); return; }
                const speaker = cleanText(string(name));
                const last = address("ii").readS32();
                const read = index => string(api.arrayAddress(array, Process.pointerSize, index).readPointer());
                const aligned = last >= first && last < count && last - first <= 2 &&
                    cleanText(Array.from({length:last-first+1}, (_, i) => read(first+i)).join("\n")) === text;
                const prefetch = aligned ? advPrefetch(read, count, last + 1, prefetchLimit, script, flag("DebugMode")) : [];
                if (nextPage) {
                    events.dialogue(text, speaker, {...row, character_id:advCharacter(speaker), prefetch});
                    advFrame = events.current;
                    advPage = key;
                } else if (JSON.stringify(prefetch) !== JSON.stringify(advFrame.prefetch)) {
                    send({type:"lookahead",visit:advFrame.visit,node_id:row.node_id,prefetch});
                    advFrame.prefetch = prefetch;
                }
                advForecastLimit = prefetchLimit;
            }
            advSeen = now;
        } catch (e) { endAdv(); report(e); }
        finally {
            if (advControls && presentation && (presentation.embedded || presentation.pending))
                presentAdv(object);
        }
    }
    // Resolve only the widgets owned by this live loader. A completed label
    // can contain XUnity's display string while the loader retains the script source.
    function presentAdv(owner) {
        advWidgets.clear();
        advFallback = !advFrame || owner.isNull() || rejectedAdvVisit === advFrame.visit;
        const type = klass => api.typeObject(runtimeDomain,api.classType(klass));
        const labelOn = obj => obj.isNull() ? nullPtr : call(advControls.get,obj,[type(advControls.label)]);
        const children = (obj,klass) => {
            if (obj.isNull()) return [];
            const array = call(advControls.children,obj,[type(klass)]);
            return array.isNull() ? [] : Array.from({length:Number(api.arrayLength(array))},
                (_,i) => api.arrayAddress(array,Process.pointerSize,i).readPointer());
        };
        const slot = (object,source,role,metadata) => {
            if (!source) return;
            if (object.isNull() || !visible(object) || !string(invoke(object,"get_text"))) {
                advFallback = true; return;
            }
            advWidgets.set(String(object),{object,scope:advFrame.visit,source,role,fontProperty:"ambigiousFont",...metadata});
        };
        try {
            if (!advFallback && advFrame.choices) {
                const slots = advFrame.choices.map(() => []);
                for (const button of children(field(owner,"Wind_Main"),advControls.button)) {
                    const clicks = field(button,"onClick"), items = field(clicks,"_items"), count = fieldInt(clicks,"_size");
                    if (items.isNull() || count < 1 || count > Number(api.arrayLength(items))) continue;
                    for (let i=0; i<count; i++) {
                        const handler = api.arrayAddress(items,Process.pointerSize,i).readPointer();
                        if (!field(handler,"mTarget").equals(owner)) continue;
                        const match = /^QSBT0([0-2])$/.exec(string(field(handler,"mMethodName")));
                        if (match && slots[+match[1]]) slots[+match[1]].push(...children(invoke(button,"get_gameObject"),advControls.label));
                    }
                }
                slots.forEach((labels,i) => slot(labels.length === 1 ? labels[0] : nullPtr,advFrame.choices[i],
                    "choice",{binding:{menu_id:advFrame.menu_id,choice_index:i}}));
            } else if (!advFallback) {
                const skipped = fieldAddress(owner,"m_textPosSkip");
                // When reveal is skipped the loader writes the original every Update.
                // Wait for a stable page, including during a normal typewriter reveal.
                advFallback = skipped.readU8() !== 0 || fieldInt(owner,"m_textPos") <= api.length(field(owner,"Text"));
                if (!advFallback) {
                    slot(labelOn(field(owner,"LabelTxt")),advFrame.text,"dialogue",{binding:{node_id:advFrame.node_id}});
                    slot(labelOn(field(owner,"LabelName")),advFrame.speaker,"speaker",{character_id:advFrame.character_id});
                }
            }
            if (advFallback) advWidgets.clear();
            presentation.process();
            if (presentation.embedded) presentation.snapshot();
        } catch (e) { report(e); }
        finally { advWidgets.clear(); }
    }
    function snapshot(confirmation = null) {
        if (chatPage) return;
        if (advPage !== null && Date.now() - advSeen < 1000) return;
        endAdv();
        const panel = frameworkClass("Naninovel.UI", "RevealableTextPrinterPanel");
        let activePanel = false;
        for (const object of objects(panel)) {
            if (!visible(object)) continue;
            const text = string(invoke(object, "get_PrintedText"));
            if (text) {
                const speaker = string(invoke(object, "get_AuthorNameText"));
                const player = field(object,"scriptPlayer"), command = invoke(player,"get_PlayedCommand");
                const visit = naninovelVisit(player,command);
                const history = naninovelHistory(visit);
                const signature = JSON.stringify(history);
                if (!events.semantic || cleanText(text) !== events.current.text || cleanText(speaker) !== events.current.speaker
                    || (visit && visit !== lastNaninovelVisit) || signature !== lastNativeSignature)
                    observeNaninovel(object,text,speaker,player,command,visit,history);
                lastNativeSignature = signature;
                if (visit) lastNaninovelVisit = visit;
                activePanel = true;
                naninovelActive = true;
                break;
            }
        }
        const buttons = [];
        for (const object of objects(frameworkClass("Naninovel.UI", "ChoiceHandlerButton"))) {
            if (!visible(object)) continue;
            const transform = invoke(object, "get_transform");
            const index = invoke(transform, "GetSiblingIndex");
            buttons.push({key: object.toString(), text: childText(object),
                          index: index.isNull() ? 0 : api.unbox(index).readS32()});
        }
        if (activePanel || buttons.length) {
            naninovelActive = true;
            events.replaceChoices(buttons.sort((a, b) => a.index - b.index).map(b => [b.key, b.text]));
            return;
        }
        if (naninovelActive) { events.endDialogue(); naninovelActive = false; lastNaninovelVisit = ""; }
        const labels = frameworkClass("", "UILabel");
        const page = [];
        screenMembership = {tested:0, excluded:0, unknown:0};
        if (!labels.isNull()) {
            for (const object of objects(labels)) {
                if (visible(object) && nguiVisible(object))
                    page.push([object.toString(), string(invoke(object, "get_text"))]);
            }
        }
        for (const [assembly, namespace, name] of [
            ["Unity.TextMeshPro", "TMPro", "TMP_Text"],
            ["UnityEngine.UI", "UnityEngine.UI", "Text"],
            ["UnityEngine.TextRenderingModule", "UnityEngine", "TextMesh"],
        ]) {
            for (const object of objects(getClass(assembly, namespace, name))) {
                if (visible(object)) {
                    const membership = overlayMembership(object, name);
                    if (membership === null) screenMembership.unknown++;
                    else screenMembership.tested++;
                    if (membership === false) { screenMembership.excluded++; continue; }
                    const instance = invoke(object, "GetInstanceID");
                    const key = instance.isNull() ? object.toString() : "unity/" + api.unbox(instance).readS32();
                    const text = originalText(object,string(invoke(object, "get_text")));
                    page.push([key, text]);
                }
            }
        }
        for (const label of toolkitLabels()) {
            const value=originalText(label,string(invoke(label,"get_text")));
            if(value)page.push(["toolkit/"+label,value]);
        }
        events.visibleSnapshot(page, confirmation);
    }
    function nguiVisible(object) {
        const shown = invoke(object, "get_isVisible");
        const vertices = invoke(object, "get_hasVertices");
        if (shown.isNull() || !api.unbox(shown).readU8() || vertices.isNull() || !api.unbox(vertices).readU8()) return false;
        const batch = field(object, "drawCall");
        if (batch.isNull() || Date.now() - (renderedBatches.get(batch.toString()) || 0) > 1500) return false;
        const camera = invoke(object, "get_anchorCamera"), corners = invoke(object, "get_worldCorners");
        if (camera.isNull() || corners.isNull() || Number(api.arrayLength(corners)) !== 4) return false;
        const enabled = invoke(camera, "get_isActiveAndEnabled");
        if (enabled.isNull() || !api.unbox(enabled).readU8()) return false;
        const target = method(api.objectClass(camera), "WorldToViewportPoint", 1);
        const near = invoke(camera, "get_nearClipPlane"), far = invoke(camera, "get_farClipPlane");
        const rect = invoke(camera, "get_rect");
        if (target.isNull() || near.isNull() || far.isNull() || rect.isNull()) return false;
        const r = api.unbox(rect);
        if (r.add(8).readFloat() <= 0 || r.add(12).readFloat() <= 0 || r.readFloat() >= 1 || r.add(4).readFloat() >= 1 ||
            r.readFloat() + r.add(8).readFloat() <= 0 || r.add(4).readFloat() + r.add(12).readFloat() <= 0) return false;
        const points = [], root = api.retain(corners, 1);
        try {
            for (let i = 0; i < 4; i++) {
                const point = Memory.alloc(12);
                point.writeByteArray(api.arrayAddress(corners, 12, i).readByteArray(12));
                const projected = call(target, camera, [point]);
                if (projected.isNull()) return false;
                const value = api.unbox(projected);
                points.push([value.readFloat(), value.add(4).readFloat(), value.add(8).readFloat()]);
            }
        } finally { api.release(root); }
        return viewportIntersects(points, api.unbox(near).readFloat(), api.unbox(far).readFloat());
    }
    function render(batch = nullPtr) {
        if (stopped) return;
        const now = Date.now();
        if (!batch.isNull()) renderedBatches.set(batch.toString(), now);
        for (const [key, time] of renderedBatches) if (now - time > 1500) renderedBatches.delete(key);
        const legacy = monoModule.name.toLowerCase() === 'mono.dll';
        if (chatTypes && (snapshotNeeded || now >= nextSnapshot || presentation?.pending)) {
            try { observeChat(); }
            catch (e) { clearChat(); report(e); }
        }
        if (!legacy) processPresentation();
        else if (advControls) {
            if (!presentation) processPresentation();
            if (advFrame && now-advSeen >= 1000) endAdv();
            if (!advFrame && (presentation.pending || presentation.embedded && now >= nextSnapshot))
                presentAdv(nullPtr);
        }
        if (!snapshotNeeded && now < nextSnapshot) return;
        snapshotNeeded = false; nextSnapshot = now + 750; snapshots++;
        const confirmation = snapshotConfirmation; snapshotConfirmation = null;
        try {
            snapshot(confirmation);
            if (!legacy && presentation && presentation.embedded) presentation.snapshot();
        } catch (e) {
            if (confirmation !== null) { snapshotConfirmation = confirmation; snapshotNeeded = true; }
            report(e);
        }
    }
    function installRenderer() {
        const toolkitTarget=toolkitAttached ? method(toolkitClass("UIElementsRuntimeUtility"),"UpdateRuntimePanels",0) : nullPtr;
        if (renderFilter) {renderSlot.add(3 * Process.pointerSize).writePointer(toolkitTarget);return;}
        const canvas = getClass("UnityEngine.UIModule", "UnityEngine", "Canvas");
        const target = method(canvas, "SendWillRenderCanvases", 0);
        if (target.isNull() && toolkitTarget.isNull()) return;
        const drawCall = frameworkClass("", "UIDrawCall");
        const drawTarget = drawCall.isNull() ? nullPtr : method(drawCall, "OnWillRenderObject", 0);
        // Mono can inline small managed methods into its invocation wrappers.
        // Observe the native invocation as well, filtering in C so thousands
        // of unrelated Unity callbacks do not enter the JavaScript runtime.
        renderSlot = Memory.alloc(Process.pointerSize * 4); renderSlot.writePointer(target);
        renderSlot.add(Process.pointerSize).writePointer(drawTarget);
        renderSlot.add(2 * Process.pointerSize).writePointer(nullPtr);
        renderSlot.add(3 * Process.pointerSize).writePointer(toolkitTarget);
        renderCallback = new NativeCallback(render, "void", ["pointer"]);
        const advCallback = new NativeCallback(observeAdv, "void", ["pointer"]);
        const legacy = monoModule.name.toLowerCase() === "mono.dll";
        renderFilter = new CModule(`
            #include <gum/guminterceptor.h>
            extern gpointer render_method[4];
            extern void on_render(gpointer batch);
            extern void on_adv(gpointer loader);
            ${legacy ? `
            void on_enter(GumInvocationContext *ic) {
                gpointer method = gum_invocation_context_get_nth_argument(ic, 0);
                if (method == render_method[0]) on_render(NULL);
                else if (render_method[1] && method == render_method[1])
                    on_render(gum_invocation_context_get_nth_argument(ic, 1));
                else if (render_method[2] && method == render_method[2])
                    on_adv(gum_invocation_context_get_nth_argument(ic, 1));
            }
            ` : `
            typedef struct { gboolean matched; gpointer batch; } RenderInvocation;
            void on_enter(GumInvocationContext *ic) {
                RenderInvocation *state = gum_invocation_context_get_listener_invocation_data(ic, sizeof(RenderInvocation));
                gpointer method = gum_invocation_context_get_nth_argument(ic, 0);
                state->matched = method == render_method[0] || (render_method[1] && method == render_method[1]) ||
                    (render_method[3] && method == render_method[3]);
                state->batch = method == render_method[1] ? gum_invocation_context_get_nth_argument(ic, 1) : NULL;
                if (render_method[2] && method == render_method[2])
                    on_adv(gum_invocation_context_get_nth_argument(ic, 1));
            }
            void on_leave(GumInvocationContext *ic) {
                RenderInvocation *state = gum_invocation_context_get_listener_invocation_data(ic, sizeof(RenderInvocation));
                if (state->matched) on_render(state->batch);
            }
            `}
        `, {render_method: renderSlot, on_render: renderCallback, on_adv: advCallback});
        // Legacy Mono inspects the native call stack while invoking managed
        // code. An instruction probe preserves its original return address.
        const listener = Interceptor.attach(monoModule.getExportByName("mono_runtime_invoke"), legacy ?
            renderFilter.on_enter : {onEnter: renderFilter.on_enter, onLeave: renderFilter.on_leave});
        unityNativeResources.push(renderSlot,renderCallback,advCallback,renderFilter,listener);
    }
    function firstIsString(target) {
        const iterator = Memory.alloc(Process.pointerSize); iterator.writePointer(nullPtr);
        const sig = api.signature(target);
        return api.paramCount(sig) > 0 && api.type(api.params(sig, iterator)) === 0x0e;
    }
    function hookMethod(target, callbacks) {
        const key = target.toString();
        if (installed.has(key)) return true;
        const address = api.compile(target);
        if (address.isNull()) return false;
        Interceptor.attach(address, callbacks);
        installed.add(key);
        hookNames.push(api.methodName(target).readUtf8String() + "/" + api.paramCount(api.signature(target)));
        return true;
    }
    function hook(klass, name, count, callbacks, firstString = false) {
        if (klass.isNull()) return false;
        const target = method(klass, name, count);
        if (target.isNull() || (firstString && !firstIsString(target))) return false;
        return hookMethod(target, callbacks);
    }
    function capture(object, value, thread) {
        if (presentation && presentation.writing) return;
        value = originalText(object, value);
        const scope = scopes.get(thread);
        if (scope) { scope.text = value; return; }
        // Setters can update objects that disappear before the next render.
        // Publish only the complete component set observed and confirmed there.
        if (!events.semantic || presentation?.embedded) snapshotNeeded = true;
    }
    function originalText(object, value) {
        return presentation ? presentation.originalText(object, value) : value;
    }
    function findStringMethod(type, name, count) {
        if (type.isNull()) return nullPtr;
        const iterator = Memory.alloc(Process.pointerSize); iterator.writePointer(nullPtr);
        for (let target = api.methods(type, iterator); !target.isNull(); target = api.methods(type, iterator)) {
            if (api.methodName(target).readUtf8String() === name &&
                    api.paramCount(api.signature(target)) === count && firstIsString(target)) return target;
        }
        return nullPtr;
    }
    function* visibleTextObjects() {
        for (const [assembly, namespace, name] of [["Unity.TextMeshPro", "TMPro", "TMP_Text"],
                                                   ["UnityEngine.UI", "UnityEngine.UI", "Text"]]) {
            for (const object of objects(getClass(assembly, namespace, name))) if (visible(object)) yield object;
        }
        for (const object of objects(textMeshClass())) {
            if (visible(object) && !textMeshMaterial(object).isNull()) yield object;
        }
        yield* toolkitLabels();
    }
    function processPresentation() {
        if (!presentation) {
            const isAlive = method(getClass("UnityEngine.CoreModule","UnityEngine","Object"),"op_Implicit",1);
            const isLive = object => {
                if (object.isNull()) return false;
                if (isAlive.isNull()) return true;
                const alive = call(isAlive,nullPtr,[object]);
                return !alive.isNull() && api.unbox(alive).readU8() !== 0;
            };
            presentation = createUnityPresentation({
                api, nullPtr, method, call, invoke, string, getClass, findStringMethod,
                arrayObjects: array => Array.from({length:Number(api.arrayLength(array))},
                    (_,i) => api.arrayAddress(array,Process.pointerSize,i).readPointer()),
                firstArrayString: array => array.isNull() || !Number(api.arrayLength(array)) ? ""
                    : string(api.arrayAddress(array,Process.pointerSize,0).readPointer()),
                visibleTextObjects:advControls ? () => advFallback ? [] : Array.from(advWidgets.values(),v => v.object) : visibleTextObjects,
                typeObject: klass => api.typeObject(runtimeDomain, api.classType(klass)),
                allocate: klass => api.allocate(runtimeDomain, klass),
                newString: value => api.newString(runtimeDomain, Memory.allocUtf8String(value)),
                role: source => events.semantic && (cleanText(events.current.text) === source ||
                    [...events.choices.values()].includes(source)) ? "dialogue" : "interface",
                describe: object => (advControls ? advWidgets : chatWidgets).get(String(object)) ||
                    (api.objectClass(object).equals(textMeshClass()) ? {usesMeshFontMaterial:true} :
                     api.objectClass(object).equals(toolkitClass("Label")) ? {usesToolkitLabel:true,scope:toolkitScope(object)} : null),
                meshFontRenderer: textMeshMaterial,
                isMeshLive: isLive,
                writeToolkitLabel:(object,value)=>call(toolkitTextSetter(api.objectClass(object)),object,[value],true),
                toolkitSourceFont, prepareToolkitFont, clearToolkitFont, toolkitTranslationFits,
                snapshotMetadata: () => advControls ? {visit:advFrame?.visit || "", overlay_required:advFallback} :
                    chatPage ? {visit:chatPage.visit} : {},
                onUnavailable: scope => { if (advControls) { rejectedAdvVisit = scope; advFallback = true; } },
                canApply: advControls ? object => !advFallback && advWidgets.has(String(object)) : object =>
                    api.objectClass(object).equals(toolkitClass("Label")) ? toolkitWriteableLabel(object) :
                        visible(object) && (!api.objectClass(object).equals(textMeshClass()) || !textMeshMaterial(object).isNull()),
                isFontLive:isLive, ...(advControls ? {isLive} : {})
            });
            send({type:"presentation_ready", ...(advControls ? {overlay_required:true} : {})});
        }
        presentation.process();
        presentation.refit();
    }
    function installText(assembly, namespace, name) {
        const klass = getClass(assembly, namespace, name);
        const setter = {onEnter(args) { this.object = args[0]; }, onLeave() {
            if (presentation?.writing) return;
            try {
                trackTextObject(this.object);
                capture(this.object, string(invoke(this.object, "get_text")), this.threadId);
            }
            catch (e) { report(e); }
        }};
        if (klass.isNull()) return false;
        hookedTextTypes.add(String(klass));
        let found = false;
        const iterator = Memory.alloc(Process.pointerSize); iterator.writePointer(nullPtr);
        // Enumerate overloads: SetText(string, bool) and SetText(string, float)
        // share an argument count. Other overloads accept arrays/StringBuilder.
        for (let target = api.methods(klass, iterator); !target.isNull(); target = api.methods(klass, iterator)) {
            if (!["set_text", "SetText", "SetTextInternal"].includes(api.methodName(target).readUtf8String())) continue;
            if (firstIsString(target)) found = hookMethod(target, setter) || found;
        }
        hook(klass, "OnEnable", 0, setter);
        hook(klass, "OnDisable", 0, {onLeave() { snapshotNeeded = true; }});
        hook(klass, "OnDestroy", 0, {onEnter(args) {
            trackTextObject(args[0],true);
            snapshotNeeded = true;
        }});
        return found;
    }
    function installNaninovel() {
        const panel = frameworkClass("Naninovel.UI", "RevealableTextPrinterPanel");
        hook(panel, "set_PrintedText", 1, {onEnter(args) {
            try {
                const player = field(args[0],"scriptPlayer"), command = invoke(player,"get_PlayedCommand");
                lastNaninovelVisit = naninovelVisit(player,command);
                observeNaninovel(args[0],string(args[1]),string(invoke(args[0],"get_AuthorNameText")),
                    player,command,lastNaninovelVisit,naninovelHistory(lastNaninovelVisit));
                naninovelActive = true;
                snapshotNeeded = true;
            } catch (e) { report(e); }
        }}, true);
        hook(panel, "OnDisable", 0, {onEnter() {
            events.endDialogue(); snapshotNeeded = true;
        }});
        const backlog = frameworkClass("Naninovel", "BacklogMessage");
        hook(backlog, "Initialize", 4, {onEnter(args) {
            backlogVisits.set(args[0].toString(), {id:"nani/" + narrativeEpoch + "/" + ++backlogSerial,
                                                 visit:lastNaninovelVisit});
            // An initial attachment or an in-progress load cannot identify the
            // displayed row. Enable the snapshot once a live print owns it.
            if (lastNaninovelVisit) backlogAligned = true;
            if (backlogVisits.size > 4096) backlogVisits.delete(backlogVisits.keys().next().value);
        }, onLeave() { snapshotNeeded = true; }});
        const player = frameworkClass("Naninovel", "ScriptPlayer");
        for (const name of ["LoadServiceStateAsync", "ResetService", "RewindAsync"]) {
            hook(player, name, name === "ResetService" ? 0 : 1, {onEnter() {
                narrativeEpoch++; backlogAligned = false; backlogVisits.clear(); naninovelNames.clear();
                lastNaninovelVisit = ""; lastNativeSignature = "";
                events.endDialogue(); snapshotNeeded = true;
                send({type:"position_reset", reason:"load"});
            }});
        }
        // Playback resumes only after the framework has restored its services.
        const button = frameworkClass("Naninovel.UI", "ChoiceHandlerButton");
        hook(button, "Initialize", 1, {onEnter(args) {
            this.previous = scopes.get(this.threadId);
            this.scope = {text: ""}; this.key = args[0].toString();
            scopes.set(this.threadId, this.scope);
        }, onLeave() {
            if (this.previous) scopes.set(this.threadId, this.previous); else scopes.delete(this.threadId);
            events.choice(this.key, this.scope.text);
        }});
        const choices = frameworkClass("Naninovel.UI", "ChoiceHandlerPanel");
        hook(choices, "RemoveAllChoiceButtons", 0, {onEnter() { events.clearChoices(); }});
    }
    function subtitle(object) {
        return {text: string(field(field(object, "formattedText"), "<text>k__BackingField")),
                speaker: string(field(field(object, "speakerInfo"), "<Name>k__BackingField"))};
    }
    function installPixelCrushers() {
        for (const assembly of images.keys()) {
            if (!/Assembly-CSharp|PixelCrushers|DialogueSystem/i.test(assembly)) continue;
            const ns = "PixelCrushers.DialogueSystem";
            for (const name of ["AbstractDialogueUI", "StandardDialogueUI"]) {
                const klass = getClass(assembly, ns, name);
                // StandardDialogueUI overrides the base method without calling
                // it. Both are supported for old and new UI implementations.
                hook(klass, "ShowSubtitle", 1, {onEnter(args) {
                    try { const line = subtitle(args[1]); events.dialogue(line.text, line.speaker); }
                    catch (e) { report(e); }
                }});
                hook(klass, "ShowResponses", 3, {onEnter(args) {
                    try {
                        const line = subtitle(args[1]);
                        events.current = {text: cleanText(line.text), speaker: cleanText(line.speaker)};
                        events.clearChoices();
                        const responses = args[2];
                        if (responses.isNull()) return;
                        const count = Number(api.arrayLength(responses));
                        for (let i = 0; i < Math.min(count, 256); i++) {
                            const response = api.arrayAddress(responses, Process.pointerSize, i).readPointer();
                            events.choice(String(i), string(field(field(response, "formattedText"), "<text>k__BackingField")));
                        }
                    } catch (e) { report(e); }
                }});
                hook(klass, "HideResponses", 0, {onEnter() { events.clearChoices(); }});
                hook(klass, "Close", 0, {onLeave() {
                    events.endDialogue(); snapshotNeeded = true;
                }});
            }
        }
    }
    function installChat() {
        if (chatTypes) return;
        const get = name => getClass("Assembly-CSharp","NetorasePhone",name);
        const app = get("TextsApp"), controller = get("GameController"), widget = get("ValueAndLabel");
        if ([app,controller,widget].some(type => type.isNull()) ||
            method(app,"TextMessage",6).isNull() || method(app,"PreparePlayerChoice",1).isNull() ||
            method(controller,"get_PhoneManager",0).isNull()) return;
        const gameObject = getClass("UnityEngine.CoreModule","UnityEngine","GameObject");
        if (gameObject.isNull()) return;
        const findComponent = typeParameterMethod(gameObject,"GetComponent");
        if (findComponent.isNull()) return;
        chatTypes = {controller, widget, findComponent};
        const dirty = {onLeave() { snapshotNeeded = true; }};
        for (const [owner,name,count] of [[app,"AddTextToHistory",5],[app,"PreparePlayerChoice",1],
            [app,"PreparePlayerMessageWithText",1],[app,"HideChoices",0],
            [get("PhoneManager"),"OpenChat",1]]) {
            hook(owner,name,count,dirty);
        }
        hook(get("PhoneManager"),"CloseChats",0,{onLeave() { clearChat(); snapshotNeeded = true; }});
        hook(get("SaveManager"),"LoadSaveFile",2,{onEnter() { clearChat(true); snapshotNeeded = true; }});
    }
    function clearChat(reset = false) {
        if (reset) send({type:"position_reset",reason:"load"});
        else if (chatPage) send({type:"dialogue",screen_text:false,clear:true});
        if (reset || chatPage) chatEpoch++;
        chatPage = null;
        chatWidgets.clear();
    }
    function chatControl(object) {
        const legacy = field(object,"value");
        return legacy.isNull() ? field(object,"valueTmPro") : legacy;
    }
    function widgetSource(object) {
        return cleanText(originalText(object,string(invoke(object,"get_text"))));
    }
    function observeChat() {
        const owners = objects(chatTypes.controller);
        const controller = owners.find(visible) || nullPtr;
        const app = field(invoke(controller,"get_PhoneManager"),"currentlyOpenedChat");
        if (app.isNull() || !visible(app)) { clearChat(); return; }
        const controls = field(app,"Objects"), nameWidget = field(controls,"characterName");
        const character = field(app,"Character");
        const chatId = string(invoke(character,"get_name"));
        if (!chatId) { clearChat(); return; }
        const group = invoke(character,"get_IsGroupChat");
        const isGroup = !group.isNull() && api.unbox(group).readU8() !== 0;
        const contactName = widgetSource(nameWidget);
        const type = api.typeObject(runtimeDomain,api.classType(chatTypes.widget));
        const history = field(app,"Texts");
        const size = invoke(history,"get_Count");
        const count = size.isNull() ? 0 : api.unbox(size).readS32();
        const index = Memory.alloc(4);
        const item = history.isNull() ? nullPtr : method(api.objectClass(history),"get_Item",1);
        const labelFor = object => chatControl(call(chatTypes.findComponent,object,[type]));
        const root = "unity-chat/" + chatId + "/";
        let actor = isGroup ? "" : contactName, actorId = isGroup ? "" : "unity-chat:character/" + chatId;
        let actorWidget = isGroup ? nullPtr : nameWidget, last = null;
        chatWidgets.clear();
        const describeActor = () => {
            if (actor && actorId && !actorWidget.isNull()) chatWidgets.set(String(actorWidget),
                {scope:chatEpoch+":"+actorId,source:actor,role:"speaker",character_id:actorId});
        };
        describeActor();
        for (let i = Math.max(0,count-64); i < count; i++) {
            index.writeS32(i);
            const row = call(item,history,[index]);
            const saved = field(row,"savedText");
            const kind = fieldInt(saved,"type");
            if (kind !== 0 && kind !== 11) continue; // Script Text and InterlocutorChange.
            const object = field(row,"textObject");
            if (object.isNull()) continue;
            const widget = labelFor(object);
            const source = widgetSource(widget);
            if (!source) continue;
            if (kind === 11) {
                const contact = string(invoke(field(saved,"contact"),"get_name"));
                actor = source; actorId = contact ? "unity-chat:character/" + contact : "";
                actorWidget = widget;
                describeActor();
                continue;
            }
            const scene = string(invoke(field(row,"linkedScene"),"get_name"));
            const position = fieldInt(row,"dialogueIndex"), subposition = fieldInt(row,"simpleDialogueIndex");
            const node = root + JSON.stringify(scene && position >= 0 ?
                [scene,position,subposition,fieldInt(row,"globalMessageIndex")] : ["history",i]);
            const sent = fieldAddress(saved,"sent");
            const outgoing = !sent.isNull() && sent.readU8() !== 0;
            const speaker = outgoing ? "Player" : actor;
            const character_id = outgoing ? "unity-chat:player" : actorId;
            chatWidgets.set(String(widget),{scope:chatEpoch+":"+node,source,role:"dialogue",binding:{node_id:node}});
            last = {node,source,speaker,character_id};
        }
        const replies = ["playerChoice1","playerChoice2"].map(name => chatControl(field(controls,name)));
        const caption = object => !object.isNull() && visible(object) ? widgetSource(object) : "";
        let choices = replies.map(caption);
        if (!choices.some(Boolean)) {
            const message = chatControl(field(controls,"playerMessage"));
            choices = [caption(message)];
            replies[0] = message;
        }
        if (!choices.some(Boolean)) choices = [];
        if (!last && !choices.length) { clearChat(); return; }
        const node = last?.node || root + "reply/" + string(invoke(controller,"get_CurrentDialogueLocation"));
        const key = JSON.stringify([node,last?.source,last?.speaker,choices]);
        if (chatPage?.key !== key) {
            const visit = "chat/" + ++chatVisit;
            events.endDialogue();
            chatPage = {key,visit};
            send({type:"dialogue",visit,node_id:node,menu_id:choices.length ? node : "",
                  text:last?.source || "",speaker:last?.speaker || "",character_id:last?.character_id || "",
                  choices,screen_text:false});
        }
        choices.forEach((source,choice_index) => {
            if (source) chatWidgets.set(String(replies[choice_index]),{scope:chatPage.visit,source,role:"choice",
                binding:{menu_id:node,choice_index}});
        });
    }
    const visit = new NativeCallback(assembly => {
        const image = api.image(assembly);
        if (image.isNull()) return;
        images.set(api.imageName(image).readUtf8String().replace(/\.dll$/i, ""), image);
    }, "void", ["pointer", "pointer"]);
    const visitDomain = new NativeCallback(domain => {
        // Players may load scripts into a child AppDomain. Compiling the
        // same method in the root domain produces a different JIT address.
        if (!runtimeDomain || !domain.equals(api.domain())) runtimeDomain = domain;
    }, "void", ["pointer", "pointer"]);
    function discover(managedThread = false) {
        if (discovering) return;
        discovering = true;
        let thread = null;
        try {
            if (!api) {
                const module = Process.findModuleByName("mono-2.0-bdwgc.dll") || Process.findModuleByName("mono.dll");
                if (!module) return;
                if (!["x64", "ia32"].includes(Process.arch)) throw new Error("Unsupported Unity Mono architecture: " + Process.arch);
                // Unity 5's conservative GC does not support this player's
                // foreign timer thread. Discover on the attached engine thread
                // when it invokes a render callback, with an entry-only probe.
                if (module.name.toLowerCase() === 'mono.dll' && !managedThread) {
                    if (!legacyEntry) {
                        let next = 0;
                        const methodName = new NativeFunction(module.getExportByName('mono_method_get_name'), 'pointer', ['pointer']);
                        const methodClass = new NativeFunction(module.getExportByName('mono_method_get_class'), 'pointer', ['pointer']);
                        const className = new NativeFunction(module.getExportByName('mono_class_get_name'), 'pointer', ['pointer']);
                        legacyEntry = Interceptor.attach(module.getExportByName('mono_runtime_invoke'), function (args) {
                            if (discovering || Date.now() < next || args[0].isNull()) return;
                            const name = methodName(args[0]).readUtf8String();
                            const canvas = name === 'SendWillRenderCanvases' ||
                                (name === 'OnWillRenderObject' && className(methodClass(args[0])).readUtf8String() === 'UIDrawCall');
                            if (!canvas) return;
                            next = Date.now() + 1000;
                            discover(true);
                        });
                        unityNativeResources.push(legacyEntry);
                    }
                    return;
                }
                connect(module);
            }
            if (monoModule.name.toLowerCase() === 'mono.dll' && !managedThread) return;
            const legacy = monoModule.name.toLowerCase() === 'mono.dll';
            // Legacy discovery already runs on the real Canvas engine thread.
            // Keep its actual AppDomain; changing that thread to an arbitrary
            // child domain can execute Unity initialization in the wrong VM.
            const domain = legacy ? api.currentDomain() : api.domain();
            if (domain.isNull()) return;
            runtimeDomain = domain;
            if (!legacy) api.domains(visitDomain, nullPtr);
            if (textDomain && !runtimeDomain.equals(textDomain)) {
                events.endDialogue(); renderedBatches.clear(); snapshotNeeded = true;
                clearObjectSets(); hookedTextTypes.clear();
                clearChat(); chatTypes = null;
                advPage = advFrame = advLayout = advControls = null;
                toolkitAttached = false;
                if (renderSlot) renderSlot.add(2 * Process.pointerSize).writePointer(nullPtr);
            }
            textDomain = runtimeDomain;
            if (!managedThread) thread = api.attach(runtimeDomain);
            if (!legacy) api.setDomain(runtimeDomain, 0);
            api.assemblies(visit, nullPtr);
            const found = legacy ? (!getClass('UnityEngine.UI', 'UnityEngine.UI', 'Text').isNull() || !frameworkClass('', 'UILabel').isNull()) :
                          [installText("Unity.TextMeshPro", "TMPro", "TMP_Text"),
                           installText("UnityEngine.UI", "UnityEngine.UI", "Text"),
                           installText("UnityEngine.TextRenderingModule", "UnityEngine", "TextMesh")].some(Boolean);
            if (!legacy) { installNaninovel(); installPixelCrushers(); installChat(); installToolkit(); }
            installRenderer();
            installAdvReader();
            if ((found || toolkitAttached) && !hooked) {
                loaded = hooked = true;
                send({type: "hook_ready"});
            }
            if (legacyEntry && hooked && advLayout) {
                legacyEntry.detach();
                legacyEntry = null;
            }
            if (!hooked && ++attempts === 60) {
                loaded = true; report("No supported Unity text component was found");
            }
        } catch (e) { report(e); }
        finally {
            if (thread && !thread.isNull()) api.detach(thread);
            discovering = false;
        }
    }
    const timer = setInterval(discover, 1000);
    rpc.exports = {status() { return {loaded, hooked, error, hooks: installed.size,
                                    domain: String(runtimeDomain), hookNames, snapshots, screenMembership}; },
                   snapshot() {
                       for (const entry of objectSets.values()) entry.nextDiscovery = 0;
                       snapshotNeeded = true;
                   },
                   configureprefetch(count) { prefetchLimit = prefetchCount(count); },
                   presentation(message) {
                       if (!presentation) throw new Error("Unity presentation is unavailable");
                       presentation.enqueue(message);
                   },
                   async shutdown() {
                       clearInterval(timer);
                       try { await presentation?.shutdown(); }
                       finally { stopped = true; clearObjectSets(); }
                   }};
    discover();
}

function prefetchCount(value) {
    return Number.isSafeInteger(value) ? Math.max(0,Math.min(200,value)) : 0;
}

function advPosition(script, line) {
    return {location:{script, line, inline:0}, node_id:script + "/" + line};
}

function advCharacter(name) {
    return name ? "adv:" + name : "";
}

function advPrefetch(read, count, start, limit, script, debug) {
    const rows = [];
    const presentation = /^\*\*\*(?:(?:BGround(?:3D)?|EVCG|BGM|SE|SELoop|LoopCV|MonoCV)_[^*]+|TxT_[SML]|ST\d{2}(?:_\d{2}){5})$/;
    const cameraAndEffects = /^\*\*\*(?:Cinema_(?:\d{4}|END)|Face0[12]_\d{2}_\d{2}|Fade(?:In|Out)(?:Black|White)|Flash)$/;
    const labelsAndLog = /^\*\*\*(?:Label_[^*]+|LogClear)$/;
    const divider = /^-{3,}[. …]*$/;
    const reserved = /---|\*\*\*/;
    // LineLoad skips blank rows and commands before each group of up to
    // three text rows. A name is a separate row before an opening quote.
    let index = start;
    const end = Math.min(count, start + 4096);
    while (index + 1 < end && rows.length < prefetchCount(limit)) {
        const value = read(index);
        const command = value.trim();
        if (!value || divider.test(command) || cameraAndEffects.test(command) ||
            (!command.includes("---") && (presentation.test(command) || labelsAndLog.test(command)))) {
            index++;
            continue;
        }
        if (reserved.test(value)) break;
        let name = "";
        if (read(index + 1).includes("『")) {
            name = value;
            if (!debug && name.includes("CH")) {
                const voice = name.indexOf("C");
                if (voice < 1) break;
                name = name.slice(0, voice - 1);
            }
            index++;
        }
        const first = index, lines = [];
        while (index < end && read(index)) {
            const line = read(index);
            // Once LineLoad selects a body, punctuation on its continuation
            // lines is displayed verbatim until the next empty separator.
            if (lines.length === 3 || /\*\*\*|^---(?:QS|AS[123G])$/.test(line)) return rows;
            lines.push(line);
            index++;
        }
        if (index === end) break;
        const source = cleanText(lines.join("\n")), who = cleanText(name);
        if (!source) break;
        rows.push({source, who, character_id:advCharacter(who), ...advPosition(script, first)});
    }
    return rows;
}

function naninovelNodeId(location) {
    return "naninovel/" + JSON.stringify([location.script,location.line,location.inline]);
}

function linearNaninovelPrefetch(location, limit, read) {
    const rows = [];
    let line = location.line;
    for (let offset = 1; offset <= prefetchCount(limit); offset++) {
        const row = read(offset), next = row?.location;
        if (!row?.source || !next || next.script !== location.script || next.inline !== 0 || next.line <= line) break;
        rows.push({...row,node_id:naninovelNodeId(next)});
        line = next.line;
    }
    return rows;
}

if (typeof module !== "undefined") module.exports = {...require("./UnityTextEvents.js"),linearNaninovelPrefetch};
else startUnityBridge();
