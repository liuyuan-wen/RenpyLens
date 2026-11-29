"""Build a Windows portable desktop with one shared Python runtime."""
from __future__ import annotations

import argparse
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
from desktop_launcher import source_environment
from scripts.portable_layout import assemble
from scripts.portable_resources import PUBLIC_GUEST_ASSETS


def project_version(root):
    # Read the source default, without loading a user profile or importing Qt.
    tree = ast.parse((root / "src/config.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "DEFAULT_CONFIG" for target in node.targets
        ):
            for key, value in zip(node.value.keys, node.value.values):
                if ast.literal_eval(key) == "version":
                    return ast.literal_eval(value)
    raise ValueError("DEFAULT_CONFIG.version was not found in src/config.py")


def preflight(root, python, noupx):
    if sys.platform != "win32":
        raise ValueError("This one-click builder currently supports Windows x64. See docs/desktop-refactor.md for other platforms.")
    env = source_environment(root)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    python = str(Path(python).expanduser().resolve())
    info = json.loads(subprocess.check_output([
        python, "-c", "import json,sys,struct; from pathlib import Path; print(json.dumps({'prefixes':"
        "list(dict.fromkeys([sys.prefix,sys.base_prefix])), 'bits':struct.calcsize('P')*8,"
        "'version':list(sys.version_info[:2]), 'conda':any((Path(prefix)/'conda-meta').is_dir() "
        "for prefix in (sys.prefix,sys.base_prefix))}))",
    ], env=env, text=True, encoding="utf-8"))
    if info["bits"] != 64 or info["version"] < [3, 11]:
        raise ValueError("Packaging requires 64-bit Python 3.11+.")
    if info["conda"]:
        raise ValueError("Packaging requires a CPython environment without Conda libraries. "
                         "Create .venv-build with CPython and install requirements-build.txt there.")
    dll_dirs = [str(path) for prefix in info["prefixes"]
                for path in (Path(prefix), Path(prefix)/"Library/bin", Path(prefix)/"DLLs") if path.is_dir()]
    env["PATH"] = os.pathsep.join([*dll_dirs, env["PATH"]])
    # Match the separate core and overlay processes. Qt's bundled MSVC DLLs
    # must not replace the newer OCR runtime libraries in the core probe.
    for imports in (
        "from desktop_launcher import check_runtime_dependencies; check_runtime_dependencies(); "
        "import PyInstaller,win32api; from PIL import Image,ImageOps; import av; "
        "from fontTools.ttLib import TTFont; from fontTools.varLib.instancer import instantiateVariableFont; "
        "from core.application import ApplicationCore; from protocol_generated import validate_request; "
        "from ocr.providers import load_local_runtime; load_local_runtime()",
        "from PyQt5 import QtWidgets; import jieba",
    ):
        probe = subprocess.run([python, "-c", imports], cwd=root / "src", env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
        if probe.returncode:
            raise ValueError(f"Build dependencies could not load using {python}:\n{probe.stderr.strip()}\n"
                             f'Install them with: "{python}" -m pip install -r "{root / "requirements-build.txt"}"')
    node = shutil.which("node", path=env["PATH"])
    if not node:
        raise ValueError("Node.js was not found. Install Node.js 22.12+.")
    node_version = subprocess.check_output([node, "--version"], env=env, text=True).strip()
    if tuple(map(int, node_version.lstrip("v").split(".")[:2])) < (22, 12):
        raise ValueError(f"Node.js 22.12+ is required; found {node_version}.")
    env["PATH"] = os.pathsep.join([str(Path(node).parent), env["PATH"]])
    for relative in ("@tauri-apps/cli/tauri.js", "typescript/bin/tsc", "vite/bin/vite.js"):
        if not (root / "desktop/node_modules" / relative).is_file():
            raise ValueError("Desktop build dependencies are missing. Run pnpm install --frozen-lockfile in the project directory.")
    for name in ("cargo", "rustc"):
        if not shutil.which(name, path=env["PATH"]):
            raise ValueError("Rust / Cargo was not found. Install the Rust toolchain and Tauri prerequisites, or configure .renpylens-dev.json.")
    # On Windows CreateProcess does not resolve the executable using env['PATH'].
    rustc = shutil.which("rustc", path=env["PATH"])
    rust = subprocess.check_output([rustc, "-vV"], env=env, text=True, encoding="utf-8")
    target = next(line.removeprefix("host: ") for line in rust.splitlines() if line.startswith("host: "))
    if not target.startswith("x86_64-pc-windows-"):
        raise ValueError(f"Windows x64 packaging requires an x86_64-pc-windows Rust toolchain; found {target}.")
    # --upx-dir is a build option; --noupx is a makespec-only option, so the
    # compression switch itself is read by runtime.spec from this environment.
    env.pop("UPX", None)
    env.pop("RENPYLENS_BUILD_UPX_DIR", None)
    if not noupx:
        upx = root / "upx.exe"
        if not upx.is_file():
            raise ValueError("upx.exe was not found in the project directory. Restore it, or use --noupx.")
        subprocess.check_output([str(upx), "-V"], env=env, stderr=subprocess.STDOUT)
        env["RENPYLENS_BUILD_UPX_DIR"] = str(root)
    target_dir = Path(env.get("CARGO_TARGET_DIR", root / "desktop/src-tauri/target"))
    if not target_dir.is_absolute():
        target_dir = root / target_dir
    env["CARGO_TARGET_DIR"] = str(target_dir.resolve())
    return python, node, target, env


def output_name(directory, version):
    base = f"RenpyLens_{version}_windows_x64"
    name, suffix = base, 0
    while (directory / name).exists() or (directory / f"{name}.zip").exists():
        suffix += 1
        name = f"{base}_{suffix}"
    return name


def run_step(title, command, *, cwd, env, log, require_upx=False):
    heading = f"\n[{title}] {subprocess.list2cmdline([str(arg) for arg in command])}\n"
    print(heading, end="", flush=True)
    log.write(heading)
    log.flush()
    upx_available, upx_failed, upx_noncompressible = False, False, False
    with subprocess.Popen(command, cwd=cwd, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace") as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            log.write(line)
            upx_available |= "UPX is available and will be used" in line
            upx_failed |= "Failed to run upx" in line or "Failed to upx strip" in line
            upx_noncompressible |= "NotCompressibleException" in line
        code = process.wait()
    log.flush()
    if code:
        raise subprocess.CalledProcessError(code, command)
    if require_upx and (not upx_available or (upx_failed and not upx_noncompressible)):
        raise ValueError("Runtime UPX compression failed. See the build log, or retry with --noupx.")


def create_archive(package, archive):
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as output:
        for path in sorted(package.rglob("*")):
            if path.is_file():
                output.write(path, path.relative_to(package.parent))


def build(root, output, version, python, node, target, env, *, dry_run=False):
    output = output.resolve()
    name = output_name(output, version)
    if dry_run:
        print(json.dumps({"version":version, "python":python, "target":target,
            "steps":["protocol check", "TypeScript check", "Vite build", "Tauri release build",
                     "shared PyInstaller runtime", "host DLL collection", "portable directory", "ZIP"],
            "directory":str(output/name), "archive":str(output/f"{name}.zip")}, indent=2))
        return output / name
    output.mkdir(parents=True, exist_ok=True)
    log_path = output / "build-desktop.log"
    desktop = root / "desktop"
    with log_path.open("w", encoding="utf-8") as log, \
         tempfile.TemporaryDirectory(prefix=".renpylens-build-", dir=output) as temporary, \
         tempfile.TemporaryDirectory(prefix=".renpylens-web-", dir=desktop) as web_temporary:
        stage = Path(temporary)
        web = Path(web_temporary) / "web"
        env = {**env, "PYINSTALLER_CONFIG_DIR":str(stage / "pyinstaller-cache")}
        # Preserve toolchain DLL priority for native compilation and collection.
        native_env = {**env, "PATH":source_environment(root)["PATH"]}
        modules = desktop / "node_modules"
        config = stage / "tauri.build.json"
        # Tauri parses a Windows drive path as a URL, skipping asset embedding.
        # Resolve from the main config directory, even for a --config override.
        # Keep web staging on the source drive so external output drives work too.
        frontend_dist = Path(os.path.relpath(web, desktop / "src-tauri")).as_posix()
        config.write_text(json.dumps({"version":version.removeprefix("v"), "build":{
            "beforeBuildCommand":"", "frontendDist":frontend_dist,
        }}), encoding="utf-8")
        upx_options = ["--upx-dir", env["RENPYLENS_BUILD_UPX_DIR"]] if env.get("RENPYLENS_BUILD_UPX_DIR") else []
        protocol_check = "generate_protocol.py" if (root/"protocol/desktop.json").is_file() else "generate_plugin_ui.py"
        commands = [
            ("1/6 Protocol", [python, str(root/"scripts"/protocol_check), "--check"], root),
            ("2/6 TypeScript", [node, str(modules/"typescript/bin/tsc"), "-b", "--pretty", "false"], desktop),
            ("3/6 Web", [node, str(modules/"vite/bin/vite.js"), "build", "--outDir", str(web)], desktop),
            ("4/6 Desktop", [node, str(modules/"@tauri-apps/cli/tauri.js"), "build", "--no-bundle", "--ci",
                              "--target", target, "--config", str(config), "--", "--locked"], desktop),
            ("5/6 Runtime", [python, "-m", "PyInstaller", "--noconfirm", "--clean",
                              "--distpath", str(stage/"runtime-dist"), "--workpath", str(stage/"runtime-build"),
                              *upx_options,
                              str(root/"scripts/runtime.spec")], root),
        ]
        host = Path(env["CARGO_TARGET_DIR"]) / target / "release/renpylens-desktop.exe"
        runtime = stage / "runtime-dist/RenpyLensRuntime"
        try:
            for title, command, cwd in commands:
                options = {"require_upx":bool(upx_options)} if title == "5/6 Runtime" else {}
                run_step(title, command, cwd=cwd,
                         env=native_env if title == "4/6 Desktop" else env, log=log, **options)
            required = [host, web/"index.html", runtime/"RenpyLensRuntime.exe",
                        *(runtime/"_internal/assets"/name for name in PUBLIC_GUEST_ASSETS),
                        runtime/"_internal/assets/renpylens_semantics/__init__.py",
                        runtime/"_internal/assets/locales/zh_CN.json",
                        runtime/"_internal/assets/licenses/GARbro-HG3.txt",
                        runtime/"_internal/PyQt5/Qt5/plugins/platforms/qwindows.dll"]
            for path in required:
                if not path.is_file():
                    raise FileNotFoundError(f"Build output is incomplete: {path}")
            report = stage / "host-libraries.json"
            run_step("6/6 Host libraries", [python, str(root/"scripts/collect_host_dependencies.py"),
                     str(host), str(report)], cwd=root, env=native_env, log=log)
            libraries = json.loads(report.read_text(encoding="utf-8"))
            package = stage / name
            assemble("windows-x64", host, runtime, package, version, host_libraries=libraries, project_root=root)
            archive = stage / f"{name}.zip"
            create_archive(package, archive)
            # Publish only complete outputs; previous builds keep their names.
            package.rename(output / name)
            archive.rename(output / archive.name)
        except Exception as error:
            log.write(f"\n[ERROR] {error}\n")
            raise
    print(f"\n[OK] Portable directory: {output/name}\n[OK] ZIP: {output/name}.zip\nLog: {log_path}")
    return output / name


def main(arguments=None, *, root=ROOT):
    parser = argparse.ArgumentParser(description="Build the RenpyLens Windows portable desktop and ZIP")
    parser.add_argument("--python", default=sys.executable, help="Python interpreter containing requirements-build.txt")
    parser.add_argument("--noupx", action="store_true", help="Disable runtime UPX compression")
    parser.add_argument("--output-dir", type=Path, default=root/"dist", help="Parent directory for portable outputs (default: dist)")
    parser.add_argument("--dry-run", action="store_true", help="Check prerequisites and show outputs without building")
    args = parser.parse_args(arguments)
    try:
        version = project_version(root)
        python, node, target, env = preflight(root, args.python, args.noupx)
        build(root, args.output_dir, version, python, node, target, env, dry_run=args.dry_run)
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"[ERROR] {error}\nBuild log (if compilation started): {args.output_dir.resolve()/'build-desktop.log'}", file=sys.stderr)
        return error.returncode if isinstance(error, subprocess.CalledProcessError) else 1


if __name__ == "__main__":
    raise SystemExit(main())
