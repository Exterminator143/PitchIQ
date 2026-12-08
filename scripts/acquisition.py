"""Bounded cached downloads for trusted provider adapters."""
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen

def checksum(raw):
    return hashlib.sha256(raw).hexdigest()

def fetch(url, read):
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={"User-Agent": "PitchIQ data importer"}), timeout=15) as response:
                return read(response)
        except (OSError, TimeoutError) as exc:
            if attempt == 2 or isinstance(exc, HTTPError) and exc.code not in {429, 500, 502, 503, 504}:
                raise
            sleep(attempt + 1)


def cached(url, target: Path, maximum, validate, refresh=False):
    digest_file = target.with_suffix(target.suffix + ".sha256")
    if target.is_file() and not refresh:
        raw = target.read_bytes()
        if digest_file.is_file() and digest_file.read_text().strip() != checksum(raw):
            raise ValueError(f"Checksum mismatch for {target.name}; refresh the file.")
    else:
        raw = fetch(url, lambda response: response.read(maximum + 1))
    if len(raw) > maximum:
        raise ValueError(f"{target.name} exceeds the download size limit.")
    value = validate(raw)
    target.parent.mkdir(parents=True, exist_ok=True)
    if refresh or not target.is_file():
        with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            stream.write(raw)
        os.replace(stream.name, target)
    digest_file.write_text(checksum(raw) + "\n", encoding="ascii")
    return value
