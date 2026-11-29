"""Unreal packaged-player identity and its validated ICU layout boundary."""
import mmap
from pathlib import Path, PurePosixPath
import re
import struct


def _fields(path):
    import pefile
    pe = pefile.PE(str(path), fast_load=True)
    try:
        pe.parse_data_directories(directories=[2])
        fields = {}
        for group in getattr(pe, "FileInfo", []) or []:
            for info in group:
                for table in getattr(info, "StringTable", []):
                    fields.update({k.decode("ascii"): v.decode("utf-8", errors="replace")
                                   for k, v in table.entries.items()})
        return fields
    finally:
        pe.close()


def _bootstrap_target(bootstrap):
    """Follow the executable path declared by the Windows packaged-game launcher."""
    import pefile

    try:
        pe = pefile.PE(str(bootstrap), fast_load=True)
        try:
            pe.parse_data_directories(directories=[2])
            entries = getattr(pe, 'DIRECTORY_ENTRY_RESOURCE', None)
            labels = {pe.get_data(item.data.struct.OffsetToData, item.data.struct.Size).decode('utf-16-le').rstrip('\0')
                      for group in (entries.entries if entries else []) if group.id == 10
                      for resource in group.directory.entries if resource.id == 201
                      for item in resource.directory.entries if 2 <= item.data.struct.Size <= 1024}
        finally:
            pe.close()
    except (OSError, ValueError, pefile.PEFormatError):
        return None
    if len(labels) != 1:
        return None
    relative = PurePosixPath(labels.pop().replace('\\', '/'))
    if (len(relative.parts) != 4 or relative.is_absolute() or
            any(part in ('..', '.') or ':' in part or '\0' in part for part in relative.parts) or
            tuple(part.casefold() for part in relative.parts[1:3]) != ('binaries', 'win64') or
            relative.suffix.casefold() != '.exe'):
        return None
    target = (bootstrap.parent / Path(*relative.parts)).resolve()
    return target if target.is_file() and target.is_relative_to(bootstrap.parent.resolve()) else None


def _packaged_release(path, release):
    # The author may replace executable version resources with a game version.
    # The compiled runtime still names the exact engine branch and changelist.
    branch, delimiter, changelist = release.rpartition('-CL-')
    if not delimiter or not branch.startswith('++UE4+Release-') or not changelist.isdecimal():
        return False
    with path.open('rb') as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as image:
        return all(image.find(label.encode('utf-16-le')) >= 0 for label in (branch + '\0', changelist + '\0'))


def detect_unreal(executable):
    """Resolve a packaged bootstrap to its real player, rejecting ambiguity."""
    import pefile
    path = Path(executable)
    if path.suffix.casefold() != ".exe":
        return None
    try:
        if path.parent.name.casefold() == 'win64' and path.parent.parent.name.casefold() == 'binaries':
            if not (path.parents[2] / 'Content/Paks').is_dir():
                return None
        elif not any((directory.parents[1] / 'Content/Paks').is_dir()
                     for directory in path.parent.glob('*/Binaries/Win64')):
            return None
        shipping_pattern = "*/Binaries/Win64/*-Win64-Shipping.exe"
        fields = _fields(path)
        release = fields.get("ProductVersion", "")
        if fields.get("ProductName") == "BootstrapPackagedGame":
            if not release.startswith("++UE4+Release-"):
                return None
            declared = _bootstrap_target(path)
            if declared:
                target_release = _fields(declared).get('ProductVersion')
                if target_release != release and not _packaged_release(declared, release):
                    return None
                path = declared
            else:
                candidates = [p for p in path.parent.glob(shipping_pattern) if _fields(p).get("ProductVersion") == release]
                if len(candidates) != 1:
                    return None
                path = candidates[0]
            fields = _fields(path)
        elif not release.startswith('++UE4+Release-') and path.parent.name.casefold() == 'win64':
            project = path.parents[2]
            bootstrap = project.parent / (project.name + '.exe')
            bootstrap_fields = _fields(bootstrap)
            release = bootstrap_fields.get('ProductVersion', '')
            if (bootstrap_fields.get('ProductName') != 'BootstrapPackagedGame' or
                    _bootstrap_target(bootstrap) != path.resolve() or not _packaged_release(path, release)):
                return None
        elif not release.startswith('++UE4+Release-'):
            return None
        project = path.parent.parent.parent
        if path.parent.name.casefold() != "win64" or not (project / "Content/Paks").is_dir():
            return None
        return path.resolve(), project.resolve(), release.removeprefix("++UE4+Release-"), fields.get("ProductName", path.stem)
    except (OSError, ValueError, pefile.PEFormatError):
        return None


