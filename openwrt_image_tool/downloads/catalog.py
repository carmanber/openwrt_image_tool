import concurrent.futures
import json
import re
import time

import requests

from ..helpers.constants import LOG, PACKAGES_DIR, PROFILE_CATALOG_CACHE_TTL_SECONDS
from .artifacts import latest_stable_release


def parse_directory_links(html_text):
    links = re.findall(r'href="([^"]+/)"', html_text)
    clean = []
    for link in links:
        name = link.strip("/")
        if not name or name.startswith("."):
            continue
        if any(ch in name for ch in [":", "?"]):
            continue
        clean.append(name)
    return sorted(set(clean))


def profile_title(profile_data, profile_name):
    titles = profile_data.get("titles")
    if isinstance(titles, list) and titles:
        first = titles[0]
        if isinstance(first, dict) and first.get("title"):
            return str(first["title"]).strip()
    if profile_data.get("name"):
        return str(profile_data["name"]).strip()
    return profile_name


def infer_brand_from_title(title, target):
    if title:
        token = re.split(r"[\s,/()]+", title.strip())[0]
        if token:
            return token
    return target


def extract_vendor_model_device(profile_data, profile_name, target):
    titles = profile_data.get("titles")
    if isinstance(titles, list) and titles:
        first = titles[0]
        if isinstance(first, dict):
            vendor = str(first.get("vendor") or infer_brand_from_title(first.get("title", ""), target)).strip()
            model = str(first.get("model") or profile_data.get("name") or profile_name).strip()
            variant = str(first.get("variant") or first.get("title") or profile_name).strip()
            return vendor or target, model or profile_name, variant or profile_name
        if isinstance(first, str):
            title = first.strip()
            vendor = infer_brand_from_title(title, target)
            return vendor, title, profile_name

    title = profile_title(profile_data, profile_name)
    vendor = infer_brand_from_title(title, target)
    return vendor, title, profile_name


