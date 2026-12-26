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
from desktop_launcher import source_environment, source_target_directory
from scripts.portable_layout import assemble
from scripts.portable_resources import PUBLIC_GUEST_ASSETS
from scripts.update_packages import online_archives, assert_plain_updater
from scripts.update_signing import load_signing_key
from update_manifest import read_json, version as stable_version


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
    env.pop("RENPYLENS_BUILD_UPX_CACHE", None)
    if not noupx:
        upx = root / "upx.exe"
        if not upx.is_file():
            raise ValueError("upx.exe was not found in the project directory. Restore it, or use --noupx.")
        subprocess.check_output([str(upx), "-V"], env=env, stderr=subprocess.STDOUT)
        env["RENPYLENS_BUILD_UPX_DIR"] = str(root)
        env["RENPYLENS_BUILD_UPX_CACHE"] = str(source_target_directory(root, env).with_name("upx-cache"))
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


def build(root, output, version, python, node, target, env, *, dry_run=False,
          online_release=False, minimum_installed_version=None, mirror_base_urls=(), notes_file=None,
          signing_passphrase_env=None):
    output = output.resolve()
    name = output_name(output, version)
    if online_release:
        stable_version(version)
        # Signed manifests and updater_protocol establish compatibility. A version
        # floor is only needed when a release deliberately excludes an older base.
        minimum_installed_version = minimum_installed_version or 'v0.0.0'
        stable_version(minimum_installed_version)
        reserved = (f'RenpyLens_{version}_windows_x64_app_patch.zip', 'latest.json', 'latest.json.sig')
        if not dry_run and (name != f'RenpyLens_{version}_windows_x64' or any((output/asset).exists() for asset in reserved)):
            raise ValueError('Choose an empty online release output directory; stable assets cannot be overwritten')
    if dry_run:
        print(json.dumps({"version":version, "python":python, "target":target,
            "steps":["protocol check", "TypeScript check", "Vite build", "Tauri release build",
                     "RenpyLensRuntime.exe + RenpyLensCLI.exe", "shared runtime dependencies", "public SDK", "host DLL collection", "Rust updater", "portable directory", "ZIP"],
            "directory":str(output/name), "archive":str(output/f"{name}.zip"),
            "signed_updates":online_release,
            "minimum_installed_version":minimum_installed_version}, indent=2))
        return output / name
    signing = None
    if online_release:
        trust = read_json((root/'assets/update-trust.json').read_bytes())
        phrase = env.get(signing_passphrase_env) if signing_passphrase_env else None
        signing = load_signing_key(trust, environ=env, passphrase=phrase)
    env = dict(env)
    for secret in ('RENPYLENS_UPDATE_SIGNING_KEY_FILE', 'RENPYLENS_UPDATE_SIGNING_KEY_B64', signing_passphrase_env):
        if secret:
            env.pop(secret, None)
    notes = read_json(Path(notes_file).read_bytes()) if notes_file else {'default': ''}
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
            ("1/7 Protocol", [python, str(root/"scripts"/protocol_check), "--check"], root),
            ("2/7 TypeScript", [node, str(modules/"typescript/bin/tsc"), "-b", "--pretty", "false"], desktop),
            ("3/7 Web", [node, str(modules/"vite/bin/vite.js"), "build", "--outDir", str(web)], desktop),
            ("4/7 Desktop", [node, str(modules/"@tauri-apps/cli/tauri.js"), "build", "--no-bundle", "--ci",
                              "--target", target, "--config", str(config), "--", "--locked"], desktop),
            ("5/7 Runtime", [python, "-m", "PyInstaller", "--noconfirm", "--clean",
                              "--distpath", str(stage/"runtime-dist"), "--workpath", str(stage/"runtime-build"),
                              *upx_options,
                              str(root/"scripts/runtime.spec")], root),
        ]
        host = Path(env["CARGO_TARGET_DIR"]) / target / "release/renpylens-desktop.exe"
        runtime = stage / "runtime-dist/RenpyLensRuntime"
        try:
            for title, command, cwd in commands:
                options = {"require_upx":bool(upx_options)} if title == "5/7 Runtime" else {}
                run_step(title, command, cwd=cwd,
                          env=native_env if title == "4/7 Desktop" else env, log=log, **options)
            required = [host, web/"index.html", runtime/"RenpyLensRuntime.exe", runtime/"RenpyLensCLI.exe",
                        runtime/"_internal/assets/plugin_development/python-sdk/__main__.py",
                        runtime/"_internal/assets/plugin_development/python-sdk/authoring_manifest.json",
                        runtime/"_internal/assets/plugin_development/skills/renpylens-plugin-development/SKILL.md",
                        runtime/"_internal/assets/plugin_development/protocol/agent-tools.json",
                        runtime/"_internal/assets/plugin_development/python-sdk/agent-tools.json",
                        runtime/"_internal/assets/plugin_development/python-sdk/agent_client.py",
                        runtime/"_internal/assets/plugin_development/python-sdk/agent_cli.py",
                        runtime/"_internal/assets/plugin_development/skills/renpylens/SKILL.md",
                        *(runtime/"_internal/assets"/name for name in PUBLIC_GUEST_ASSETS),
                        runtime/"_internal/assets/renpylens_semantics/__init__.py",
                        runtime/"_internal/assets/locales/zh_CN.json",
                        runtime/"_internal/assets/licenses/GARbro-HG3.txt",
                        runtime/"_internal/PyQt5/Qt5/plugins/platforms/qwindows.dll"]
            for path in required:
                if not path.is_file():
                    raise FileNotFoundError(f"Build output is incomplete: {path}")
            report = stage / "host-libraries.json"
            run_step("6/7 Host libraries", [python, str(root/"scripts/collect_host_dependencies.py"),
                     str(host), str(report)], cwd=root, env=native_env, log=log)
            libraries = json.loads(report.read_text(encoding="utf-8"))
            cargo = shutil.which('cargo', path=native_env['PATH'])
            run_step('7/7 Updater', [cargo or 'cargo', 'build', '--release', '--locked', '--manifest-path',
                     str(root/'desktop/updater/Cargo.toml'), '--target', target], cwd=root, env=native_env, log=log)
            updater = Path(env['CARGO_TARGET_DIR']) / target / 'release/renpylens-updater.exe'
            if not updater.is_file():
                raise FileNotFoundError(f'Build output is incomplete: {updater}')
            # Cargo hard-links release executables to its dependency outputs.
            # Give portable validation independent files without changing Cargo's cache.
            native_inputs = stage / 'native-inputs'
            native_inputs.mkdir()
            host = Path(shutil.copy2(host, native_inputs / host.name))
            updater = Path(shutil.copy2(updater, native_inputs / updater.name))
            assert_plain_updater(updater)
            package = stage / name
            assemble("windows-x64", host, runtime, package, version, host_libraries=libraries,
                     project_root=root, updater=updater)
            if online_release:
                outputs = online_archives(package, minimum_version=minimum_installed_version,
                    mirrors=mirror_base_urls, notes=notes, key_id=signing[0], key=signing[1], trust=trust)
            else:
                archive = stage / f"{name}.zip"
                create_archive(package, archive)
                outputs = [archive]
            # Publish only complete outputs; previous builds keep their names.
            package.rename(output / name)
            for artifact in outputs:
                artifact.rename(output / artifact.name)
        except Exception as error:
            log.write(f"\n[ERROR] {error}\n")
            raise
    print(f"\n[OK] Portable directory: {output/name}\n[OK] ZIP: {output/name}.zip\nLog: {log_path}")
    return output / name


