/* Temporary, event-based MV/MZ recollection rooms. No writes to the real save. */
"use strict";
var KEYS = ['$gameTemp','$gameSystem','$gameScreen','$gameTimer','$gameMessage',
    '$gameSwitches','$gameVariables','$gameSelfSwitches','$gameActors','$gameParty',
    '$gameTroop','$gameMap','$gamePlayer'];
var ROOM = /回想|回忆|回憶|画廊|畫廊|recollection|reminiscence|gallery|ギャラリー|회상/i;

// A shared final page duplicates an already collected replay page. This is
// evidence of a master unlock, unlike arbitrary switches in story branches.
exports.analyze = function(map, id) {
    var votes = {}, entries = 0, exits = [];
    (map.events || []).forEach(function(event) {
        if (!event) return;
        var pages = event.pages || [], last = pages[pages.length - 1];
        if (!last) return;
        pages.forEach(function(page) {
            var list = page.list || [];
            if (!list.some(function(c) { return c.code === 117; })) {
                list.forEach(function(c) {
                    if (c.code === 201 && c.parameters[0] === 0 && c.parameters[1] !== id) {
                        exits.push(c.parameters[1]);
                    }
                });
            }
        });
        var c = last.conditions || {}, switchId = c.switch1Id;
        if (!c.switch1Valid || c.switch2Valid || c.variableValid || c.selfSwitchValid ||
                c.actorValid || c.itemValid || !switchId || last.trigger !== 0 ||
                !(last.list || []).some(function(command) { return command.code === 117; })) return;
        var twin = pages.slice(0, -1).some(function(page) {
            return page.conditions && page.conditions.switch1Valid &&
                page.conditions.switch1Id !== switchId &&
                JSON.stringify(page.list) === JSON.stringify(last.list);
        });
        if (twin) { votes[switchId] = (votes[switchId] || 0) + 1; entries += 1; }
    });
    var masters = Object.keys(votes).filter(function(key) { return votes[key] >= 3 && votes[key] === entries; });
    if (masters.length !== 1) return null;
    var unlockSwitches = [Number(masters[0])];
    // Some rooms omit endings/bonus replays from their shared unlock page.
    // Only accept a manual button with an unconditional help page followed by
    // a simple, switch-gated common-event wrapper. Do not enable story events,
    // complex requirements or arbitrary switches referenced inside a replay.
    (map.events || []).forEach(function(event) {
        if (!event || !event.pages || event.pages.length !== 2) return;
        var help = event.pages[0], replay = event.pages[1];
        var base = help.conditions || {}, c = replay.conditions || {}, list = replay.list || [];
        if (help.trigger !== 0 || replay.trigger !== 0 ||
                ['switch1Valid','switch2Valid','variableValid','selfSwitchValid','actorValid','itemValid'].some(function(key) { return base[key]; }) ||
                !(help.list || []).some(function(command) { return command.code === 401; }) ||
                !(help.list || []).every(function(command) { return [0,101,401,102,402,403,404].indexOf(command.code) >= 0; }) ||
                !c.switch1Valid || !c.switch1Id || c.switch2Valid || c.variableValid ||
                c.selfSwitchValid || c.actorValid || c.itemValid ||
                !list.some(function(command) { return command.code === 117; }) ||
                !list.every(function(command) { return command.code === 0 || command.code === 117; })) return;
        if (unlockSwitches.indexOf(c.switch1Id) < 0) unlockSwitches.push(c.switch1Id);
    });
    return {mapId:id, switchId:Number(masters[0]), unlockSwitches:unlockSwitches,
        entries:entries, exits:exits, map:map};
};

// Preserve prototypes, shared references, cycles and native collections. In
// particular, MV's JsonEx alone drops Map entries used by filter plugins.
exports.clone = function(value) {
    var seen = new Map();
    function copy(item) {
        if (!item || typeof item !== 'object') return item;
        if (seen.has(item)) return seen.get(item);
        var tag = Object.prototype.toString.call(item), result;
        if (tag === '[object Map]') result = new Map();
        else if (tag === '[object Set]') result = new Set();
        else if (tag === '[object Date]') result = new Date(item.getTime());
        else if (tag === '[object Array]') result = [];
        else if (tag === '[object Object]') result = Object.create(Object.getPrototypeOf(item));
        else throw new Error('Unsupported state object: ' + tag);
        seen.set(item, result);
        if (tag === '[object Map]') item.forEach(function(v,k) { result.set(copy(k),copy(v)); });
        else if (tag === '[object Set]') item.forEach(function(v) { result.add(copy(v)); });
        else Object.keys(item).forEach(function(key) { result[key] = copy(item[key]); });
        return result;
    }
    return copy(value);
};

