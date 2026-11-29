"use strict";

function createUnityPresentation({api, nullPtr, method, call, invoke, string, getClass, typeObject, allocate,
                                  newString, findStringMethod, visibleTextObjects, role,
                                  firstArrayString = () => "", invokeValue = invoke,
                                  readFontNames = font => invoke(font,"get_fontNames"),
                                  isLive = object => !object.isNull(), canApply = isLive,
                                  initializePathFont = (type,font,path) =>
                                      call(method(type,"Internal_CreateFontFromPath",2),nullPtr,[font,newString(path)],true),
                                  createDynamicFont, describe = () => null, meshFontRenderer, isMeshLive = isLive, writeToolkitLabel,
                                  toolkitSourceFont, prepareToolkitFont, clearToolkitFont, toolkitTranslationFits,
                                  snapshotMetadata = () => ({}),
                                  onUnavailable = () => {}}) {
    const presentationQueue = [], presentationUnits = new Map();
    let embedded = false, presentationSerial = 0, presentationVersion = 0, presentationSignature = "", writing = false;
    function originalText(object, value) {
        const unit = presentationUnits.get(object.toString());
        return unit && value === unit.applied && api.target(unit.handle).equals(object) ? unit.raw : value;
    }
    function userInput(object) {
        const search = method(api.objectClass(object), "GetComponentInParent", 1);
        if (search.isNull()) return false;
        for (const [assembly, namespace, name] of [["UnityEngine.UI","UnityEngine.UI","InputField"],
                                                  ["Unity.TextMeshPro","TMPro","TMP_InputField"]]) {
            const klass = getClass(assembly, namespace, name);
            if (klass.isNull()) continue;
            const type = typeObject(klass);
            const input = call(search, object, [type]);
            if (!input.isNull() && invoke(input,"get_textComponent").equals(object)) return true;
        }
        return false;
    }
    function setProperty(object, name, value) {
        const target = method(api.objectClass(object), "set_" + name, 1);
        if (target.isNull()) throw new Error("Unity text property cannot be changed: " + name);
        const previous = writing;
        writing = true;
        try { call(target, object, [value], true); }
        finally { writing = previous; }
    }
    function setText(object, value, unit) {
        if (!unit.usesToolkitLabel) {
            setProperty(object, "text", newString(value));
            return;
        }
        const previous=writing;
        writing=true;
        try {writeToolkitLabel(object,newString(value));}
        finally {writing=previous;}
    }
    function clearFont(object, unit, restore) {
        if (unit.usesToolkitLabel) clearToolkitFont(object,unit,restore);
        const live = unit.usesMeshFontMaterial ? isMeshLive : isLive;
        if (unit.meshMaterial) {
            const state = unit.meshMaterial, renderer = api.target(state.renderer);
            if (live(renderer)) restore(() => {
                const current = invoke(renderer,"get_sharedMaterial");
                const original = api.target(state.original);
                if (current.equals(api.target(state.applied)) && !original.isNull())
                    setProperty(renderer,"sharedMaterial",original);
            });
            for (const handle of Object.values(state)) api.release(handle);
            unit.meshMaterial = null;
        }
        if (unit.font && unit.appliedFont && live(object)) restore(() => {
            const current = invoke(object,"get_"+unit.fontProperty);
            const original = api.target(unit.font);
            if (current.equals(api.target(unit.appliedFont)) && !original.isNull())
                setProperty(object,unit.fontProperty,original);
        });
        if (unit.font) api.release(unit.font);
        if (unit.appliedFont) api.release(unit.appliedFont);
        unit.font = unit.appliedFont = null;
        for (const handle of unit.createdFonts || []) {
            const font = api.target(handle);
            if (!font.isNull()) restore(() => call(method(getClass("UnityEngine.CoreModule","UnityEngine","Object"),"Destroy",1),nullPtr,[font]));
            api.release(handle);
        }
        unit.createdFonts = [];
    }
    function originalFont(object, unit) {
        if (unit.usesToolkitLabel) return toolkitSourceFont(object,unit);
        const current = invoke(object,"get_"+unit.fontProperty);
        return unit.font && unit.appliedFont && current.equals(api.target(unit.appliedFont))
            ? api.target(unit.font) : current;
    }
    function fontMetadata(original, property) {
        if (original.isNull()) return null;
        const kind = api.className(api.objectClass(original)).readUtf8String();
        const font = property === "ambigiousFont" && kind === "UIFont" ? invoke(original,"get_dynamicFont") : original;
        if (font.isNull()) return null;
        const face = kind.includes("TMP_FontAsset") || kind === "FontAsset" ? invoke(font,"get_faceInfo") : nullPtr;
        const family = (face.isNull() ? firstArrayString(readFontNames(font))
            : string(invokeValue(face,"get_familyName"))).trim();
        if (!family) return null;
        const style = face.isNull() ? "" : string(invokeValue(face,"get_styleName")).trim();
        return {font:{id:"unity:"+family+(style ? "/"+style : ""),family,...(style ? {style} : {})}};
    }
    function restoreUnit(unit, keepUnit = false) {
        const object = api.target(unit.handle);
        let failure;
        const restore = fn => {
            try { fn(); }
            catch (error) { failure ??= error; }
        };
        try {
            if ((unit.usesMeshFontMaterial ? isMeshLive : isLive)(object)) {
                restore(() => {
                    if (string(invoke(object,"get_text")) === unit.applied) setText(object, unit.raw, unit);
                });
                if (unit.layout) {
                    const layout = unit.layout;
                    restore(() => {
                        const current=invoke(object,"get_fontSize");
                        if (current.isNull()) return;
                        const size=layout.tmp?api.unbox(current).readFloat():api.unbox(current).readS32();
                        if (Math.abs(size-layout.applied)<0.01) setTextSize(object,layout.size,layout.tmp);
                    });
                    if (layout.automatic) restore(() => setProperty(object,layout.autoProperty,scalar(1,false,true)));
                }
                if (unit.reveal) restore(() => {
                    const {property, original, applied} = unit.reveal;
                    const value = invoke(object,"get_"+property);
                    if (!value.isNull() && api.unbox(value).readS32() === applied)
                        setProperty(object,property,scalar(original));
                });
            }
        } finally {
            clearFont(object,unit,restore);
            if (keepUnit) {
                unit.applied = unit.layout = unit.reveal = unit.fontKey = undefined;
            } else api.release(unit.handle);
        }
        if (failure) throw failure;
    }
    function restorePresentation() {
        let failure;
        for (const unit of presentationUnits.values()) {
            try { restoreUnit(unit); }
            catch (error) { failure ??= error; }
        }
        presentationUnits.clear(); presentationSignature = "";
        if (failure) throw failure;
    }
    function presentationSnapshot() {
        const visibleIds = new Set(), units = [];
        for (const object of visibleTextObjects()) {
            const descriptor = describe(object);
            if (descriptor?.fontProperty !== "ambigiousFont" && userInput(object)) continue;
            const id = object.toString(), actual = string(invoke(object, "get_text"));
            if (visibleIds.has(id)) continue;
            let unit = presentationUnits.get(id);
            const fontProperty = descriptor?.fontProperty || "font";
            const font = originalFont(object,unit?.fontProperty === fontProperty ? unit : {fontProperty,usesToolkitLabel:descriptor?.usesToolkitLabel});
            if (unit && (!api.target(unit.handle).equals(object) || unit.scope !== descriptor?.scope ||
                    unit.fontProperty !== fontProperty || unit.observedFont !== String(font) ||
                    (actual !== unit.raw && actual !== unit.applied))) {
                presentationUnits.delete(id);
                restoreUnit(unit);
                unit = null;
            }
            if (!unit) {
                const raw = string(invoke(object,"get_text"));
                const source = descriptor?.source || cleanText(raw);
                if (!source) continue;
                unit = {handle:api.weak(object, 0), raw, source, revision:++presentationSerial,
                        scope:descriptor?.scope, revealProperty:descriptor?.revealProperty,
                        usesMeshFontMaterial:descriptor?.usesMeshFontMaterial, usesToolkitLabel:descriptor?.usesToolkitLabel,
                        fontProperty,observedFont:String(font),typography:fontMetadata(font,fontProperty)};
                presentationUnits.set(id, unit);
            }
            visibleIds.add(id);
            const binding = descriptor?.binding, characterId = descriptor?.character_id;
            units.push({id, source:unit.source, revision:unit.revision, role:descriptor?.role || role(unit.source),
                        ...(unit.typography ? {typography:unit.typography} : {}),
                        ...(binding ? {binding} : {}), ...(characterId ? {character_id:characterId} : {})});
        }
        for (const [id,unit] of presentationUnits) {
            if (!visibleIds.has(id)) {presentationUnits.delete(id); restoreUnit(unit);}
        }
        const metadata = snapshotMetadata();
        const signature = JSON.stringify([units,metadata]);
        if (signature !== presentationSignature) {
            presentationSignature = signature;
            send({type:"presentation_snapshot",version:++presentationVersion,units,...metadata});
        }
    }
    function richTranslation(raw, translated) {
        const tags = /<[^>]*>/g;
        const length = raw.replace(tags, "").length;
        let last = 0, consumed = 0, position = 0, output = "", match;
        while ((match = tags.exec(raw))) {
            consumed += match.index - last;
            const end = Math.floor(translated.length * consumed / Math.max(1,length));
            output += translated.slice(position,end) + match[0];
            position = end; last = tags.lastIndex;
        }
        return output + translated.slice(position);
    }
    function scalar(value, floating=false, boolean=false) {
        const result=Memory.alloc(boolean?1:4);
        if (boolean) result.writeU8(value?1:0);
        else if (floating) result.writeFloat(value);
        else result.writeS32(value);
        return result;
    }
    function setTextSize(object,size,tmp) {setProperty(object,"fontSize",scalar(size,tmp));}
    function fitTranslation(object,unit,value) {
        if (unit.usesToolkitLabel && !toolkitTranslationFits(object,value)) {
            throw Error("Unity UI Toolkit translation does not fit the label");
        }
        const bounds=invoke(invoke(object,"get_rectTransform"),"get_rect");
        if (bounds.isNull()) {setText(object,value,unit);unit.applied=value;return true;}
        const rect=api.unbox(bounds);
        if (!unit.layout) {
            const font=invoke(object,"get_font");
            const tmp=!font.isNull() && api.className(api.objectClass(font)).readUtf8String().includes("TMP_FontAsset");
            const size=invoke(object,"get_fontSize");
            if (size.isNull()) {setText(object,value,unit);unit.applied=value;return true;}
            const autoProperty=tmp?"enableAutoSizing":"resizeTextForBestFit";
            const automatic=invoke(object,"get_"+autoProperty);
            unit.layout={tmp,size:tmp?api.unbox(size).readFloat():api.unbox(size).readS32(),
                autoProperty,
                automatic:!automatic.isNull() && api.unbox(automatic).readU8()!==0};
        }
        const layout=unit.layout;
        const current=api.unbox(invoke(object,"get_fontSize"));
        const size=layout.tmp?current.readFloat():current.readS32();
        // A game can change its intended size while our translation is shown.
        if (layout.applied !== undefined && Math.abs(size-layout.applied)>0.01) layout.size=size;
        layout.width=rect.add(8).readFloat();layout.height=rect.add(12).readFloat();
        if (layout.automatic) setProperty(object,layout.autoProperty,scalar(0,false,true));
        setTextSize(object,layout.size,layout.tmp);
        setText(object,value,unit);
        unit.applied=value;
        layout.applied=layout.size;
        if (!(layout.width>0 && layout.height>0)) return true;
        const wrapping=layout.tmp?invoke(object,"get_enableWordWrapping"):nullPtr;
        const checkWidth=!wrapping.isNull() && api.unbox(wrapping).readU8()===0;
        function fits() {
            if (layout.tmp) {
                const preferred=call(method(api.objectClass(object),"GetPreferredValues",3),object,
                    [newString(value),scalar(layout.width,true),scalar(32767,true)],true);
                const dimensions=api.unbox(preferred);
                // Some TMP versions report unwrapped width even when the measured height wraps.
                return dimensions.add(4).readFloat()<=layout.height+0.5 &&
                    (!checkWidth || dimensions.readFloat()<=layout.width+0.5);
            }
            const height=api.unbox(invoke(object,"get_preferredHeight")).readFloat();
            const overflow=invoke(object,"get_horizontalOverflow");
            return height<=layout.height+0.5 && (overflow.isNull() || api.unbox(overflow).readS32()===0 ||
                api.unbox(invoke(object,"get_preferredWidth")).readFloat()<=layout.width+0.5);
        }
        if (fits()) return true;
        let low=Math.min(8,layout.size),high=layout.size;
        for (let step=0;step<9;step++) {
            const size=(low+high)/2;
            setTextSize(object,layout.tmp?size:Math.floor(size),layout.tmp);
            if (fits()) low=size;else high=size;
        }
        layout.applied=layout.tmp?low:Math.floor(low);
        setTextSize(object,layout.applied,layout.tmp);
        return fits();
    }
    function refitPresentation() {
        if (!embedded) return;
        let changed = false;
        for (const [id,unit] of presentationUnits) {
            if (unit.usesToolkitLabel && unit.applied !== undefined) {
                const object=api.target(unit.handle);
                if (!isLive(object) || !canApply(object) || unit.scope !== describe(object)?.scope) {
                    presentationUnits.delete(id);
                    restoreUnit(unit);
                }
                continue;
            }
            if (!unit.layout || unit.applied === undefined) continue;
            const object=api.target(unit.handle);
            if (!isLive(object) || string(invoke(object,"get_text")) !== unit.applied) continue;
            const bounds=invoke(invoke(object,"get_rectTransform"),"get_rect");
            if (bounds.isNull()) continue;
            const rect=api.unbox(bounds),current=api.unbox(invoke(object,"get_fontSize"));
            const size=unit.layout.tmp?current.readFloat():current.readS32();
            if (Math.abs(rect.add(8).readFloat()-unit.layout.width)>0.01 ||
                Math.abs(rect.add(12).readFloat()-unit.layout.height)>0.01 ||
                Math.abs(size-unit.layout.applied)>0.01) {
                if (!fitTranslation(object,unit,unit.applied)) {
                    restoreUnit(unit,true);
                    unit.revision = ++presentationSerial;
                    if (unit.scope) onUnavailable(unit.scope);
                    changed = true;
                }
            }
        }
        if (changed) presentationSnapshot();
    }
    function presentationFont(object, unit, value, fonts, adapted) {
        if (unit.usesToolkitLabel) {
            // Retire previous temporary Unity assets before selecting a new face.
            const key=JSON.stringify([fonts[0]||null,adapted,value]);
            if (unit.fontKey!==key) {
                clearFont(object,unit,operation=>operation());
                prepareToolkitFont(object,unit,value,fonts,adapted);
                unit.fontKey=key;
            }
            return;
        }
        const key = JSON.stringify([fonts[0] || null,adapted,value]);
        if (unit.fontKey === key) return;
        clearFont(object,unit,operation => operation());
        const original = invoke(object,"get_"+unit.fontProperty);
        unit.fontKey = key;
        if (original.isNull() || !fonts.length) return;
        const bitmap = unit.fontProperty === "ambigiousFont" && api.className(api.objectClass(original)).readUtf8String() === "UIFont";
        const glyphFont = bitmap ? invoke(original,"get_dynamicFont") : original;
        const has = glyphFont.isNull() ? nullPtr : method(api.objectClass(glyphFont),"HasCharacter",1);
        if (has.isNull() && !bitmap && !adapted) return;
        let missing = has.isNull();
        for (const char of value) {
            if (missing) break;
            if (/\s/u.test(char)) continue;
            const argument = Memory.alloc(4); argument.writeU32(char.codePointAt(0));
            const result = call(has,glyphFont,[argument]);
            if (!result.isNull() && api.unbox(result).readU8() === 0) {missing = true;break;}
        }
        if (!missing && !adapted) return;
        const klass = getClass("UnityEngine.TextRenderingModule","UnityEngine","Font");
        const tmp = api.className(api.objectClass(original)).readUtf8String().indexOf("TMP_FontAsset") >= 0;
        let dynamic = nullPtr;
        if (!tmp) {
            if (createDynamicFont) dynamic = createDynamicFont(klass,fonts[0].family);
            else {
                const target = findStringMethod(klass,"CreateDynamicFontFromOSFont",2);
                if (!target.isNull()) dynamic = call(target,nullPtr,[newString(fonts[0].family),scalar(24)],true);
            }
        } else if (!klass.isNull()) {
            dynamic = allocate(klass);
            if (!dynamic.isNull()) {
                try { initializePathFont(klass,dynamic,fonts[0].path); }
                catch (error) {
                    call(method(getClass("UnityEngine.CoreModule","UnityEngine","Object"),"Destroy",1),nullPtr,[dynamic]);
                    if (!createDynamicFont) throw error;
                    dynamic = createDynamicFont(klass,fonts[0].family);
                }
            }
        }
        if (dynamic.isNull()) throw new Error("Unity could not load the translation font");
        if (!unit.createdFonts) unit.createdFonts = [];
        unit.createdFonts.push(api.retain(dynamic,0));
        let replacement = dynamic;
        if (tmp) {
            replacement = call(method(api.objectClass(original),"CreateFontAsset",1),nullPtr,[dynamic]);
            if (replacement.isNull()) throw new Error("Unity could not create the translation font atlas");
            unit.createdFonts.push(api.retain(replacement,0));
            const target = findStringMethod(api.objectClass(replacement), "TryAddCharacters", 2);
            if (!target.isNull()) {
                const result = call(target, replacement, [newString(cleanText(value)), scalar(0, false, true)], true);
                if (result.isNull() || api.unbox(result).readU8() === 0)
                    throw new Error("Unity could not load the required translation glyphs");
            }
        }
        if (!replacement.isNull()) {
            if (unit.usesMeshFontMaterial) {
                const renderer = meshFontRenderer(object);
                const material = invoke(replacement,"get_material");
                if (renderer.isNull() || material.isNull()) throw Error("Unity TextMesh has no shared font material");
                unit.meshMaterial = {renderer:api.weak(renderer,0),
                    original:api.retain(invoke(renderer,"get_sharedMaterial"),0),applied:api.weak(material,0)};
                setProperty(renderer,"sharedMaterial",material);
            }
            if (!unit.font) unit.font = api.retain(original,0);
            setProperty(object,unit.fontProperty,replacement);
            if (unit.appliedFont) api.release(unit.appliedFont);
            unit.appliedFont = api.weak(replacement,0);
        }
    }
    function processPresentation() {
        while (presentationQueue.length) {
            const message = presentationQueue.shift();
            let failure = "";
            const applied = [];
            try {
                if (message.action === "mode") {
                    embedded = message.mode === "embedded";
                    presentationSignature = "";
                    if (!embedded) {
                        restorePresentation();
                        send({type:"presentation_snapshot",version:++presentationVersion,units:[]});
                    } else presentationSnapshot();
                } else if (message.action === "snapshot") {
                    presentationSignature = ""; presentationSnapshot();
                } else if (message.action === "clear" || message.action === "invalidate_ui") {
                    restorePresentation(); presentationSnapshot();
                } else if (message.action === "apply" && embedded) {
                    for (const update of message.units) {
                        const unit = presentationUnits.get(update.id);
                        if (!unit || unit.source !== update.source || unit.revision !== update.revision) continue;
                        const object = api.target(unit.handle);
                        if (!isLive(object) || !canApply(object) || unit.scope !== describe(object)?.scope) continue;
                        if (String(originalFont(object,unit)) !== unit.observedFont) continue;
                        const actual = string(invoke(object,"get_text"));
                        if (actual !== unit.raw && actual !== unit.applied) continue;
                        const value = richTranslation(unit.raw,update.translation);
                        try {
                            presentationFont(object,unit,cleanText(value),update.fallback_fonts || [],update.font_adapted === true);
                            if (unit.revealProperty && !unit.reveal) {
                                const property = unit.revealProperty;
                                const raw = invoke(object,"get_"+property);
                                if (!raw.isNull()) {
                                    const applied = property === "LengthOfView" ? -1 : 2147483647;
                                    const original = api.unbox(raw).readS32();
                                    setProperty(object,property,scalar(applied));
                                    unit.reveal = {property,original,applied};
                                }
                            }
                            if (!fitTranslation(object,unit,value)) {
                                restoreUnit(unit,true);
                                if (unit.scope) onUnavailable(unit.scope);
                                continue;
                            }
                            applied.push(update.id);
                        } catch (error) {
                            if (!unit.scope && !unit.usesMeshFontMaterial) throw error;
                            presentationUnits.delete(update.id);
                            if (unit.scope) onUnavailable(unit.scope);
                            restoreUnit(unit);
                            failure = String(error);
                        }
                    }
                }
            } catch (error) {failure = String(error);}
            send({type:"presentation_result",request_id:message.request_id,error:failure,
                  mode:embedded ? "embedded" : "overlay", applied_unit_ids:applied});
            if (message.finish) message.finish(failure);
        }
    }
    return {
        get embedded() { return embedded; },
        get writing() { return writing; },
        get pending() { return presentationQueue.length > 0; },
        enqueue(message) { presentationQueue.push(message); },
        originalText,
        snapshot: presentationSnapshot,
        process: processPresentation,
        refit: refitPresentation,
        shutdown() {
            if (!presentationUnits.size) {
                presentationQueue.length = 0;
                return;
            }
            return new Promise((resolve, reject) => {
                const timeout = setTimeout(() => reject(new Error("Unity main thread did not restore its text")), 4000);
                presentationQueue.push({action:"mode", mode:"overlay", finish:error => {
                    clearTimeout(timeout);
                    setImmediate(() => error ? reject(new Error(error)) : resolve());
                }});
            });
        }
    };
}
