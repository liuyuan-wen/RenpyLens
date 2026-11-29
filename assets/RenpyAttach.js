"use strict";

// Queue Python's own native entry point, never a Frida callback: a pending
// call may outlive this short-lived instrumentation session. The bootstrap
// frees its native buffer after Python has parsed it, even after a timeout.
rpc.exports = {
    schedule(source) {
        const python = Process.enumerateModules().find(module =>
            module.findExportByName("Py_AddPendingCall") &&
            module.findExportByName("PyRun_SimpleString"));
        if (!python) throw new Error("No supported Python runtime in the selected game process");
        let allocate, release, cleanup;
        if (Process.platform === "windows") {
            const kernel = Process.getModuleByName("kernel32.dll");
            const abi = Process.arch === "ia32" ? "stdcall" : "default";
            const heap = new NativeFunction(kernel.getExportByName("GetProcessHeap"), "pointer", [], abi)();
            const heapAlloc = new NativeFunction(kernel.getExportByName("HeapAlloc"), "pointer", ["pointer", "uint", "size_t"], abi);
            const heapFree = new NativeFunction(kernel.getExportByName("HeapFree"), "int", ["pointer", "uint", "pointer"], abi);
            allocate = size => heapAlloc(heap, 0, size);
            release = address => heapFree(heap, 0, address);
            cleanup = "import ctypes\n" +
                "_free = ctypes.windll.kernel32.HeapFree\n" +
                "_free.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]\n" +
                "_free(ctypes.c_void_p(" + heap.toString() + "), 0, ctypes.c_void_p(BUFFER_ADDRESS))\n";
        } else {
            const malloc = new NativeFunction(Module.getGlobalExportByName("malloc"), "pointer", ["size_t"]);
            const free = new NativeFunction(Module.getGlobalExportByName("free"), "void", ["pointer"]);
            allocate = size => malloc(size);
            release = free;
            cleanup = "import ctypes\n_free = ctypes.CDLL(None).free\n" +
                "_free.argtypes = [ctypes.c_void_p]\n_free(ctypes.c_void_p(BUFFER_ADDRESS))\n";
        }
        // All strings are ASCII Python literals, valid on both Python 2 and 3.
        const literal = value => "u" + JSON.stringify(value).replace(/[\u007f-\uffff]/g,
            char => "\\u" + char.charCodeAt(0).toString(16).padStart(4, "0"));
        const makeCode = address => "try:\n    exec(" + literal(source) + ", {})\n" +
            "except BaseException:\n    pass\nfinally:\n    try:\n        exec(" +
            literal(cleanup.replace("BUFFER_ADDRESS", address)) + ", {})\n    except BaseException:\n        pass\n";
        const buffer = allocate(makeCode("0x" + "f".repeat(Process.pointerSize * 2)).length + 1);
        if (buffer.isNull()) throw new Error("Cannot allocate the Python bootstrap buffer");
        buffer.writeUtf8String(makeCode(buffer.toString()));
        const abi = Process.platform === "windows" && Process.arch === "ia32" ? "mscdecl" : "default";
        const pending = new NativeFunction(python.getExportByName("Py_AddPendingCall"), "int", ["pointer", "pointer"], abi);
        if (pending(python.getExportByName("PyRun_SimpleString"), buffer) !== 0) {
            release(buffer);
            throw new Error("The game's Python pending-call queue is full");
        }
    },
};
