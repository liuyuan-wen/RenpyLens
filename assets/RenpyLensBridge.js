// RENPYLENS_MANAGED_FILE: rpgmaker-bridge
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

    // Local equivalents for APIs absent in Chromium 41 / NW.js 0.12.
    function assign(target) {
        for(var i=1;i<arguments.length;i++) {
            var source=arguments[i];
            if(source)Object.keys(source).forEach(function(key){target[key]=source[key];});
        }
        return target;
    }
    function characters(value) {
        if(typeof value!=='string')return Array.prototype.slice.call(value);
        var out=[];
        for(var i=0;i<value.length;i++) {
            var code=value.charCodeAt(i), size=code>=0xd800 && code<=0xdbff && i+1<value.length &&
                value.charCodeAt(i+1)>=0xdc00 && value.charCodeAt(i+1)<=0xdfff ? 2 : 1;
            out.push(value.substr(i,size));i+=size-1;
        }
        return out;
    }
    function finite(value) {return typeof value==='number' && isFinite(value);}
    function integer(value) {return finite(value) && Math.floor(value)===value;}
    function firstIndex(values,predicate) {
        for(var i=0;i<values.length;i++)if(predicate(values[i],i))return i;
        return -1;
    }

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
        var indexPath = io(path.join(root,'index.json'));
        if (!fs.existsSync(indexPath)) unavailable('guest-not-deployed');
        var index = JSON.parse(fs.readFileSync(indexPath,'utf8'));
        if (index.owner !== 'RenpyLens native guest 1') unavailable('guest-directory-not-owned');
        var families = index.nwjs && index.nwjs[capability] || {};
        if (!Object.keys(families).length) unavailable('guest-not-deployed');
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
            if (!state.handle) unavailable('guest-handle-unavailable');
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
            try { stop(capability); } catch (error) { /* The failed handle is being discarded. */ }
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

    var root = typeof window !== "undefined" ? window : Function('return this')();
    var PLUGIN_NAME = "RenpyLensBridge";
    var parameters = root.__renpyLensAttachParameters || PluginManager.parameters(PLUGIN_NAME) || {};
    delete root.__renpyLensAttachParameters;
    if (root.__renpyLensBridge) {
        root.__renpyLensBridge.reconnect(parameters);
        return;
    }
    var socketPort = Number(parameters.socketPort || 19876);
    var sessionId = String(parameters.sessionId || "");
    if (typeof process !== 'undefined' && process.env && process.env.RENPYLENS_RPGM_SESSION)
        sessionId = String(process.env.RENPYLENS_RPGM_SESSION);
    var extensionSession = String(Date.now()) + ":" + Math.random();
    var routeRevision = 0;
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
    function sameMessageLocation(a,b) {
        if (!a || !b) return a===b;
        var slot=a.message_slot, other=b.message_slot;
        return a.map===b.map && a.event===b.event && a.command===b.command && a.depth===b.depth &&
            a.dialogue_site===b.dialogue_site && slot && other && slot.kind===other.kind &&
            slot.source===other.source && slot.prefix===other.prefix && slot.who===other.who &&
            slot.character_id===other.character_id;
    }
    var lastMessageSegment = null;
    var lastInterpreter = null;
    var interpreterMeta = new WeakMap();
    function metaFor(interpreter) {
        var meta = interpreterMeta.get(interpreter);
        if (!meta) {
            meta = {parent:null, replacements:[]};
            interpreterMeta.set(interpreter, meta);
        }
        return meta;
    }
    var lastSignature = "";
    var dialogueVisit = 0, eventSequence = 0, currentStateVersion = null;
    var currentVisit = null, currentLocation = null, currentMenu = "";
    var currentChoiceWindow = null, currentChoices = [];
    var selectedChoice = null, currentDialogueNode = "";
    var menuLocation = null, menuPrompt = null;
    // Reuse translations by script location, speaker, source and token values
    // across saves, revisits, choices and battles without route-history drift.
    function routeContext() {
        return 'rpgmaker-route/v1/[]';
    }
    function canonicalBinding(value) {
        if (Array.isArray(value)) return '[' + value.map(canonicalBinding).join(', ') + ']';
        if (value && typeof value === 'object') return '{' + Object.keys(value).sort().map(function(key) {
            return canonicalBinding(key) + ': ' + canonicalBinding(value[key]);
        }).join(', ') + '}';
        return JSON.stringify(value).replace(/[\u007f-\uffff]/g, function(ch) {
            return '\\u' + ('0000' + ch.charCodeAt(0).toString(16)).slice(-4);
        });
    }
    function dialogueBinding(segment) {
        if (!segment || !currentLocation || !currentLocation.dialogue_site || !routeContext()) return null;
        return {location:currentLocation,route_context:routeContext(),speaker:segment.who,
            character_id:segment.character_id,token_values:segment.token_values || {}};
    }
    var choiceSitePrefix = "rpgmaker-menu/site/", branchSitePrefix = "rpgmaker-branch/site/";
    var controlServer = null, controlPort = null, controlReady = false, controlError = "", readyCallbacks = [];
    var readyRetryTimer = null, readyRetryIndex = 0, readyAcknowledged = false;
    var readyRetryDelays = [1000, 2500, 5000];
    var extensions = createGameExtensions(send);
    var presentation = createPresentation();

    // Keep the game bitmaps and command inputs original. Only the texture
    // consumed by the window sprite is replaced, and redrawing replays drawing
    // primitives, never an interpreter or a message's wait/pause handlers.
    function createPresentation() {
        if (typeof Bitmap === "undefined" || typeof Window_Base === "undefined" || typeof SceneManager === "undefined") return null;
        var states = new WeakMap(), active = [], units = Object.create(null);
        var redrawTranslations = new Map(), redrawRevision = 0;
        var redrawFonts = new Map(), preparedFonts = new Map(), fontGeneration = -1;
        var historyEdits = new Map();
        var choiceDraw = null, interfaceDraw = null;
        function historyKey(visit, source) {
            return JSON.stringify(["history",sessionId,visit,source]);
        }
        function rememberHistory(slot, visit, segment, source, translation, fonts, coverage) {
            if (visit && segment && segment.who !== segment.display_text &&
                    (slot === "dialogue" && source === segment.display_text || slot === "speaker" && source === segment.who))
                saveRedrawTranslation(historyKey(visit,source),translation,fonts,false,null,coverage);
        }
        // YEP retains a bounded list of strings. Associate the actual append and
        // list position with a visit. Text alone cannot identify a reopened log.
        function bindMessageBacklog() {
            if (typeof Window_MessageBacklog === "undefined" || typeof Game_System === "undefined") return;
            var proto = Window_MessageBacklog.prototype, system = Game_System.prototype;
            var append = system.addMessageBacklog, build = proto.makeCommandList, draw = proto.drawItem;
            var extended = proto.drawTextEx, start = Window_Message.prototype.startMessage;
            if (!append || !build || !draw || !extended || !system.getMessageBacklog) return;
            var lists = new WeakMap(), bindings = new WeakMap(), capturing = false, drawing;
            Window_Message.prototype.startMessage = function() {
                capturing = true;
                try {return start.apply(this,arguments);} finally {capturing = false;}
            };
            system.addMessageBacklog = function(text) {
                var log = this.getMessageBacklog(), length = log.length, logged = this.isMessageBacklogLoggingEnabled();
                var visit = capturing && currentVisit && text === messageText() ? currentVisit : null;
                var result = append.apply(this,arguments);
                if (!logged || !log.length || this.getMessageBacklog() !== log) return result;
                var rows = lists.get(log) || [];
                rows.length = length;
                rows.push({text:log[log.length-1],visit:visit,session:sessionId});
                lists.set(log,rows.slice(-log.length));
                return result;
            };
            proto.makeCommandList = function() {
                var result = build.apply(this,arguments), log = $gameSystem.getMessageBacklog();
                var rows = lists.get(log), group = -1;
                if (rows && rows.length === log.length) (this._list || []).forEach(function(row) {
                    if (row.symbol === "linebreak") group++;
                    else if (row.symbol === "text" && rows[group] && rows[group].text === log[group])
                        bindings.set(row,rows[group]);
                });
                return result;
            };
            proto.drawItem = function(index) {
                var prior = drawing;
                drawing = bindings.get(this._list[index]) || {};
                try {return draw.apply(this,arguments);} finally {drawing = prior;}
            };
            proto.drawTextEx = function(text) {
                if (!drawing || recording || !this.contents) return extended.apply(this,arguments);
                var source = resolveRaw(this,text);
                command(this.contents,"extended",Array.prototype.slice.call(arguments),{
                    source:source,layout:resolveLayout(this,text),properties:windowProperties(this),windowskin:this.windowskin,
                    history:true,historyKey:drawing.visit && drawing.session === sessionId && historyKey(drawing.visit,source)});
                recording++;
                try {return extended.apply(this,arguments);} finally {recording--;}
            };
        }
        bindMessageBacklog();
        var enabled = false, serial = 0, version = 0, publishedRows = null, recording = 0;
        var lastNativeError = '';
        var leaseId = '', leaseDeadline = 0, modeOrder = -1;
        var progress = null, verifiedSites = false, preparedRevision = 0, preparedView = null;
        var emptyFonts=[];
        var mirror=Object.create(null), mirrorScope=null, cacheRevision=null, cacheOrder=-1, staging=null, committed=null;
        var mirrorEpoch=0, mirrorLanguage=null;
        var defaultFonts=[], startupReason='absent';
        function mirrorKey(visit,role,binding,source) {
            return JSON.stringify([visit,role,canonicalBinding(binding),source]);
        }
        function exact(visit,role,binding,source) {
            if (!binding) return null;
            return mirroredSlot(mirrorKey(visit,role,binding,source));
        }
        function mirroredSlot(key) {
            var row=mirror[key];
            return row && !row.ambiguous && row.translation ? row : null;
        }
        function indexRows(rows, destination) {
            rows.forEach(function(row) {
                if (!row || typeof row.source!=='string' || typeof row.translation!=='string' ||
                        !row.binding || typeof row.visit!=='string' || typeof row.role!=='string') throw new Error('invalid-cache-unit');
                var key=mirrorKey(row.visit,row.role,row.binding,row.source), old=destination[key];
                if (old && canonicalBinding(old)!==canonicalBinding(row)) throw new Error('conflicting-cache-unit');
                destination[key]=row;
            });
        }
        function retireTranslations(preserveHistoryEdits) {
            pagePolicy('clear',{});
            invalidateRedrawTranslations();preparedView=null;
            if (!preserveHistoryEdits) historyEdits.clear();
            active.forEach(function(value) {
                var windowObject=value.closingWindow;
                // A closing window still submits its previous texture. Keep
                // those pixels until the window closes or the bitmap is
                // cleared, while immediately retiring all lookup state.
                value.retiringClose=!!(value.mirror && windowObject && windowObject.isClosing && windowObject.isClosing());
                var entries=value.commands.slice();
                if (value.dialogue) {
                    entries.push(value.dialogue);
                    if (value.dialogue.inlineName) entries.push(value.dialogue.inlineName);
                }
                entries.forEach(function(entry) {
                    entry.revision=++serial;delete entry.translation;delete entry.mirrorKey;
                    entry.appliedFonts=false;entry.lockedFamilies=null;entry.fonts=[];entry.coverage=null;
                });
                if (!value.retiringClose) restore(value);
                value.dirty=!value.retiringClose;
            });
            publishedRows=null;lastCapture=null;
        }
        function receiveCache(message) {
            var revision=message.cache_revision, scope=message.persistent_scope, count=message.part_count, part=message.part_index;
            if (!Array.isArray(revision) || revision.length!==4 || revision[2]!==extensionSession ||
                    !integer(revision[3]) || revision[3]<0 || !Array.isArray(scope) || scope.length!==4 ||
                    scope.some(function(value){return typeof value!=='string' || !value;}) ||
                    scope[0]!==revision[0] || scope[1]!==revision[1] ||
                    !integer(message.render_order) || !integer(count) || count<1 || count>65536 ||
                    !integer(part) || part<0 || part>=count || typeof message.replace!=='boolean' ||
                    !Array.isArray(message.units) || !Array.isArray(message.removed)) throw new Error('invalid-cache-sync');
            var epoch=message.render_scope_epoch || 0;
            if (!integer(epoch) || epoch<mirrorEpoch || epoch===mirrorEpoch && mirrorLanguage && revision[1]!==mirrorLanguage)
                throw new Error('stale-render-scope');
            var scopeChanged=epoch!==mirrorEpoch || canonicalBinding(scope)!==canonicalBinding(mirrorScope);
            if (message.render_order<cacheOrder) throw new Error('stale-cache-order');
            if (cacheRevision && !scopeChanged && revision[3]<cacheRevision[3]) throw new Error('stale-cache-revision');
            var header=canonicalBinding([scope,epoch,revision,message.base_revision || null,message.render_order,message.request_id,message.replace,count,
                typeof message.font_generation==='number' ? message.font_generation : null]);
            if (cacheRevision && !scopeChanged && revision[3]===cacheRevision[3]) {
                if (message.render_order===cacheOrder && committed && committed.header===header && committed.parts[part] &&
                        committed.parts[part].encoded===canonicalBinding([message.units,message.removed])) return true;
                if (!message.replace || message.render_order<=cacheOrder) throw new Error('stale-cache-revision');
            }
            if (!message.replace && (scopeChanged || !cacheRevision || canonicalBinding(message.base_revision)!==canonicalBinding(cacheRevision)))
                throw new Error('wrong-base');
            if (scopeChanged && !message.replace) throw new Error('scope-requires-replace');
            if (staging && staging.header!==header && message.render_order<=staging.order) throw new Error('conflicting-cache-stage');
            if (!staging || staging.header!==header) {
                var transfer=staging={header:header,order:message.render_order,parts:[],received:0};
                root.setTimeout(function(){if (staging===transfer) staging=null;},6000);
            }
            var encoded=canonicalBinding([message.units,message.removed]);
            if (staging.parts[part]) {
                if (staging.parts[part].encoded!==encoded) {staging=null;throw new Error('conflicting-cache-part');}
                return false;
            }
            staging.parts[part]={encoded:encoded,units:message.units,removed:message.removed};staging.received++;
            if (staging.received!==count) return false;
            var next=Object.create(null), additions=Object.create(null), removed=Object.create(null);
            if (!message.replace) Object.keys(mirror).forEach(function(key){next[key]=mirror[key];});
            staging.parts.forEach(function(chunk) {
                indexRows(chunk.units,additions);
                chunk.removed.forEach(function(key) {
                    if (!Array.isArray(key) || key.length!==4 || key.some(function(value){return typeof value!=='string';})) throw new Error('invalid-tombstone');
                    removed[JSON.stringify(key)]=true;
                });
            });
            Object.keys(removed).forEach(function(key){if(additions[key])throw new Error('conflicting-tombstone');delete next[key];});
            Object.keys(additions).forEach(function(key){next[key]=additions[key];});
            var sameLanguage = mirrorLanguage===revision[1];
            mirrorEpoch=epoch;mirrorLanguage=revision[1];
            if(scopeChanged && mirrorScope) {
                defaultFonts=[];Object.keys(privateFaces).forEach(forgetFace);
            }
            if (scopeChanged) {
                retireTranslations(sameLanguage);
                mirror=next;mirrorScope=scope.slice();cacheRevision=revision.slice();cacheOrder=message.render_order;committed=staging;staging=null;
            } else {
                // Exact mirror slots take precedence at lookup. Additions
                // cannot invalidate the rest of the verified route.
                var destructive=message.replace || Object.keys(removed).length>0;
                if (destructive) {
                    pagePolicy('clear',{});
                    preparedView=null;
                }
                if (destructive) invalidateRedrawTranslations(next,removed);
                else Object.keys(additions).forEach(function(key) {
                    if (redrawTranslations.delete(key)) {
                        redrawFonts.delete(key);
                        redrawRevision++;
                    }
                });
                mirror=next;mirrorScope=scope.slice();cacheRevision=revision.slice();cacheOrder=message.render_order;committed=staging;staging=null;
                active.forEach(function(value) {
                    var entries=value.commands.slice();
                    if (value.dialogue) {
                        entries.push(value.dialogue);
                        if (value.dialogue.inlineName) entries.push(value.dialogue.inlineName);
                    }
                    entries.forEach(function(entry) {
                        if (!entry.mirrorKey) return;
                        var nextText;
                        if (entry.mirrorKey==='ui') {
                            var uiRow=uiMirror(entry);
                            nextText=uiRow && uiRow.translation;
                        } else {
                            var lookupKey=entry.mirrorKey.indexOf('speaker:')===0 ? entry.mirrorKey.slice(8) : entry.mirrorKey;
                            var row=mirror[lookupKey];
                            nextText=entry.mirrorKey.indexOf('speaker:')===0
                                ? (row && !row.ambiguous && row.speaker && row.speaker.translation)
                                : (row && !row.ambiguous && row.translation);
                        }
                        if (!nextText) {
                            entry.revision=++serial;delete entry.translation;delete entry.mirrorKey;
                            entry.appliedFonts=false;entry.lockedFamilies=null;entry.fonts=[];entry.coverage=null;
                            value.dirty=true;
                        } else if (nextText!==entry.translation) {
                            entry.revision=++serial;delete entry.mirrorKey;entry.appliedFonts=false;value.dirty=true;
                        }
                    });
                });
                publishedRows=null;lastCapture=null;
            }
            if (enabled) collect();
            return true;
        }
        function revokeMirror(epoch,language,manual) {
            if (epoch < mirrorEpoch) return false;
            if (manual) historyEdits.clear();
            if (epoch > mirrorEpoch) {
                var preserveHistoryEdits = !manual && language===mirrorLanguage;
                mirrorEpoch=epoch;mirrorLanguage=language;
                mirror=Object.create(null);mirrorScope=null;cacheRevision=null;staging=null;committed=null;
                retireTranslations(preserveHistoryEdits);
            }
            return true;
        }
        function loadStartup() {
            try {
                var env=process.env, filename=env.RENPYLENS_STARTUP_RENDER, descriptor=env.RENPYLENS_STARTUP_DESCRIPTOR;
                if (!filename || !descriptor) return;
                var spec=JSON.parse(descriptor), fs=require('fs'), crypto=require('crypto');
                var bytes=fs.readFileSync(filename), pack=JSON.parse(bytes.toString('utf8')), lease=spec.lease_binding;
                if (spec.version!==1 || pack.startup_version!==1 || pack.pack_version!==1 || spec.path!==filename ||
                        spec.byte_length!==bytes.length || spec.sha256!==crypto.createHash('sha256').update(bytes).digest('hex') ||
                        spec.wire_graph_binding!=='online-full-replace' || spec.native_write_check!==true ||
                        !lease || lease.requires_online_mode!==true || lease.host_session!==sessionId || !spec.nonce ||
                        lease.nonce!==spec.nonce || !pack._snapshot_owner || pack._snapshot_owner.id!==spec.nonce ||
                        canonicalBinding(pack.lease_binding)!==canonicalBinding(lease) ||
                        !Array.isArray(spec.persistent_scope) || spec.persistent_scope.length!==4 ||
                        canonicalBinding(pack.persistent_scope)!==canonicalBinding(spec.persistent_scope) ||
                        pack.game_id!==spec.persistent_scope[0] || pack.target_lang!==spec.persistent_scope[1]) throw new Error('invalid-startup-render');
                var next=Object.create(null);indexRows(pack.units,next);
                mirror=next;mirrorScope=spec.persistent_scope;mirrorLanguage=mirrorScope[1];defaultFonts=pack.fonts || [];
                defaultFonts.forEach(fontFamily);startupReason='validated-awaiting-online-mode';
            } catch(error) {startupReason='rejected:'+String(error);}
        }
        function useMirror(target,row,key) {
            var entry=target.entry;
            if (!row) {
                if(entry.mirrorKey) {
                    delete entry.translation;delete entry.mirrorKey;entry.revision=++serial;entry.appliedFonts=false;
                    target.value.dirty=true;
                }
                return;
            }
            if(entry.mirrorKey===key && entry.translation===row.translation && entry.appliedFonts)return;
            if (entry.translation!==row.translation || entry.mirrorKey!==key) target.value.dirty=true;
            entry.translation=row.translation;entry.mirrorKey=key;
            entry.fonts=(row.fallback_fonts || []).concat(defaultFonts);entry.coverage=row.coverage;
            entry.textLayout=row.text_layout;entry.anchors=row.style_spans;entry.lockedFamilies=null;
        }
        function applyNumericRow(row, values) {
            if (!row) return null;
            var tokens=row.translation.match(/⟦RL_NUMBER_\d+⟧/g) || [], valid=tokens.length===values.length;
            values.forEach(function(value,index){if(tokens.filter(function(token){return token==='⟦RL_NUMBER_'+index+'⟧';}).length!==1)valid=false;});
            if (!valid || /⟦RL_[^⟧]*⟧/.test(row.translation.replace(/⟦RL_NUMBER_\d+⟧/g,''))) return null;
            var resolved=assign({},row);
            resolved.translation=row.translation.replace(/⟦RL_NUMBER_(\d+)⟧/g,function(token,index){return values[Number(index)];});
            return resolved;
        }
        function uiMirror(entry) {
            var usage=entry.interfaceUsage, source=entry.source, row;
            if (usage) {
                var binding={purpose:usage.purpose,context_key:usage.context_key,template:usage.template || source,disambiguation:usage.disambiguation || ''};
                row=exact('ui-v1','ui',binding,source);
                if (row) return row;
                // A template must come from a known dynamic draw, never from digits alone.
                if (binding.template!==source && /\[[A-Za-z_][^\]]*\]/.test(binding.template)) {
                    var values=[], structure=[], template=source.replace(/\d+(?:[.,:/]\d+)*(?:[%％])?/g,function(value) {
                        structure.push(value.replace(/\d+/g,'n'));values.push(value);return '⟦RL_NUMBER_'+(values.length-1)+'⟧';
                    });
                    var literals=binding.template.split(/\[[A-Za-z_][^\]]*\]/g);
                    var expected=literals.map(function(literal,index){return literal+(index<literals.length-1?'⟦RL_NUMBER_'+index+'⟧':'');}).join('');
                    binding.number_structure=structure;
                    row=values.length && template===expected && exact('render-pack-v1','numeric_ui',binding,template);
                    var resolved=applyNumericRow(row,values);
                    if (resolved) return resolved;
                }
            }
            row=exact('render-pack-v1','shared_ui',{},source);
            if (row) return row;
            var normalized=source.replace(/\r\n/g,'\n').replace(/\r/g,'\n').trim();
            if (normalized!==source) {
                row=exact('render-pack-v1','shared_ui',{},normalized);
                if (row) return row;
            }
            if (/\d/.test(normalized)) {
                var sharedValues=[], sharedStructure=[], sharedTemplate=normalized.replace(/\d+(?:[.,:/]\d+)*(?:[%％])?/g,function(value) {
                    sharedStructure.push(value.replace(/\d+/g,'n'));sharedValues.push(value);return '⟦RL_NUMBER_'+(sharedValues.length-1)+'⟧';
                });
                if (sharedValues.length) {
                    var sharedRow=exact('render-pack-v1','shared_ui',{numbers:sharedStructure},sharedTemplate);
                    var resolvedShared=applyNumericRow(sharedRow,sharedValues);
                    if (resolvedShared) return resolvedShared;
                }
            }
            return null;
        }
        function status(reason) {
            var guest = nativeGuests && nativeGuests.status('embedded') || {available:false,reason:'guest-not-deployed'};
            var instance = nativeGuests && nativeGuests.current('embedded');
            return {can_capture:captureReady(),can_write:!!(instance && instance.handle),prepared_pages:!!(instance && instance.handle),
                embedded_plugin:guest,actual_mode:enabled ? 'embedded' : 'overlay',mode_lease:true,page_feedback:true,dialogue_slots:true,
                render_cache:1,render_pack:1,numbered_cache_sync:true,font_defaults:1,visible_story_rpc:0,
                apply_visible_dialogue:false,independent_fonts:false,startup_render:startupReason,reason:reason || guest.reason};
        }
        function pagePolicy(operation,facts) {
            if (operation !== 'view') preparedRevision++;
            var guest=nativeGuests && nativeGuests.current('embedded');
            if(!guest || !guest.handle)return null;
            try {return guest.module.presentation(guest.handle,guest.scope,operation,facts || {});}
            catch(error) {
                lastNativeError=String(error);enabled=false;
                active.forEach(restore);active=[];units=Object.create(null);publishedRows=null;
                invalidateRedrawTranslations();
                nativeGuests.fail('embedded','guest-operation-failed');
                leaseDeadline = 0;
                send(assign({type:'presentation_status'},status('guest-operation-failed')));
                return null;
            }
        }
        function preparedPage(segment) {
            if (!preparedView || preparedView.revision!==preparedRevision || preparedView.segment!==segment ||
                    preparedView.visit!==currentVisit || preparedView.location!==currentLocation) {
                preparedView={revision:preparedRevision,segment:segment,visit:currentVisit,location:currentLocation,
                    row:pagePolicy('view',{visit:currentVisit,source:segment.display_text,location:currentLocation})};
            }
            return preparedView.row;
        }
        var styles = ["fontFace","fontSize","fontBold","fontItalic","textColor","outlineColor","outlineWidth","paintOpacity"];
        var primitives = {};
        var privateFaces = Object.create(null), privateFaceSerial = 0, privateFontRevision = 0;
        var systemFamilies = Object.create(null);
        function measuredFamily(family,width) {
            var bases=['monospace','serif','Arial','"Courier New"'];
            var prefix=JSON.stringify(family)+',';
            return bases.some(function(base){return width(base)!==width(bases[0]);}) &&
                bases.every(function(base){return width(prefix+base)===width(prefix+bases[0]);});
        }
        function systemFamily(family) {
            if (!family) return '';
            if (!(family in systemFamilies)) {
                var ctx = document.createElement('canvas').getContext('2d'), sample='iiiiWWWWWml0';
                function width(list){ctx.font='32px '+list;return ctx.measureText(sample).width;}
                systemFamilies[family]=measuredFamily(family,width) ? family : '';
            }
            return systemFamilies[family];
        }
        function faceKey(font) {
            return JSON.stringify([font.path,font.face,font.weight || 400,font.style || 'normal']);
        }
        function releaseFace(state) {
            if (state.face) {document.fonts.delete(state.face);state.face=null;}
            if (state.css) {state.css.remove();state.css=null;}
        }
        function forgetFace(key) {
            releaseFace(privateFaces[key]);
            delete privateFaces[key];
        }
        function changedFace(key) {
            privateFontRevision++;
            Object.keys(units).forEach(function(id) {
                var target = units[id];
                if ((target.entry.fonts || []).some(function(font){return faceKey(font) === key;}))
                    target.value.dirty = true;
            });
        }
        function fontFamily(font) {
            if (!font.path) return systemFamily(font.family);
            var key = faceKey(font);
            var state = privateFaces[key];
            if (!state) state = privateFaces[key] = {alias:"RenpyLens RPG " + (++privateFaceSerial), attempts:0};
            if (state.status === 'ready') return state.alias;
            var baseline=font.system_family ? systemFamily(font.system_family) : '';
            if (state.status === 'pending' || state.attempts >= 3 || Date.now() < state.retryAt) return baseline;
            state.attempts++;
            state.status = 'pending';
            function finish(error) {
                if (privateFaces[key] !== state) return;
                state.status = error ? 'failed' : 'ready';
                state.reason = error || '';
                if (error) releaseFace(state);
                if (error && state.attempts < 3) {
                    state.retryAt=Date.now()+500*state.attempts;
                    setTimeout(function(){if(privateFaces[key]===state)changedFace(key);},501*state.attempts);
                }
                changedFace(key);
            }
            require("fs").readFile(font.path,function(error, data) {
                if (privateFaces[key] !== state) return;
                if (error) return finish('font-read-failed');
                var weight=String(font.weight || 400), style=font.style==='italic'?'italic':'normal';
                try {
                    if (typeof FontFace === 'function' && document.fonts) {
                        var face = new FontFace(state.alias,new Uint8Array(data).buffer,{weight:weight,style:style});
                        face.load().then(function() {
                            if (privateFaces[key] !== state) return;
                            document.fonts.add(face);state.face=face;finish('');
                        },function(){finish('font-decode-failed');});
                    } else {
                        var css=state.css=document.createElement('style');
                        css.textContent='@font-face{font-family:"'+state.alias+'";font-style:'+style+';font-weight:'+weight+
                            ';src:url(data:font/ttf;base64,'+data.toString('base64')+')}';
                        document.head.appendChild(css);
                        var ctx=document.createElement('canvas').getContext('2d'), tries=0;
                        var sample=(font.covered_fragments || []).slice(0,8).join('')+'iiiiWWWWWml0';
                        function measured(family){
                            ctx.font=style+' '+weight+' 32px '+family;
                            return ctx.measureText(sample).width;
                        }
                        function probe(){
                            if(privateFaces[key]!==state)return;
                            if(measuredFamily(state.alias,measured))finish('');
                            else if(++tries<20)setTimeout(probe,50);
                            else finish('font-load-unconfirmed');
                        }
                        probe();
                    }
                } catch (failure) {finish('font-load-failed');}
            });
            return baseline;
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
                var families = entry.lockedFamilies || entry.fonts.map(fontFamily).filter(Boolean);
                if (families.length && !fontProblem(entry)) entry.lockedFamilies = families;
                if (families.length) bitmap.fontFace = families.map(function(family) {
                    return JSON.stringify(family);
                }).join(',')+','+bitmap.fontFace;
            }
        }
        function fontProblem(entry) {
            if (!entry.translation) return '';
            if (entry.coverage && entry.coverage.needs_fallback) return 'missing_glyphs';
            var ready=Object.create(null), needed=Object.create(null), pending=false, failure='',legacy=false,available=false;
            (entry.fonts || []).forEach(function(font){
                var family=fontFamily(font), face=privateFaces[faceKey(font)];
                if (!font.covered_fragments) legacy=true;
                if (family) available=true;
                (font.covered_fragments || []).forEach(function(part){
                    needed[part]=true;if(family)ready[part]=true;
                });
                if(face && face.status==='pending')pending=true;
                if(face && face.status==='failed')failure=face.reason;
            });
            return (legacy && !available || Object.keys(needed).some(function(part){return !ready[part];})) ?
                (pending?'font-pending':failure || 'font-load-unconfirmed'):'';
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
            // Engine adapters may attach a proven usage/template to a draw.
            // Native Bitmap ignores this optional metadata argument.
            var metadata=name==='drawText' && args[6];
            if(metadata && typeof metadata.purpose==='string' && typeof metadata.context_key==='string' &&
                    typeof metadata.template==='string')entry.interfaceUsage=metadata;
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
                        value.commands = []; value.dialogueCleared = true;
                        value.retiringClose = false;
                        value.base.getContext("2d").clearRect(0,0,value.base.width,value.base.height);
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
                history:this.constructor && this.constructor.name === "Window_TextLog",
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
        trackInterfaceDraw(Window_Base.prototype,'drawItemName',function(item) {
            if (!item || !item.name || !item.id) return;
            var kind=typeof DataManager!=='undefined' && DataManager.isWeapon && DataManager.isWeapon(item) ? 'weapon' :
                typeof DataManager!=='undefined' && DataManager.isArmor && DataManager.isArmor(item) ? 'armor' : 'item';
            return addInterfaceLabel(Object.create(null),item.name,'other_ui','rpgmaker/'+kind+'/'+item.id);
        });
        ['drawActorClass','drawActorNickname','drawActorLevel'].forEach(function(method) {
            function usage(actor) {
                if (!actor) return;
                var labels=Object.create(null);
                if(method==='drawActorClass' && actor.currentClass) {
                    var row=actor.currentClass();return addInterfaceLabel(labels,row.name,'other_ui','rpgmaker/class/'+row.id);
                }
                if(method==='drawActorNickname' && actor.nickname && actor.actorId)
                    return addInterfaceLabel(labels,actor.nickname(),'other_ui','rpgmaker/actor/'+actor.actorId()+'/nickname');
                if(method==='drawActorLevel' && typeof TextManager!=='undefined')
                    return addInterfaceLabel(labels,TextManager.levelA,'other_ui','rpgmaker/status/level');
            }
            trackInterfaceDraw(Window_Base.prototype,method,usage);
            if(typeof Window_StatusBase!=='undefined')trackInterfaceDraw(Window_StatusBase.prototype,method,usage);
        });
        function refreshSprites(value) {
            value.sprites.forEach(function(sprite) {if (sprite._refresh) sprite._refresh();});
        }
        function restore(value) {
            value.retiringClose = false;
            if (value.mirror) {
                delete value.bitmap.baseTexture;
                refreshSprites(value);
                if (value.mirror.destroy) value.mirror.destroy();
                value.mirror = null;
                value.dirty = true;
            }
        }
        function invalidateRedrawTranslations(next, removed, routeOnly) {
            // A full snapshot can be compiled before a live apply is archived.
            // Absence from both snapshots is not a deletion of that new slot.
            // A tombstone, prior mirror owner, new mirror owner or scope reset wins.
            redrawTranslations.forEach(function(_,key) {
                var plan = redrawFonts.get(key);
                // A save restore changes the visit and pending forecast, not
                // exact script slots in this language and cache generation.
                if (routeOnly && plan && plan.liveSlot === key) return;
                if (next && plan && plan.liveSlot && !mirror[key] && !next[key] && !removed[key]) return;
                redrawTranslations.delete(key);
                redrawFonts.delete(key);
            });
            preparedFonts.clear();
            redrawRevision++;
        }
        function readRedrawTranslation(target) {
            var entry = target.entry, key = target.cacheKey;
            var typography = entryTypography(entry);
            var identity = typography && typography.font.id;
            var edited = entry.history && historyEdits.get(key);
            var cached = edited ? edited.translation : redrawTranslations.get(key);
            if (key === entry.cacheKey && entry.redrawRevision === redrawRevision && entry.redrawFont === identity &&
                    (!entry.history || entry.translation===cached)) return;
            if (!key && !entry.cacheKey) {
                if (entry.redrawFont !== undefined && entry.redrawFont !== identity) {
                    entry.revision = ++serial; entry.lockedFamilies=null;
                    entry.appliedFonts=false;entry.fonts=[];entry.coverage=null;target.value.dirty=true;
                }
                entry.redrawFont=identity;entry.redrawRevision=redrawRevision;
                return;
            }
            if (entry.redrawRevision !== undefined) entry.revision = ++serial;
            var plan = redrawFonts.get(key);
            var matches = plan && (!plan.fontId || plan.fontId === identity);
            entry.translation = cached;
            entry.lockedFamilies = null;
            entry.fonts = matches && plan.fonts;
            entry.coverage = matches && plan.coverage;
            entry.textLayout = matches && plan.textLayout;
            entry.anchors = matches && plan.anchors;
            entry.appliedFonts = matches && plan.appliedFonts;
            entry.cacheKey = key;
            entry.redrawFont = identity;
            entry.redrawRevision = redrawRevision;
            target.value.dirty = true;
        }
        function entryTypography(entry) {
            var s=entry.style, cached=entry.typography;
            if (!cached || cached.web!==webFontRevision || cached.face!==s.fontFace ||
                    cached.bold!==s.fontBold || cached.italic!==s.fontItalic) {
                cached=entry.typography={web:webFontRevision,face:s.fontFace,bold:s.fontBold,italic:s.fontItalic,
                    value:bitmapTypography(s,entry.source)};
            }
            return cached.value;
        }
        function preparedFontKey(source,translation,location) {
            var slot=location && location.message_slot;
            return JSON.stringify([source,translation,location && location.dialogue_site,
                slot && [slot.kind,slot.source,slot.prefix,slot.who,slot.character_id]]);
        }
        function saveRedrawTranslation(key, translation, fonts, appliedFonts, fontId, coverage, textLayout, anchors, liveSlot) {
            if (!key || !translation) return;
            redrawTranslations.set(key,translation);
            redrawFonts.set(key,{liveSlot:liveSlot,fonts:fonts,appliedFonts:appliedFonts,fontId:fontId,coverage:coverage,
                textLayout:textLayout,anchors:anchors});
            if (redrawTranslations.size > 2048) {
                var oldest = redrawTranslations.keys().next().value;
                redrawTranslations.delete(oldest); redrawFonts.delete(oldest);
            }
        }
        function shadow(value, properties) {
            var window = Object.create(Window_Base.prototype);
            Object.keys(properties || {}).forEach(function(key) {window[key] = properties[key];});
            // Window.contents is a sprite-backed accessor in MV and MZ.
            Object.defineProperty(window,"contents",{value:value,writable:true,configurable:true});
            return window;
        }
        // Window_Message owns waits, input and page turns. Keep the last native
        // state too: MV clears _textState when the last character is consumed.
        var revealStates = new WeakMap(), nativePolicy = {};
        var nativeNewPage = Window_Message.prototype.newPage;
        if (nativeNewPage) Window_Message.prototype.newPage = function(state) {
            var result = nativeNewPage.apply(this,arguments);
            var value = this.contents && states.get(this.contents);
            if (value) value.dialogueCleared = false;
            revealStates.set(this,{state:state,start:state.index,raw:messageText()});
            return result;
        };
        function revealPhase(win) {
            var state = win._textState;
            if (win._waitCount>0) return "wait";
            if (state && state.index<state.text.length) return win.pause ? "input" : "revealing";
            return "complete";
        }
        function richParts(layout) {
            var parts=[], offset=0, nativeOffset=0;
            String(layout).split(/(\x1b(?:[a-z]+(?:\[[^\]]*\]|<[^>]*>)?|.)|\f)/gi).forEach(function(part) {
                if (!part) return;
                var command=part.charAt(0)==="\x1b" || part==="\f";
                nativeOffset+=part.length;
                parts.push({text:part,at:offset,nativeEnd:nativeOffset,command:command});
                if (!command) offset+=characters(part).length;
            });
            return {parts:parts,length:offset};
        }
        function revealMapping(entry) {
            var raw=entry.layout || entry.source, cached=entry.revealMapping;
            if (cached && cached.raw===raw && cached.translation===entry.translation && cached.anchors===entry.anchors)
                return cached;
            var target=characters(entry.translation.replace(/\x1b/g,"\\")), parsed=richParts(raw);
            var marks={}, anchors=entry.anchors || [], unsafe=false;
            marks[0]=0;marks[parsed.length]=target.length;
            var sourceOffsets=[0];
            characters(entry.source || "").forEach(function(c){
                sourceOffsets.push(sourceOffsets[sourceOffsets.length-1]+(c==="\f"?0:1));
            });
            anchors.forEach(function(span) {
                var r=span.source_range;
                if(r && sourceOffsets[sourceOffsets.length-1]===parsed.length)r=[sourceOffsets[r[0]],sourceOffsets[r[1]]];
                if (r && r.length===2 && r[0]>=0 && r[1]<=parsed.length && span.start>=0 && span.end<=target.length) {
                    [[r[0],span.start],[r[1],span.end]].forEach(function(pair){
                        if (marks[pair[0]]!==undefined && marks[pair[0]]!==pair[1]) unsafe=true;
                        marks[pair[0]]=pair[1];
                    });
                }
            });
            var identical=entry.translation===parsed.parts.filter(function(p){return !p.command;}).map(function(p){return p.text;}).join("");
            var ordered=Object.keys(marks).map(Number).sort(function(a,b){return a-b;});
            var mapping=[], positions=[0], position=0, next=1, pageBreaks=[];
            for(var i=0;i<=parsed.length;i++){
                while(next<ordered.length && i>ordered[next])next++;
                var left=ordered[next-1],right=ordered[next];
                mapping[i]=identical ? i : marks[i]!==undefined ? marks[i] :
                    marks[left]+Math.floor((i-left)*(marks[right]-marks[left])/(right-left));
            }
            ordered.forEach(function(key,i){if(i && marks[key]<marks[ordered[i-1]])unsafe=true;});
            parsed.parts.forEach(function(p){
                if (p.command) {
                    if (p.text==="\f") pageBreaks.push(p.nativeEnd-1);
                    if ((p.text==="\f" || /^\x1b[.!|]$/.test(p.text)) && !identical && marks[p.at]===undefined)
                        unsafe=true;
                    for(var i=0;i<p.text.length;i++)positions.push(position);
                } else characters(p.text).forEach(function(c){
                    position++;
                    for(var i=1;i<=c.length;i++)positions.push(i===c.length ? position : position-1);
                });
            });
            return entry.revealMapping={raw:raw,translation:entry.translation,anchors:entry.anchors,target:target,
                parts:parsed.parts,positions:positions,mapping:mapping,marks:marks,identical:identical,
                unsafe:unsafe,pageBreaks:pageBreaks};
        }
        function prefixPage(prefix,state,base) {
            var length=richParts(prefix).length;
            return {text:prefix,first:0,gates:{},nativeEnd:0,
                end:state && base>0 ? Math.ceil(length*Math.min(state.index,base)/base) : length};
        }
        function translatedPage(entry,win,prefix) {
            if (!entry.translation) {
                var cursor=nativeMessageState(win,entry.raw);
                return prefixPage(prefix,cursor,cursor ? cursor.text.lastIndexOf(entry.layout || entry.source) : 0);
            }
            var data=revealMapping(entry), raw=data.raw, target=data.target;
            var nativeStart=0,nativeEnd=raw.length,partial=false,showPrefix=true;
            var ledger=win && revealStates.get(win),state=win && (win._textState || (ledger && ledger.raw===entry.raw && ledger.state));
            if (state) {
                if (data.nativeText!==state.text) {
                    data.nativeText=state.text;
                    data.base=state.text.lastIndexOf(raw);
                }
                var base=data.base;
                if (base<0) return {blocked:true};
                if (state.index<base) return prefix ? prefixPage(prefix,state,base) : {blocked:true,partial:true};
                nativeStart=Math.max(0,(ledger && ledger.state===state ? ledger.start : 0)-base);
                nativeEnd=Math.min(raw.length,state.index-base);
                partial=state.index<base+raw.length;
                showPrefix=state.index>0;
            }
            var from=data.positions[nativeStart],to=data.positions[nativeEnd];
            if ((partial || from) && (data.unsafe || (from && !data.identical && data.marks[from]===undefined)))
                return {blocked:true,partial:partial};
            var page=data.page;
            prefix=!from && prefix || "";
            if(!page || page.start!==nativeStart || page.prefix!==prefix || page.paged!==!!state){
                var stop=raw.length;
                if(state) {
                    for(var i=0;i<data.pageBreaks.length;i++)
                        if(data.pageBreaks[i]>=nativeStart){stop=data.pageBreaks[i];break;}
                }
                var first=data.mapping[from],last=data.mapping[data.positions[stop]];
                var out=prefix,pos=first,gates=Object.create(null);
                data.parts.forEach(function(p){
                    if (!p.command || p.nativeEnd>stop || !/^\x1b(?:C\[\d+\]|I\[\d+\]|FS\[\d+\]|[{}])$/i.test(p.text)) return;
                    if(p.nativeEnd<=nativeStart){
                        if(!/^\x1bi/i.test(p.text)){gates[out.length]=p.nativeEnd;out+=p.text;}
                        return;
                    }
                    var at=Math.max(pos,Math.min(last,data.mapping[p.at]));
                    out+=target.slice(pos,at).join("");
                    gates[out.length]=p.nativeEnd;out+=p.text;pos=at;
                });
                page=data.page={start:nativeStart,prefix:prefix,paged:!!state,first:first,last:last,gates:gates,
                    text:out+target.slice(pos,last).join(""),prefixLength:richParts(prefix).length};
            }
            var end=Math.min(page.last,data.mapping[to]);
            // Mapping through a surrogate/mark/ZWJ is never a reveal boundary.
            while(end>page.first && end<target.length && (/^[\u0300-\u036f\ufe00-\ufe0f\u200d]/.test(target[end]) || target[end-1]==="\u200d")) end--;
            return {text:page.text,first:page.first,gates:page.gates,nativeEnd:nativeEnd,
                end:showPrefix ? end+page.prefixLength : page.first};
        }
        function layoutInfo(entry) {
            return entry.textLayout || (entry.fonts && entry.fonts[0] && entry.fonts[0].text_layout) || {};
        }
        function bounds(entry) {
            var p=layoutInfo(entry).policy || nativePolicy,size=entry.style.fontSize;
            var floor=Math.max(p.min_size_px || 12,Math.ceil(size*(p.min_size_ratio || .75)));
            return {floor:floor,ideal:Math.max(floor,Math.round(size*(p.font_scale || 1))),gap:p.line_spacing || 0};
        }
        function legacyBreak(a,b) {
            return !/[「『（《【“‘(]$/.test(a) && !/^[」』）》。！？，、；：】”’.,!?]/.test(b) &&
                (/\s$/.test(a) || /[-\/]$/.test(a) || /[\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef]/.test(a+b));
        }
        function richLines(target,entry,rich,width,size,offset,gates) {
            var metrics=shadow(target,entry.properties);
            target.fontSize=size;
            var leading=metrics.calcTextHeight({text:"",index:0},false)-size;
            var lines=[],line="",lineWidth=0,height=size+leading,token="",tokenWidth=0,tokenHeight=height;
            var previous="",index=offset || 0,format="",tokenFormat="",nextFormat="",actualSize=size;
            var pieces=[],tokenPieces=[],formatPieces=[],tokenFormatPieces=[];
            var colorPiece=null,sizePiece=null;
            var breaks=layoutInfo(entry).soft_breaks,legal=breaks && new Set(breaks),policy=bounds(entry);
            function newline() {
                lines.push({text:line,pieces:pieces,width:lineWidth,height:height,advance:Math.max(1,height+policy.gap)});
                line="";pieces=[];lineWidth=0;height=size+leading;
            }
            function flush() {
                if (!token) return;
                if (line && lineWidth+tokenWidth>width) newline();
                if (!line) {line=tokenFormat;pieces=tokenFormatPieces.slice();}
                line+=token;lineWidth+=tokenWidth;height=Math.max(height,tokenHeight);
                if(gates) pieces=pieces.concat(tokenPieces);
                token="";tokenWidth=0;tokenHeight=actualSize+leading;tokenFormat=nextFormat;
                tokenPieces=[];tokenFormatPieces=formatPieces;
            }
            richParts(rich).parts.forEach(function(p){
                if (p.command) {
                    var fs=/^\x1bFS\[(\d+)\]/i.exec(p.text),color=/^\x1bC\[\d+\]/i.test(p.text);
                    var gate=gates && gates[p.nativeEnd-p.text.length],icon=/^\x1bI/i.test(p.text);
                    if (icon) {
                        tokenWidth+=(typeof ImageManager!=="undefined" && ImageManager.iconWidth || Window_Base._iconWidth || 32)+4;
                        tokenHeight=Math.max(tokenHeight,36);
                    } else if (color) format=p.text;
                    else {
                        actualSize=Math.max(policy.floor,fs?Math.round(Number(fs[1])*size/entry.style.fontSize):
                            actualSize+(p.text==="\x1b{"?12:-12));
                        p.text="\x1bFS["+actualSize+"]";
                    }
                    nextFormat=format+(actualSize!==size?"\x1bFS["+actualSize+"]":"");
                    if(gates) {
                        var piece={text:p.text,at:index,gate:gate,command:true};
                        tokenPieces.push(piece);
                        if(color) colorPiece=piece;
                        else if(!icon) sizePiece=piece;
                        formatPieces=[];
                        if(colorPiece) formatPieces.push(colorPiece);
                        if(sizePiece && actualSize!==size) formatPieces.push(sizePiece);
                    }
                    token+=p.text;return;
                }
                var run="";
                function appendRun(){
                    if (run) {target.fontSize=actualSize;tokenWidth+=target.measureTextWidth(run);token+=run;
                        if(gates) {
                            var chars=characters(run);
                            tokenPieces.push({text:run,chars:chars,at:index-chars.length});
                        }
                        tokenHeight=Math.max(tokenHeight,actualSize+leading);run="";}
                }
                characters(p.text).forEach(function(c){
                    if (c==="\n") {appendRun();flush();newline();previous="";index++;return;}
                    if (legal ? legal.has(index) : previous && legacyBreak(previous,c)) {appendRun();flush();}
                    run+=c;previous=c;index++;
                });
                appendRun();
            });
            flush();newline();return lines;
        }
        function isSingleLineDrawText(row) {
            return row.entry.name==="drawText" && !row.entry.layout && row.text.indexOf("\n")<0;
        }
        function fitRows(target,rows) {
            var low=Math.max.apply(null,rows.map(function(r){
                var floor=bounds(r.entry).floor;
                if (!isSingleLineDrawText(r) || r.height>=floor) return floor;
                var policy=layoutInfo(r.entry).policy || nativePolicy;
                // Native HUD text may use a font larger than its drawable row.
                // Respect the absolute floor while fitting the actual slot.
                return Math.max(policy.min_size_px || 12,Math.floor(r.height));
            }));
            var high=Math.max(low,Math.min.apply(null,rows.map(function(r){return bounds(r.entry).ideal;}))),best=low;
            function measure(size) {
                return rows.map(function(r){
                    applyEntryStyle(target,r.entry);
                    var single=isSingleLineDrawText(r);
                    var lines=richLines(target,r.entry,r.text,single?Infinity:r.width,size,r.first,r.reveal && r.reveal.gates);
                    // A native single-line bitmap uses its supplied line
                    // height to position glyphs. Leading belongs only to the
                    // rich-text layout and would falsely reject short HUD rows.
                    var height=single ? size : lines.reduce(function(n,l,i){return n+(i===lines.length-1?l.height:l.advance);},0);
                    return {lines:lines,height:height,single:single,overflow:height>r.height || lines.some(function(l){return l.width>r.width+0.5;})};
                });
            }
            var results=measure(high);
            if(results.every(function(r){return !r.overflow;})) return {size:high,results:results};
            while(low<=high){
                var mid=Math.floor((low+high)/2),fits=measure(mid).every(function(r){return !r.overflow;});
                if(fits){best=mid;low=mid+1;}else high=mid-1;
            }
            results=measure(best);
            results.forEach(function(res,i){
                if (res.single && res.lines.length===1 && res.height<=rows[i].height) {
                    // Native RPG Maker Bitmap.drawText never wraps and compresses
                    // a single line horizontally into maxWidth cleanly.
                    res.overflow=false;
                }
            });
            return {size:best,results:results};
        }
        function fittedRows(target,rows) {
            var entry=rows[0].entry, cached=entry.fitted;
            if(cached && cached.web===webFontRevision && cached.font===fontGeneration &&
                    cached.faces===privateFontRevision && cached.rows.length===rows.length &&
                    rows.every(function(row,i){
                        var old=cached.rows[i],e=row.entry;
                        return old.entry===e && old.text===row.text && old.width===row.width && old.height===row.height &&
                            old.first===row.first && old.gates===(row.reveal && row.reveal.gates) &&
                            old.fonts===e.fonts && old.textLayout===e.textLayout &&
                            old.policy===(layoutInfo(e).policy || nativePolicy) &&
                            styles.every(function(key){return old.style[key]===e.style[key];});
                    }))
                return cached.plan;
            var plan=fitRows(target,rows);
            entry.fitted={web:webFontRevision,font:fontGeneration,faces:privateFontRevision,plan:plan,
                rows:rows.map(function(row){
                    var e=row.entry;
                    return {entry:e,text:row.text,width:row.width,height:row.height,first:row.first,
                        gates:row.reveal && row.reveal.gates,fonts:e.fonts,textLayout:e.textLayout,
                        policy:layoutInfo(e).policy || nativePolicy,style:style(e.style)};
                })};
            return plan;
        }
        function visibleLine(line,reveal) {
            if(!reveal) return line.text;
            var text="";
            line.pieces.forEach(function(piece){
                if(piece.at>reveal.end) return;
                if(piece.command) {
                    if(piece.gate===undefined || piece.gate<=reveal.nativeEnd) text+=piece.text;
                } else {
                    var count=reveal.end-piece.at;
                    if(count>0) text+=count>=piece.chars.length ? piece.text : piece.chars.slice(0,count).join("");
                }
            });
            return text;
        }
        function paintRows(target,rows) {
            if (!rows.length) return;
            var plan=fittedRows(target,rows),ctx=target.context || target._context;
            rows.forEach(function(row,i){
                var entry=row.entry,result=plan.results[i],y=row.top+(entry.role==="choice" && !result.single?Math.max(0,(row.height-result.height)/2):0);
                entry.layoutReason=result.overflow?"overflow":"";
                entry.overflowBounds=result.overflow ? {width:row.width,height:row.height,
                    size:plan.size,required_height:result.height,single_line:result.single} : undefined;
                ctx.save();ctx.beginPath();ctx.rect(row.left,row.top,row.width,row.height);ctx.clip();
                try {
                    var win=shadow(target,entry.properties);
                    Object.defineProperty(win,"windowskin",{value:entry.windowskin});
                    win.convertEscapeCharacters=function(t){return t;};
                    win.resetFontSettings=function(){applyEntryStyle(target,entry);target.fontSize=plan.size;};
                    var processEscape=win.processEscapeCharacter;
                    win.processEscapeCharacter=function(code,state){
                        if(code==="FS")target.fontSize=this.obtainEscapeParam(state);
                        else processEscape.call(this,code,state);
                    };
                    if (!win.flushTextState) win.processNormalCharacter=function(state) {
                        // MV normally advances a UTF-16 unit per draw. Shape
                        // the same visible run that Canvas measured above.
                        var start=state.index;
                        while(state.index<state.text.length && state.text.charCodeAt(state.index)>=32)state.index++;
                        var run=state.text.slice(start,state.index),advance=this.textWidth(run);
                        if(!run){state.index++;return;}
                        this.contents.drawText(run,state.x,state.y,Math.ceil(advance)+2,state.height);
                        state.x+=advance;
                    };
                    result.lines.forEach(function(line){
                        if(y>=row.top+row.height)return;
                        var text=visibleLine(line,row.reveal);
                        if(!text){y+=line.advance;return;}
                        win.resetFontSettings();
                        if(entry.name==="drawText" && !entry.layout) {
                            var drawWidth=result.single ? row.width : Math.max(line.width+2,row.width);
                            var drawHeight=result.single ? row.height : line.height;
                            primitives.drawText.call(target,text,row.left,y,drawWidth,drawHeight,entry.args[5]);
                        } else {
                            var state=win.createTextState ? win.createTextState(text,row.left,y,row.width) :
                                {index:0,x:row.left,y:y,left:row.left,text:text};
                            state.height=line.height;
                            while(state.index<state.text.length) win.processCharacter(state);
                            if(win.flushTextState) win.flushTextState(state);
                        }
                        y+=line.advance;
                    });
                } finally {ctx.restore();}
            });
        }
        function commandBounds(target,entry) {
            var args=entry.args,left=Math.max(0,args[1] || 0),top=args[2] || 0,rect=entry.textRect || {};
            var width=Math.min(args[3]>0?args[3]:rect.width || target.width-left,target.width-left);
            return {left:left,top:top,width:width,height:Math.min(entry.boxHeight || rect.height || target.height-top,target.height-top)};
        }
        function drawable(bounds) {
            return bounds.width>0 && bounds.height>0 && bounds.top+bounds.height>0;
        }
        function commandRow(target,entry) {
            var row=commandBounds(target,entry);
            row.entry=entry;
            row.text=entry.translation && !fontProblem(entry) ? translatedPage(entry,null).text : entry.layout || String(entry.args[0]);
            return row;
        }
        // Page feedback can precede apply/cache_sync. Keep the text covered
        // until the bitmap has a translation, without extending the input wait.
        function waiting(includeReady) {
            return !!(progress && progress.version===currentStateVersion && Date.now()<progress.deadline &&
                (progress.state==='waiting' || progress.state==='partial' || (includeReady && progress.state==='ready')));
        }
        function render(value) {
            if (value.retiringClose) return;
            var message=value.dialogue, inline=message && message.inlineName;
            var hold=message && message.hold && !message.translation && !value.closingWindow;
            var translated = message ? hold || message.translation :
                value.commands.some(function(entry) {return !!entry.translation;});
            if (!enabled || !translated || !value.bitmap.width || !value.bitmap.height) {
                restore(value);value.dirty=false;return;
            }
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
                    var nameReady=inline && inline.translation && !fontProblem(inline);
                    if (hold || !fontProblem(message)) {
                        var prefix=inline ? message.segment.render.before+(nameReady ? inline.translation : inline.source)+message.segment.render.after :
                            message.segment.render.originalPrefix;
                        // Keep page geometry fixed while the game advances its text cursor.
                        var page=hold && !nameReady ? null : translatedPage(message,message.liveWindow,prefix);
                        message.layoutReason=page && page.blocked && !page.partial ? "control-alignment" : "";
                        if (hold || !page.blocked) context.clearRect(message.x,0,target.width-message.x,target.height);
                        if (page && !page.blocked) {
                            paintRows(target,[{entry:message,text:page.text,first:page.first,reveal:page,left:message.x,top:0,
                                width:target.width-message.x,height:target.height}]);
                        }
                    }
                } else {
                    context.clearRect(0,0,target.width,target.height);
                    context.drawImage(value.base,0,0);
                    var choices=[];
                    value.commands.forEach(function(entry) {
                        applyEntryStyle(target,entry);
                        if (entry.role==="choice" && entry.source) {
                            var row=commandRow(target,entry);
                            if (drawable(row)) choices.push(row);
                        } else if(entry.translation && !fontProblem(entry) && (entry.name==="extended" || entry.name==="drawText")){
                            var translatedRow=commandRow(target,entry);
                            if (drawable(translatedRow)) paintRows(target,[translatedRow]);
                        } else if(entry.name==="extended") {
                            var original=shadow(target,entry.properties);
                            Object.defineProperty(original,"windowskin",{value:entry.windowskin});
                            drawTextEx.apply(original,entry.args);
                        } else primitives[entry.name].apply(target,entry.args);
                    });
                    paintRows(target,choices);
                }
                // MV checks dirtiness on the game's original Bitmap. The
                // presentation bitmap has no Sprite of its own to upload a
                // later completion, so invalidate its texture here directly.
                target.baseTexture.update();
                refreshSprites(value);
            } finally {recording--;}
            value.dirty = false;
        }
        var visible=[], scanned=[], bitmapGroups=new Map(), lastCapture=null;
        function scanVisible(node,windowBitmap) {
            if (!node || node.visible===false || node.worldVisible===false || node.renderable===false ||
                    node.alpha===0 || node.openness===0) return;
            var isWindow=node instanceof Window_Base;
            var bitmap=isWindow ? node.contents : (typeof Sprite!=="undefined" && node instanceof Sprite ? node.bitmap : null);
            var trackable=isWindow ? !(typeof Window_NameEdit!=="undefined" && node instanceof Window_NameEdit) :
                bitmap && bitmap!==windowBitmap && states.has(bitmap);
            if (trackable && bitmap && bitmap.width>0 && bitmap.height>0)
                scanned.push(node,bitmap,isWindow ? node._contentsSprite || node._windowContentsSprite : node,bitmap.width,bitmap.height);
            var children=node.children;
            for(var i=0;children && i<children.length;i++) scanVisible(children[i],isWindow ? bitmap : windowBitmap);
        }
        function nativeMessageState(node,raw) {
            var timeline=revealStates.get(node);
            return node._textState || (timeline && timeline.raw===raw && timeline.state);
        }
        function snapshotRow(entry,target,observed) {
            var role=entry.role || "interface", binding=target.binding;
            var live=observed && (role==="dialogue" || role==="speaker");
            var location=live ? currentLocation : undefined;
            var stateVersion=live || binding ? currentStateVersion : undefined;
            var character=live && role==="speaker" ? entry.character_id : undefined;
            var reason, renderState, fallback, overflow;
            if (entry.translation && entry.fonts) {
                reason=fontProblem(entry) || entry.layoutReason || "";
                renderState=reason ? "unrenderable" : "rendered";
                if (reason==="overflow") overflow=true;
                if (reason) {
                    var text=entry.liveWindow && entry.liveWindow._textState;
                    if (text && text.index<text.text.length) {renderState="pending";reason="";}
                    else fallback=entry.translation;
                }
            }
            var typography=entryTypography(entry), old=entry.snapshot;
            if (old && old.revision===entry.revision && old.source===entry.source &&
                    old.role===role && old.state_version===stateVersion && old.location===location &&
                    old.character_id===character && old.render_reason===reason && old.render_state===renderState &&
                    old.fallback_translation===fallback && old.overflow===overflow && old.typography===(typography || undefined) &&
                    (old.binding===binding || old.binding && binding && old.binding.menu_id===binding.menu_id &&
                        old.binding.choice_index===binding.choice_index && old.binding.node_id===binding.node_id &&
                        old.binding.location===binding.location))
                return old;
            var row={id:entry.id,source:entry.source,revision:entry.revision,role:role,
                location:location,state_version:stateVersion,character_id:character,render_reason:reason,
                render_state:renderState,overflow:overflow,fallback_translation:fallback,
                overflow_bounds:overflow ? entry.overflowBounds : undefined,
                typography:typography || undefined,binding:binding};
            if (entry.interfaceUsage) assign(row,entry.interfaceUsage);
            return entry.snapshot=row;
        }
        function collect() {
            var raw=messageText(), segment=lastMessageSegment;
            scanned.length=0;
            scanVisible(SceneManager._scene);
            // Expiry and page feedback must repaint even a stationary bitmap.
            var prior=lastCapture, hold=!!(raw && segment && segment.render.raw===raw && waiting(true));
            var changed=!publishedRows || !prior || prior.hold!==hold || prior.raw!==raw || prior.segment!==segment ||
                prior.route!==routeContext() ||
                prior.visit!==currentVisit || prior.version!==currentStateVersion || prior.choices!==currentChoices ||
                prior.choiceWindow!==currentChoiceWindow || prior.prepared!==preparedRevision || prior.redraw!==redrawRevision ||
                prior.web!==webFontRevision || prior.font!==fontGeneration || prior.faces!==privateFontRevision ||
                prior.policy!==nativePolicy || scanned.length!==visible.length;
            for(var i=0;!changed && i<scanned.length;i+=5) {
                var node=scanned[i],bitmap=scanned[i+1],value=states.get(bitmap);
                if (node!==visible[i] || bitmap!==visible[i+1] || scanned[i+2]!==visible[i+2] ||
                        scanned[i+3]!==visible[i+3] || scanned[i+4]!==visible[i+4] || !value || value.dirty) {
                    changed=true;break;
                }
                if (node instanceof Window_Message) {
                    var entry=value.dialogue,stateNow=nativeMessageState(node,raw),timeline=revealStates.get(node);
                    changed=!entry || entry.nativeState!==stateNow || entry.nativeIndex!==(stateNow && stateNow.index) ||
                        entry.timeline!==timeline || entry.phase!==revealPhase(node) || entry.style.fontFace!==bitmap.fontFace ||
                        entry.style.fontBold!==bitmap.fontBold || entry.style.fontItalic!==bitmap.fontItalic;
                }
            }
            if (!changed) return;
            var swap=visible;visible=scanned;scanned=swap;
            lastCapture={raw:raw,hold:hold,segment:segment,visit:currentVisit,version:currentStateVersion,choices:currentChoices,
                route:routeContext(),
                choiceWindow:currentChoiceWindow,prepared:preparedRevision,redraw:redrawRevision,web:webFontRevision,
                font:fontGeneration,faces:privateFontRevision,policy:nativePolicy};
            var next=bitmapGroups, output=[], nextUnits=Object.create(null);
            next.clear();
            var observed=segment && segment.render.raw===raw;
            var binding=observed && dialogueBinding(segment);
            var slotKey=binding && mirrorKey('render-pack-v1','dialogue',binding,segment.display_text.trim());
            var cachedRow=slotKey && mirroredSlot(slotKey);
            var preparedRow=cachedRow || (!(slotKey && mirror[slotKey]) && verifiedSites && observed && preparedPage(segment));
            function bindSpeaker(entry,value) {
                var name=preparedRow && preparedRow.speaker;
                if(cachedRow && name && name.source===entry.source && name.character_id===segment.character_id)
                    useMirror({entry:entry,value:value},name,'speaker:'+slotKey);
                else useMirror({entry:entry,value:value},null,'');
                if (name && name.source===entry.source && name.character_id===segment.character_id && !entry.appliedFonts) {
                    if (entry.translation!==name.translation) value.dirty=true;
                    entry.translation=name.translation;entry.fonts=(name.fallback_fonts || []).concat(defaultFonts);entry.coverage=name.coverage;
                }
                entry.character_id=segment.character_id;
                entry.visit=currentVisit;
            }
            function capture(node, value, isWindow) {
                var bitmap = value.bitmap;
                if (value.retiringClose) {
                    if (node.isClosing()) return;
                    restore(value);
                }
                value.closingWindow=null;
                if (node instanceof Window_Message) {
                    var closingMessage = (!raw || (typeof node.isClosing === "function" && node.isClosing())) &&
                        !value.dialogueCleared && value.dialogue && value.dialogue.raw &&
                        (value.dialogue.translation || (value.dialogue.inlineName && value.dialogue.inlineName.translation));
                    if (closingMessage) {
                        value.closingWindow=node;
                        value.dialogue.liveWindow = node;
                        return;
                    }
                    if (raw) value.dialogueCleared = false;
                    var parsed=observed ? segment : value.dialogue && value.dialogue.raw===raw ? value.dialogue.segment : makeSegment(raw,node,"",false);
                    var source = parsed.display_text;
                    if (!value.dialogue || value.dialogue.segment !== parsed || value.dialogue.visit !== currentVisit) {value.dirty=true;value.dialogue = {
                        id:"message/"+(++serial), revision:serial, raw:raw, source:source, segment:parsed, layout:parsed.render.layout, role:"dialogue",
                        visit:currentVisit,
                        x:node.newLineX ? node.newLineX({rtl:false}) : 0, style:style(bitmap),properties:windowProperties(node),windowskin:node.windowskin};
                        if (parsed.message_slot.kind==="inline" && parsed.who) value.dialogue.inlineName={
                            id:"speaker/"+(++serial),revision:serial,source:parsed.who,role:"speaker",style:value.dialogue.style};
                    }
                    if (value.dialogue.hold!==hold) value.dirty=true;
                    value.dialogue.hold=hold;
                    var timeline=revealStates.get(node),nativeState=nativeMessageState(node,raw),phase=revealPhase(node);
                    var index=nativeState && nativeState.index;
                    if (value.dialogue.nativeState!==nativeState || value.dialogue.nativeIndex!==index ||
                            value.dialogue.timeline!==timeline || value.dialogue.phase!==phase) value.dirty=true;
                    value.dialogue.nativeState=nativeState;value.dialogue.nativeIndex=index;
                    value.dialogue.timeline=timeline;value.dialogue.phase=phase;value.dialogue.liveWindow=node;
                    var target = {value:value,entry:value.dialogue};
                    if (source && currentDialogueNode && observed) {
                        target.binding = {node_id:currentDialogueNode};
                        if (currentLocation && currentLocation.message_slot) target.binding.location=currentLocation;
                        // The applied translation is usable before the next cache_sync.
                        // Match the exact render-pack address including speaker and token values.
                        if (binding) target.cacheKey = target.liveSlot = slotKey;
                    }
                    if (value.dialogue.style.fontFace!==bitmap.fontFace || value.dialogue.style.fontBold!==bitmap.fontBold ||
                            value.dialogue.style.fontItalic!==bitmap.fontItalic) value.dirty=true;
                    value.dialogue.style.fontFace = bitmap.fontFace;
                    value.dialogue.style.fontBold = bitmap.fontBold; value.dialogue.style.fontItalic = bitmap.fontItalic;
                    readRedrawTranslation(target);
                    useMirror(target,cachedRow,slotKey || '');
                    if (value.dialogue.inlineName && observed) {
                        var inline=value.dialogue.inlineName;
                        bindSpeaker(inline,value);output.push(inline);nextUnits[inline.id]={value:value,entry:inline};
                    }
                    if (!cachedRow && preparedRow && preparedRow.translation &&
                            !(value.dialogue.appliedFonts && value.dialogue.translation === preparedRow.translation)) {
                        if (value.dialogue.translation!==preparedRow.translation) value.dialogue.lockedFamilies=null;
                        value.dialogue.translation=preparedRow.translation;
                        var plan = preparedFonts.get(preparedFontKey(source,preparedRow.translation,currentLocation));
                        value.dialogue.fonts=cachedRow ? (cachedRow.fallback_fonts || []).concat(defaultFonts) : plan ? plan.fonts : emptyFonts;
                        value.dialogue.textLayout=plan && plan.textLayout;
                        value.dialogue.anchors=plan && plan.anchors;
                        value.dialogue.coverage=cachedRow ? cachedRow.coverage : plan && plan.coverage;
                        value.dialogue.appliedFonts=false;
                        saveRedrawTranslation(target.cacheKey,value.dialogue.translation,value.dialogue.fonts,false,null,
                            value.dialogue.coverage,value.dialogue.textLayout,value.dialogue.anchors);
                    }
                    if (source) {output.push(value.dialogue);nextUnits[value.dialogue.id] = target;}
                    if (preparedRow && preparedRow.translation) {
                        rememberHistory("dialogue",currentVisit,segment,source,preparedRow.translation,value.dialogue.fonts,value.dialogue.coverage);
                        if (preparedRow.speaker) rememberHistory("speaker",currentVisit,segment,preparedRow.speaker.source,
                            preparedRow.speaker.translation,[],null);
                    }
                } else {
                    var isChoice = typeof Window_ChoiceList !== "undefined" && node instanceof Window_ChoiceList;
                    var messageWindow=SceneManager._scene && SceneManager._scene._messageWindow;
                    var isSpeaker = messageWindow && (node===messageWindow._nameBoxWindow || node===messageWindow._nameWindow);
                    value.commands.forEach(function(entry) {
                        if (!entry.source || (!isWindow && /^[\d\s.,:%/+\-]+$/.test(entry.source))) return;
                        // Scrollable save lists draw an extra row outside the
                        // contents bitmap. It has no visible slot to replace.
                        if (!drawable(commandBounds(bitmap,entry))) return;
                        var closingSpeaker = isSpeaker && entry.role==="speaker" && entry.translation &&
                            ((typeof node.isClosing === "function" && node.isClosing()) ||
                             (!raw && messageWindow && ((typeof messageWindow.isClosing === "function" && messageWindow.isClosing()) || messageWindow.openness > 0)));
                        if (closingSpeaker) {value.closingWindow=node;return;}
                        var closingChoice = isChoice && typeof node.isClosing === "function" && node.isClosing() && entry.translation;
                        if (closingChoice) {value.closingWindow=node;return;}
                        if (entry.role==="speaker" && (!isSpeaker || !observed || entry.visit!==currentVisit ||
                                segment.message_slot.kind!=="namebox" || entry.source!==segment.who)) {
                            entry.revision=++serial;delete entry.translation;delete entry.role;delete entry.character_id;
                            entry.appliedFonts=false;value.dirty=true;
                        }
                        var target = {value:value,entry:entry};
                        if (entry.history) {
                            target.cacheKey = entry.historyKey;
                            readRedrawTranslation(target);
                            return;
                        }
                        var choice = isChoice && node === currentChoiceWindow && currentChoices[entry.choiceIndex];
                        if (choice && entry.source === choice.display_text.trim()) {
                            target.binding = {menu_id:currentMenu,choice_index:choice.choice_index};
                            if (menuLocation && menuLocation.dialogue_site && menuPrompt && routeContext()) {
                                var bindingSlot={menu_id:currentMenu,choice_index:choice.choice_index,menu_location:menuLocation,
                                    route_context:routeContext(),prompt_identity:menuPrompt,choice_source:choice.source,token_values:choice.token_values || {}};
                                target.cacheKey = target.liveSlot = mirrorKey('render-pack-v1','choice',bindingSlot,choice.display_text.trim());
                            }
                        } else if (isSpeaker && observed && segment.message_slot.kind==="namebox" && entry.source===segment.who) {
                            if (entry.visit!==currentVisit) {
                                entry.revision=++serial;delete entry.translation;entry.appliedFonts=false;value.dirty=true;
                            }
                            entry.role = "speaker";
                            bindSpeaker(entry,value);
                        } else if (!isChoice && entry.role !== "choice") {
                            target.cacheKey = entry.interfaceUsage
                                ? JSON.stringify([entry.interfaceUsage.context_key,entry.source])
                                : "interface:" + entry.source;
                        }
                        readRedrawTranslation(target);
                        if (target.liveSlot) {
                            useMirror(target,mirroredSlot(target.liveSlot),target.liveSlot);
                        } else if (!isSpeaker && !isChoice && entry.role!=='choice') useMirror(target,uiMirror(entry),'ui');
                        output.push(entry);
                        nextUnits[entry.id] = target;
                    });
                }
            }
            for(var i=0;i<visible.length;i+=5) {
                var node=visible[i],value=state(visible[i+1]),sprites=next.get(value);
                if (!sprites) {
                    sprites=[];
                    next.set(value,sprites);
                    if (value.width!==visible[i+3] || value.height!==visible[i+4] || !prior ||
                            prior.web!==webFontRevision || prior.policy!==nativePolicy || prior.font!==fontGeneration)
                        value.dirty=true;
                    value.width=visible[i+3];value.height=visible[i+4];
                    capture(node,value,node instanceof Window_Base);
                }
                if (visible[i+2]) sprites.push(visible[i+2]);
            }
            active.forEach(function(value) {if (!next.has(value)) restore(value);});
            active = [];
            next.forEach(function(sprites,value) {
                value.sprites = sprites;
                if (value.dirty) render(value);
                active.push(value);
            });
            units = nextUnits;
            var rows=output.map(function(entry){return snapshotRow(entry,nextUnits[entry.id],observed);});
            if (!publishedRows || publishedRows.length!==rows.length ||
                    rows.some(function(row,i){return row!==publishedRows[i];})) {
                publishedRows=rows;
                send({type:"presentation_snapshot",version:++version,state_version:currentStateVersion === null ? -1 : currentStateVersion,units:rows});
            }
        }
        var updateDepth=0, inTick=false;
        function collectFrame(hook) {
            if (!enabled) return;
            if(leaseDeadline && Date.now()>=leaseDeadline) {
                presentation.reset();send(assign({type:'presentation_status'},status('lease-expired')));return;
            }
            // collect owns semantic/bitmap deduplication. A Graphics frame can
            // contain a new page, menu or atomic mirror commit.
            collect();
        }
        if (engine==="rpgmaker_mz" && typeof Graphics!=="undefined" && typeof Graphics.setTickHandler==="function") {
            // MZ may run several logical updates before one PIXI render.
            function captureTick(tick) {
                return function() {
                    inTick=true;
                    try {
                        var result=tick.apply(this,arguments);
                        collectFrame("update");
                        return result;
                    } finally {inTick=false;}
                };
            }
            var setTickHandler=Graphics.setTickHandler;
            Graphics.setTickHandler=function(handler) {
                return setTickHandler.call(this,handler && captureTick(handler));
            };
            if (Graphics._tickHandler) Graphics._tickHandler=captureTick(Graphics._tickHandler);
        }
        var update = SceneManager.updateMain;
        if (typeof update === "function") SceneManager.updateMain = function() {
            if (enabled && leaseDeadline && Date.now() >= leaseDeadline) {
                presentation.reset();
                send(assign({type:'presentation_status'},status('lease-expired')));
            }
            updateDepth++;
            try {
                var result = update.apply(this,arguments);
                if (updateDepth===1 && !inTick) collectFrame("update");
                return result;
            } finally {updateDepth--;}
        };
        var renderScene = SceneManager.renderScene;
        if (typeof renderScene === "function") SceneManager.renderScene = function() {
            collectFrame("render");
            return renderScene.apply(this,arguments);
        };
        loadStartup();
        return {
            nativeRevealPhase:revealPhase,
            collectFrame:collectFrame,
            beginPage:function(source,location,stateVersion) {
                if (!progress || progress.version!==stateVersion)
                    progress={version:stateVersion,state:'waiting',deadline:Date.now()+8000,revision:-1};
                var policy=pagePolicy('begin',{source:source,location:location,visit:currentVisit,state_version:stateVersion});
                verifiedSites=!!(policy && policy.verified_sites);
            },
            invalidate:function(){progress=null;pagePolicy('invalidate',{});invalidateRedrawTranslations(null,null,true);},
            translated:function(windowObject) {
                var value=enabled && windowObject && states.get(windowObject.contents);
                return !!(value && value.mirror && ((value.dialogue && value.dialogue.translation && !fontProblem(value.dialogue)) ||
                    value.commands.some(function(entry){return !!entry.translation && !fontProblem(entry);})));
            },
            waiting:waiting,
            reset:function(keepPage) {
                leaseDeadline = 0; leaseId = '';
                staging = null;
                enabled = false;
                if (!keepPage) historyEdits.clear();
                pagePolicy('reset',{keep_page:!!keepPage});
                active.forEach(restore);active = [];units = Object.create(null);publishedRows=null;
                visible.length=0;scanned.length=0;bitmapGroups.clear();lastCapture=null;preparedView=null;
                if (!keepPage) {
                    invalidateRedrawTranslations();
                    Object.keys(privateFaces).forEach(forgetFace);
                    mirror=Object.create(null);mirrorScope=null;cacheRevision=null;cacheOrder=-1;staging=null;committed=null;defaultFonts=[];
                }
            },
            resetConnection:function() {
                // The wire graph changes on hot attach, but the live bitmaps
                // and persistent content scope still belong to this game.
                // Retain them only under the old, non-renewable lease until
                // the replacement is committed or an explicit revocation.
                if (enabled && leaseDeadline>Date.now()) {
                    leaseId='';
                    staging=committed=cacheRevision=null;
                    cacheOrder=-1;
                    historyEdits.clear();
                    preparedView=publishedRows=lastCapture=null;
                    progress=null;
                    // Per-bitmap redraw plans still describe the current pixels.
                    // Revocation and scope replacement retire them atomically.
                } else this.reset();
                modeOrder=-1;mirrorEpoch=0;
                if (!enabled) mirrorLanguage=null;
                startupReason='absent';
            },
            ready:function(){send(assign({type:'presentation_ready'},status()));},
            handle:function(message) {
                var error = "", accepted = message.action==='apply' ? [] : null, renewed = false;
                lastNativeError='';
                try {
                    if (message.session_id!==sessionId || message.graph_id && message.graph_id!==extensionSession) throw new Error('stale-session');
                    if (typeof message.font_generation==='number' && message.font_generation<fontGeneration) throw new Error('stale-font-generation');
                    if (message.action==='cache_sync') {
                        if (!receiveCache(message)) return;
                    }
                    if (message.action!=='cache_sync' && message.action!=='font_defaults' &&
                            typeof message.render_order==='number' && message.render_order<cacheOrder)
                        throw new Error('stale-render-order');
                    if (message.action === 'history_clear' && message.session_id === sessionId) {
                        if (revokeMirror(message.render_scope_epoch,message.target_lang,message.manual) && enabled) collect();
                        return;
                    }
                    if (message.action === 'history_edit' && message.session_id === sessionId) {
                        var address = historyKey(message.visit,message.source), prior = historyEdits.get(address);
                        var versionKey = String(message.version);
                        if (!prior || versionKey.length>prior.version.length ||
                                versionKey.length===prior.version.length && versionKey>=prior.version) {
                            historyEdits.set(address,{version:versionKey,translation:message.translation});
                            if (historyEdits.size>2048) historyEdits.delete(historyEdits.keys().next().value);
                            if (enabled) collect();
                        }
                        return;
                    }
                    if (typeof message.font_generation === 'number') {
                        if (message.font_generation < fontGeneration) throw new Error('stale-font-generation');
                        if (message.font_generation > fontGeneration) {
                            fontGeneration = message.font_generation;
                            redrawFonts.clear(); preparedFonts.clear(); redrawRevision++;
                            Object.keys(privateFaces).forEach(function(key){
                                if(privateFaces[key].status!=='ready') forgetFace(key);
                            });
                            Object.keys(units).forEach(function(id){
                                var target=units[id],entry=target.entry;
                                entry.lockedFamilies=null;entry.fonts=[];entry.appliedFonts=false;entry.coverage=null;entry.textLayout=null;
                                target.value.dirty=true;
                            });
                        }
                    }
                    if(message.layout_policy) nativePolicy=message.layout_policy;
                    if (message.action==='page_progress') {
                        if(progress && progress.version===message.state_version && progress.revision<message.display_revision){
                            progress.state=message.state;progress.revision=message.display_revision;
                        }
                        return;
                    }
                    if (message.action === 'capabilities') {
                        if (nativeGuests) nativeGuests.acquire('embedded');
                        this.ready();
                        return;
                    } else if (message.action==='font_defaults') {
                        defaultFonts=message.fonts || [];defaultFonts.forEach(fontFamily);redrawRevision++;
                        Object.keys(units).forEach(function(id){var entry=units[id].entry;entry.fonts=(entry.fonts || []).concat(defaultFonts);units[id].value.dirty=true;});
                        if(enabled)collect();
                    } else if (message.action === 'lease') {
                        renewed = !!(enabled && leaseId && message.lease_id === leaseId);
                        if (renewed) leaseDeadline = Date.now()+12000;
                    } else if (message.action === "mode") {
                        var nextOrder=message.mode_order;
                        if (typeof nextOrder === 'number' && nextOrder <= modeOrder)
                            throw new Error('stale-mode-order');
                        if (typeof message.render_scope_epoch === 'number' &&
                                !revokeMirror(message.render_scope_epoch,message.target_lang,false))
                            throw new Error('stale-render-scope');
                        if(message.mode==='embedded' && startupReason==='validated-awaiting-online-mode' && !message.lease_id)
                            throw new Error('startup-requires-mode-lease');
                        var previousGuest=nativeGuests && nativeGuests.current('embedded');
                        var freshGuest=!previousGuest || !previousGuest.handle;
                        var nextEnabled = message.mode === "embedded";
                        if (nextEnabled && (!nativeGuests || !nativeGuests.acquire('embedded').handle))
                            throw new Error('Native embedded guest unavailable');
                        if (typeof nextOrder === 'number') modeOrder = nextOrder;
                        var wasEnabled=enabled;
                        enabled = nextEnabled;
                        if (enabled && message.lease_id) {
                            leaseId = message.lease_id; leaseDeadline = Date.now()+12000;
                        }
                        if (!enabled) {
                            this.reset(true);
                            if(nativeGuests)nativeGuests.stop('embedded');
                        }
                        else {
                            if(freshGuest) {
                                this.beginPage(lastMessageSegment && lastMessageSegment.display_text,currentLocation,currentStateVersion);
                            }
                            // Existing interface windows need a drawing pass
                            // after hot attach. Message windows are read above.
                            function refresh(node) {
                                if (!node || node.visible === false) return;
                                if (node instanceof Window_Base && !(node instanceof Window_Message) && typeof node.refresh === "function") node.refresh();
                                (node.children || []).forEach(refresh);
                            }
                            if (!wasEnabled) refresh(SceneManager._scene);
                        }
                        publishedRows=null;collect();
                    } else if (message.action === "snapshot") {publishedRows=null;collect();}
                    else if (message.action === "invalidate_ui") {
                        pagePolicy('clear',{});
                        invalidateRedrawTranslations();
                        if (enabled) collect();
                    }
                    else if (message.action === "clear") {
                        mirror=Object.create(null);cacheRevision=null;staging=null;committed=null;
                        cacheOrder=typeof message.render_order==='number' ? Math.max(cacheOrder+1,message.render_order) : cacheOrder+1;
                        retireTranslations();
                        pagePolicy('clear',{});
                        invalidateRedrawTranslations();
                        active.forEach(function(value){
                            value.commands.forEach(function(entry){delete entry.translation;entry.appliedFonts=false;});
                            if (value.dialogue) {
                                delete value.dialogue.translation;
                                if (value.dialogue.inlineName) {
                                    delete value.dialogue.inlineName.translation;
                                    value.dialogue.inlineName.appliedFonts=false;
                                }
                            }
                            restore(value);
                        });
                        publishedRows=null;collect();
                    } else if (message.action === "prepare" && enabled && verifiedSites) {
                        var textRows=(message.units || []).map(function(row){
                            var text=assign({},row);
                            delete text.fallback_fonts;delete text.coverage;delete text.single_face;
                            return text;
                        });
                        var preparedResult=pagePolicy('prepare',{units:textRows,state_version:message.state_version});
                        if(preparedResult && preparedResult.accepted) {
                            preparedFonts.clear();
                            message.units.forEach(function(row){
                                var fonts=row.fallback_fonts || [];
                                fonts.forEach(fontFamily);
                                preparedFonts.set(preparedFontKey(row.source,row.translation,row.location),
                                    {fonts:fonts,coverage:row.coverage,textLayout:row.text_layout,anchors:row.style_spans});
                            });
                            active.forEach(function(value){if(value.dialogue && value.dialogue.visit===preparedResult.visit)value.dirty=true;});
                            collect();
                        }
                    } else if (message.action === "apply" && enabled) {
                        collect();
                        var changed = new Set();
                        (message.units || []).forEach(function(row) {
                            var target = units[row.id];
                            if (!target || target.entry.source !== row.source || target.entry.revision !== row.revision ||
                                    (row.role && row.role!==(target.entry.role || "interface"))) return;
                            if (target.entry.role==="dialogue" || target.entry.role==="speaker") {
                                if (target.binding || target.entry.role==="speaker") {
                                    if (row.state_version!==currentStateVersion || !sameMessageLocation(row.location,currentLocation)) return;
                                }
                                if (target.entry.role==="speaker" && row.character_id!==target.entry.character_id) return;
                            }
                            if (target.entry.translation !== row.translation || typeof message.font_generation !== 'number') target.entry.lockedFamilies=null;
                            target.entry.translation = row.translation;
                            target.entry.anchors=row.style_spans;
                            target.entry.textLayout=row.text_layout;
                            if (!target.entry.lockedFamilies) {
                                target.entry.fonts = row.fallback_fonts || [];
                                target.entry.coverage = row.coverage;
                            }
                            accepted.push(row.id);
                            target.entry.appliedFonts = true;
                            rememberHistory(target.entry.role,target.entry.visit,lastMessageSegment,
                                row.source,row.translation,target.entry.fonts,target.entry.coverage);
                            saveRedrawTranslation(target.cacheKey,row.translation,target.entry.fonts,true,
                                row.font_adapted && target.entry.redrawFont,target.entry.coverage,row.text_layout,row.style_spans,target.liveSlot);
                            pagePolicy('applied',{role:target.entry.role,visit:target.entry.visit,source:row.source,location:row.location});
                            changed.add(target.value);
                        });
                        changed.forEach(render);
                    }
                    if(lastNativeError)throw new Error(lastNativeError);
                } catch (failure) {error = String(failure);}
                var result={type:"presentation_result",request_id:message.request_id,mode:enabled ? "embedded" : "overlay",error:error};
                if (message.action==='cache_sync') result.cache_revision=cacheRevision;
                if (message.action==='lease') {result.lease_renewed=renewed;result.lease_id=message.lease_id;}
                if (accepted) result.applied_unit_ids=accepted;
                send(result);
            }
        };
    }







    function packetText(payload) {
        if (payload.type === 'hook_ready' || payload.type === 'presentation_ready' || payload.type === 'presentation_status')
            payload.control_port = controlPort;
        payload.protocol_version = 3;
        payload.graph_id = extensionSession;
        payload.route_revision = routeRevision;
        payload.event_seq = ++eventSequence;
        if (payload.state_version === undefined) payload.state_version = eventSequence;
        payload.engine = engine;
        payload.engine_version = String(Utils.RPGMAKER_VERSION || "");
        payload.session_id = sessionId;
        payload.game_extensions_session = extensionSession;
        if (payload.type === "presentation_snapshot" && typeof performance !== "undefined" &&
                typeof performance.now === "function") {
            payload.client_sent_mono_ms = Math.floor(performance.now());
        }
        return JSON.stringify(payload);
    }
    var pendingUplink = 0;
    var exitRequested = false;
    function send(payload,followup) {
        if (exitRequested) return;
        try {
            var net = require("net");
            var raw = packetText(payload);
            var socket = null, stream = false;
            var connectedBeforeReturn = false;
            socket = net.createConnection({ host: "127.0.0.1", port: socketPort }, function() {
                if (socket) {if (!stream) socket.end(raw);}
                else connectedBeforeReturn = true;
            });
            pendingUplink++;
            socket.on("close", function() { pendingUplink--; });
            socket.setTimeout(5000, function() { socket.destroy(); });
            socket.on("error", function() {});
            stream = followup && typeof socket.write === 'function';
            if (stream) {
                // The hook server accepts NUL-delimited packets. Sharing the
                // connection keeps even a large current ahead of its forecast.
                socket.write(raw+"\0");
                var closed=false;
                return function(next) {
                    if (closed) return;
                    closed=true;
                    if (next) socket.end(packetText(next));
                    else socket.end();
                };
            }
            if (connectedBeforeReturn) socket.end(raw);
        } catch (error) {
            // The game must keep running when RenpyLens is not listening.
        }
    }



    function setupControlServer() {
        if (exitRequested) return;
        try {
            var net = require("net");
            var fallback = false;
            var server = net.createServer(function(client) {
                var chunks = "";
                client.setEncoding("utf8");
                client.on("data", function(chunk) { chunks += chunk; });
                client.on("end", function() {
                    if (exitRequested || controlServer !== server) return;
                    try {
                        var message = JSON.parse(chunks);
                        if (String(message.session_id || "") !== sessionId) return;
                        if (message.graph_id && message.graph_id !== extensionSession) return;
                        if (message.command === 'renderer_ready_ack' &&
                                message.graph_id === extensionSession && message.control_port === controlPort) {
                            readyAcknowledged = true;
                            clearReadyRetry();
                            return;
                        }
                        if (message.command === "set_prefetch_count") {
                            var generation = message.prefetch_generation;
                            if (generation !== undefined && prefetchGeneration !== null && generation < prefetchGeneration) return;
                            prefetchLimit = Number(message.lookahead_limit);
                            prefetchMode = message.prefetch_mode || 'advanced';
                            if (prefetchLimit <= 0) prefetchMode = 'off';
                            prefetchGeneration = generation === undefined ? null : generation;
                            if (nativeGuests) {
                                if (prefetchLimit > 0 && prefetchMode === 'advanced') nativeGuests.acquire('prefetch');
                                else nativeGuests.stop('prefetch');
                            }
                            if (prefetchGeneration !== null) {
                                if (prefetchMode === 'advanced') {
                                    if (!nativeGuests || !nativeGuests.current('prefetch').handle) prefetchMode = 'basic';
                                }
                                if (message.prefetch_ack || message.prefetch_mode === 'advanced')
                                    send({type:'prefetch_status', prefetch_mode:prefetchMode, prefetch_generation:prefetchGeneration,
                                        prediction_plugin:guestStatus().prefetch || {available:false,reason:'native-guest-unavailable'}});
                                publishPrefetch();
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
            function failed(error) {
                if (controlServer !== server) return;
                if (!controlReady && !fallback && (error.code === 'EADDRINUSE' || error.code === 'EACCES')) {
                    fallback = true;
                    listen(0);
                } else failControlServer(error);
            }
            function listening() {
                if (controlServer !== server) return;
                controlPort = server.address().port;
                controlReady = true;
                announceReady();
                finishReady();
            }
            // A single listening handler also covers retrying on the same
            // server in older NW.js, without leaving the first callback armed.
            server.on("error", failed);
            server.on("listening", listening);
            function listen(port) {
                try { server.listen(port, "127.0.0.1"); }
                catch (error) { failed(error); }
            }
            listen(socketPort + 1);
        } catch (error) { failControlServer(error); }
    }

    function failControlServer(error) {
        clearReadyRetry();
        controlError = String(error);
        controlReady = false;
        controlPort = null;
        controlServer = null;
        send({type:'bridge_error',message:controlError});
        if (typeof console !== 'undefined' && console.error) console.error('[RenpyLens] '+controlError);
        finishReady();
    }

    function finishReady() {
        var callbacks = readyCallbacks;
        readyCallbacks = [];
        callbacks.forEach(function(callback) { callback(connectionStatus()); });
    }

    function captureReady() {
        return typeof originalStartMessage === 'function' && typeof originalCommand101 === 'function';
    }

    function connectionStatus() {
        var guest = nativeGuests && nativeGuests.current('embedded');
        return {ok:controlReady && !controlError,error:controlError,can_capture:captureReady(),
            can_write:!!(presentation && guest && guest.handle),native_guests:guestStatus()};
    }
    function guestStatus() {
        return nativeGuests ? {prefetch:nativeGuests.status('prefetch'),embedded:nativeGuests.status('embedded')} : {};
    }

    function visitActiveInterpreters(visit) {
        function walk(interpreter) {
            while (interpreter) {
                visit(interpreter);
                var child = interpreter._childInterpreter;
                if (child) {
                    // On load/hot attach the native child link is observable,
                    // but the command that created it may no longer be known.
                    var meta = metaFor(child);
                    if (meta.parent !== interpreter) {
                        meta.parent = interpreter;
                        meta.parentIndex = undefined;
                    }
                }
                interpreter = child;
            }
        }
        if (typeof $gameMap !== "undefined" && $gameMap) {
            walk($gameMap._interpreter);
            ($gameMap._events || []).concat($gameMap._commonEvents || []).forEach(function(event) {
                if (event) walk(event._interpreter);
            });
        }
        if (typeof $gameTroop !== "undefined" && $gameTroop) walk($gameTroop._interpreter);
    }

    function snapshot() {
        try {
            var waiting = null;
            visitActiveInterpreters(function(interpreter) {
                if (interpreter._waitMode === "message") waiting = interpreter;
            });
            var scene = typeof SceneManager !== "undefined" ? SceneManager._scene : null;
            var message = scene && scene._messageWindow;
            if (!message || typeof $gameMessage === "undefined" || !$gameMessage) return;
            var raw = messageText();
            var choiceWindow = scene._choiceListWindow || message._choiceListWindow || message._choiceWindow;
            var choices = choiceWindow && choiceWindow.active ? choiceSegments(choiceWindow,message) : [];
            if (!raw && !choices.length) return;
            // Recover the actual waiting interpreter, rather than replaying an
            // event or changing its index to obtain the current dialogue.
            lastInterpreter = waiting;
            lastSignature = "";
            if (!currentVisit) currentVisit="rpgmaker/"+ ++dialogueVisit;
            // A reconnect may re-announce the same displayed message. Keep
            // its segment object (the owner of the native bitmap and reveal).
            if (!lastMessageSegment || lastMessageSegment.render.raw!==raw)
                lastMessageSegment = makeSegment(raw, message, "", false);
            if (choices.length) setChoiceMenu(choiceWindow,choices);
            publishMessage(message,choices);
        } catch (error) {}
    }

    function clearReadyRetry() {
        if (readyRetryTimer !== null) root.clearTimeout(readyRetryTimer);
        readyRetryTimer = null;
    }

    function announceReady(retry) {
        if (!controlReady) return;
        if (nativeGuests && prefetchMode === 'advanced' && prefetchLimit > 0) nativeGuests.acquire('prefetch');
        if (nativeGuests && presentation) nativeGuests.acquire('embedded');
        var status=connectionStatus();
        send({type:"hook_ready", prefetch_control:true, prefetch_modes:true, game_extensions:1,
              can_capture:status.can_capture,can_write:status.can_write,native_guests:status.native_guests,
              capabilities:["dialogue", "speaker", "choices", "prefetch", "offline_scan"]});
        send({type:"runtime_ready"});
        if (presentation) presentation.ready();
        else send({type:'presentation_ready',can_capture:status.can_capture,can_write:false,prepared_pages:false,
            actual_mode:'overlay',embedded_plugin:{available:false,reason:'renderer-unavailable'}});
        if (!retry) snapshot();
        if (!readyAcknowledged && readyRetryTimer === null) {
            readyRetryTimer = root.setTimeout(function() {
                readyRetryTimer = null;
                announceReady(true);
            }, readyRetryDelays[Math.min(readyRetryIndex++,readyRetryDelays.length-1)]);
        }
    }

    root.__renpyLensBridge = {
        translatedWindow:function(win){return presentation && presentation.translated(win);},
        waitingForTranslation:function(){return presentation && presentation.waiting();},
        nativeRevealPhase:function(win){return presentation && presentation.nativeRevealPhase(win);},
        ready: function(callback) {
            if (controlReady || controlError) callback(connectionStatus());
            else readyCallbacks.push(callback);
        },
        reconnect: function(next) {
            if (exitRequested) return;
            clearReadyRetry();
            readyRetryIndex = 0; readyAcknowledged = false;
            extensions.close();
            if (presentation) presentation.resetConnection();
            var oldPort = socketPort;
            socketPort = Number(next.socketPort || 19876);
            sessionId = String(next.sessionId || "");
            extensionSession = String(Date.now()) + ":" + Math.random();
            routeRevision = 0;
            if (nativeGuests) nativeGuests.reset(extensionSession);
            prefetchLimit = Number(next.prefetchLimit === undefined ? 19 : next.prefetchLimit);
            prefetchMode = 'advanced'; prefetchGeneration = null;
            prefetchWindow = null; prefetchInterpreter = null;
            if (oldPort === socketPort && controlReady) { announceReady(); return; }
            var old = controlServer;
            controlServer = null; controlPort = null; controlReady = false; controlError = "";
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

    var webFontRevision = 0, webFontCatalog = null, webFontSources = new WeakMap();
    var dynamicFonts = Object.create(null), webFontMatches = new Map(), faceRevisions=Object.create(null);
    function webFontsChanged(family) {
        faceRevisions[typeof family==='string' ? family.replace(/^['"]|['"]$/g,'') : '*']=++webFontRevision;
        webFontCatalog = null;
        webFontMatches.clear();
    }
    function observeLoad(owner, method) {
        if (!owner || typeof owner[method] !== "function") return;
        var original = owner[method];
        owner[method] = function(family, url) {
            var result = original.apply(this,arguments);
            if (family && url) {
                if (method === "loadFont") dynamicFonts[family] = url;
                webFontsChanged(family);
            }
            return result;
        };
    }
    observeLoad(typeof Graphics === 'undefined' ? null : Graphics,'loadFont');
    observeLoad(typeof FontManager === 'undefined' ? null : FontManager,'load');
    if (typeof window !== 'undefined' && window.FontFace) {
        var GameFontFace = window.FontFace;
        window.FontFace = function(family,source,descriptors) {
            var face = new GameFontFace(family,source,descriptors);
            if (!/^RenpyLens RPG /.test(family)) {
                webFontSources.set(face,typeof source === 'string' ? source : '');
                if(face.loaded && face.loaded.then){
                    var ready=function(){webFontsChanged(family);};
                    face.loaded.then(ready,ready);
                }
            }
            return face;
        };
        window.FontFace.prototype = GameFontFace.prototype;
    }
    if(typeof document!=='undefined' && document.fonts) ['add','delete','clear'].forEach(function(method){
        var set=document.fonts, original=set[method];
        if(!original)return;
        set[method]=function(face){
            var result=original.apply(this,arguments);
            if(!face || !/^RenpyLens RPG /.test(face.family))webFontsChanged(face && face.family);
            return result;
        };
    });
    if (typeof document !== 'undefined' && document.fonts && document.fonts.addEventListener) {
        document.fonts.addEventListener('loadingdone',function(event) {
            if (!event.fontfaces) webFontsChanged();
            else Array.prototype.forEach.call(event.fontfaces,function(face){
                if(!/^RenpyLens RPG /.test(face.family))webFontsChanged(face.family);
            });
        });
    }
    if (typeof document !== 'undefined' && document.head && typeof MutationObserver==='function') {
        new MutationObserver(function(changes) {
            if (changes.some(function(change) {
                var nodes=Array.prototype.slice.call(change.addedNodes || []).concat(
                    Array.prototype.slice.call(change.removedNodes || []),[change.target]);
                return nodes.some(function(node) {
                    if(node.nodeType===3)node=node.parentNode;
                    return node && (node.tagName==='LINK' && node.rel==='stylesheet' || node.tagName==='STYLE' &&
                        !/RenpyLens RPG /.test(node.textContent));
                });
            })) webFontsChanged();
        }).observe(document.head,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['href','media']});
    }
    if(typeof CSSStyleSheet!=='undefined') ['insertRule','deleteRule'].forEach(function(method){
        var original=CSSStyleSheet.prototype[method];
        if(!original)return;
        CSSStyleSheet.prototype[method]=function(rule,index){
            var text=method==='deleteRule' && this.cssRules[rule] ? this.cssRules[rule].cssText : String(rule);
            var result=original.apply(this,arguments);
            if(/@font-face|@import/i.test(text) && !/RenpyLens RPG /.test(text))webFontsChanged();
            return result;
        };
    });
    function webFontFaces() {
        if (webFontCatalog) return webFontCatalog;
        var rows = Object.create(null);
        function add(family,src,from,weight,style,range) {
            family=String(family).replace(/^['"]|['"]$/g,'');
            if (!family || /^RenpyLens RPG /.test(family)) return;
            var url=/url\(\s*(?:"([^"]+)"|'([^']+)'|([^()]+?))\s*\)/i.exec(src || '');
            (rows[family] || (rows[family]=[])).push({src:url && (url[1] || url[2] || url[3]),
                from:from,weight:weight || 'normal',style:style || 'normal',range:range || ''});
        }
        var visited=[];
        function stylesheet(sheet) {
            if (!sheet || visited.indexOf(sheet)>=0) return;
            visited.push(sheet);
            try {rulesOf(sheet.cssRules,sheet.href || document.baseURI);} catch(ignored) {}
        }
        function rulesOf(rules,from) {
            for(var i=0;rules && i<rules.length;i++) {
                var rule=rules[i];
                if(rule.type===5) {
                    var s=rule.style;
                    add(s.getPropertyValue('font-family'),s.getPropertyValue('src'),from,
                        s.getPropertyValue('font-weight'),s.getPropertyValue('font-style'),s.getPropertyValue('unicode-range'));
                } else if(rule.styleSheet) stylesheet(rule.styleSheet);
                else if(rule.cssRules) rulesOf(rule.cssRules,from);
            }
        }
        Array.prototype.forEach.call(document.styleSheets || [],stylesheet);
        if(document.fonts && document.fonts.forEach) document.fonts.forEach(function(face) {
            add(face.family,webFontSources.get(face),document.baseURI,face.weight,face.style,face.unicodeRange);
        });
        return (webFontCatalog=rows);
    }
    function bitmapFontFile(family,bitmap,sample) {
        if (typeof document === "undefined" || !document.baseURI || typeof URL !== "function") return "";
        var base=new URL(".",document.baseURI), weight=bitmap.fontBold ? 700 : 400, best=-Infinity, winner=null;
        function relative(src,from) {
            try {var url=new URL(src,from);
                return url.href.indexOf(base.href)===0 ? decodeURIComponent(url.href.slice(base.href.length)) : "";
            } catch(ignored) {return "";}
        }
        var manager=typeof FontManager!=='undefined' && FontManager._urls && FontManager._urls[family];
        var key=JSON.stringify([family,weight,!!bitmap.fontItalic,sample,manager]);
        if(webFontMatches.has(key))return webFontMatches.get(key);
        (webFontFaces()[family] || []).forEach(function(row) {
            if (!row.src) return;
            var range=row.range.split(','), covered=0;
            characters(sample || '').forEach(function(c) {
                var cp=c.codePointAt(0);
                if(range.some(function(part) {
                    var m=/^U\+([0-9A-F?]+)(?:-([0-9A-F]+))?$/i.exec(part.trim());
                    return !row.range || m && cp>=parseInt(m[1].replace(/\?/g,'0'),16) &&
                        cp<=parseInt(m[2] || m[1].replace(/\?/g,'F'),16);
                })) covered++;
            });
            var weights=row.weight.replace(/normal/g,'400').replace(/bold/g,'700').split(/\s+/).map(Number);
            var distance=Math.max(weights[0]-weight,weight-weights[weights.length-1],0);
            var score=covered*2000+(!!bitmap.fontItalic === /italic|oblique/.test(row.style) ? 1000 : 0)-distance;
            if(score>=best){best=score;winner=row;}
        });
        var file=winner ? relative(winner.src,winner.from) : manager ? relative(manager,base) :
            dynamicFonts[family] ? relative(dynamicFonts[family],base) : '';
        if(webFontMatches.size>=512)webFontMatches.delete(webFontMatches.keys().next().value);
        webFontMatches.set(key,file);
        return file;
    }

    function bitmapTypography(bitmap,sample) {
        if (!bitmap || typeof bitmap.fontFace !== "string") return null;
        var match = /^\s*(?:"([^"]+)"|'([^']+)'|([^,]+))/.exec(bitmap.fontFace);
        var family = match && (match[1] || match[2] || match[3]).trim();
        if (!family) return null;
        var style = (bitmap.fontBold ? "Bold" : "") + (bitmap.fontItalic ? " Italic" : "");
        var generic = /^(serif|sans-serif|cursive|fantasy)$/i.test(family) && !(match[1] || match[2]);
        var file = generic ? "" : bitmapFontFile(family,bitmap,sample);
        var observed=Math.max(faceRevisions[family] || 0,faceRevisions['*'] || 0);
        return {font:{id:generic ? "css:"+family.toLowerCase() : "rpgmaker:"+JSON.stringify([family,style.trim(),file])+(observed ? '/'+observed : ''),
            family:family,style:style.trim(),file:file}};
    }

    function actorReference(value) {
        var match = /^\\N\[(\d+)\]$/i.exec(value.trim());
        return match && Number(match[1]) > 0 && actorName(match[1]) ? Number(match[1]) : 0;
    }

    function extractSpeaker(raw, windowObject, live, hint) {
        var text = String(raw || "");
        var speaker = String(hint || ""), prefix = "", before = "", after = "";
        var actorId = actorReference(speaker);
        try {
            if (live && $gameMessage.speakerName) {
                speaker = String($gameMessage.speakerName() || "");
                actorId = actorReference(speaker);
            }
        } catch (error) {}
        if (actorId) speaker = actorName(actorId);

        var nameBox = text.match(/^\s*\\(?:N|N[1-5]|NC|NR)<([^>]+)>\s*/i);
        if (!speaker && nameBox) {
            actorId = actorReference(nameBox[1]);
            speaker = resolveRaw(windowObject, nameBox[1]);
        }
        if (live && !speaker && windowObject && windowObject._nameWindow) {
            var nameWindow = windowObject._nameWindow;
            speaker = String(nameWindow._lastNameText || nameWindow._text || "");
            actorId = actorReference(speaker);
            speaker = resolveRaw(windowObject, speaker);
        }

        if (nameBox) {prefix = nameBox[0];text = text.slice(prefix.length);}

        var slot = speaker || nameBox ? "namebox" : "none";
        var actorPrefix = text.match(/^(\s*)\\N\[(\d+)\](\s*[:：]\s*)/i);
        if (!speaker && actorPrefix) {
            speaker = actorName(actorPrefix[2]);
            actorId = speaker ? Number(actorPrefix[2]) : 0;
        }
        var bracket = text.match(/^(\s*【)([^】\r\n]{1,80})(】\s*)/);
        var inline = actorPrefix || bracket;
        if (inline) {
            if (bracket && !speaker) speaker = bracket[2].trim();
            if (slot === "none") slot = "inline";
            before=inline[1];after=inline[3];prefix+=inline[0];text=text.slice(inline[0].length);
        }
        return {speaker:stripRendered(speaker),text:text,actorId:actorId,kind:slot,prefix:prefix,before:before,after:after};
    }

    function makeSegment(raw, windowObject, speakerHint, italic, resolveVariableOnly) {
        var extracted = extractSpeaker(raw, windowObject, resolveVariableOnly !== false, speakerHint);
        var tokens = tokenData(extracted.text);
        var layout = resolveLayout(windowObject, extracted.text), displayText = stripRendered(layout);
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
        var segment = {
            source: tokens.source,
            display_text: displayText,
            token_values: tokens.token_values,
            who: stripRendered(extracted.speaker),
            character_id: extracted.actorId ? "rpgmaker:actor:"+extracted.actorId : "",
            italic: !!italic
        };
        segment.message_slot = {kind:extracted.kind,prefix:extracted.prefix,source:tokens.source,
            who:segment.who,character_id:segment.character_id};
        Object.defineProperty(segment,"render",{value:{raw:raw,layout:layout,before:extracted.before,after:extracted.after,
            originalPrefix:extracted.kind==="inline" && !segment.who ? resolveLayout(windowObject,extracted.prefix) : ""}});
        return segment;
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
    // JsonEx restores detached command arrays. Recover only unique owners
    // from the map and common-event databases, without modifying save data.
    // Two pages can contain identical commands but have different conditions.
    // Remember the witnessed owner for that native save generation, outside
    // JsonEx. A hint can only break a tie between structurally equal lists.
    var savedOwners = new Map();
    function saveCursor(it,system) {
        return JSON.stringify([system && system._saveCount,system && system._framesOnSave,
            it._mapId,it._eventId,it._depth,it._index]);
    }
    function restoredOwner(list, pages, common, mapId, eventId, witness) {
        var match = null, ambiguous = false, signature, confirmed = null;
        function consider(candidate, owner) {
            var commands = candidate && candidate.list;
            if (!commands || commands.length !== list.length) return;
            if (!signature) signature = canonicalBinding(list);
            if (canonicalBinding(commands) !== signature) return;
            if (witness && JSON.stringify(owner) === witness) confirmed = owner;
            if (match) ambiguous = true;
            match = owner;
        }
        pages.forEach(function(page,i) {consider(page,['map',mapId,eventId,i]);});
        common.forEach(function(event,i) {if (i) consider(event,['common',i]);});
        return ambiguous ? confirmed : match;
    }

    function dialogueListOwner(interpreter) {
        var list = interpreter._list, eventId = interpreter._eventId, mapId = interpreter._mapId;
        if (!list) return null;
        var meta = metaFor(interpreter);
        if (meta.ownerList === list && meta.ownerMap === mapId && meta.ownerEvent === eventId && meta.owner)
            return meta.owner;
        var event = typeof $dataMap !== 'undefined' && $dataMap && $dataMap.events && $dataMap.events[eventId];
        var pages = event && event.pages || [];
        var common = typeof $dataCommonEvents !== 'undefined' && $dataCommonEvents || [];
        var page = firstIndex(pages,function(candidate){return candidate && candidate.list === list;});
        var owner = page >= 0 ? ['map',mapId,eventId,page] : null;
        if (!owner) {
            var id = firstIndex(common,function(candidate){return candidate && candidate.list === list;});
            if (id > 0) owner = ['common',id];
        }
        if (!owner && meta.restored && meta.checkedMap !== pages) {
            meta.checkedMap = pages;
            owner = restoredOwner(list,pages,common,mapId,eventId,meta.savedOwner);
        }
        meta.ownerList=list;meta.ownerMap=mapId;meta.ownerEvent=eventId;meta.owner=owner;
        return owner;
    }

    // RPG Maker's Game_Interpreter._branch retains stale indent entries across
    // events, ended blocks, loops, and repeated choice menus. Command ownership
    // and call-stack indices already identify the static script site.
    function dialogueSite(interpreter, index, forecast) {
        var path = [];
        for (var cursor = interpreter; cursor;) {
            var owner = forecast ? cursor.listOwner : dialogueListOwner(cursor);
            if (!owner || !(forecast ? hasPredictionCommand(cursor,index) : cursor._list[index])) return '';
            path.unshift([owner, index, []]);
            // A common event owns its script, independently of its caller.
            if (owner[0] === 'common') break;
            var meta = forecast ? null : metaFor(cursor);
            index = forecast ? cursor._renpyLensParentIndex : meta.parentIndex;
            var parent = forecast ? cursor._renpyLensParentInterpreter : meta.parent;
            if (!parent && cursor._depth > 0) return '';
            cursor = parent;
        }
        return path.length ? 'rpgmaker-dialogue/v1/' + JSON.stringify(path) : '';
    }

    function dialogueLocation(interpreter, index, forecast) {
        if (index === undefined) index = interpreter._index;
        var location = {map:interpreter._mapId, event:interpreter._eventId, command:index, depth:interpreter._depth};
        var site = dialogueSite(interpreter, location.command, forecast);
        if (site) {
            location.dialogue_site = site;
            var owner = forecast ? interpreter.listOwner : dialogueListOwner(interpreter);
            if (owner[0] === 'common') {
                location.map = location.event = location.depth = 0;
            }
        }
        return location;
    }

    // GPL-3.0-only. Event traversal from RenpyLens v1.6.0. Current segment
    // and occurrence identities are supplied by the bridge shared with native mode.
    function basicInterpreterPrefetch(windowObject, origin) {
        var items = [], interpreter = origin, steps = 8192, textLeft = 65536;
        var limit = Math.min(60,prefetchLimit);
        var boundaries = {102:1,111:1,112:1,113:1,115:1,119:1,201:1,301:1};
        var rules = origin && origin._renpyLensTextReplacements || [];
        while (interpreter && interpreter._list && items.length < limit) {
            var list = interpreter._list;
            var index = Number(interpreter._index || 0) + (interpreter === origin ? 1 : 0);
            while (index < list.length && items.length < limit) {
                if (steps-- <= 0) return items;
                var command = predictionCommand(interpreter,index), code = command && command.code;
                if (!code || boundaries[code]) break;
                var cursor = index + 1, segment = null;
                if (code === 101) {
                    var lines = [], params = command.parameters || [];
                    while (cursor < list.length) {
                        if (steps <= 0) return items;
                        var line = predictionCommand(interpreter,cursor);
                        if (!line || line.code !== 401) break;
                        steps--;
                        var text = line.parameters[0];
                        textLeft -= text.length + (lines.length ? 1 : 0);
                        if (textLeft < 0) return items;
                        lines.push(text);
                        cursor++;
                    }
                    segment = makeSegment(lines.join('\n'),windowObject,params[4] || '',false,false);
                    if (isVariableOnlySource(segment.source)) segment = null;
                } else {
                    if (code === 355 && (textLeft -= command.parameters[0].length) < 0) return items;
                    var literal = executedDialogue(command, rules);
                    if (literal) segment = makeSegment(literal,windowObject,'',false,false);
                }
                if (segment && segment.source) {
                    segment.location = dialogueLocation(interpreter,index,true);
                    items.push(segment);
                }
                index = cursor;
            }
            interpreter = interpreter._renpyLensParentInterpreter || null;
        }
        return items;
    }

    // Keep the visible page's cursor even when prediction is disabled. The
    // lists are read only on demand and only detached frames cross into C++.
    function capturePredictionCursor(interpreter) {
        if (!interpreter) return null;
        var meta = metaFor(interpreter);
        // Both predictors advance once from the message command. MV may
        // already point at the next 101 when Window_Message starts.
        var index = interpreter === lastInterpreter && meta.messageIndex !== undefined ?
            meta.messageIndex : interpreter._index;
        return {list:interpreter._list, _index:index,
            _depth:interpreter._depth, _mapId:interpreter._mapId, _eventId:interpreter._eventId,
            listOwner:dialogueListOwner(interpreter),
            _renpyLensParentInterpreter:capturePredictionCursor(meta.parent), _renpyLensParentIndex:meta.parentIndex,
            _renpyLensTextReplacements:meta.replacements.slice()};
    }

    var projectionSources = new WeakMap(), listProjections = new WeakMap();
    function projectedFrame(cursor,list) {
        var frame = assign({},cursor,{_list:{length:list ? list.length : 0}});
        delete frame.list;
        if (list) projectionSources.set(frame,{list:list,commands:new Map()});
        return frame;
    }
    function freezeInterpreter(cursor) {
        if (!cursor) return null;
        if (cursor.frame) return cursor.frame;
        var frame = projectedFrame(cursor,cursor.list);
        delete frame.frame;
        frame._renpyLensParentInterpreter = freezeInterpreter(cursor._renpyLensParentInterpreter);
        return cursor.frame=frame;
    }
    function hasPredictionCommand(frame,index) {
        var source=projectionSources.get(frame);
        return source && (source.commands.has(index) || !!source.list[index]);
    }
    function predictionCommand(frame,index) {
        var source = projectionSources.get(frame);
        if (!source) return null;
        if (source.commands.has(index)) return source.commands.get(index);
        var list = source.list, command = list[index];
        if (!command) return null;
        var code = Number(command.code), params = command.parameters || [], parameter;
        if (code === 101) parameter = String(params[4] || '');
        if (code === 117) parameter = integer(params[0]) ? params[0] : null;
        if (code === 401 || code === 355) parameter = String(params[0] || '');
        var projection = listProjections.get(list);
        if (!projection) { projection = new Map(); listProjections.set(list,projection); }
        // Code and the consumed parameter are the version of this slot. Check
        // both on every read so replacing or editing an event in place works.
        var previous = projection.get(index);
        if (previous && previous.code === code &&
                (code === 101 ? previous.parameters[4] : previous.parameters && previous.parameters[0]) === parameter) {
            source.commands.set(index,previous);
            return previous;
        }
        var detached = {code:code};
        if (code === 101) detached.parameters = ['',0,0,0,parameter];
        else if (parameter !== undefined) detached.parameters = [parameter];
        if (projection.size >= 8192 && !previous) projection.delete(projection.keys().next().value);
        projection.set(index,detached);
        source.commands.set(index,detached);
        return detached;
    }

    function commonEventFrame(interpreter, index, id) {
        if (!integer(id) || id <= 0 || typeof $dataCommonEvents === 'undefined' ||
                typeof $gameMap === 'undefined' || !$gameMap || !integer($gameMap._mapId)) return null;
        var event = $dataCommonEvents && $dataCommonEvents[id];
        if (!event || !Array.isArray(event.list) || !(interpreter._depth < 8)) return null;
        for (var cursor = interpreter; cursor; cursor = cursor._renpyLensParentInterpreter) {
            if (cursor.listOwner && cursor.listOwner[0] === 'common' && cursor.listOwner[1] === id) return null;
        }
        return projectedFrame({_index:0, _depth:interpreter._depth + 1,
            listOwner:['common',id],
            _mapId:$gameMap._mapId, _eventId:interpreter._mapId === $gameMap._mapId ? interpreter._eventId : 0,
            _renpyLensParentInterpreter:interpreter, _renpyLensParentIndex:index},event.list);
    }

    function bindMessage(segment, location) {
        segment.route_context = routeContext();
        if (location && segment.message_slot) location.message_slot = segment.message_slot;
    }

    function interpreterPrefetch(windowObject, origin) {
        var items = forecastMessages(windowObject, origin);
        items.forEach(function(item) {
            bindMessage(item, item.location);
        });
        return items;
    }

    function publishPrefetch(finish) {
        if (!prefetchWindow || !prefetchInterpreter || !lastMessageSegment ||
                prefetchMode === 'off' || !(prefetchLimit > 0)) return;
        var stateVersion = currentStateVersion, node = currentDialogueNode, generation = prefetchGeneration, graph = extensionSession;
        var items = interpreterPrefetch(prefetchWindow,freezeInterpreter(prefetchInterpreter));
        if (stateVersion !== currentStateVersion || generation !== prefetchGeneration || graph !== extensionSession) return;
        var payload = {type:'prefetch',state_version:stateVersion,node_id:node,prefetch:items};
        if (generation !== null) payload.prefetch_generation = generation;
        if (finish) finish(payload);
        else send(payload);
    }

    function forecastMessages(windowObject, origin) {
        if (prefetchLimit <= 0 || prefetchMode === 'off') return [];
        if (prefetchMode === 'basic') return basicInterpreterPrefetch(windowObject, origin);
        var guest=nativeGuests && nativeGuests.current('prefetch');
        if(!guest || !guest.handle)return [];
        try {
            var commonEventsReady = typeof $dataCommonEvents !== 'undefined' && $dataCommonEvents &&
                typeof $gameMap !== 'undefined' && $gameMap && integer($gameMap._mapId);
            return guest.module.predict(guest.handle,guest.scope,origin,windowObject,
                {segment:function(raw,win,hint,italic){return makeSegment(raw,win,hint,italic,false);},
                    variableOnly:isVariableOnlySource, literal:scriptLiteral,
                    commonEvent:commonEventsReady ? commonEventFrame : null, command:predictionCommand,
                    location:function(frame,index) { return dialogueLocation(frame,index,true); }},prefetchLimit);
        } catch(error) {
            nativeGuests.fail('prefetch','guest-operation-failed');
            if (prefetchGeneration !== null) {
                send({type:'prefetch_status',prefetch_mode:'basic',prefetch_generation:prefetchGeneration,
                    prediction_plugin:nativeGuests.status('prefetch')});
                prefetchMode = 'basic';
                return basicInterpreterPrefetch(windowObject,origin);
            }
            return [];
        }
    }

    function emitCurrent(segment, choices, menuActive, transport) {
        choices = choices || [];
        if (segment) bindMessage(segment, currentLocation);
        if (segment && !menuActive && !currentDialogueNode && currentVisit) currentDialogueNode=currentVisit;
        if (segment && currentDialogueNode) segment.node_id=currentDialogueNode;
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
            prefetch_pending: !menuActive && !!lastInterpreter && prefetchMode!=='off' && prefetchLimit>0,
            prefetch: []
        };
        payload.route_context=segment ? segment.route_context : routeContext();
        if(menuActive) {
            // command101 calls setupChoices before startMessage. The prompt
            // slot and resolved tokens exist only now, at menu publication.
            if (segment && segment.source && currentLocation && currentLocation.dialogue_site) {
                menuPrompt={location:JSON.parse(JSON.stringify(currentLocation)),source:segment.source,
                    speaker:segment.who,character_id:segment.character_id,token_values:segment.token_values || {}};
            }
            payload.menu_location=menuLocation;payload.prompt_identity=menuPrompt;
            choices.forEach(function(choice) {
                choice.menu_id=currentMenu;choice.menu_location=menuLocation;choice.prompt_identity=menuPrompt;
                choice.choice_source=choice.source;choice.route_context=routeContext();
            });
        }
        if (prefetchGeneration !== null) payload.prefetch_generation = prefetchGeneration;
        if (menuActive) { prefetchWindow = null; prefetchInterpreter = null; }
        var signature = JSON.stringify([currentVisit, currentLocation, payload.who, payload.what, payload.choices,
            payload.menu_active, segment && segment.character_id]);
        if (signature === lastSignature) return currentStateVersion;
        lastSignature = signature;
        var finish=send(payload,transport && payload.prefetch_pending);
        if (transport) transport.finish=finish;
        currentStateVersion = payload.state_version;
        return payload.state_version;
    }

    function publishMessage(windowObject,choices) {
        var transport={};
        var stateVersion=emitCurrent(lastMessageSegment,choices,choices.length>0,transport);
        try {
            if (presentation) presentation.beginPage(lastMessageSegment.display_text,currentLocation,stateVersion);
            if (!choices.length) {
                prefetchWindow=windowObject;
                prefetchInterpreter=capturePredictionCursor(lastInterpreter);
                publishPrefetch(transport.finish);
            }
        } finally {
            if (transport.finish) transport.finish();
        }
    }


    var originalClear = Game_Interpreter.prototype.clear;
    if (typeof originalClear === 'function') {
        Game_Interpreter.prototype.clear = function() {
            interpreterMeta.delete(this);
            return originalClear.apply(this, arguments);
        };
    }
    var originalSetup = Game_Interpreter.prototype.setup;
    if (typeof originalSetup === 'function') {
        Game_Interpreter.prototype.setup = function() {
            var result = originalSetup.apply(this, arguments);
            dialogueListOwner(this);
            return result;
        };
    }
    var originalSetupChild = Game_Interpreter.prototype.setupChild;
    if (typeof originalSetupChild === "function") {
        Game_Interpreter.prototype.setupChild = function() {
            var result = originalSetupChild.apply(this, arguments);
            if (this._childInterpreter) {
                var meta = metaFor(this._childInterpreter);
                meta.parent = this;
                meta.parentIndex = this._index;
            }
            return result;
        };
    }

    var originalCommand355 = Game_Interpreter.prototype.command355;
    if (typeof originalCommand355 === "function") {
        Game_Interpreter.prototype.command355 = function() {
            var script=commandScript(this), rules = textReplacementRules(script);
            var literalAssignment=/^\s*\$gameVariables\.setValue\(\s*\d+\s*,\s*"(?:\\.|[^"\\])*"\s*\)\s*;?\s*$/.test(script);
            var assigned = literalAssignment ? executedDialogue((this._list || [])[this._index],metaFor(this).replacements) : "";
            var assignmentLocation = assigned ? dialogueLocation(this) : null;
            var result = originalCommand355.apply(this, arguments);
            if (assigned) metaFor(this).assignedDialogue = {source:assigned,location:assignmentLocation};
            if (rules.length) {
                // Nested message-filter common events should inform the
                // message interpreter which later builds the prefetch list.
                var target = this;
                while (target) {
                    var meta = metaFor(target);
                    Array.prototype.push.apply(meta.replacements, rules);
                    target = meta.parent;
                }
            }
            return result;
        };
    }

    var originalCommand101 = Game_Interpreter.prototype.command101;
    Game_Interpreter.prototype.command101 = function() {
        if (!$gameMessage.isBusy()) {
            lastInterpreter = this;
            metaFor(this).messageIndex = this._index;
            currentVisit = "rpgmaker/" + ++dialogueVisit;
            currentLocation = dialogueLocation(this);
            var branch = this._list && this._list[this._index-1];
            var command = this._list && this._list[this._index];
            // Only the first text command directly inside the selected
            // branch has a self-contained menu context that can be replayed.
            currentDialogueNode = selectedChoice && metaFor(this).selectedChoice === selectedChoice &&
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
        var typography = bitmapTypography(this.contents,lastMessageSegment.display_text);
        if (typography) lastMessageSegment.typography = typography;
        // A common event may render a literal assigned by its parent. Use
        // that executed assignment's location only when its resolved body
        // matches this actual page, keeping forecast and live identities equal.
        var origin=lastInterpreter, assignedLocation=null;
        while(origin) {
            var meta = metaFor(origin), assigned = meta.assignedDialogue;
            if(!assignedLocation && assigned && assigned.source===lastMessageSegment.display_text)assignedLocation=assigned.location;
            delete meta.assignedDialogue;
            origin = meta.parent;
        }
        if(assignedLocation)currentLocation=assignedLocation;
        publishMessage(this,[]);
        return result;
    };

    function scriptSlot(windowObject, visual) {
        var mapping = windowObject._choiceMap || (typeof $gameMessage !== "undefined" && $gameMessage._choiceMap);
        var original = mapping && mapping[visual];
        return integer(original) && original >= 0 ? original : visual;
    }
    function choiceSegments(choiceWindow, windowObject) {
        return (choiceWindow._list || []).map(function(entry,index) {
            var choice = makeSegment(String(entry.name || ""), windowObject, "", false);
            var typography = bitmapTypography(choiceWindow.contents,choice.display_text);
            if (typography) choice.typography = typography;
            choice.choice_index = scriptSlot(choiceWindow,index);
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
        emitCurrent(lastMessageSegment || makeSegment("", windowObject, "", false), choices, true);
        if (presentation) presentation.collectFrame("choices");
        return result;
    };

    if (typeof Game_Message !== "undefined") {
        var originalMessageClear = Game_Message.prototype.clear;
        Game_Message.prototype.clear = function() {
            var result = originalMessageClear.apply(this, arguments);
            currentVisit = null; currentLocation = null; lastMessageSegment = null;
            currentDialogueNode = "";
            currentMenu = ""; currentChoiceWindow = null; currentChoices = [];
            menuLocation = menuPrompt = null;
            return result;
        };
    }
    var originalSetupChoices = Game_Interpreter.prototype.setupChoices;
    if (typeof originalSetupChoices === "function") {
        Game_Interpreter.prototype.setupChoices = function() {
            lastInterpreter = this;
            selectedChoice = null;
            currentChoiceWindow = null; currentChoices = [];
            menuLocation=dialogueLocation(this);
            menuPrompt=!lastMessageSegment && !messageText() ? {kind:'none'} : null;
            if (!currentVisit) {
                currentVisit = "rpgmaker/" + ++dialogueVisit;
                currentLocation = {map:this._mapId, event:this._eventId, command:this._index, depth:this._depth};
            }
            var owner = dialogueListOwner(this);
            currentMenu = owner && owner[0] === 'map' && !this._depth
                ? choiceSitePrefix + JSON.stringify([owner[1],owner[2],owner[3],[this._index]])
                : menuLocation.dialogue_site ? choiceSitePrefix+menuLocation.dialogue_site : "";
            return originalSetupChoices.apply(this, arguments);
        };
    }
    var originalChoiceOk = Window_ChoiceList.prototype.callOkHandler;
    if (typeof originalChoiceOk === "function") {
        Window_ChoiceList.prototype.callOkHandler = function() {
            var visual = this.index(), row = (this._list || [])[visual], index = scriptSlot(this,visual);
            if (row) {
                var choice = makeSegment(String(row.name || ""),this._messageWindow,"",false);
                var prompt = lastMessageSegment;
                if (currentMenu.indexOf(choiceSitePrefix) === 0 && this === currentChoiceWindow && lastInterpreter) {
                    selectedChoice = {menu:currentMenu,choice:[choice.source,choice.display_text],
                        prompt:prompt && prompt.source ? [prompt.source,prompt.display_text,prompt.who] : null};
                    metaFor(lastInterpreter).selectedChoice = selectedChoice;
                }
                routeRevision++;
                send({type:"menu_selected", node_id:currentMenu, menu_version:currentStateVersion,
                    choice_index:index, choice_segment:choice});
            }
            return originalChoiceOk.apply(this, arguments);
        };
    }
    var originalChoiceCancel = Window_ChoiceList.prototype.callCancelHandler;
    if (typeof originalChoiceCancel === "function") {
        Window_ChoiceList.prototype.callCancelHandler = function() {
            var index = $gameMessage.choiceCancelType();
            selectedChoice = null;
            if (lastInterpreter) delete metaFor(lastInterpreter).selectedChoice;
            routeRevision++;
            send({type:"menu_selected", node_id:currentMenu, menu_version:currentStateVersion,
                choice_index:index, choice_segment:currentChoices.filter(function(row) {
                    return row.choice_index === index;
                })[0] || null});
            return originalChoiceCancel.apply(this,arguments);
        };
    }
    if (typeof DataManager !== "undefined") {
        var makeSave=DataManager.makeSaveContents;
        if(typeof makeSave==='function')DataManager.makeSaveContents=function() {
            var contents=makeSave.apply(this,arguments);
            // Retire historical route logs before autosave serializes/compresses them.
            delete contents.renpylensRoute;
            visitActiveInterpreters(function(it) {
                var owner = dialogueListOwner(it);
                if (!owner) return;
                var key = saveCursor(it,contents.system), value = JSON.stringify(owner);
                if (savedOwners.has(key) && savedOwners.get(key)!==value) value=null;
                savedOwners.set(key,value);
                if (savedOwners.size>256) savedOwners.delete(savedOwners.keys().next().value);
            });
            return contents;
        };
        var loadRoute=null, loadGame=DataManager.loadGame;
        if (typeof loadGame==='function') DataManager.loadGame=function() {
            // MV and MZ recreate game objects before extracting the save.
            // Preserve the old route until that load can publish its own boundary.
            var load={hadRoute:!!(currentVisit || lastSignature || routeRevision),committed:false};
            loadRoute=load;
            function finish() {if (loadRoute===load) loadRoute=null;}
            try {
                var result=loadGame.apply(this,arguments);
                if (result && typeof result.then==='function') return result.then(function(value){
                    finish();return value;
                },function(error){finish();throw error;});
                finish();return result;
            } catch(error) {finish();throw error;}
        };
        ["createGameObjects", "extractSaveContents"].forEach(function(name) {
            var original = DataManager[name];
            if (typeof original !== "function") return;
            DataManager[name] = function() {
                // Title and save-preview plugins can construct game objects
                // repeatedly before establishing a dialogue or choice route.
                var contents = arguments[0];
                var hadRoute = !!(currentVisit || lastSignature);
                var result = original.apply(this, arguments);
                menuLocation=null;menuPrompt=null;
                currentVisit = null; currentLocation = null; currentMenu = "";
                currentChoiceWindow = null; currentChoices = [];
                selectedChoice = null; currentDialogueNode = "";
                lastInterpreter = null; lastMessageSegment = null; lastSignature = "";
                prefetchWindow = null; prefetchInterpreter = null;
                interpreterMeta = new WeakMap();
                if (name === 'extractSaveContents') visitActiveInterpreters(function(interpreter) {
                    var meta = metaFor(interpreter);
                    meta.restored = true;
                    meta.savedOwner = savedOwners.get(saveCursor(interpreter,contents && contents.system));
                    // MV can restore the previous Bridge's enumerable fields,
                    // including its back-reference. Never trust them as a route.
                    delete interpreter._renpyLensParentInterpreter;
                    delete interpreter._renpyLensParentIndex;
                    delete interpreter._renpyLensTextReplacements;
                    delete interpreter._renpyLensAssignedDialogue;
                    delete interpreter._renpyLensVisit;
                    delete interpreter._renpyLensLocation;
                });
                var boundary=hadRoute;
                if (loadRoute) {
                    boundary = name==='extractSaveContents' && loadRoute.hadRoute && !loadRoute.committed;
                    if (boundary) loadRoute.committed=true;
                }
                if (boundary) {
                    if (presentation) presentation.invalidate();
                    routeRevision++;
                    send({type:"route_invalidated", reason:name === "extractSaveContents" ? "load" : "start"});
                }
                return result;
            };
        });
    }

    function beginExit() {
        // Close admission first. Existing uplinks own their sockets until the
        // host closes them, independently of the inbound control listener.
        exitRequested = true;
        readyAcknowledged = true;
        clearReadyRetry();
        var server = controlServer;
        controlServer = null;
        controlPort = null;
        controlReady = false;
        if (server) server.close();
    }
    if (root.addEventListener) root.addEventListener('unload',function() {
        beginExit();
        if (nativeGuests) nativeGuests.reset(extensionSession+':closed');
        if (presentation) presentation.reset();
    });
    if (typeof SceneManager !== 'undefined' && typeof SceneManager.exit === 'function') {
        var nativeExit = SceneManager.exit;
        SceneManager.exit = function() {
            if (exitRequested) return;
            beginExit();
            var receiver = this, args = arguments, until = Date.now()+1000;
            function finish() {
                var scene = receiver._scene;
                // MZ installs Scene_Map before onMapLoaded creates its windows.
                // Finish the native exit even when a map never finishes loading.
                if (pendingUplink && Date.now()<until) return setTimeout(finish,10);
                var unstarted=engine==="rpgmaker_mz" && typeof Scene_Map!=="undefined" &&
                    scene instanceof Scene_Map && !scene._mapNameWindow;
                var ownStop=unstarted && Object.getOwnPropertyDescriptor(scene,'stop');
                try {
                    if (unstarted) scene.stop=Scene_Base.prototype.stop;
                    return nativeExit.apply(receiver,args);
                } finally {
                    if (unstarted) {
                        if (ownStop) Object.defineProperty(scene,'stop',ownStop);
                        else delete scene.stop;
                    }
                }
            }
            return finish();
        };
    }
    setupControlServer();

})();