def main(arguments=None, *, root=ROOT):
    # Build tools emit Unicode even when Windows redirects our output to a pipe.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(description="Build the RenpyLens Windows portable desktop and ZIP")
    parser.add_argument("--python", default=sys.executable, help="Python interpreter containing requirements-build.txt")
    parser.add_argument("--noupx", action="store_true", help="Disable runtime UPX compression")
    parser.add_argument("--output-dir", type=Path, default=root/"dist", help="Parent directory for portable outputs (default: dist)")
    parser.add_argument("--dry-run", action="store_true", help="Show the build plan without probing builders or writing outputs")
    updates = parser.add_mutually_exclusive_group()
    updates.add_argument('--online-release', dest='online_release', action='store_true',
                         help='Generate signed full and application patch assets (default)')
    updates.add_argument('--offline', dest='online_release', action='store_false',
                         help='Build an unsigned local package without online update assets')
    parser.set_defaults(online_release=True)
    parser.add_argument('--minimum-installed-version', help='Oldest verified compatible stable version')
    parser.add_argument('--mirror-base-url', action='append', default=[], help='Additional HTTPS directory for identical assets')
    parser.add_argument('--notes-file', type=Path, help='JSON object with locale keys and plain release summaries')
    parser.add_argument('--signing-passphrase-env', help='Environment variable containing the private key passphrase')
    args = parser.parse_args(arguments)
    try:
        version = project_version(root)
        if args.dry_run:
            python, node, target, env = str(Path(args.python).resolve()), 'node', 'windows-x64 (toolchain resolved at build time)', {}
        else:
            python, node, target, env = preflight(root, args.python, args.noupx)
        build(root, args.output_dir, version, python, node, target, env, dry_run=args.dry_run,
              online_release=args.online_release, minimum_installed_version=args.minimum_installed_version,
              mirror_base_urls=args.mirror_base_url, notes_file=args.notes_file,
              signing_passphrase_env=args.signing_passphrase_env)
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"[ERROR] {error}\nBuild log (if compilation started): {args.output_dir.resolve()/'build-desktop.log'}", file=sys.stderr)
        return error.returncode if isinstance(error, subprocess.CalledProcessError) else 1


if __name__ == "__main__":
    raise SystemExit(main())
