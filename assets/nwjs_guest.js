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
