"""Reuse successful UPX output across isolated PyInstaller builds."""
from contextlib import contextmanager
import hashlib
import json
import logging
import os
from pathlib import Path
import tempfile


logger = logging.getLogger("PyInstaller.upx_cache")
DIGEST_SIZE = hashlib.sha256().digest_size


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def replace_file(destination, *parts):
    # A build must only see complete records, including when another build
    # publishes the same key or when a write fails partway through.
    temporary = tempfile.NamedTemporaryFile(dir=destination.parent, delete=False)
    temporary_path = Path(temporary.name)
    try:
        with temporary:
            for part in parts:
                temporary.write(part)
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)


class UPXCache:
    def __init__(self, directory, executable, subprocess_module):
        self.directory = directory / "v1"
        self.executable = executable
        self.tool_digest = file_digest(executable)
        self.subprocess = subprocess_module
        self.hits = 0
        self.runs = 0

    def __getattr__(self, name):
        return getattr(self.subprocess, name)

    def run(self, command, **kwargs):
        # PyInstaller performs its normal exclusions first. Intercept only its
        # single-file UPX compression call, after it has copied the input.
        if not (len(command) >= 3 and Path(command[0]) in
                (self.executable, self.executable.with_suffix("")) and
                "--compress-icons=0" in command[1:-1]):
            return self.subprocess.run(command, **kwargs)

        binary = Path(command[-1])
        record = None
        try:
            original_size = binary.stat().st_size
            options = json.dumps([binary.suffix.lower(), command[1:-1], os.environ.get("UPX")]).encode()
            key = hashlib.sha256(self.tool_digest + file_digest(binary) + options).hexdigest()
            record = self.directory / key
            if self._restore(record, binary, original_size):
                self.hits += 1
                return self.subprocess.CompletedProcess(command, 0, stdout="")
        except OSError as error:
            logger.warning("UPX cache read failed for %s: %s", binary.name, error)

        self.runs += 1
        result = self.subprocess.run(command, **kwargs)
        if record is not None and result.returncode == 0:
            try:
                output = binary.read_bytes()
                if 0 < len(output) < original_size:
                    self.directory.mkdir(parents=True, exist_ok=True)
                    replace_file(record, hashlib.sha256(output).digest(), output)
            except OSError as error:
                logger.warning("UPX cache write failed for %s: %s", binary.name, error)
        return result

    def _restore(self, record, binary, original_size):
        try:
            with record.open("rb") as stream:
                digest = stream.read(DIGEST_SIZE)
                output = stream.read(original_size)
        except FileNotFoundError:
            return False
        if not (0 < len(output) < original_size and hashlib.sha256(output).digest() == digest):
            logger.warning("Rebuilding invalid UPX cache entry for %s", binary.name)
            return False
        replace_file(binary, output)
        return True


@contextmanager
def reuse_upx_output(enabled):
    directory = os.environ.get("RENPYLENS_BUILD_UPX_CACHE")
    if not enabled or not directory:
        yield
        return

    from PyInstaller.building import utils

    # Scope the proxy to PyInstaller's binary processing module. Other subprocess
    # calls and other builds continue to use the standard subprocess module.
    original = utils.subprocess
    try:
        executable = Path(os.environ["RENPYLENS_BUILD_UPX_DIR"]) / "upx.exe"
        cache = UPXCache(Path(directory), executable, original)
    except OSError as error:
        logger.warning("UPX cache unavailable: %s", error)
        yield
        return

    utils.subprocess = cache
    try:
        yield
    finally:
        utils.subprocess = original
        logger.info("UPX cache: %d reused, %d compression runs", cache.hits, cache.runs)