def fetch_profiles_entries_from_downloads(release=None):
    release = release or latest_stable_release()
    PACKAGES_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = PACKAGES_DIR / f"profile-catalog-{release}.json"
    try:
        if cache_path.exists():
            age_seconds = time.time() - cache_path.stat().st_mtime
            if age_seconds <= PROFILE_CATALOG_CACHE_TTL_SECONDS:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                if isinstance(cached, list) and cached:
                    LOG.info("Using cached profile catalog: %s (%d entries)", cache_path, len(cached))
                    return cached
    except Exception as exc:
        LOG.warning("Ignoring invalid profile catalog cache (%s): %s", cache_path, exc)

    base = f"https://downloads.openwrt.org/releases/{release}/targets"
    LOG.info("Fetching profile catalog from %s", base)

    response_targets = requests.get(base + "/", timeout=30)
    response_targets.raise_for_status()
    targets = parse_directory_links(response_targets.text)

    target_subtargets = []
    for target in targets:
        target_url = f"{base}/{target}/"
        try:
            response_sub = requests.get(target_url, timeout=30)
            response_sub.raise_for_status()
            subtargets = parse_directory_links(response_sub.text)
            for subtarget in subtargets:
                target_subtargets.append((target, subtarget))
        except Exception:
            continue

    def fetch_profiles_for_subtarget(item):
        target, subtarget = item
        profiles_url = f"{base}/{target}/{subtarget}/profiles.json"
        try:
            response_profiles = requests.get(profiles_url, timeout=20)
            if response_profiles.status_code != 200:
                return []
            data = response_profiles.json()
        except Exception:
            return []

        profiles = data.get("profiles", {}) if isinstance(data, dict) else {}
        if not isinstance(profiles, dict):
            return []

        local_entries = []
        for profile_name, profile_data in profiles.items():
            if not isinstance(profile_data, dict):
                profile_data = {}
            vendor, model, device = extract_vendor_model_device(profile_data, profile_name, target)
            local_entries.append(
                {
                    "vendor": vendor,
                    "model": model,
                    "device": device,
                    "version": release,
                    "release": release,
                    "target": target,
                    "subtarget": subtarget,
                    "profile": profile_name,
                }
            )
        return local_entries

    entries = []
    max_workers = min(16, max(4, len(target_subtargets)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        for local_entries in executor.map(fetch_profiles_for_subtarget, target_subtargets):
            if local_entries:
                entries.extend(local_entries)

    if not entries:
        raise RuntimeError("Could not parse any router entries from profiles.json catalog.")

    dedup = []
    seen = set()
    for entry in entries:
        key = (
            entry["vendor"],
            entry["model"],
            entry["device"],
            entry["version"],
            entry["target"],
            entry["subtarget"],
            entry["profile"],
        )
        if key in seen:
            continue
        seen.add(key)
        dedup.append(entry)
    LOG.info("Loaded %d profile entries from downloads catalog.", len(dedup))
    try:
        cache_path.write_text(json.dumps(dedup, ensure_ascii=True), encoding="utf-8")
    except Exception as exc:
        LOG.warning("Failed to write profile catalog cache (%s): %s", cache_path, exc)
    return dedup


def resolve_profile_sysupgrade_image_name(release, target, subtarget, profile):
    profiles_url = f"https://downloads.openwrt.org/releases/{release}/targets/{target}/{subtarget}/profiles.json"
    response = requests.get(profiles_url, timeout=30)
    response.raise_for_status()
    data = response.json()
    profiles = data.get("profiles", {}) if isinstance(data, dict) else {}
    profile_data = profiles.get(profile, {}) if isinstance(profiles, dict) else {}
    images = profile_data.get("images", []) if isinstance(profile_data, dict) else []

    sysupgrade_images = []
    for image in images:
        if not isinstance(image, dict):
            continue
        if image.get("type") != "sysupgrade":
            continue
        name = image.get("name")
        if isinstance(name, str) and name.endswith(".img.gz"):
            sysupgrade_images.append(name)

    if not sysupgrade_images:
        raise RuntimeError(
            f"No sysupgrade image found in profiles.json for {release}/{target}/{subtarget}/{profile}"
        )

    for name in sysupgrade_images:
        if "squashfs" in name:
            return name
    return sorted(sysupgrade_images)[0]


def parse_manifest_packages(text):
    packages = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if " - " in line:
            package_name = line.split(" - ", 1)[0].strip()
        else:
            package_name = line.split()[0].strip()
        if package_name:
            packages.add(package_name)
    return packages


def fetch_default_image_packages(router_entry):
    release = router_entry["release"]
    target = router_entry["target"]
    subtarget = router_entry["subtarget"]
    profile = router_entry["profile"]
    base_dir = f"https://downloads.openwrt.org/releases/{release}/targets/{target}/{subtarget}"

    candidates = [
        f"openwrt-{release}-{target}-{subtarget}-{profile}-squashfs-sysupgrade.manifest",
    ]

    profiles_url = base_dir + "/profiles.json"
    try:
        response = requests.get(profiles_url, timeout=30)
        if response.status_code == 200:
            data = response.json()
            profiles = data.get("profiles", {}) if isinstance(data, dict) else {}
            profile_data = profiles.get(profile, {}) if isinstance(profiles, dict) else {}
            images = profile_data.get("images", []) if isinstance(profile_data, dict) else []
            for image in images:
                if not isinstance(image, dict):
                    continue
                name = image.get("name")
                if not isinstance(name, str):
                    continue
                if "squashfs-sysupgrade" not in name:
                    continue
                manifest = re.sub(r"\.(img\.gz|bin)$", ".manifest", name)
                candidates.append(manifest)
    except Exception as exc:
        LOG.warning("Could not read profiles.json for manifest discovery: %s", exc)

    seen = set()
    for manifest_name in candidates:
        if manifest_name in seen:
            continue
        seen.add(manifest_name)
        url = base_dir + "/" + manifest_name
        try:
            response = requests.get(url, timeout=30)
            if response.status_code != 200:
                continue
            packages = parse_manifest_packages(response.text)
            if packages:
                LOG.info("Loaded %d default packages from manifest: %s", len(packages), manifest_name)
                return packages
        except Exception:
            continue

    raise RuntimeError(
        "Could not load default package manifest for "
        f"{release}/{target}/{subtarget}/{profile}"
    )
