"""Public text API contracts for identified x86 NScripter/ONScripter/YU-RIS players."""
from pathlib import Path
import re


def _version(value):
    return re.sub(r"\s*,\s*", ".", value.strip())


def _resources(root, engine):
    if engine in {"nscripter", "onscripter"}:
        return any(p.is_file() and p.stat().st_size for p in (root / "nscript.dat", root / "0.txt")) and any(
            p.is_file() and p.stat().st_size for p in root.glob("*.nsa"))
    # YPF is used both beside the player and one resource-directory level down.
    for pattern in ("*.ypf", "*/*.ypf"):
        for path in root.glob(pattern):
            if path.is_file():
                with path.open('rb') as stream:
                    if stream.read(4) == b'YPF\0':
                        return True
    return False


def _yuris_author_project(root):
    return all(path.is_file() and path.stat().st_size for path in (
        root/'yscfg.dat', root/'data/script/system_start.yst', root/'system/YSCom/YSCom.exe',
    ))


def detect_visual_novel(executable):
    """Require PE identity, public imports and neighboring engine resources.

    Version gates describe the statically checked runtime contracts, not titles,
    executable filenames or code addresses. Helpers with their own PE identity
    cannot become players merely by sharing a resource directory.
    """
    import pefile
    path = Path(executable)
    if path.suffix.casefold() != ".exe":
        return None
    try:
        nscripter_resources = _resources(path.parent, "nscripter")
        yuris_resources = _resources(path.parent, "yuris")
        author_project = not yuris_resources and _yuris_author_project(path.parent)
        if not (nscripter_resources or yuris_resources or author_project):
            return None
        pe = pefile.PE(str(path), fast_load=True)
        try:
            if pe.FILE_HEADER.Machine != 0x14c:
                return None
            pe.parse_data_directories(directories=[2])
            fields = {}
            for group in getattr(pe, "FileInfo", []) or []:
                for info in group:
                    for table in getattr(info, "StringTable", []):
                        fields.update({k.decode("ascii"): v.decode("utf-8", errors="replace")
                                       for k, v in table.entries.items()})
            image = pe.__data__
            identity = " ".join(fields.get(k, "") for k in ("ProductName", "FileDescription"))
            if re.search(r"\b(?:installer|setup|configuration)\b|installshield", identity, re.I):
                return None
            if "YU-RIS Script Engine" in identity:
                engine, version = "yuris", _version(fields.get("ProductVersion", ""))
                if version not in {"0.495.0.0", "0.481.0.1", "0.263.0.0"} or image.find(b"YU-RIS") < 0:
                    return None
                if not (yuris_resources or (version == "0.495.0.0" and author_project)):
                    return None
            elif not nscripter_resources:
                return None
            elif image.find(b"ONScripter version %s") >= 0 and image.find(b"20050818(2.54)\0") >= 0:
                engine, version = "onscripter", "20050818(2.54)"
            elif image.find(b"NScripter Version 2.48\0") >= 0:
                engine, version = "nscripter", "2.48"
            else:
                return None
            pe.parse_data_directories(directories=[1])
            imports = {library.dll.decode("ascii").casefold(): {
                entry.name.decode("ascii") for entry in library.imports if entry.name}
                for library in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])}
            if engine == "onscripter":
                required = {"TTF_RenderGlyph_Blended", "TTF_GlyphMetrics", "TTF_OpenFont"}
                if not required <= imports.get("sdl_ttf.dll", set()) or not {
                        "SDL_PollEvent", "SDL_WaitEvent"} <= imports.get("sdl.dll", set()):
                    return None
            elif "TextOutA" not in imports.get("gdi32.dll", set()):
                return None
            return engine, version
        finally:
            pe.close()
    except (OSError, ValueError, UnicodeError, pefile.PEFormatError):
        return None


def visual_novel_contract(executable):
    found = detect_visual_novel(executable)
    if found is None:
        raise ValueError("The player does not satisfy a supported visual-novel text contract")
    engine, version = found
    contract = dict(engine=engine, version=version, machine="ia32", module=Path(executable).name,
                api="TTF_RenderGlyph_Blended" if engine == "onscripter" else "TextOutA",
                encoding="utf-8" if engine == "onscripter" else "cp932")
    if engine == 'onscripter':
        contract['capture_contract'] = 'sdl1_ttf_glyph_v1'
    elif engine == 'yuris':
        from native_engines.yuris import yuris_glyph_compositor

        if compositor := yuris_glyph_compositor(executable, version):
            contract['glyph_compositor'] = compositor
    elif engine == 'nscripter':
        from native_engines.nscripter import nscripter_message_window

        if window := nscripter_message_window(executable):
            contract['message_window'] = window
    return contract
