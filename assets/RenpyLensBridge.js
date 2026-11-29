/*:
 * @plugindesc RenpyLens runtime text bridge for RPG Maker MV/MZ.
 * @author RenpyLens
 * @param socketPort
 * @type number
 * @default 19876
 * @param sessionId
 * @type string
 * @default
 * @param prefetchLimit
 * @type number
 * @default 19
 * @help This file is installed and removed automatically by RenpyLens.
 */

(function() {
    "use strict";

    // BEGIN GAME EXTENSION LOADER
// Public RPG Maker MV/MZ game extension lifecycle, embedded into the bridge.
function createGameExtensions(send) {
    // BEGIN GENERATED GAME TOOLS THEME
    var gameToolsUI = {"styles":{"button":"height:32px;padding:0 9px;border:1px solid rgba(255,255,255,0.400);border-radius:5px;background:rgba(55,55,60,0.859);color:#ffffff;font:bold 14px sans-serif;text-shadow:0 1px 1px #000;cursor:pointer;appearance:none;-webkit-appearance:none;box-sizing:border-box;white-space:nowrap;flex:0 0 auto;min-width:0;width:auto;box-shadow:0 1px 4px rgba(0,0,0,.4)","menu":"height:32px;padding:0 9px;border:1px solid rgba(255,255,255,0.400);border-radius:5px;background:rgba(55,55,60,0.859);color:#ffffff;font:bold 14px sans-serif;text-shadow:0 1px 1px #000;cursor:pointer;appearance:none;-webkit-appearance:none;box-sizing:border-box;white-space:nowrap;flex:0 0 auto;background:#37373c;border-color:#aaaaaa","panel":"position:absolute;left:0;display:none;flex-direction:column;align-items:stretch;top:38px;gap:6px;padding:8px;border-radius:6px;background:rgba(30,30,36,0.961);box-sizing:border-box;max-width:100vw;overflow:auto","sliderPanel":"position:relative;margin-top:4px;display:none;width:100%;height:34px;padding:6px 9px;border:1px solid rgba(255,255,255,0.349);border-radius:5px;background:rgba(38,38,44,0.961);box-shadow:0 2px 7px rgba(0,0,0,.45);box-sizing:border-box;z-index:2147483647","range":"display:block;width:100%;height:20px;margin:0;padding:0;cursor:pointer;accent-color:#2aad70","toast":"position:absolute;top:0;right:calc(100% + 6px);z-index:2147483647;white-space:nowrap;padding:8px 12px;border-radius:5px;background:rgba(0,0,0,0.800);color:#ffffff;font:16px sans-serif;pointer-events:none;opacity:0;transition:opacity 0.15s ease"},"colors":{"foreground":"#ffffff","muted":"#bfc0c4","button":"rgba(55,55,60,0.859)","border":"rgba(255,255,255,0.400)","menu":"#37373c","menu_hover":"#484850","menu_pressed":"#29292f","menu_border":"#aaaaaa","panel":"rgba(30,30,36,0.961)","slider_panel":"rgba(38,38,44,0.961)","slider_border":"rgba(255,255,255,0.349)","active":"rgba(34,139,86,0.922)","hover":"rgba(81,81,89,0.933)","pressed":"rgba(41,41,47,0.910)","active_hover":"rgba(41,164,104,0.961)","active_pressed":"rgba(25,113,68,0.961)","hover_border":"rgba(255,255,255,0.678)","accent":"#2aad70","track":"#69696f","thumb":"#2aad70","toast":"rgba(0,0,0,0.800)","error":"#ffb3ba"},"metrics":{"button_height":32,"button_radius":5,"button_padding":9,"font_size":14,"panel_radius":6,"panel_padding":8,"panel_min_width":166,"row_gap":6,"inset":10,"slider_height":20,"slider_track_height":4,"slider_thumb_size":14,"slider_panel_height":34,"toast_font_size":16,"toast_padding_x":12,"toast_padding_y":8,"toast_gap":6,"disabled_opacity":0.45},"behavior":{"idle_opacity":0.35,"fade_duration":0.15,"collapse_delay":0.6,"drag_threshold":5,"toast_duration":1.6},"disclosure":{"open":"\u25b2","closed":"\u25bc"}};
    // END GENERATED GAME TOOLS THEME
    var entries = Object.create(null), retired = Object.create(null);
    function scope(emit) {
        var releases = [], active = true;
        var context = {
            theme: gameToolsUI,
            emit: emit,
            defer: function(release) { releases.push(release); return release; },
            replace: function(target, name, implementation) {
                var original = target[name];
                function wrapper() {
                    return (active ? implementation : original).apply(this, arguments);
                }
                target[name] = wrapper;
                context.defer(function() { if (target[name] === wrapper) target[name] = original; });
                return wrapper;
            },
            listen: function(target, name, listener, capture) {
                target.addEventListener(name, listener, capture);
                context.defer(function() { target.removeEventListener(name, listener, capture); });
            },
            scope: function() { var child = scope(emit); context.defer(child.close); return child; },
            close: function() {
                if (!active) return;
                active = false;
                var errors = [];
                releases.reverse().forEach(function(release) { try { release(); } catch (error) { errors.push(String(error)); } });
                releases = [];
                if (errors.length) throw new Error(errors.join("; "));
            }
        };
        return context;
    }
    function unload(handle) {
        var entry = entries[handle];
        retired[handle] = true;
        if (!entry) return null;
        var result;
        try { result = entry.plugin ? entry.plugin.close() : null; }
        finally { entry.context.close(); }
        delete entries[handle];
        return result;
    }
    return {
        close: function() {
            var errors = [];
            Object.keys(entries).forEach(function(handle) {
                try { unload(handle); } catch (error) { errors.push(String(error)); }
            });
            if (errors.length) throw new Error(errors.join("; "));
        },
        handle: function(message, sessionId) {
            if (String(message.session_id || "") !== sessionId) return;
            var handle = String(message.handle), result = null, failure = null;
            try {
                if (Date.now() / 1000 > Number(message.expires_at)) throw new Error("Game extension request expired");
                var entry = entries[handle];
                if (message.operation === "load") {
                    if (entry || retired[handle]) throw new Error("Game extension generation already used");
                    var path = require("path"), fs = require("fs");
                    var root = path.resolve(message.root), filename = path.resolve(root, message.entry);
                    if (filename.indexOf(root + path.sep) !== 0) throw new Error("Invalid game extension entry");
                    // NW.js has separate Node and renderer globals. Compile
                    // every local module in the renderer, with a generation's
                    // own cache, so engine globals and edited helpers work.
                    var modules = Object.create(null);
                    function load(filename) {
                        filename = fs.realpathSync(filename);
                        if (filename.indexOf(root + path.sep) !== 0) throw new Error("Module leaves game extension root");
                        if (modules[filename]) return modules[filename].exports;
                        var loaded = modules[filename] = {exports:{}};
                        var source = fs.readFileSync(filename, "utf8");
                        if (path.extname(filename) === ".json") loaded.exports = JSON.parse(source);
                        else {
                            var localRequire = function(name) {
                                if (name.charAt(0) !== ".") return require(name);
                                var candidate = path.resolve(path.dirname(filename), name);
                                if (!path.extname(candidate)) candidate += ".js";
                                return load(candidate);
                            };
                            new Function("module", "exports", "require", "__filename", "__dirname", source)
                                .call(window, loaded, loaded.exports, localRequire, filename, path.dirname(filename));
                        }
                        return loaded.exports;
                    }
                    var sequence = 0;
                    var context = scope(function(name, payload) {
                        send({type:"game_extension_event",handle:handle,name:name,payload:payload,event_seq:++sequence});
                    });
                    entry = entries[handle] = {context:context,plugin:null,nextSequence:function(){return ++sequence;}};
                    entry.plugin = load(filename).activate(context);
                } else if (message.operation === "call") {
                    if (!entry || !entry.plugin) throw new Error("Game extension is not loaded");
                    result = entry.plugin.call(message.method, message.params || {});
                } else if (message.operation === "unload") {
                    result = unload(handle);
                } else throw new Error("Unknown game extension operation");
            } catch (error) {
                failure = {code:"GAME_EXTENSION_ERROR",message:String(error.message || error),details:{type:error.name || "Error"}};
            }
            send({type:"game_extension_result",handle:handle,request_id:message.request_id,result:result,error:failure,
                event_seq:entry ? entry.nextSequence() : 0});
        }
    };
}
    // END GAME EXTENSION LOADER

    // BEGIN NATIVE GUEST LOADER
/* Public synchronous guest loader. Owns deployment validation and lifecycle,
 * never prefetch, prepared-page or entitlement decisions. ES5 for NW0.12. */
function createNativeGuests(installation, generation) {
    var loaded = Object.create(null), instances = Object.create(null);
    var fs = require('fs'), path = require('path'), crypto = require('crypto');
    var versions = process.versions;
    var runtime = {platform:process.platform, arch:process.arch,
        nw:versions.nw || versions['node-webkit'], node:versions.node,
        v8:versions.v8, modules:versions.modules, napi:Number(versions.napi || 0)};
    var root = path.resolve(installation, '_renpylens_native');
    var scope = Object.freeze({generation:String(generation)});
    function io(filename) {
        if (process.platform === 'win32' && filename.length >= 240 && filename.indexOf('\\\\?\\') !== 0)
            return filename.indexOf('\\\\') === 0 ? '\\\\?\\UNC\\' + filename.slice(2) : '\\\\?\\' + filename;
        return filename;
    }
    function hash(content) {return crypto.createHash('sha256').update(content).digest('hex');}
    function equal(a,b) {
        return a && b && Object.keys(a).length === Object.keys(b).length && Object.keys(a).every(function(name){
            return typeof a[name] === 'object' ? equal(a[name],b[name]) : a[name] === b[name];
        });
    }
    function unavailable(reason) {var error = new Error(reason); error.guestReason = reason; throw error;}
    function compatible(compat) {
        if (!compat || compat.platform !== runtime.platform || compat.arch !== runtime.arch || compat.guest_contract !== 1)
            return false;
        if (compat.binding === 'napi')
            return typeof compat.napi_min === 'number' && Math.floor(compat.napi_min) === compat.napi_min &&
                compat.napi_min >= 1 && compat.napi_min <= runtime.napi;
        if (compat.binding === 'v8') {
            // Legacy C++ V8 APIs need the engine ABI branch and calling ABI.
            // NW and Node release patch versions are build provenance only.
            var calling = runtime.platform === 'win32' && runtime.arch === 'ia32' ? 'msvc-x86' : '';
            return !runtime.napi && compat.modules === runtime.modules &&
                compat.v8_profile === String(runtime.v8 || '').split('.').slice(0,2).join('.') &&
                !!calling && compat.calling_abi === calling;
        }
        return false;
    }
    function previouslyLoaded(capability) {
        // Native DLLs survive renderer-realm/Bridge recreation. The owning
        // Node environment's real module cache records loaded artifact facts;
        // it contains no entitlement decisions or shared activation handles.
        var modules = require('module')._cache, name = 'rl_nw_'+capability+'.node';
        var filenames = Object.keys(modules);
        for (var i=0;i<filenames.length;i++) {
            var filename = filenames[i], digest = path.basename(path.dirname(filename));
            if (path.basename(filename) !== name || !/^[a-f0-9]{64}$/.test(digest)) continue;
            var value = modules[filename].exports;
            if (!value || typeof value.handshake !== 'function') continue;
            var info = JSON.parse(value.handshake());
            if (info.contract === 'renpylens.nwjs-guest' && info.capability === capability &&
                info.contract_version === 1) return {module:value,sha256:digest};
        }
        return null;
    }
    function select(capability) {
        var index = JSON.parse(fs.readFileSync(io(path.join(root,'index.json')),'utf8'));
        if (index.owner !== 'RenpyLens native guest 1') unavailable('guest-directory-not-owned');
        var families = index.nwjs && index.nwjs[capability] || {};
        var candidates = Object.keys(families).map(function(key){return families[key];}).filter(function(entry){
            return compatible(entry.compat);
        });
        candidates.sort(function(a,b){return (b.compat.napi_min || 0)-(a.compat.napi_min || 0);});
        var entry = candidates[0];
        if (!entry) unavailable('guest-abi-unavailable');
        var target = entry.runtime;
        if (!target || target.kind !== 'nwjs-guest' || !entry.handshake ||
            entry.handshake.contract !== 'renpylens.nwjs-guest' || entry.handshake.contract_version !== 1 ||
            entry.handshake.capability !== capability || !equal(entry.handshake.compat,entry.compat))
            unavailable('guest-abi-mismatch');
        var name = 'rl_nw_' + capability + '.node';
        if (!/^[a-f0-9]{64}$/.test(entry.sha256) || entry.binary !== entry.sha256 + '/' + name ||
            (index.owned_files || []).indexOf(entry.binary) < 0) unavailable('guest-path-invalid');
        var filename = path.join(root,entry.sha256,name);
        if (hash(fs.readFileSync(io(filename))) !== entry.sha256) unavailable('guest-binary-hash-mismatch');
        if (entry.load_path) {
            // The installer uses the same public owned cache as Ren'Py. The
            // original installation and its hash remain authoritative.
            // Windows packaged hosts and ordinary games may see different
            // LOCALAPPDATA values. Validate the installer's explicit owned
            // cache, rather than reconstructing it from the game's env.
            var cache = path.dirname(path.dirname(path.resolve(entry.load_path)));
            var expected = path.join(cache,entry.sha256,name);
            if (path.basename(cache) !== 'v1' || path.basename(path.dirname(cache)) !== 'native-guests' ||
                path.basename(path.dirname(path.dirname(cache))) !== 'RenpyLens' ||
                path.resolve(entry.load_path) !== expected ||
                JSON.parse(fs.readFileSync(io(path.join(cache,'owner.json')),'utf8')).owner !== 'RenpyLens native guest cache 1')
                unavailable('guest-cache-not-owned');
            if (hash(fs.readFileSync(io(expected))) !== entry.sha256) unavailable('guest-cache-content-mismatch');
            filename = expected;
        }
        return {entry:entry,filename:filename};
    }
    function stop(capability) {
        var state = instances[capability];
        if (!state || !state.handle) return false;
        state.module.invalidate(state.handle,state.scope);
        state.module.dispose(state.handle,state.scope);
        state.handle = null;
        state.status.active = false;
        return true;
    }
    function acquire(capability) {
        if (capability !== 'prefetch' && capability !== 'embedded') throw new Error('Unknown guest capability');
        var state = instances[capability];
        try {
            var chosen = select(capability), entry = chosen.entry;
            if (!loaded[capability]) loaded[capability] = previouslyLoaded(capability);
            if (loaded[capability] && loaded[capability].sha256 !== entry.sha256)
                unavailable('guest-update-requires-restart');
            if (!loaded[capability]) {
                var module = require(chosen.filename);
                // Require may cache native binaries. Never delete its entry or
                // try to unload/replace an already loaded Windows DLL.
                loaded[capability] = {module:module,sha256:entry.sha256};
            }
            var value = loaded[capability].module;
            if (!equal(JSON.parse(value.handshake()),entry.handshake)) unavailable('guest-handshake-mismatch');
            if (state && state.handle) return state;
            state = {module:value,scope:scope,handle:value.create(scope),status:{available:true,active:true,reason:'ready',runtime:runtime,
                compat:entry.compat,build_runtime:entry.build_runtime,
                sha256:entry.sha256,source_sha256:entry.handshake.source_sha256,build_id:entry.handshake.build_id}};
            instances[capability] = state;
            return state;
        } catch(error) {
            stop(capability);
            state = {handle:null,status:{available:false,reason:error.guestReason || 'guest-load-failed',runtime:runtime}};
            instances[capability] = state;
            return state;
        }
    }
    return {
        acquire:acquire,
        current:function(capability){return instances[capability] || null;},
        stop:stop,
        fail:function(capability,reason){
            stop(capability);
            instances[capability]={handle:null,status:{available:false,active:false,reason:reason,runtime:runtime}};
        },
        reset:function(next) {
            stop('prefetch'); stop('embedded');
            instances = Object.create(null);
            scope = Object.freeze({generation:String(next)});
        },
        status:function(capability){return instances[capability] ? instances[capability].status :
            {available:false,reason:'not-started',runtime:runtime};}
    };
}
    // END NATIVE GUEST LOADER

    var root = typeof window !== "undefined" ? window : globalThis;
    var PLUGIN_NAME = "RenpyLensBridge";
    var parameters = root.__renpyLensAttachParameters || PluginManager.parameters(PLUGIN_NAME) || {};
    delete root.__renpyLensAttachParameters;
    if (root.__renpyLensBridge) {
        root.__renpyLensBridge.reconnect(parameters);
        return;
    }
    var socketPort = Number(parameters.socketPort || 19876);
    var sessionId = String(parameters.sessionId || "");
    var extensionSession = String(Date.now()) + ":" + Math.random();
    var prefetchLimit = Number(parameters.prefetchLimit === undefined ? 19 : parameters.prefetchLimit);
    var prefetchMode = 'advanced', prefetchGeneration = null;
    var prefetchWindow = null, prefetchInterpreter = null;
    var nativeGuests = null;
    try {
        var app = typeof nw !== 'undefined' ? nw.App : require('nw.gui').App;
        nativeGuests = createNativeGuests(parameters.nativeRoot || app.startPath, extensionSession);
    } catch (guestError) {}
    var engine = typeof Utils !== "undefined" && Utils.RPGMAKER_NAME === "MZ"
        ? "rpgmaker_mz" : "rpgmaker_mv";
    function messageText() {
        if (typeof $gameMessage === 'undefined' || !$gameMessage) return '';
        // Older MV versions use reduce without an initial value in allText.
        if (typeof $gameMessage.hasText === 'function' && !$gameMessage.hasText()) return '';
        return $gameMessage.allText();
    }
    var lastMessageSegment = null;
    var lastInterpreter = null;
    var lastSignature = "";
    var dialogueVisit = 0, eventSequence = 0, currentStateVersion = null;
    var currentVisit = null, currentLocation = null, currentMenu = "";
    var currentChoiceWindow = null, currentChoices = [];
    var selectedChoice = null, currentDialogueNode = "";
    var choiceSitePrefix = "rpgmaker-menu/site/", branchSitePrefix = "rpgmaker-branch/site/";
    var controlServer = null, controlReady = false, controlError = "", readyCallbacks = [];
    var extensions = createGameExtensions(send);
    var presentation = createPresentation();

    // Keep the game bitmaps and command inputs original. Only the texture
    // consumed by the window sprite is replaced, and redrawing replays drawing
    // primitives, never an interpreter or a message's wait/pause handlers.
    function createPresentation() {
        if (typeof Bitmap === "undefined" || typeof Window_Base === "undefined" || typeof SceneManager === "undefined") return null;
        var states = new WeakMap(), active = [], units = Object.create(null);
        var redrawTranslations = new Map(), redrawRevision = 0;
        var choiceDraw = null, interfaceDraw = null;
        var enabled = false, serial = 0, version = 0, signature = "", recording = 0;
        var lastNativeError = '';
        function pagePolicy(operation,facts) {
            var guest=nativeGuests && nativeGuests.current('embedded');
            if(!guest || !guest.handle)return null;
            try {return guest.module.presentation(guest.handle,guest.scope,operation,facts || {});}
            catch(error) {
                lastNativeError=String(error);enabled=false;
                active.forEach(restore);active=[];units=Object.create(null);signature='';
                invalidateRedrawTranslations();
                nativeGuests.fail('embedded','guest-operation-failed');
                return null;
            }
        }
        var styles = ["fontFace","fontSize","fontBold","fontItalic","textColor","outlineColor","outlineWidth","paintOpacity"];
        var primitives = {};
        var privateFaces = Object.create(null), privateFaceSerial = 0;
        function fontFamily(font) {
            if (!font.path || !font.private || !/\.(ttf|otf|woff2?)$/i.test(font.path) ||
                    typeof FontFace !== "function" || !document.fonts) return font.family;
            var key = JSON.stringify([font.path,font.face]);
            var state = privateFaces[key];
            if (state) return state.ready ? state.face.family : "";
            state = privateFaces[key] = {};
            var alias = "RenpyLens RPG " + (++privateFaceSerial);
            require("fs").readFile(font.path,function(error, data) {
                if (error || privateFaces[key] !== state) return;
                var face;
                try {face = new FontFace(alias,new Uint8Array(data).buffer);}
                catch (error) {return;}
                face.load().then(function() {
                    if (privateFaces[key] !== state) return;
                    document.fonts.add(face);
                    state.ready = true; state.face = face;
                    active.forEach(function(value) {value.dirty = true;});
                },function() {});
            });
            return "";
        }
        function style(bitmap) {
            var value = {};
            styles.forEach(function(key) { value[key] = bitmap[key]; });
            return value;
        }
        function applyStyle(bitmap, value) {
            styles.forEach(function(key) { bitmap[key] = value[key]; });
        }
        function applyEntryStyle(bitmap, entry) {
            applyStyle(bitmap,entry.style);
            if (entry.fonts && entry.fonts.length) {
                var families = entry.fonts.map(fontFamily).filter(Boolean);
                if (families.length) bitmap.fontFace = families.map(function(family) {
                    return JSON.stringify(family);
                }).join(',')+','+bitmap.fontFace;
            }
        }
        function windowProperties(window) {
            var properties = {};
            Object.keys(window).forEach(function(key) {
                if (typeof window[key] !== "object" && typeof window[key] !== "function") properties[key] = window[key];
            });
            return properties;
        }
        function canvas(bitmap) { return bitmap.canvas || bitmap._canvas; }
        function state(bitmap) {
            var value = states.get(bitmap);
            if (!value) {
                var image = document.createElement("canvas");
                image.width = bitmap.width; image.height = bitmap.height;
                if (bitmap.width>0 && bitmap.height>0) image.getContext("2d").drawImage(canvas(bitmap),0,0);
                value = {bitmap:bitmap, base:image, commands:[], mirror:null, sprites:[]};
                states.set(bitmap,value);
            }
            return value;
        }
        function command(bitmap, name, args, extra) {
            var value = state(bitmap);
            var entry = {id:"bitmap/"+(++serial), revision:serial, name:name, args:args, style:style(bitmap)};
            if (extra) Object.keys(extra).forEach(function(key) {entry[key] = extra[key];});
            if (name === "drawText") entry.source = String(args[0] == null ? "" : args[0]).trim();
            if (choiceDraw && choiceDraw.bitmap === bitmap && (name === "drawText" || name === "extended")) {
                entry.role = "choice";
                entry.choiceIndex = choiceDraw.index;
                if (name === "drawText") entry.boxHeight = args[4];
                entry.textRect = choiceDraw.rect;
            } else if (interfaceDraw && interfaceDraw.bitmap === bitmap && entry.source) {
                var usage = interfaceDraw.labels[entry.source.trim()];
                if (usage) entry.interfaceUsage = usage;
            }
            if (!entry.textRect && name === "drawText" && args[3] > 0 && args[4] > 0) {
                entry.textRect = {x:args[1],y:args[2],width:args[3],height:args[4]};
            }
            value.commands.push(entry);
            value.dirty = true;
            return entry;
        }
        ["clear","clearRect","fillRect","gradientFillRect","drawCircle","blt","drawText"].forEach(function(name) {
            var original = Bitmap.prototype[name];
            if (typeof original !== "function") return;
            primitives[name] = original;
            Bitmap.prototype[name] = function() {
                var args = Array.prototype.slice.call(arguments), value = states.get(this);
                if (!recording && (value || name === "drawText")) {
                    if (name === "clear" || (name === "clearRect" && args[0] <= 0 && args[1] <= 0 &&
                            args[0]+args[2] >= this.width && args[1]+args[3] >= this.height)) {
                        value.commands = []; value.base.getContext("2d").clearRect(0,0,value.base.width,value.base.height);
                    } else {
                        if (name === "clearRect") {
                            // Repainting a row retires the original text and
                            // its fitting constraints before the new draw.
                            value.commands = value.commands.filter(function(entry) {
                                var rect = entry.textRect;
                                return !rect || !(args[0] <= rect.x && args[1] <= rect.y &&
                                    args[0]+args[2] >= rect.x+rect.width && args[1]+args[3] >= rect.y+rect.height);
                            });
                        }
                        command(this,name,args);
                    }
                }
                recording++;
                try { return original.apply(this,args); }
                finally { recording--; if (value) value.dirty = true; }
            };
        });
        var drawTextEx = Window_Base.prototype.drawTextEx;
        Window_Base.prototype.drawTextEx = function(text) {
            if (recording || !this.contents || this instanceof Window_Message) return drawTextEx.apply(this,arguments);
            var choice=typeof Window_ChoiceList!=="undefined" && this instanceof Window_ChoiceList;
            var entry = command(this.contents,"extended",Array.prototype.slice.call(arguments),{
                source:resolveRaw(this,text), layout:resolveLayout(this,text), properties:windowProperties(this), windowskin:this.windowskin,
                role:choice ? "choice" : "interface", boxHeight:choice ? this.itemHeight() : 0});
            var reset = this.resetFontSettings;
            var ownReset = Object.prototype.hasOwnProperty.call(this,"resetFontSettings");
            var captured = false;
            this.resetFontSettings = function() {
                var result = reset.apply(this,arguments);
                if (!captured) {
                    // The actual window may override the base font settings.
                    entry.style = style(this.contents);
                    captured = true;
                }
                return result;
            };
            recording++;
            try { return drawTextEx.apply(this,arguments); }
            finally {
                if (ownReset) this.resetFontSettings = reset;
                else delete this.resetFontSettings;
                recording--;
            }
        };
        var drawChoice = Window_ChoiceList.prototype.drawItem;
        if (typeof drawChoice === "function") Window_ChoiceList.prototype.drawItem = function(index) {
            var previous = choiceDraw;
            choiceDraw = {bitmap:this.contents,index:index,rect:this.itemRect(index)};
            try { return drawChoice.apply(this,arguments); }
            finally { choiceDraw = previous; }
        };
        function trackInterfaceDraw(prototype, method, usage) {
            if (!prototype || !Object.prototype.hasOwnProperty.call(prototype,method) ||
                    typeof prototype[method] !== "function") return;
            var original = prototype[method];
            prototype[method] = function() {
                var labels = usage.apply(this,arguments);
                if (!labels || !this.contents) return original.apply(this,arguments);
                var previous = interfaceDraw;
                interfaceDraw = {bitmap:this.contents,labels:labels};
                try { return original.apply(this,arguments); }
                finally { interfaceDraw = previous; }
            };
        }
        function addInterfaceLabel(labels, source, purpose, context) {
            source = String(source || "").trim();
            if (source) labels[source] = {purpose:purpose,context_key:context,template:source};
            return labels;
        }
        function actorLabel(labels, id, source) {
            if (!id || !source) return labels;
            var duplicate = typeof $dataActors !== "undefined" && $dataActors &&
                $dataActors.some(function(actor) {return actor && actor.id !== id && actor.name === source;});
            return addInterfaceLabel(labels,source,"other_ui","rpgmaker/actor/"+id+(duplicate ? "/distinct" : ""));
        }
        function actorUsage(actor) {
            if (actor && typeof actor.actorId === "function" && typeof actor.name === "function")
                return actorLabel(Object.create(null),actor.actorId(),actor.name());
        }
        trackInterfaceDraw(Window_Base.prototype,"drawActorName",actorUsage);
        if (typeof Window_StatusBase !== "undefined")
            trackInterfaceDraw(Window_StatusBase.prototype,"drawActorName",actorUsage);
        if (typeof Window_MapName !== "undefined") {
            trackInterfaceDraw(Window_MapName.prototype,"refresh",function() {
                if (typeof $gameMap !== "undefined" && $gameMap && $gameMap.mapId() > 0)
                    return addInterfaceLabel(Object.create(null),$gameMap.displayName(),"other_ui","rpgmaker/map/"+$gameMap.mapId());
            });
        }
        if (typeof Window_SaveInfo !== "undefined") {
            trackInterfaceDraw(Window_SaveInfo.prototype,"drawLocation",function() {
                var map = this._saveContents && this._saveContents.map;
                if (!map || !map._mapId || !map.locationDisplayName) return;
                return addInterfaceLabel(Object.create(null),map.locationDisplayName,"other_ui","rpgmaker/map/"+map._mapId);
            });
            trackInterfaceDraw(Window_SaveInfo.prototype,"drawPartyNames",function() {
                var save = this._saveContents, labels = Object.create(null), seen = Object.create(null);
                if (!save || !save.party || !save.actors) return;
                (save.party._actors || []).forEach(function(id) {
                    var actor = save.actors._data && save.actors._data[id];
                    var name = actor && String(actor._name || "").trim();
                    if (!name) return;
                    if (seen[name]) delete labels[name];
                    else actorLabel(labels,id,name);
                    seen[name] = true;
                });
                return labels;
            });
        }
        function commandUsage(index) {
            var source = this.commandName(index), symbol = this.commandSymbol(index);
            var role = typeof Window_TitleCommand !== "undefined" && this instanceof Window_TitleCommand ? "title"
                : typeof Window_MenuCommand !== "undefined" && this instanceof Window_MenuCommand ? "menu"
                : typeof Window_Options !== "undefined" && this instanceof Window_Options ? "options" : "";
            if (!role || !symbol) return;
            var system = /^(newGame|continue|options|item|skill|equip|status|formation|save|gameEnd|alwaysDash|commandRemember|touchUI|bgmVolume|bgsVolume|meVolume|seVolume)$/.test(symbol);
            return addInterfaceLabel(Object.create(null),source,"button_label",
                "rpgmaker/"+(system ? "command" : "control")+"/"+role+"/"+symbol);
        }
        if (typeof Window_Command !== "undefined") trackInterfaceDraw(Window_Command.prototype,"drawItem",commandUsage);
        if (typeof Window_Options !== "undefined") trackInterfaceDraw(Window_Options.prototype,"drawItem",commandUsage);
        function refreshSprites(value) {
            value.sprites.forEach(function(sprite) {if (sprite._refresh) sprite._refresh();});
        }
        function restore(value) {
            if (value.mirror) {
                delete value.bitmap.baseTexture;
                refreshSprites(value);
                if (value.mirror.destroy) value.mirror.destroy();
                value.mirror = null;
                value.dirty = true;
            }
        }
        function invalidateRedrawTranslations() {
            redrawTranslations.clear();
            redrawRevision++;
        }
        function readRedrawTranslation(target) {
            var entry = target.entry, key = target.cacheKey;
            var typography = bitmapTypography(entry.style);
            var identity = typography && typography.font.id;
            if (!(key || entry.cacheKey) || (key === entry.cacheKey && entry.redrawRevision === redrawRevision &&
                    entry.redrawFont === identity)) return;
            if (entry.redrawRevision !== undefined) entry.revision = ++serial;
            var cached = redrawTranslations.get(key);
            var matches = cached && (!cached.fontId || cached.fontId === identity);
            entry.translation = cached && cached.translation;
            entry.fonts = matches && cached.fonts;
            entry.appliedFonts = matches && cached.appliedFonts;
            entry.cacheKey = key;
            entry.redrawFont = identity;
            entry.redrawRevision = redrawRevision;
            target.value.dirty = true;
        }
        function saveRedrawTranslation(key, translation, fonts, appliedFonts, fontId) {
            if (!key || !translation) return;
            redrawTranslations.set(key,{translation:translation,fonts:fonts,appliedFonts:appliedFonts,fontId:fontId});
            if (redrawTranslations.size > 2048) redrawTranslations.delete(redrawTranslations.keys().next().value);
        }
        function shadow(value, properties) {
            var window = Object.create(Window_Base.prototype);
            Object.keys(properties || {}).forEach(function(key) {window[key] = properties[key];});
            // Window.contents is a sprite-backed accessor in MV and MZ.
            Object.defineProperty(window,"contents",{value:value,writable:true,configurable:true});
            return window;
        }
        function translatedLayout(raw, translated, reflow) {
            var escapes = /(?:\\|\x1b)(?:[A-Z]+(?:\[[^\]]*\]|<[^>]*>)?|[.\\|!><^{}])|[\n\f]/gi;
            // Values have already been expanded by the game's converter. Only
            // plain drawing commands belong in this presentation copy; message
            // controls and plugin commands must not leak their parameters.
            raw = String(raw);
            if (reflow) raw = raw.replace(/\r?\n/g," ");
            raw = raw.replace(escapes,function(command) {
                return /^(?:(?:\\|\x1b)(?:C\[[^\]]*\]|I\[[^\]]*\]|FS\[[^\]]*\]|PX\[[^\]]*\]|PY\[[^\]]*\]|[{}])|[\n\f])$/i.test(command) ? command : "";
            });
            var count = String(raw).replace(escapes, "").length, last = 0, consumed = 0, position = 0, result = "", match;
            while ((match = escapes.exec(raw))) {
                consumed += match.index-last;
                var end = Math.floor(translated.length*consumed/Math.max(1,count));
                result += translated.slice(position,end)+match[0];position = end;last = escapes.lastIndex;
            }
            return result+translated.slice(position);
        }
        var lineEndPunctuation = /^[、。，．！？；：）］｝〉》」』】〕〗〙〛’”]+/;
        function choiceTextTokens(text) {
            var tokens = [];
            (String(text).match(/[A-Za-z0-9_'\u2019-]+|[^\s]|[^\S\n]+|\n/g) || []).forEach(function(token) {
                var previous = tokens.length-1;
                if (previous >= 0 && lineEndPunctuation.test(token) && /\S$/.test(tokens[previous])) tokens[previous] += token;
                else tokens.push(token);
            });
            return tokens;
        }
        function choiceLines(target, row) {
            var lines = [], line = "";
            row.tokens.forEach(function(token) {
                if (token === "\n") {lines.push(line.trim());line = "";return;}
                var parts = target.measureTextWidth(token) > row.width ? Array.from(token) : [token];
                parts.forEach(function(part) {
                    if (line && target.measureTextWidth(line+part) > row.width) {lines.push(line.trim());line = "";}
                    if (line || part.trim()) line += part;
                });
            });
            if (line) lines.push(line.trim());
            return lines;
        }
        function choiceLayout(target, commands) {
            var rows = new Map(), translated = [], nativeSize = Infinity;
            commands.forEach(function(entry) {
                if (entry.role !== "choice" || !entry.source) return;
                var args = entry.args, left = Math.max(0,args[1] || 0), top = args[2] || 0;
                var width = Math.min(args[3]>0 ? args[3] : target.width-left,target.width-left);
                var height = Math.min(entry.boxHeight,target.height-top);
                if (!(width > 0 && height > 0 && top+height > 0)) return;
                var tokens = entry.translation ? choiceTextTokens(entry.translation) : null;
                var row = {entry:entry,left:left,top:top,width:width,height:height,tokens:tokens};
                rows.set(entry,row);
                nativeSize = Math.min(nativeSize,entry.style.fontSize);
                if (tokens) translated.push(row);
            });
            if (!translated.length) return null;
            function fits(size) {
                return translated.every(function(row) {
                    applyEntryStyle(target,row.entry);
                    target.fontSize = size;
                    var lines = choiceLines(target,row);
                    return lines.length*size*1.2 <= row.height &&
                        lines.every(function(line) {return target.measureTextWidth(line) <= row.width;});
                });
            }
            // Keep every visible item on the same scale, including those still
            // waiting for a translation, and retain the native size when it fits.
            var size = nativeSize;
            if (!fits(size)) {
                var low = 1, high = Math.ceil(size)-1;
                while (low < high) {
                    var middle = Math.ceil((low+high)/2);
                    if (fits(middle)) low = middle;
                    else high = middle-1;
                }
                size = low;
            }
            return {rows:rows,size:size};
        }
        function drawChoiceText(target, row) {
            var lines = choiceLines(target,row), lineHeight = target.fontSize*1.2;
            var y = row.top+(row.height-lines.length*lineHeight)/2;
            var align = row.entry.name === "drawText" ? row.entry.args[5] : undefined;
            target.clearRect(row.left,row.top,row.width,row.height);
            lines.forEach(function(text) {
                primitives.drawText.call(target,text,row.left,y,row.width,lineHeight,align);
                y += lineHeight;
            });
        }
        function drawExtended(target, entry, args, choiceSize) {
            var window = shadow(target,entry.properties), reset = window.resetFontSettings;
            if (entry.translation) window.convertEscapeCharacters = function(text) {return text;};
            var scale = 1, bottom = 0, layoutState = null, process = window.processCharacter, lineHeight = window.lineHeight;
            Object.defineProperty(window,"windowskin",{value:entry.windowskin});
            window.resetFontSettings = function() {
                reset.call(this);
                applyEntryStyle(target,entry);
                if (choiceSize) target.fontSize = choiceSize;
                if (entry.role === "dialogue") target.fontSize *= scale;
            };
            if (entry.role !== "dialogue") {drawTextEx.apply(window,args);return;}
            // Reflow only the presentation copy. The real message's character
            // index, waits, choices, faces and interpreter stay untouched.
            window.lineHeight = function(){return lineHeight.call(this)*scale;};
            window.processCharacter = function(textState) {
                if(textState!==layoutState){process.call(this,textState);return;}
                var c = textState.text.charAt(textState.index), left = args[1], right = left+args[3];
                if (c && c.charCodeAt(0)>=32 && !/[\u0300-\u036f\u200d\udc00-\udfff\ufe00-\ufe0f]/.test(c)) {
                    // Alignment plugins can place a translated line before
                    // the bitmap when it grows wider than the original.
                    if (textState.rtl) textState.x=Math.min(right,textState.x);
                    else textState.x=Math.max(left,textState.x);
                    var remaining = textState.text.slice(textState.index);
                    var token = c, word = /^[A-Za-z0-9_'\u2019-]+/.exec(remaining);
                    if (word && (textState.index === 0 || !/[A-Za-z0-9_'\u2019-]/.test(textState.text.charAt(textState.index-1))) && this.textWidth(word[0])<=args[3]) token=word[0];
                    var punctuation = lineEndPunctuation.exec(remaining.slice(token.length));
                    if (punctuation && /\S/.test(token) && this.textWidth(token+punctuation[0])<=args[3]) token += punctuation[0];
                    var width = this.textWidth((textState.buffer || "")+token);
                    var occupied = textState.rtl ? textState.x < textState.startX || !!(textState.buffer || "").replace(/\u202b/g,"") : textState.x > left || !!textState.buffer;
                    if (occupied && (textState.rtl ? textState.x-width < left : textState.x+width > right)) {
                        if (typeof textState.buffer === "string") this.flushTextState(textState);
                        textState.x = textState.rtl ? textState.startX : left;
                        textState.y += textState.height;
                        textState.height = this.calcTextHeight(textState,false);
                        if (/\s/.test(c)) {textState.index++;return;}
                    }
                }
                process.call(this,textState);
                bottom=Math.max(bottom,textState.y+textState.height);
            };
            for (var attempt=0;attempt<6;attempt++) {
                bottom=0;
                target.clearRect(args[1],0,args[3],target.height);
                window.resetFontSettings();
                if(window.createTextState)layoutState=window.createTextState(args[0],args[1],args[2],args[3]);
                else {
                    layoutState={index:0,x:args[1],y:args[2],left:args[1],text:args[0]};
                    layoutState.height=window.calcTextHeight(layoutState,false);
                }
                while(layoutState.index<layoutState.text.length)window.processCharacter(layoutState);
                if(window.flushTextState)window.flushTextState(layoutState);
                if (bottom<=target.height) break;
                scale *= Math.min(.9,(target.height-1)/bottom);
            }
        }
        function render(value) {
            var translated = value.commands.some(function(entry) {return !!entry.translation;}) || (value.dialogue && value.dialogue.translation);
            if (!enabled || !translated || !value.bitmap.width || !value.bitmap.height) { restore(value); return; }
            var bitmap = value.bitmap;
            if (!value.mirror || value.mirror.width !== bitmap.width || value.mirror.height !== bitmap.height) {
                restore(value);
                value.mirror = new Bitmap(bitmap.width,bitmap.height);
                Object.defineProperty(bitmap,"baseTexture",{get:function(){return value.mirror.baseTexture;},configurable:true});
            }
            var target = value.mirror, context = target.context || target._context;
            recording++;
            try {
                if (value.dialogue) {
                    context.clearRect(0,0,target.width,target.height);
                    context.drawImage(canvas(bitmap),0,0);
                    var message = value.dialogue;
                    if (message.translation) {
                        context.clearRect(message.x,0,target.width-message.x,target.height);
                        drawExtended(target,message,[translatedLayout(message.layout,message.translation,true),message.x,0,target.width-message.x]);
                    }
                } else {
                    context.clearRect(0,0,target.width,target.height);
                    context.drawImage(value.base,0,0);
                    var choices = choiceLayout(target,value.commands);
                    value.commands.forEach(function(entry) {
                        applyEntryStyle(target,entry);
                        var choice = choices && choices.rows.get(entry);
                        if (choice) {
                            target.fontSize = choices.size;
                            if (choice.tokens) {drawChoiceText(target,choice);return;}
                        }
                        var args = entry.args.slice();
                        if (entry.translation) args[0] = entry.name === "extended" ? translatedLayout(entry.layout,entry.translation) : entry.translation;
                        if (entry.name === "extended") drawExtended(target,entry,args,choice && choices.size);
                        else primitives[entry.name].apply(target,args);
                    });
                }
                // MV checks dirtiness on the game's original Bitmap. The
                // presentation bitmap has no Sprite of its own to upload a
                // later completion, so invalidate its texture here directly.
                target.baseTexture.update();
                refreshSprites(value);
            } finally {recording--;}
            value.dirty = false;
        }
        function collect() {
            var next = new Map(), output = [], nextUnits = Object.create(null);
            function walk(node, windowBitmap) {
                if (!node || node.visible === false || node.worldVisible === false || node.renderable === false || node.alpha === 0 || node.openness === 0) return;
                var isWindow = node instanceof Window_Base;
                var bitmap = isWindow ? node.contents : (typeof Sprite !== "undefined" && node instanceof Sprite ? node.bitmap : null);
                var trackable = isWindow ? !(typeof Window_NameEdit !== "undefined" && node instanceof Window_NameEdit)
                    : bitmap && bitmap !== windowBitmap && states.has(bitmap);
                if (trackable && bitmap && bitmap.width > 0 && bitmap.height > 0) {
                    var value = state(bitmap), sprites = next.get(value);
                    var sprite = isWindow ? node._contentsSprite || node._windowContentsSprite : node;
                    if (!sprites) {
                        sprites = [];
                        next.set(value,sprites);
                        capture(node,value,isWindow);
                    }
                    if (sprite) sprites.push(sprite);
                }
                (node.children || []).forEach(function(child) {walk(child, isWindow ? bitmap : windowBitmap);});
            }
            function capture(node, value, isWindow) {
                var bitmap = value.bitmap;
                if (node instanceof Window_Message) {
                    var raw = messageText();
                    var source = resolveRaw(node,raw);
                    if (!value.dialogue || value.dialogue.raw !== raw || value.dialogue.source !== source || value.dialogue.visit !== currentVisit) {value.dirty=true;value.dialogue = {
                        id:"message/"+(++serial), revision:serial, raw:raw, source:source, layout:resolveLayout(node,raw), role:"dialogue",
                        visit:currentVisit,
                        x:node.newLineX ? node.newLineX({rtl:false}) : 0, style:style(bitmap),properties:windowProperties(node),windowskin:node.windowskin};}
                    var target = {value:value,entry:value.dialogue};
                    if (source && currentDialogueNode && lastMessageSegment) {
                        var segment = lastMessageSegment;
                        target.binding = {node_id:currentDialogueNode};
                        target.cacheKey = "dialogue:"+JSON.stringify([currentDialogueNode,segment.source,source,segment.who,segment.token_values]);
                    }
                    readRedrawTranslation(target);
                    var preparedRow=pagePolicy('view',{visit:currentVisit,source:source,location:currentLocation});
                    if (preparedRow && preparedRow.translation &&
                            !(value.dialogue.appliedFonts && value.dialogue.translation === preparedRow.translation)) {
                        value.dialogue.translation=preparedRow.translation;
                        value.dialogue.fonts=preparedRow.fallback_fonts || [];
                        value.dialogue.appliedFonts=false;
                        saveRedrawTranslation(target.cacheKey,value.dialogue.translation,value.dialogue.fonts);
                    }
                    if (source) {output.push(value.dialogue);nextUnits[value.dialogue.id] = target;}
                } else {
                    var isChoice = typeof Window_ChoiceList !== "undefined" && node instanceof Window_ChoiceList;
                    var isSpeaker = typeof Window_NameBox !== "undefined" && node instanceof Window_NameBox;
                    value.commands.forEach(function(entry) {
                        if (!entry.source || (!isWindow && /^[\d\s.,:%/+\-]+$/.test(entry.source))) return;
                        var target = {value:value,entry:entry};
                        var choice = isChoice && node === currentChoiceWindow && currentChoices[entry.choiceIndex];
                        if (choice && entry.source === choice.display_text.trim()) {
                            target.binding = {menu_id:currentMenu,choice_index:entry.choiceIndex};
                            if (currentMenu.indexOf(choiceSitePrefix) === 0) {
                                var prompt = lastMessageSegment;
                                target.cacheKey = JSON.stringify([currentMenu,entry.choiceIndex,choice.source,entry.source,
                                    prompt && prompt.source ? [prompt.source,prompt.display_text,prompt.who] : null]);
                            }
                        } else if (isSpeaker) {
                            entry.role = "speaker";
                        } else if (!isChoice && entry.role !== "choice") {
                            target.cacheKey = entry.interfaceUsage
                                ? JSON.stringify([entry.interfaceUsage.context_key,entry.source])
                                : "interface:" + entry.source;
                        }
                        readRedrawTranslation(target);
                        output.push(entry);
                        nextUnits[entry.id] = target;
                    });
                }
            }
            walk(SceneManager._scene);
            active.forEach(function(value) {if (!next.has(value)) restore(value);});
            active = [];
            next.forEach(function(sprites,value) {
                value.sprites = sprites;
                if (value.dirty) render(value);
                active.push(value);
            });
            units = nextUnits;
            var rows = output.map(function(entry) {
                var row = {id:entry.id,source:entry.source,revision:entry.revision,role:entry.role || "interface"};
                var typography = bitmapTypography(entry.style);
                if (typography) row.typography = typography;
                if (entry.interfaceUsage) Object.assign(row,entry.interfaceUsage);
                var binding = nextUnits[entry.id].binding;
                if (binding) {
                    row.binding = binding;
                    row.state_version = currentStateVersion;
                }
                return row;
            });
            var current = JSON.stringify(rows);
            if (signature !== current) {signature = current;send({type:"presentation_snapshot",version:++version,units:rows});}
        }
        var update = SceneManager.updateMain;
        if (typeof update === "function") SceneManager.updateMain = function() {
            var result = update.apply(this,arguments);
            if (enabled) collect();
            return result;
        };
        var renderScene = SceneManager.renderScene;
        if (typeof renderScene === "function") SceneManager.renderScene = function() {
            if (enabled) collect();
            return renderScene.apply(this,arguments);
        };
        return {
            beginPage:function(source,location,stateVersion) {
                pagePolicy('begin',{source:source,location:location,visit:currentVisit,state_version:stateVersion});
            },
            invalidate:function(){pagePolicy('invalidate',{});invalidateRedrawTranslations();},
            reset:function(keepPage) {
                enabled = false;
                pagePolicy('reset',{keep_page:!!keepPage});
                invalidateRedrawTranslations();
                Object.keys(privateFaces).forEach(function(key) {
                    if (privateFaces[key].ready) document.fonts.delete(privateFaces[key].face);
                });
                privateFaces = Object.create(null);
                active.forEach(restore);active = [];units = Object.create(null);signature = "";
            },
            ready:function(){send({type:"presentation_ready",prepared_pages:!!(nativeGuests && nativeGuests.acquire('embedded').handle)});},
            handle:function(message) {
                var error = "";
                lastNativeError='';
                try {
                    if (message.action === "mode") {
                        var previousGuest=nativeGuests && nativeGuests.current('embedded');
                        var freshGuest=!previousGuest || !previousGuest.handle;
                        enabled = message.mode === "embedded";
                        if (enabled && (!nativeGuests || !nativeGuests.acquire('embedded').handle)) {
                            this.reset();
                            throw new Error('Native embedded guest unavailable');
                        }
                        if (!enabled) {
                            this.reset(true);
                            if(nativeGuests)nativeGuests.stop('embedded');
                        }
                        else {
                            if(freshGuest) {
                                var currentWindow=SceneManager._scene && SceneManager._scene._messageWindow;
                                var currentRaw=messageText();
                                pagePolicy('begin',{source:resolveRaw(currentWindow,currentRaw),location:currentLocation,
                                    visit:currentVisit,state_version:currentStateVersion});
                            }
                            // Existing interface windows need a drawing pass
                            // after hot attach. Message windows are read above.
                            function refresh(node) {
                                if (!node || node.visible === false) return;
                                if (node instanceof Window_Base && !(node instanceof Window_Message) && typeof node.refresh === "function") node.refresh();
                                (node.children || []).forEach(refresh);
                            }
                            refresh(SceneManager._scene);
                        }
                        signature = "";collect();
                    } else if (message.action === "snapshot") {signature = "";collect();}
                    else if (message.action === "invalidate_ui") {
                        pagePolicy('clear',{});
                        invalidateRedrawTranslations();
                        if (enabled) collect();
                    }
                    else if (message.action === "clear") {
                        pagePolicy('clear',{});
                        invalidateRedrawTranslations();
                        active.forEach(function(value){
                            value.commands.forEach(function(entry){delete entry.translation;});
                            if (value.dialogue) delete value.dialogue.translation;
                            restore(value);
                        });
                        signature = "";collect();
                    } else if (message.action === "prepare" && enabled) {
                        var preparedResult=pagePolicy('prepare',{units:message.units || [],state_version:message.state_version});
                        if(preparedResult && preparedResult.accepted) {
                            active.forEach(function(value){if(value.dialogue && value.dialogue.visit===preparedResult.visit)value.dirty=true;});
                            collect();
                        }
                    } else if (message.action === "apply" && enabled) {
                        collect();
                        var changed = new Set();
                        (message.units || []).forEach(function(row) {
                            var target = units[row.id];
                            if (!target || target.entry.source !== row.source || target.entry.revision !== row.revision) return;
                            target.entry.translation = row.translation;
                            target.entry.fonts = row.fallback_fonts || [];
                            target.entry.appliedFonts = true;
                            saveRedrawTranslation(target.cacheKey,row.translation,target.entry.fonts,true,
                                row.font_adapted && target.entry.redrawFont);
                            pagePolicy('applied',{role:target.entry.role,visit:target.entry.visit});
                            changed.add(target.value);
                        });
                        changed.forEach(render);
                    }
                    if(lastNativeError)throw new Error(lastNativeError);
                } catch (failure) {error = String(failure);}
                send({type:"presentation_result",request_id:message.request_id,mode:enabled ? "embedded" : "overlay",error:error});
            }
        };
    }







    function send(payload) {
        try {
            var net = require("net");
            payload.protocol_version = 3;
            payload.graph_id = extensionSession;
            payload.event_seq = ++eventSequence;
            if (payload.state_version === undefined) payload.state_version = eventSequence;
            payload.engine = engine;
            payload.engine_version = String(Utils.RPGMAKER_VERSION || "");
            payload.session_id = sessionId;
            payload.game_extensions_session = extensionSession;
            var raw = JSON.stringify(payload);
            var socket = null;
            var connectedBeforeReturn = false;
            socket = net.createConnection({ host: "127.0.0.1", port: socketPort }, function() {
                if (socket) socket.end(raw);
                else connectedBeforeReturn = true;
            });
            if (connectedBeforeReturn) socket.end(raw);
            socket.setTimeout(1000, function() { socket.destroy(); });
            socket.on("error", function() {});
        } catch (error) {
            // The game must keep running when RenpyLens is not listening.
        }
    }



    function setupControlServer() {
        try {
            var net = require("net");
            var server = net.createServer(function(client) {
                var chunks = "";
                client.setEncoding("utf8");
                client.on("data", function(chunk) { chunks += chunk; });
                client.on("end", function() {
                    try {
                        var message = JSON.parse(chunks);
                        if (String(message.session_id || "") !== sessionId) return;
                        if (message.command === "set_prefetch_count") {
                            var generation = message.prefetch_generation;
                            if (generation !== undefined && prefetchGeneration !== null && generation < prefetchGeneration) return;
                            prefetchLimit = Number(message.lookahead_limit);
                            prefetchMode = message.prefetch_mode || 'advanced';
                            prefetchGeneration = generation === undefined ? null : generation;
                            if (nativeGuests) {
                                if (prefetchLimit > 0 && prefetchMode === 'advanced') nativeGuests.acquire('prefetch');
                                else nativeGuests.stop('prefetch');
                            }
                            if (prefetchGeneration !== null) {
                                if (prefetchMode === 'advanced')
                                    send({type:'prefetch_status', prefetch_mode:prefetchMode, prefetch_generation:prefetchGeneration,
                                        prediction_plugin:guestStatus().prefetch || {available:false,reason:'native-guest-unavailable'}});
                                if (prefetchWindow && lastMessageSegment && prefetchLimit > 0)
                                    send({type:'prefetch', state_version:currentStateVersion, node_id:currentDialogueNode,
                                        prefetch_generation:prefetchGeneration, prefetch:interpreterPrefetch(prefetchWindow,prefetchInterpreter)});
                            }
                        } else if (message.command === "game_extension") {
                            if (message.game_extensions_session === extensionSession) extensions.handle(message, sessionId);
                        } else if (message.command === "presentation" && presentation) {
                            presentation.handle(message);
                        }
                    } catch (error) {}
                });
                client.on("error", function() {});
            });
            controlServer = server;
            server.on("error", function(error) {
                controlError = String(error);
                controlServer = null;
                finishReady();
            });
            server.listen(socketPort + 1, "127.0.0.1", function() {
                controlReady = true;
                announceReady();
                finishReady();
            });
        } catch (error) { controlError = String(error); finishReady(); }
    }

    function finishReady() {
        var callbacks = readyCallbacks;
        readyCallbacks = [];
        callbacks.forEach(function(callback) { callback({ok:controlReady && !controlError, error:controlError,
            native_guests:guestStatus()}); });
    }

    function guestStatus() {
        return nativeGuests ? {prefetch:nativeGuests.status('prefetch'),embedded:nativeGuests.status('embedded')} : {};
    }

    function snapshot() {
        try {
            var scene = typeof SceneManager !== "undefined" ? SceneManager._scene : null;
            var message = scene && scene._messageWindow;
            if (!message || typeof $gameMessage === "undefined" || !$gameMessage) return;
            var raw = messageText();
            var choiceWindow = message._choiceListWindow || message._choiceWindow;
            var choices = choiceWindow && choiceWindow.active ? choiceSegments(choiceWindow,message) : [];
            if (!raw && !choices.length) return;
            // Recover the actual waiting interpreter, rather than replaying an
            // event or changing its index to obtain the current dialogue.
            var candidates = [];
            if (typeof $gameMap !== "undefined" && $gameMap) {
                candidates.push($gameMap._interpreter);
                ($gameMap._commonEvents || []).forEach(function(event) { candidates.push(event._interpreter); });
            }
            if (typeof $gameTroop !== "undefined" && $gameTroop) candidates.push($gameTroop._interpreter);
            lastInterpreter = null;
            candidates.forEach(function(interpreter) {
                while (interpreter) {
                    if (interpreter._waitMode === "message") lastInterpreter = interpreter;
                    interpreter = interpreter._childInterpreter;
                }
            });
            lastSignature = "";
            lastMessageSegment = makeSegment(raw, message, "", false);
            prefetchWindow = message;
            prefetchInterpreter = freezeInterpreter(lastInterpreter);
            if (choices.length) setChoiceMenu(choiceWindow,choices);
            var stateVersion=emitCurrent(lastMessageSegment, choices, choices.length > 0, choices.length ? [] : interpreterPrefetch(message));
            if(presentation)presentation.beginPage(resolveRaw(message,raw),currentLocation,stateVersion);
        } catch (error) {}
    }

    function announceReady() {
        if (nativeGuests && prefetchLimit > 0) nativeGuests.acquire('prefetch');
        send({type:"hook_ready", prefetch_control:true, prefetch_modes:true, game_extensions:1,
              native_guests:nativeGuests ? {prefetch:nativeGuests.status('prefetch'),embedded:nativeGuests.status('embedded')} : {},
              capabilities:["dialogue", "speaker", "choices", "prefetch", "offline_scan"]});
        send({type:"runtime_ready"});
        if (presentation) presentation.ready();
        snapshot();
    }

    root.__renpyLensBridge = {
        ready: function(callback) {
            if (controlReady || controlError) callback({ok:controlReady && !controlError, error:controlError,native_guests:guestStatus()});
            else readyCallbacks.push(callback);
        },
        reconnect: function(next) {
            extensions.close();
            if (presentation) presentation.reset();
            var oldPort = socketPort;
            socketPort = Number(next.socketPort || 19876);
            sessionId = String(next.sessionId || "");
            extensionSession = String(Date.now()) + ":" + Math.random();
            if (nativeGuests) nativeGuests.reset(extensionSession);
            prefetchLimit = Number(next.prefetchLimit === undefined ? 19 : next.prefetchLimit);
            prefetchMode = 'advanced'; prefetchGeneration = null;
            prefetchWindow = null; prefetchInterpreter = null;
            if (oldPort === socketPort && controlReady) { announceReady(); return; }
            var old = controlServer;
            controlServer = null; controlReady = false; controlError = "";
            if (old) old.close(setupControlServer);
            else setupControlServer();
        }
    };



    function actorName(id) {
        try {
            var actor = $gameActors.actor(Number(id));
            return actor ? String(actor.name() || "") : "";
        } catch (error) {
            return "";
        }
    }

    function partyName(index) {
        try {
            var member = $gameParty.members()[Number(index) - 1];
            return member ? String(member.name() || "") : "";
        } catch (error) {
            return "";
        }
    }

    function tokenData(raw) {
        var values = {};
        var source = String(raw || "").replace(/\r\n?/g, "\n");
        source = source.replace(/<br\s*\/?>/gi, "\n");
        source = source.replace(/\\(V|N|P)\[(\d+)\]/gi, function(match, kind, id) {
            kind = String(kind).toUpperCase();
            id = String(Number(id));
            var token = "⟦RL_" + kind + "_" + id + "⟧";
            try {
                if (kind === "V") values[token] = String($gameVariables.value(Number(id)));
                if (kind === "N") values[token] = actorName(id);
                if (kind === "P") values[token] = partyName(id);
            } catch (error) {
                values[token] = "";
            }
            return token;
        });
        source = source.replace(/\\G\b/gi, function() {
            var token = "⟦RL_G⟧";
            values[token] = typeof TextManager !== "undefined" ? String(TextManager.currencyUnit || "") : "";
            return token;
        });
        // Variable/name/currency escapes above carry translatable values. Any
        // remaining letter command is presentation or flow control (colour,
        // icon, wait, word wrap, name-box layout, plugin-specific effects...).
        // Strip it so it cannot make a variable-backed message look like it
        // contains literal text. Match command structure, not a game-specific
        // list such as only `\\w[5]`.
        source = source.replace(/\\[A-Z]+(?:\[[^\]]*\]|<[^>]*>)?/gi, "");
        source = source.replace(/\\[.\\|!><^{}]/g, "");
        source = source.replace(/<\/?(?:WordWrap|CENTER|LEFT|RIGHT|TOP|MIDDLE|BOTTOM)>/gi, "");
        source = source.replace(/[ \t]+\n/g, "\n").trim();
        return { source: source, token_values: values };
    }

    function stripRendered(text) {
        var value = String(text || "").replace(/<br\s*\/?>/gi, "\n");
        value = value.replace(/\x1b[A-Z]+(?:\[[^\]]*\]|<[^>]*>)?/gi, "");
        value = value.replace(/\x1b[.\\|!><^{}]/g, "");
        value = value.replace(/<\/?(?:WordWrap|CENTER|LEFT|RIGHT|TOP|MIDDLE|BOTTOM)>/gi, "");
        return value.replace(/[ \t]+\n/g, "\n").trim();
    }

    function resolveLayout(windowObject, raw) {
        try {
            // Message plugins may update rendering state (for example
            // `_wordWrap`) while converting escape characters.  Do the
            // extraction on a shadow object so inspecting current or
            // prefetched dialogue cannot alter the live message window.
            var conversionWindow = Object.create(windowObject);
            return windowObject.convertEscapeCharacters.call(conversionWindow,String(raw || ""));
        } catch (error) {
            return String(raw || "");
        }
    }

    function resolveRaw(windowObject, raw) {
        return stripRendered(resolveLayout(windowObject,raw));
    }

    function isVariableOnlySource(source) {
        var value = String(source || "");
        if (!/⟦RL_V_\d+⟧/.test(value)) return false;
        value = value.replace(/⟦RL_V_\d+⟧/g, "");
        // Be defensive if this helper receives text which has not gone
        // through tokenData yet.
        value = value.replace(/\\[A-Z]+(?:\[[^\]]*\]|<[^>]*>)?/gi, "");
        value = value.replace(/\\[.\\|!><^{}]/g, "");
        return value.trim() === "";
    }

    var bitmapFontFiles = Object.create(null);
    function bitmapFontFile(family) {
        if (typeof document === "undefined" || !document.baseURI || typeof URL !== "function") return "";
        var base = new URL(".", document.baseURI);
        function relative(src, from) {
            if (!src) return "";
            var path = new URL(src, from);
            return path.href.indexOf(base.href) === 0 ? decodeURIComponent(path.href.slice(base.href.length)) : "";
        }
        if (typeof FontManager !== "undefined" && FontManager._urls && FontManager._states[family] === "loaded")
            return relative(FontManager._urls[family], base);
        if (engine !== 'rpgmaker_mv') return "";
        if (bitmapFontFiles[family]) return bitmapFontFiles[family];
        for (var i=0;i<document.styleSheets.length;i++) {
            var sheet = document.styleSheets[i], rules;
            try {rules = sheet.cssRules;} catch (error) {continue;}
            for (var j=0;rules && j<rules.length;j++) {
                var rule = rules[j];
                if (rule.type !== 5 || rule.style.getPropertyValue('font-family').replace(/^['"]|['"]$/g,'') !== family) continue;
                var src = /^url\((?:"([^"]+)"|'([^']+)'|([^()]+))\)(?:\s+format\([^)]*\))?$/.exec(rule.style.getPropertyValue('src'));
                if (src) return (bitmapFontFiles[family] = relative(src[1] || src[2] || src[3], sheet.href || base));
            }
        }
        return "";
    }

    function bitmapTypography(bitmap) {
        if (!bitmap || typeof bitmap.fontFace !== "string") return null;
        var match = /^\s*(?:"([^"]+)"|'([^']+)'|([^,]+))/.exec(bitmap.fontFace);
        var family = match && (match[1] || match[2] || match[3]).trim();
        if (!family) return null;
        var style = (bitmap.fontBold ? "Bold" : "") + (bitmap.fontItalic ? " Italic" : "");
        var generic = /^(serif|sans-serif|cursive|fantasy)$/i.test(family) && !(match[1] || match[2]);
        var file = generic ? "" : bitmapFontFile(family);
        return {font:{id:generic ? "css:"+family.toLowerCase() : "rpgmaker:"+JSON.stringify([family,style.trim(),file]),
            family:family,style:style.trim(),file:file}};
    }

    function actorReference(value) {
        var match = /^\\N\[(\d+)\]$/i.exec(value.trim());
        return match && Number(match[1]) > 0 && actorName(match[1]) ? Number(match[1]) : 0;
    }

    function extractSpeaker(raw, windowObject, live) {
        var text = String(raw || "");
        var speaker = "";
        var actorId = 0;
        try {
            if ($gameMessage.speakerName) {
                speaker = String($gameMessage.speakerName() || "");
                actorId = live ? actorReference(speaker) : 0;
                if (actorId) speaker = actorName(actorId);
            }
        } catch (error) {}

        if (!speaker && windowObject && windowObject._nameWindow) {
            var nameWindow = windowObject._nameWindow;
            speaker = String(nameWindow._lastNameText || nameWindow._text || "");
            actorId = live ? actorReference(speaker) : 0;
            speaker = resolveRaw(windowObject, speaker);
        }

        var nameBox = text.match(/^\s*\\(?:N|N[1-5]|NC|NR)<([^>]+)>\s*/i);
        if (!speaker && nameBox) {
            actorId = actorReference(nameBox[1]);
            speaker = resolveRaw(windowObject, nameBox[1]);
        }
        if (nameBox) text = text.slice(nameBox[0].length);

        var actorPrefix = text.match(/^\s*\\N\[(\d+)\]\s*[:：]\s*/i);
        if (!speaker && actorPrefix) {
            speaker = actorName(actorPrefix[1]);
            actorId = speaker && Number(actorPrefix[1]) > 0 ? Number(actorPrefix[1]) : 0;
        }
        if (actorPrefix) text = text.slice(actorPrefix[0].length);

        var bracket = text.match(/^\s*【([^】\r\n]{1,80})】\s*/);
        if (!speaker && bracket) speaker = bracket[1].trim();
        if (bracket) text = text.slice(bracket[0].length);

        return { speaker: stripRendered(speaker), text: text, actorId:actorId };
    }

    function makeSegment(raw, windowObject, speakerHint, italic, resolveVariableOnly) {
        var extracted = extractSpeaker(raw, windowObject, resolveVariableOnly !== false);
        if (speakerHint) {
            var rawHint = String(speakerHint);
            extracted.actorId = actorReference(rawHint);
            extracted.speaker = extracted.actorId ? actorName(extracted.actorId) : rawHint;
        }
        var tokens = tokenData(extracted.text);
        var displayText = resolveRaw(windowObject, extracted.text);
        var variableOnly = isVariableOnlySource(tokens.source);

        // Some RPG Maker games (including NLT titles) put the complete current
        // line in a game variable and make the message command just `\V[n]`.
        // Sending only our protected token asks the model to preserve it, so
        // the untranslated variable value is restored afterwards. Translate
        // the resolved visible line instead. Future values cannot be known
        // during interpreter prefetch, so callers can disable this expansion.
        if (variableOnly && resolveVariableOnly !== false && displayText) {
            tokens.source = displayText;
            tokens.token_values = {};
        }
        return {
            source: tokens.source,
            display_text: displayText,
            token_values: tokens.token_values,
            who: stripRendered(extracted.speaker),
            character_id: extracted.actorId ? "rpgmaker:actor:"+extracted.actorId : "",
            italic: !!italic
        };
    }

    function commandScript(interpreter) {
        if (!interpreter || !interpreter._list) return "";
        var index = Number(interpreter._index || 0);
        var command = interpreter._list[index] || {};
        if (Number(command.code || 0) !== 355) return "";
        var params = command.parameters || [];
        var parts = [String(params[0] || "")];
        var cursor = index + 1;
        while (cursor < interpreter._list.length &&
                Number((interpreter._list[cursor] || {}).code) === 655) {
            var continuation = (interpreter._list[cursor] || {}).parameters || [];
            parts.push(String(continuation[0] || ""));
            cursor += 1;
        }
        return parts.join("\n");
    }

    function textReplacementRules(script) {
        var rules = [];
        var pattern = /\.replace\(\s*("(?:\\.|[^"\\])*")\s*,\s*("(?:\\.|[^"\\])*")\s*\)/g;
        var match;
        while ((match = pattern.exec(String(script || ""))) !== null) {
            try {
                rules.push([JSON.parse(match[1]), JSON.parse(match[2]), false]);
            } catch (error) {}
        }

        // A common localization pipeline also expands symbolic names with an
        // actor name or a game variable. Read only simple, unconditional,
        // literal-token regex replacements from scripts which the interpreter
        // actually executed; never eval a future event script.
        var code = String(script || "");
        if (!/\bif\s*\(/.test(code)) {
            var dynamic = /\.replace\(\s*\/([A-Za-z0-9_']+)\/g\s*,\s*(\$gameActors\.actor\(\s*(\d+)\s*\)\.name\(\)|\$gameVariables\.value\(\s*(\d+)\s*\))\s*\)/g;
            while ((match = dynamic.exec(code)) !== null) {
                try {
                    var replacement = match[3] !== undefined
                        ? actorName(match[3])
                        : String($gameVariables.value(Number(match[4])) || "");
                    if (replacement) rules.push([match[1], replacement, true]);
                } catch (error) {}
            }
        }
        return rules;
    }

    function applyLiteralReplacements(value, rules) {
        var result = String(value || "");
        (rules || []).forEach(function(rule) {
            var source = String(rule[0] || "");
            if (!source) return;
            var replacement = String(rule[1] || "");
            if (rule[2]) {
                result = result.split(source).join(replacement);
            } else {
                var index = result.indexOf(source);
                if (index >= 0) {
                    result = result.slice(0, index) + replacement +
                        result.slice(index + source.length);
                }
            }
        });
        return result;
    }

    function scriptLiteral(script) {
        var assignment = String(script || '').match(
            /\$gameVariables\.setValue\(\s*\d+\s*,\s*("(?:\\.|[^"\\])*")\s*\)/
        );
        if (!assignment) return "";
        try {return JSON.parse(assignment[1]);} catch(error) {return '';}
    }

    // Base identity of an assignment which really executed. This does not
    // inspect future commands and stays available with prefetch disabled.
    function executedDialogue(command, replacementRules) {
        if (!command || Number(command.code || 0) !== 355) return "";
        var params = command.parameters || [];
        try {
            var value = applyLiteralReplacements(
                scriptLiteral(params[0]), replacementRules
            );
            // Some event systems encode compact speaker/portrait/expression
            // metadata before the first dot. Its alphabet and separators vary
            // by game (for example `Br,fr,op.` or `HeSaOp#>.`), so recognize
            // the structural envelope instead of a particular game's codes.
            var encoded = value.match(
                /^[^\s.]{2,32}\.(.+)$/
            );
            return encoded ? encoded[1].trim() : "";
        } catch (error) {
            return "";
        }
    }

    // List ownership distinguishes event pages and common events which share
    // the same interpreter coordinates (in particular event 0).
    function dialogueListOwner(interpreter) {
        var list = interpreter._list, eventId = interpreter._eventId;
        if (!list) return null;
        var event = typeof $dataMap !== 'undefined' && $dataMap && $dataMap.events && $dataMap.events[eventId];
        if (event && event.pages) {
            var page = event.pages.findIndex(function(candidate) { return candidate && candidate.list === list; });
            if (page >= 0) return ['map', interpreter._mapId, eventId, page];
        }
        var common = typeof $dataCommonEvents !== 'undefined' && $dataCommonEvents;
        if (common) {
            var commonId = common.findIndex(function(candidate) { return candidate && candidate.list === list; });
            if (commonId > 0) return ['common', interpreter._mapId, commonId];
        }
        return null;
    }

    function dialogueSite(interpreter, index) {
        var path = [];
        for (var cursor = interpreter; cursor; cursor = cursor._renpyLensParentInterpreter) {
            var owner = dialogueListOwner(cursor);
            if (!owner || !cursor._list[index]) return '';
            var branches = cursor._branch || {};
            var choices = [];
            var levels = Object.keys(branches).sort();
            for (var i = 0; i < levels.length; i++) {
                var value = branches[levels[i]];
                if (typeof value !== 'boolean' && !Number.isInteger(value)) return '';
                choices.push([levels[i], value]);
            }
            path.unshift([owner, index, choices]);
            index = cursor._renpyLensParentIndex;
        }
        return path.length ? 'rpgmaker-dialogue/v1/' + JSON.stringify(path) : '';
    }

    function dialogueLocation(interpreter, index) {
        if (index === undefined) index = interpreter._index;
        var location = {map:interpreter._mapId, event:interpreter._eventId, command:index, depth:interpreter._depth};
        var site = dialogueSite(interpreter, location.command);
        if (site) location.dialogue_site = site;
        return location;
    }

    // GPL-3.0-only. Event traversal from RenpyLens v1.6.0. Current segment
    // and occurrence identities are supplied by the bridge shared with native mode.
    function basicInterpreterPrefetch(windowObject, origin) {
        var items = [], interpreter = origin;
        var boundaries = {102:1,111:1,112:1,113:1,115:1,119:1,201:1,301:1};
        var rules = origin && origin._renpyLensTextReplacements || [];
        while (interpreter && interpreter._list && items.length < 60) {
            var list = interpreter._list;
            var index = Number(interpreter._index || 0) + (interpreter === origin ? 1 : 0);
            while (index < list.length && items.length < 60) {
                var command = list[index] || {}, code = Number(command.code || 0);
                if (boundaries[code]) break;
                var cursor = index + 1, segment = null;
                if (code === 101) {
                    var lines = [], params = command.parameters || [];
                    while (cursor < list.length && Number((list[cursor] || {}).code) === 401) {
                        lines.push(String((list[cursor].parameters || [])[0] || ''));
                        cursor++;
                    }
                    segment = makeSegment(lines.join('\n'),windowObject,params[4] || '',false,false);
                    if (isVariableOnlySource(segment.source)) segment = null;
                } else {
                    var literal = executedDialogue(command, rules);
                    if (literal) segment = makeSegment(literal,windowObject,'',false,false);
                }
                if (segment && segment.source) {
                    var location = {map:interpreter._mapId,event:interpreter._eventId,command:index,depth:interpreter._depth};
                    var site = dialogueSite(interpreter,index);
                    if (site) location.dialogue_site = site;
                    segment.location = location;
                    items.push(segment);
                }
                index = cursor;
            }
            interpreter = interpreter._renpyLensParentInterpreter || null;
        }
        return items;
    }

    function freezeInterpreter(interpreter) {
        if (!interpreter) return null;
        return Object.assign(Object.create(interpreter), {_list:interpreter._list,_index:interpreter._index,
            _branch:Object.assign({},interpreter._branch),_renpyLensParentInterpreter:freezeInterpreter(interpreter._renpyLensParentInterpreter)});
    }

    function commonEventFrame(interpreter, index, id) {
        if (!Number.isInteger(id) || id <= 0 || typeof $dataCommonEvents === 'undefined' ||
                typeof $gameMap === 'undefined' || !$gameMap || !Number.isInteger($gameMap._mapId)) return null;
        var event = $dataCommonEvents && $dataCommonEvents[id];
        if (!event || !Array.isArray(event.list) || !(interpreter._depth < 8)) return null;
        for (var cursor = interpreter; cursor; cursor = cursor._renpyLensParentInterpreter) {
            if (cursor._list === event.list) return null;
        }
        return {_list:event.list, _index:0, _depth:interpreter._depth + 1, _branch:{},
            _mapId:$gameMap._mapId, _eventId:interpreter._mapId === $gameMap._mapId ? interpreter._eventId : 0,
            _renpyLensParentInterpreter:interpreter, _renpyLensParentIndex:index};
    }

    function interpreterPrefetch(windowObject, origin) {
        if (prefetchLimit <= 0 || prefetchMode === 'off') return [];
        if (origin === undefined) origin = lastInterpreter;
        if (prefetchMode === 'basic') return basicInterpreterPrefetch(windowObject, origin);
        var guest=nativeGuests && nativeGuests.current('prefetch');
        if(!guest || !guest.handle)return [];
        try {
            var commonEventsReady = typeof $dataCommonEvents !== 'undefined' && $dataCommonEvents &&
                typeof $gameMap !== 'undefined' && $gameMap && Number.isInteger($gameMap._mapId);
            return guest.module.predict(guest.handle,guest.scope,origin,windowObject,
                {segment:makeSegment, variableOnly:isVariableOnlySource, literal:scriptLiteral,
                    commonEvent:commonEventsReady ? commonEventFrame : null, location:dialogueLocation},prefetchLimit);
        } catch(error) {
            nativeGuests.fail('prefetch','guest-operation-failed');
            return [];
        }
    }

    function emitCurrent(segment, choices, menuActive, prefetch) {
        choices = choices || [];
        var payload = {
            type: "current",
            who: segment ? segment.who : "",
            what: segment ? segment.display_text : "",
            italic: segment ? segment.italic : false,
            choices: choices.map(function(item) { return item.display_text; }),
            menu_active: !!menuActive,
            current_segment: segment,
            history_position: {visit:currentVisit},
            location: currentLocation,
            node_id: menuActive ? currentMenu : currentDialogueNode,
            choice_segments: choices,
            prefetch: prefetch || []
        };
        if (prefetchGeneration !== null) payload.prefetch_generation = prefetchGeneration;
        if (menuActive) { prefetchWindow = null; prefetchInterpreter = null; }
        var signature = JSON.stringify([currentVisit, currentLocation, payload.who, payload.what, payload.choices,
            payload.menu_active, segment && segment.character_id]);
        if (signature === lastSignature) return eventSequence;
        lastSignature = signature;
        send(payload);
        currentStateVersion = payload.state_version;
        return payload.state_version;
    }



    var originalSetupChild = Game_Interpreter.prototype.setupChild;
    if (typeof originalSetupChild === "function") {
        Game_Interpreter.prototype.setupChild = function() {
            var result = originalSetupChild.apply(this, arguments);
            if (this._childInterpreter) {
                this._childInterpreter._renpyLensParentInterpreter = this;
                this._childInterpreter._renpyLensParentIndex = this._index;
                this._childInterpreter._renpyLensTextReplacements = [];
            }
            return result;
        };
    }

    var originalCommand355 = Game_Interpreter.prototype.command355;
    if (typeof originalCommand355 === "function") {
        Game_Interpreter.prototype.command355 = function() {
            var script=commandScript(this), rules = textReplacementRules(script);
            var literalAssignment=/^\s*\$gameVariables\.setValue\(\s*\d+\s*,\s*"(?:\\.|[^"\\])*"\s*\)\s*;?\s*$/.test(script);
            var assigned = literalAssignment ? executedDialogue((this._list || [])[this._index],this._renpyLensTextReplacements) : "";
            var assignmentLocation = assigned ? dialogueLocation(this) : null;
            var result = originalCommand355.apply(this, arguments);
            if(assigned)this._renpyLensAssignedDialogue={source:assigned,location:assignmentLocation};
            if (rules.length) {
                // Nested message-filter common events should inform the
                // message interpreter which later builds the prefetch list.
                var target = this;
                while (target) {
                    if (!target._renpyLensTextReplacements) {
                        target._renpyLensTextReplacements = [];
                    }
                    Array.prototype.push.apply(target._renpyLensTextReplacements, rules);
                    target = target._renpyLensParentInterpreter || null;
                }
            }
            return result;
        };
    }

    var originalCommand101 = Game_Interpreter.prototype.command101;
    Game_Interpreter.prototype.command101 = function() {
        if (!$gameMessage.isBusy()) {
            lastInterpreter = this;
            currentVisit = "rpgmaker/" + ++dialogueVisit;
            currentLocation = dialogueLocation(this);
            this._renpyLensVisit = currentVisit;
            this._renpyLensLocation = currentLocation;
            var branch = this._list && this._list[this._index-1];
            var command = this._list && this._list[this._index];
            // Only the first text command directly inside the selected
            // branch has a self-contained menu context that can be replayed.
            currentDialogueNode = selectedChoice && selectedChoice.interpreter === this &&
                branch && branch.code === 402 && command && command.indent === branch.indent+1 &&
                this._branch[branch.indent] === branch.parameters[0]
                ? branchSitePrefix+JSON.stringify([selectedChoice.menu,branch.parameters[0],this._index,
                    selectedChoice.choice,selectedChoice.prompt]) : "";
            selectedChoice = null;
            lastMessageSegment = null;
        }
        return originalCommand101.apply(this, arguments);
    };

    var originalStartMessage = Window_Message.prototype.startMessage;
    Window_Message.prototype.startMessage = function() {
        var result = originalStartMessage.apply(this, arguments);
        var raw = "";
        try { raw = messageText(); } catch (error) {}
        if (!currentVisit) currentVisit = "rpgmaker/" + ++dialogueVisit;
        lastMessageSegment = makeSegment(raw, this, "", false);
        var typography = bitmapTypography(this.contents);
        if (typography) lastMessageSegment.typography = typography;
        // A common event may render a literal assigned by its parent. Use
        // that executed assignment's location only when its resolved body
        // matches this actual page, keeping forecast and live identities equal.
        var origin=lastInterpreter, assignedLocation=null;
        while(origin) {
            var assigned=origin._renpyLensAssignedDialogue;
            if(!assignedLocation && assigned && assigned.source===lastMessageSegment.display_text)assignedLocation=assigned.location;
            delete origin._renpyLensAssignedDialogue;
            origin=origin._renpyLensParentInterpreter || null;
        }
        if(assignedLocation)currentLocation=assignedLocation;
        prefetchWindow = this;
        prefetchInterpreter = freezeInterpreter(lastInterpreter);
        var stateVersion=emitCurrent(lastMessageSegment, [], false, interpreterPrefetch(this));
        if(presentation)presentation.beginPage(resolveRaw(this,raw),currentLocation,stateVersion);
        return result;
    };

    function choiceSegments(choiceWindow, windowObject) {
        return (choiceWindow._list || []).map(function(entry,index) {
            var choice = makeSegment(String(entry.name || ""), windowObject, "", false);
            var typography = bitmapTypography(choiceWindow.contents);
            if (typography) choice.typography = typography;
            choice.choice_index = index;
            return choice;
        });
    }
    function setChoiceMenu(choiceWindow, choices) {
        if (!currentVisit) currentVisit = "rpgmaker/" + ++dialogueVisit;
        currentMenu = currentMenu || "rpgmaker-menu/" + currentVisit;
        currentChoiceWindow = choiceWindow;
        currentChoices = choices;
    }
    var originalChoiceStart = Window_ChoiceList.prototype.start;
    Window_ChoiceList.prototype.start = function() {
        var result = originalChoiceStart.apply(this, arguments);
        var windowObject = this._messageWindow || null;
        var choices = choiceSegments(this,windowObject);
        setChoiceMenu(this,choices);
        emitCurrent(lastMessageSegment || makeSegment("", windowObject, "", false), choices, true, []);
        return result;
    };

    if (typeof Game_Message !== "undefined") {
        var originalMessageClear = Game_Message.prototype.clear;
        Game_Message.prototype.clear = function() {
            var result = originalMessageClear.apply(this, arguments);
            currentVisit = null; currentLocation = null; lastMessageSegment = null;
            currentDialogueNode = "";
            currentMenu = ""; currentChoiceWindow = null; currentChoices = [];
            return result;
        };
    }
    var originalSetupChoices = Game_Interpreter.prototype.setupChoices;
    if (typeof originalSetupChoices === "function") {
        Game_Interpreter.prototype.setupChoices = function() {
            lastInterpreter = this;
            selectedChoice = null;
            currentChoiceWindow = null; currentChoices = [];
            if (!currentVisit) {
                currentVisit = "rpgmaker/" + ++dialogueVisit;
                currentLocation = {map:this._mapId, event:this._eventId, command:this._index, depth:this._depth};
            }
            var commands = [], rootInterpreter = this;
            while (rootInterpreter._renpyLensParentInterpreter) {
                commands.unshift(rootInterpreter._index);
                rootInterpreter = rootInterpreter._renpyLensParentInterpreter;
            }
            commands.unshift(rootInterpreter._index);
            var mapEvent = typeof $gameMap !== "undefined" && $gameMap.event && $gameMap.event(rootInterpreter._eventId);
            currentMenu = rootInterpreter._mapId > 0 && rootInterpreter._eventId > 0
                ? choiceSitePrefix + JSON.stringify([rootInterpreter._mapId,rootInterpreter._eventId,
                    mapEvent ? mapEvent._pageIndex : null,commands]) : "";
            return originalSetupChoices.apply(this, arguments);
        };
    }
    var originalChoiceOk = Window_ChoiceList.prototype.callOkHandler;
    if (typeof originalChoiceOk === "function") {
        Window_ChoiceList.prototype.callOkHandler = function() {
            var index = this.index(), row = (this._list || [])[index];
            if (row) {
                var choice = makeSegment(String(row.name || ""),this._messageWindow,"",false);
                var prompt = lastMessageSegment;
                if (currentMenu.indexOf(choiceSitePrefix) === 0 && this === currentChoiceWindow) {
                    selectedChoice = {interpreter:lastInterpreter,menu:currentMenu,choice:[choice.source,choice.display_text],
                        prompt:prompt && prompt.source ? [prompt.source,prompt.display_text,prompt.who] : null};
                }
                send({type:"menu_selected", node_id:currentMenu, choice_index:index, choice_segment:choice});
            }
            return originalChoiceOk.apply(this, arguments);
        };
    }
    if (typeof DataManager !== "undefined") {
        ["createGameObjects", "extractSaveContents"].forEach(function(name) {
            var original = DataManager[name];
            if (typeof original !== "function") return;
            DataManager[name] = function() {
                // Title and save-preview plugins can construct game objects
                // repeatedly before establishing a dialogue or choice route.
                var hadRoute = !!(currentVisit || lastSignature);
                var result = original.apply(this, arguments);
                currentVisit = null; currentLocation = null; currentMenu = "";
                currentChoiceWindow = null; currentChoices = [];
                selectedChoice = null; currentDialogueNode = "";
                lastInterpreter = null; lastMessageSegment = null; lastSignature = "";
                if (hadRoute) {
                    if (presentation) presentation.invalidate();
                    send({type:"route_invalidated", reason:name === "extractSaveContents" ? "load" : "start"});
                }
                return result;
            };
        });
    }

    if (root.addEventListener) root.addEventListener('unload',function() {
        if (nativeGuests) nativeGuests.reset(extensionSession+':closed');
        if (presentation) presentation.reset();
    });
    setupControlServer();

})();
