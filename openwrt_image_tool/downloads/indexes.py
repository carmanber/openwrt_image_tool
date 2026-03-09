import gzip
import hashlib
import json
import re
import time
from pathlib import Path

import requests

from ..helpers.constants import FAST_EXACT_PACKAGES, INDEX_CACHE_TTL_SECONDS, LOG, PACKAGES_DIR, PROFILE_PACKAGE_GROUPS


def build_repo_urls(info):
    version = info["release"]
    target, subtarget = info["target"].split("/")
    arch = info["arch"]

    base = f"https://downloads.openwrt.org/releases/{version}"
    return {
        "target": f"{base}/targets/{target}/{subtarget}/packages",
        "packages": f"{base}/packages/{arch}/packages",
        "base": f"{base}/packages/{arch}/base",
    }


def fetch_index(url):
    LOG.info("Downloading index: %s", url)
    response = requests.get(url + "/Packages.gz", timeout=30)
    response.raise_for_status()
    return gzip.decompress(response.content).decode()


def parse_depends(raw_value):
    dependencies = []
    for item in raw_value.split(","):
        token = item.strip()
        if not token:
            continue
        match = re.match(r"^[A-Za-z0-9+_.-]+", token)
        if match:
            dependencies.append(match.group(0))
    return dependencies


def parse_packages(index, base_url):
    packages = {}
    current = {}

    for line in index.splitlines():
        if line.startswith("Package:"):
            current["name"] = line.split(": ", 1)[1].strip()
        elif line.startswith("Filename:"):
            current["filename"] = line.split(": ", 1)[1].strip()
        elif line.startswith("Depends:"):
            current["depends"] = parse_depends(line.split(": ", 1)[1].strip())
        elif line == "":
            if "name" in current and "filename" in current:
                packages[current["name"]] = {
                    "base_url": base_url,
                    "filename": current["filename"],
                    "depends": current.get("depends", []),
                }
            current = {}

    return packages


def download_package(base_url, filename, dest):
    url = base_url + "/" + filename
    LOG.info("Downloading package: %s", Path(filename).name)
    LOG.debug("Download URL: %s", url)
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    file_path = dest / Path(filename).name
    with open(file_path, "wb") as handle:
        handle.write(response.content)
    LOG.info("Saved package: %s", file_path)


def collect_indexes_from_feed_map(feed_urls, info, fallback_label):
    index_urls = []
    for feed_name, feed_url in (feed_urls or {}).items():
        if "/releases/" in feed_url:
            index_urls.append((feed_name, feed_url))

    if not index_urls:
        fallback = build_repo_urls(info)
        index_urls = [(name, url) for name, url in fallback.items()]
        LOG.warning("Using fallback indexes (%s): %s", fallback_label, [url for _, url in index_urls])

    PACKAGES_DIR.mkdir(parents=True, exist_ok=True)
    cache_dir = PACKAGES_DIR / "index-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_payload = {
        "label": fallback_label,
        "info": {
            "release": info.get("release"),
            "target": info.get("target"),
            "arch": info.get("arch"),
        },
        "index_urls": sorted(index_urls),
    }
    cache_key = hashlib.sha256(json.dumps(cache_payload, sort_keys=True).encode("utf-8")).hexdigest()
    cache_path = cache_dir / f"{cache_key}.json"
    try:
        if cache_path.exists():
            age_seconds = time.time() - cache_path.stat().st_mtime
            if age_seconds <= INDEX_CACHE_TTL_SECONDS:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                packages = cached.get("packages")
                if isinstance(packages, dict) and packages:
                    LOG.info("Using cached package indexes: %s (%d packages)", cache_path, len(packages))
                    return packages
    except Exception as exc:
        LOG.warning("Ignoring invalid package index cache (%s): %s", cache_path, exc)

    packages = {}
    for feed_name, feed_url in index_urls:
        try:
            index = fetch_index(feed_url)
            feed_packages = parse_packages(index, feed_url)
            LOG.info("Indexed %d packages from %s", len(feed_packages), feed_name)
            packages.update(feed_packages)
        except Exception:
            LOG.exception("Failed to fetch or parse package index: %s", feed_url)
    try:
        cache_path.write_text(
            json.dumps(
                {
                    "generated_at": time.time(),
                    "packages": packages,
                },
                ensure_ascii=True,
            ),
            encoding="utf-8",
        )
    except Exception as exc:
        LOG.warning("Failed to write package index cache (%s): %s", cache_path, exc)
    return packages


def collect_indexes_from_feeds(feed_urls, info):
    return collect_indexes_from_feed_map(feed_urls, info, "backup mode")


def resolve_package(packages, candidates):
    for package_name in candidates:
        if package_name in packages:
            return package_name, packages[package_name]
    return None, None


def dependency_closure(packages, root_names):
    ordered = []
    visited = set()
    missing_kmods = set()

    def visit(package_name):
        if package_name in visited:
            return
        visited.add(package_name)

        package = packages.get(package_name)
        if not package:
            return

        for dependency in package["depends"]:
            if dependency in packages:
                visit(dependency)
            elif dependency.startswith("kmod-"):
                missing_kmods.add(dependency)

        ordered.append(package_name)

    for name in root_names:
        visit(name)

    return ordered, sorted(missing_kmods)


def package_groups_for_family(family):
    if family in PROFILE_PACKAGE_GROUPS:
        return PROFILE_PACKAGE_GROUPS[family]
    return PROFILE_PACKAGE_GROUPS["unknown"]


def fast_mode_install_order(family, packages):
    exact_names = FAST_EXACT_PACKAGES.get(family)
    if not exact_names:
        return None, []

    missing = [name for name in exact_names if name not in packages]
    if missing:
        return None, missing
    return exact_names, []


def resolve_required_packages(packages, package_groups):
    missing_required = []
    root_packages = {}

    for display_name, candidates, required in package_groups:
        resolved_name, package_data = resolve_package(packages, candidates)
        if not package_data:
            if required:
                missing_required.append(display_name)
                LOG.error("Required package not found: %s", display_name)
            else:
                LOG.warning("Optional package not found: %s", display_name)
            continue

        root_packages[display_name] = resolved_name
        LOG.info(
            "Resolved package %s (as %s) -> %s",
            display_name,
            resolved_name,
            package_data["filename"],
        )

    if missing_required:
        raise RuntimeError("Required packages missing from indexes: " + ", ".join(missing_required))

    return root_packages


def resolve_install_order(mode, family, packages, package_groups, root_packages):
    if mode == "fast":
        full_install_order, missing_fast = fast_mode_install_order(family, packages)
        if full_install_order:
            LOG.info("Using exact fast package set for '%s': %s", family, full_install_order)
            return full_install_order
        if missing_fast:
            raise RuntimeError("Missing packages for fast mode: " + ", ".join(missing_fast))

        root_install_names = [root_packages[name] for name, _, _ in package_groups]
        full_install_order, missing_kmods = dependency_closure(packages, root_install_names)
        if missing_kmods:
            raise RuntimeError(
                "Missing required kernel dependencies for selected USB profile: "
                + ", ".join(missing_kmods)
            )
        LOG.warning("No exact fast set for USB family '%s'; using dependency-based package set.", family)
        return full_install_order

    root_install_names = [root_packages[name] for name, _, _ in package_groups]
    full_install_order, missing_kmods = dependency_closure(packages, root_install_names)
    if missing_kmods:
        raise RuntimeError(
            "Missing required kernel dependencies for selected USB profile: "
            + ", ".join(missing_kmods)
        )

    return full_install_order