exports.create = function(context, env, text, notify) {
    var session = null, loading = false, disposed = false, generation = 0, exitButton = null, menuOpen = false;
    var manager = env.SceneManager, MapScene = env.Scene_Map;
    function refreshExitButton() {
        if (exitButton) exitButton.style.display = session && !menuOpen ? 'block' : 'none';
    }
    function clearInput() { env.Input.clear(); env.TouchInput.clear(); }
    function ready() {
        return !session && !env.__renpyLensTemporaryGallery && manager._scene instanceof MapScene && !manager.isSceneChanging() &&
            KEYS.every(function(key) { return !!env[key]; }) &&
            !env.$gameMap.isEventRunning() && !env.$gameMessage.isBusy() &&
            !env.$gamePlayer.isTransferring() && !env.$gameTemp.isCommonEventReserved();
    }
    function restore() {
        if (!session) return;
        var old = session; session = null;
        delete env.__renpyLensTemporaryGallery;
        old.requests.forEach(function(request) { request.abort(); });
        KEYS.forEach(function(key) { env[key] = old.objects[key]; });
        env.$dataMap = old.dataMap;
        if (old.stack) manager._stack = old.stack;
        if (old.mog) old.mog.owner.global_mog_picturegallery = old.mog.value;
        env.Graphics.frameCount = old.frameCount;
        old.scope.close();
        env.$gameMap.requestRefresh();
        env.AudioManager.stopMe(); env.AudioManager.stopSe();
        env.AudioManager.replayBgm(old.bgm); env.AudioManager.replayBgs(old.bgs);
        if (exitButton) exitButton.style.display = 'none';
        clearInput();
    }
    function finish() {
        if (!session || session.exiting) return;
        var nativeGoto = session.goto;
        session.exiting = true;
        if (!(manager._scene instanceof session.scene)) restore();
        nativeGoto.call(manager, MapScene);
    }
    function RoomScene() { this.initialize.apply(this, arguments); }
    RoomScene.prototype = Object.create(MapScene.prototype);
    RoomScene.prototype.constructor = RoomScene;
    RoomScene.prototype.update = function() {
        try { MapScene.prototype.update.call(this); }
        catch (error) { notify(text.galleryFailed + ': ' + error.message); finish(); }
    };
    RoomScene.prototype.terminate = function() {
        var exiting = session && session.exiting;
        try {
            if (this._spriteset) MapScene.prototype.terminate.call(this);
            else if (env.Scene_Base) env.Scene_Base.prototype.terminate.call(this);
        }
        finally { if (exiting) restore(); }
    };
    function mogAdapter() {
        var mog = env.Moghunter;
        if (typeof env.Scene_Picture_Gallery !== 'function' || !mog ||
                !Array.isArray(mog.picgl_data) || !mog.picgl_data.length ||
                typeof env.$gameSystem.make_picture_list !== 'function' ||
                typeof env.$gameSystem.enable_picture !== 'function') return null;
        return {kind:'mog'};
    }
    function pictureScene() {
        var Base = env.Scene_Picture_Gallery;
        function PictureScene() { this.initialize.apply(this,arguments); }
        PictureScene.prototype = Object.create(Base.prototype);
        PictureScene.prototype.constructor = PictureScene;
        PictureScene.prototype.update = function() {
            try { Base.prototype.update.call(this); }
            catch (error) { notify(text.galleryFailed + ': ' + error.message); finish(); }
        };
        PictureScene.prototype.terminate = function() {
            var exiting = session && session.exiting;
            try { Base.prototype.terminate.call(this); }
            finally { if (exiting) restore(); }
        };
        return PictureScene;
    }
    function guard(scope, owner, key, replacement) {
        if (owner && typeof owner[key] === 'function') scope.replace(owner,key,replacement);
    }
    function enter(room) {
        if (!ready()) { notify(text.galleryBusy); return; }
        var objects = {};
        KEYS.forEach(function(key) { objects[key] = env[key]; });
        var clones = exports.clone(objects), scope = context.scope();
        session = {objects:objects, dataMap:env.$dataMap, frameCount:env.Graphics.frameCount,
            bgm:env.AudioManager.saveBgm(), bgs:env.AudioManager.saveBgs(),
            scope:scope, goto:manager.goto, exiting:false, requests:[],
            scene:room.kind === 'mog' ? pictureScene() : RoomScene,
            stack:manager._stack ? manager._stack.slice() : null};
        var nativeGoto = session.goto;
        env.__renpyLensTemporaryGallery = true;
        try {
            KEYS.forEach(function(key) { env[key] = clones[key]; });
            env.$gameScreen.clear(); env.$gameMessage.clear(); env.$gameTemp.clearCommonEvent();
            if (room.kind === 'mog') {
                session.mog = {owner:env.Moghunter,value:env.Moghunter.global_mog_picturegallery};
                env.Moghunter.global_mog_picturegallery = env.Moghunter.picgl_data.map(function() { return true; });
                env.$gameSystem.make_picture_list();
                env.Moghunter.picgl_data.forEach(function(value,index) { env.$gameSystem.enable_picture(index+1,true); });
            } else room.unlockSwitches.forEach(function(id) { env.$gameSwitches.setValue(id,true); });
            // Mode switches are also private. Never set generic ending flags.
            (env.$dataSystem.switches || []).forEach(function(name,id) {
                if (!room.spawn && room.kind !== 'mog' && ROOM.test(name) && /锁|鎖|mode|モード/i.test(name)) env.$gameSwitches.setValue(id,true);
            });
            if (room.prepare) room.prepare(env);
            guard(scope,manager,'goto',function(scene) {
                if (room.kind !== 'mog' && scene === MapScene && session && !session.exiting) return nativeGoto.call(this,RoomScene);
                finish();
            });
            ['push','pop','exit'].forEach(function(key) { guard(scope,manager,key,finish); });
            ['saveGame','saveGameWithoutRescue','loadGame','loadGameWithoutRescue','saveGlobalInfo'].forEach(function(key) {
                guard(scope,env.DataManager,key,function() {
                    return env.Utils && env.Utils.RPGMAKER_NAME === 'MZ' &&
                        (key === 'saveGame' || key === 'loadGame') ? Promise.resolve(false) : false;
                });
            });
            guard(scope,MapScene.prototype,'shouldAutosave',function() { return false; });
            if (env.Scene_Base) guard(scope,env.Scene_Base.prototype,'requestAutosave',function() {});
            ['save','saveObject','saveZip','remove','backup','restoreBackup','cleanBackup'].forEach(function(key) {
                guard(scope,env.StorageManager,key,function() {
                    return key === 'saveObject' || key === 'saveZip' ? Promise.resolve(false) : false;
                });
            });
            // Own map requests during the private session so an in-flight load
            // cannot overwrite $dataMap after the player exits or unloads tools.
            var loadDataFile = env.DataManager.loadDataFile;
            guard(scope,env.DataManager,'loadDataFile',function(name,src) {
                if (name !== '$dataMap') return loadDataFile.apply(this,arguments);
                var owner = session, request = new env.XMLHttpRequest();
                owner.requests.push(request); env.$dataMap = null;
                request.open('GET','data/'+src); request.overrideMimeType('application/json');
                request.timeout = 10000;
                request.onload = function() {
                    if (session !== owner) return;
                    try {
                        if (request.status >= 400) throw new Error(src);
                        env.$dataMap = JSON.parse(request.responseText);
                        env.DataManager.onLoad(env.$dataMap);
                    } catch (error) { notify(text.galleryFailed + ': ' + error.message); finish(); }
                };
                request.onerror = request.ontimeout = function() {
                    if (session === owner) { notify(text.galleryFailed); finish(); }
                };
                request.send();
            });
            var transfer = env.Game_Interpreter.prototype.command201;
            guard(scope,env.Game_Interpreter.prototype,'command201',function() {
                var target = this._params[0] === 0 ? this._params[1] : env.$gameVariables.value(this._params[1]);
                if (room.kind !== 'mog' && (room.exitEvent ?
                    room.exitEvent(this._mapId, this._eventId) :
                    this._mapId === room.mapId && room.exits.indexOf(target) >= 0)) { finish(); return true; }
                return transfer.apply(this,arguments);
            });
            var loaded = MapScene.prototype.onMapLoaded;
            guard(scope,RoomScene.prototype,'onMapLoaded',function() {
                loaded.call(this);
                if (env.$gameMap.mapId() !== room.mapId) return;
                if (room.spawn) {
                    try {
                        if (!session.started && room.start) room.start(env);
                    } catch (error) {
                        notify(text.galleryFailed + ': ' + error.message);
                        finish();
                    }
                    session.started = true;
                    return;
                }
                var best = null, distance = Infinity;
                for (var y=0;y<room.map.height;y++) for (var x=0;x<room.map.width;x++) {
                    if (env.$gameMap.eventsXy(x,y).length || ![2,4,6,8].some(function(d) { return env.$gameMap.isPassable(x,y,d); })) continue;
                    var delta = Math.abs(x-room.map.width/2)+Math.abs(y-room.map.height/2);
                    if (delta < distance) { best = [x,y]; distance = delta; }
                }
                if (!best) { notify(text.galleryFailed); finish(); return; }
                env.$gamePlayer.locate(best[0],best[1]); env.$gamePlayer.center(best[0],best[1]);
            });
            if (room.kind !== 'mog') {
                var spawn = room.spawn || [0,0,2];
                env.$gamePlayer.reserveTransfer(room.mapId,spawn[0],spawn[1],spawn[2],2);
            }
            nativeGoto.call(manager,session.scene); clearInput(); notify(text.galleryEntered);
            refreshExitButton();
        } catch (error) { restore(); nativeGoto.call(manager,MapScene); throw error; }
    }
    function loadMap(id) {
        return new Promise(function(resolve) {
            var request = new env.XMLHttpRequest();
            request.open('GET','data/Map'+('000'+id).slice(-3)+'.json');
            request.overrideMimeType('application/json'); request.timeout = 10000;
            request.onload = function() {
                try { resolve(request.status < 400 ? JSON.parse(request.responseText) : null); }
                catch (error) { resolve(null); }
            };
            request.onerror = request.ontimeout = function() { resolve(null); }; request.send();
        });
    }
    function toggle() {
        if (session) { finish(); return; }
        if (loading) return;
        if (!ready()) { notify(text.galleryBusy); return; }
        var candidates = (env.$dataMapInfos || []).filter(function(info) { return info && ROOM.test(info.name); });
        loading = true; var token = ++generation;
        notify(text.galleryLoading);
        Promise.all(candidates.map(function(info) { return loadMap(info.id).then(function(map) {
            return map && exports.analyze(map,info.id);
        }); })).then(function(rooms) {
            if (disposed || token !== generation) return;
            loading = false;
            rooms = rooms.filter(Boolean);
            var adapter = rooms.length === 1 ? rooms[0] : rooms.length === 0 ? mogAdapter() : null;
            if (!adapter) { notify(text.galleryUnsupported); return; }
            enter(adapter);
        }).catch(function(error) {
            loading = false; if (!disposed) notify(text.galleryFailed + ': ' + error.message);
        });
    }
    // Game-specific guides supply an adapter after checking the native map.
    // Only the temporary state is available to its prepare/start callbacks.
    function openRoom(mapId, resolveRoom) {
        if (!ready() || loading) return false;
        loading = true;
        var token = ++generation;
        loadMap(mapId).then(function(map) {
            if (disposed || token !== generation) return;
            loading = false;
            var room = map && resolveRoom(map);
            if (!room) { notify(text.galleryUnsupported); return; }
            room.mapId = mapId;
            room.map = map;
            enter(room);
        }).catch(function(error) {
            loading = false;
            if (!disposed) notify(text.galleryFailed + ': ' + error.message);
        });
        return true;
    }
    if (env.document && env.document.body) {
        exitButton = env.document.createElement('button');
        exitButton.textContent = text.galleryExit;
        exitButton.style.cssText = context.theme.styles.button + ';position:fixed;right:12px;top:52px;z-index:2147483647;display:none;max-width:calc(100vw - 24px)';
        env.document.body.appendChild(exitButton);
        context.listen(exitButton,'click',function(event) { event.preventDefault(); event.stopPropagation(); finish(); });
    }
    context.defer(function() {
        disposed = true; generation++;
        if (session) { restore(); manager.goto(MapScene); }
        if (exitButton && exitButton.parentNode) exitButton.parentNode.removeChild(exitButton);
    });
    return {toggle:toggle, openRoom:openRoom, finish:finish, active:function() { return !!session; },
        setMenuOpen:function(open) { menuOpen = !!open; refreshExitButton(); }};
};
