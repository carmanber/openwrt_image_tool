import hashlib
import platform
import re

import requests

from ..helpers.constants import LOG


def parse_version_tuple(version):
    return tuple(int(x) for x in version.split("."))


def latest_stable_release():
    url = "https://downloads.openwrt.org/releases/"
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    versions = sorted(
        {m.group(1) for m in re.finditer(r'href="(\d+\.\d+\.\d+)/"', response.text)},
        key=parse_version_tuple,
    )
    if not versions:
        raise RuntimeError(f"Could not discover stable releases from {url}")
    return versions[-1]


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_sha256sums(dir_url):
    sums_url = dir_url.rstrip("/") + "/sha256sums"
    response = requests.get(sums_url, timeout=30)
    response.raise_for_status()
    sums = {}
    for line in response.text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        digest = parts[0]
        filename = parts[-1].lstrip("*")
        sums[filename] = digest
    return sums


def resolve_imagebuilder_filename(sums, release, target, subtarget, host_suffix):
    prefix = f"openwrt-imagebuilder-{release}-{target}-{subtarget}."

    preferred = []
    if host_suffix:
        preferred.append(prefix + f"{host_suffix}.tar.xz")
        preferred.append(prefix + f"{host_suffix}.tar.zst")

    for name in preferred:
        if name in sums:
            return name

    candidates = [name for name in sums.keys() if name.startswith(prefix)]
    tar_xz = [name for name in candidates if name.endswith(".tar.xz")]
    if tar_xz:
        return sorted(tar_xz)[0]

    tar_any = [name for name in candidates if ".tar." in name]
    if tar_any:
        return sorted(tar_any)[0]

    return None


def download_to(url, dest_path):
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=60) as response:
        response.raise_for_status()
        with open(dest_path, "wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    handle.write(chunk)


def download_and_verify(dir_url, filename, dest_dir):
    sums = fetch_sha256sums(dir_url)
    expected = sums.get(filename)
    if not expected:
        raise RuntimeError(f"{filename} not found in {dir_url}/sha256sums")

    dest_path = dest_dir / filename
    if not dest_path.exists():
        url = dir_url.rstrip("/") + "/" + filename
        LOG.info("Downloading: %s", url)
        download_to(url, dest_path)

    actual = sha256_file(dest_path)
    if actual != expected:
        raise RuntimeError(f"SHA256 mismatch for {dest_path}: expected {expected} got {actual}")
    LOG.info("SHA256 OK: %s", dest_path)
    return dest_path


def default_imagebuilder_host():
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system == "linux":
        if machine in {"x86_64", "amd64"}:
            return "Linux-x86_64"
        if machine in {"aarch64", "arm64"}:
            return "Linux-aarch64"
    return "Linux-x86_64"
