"""Download verified desktop updates from a configured GitHub Release."""

import hashlib
import json
import os
import re
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from cutthroat_release import REPOSITORY, VERSION

ASSETS = {"darwin": "Cutthroat_mac.zip", "win32": "Cutthroat.exe"}
MAX_BYTES = 200 * 1024 * 1024


def version_key(tag):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag)
    return tuple(map(int, match.groups())) if match else ()


def hash_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def update_directory():
    return Path.home() / "Downloads" / "Cutthroat Updates"


def download_update():
    """Return the verified local asset path, or None if no update applies."""
    asset_name = ASSETS.get(sys.platform)
    if not asset_name or not REPOSITORY:
        return None
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", REPOSITORY, re.ASCII):
        raise ValueError("Invalid GitHub repository setting.")

    api = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
    request = Request(api, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"Cutthroat/{VERSION}",
    })
    with urlopen(request, timeout=10) as response:
        release = json.loads(response.read(1024 * 1024))
    if release.get("draft") or release.get("prerelease"):
        return None
    version = version_key(release["tag_name"])
    if not version or version <= version_key(VERSION):
        return None

    asset = next((item for item in release["assets"] if item["name"] == asset_name), None)
    if asset is None:
        return None
    digest = re.fullmatch(r"sha256:([0-9a-f]{64})", asset.get("digest") or "")
    if not digest:
        raise ValueError("Release asset is missing its SHA256 digest.")
    size = asset["size"]
    if not isinstance(size, int) or not 0 < size <= MAX_BYTES:
        raise ValueError("Unexpected asset size.")
    url = asset["browser_download_url"]
    parts = urlsplit(url)
    prefix = f"/{REPOSITORY}/releases/download/"
    if parts.scheme != "https" or parts.netloc != "github.com" or not parts.path.startswith(prefix):
        raise ValueError("Unexpected GitHub download URL.")

    folder = update_directory() / ".".join(map(str, version))
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / asset_name
    if target.is_file() and target.stat().st_size == size and hash_file(target) == digest[1]:
        return target

    temporary = None
    try:
        with NamedTemporaryFile(dir=folder, delete=False) as file:
            temporary = Path(file.name)
            checksum = hashlib.sha256()
            downloaded = 0
            with urlopen(url, timeout=15) as response:
                for chunk in iter(lambda: response.read(1024 * 1024), b""):
                    downloaded += len(chunk)
                    if downloaded > size:
                        raise ValueError("Download is larger than expected.")
                    checksum.update(chunk)
                    file.write(chunk)
        if downloaded != size or checksum.hexdigest() != digest[1]:
            raise ValueError("Update failed verification.")
        os.replace(temporary, target)
        return target
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