def text_layout_contract(executable):
    """Locate ICU's UTF-16 bidi paragraph routine using its Unicode invariants.

    The AMD64 unwind table supplies actual function boundaries. The supported
    UBiDi layout has text at +8 and UTF-16 length at +16; both member loads and
    surrogate/bidi-control handling must occur in the same routine. This is
    text-layout observation, not a scan of unrelated strings or script assets.
    """
    import pefile
    pe = pefile.PE(str(executable), fast_load=True)
    try:
        if pe.FILE_HEADER.Machine != 0x8664:
            raise ValueError("Unreal text layout currently requires an AMD64 player")
        if dialogue := _author_dialogue_contract(pe):
            return {**dialogue['layout'], 'dialogue': dialogue['bindings'],
                    'dialogue_vtables': dialogue['dialogue_vtables']}
        directory = pe.OPTIONAL_HEADER.DATA_DIRECTORY[3]
        unwind = pe.get_data(directory.VirtualAddress, directory.Size)
        if len(unwind) % 12:
            raise ValueError("Invalid AMD64 runtime-function table")
        code = next((section for section in pe.sections
                     if section.Characteristics & 0x20000000), None)
        if code is None:
            raise ValueError("The player has no executable code")
        data = code.get_data()
        # A high-surrogate test following the UTF-16 high-bit mask; the
        # remaining low-surrogate and bidi-control constants verify context.
        matches = re.finditer(rb"\x25\x00\xfc\xff\xff[\s\S]{0,32}\x3d\x00\xd8\x00\x00", data)
        functions = set()
        for match in matches:
            address = code.VirtualAddress + match.start()
            low, high = 0, len(unwind) // 12
            while low < high:
                middle = (low + high) // 2
                begin = struct.unpack_from("<I", unwind, middle * 12)[0]
                if begin <= address:
                    low = middle + 1
                else:
                    high = middle
            if low:
                begin, end, _ = struct.unpack_from("<III", unwind, (low - 1) * 12)
                if begin <= address < end:
                    functions.add((begin, end))
        contracts = []
        for start, end in functions:
            body = pe.get_data(start, end - start)
            if not (b"\x48\x8b\x41\x08" in body[:128] and b"\x8b\x41\x10" in body[:128]):
                continue
            if not all(any(value in body for value in alternatives) for alternatives in (
                    (b"\x00\xdc\x00\x00",), (b"\x0c\x20\x00\x00",),
                    (b"\x2a\x20\x00\x00", b"\xd6\xdf\xff\xff"),
                    (b"\x66\x20\x00\x00", b"\x9a\xdf\xff\xff"))):
                continue
            contracts.append({"rva": start, "entry_bytes": body[:16].hex(),
                              "text_offset": 8, "length_offset": 16})
        if len(contracts) != 1:
            raise ValueError("A unique supported Unreal ICU text-layout contract was not found")
        return contracts[0]
    finally:
        pe.close()


def _author_dialogue_contract(pe):
    # The author's packaged 4.22 release includes the corresponding PDB. The
    # CodeView identifier and entry bytes bind the recorded widget ABI to it.
    pe.parse_data_directories(directories=[6])
    expected = bytes.fromhex('525344535bbcf5b35815d24fa4be39f0cae288e301000000')
    records = getattr(pe, 'DIRECTORY_ENTRY_DEBUG', [])
    if not any(rec.struct.Type == 2 and rec.struct.SizeOfData >= 24 and
               pe.get_data(rec.struct.AddressOfRawData, 24) == expected for rec in records):
        return None
    entries = {
        'layout': (0x4105010, '44884c24204489442418488954241048'),
        'display': (0xaa8c90, '40534883ec200fb681d8020000488bd9'),
        'tick': (0xabba70, '48895c2410574883ec60440f29442430'),
        'panel': (0xad4c00, '488bc45557488d68a14881eca8000000'),
        'hide': (0xab36e0, '0fb681d80200003c0174092c023c0277'),
        'force_hide': (0xaac980, '40534883ec200f57c9488bd9e8aff101'),
        'to_string': (0xceecd0, '40534883ec20488bd9e882b0feff488b'),
        # The const FString overload copies the caller's UTF-16 storage. The
        # adjacent rvalue overload would transfer it to the Unreal allocator.
        'from_string': (0xcac2c0, '48895c241848896c2420564883ec6048'),
        'copy_text': (0xeff9c0, '488b02488901488b4208488941084885'),
        'destroy_text': (0x343eb0, '40534883ec20488b59084885db743848'),
        'set_text': (0x27db850, '48895c2408574883ec50488bf9488bda'),
        'request_render': (0x27cf3a0, '488b81500100004885c07407c680c603'),
        'engine_tick': (0x33ae50, '48895c2410488974241848897c242055'),
        'wizard_open': (0xac9900, '48895c2418564883ec70488bda488bf1'),
        'wizard_input': (0xab15a0, '48896c2418574883ec600fb6ea488bf9'),
        'wizard_tick': (0xad6030, '40534881ec8000000080b90803000000'),
        'wizard_fix': (0xb94bb0, '48895c2408574883ec20488b1557413a'),
        'wizard_destruct': (0xaba4c0, '40534883ec20488bd9488b8910030000'),
        'plain_set': (0x27db930, '48895c241048896c2418488974242057'),
        'prepass': (0x2786030, '40534883ec30488d542420e8b0330000'),
        'desired': (0x278a840, '48895c2408574883ec30488bda488d54'),
        'cached': (0x2789380, '48895c2408574883ec30488d542420e8'),
    }
    if not all(pe.get_data(address, 16).hex() == signature for address, signature in entries.values()):
        return None
    contracts = {name: {'rva': address, 'entry_bytes': signature} for name, (address, signature) in entries.items()}
    vtables = {}
    for name, vtable, method, entries in (
        ('speech', 0x4a799d0, 0x44aad0, 111),
        ('sequence', 0x4a7a050, 0x3d3490, 108),
    ):
        pointer = struct.pack('<Q', pe.OPTIONAL_HEADER.ImageBase + method)
        if pointer in pe.get_data(vtable, entries * 8):
            vtables[name] = vtable
    return {'layout': {**contracts.pop('layout'), 'text_argument': True}, 'bindings': contracts,
            'dialogue_vtables': vtables}
