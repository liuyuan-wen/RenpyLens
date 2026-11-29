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
