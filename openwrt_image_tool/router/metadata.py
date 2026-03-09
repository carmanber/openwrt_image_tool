import json
import re
import tarfile

from ..helpers.constants import LOG
from ..downloads.artifacts import latest_stable_release
from .transport import run_ssh


def detect_family_from_lines(lines):
    for line in lines:
        if "0bda:" in line or "realtek" in line or "8152" in line or "8153" in line:
            return "rtl8152"

    for line in lines:
        if "0b95:" in line or "asix" in line or "ax88179" in line:
            return "asix_ax88179"

    for line in lines:
        if "cdc ncm" in line or "ncm" in line:
            return "cdc_ncm"

    for line in lines:
        if "cdc ether" in line or "ecm" in line:
            return "cdc_ether"

    return None


def detect_usb_nic_family(host, user):
    lsusb_result = run_ssh(host, user, "sh -c 'command -v lsusb >/dev/null 2>&1 && lsusb || true'")
    lsusb_lines = [line.strip().lower() for line in lsusb_result.stdout.splitlines() if line.strip()]
    if lsusb_lines:
        LOG.info("lsusb entries: %s", lsusb_lines)
        detected = detect_family_from_lines(lsusb_lines)
        if detected:
            LOG.info("Detected USB NIC family from lsusb: %s", detected)
            return detected

    probe_script = (
        "for d in /sys/bus/usb/devices/*; do "
        "[ -f \"$d/idVendor\" ] || continue; "
        "vendor=$(cat \"$d/idVendor\" 2>/dev/null); "
        "product=$(cat \"$d/idProduct\" 2>/dev/null); "
        "manufacturer=$(cat \"$d/manufacturer\" 2>/dev/null); "
        "name=$(cat \"$d/product\" 2>/dev/null); "
        "echo \"$vendor:$product $manufacturer $name\"; "
        "done"
    )
    result = run_ssh(host, user, f"sh -c '{probe_script}'")
    if result.returncode != 0:
        LOG.warning("USB NIC detection failed; defaulting to generic profile.")
        return "unknown"

    lines = [line.strip().lower() for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        LOG.warning("No USB devices found for NIC detection; defaulting to generic profile.")
        return "unknown"

    LOG.info("USB probe entries: %s", lines)
    detected = detect_family_from_lines(lines)
    if detected:
        LOG.info("Detected USB NIC family from sysfs: %s", detected)
        return detected

    LOG.info("Could not map USB NIC family; using generic profile.")
    return "unknown"


def collect_router_info(host, user, forced_profile=None):
    result = run_ssh(host, user, "ubus call system board")
    if result.returncode != 0:
        raise RuntimeError(f"SSH/ubus failed: {result.stderr.strip()}")

    try:
        board = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON from ubus: {exc}\nRaw:\n{result.stdout}")

    release = board.get("release", {})
    version = release.get("version")
    target = release.get("target")

    if not target:
        raise RuntimeError(f"Missing target in ubus output: {release}")
    if not version or str(version).strip().lower() == "unknown":
        version = latest_stable_release()
        LOG.warning("Router release is unknown; falling back to latest stable release: %s", version)

    arch_result = run_ssh(host, user, "opkg print-architecture")
    if arch_result.returncode != 0:
        raise RuntimeError(f"opkg print-architecture failed: {arch_result.stderr.strip()}")

    best_arch = None
    best_prio = -1
    for line in arch_result.stdout.splitlines():
        parts = line.strip().split()
        if len(parts) == 3 and parts[0] == "arch":
            arch_name = parts[1]
            try:
                prio = int(parts[2])
            except ValueError:
                continue
            if prio > best_prio:
                best_prio = prio
                best_arch = arch_name

    if not best_arch:
        raise RuntimeError(f"Could not parse architecture from opkg:\n{arch_result.stdout}")

    if forced_profile:
        usb_nic_family = forced_profile
        LOG.info("Using forced USB NIC family profile: %s", forced_profile)
    else:
        usb_nic_family = detect_usb_nic_family(host, user)

    info = {"release": version, "target": target, "arch": best_arch, "usb_nic_family": usb_nic_family}
    LOG.info("Router info: %s", info)
    return info


def parse_distfeeds_conf(content):
    feeds = {}
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 3 and parts[0].startswith("src/"):
            feeds[parts[1]] = parts[2]
    return feeds


def infer_metadata_from_feeds(feeds):
    release = None
    target = None
    arch = None

    for feed_url in (feeds or {}).values():
        target_match = re.search(r"/releases/([^/]+)/targets/([^/]+)/([^/]+)/packages/?$", feed_url)
        if target_match:
            release = release or target_match.group(1)
            target = target or f"{target_match.group(2)}/{target_match.group(3)}"

        package_match = re.search(r"/releases/([^/]+)/packages/([^/]+)/[^/]+/?$", feed_url)
        if package_match:
            release = release or package_match.group(1)
            arch = arch or package_match.group(2)

    return {"release": release, "target": target, "arch": arch}


def read_backup_metadata(backup_path):
    with tarfile.open(backup_path, "r:*") as tar:
        members = tar.getnames()

        def find_member_path(suffix):
            normalized_suffix = suffix.lstrip("./")
            for name in members:
                normalized_name = name.lstrip("./")
                if normalized_name == normalized_suffix or normalized_name.endswith("/" + normalized_suffix):
                    return name
            return None

        release_member = find_member_path("etc/openwrt_release")
        release_file = tar.extractfile(release_member) if release_member else None
        release_content = release_file.read().decode(errors="replace") if release_file else ""

        distfeeds_member = find_member_path("etc/opkg/distfeeds.conf")
        distfeeds_file = tar.extractfile(distfeeds_member) if distfeeds_member else None
        distfeeds_content = distfeeds_file.read().decode(errors="replace") if distfeeds_file else ""

    raw = {}
    for line in release_content.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        raw[key.strip()] = value.strip().strip("'").strip('"')

    feeds = parse_distfeeds_conf(distfeeds_content) if distfeeds_content else {}
    inferred = infer_metadata_from_feeds(feeds)
    info = {
        "release": raw.get("DISTRIB_RELEASE") or inferred["release"],
        "target": raw.get("DISTRIB_TARGET") or inferred["target"],
        "arch": raw.get("DISTRIB_ARCH") or inferred["arch"],
        "feeds": feeds,
    }

    LOG.info(
        "Backup metadata: release=%s target=%s arch=%s feeds=%d",
        info["release"],
        info["target"],
        info["arch"],
        len(info["feeds"]),
    )
    return info
