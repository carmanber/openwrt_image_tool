import os
import subprocess
import tempfile

from ..helpers.constants import LOG
from ..downloads.indexes import parse_depends
from .metadata import parse_distfeeds_conf
from .transport import run_ssh, scp_base_cmd


def collect_feed_urls(host, user):
    result = run_ssh(host, user, "cat /etc/opkg/distfeeds.conf")
    if result.returncode != 0:
        LOG.warning(
            "Could not read /etc/opkg/distfeeds.conf (%s). Falling back to computed URLs.",
            result.stderr.strip(),
        )
        return {}

    feeds = parse_distfeeds_conf(result.stdout)
    LOG.info("Discovered %d feed URLs from router config.", len(feeds))
    return feeds


def install_required_packages_online(host, user, package_names):
    installed = []
    failed = []
    for package_name in package_names:
        result = run_ssh(host, user, f"opkg install {package_name}")
        if result.returncode == 0:
            installed.append(package_name)
        else:
            failed.append(package_name)
            stderr = (result.stderr or "").strip()
            stdout = (result.stdout or "").strip()
            details = stderr if stderr else stdout
            LOG.warning("Required package install failed for %s: %s", package_name, details)
    return installed, failed


def parse_opkg_status_records(content):
    records = []
    current = {}
    for raw_line in content.splitlines() + [""]:
        if not raw_line.strip():
            if current:
                records.append(current)
                current = {}
            continue

        if raw_line[0].isspace():
            continue
        if ":" not in raw_line:
            continue
        key, value = raw_line.split(":", 1)
        current[key.strip()] = value.strip()
    return records


def fetch_opkg_status_records(host, user):
    result = run_ssh(host, user, "opkg status")
    if result.returncode != 0:
        raise RuntimeError(f"opkg status failed: {result.stderr.strip()}")
    return parse_opkg_status_records(result.stdout)


def get_installed_packages(host, user):
    result = run_ssh(host, user, "opkg list-installed")
    if result.returncode != 0:
        raise RuntimeError(f"opkg list-installed failed: {result.stderr.strip()}")
    names = []
    for line in result.stdout.splitlines():
        if " - " not in line:
            continue
        package_name = line.split(" - ", 1)[0].strip()
        if package_name:
            names.append(package_name)
    return sorted(set(names))


def get_user_installed_packages(host, user):
    user_installed = set()
    for record in fetch_opkg_status_records(host, user):
        package_name = record.get("Package")
        status_value = record.get("Status", "")
        if not package_name:
            continue
        lower_status = status_value.lower()
        if "installed" in lower_status and "user" in lower_status:
            user_installed.add(package_name)

    return sorted(user_installed)


def get_package_depends(host, user, package_name):
    result = run_ssh(host, user, f"opkg info {package_name}")
    if result.returncode != 0:
        return []
    for line in result.stdout.splitlines():
        if line.startswith("Depends:"):
            return parse_depends(line.split(":", 1)[1].strip())
    return []


def collect_installed_package_details(
    host,
    user,
    exclude_packages=None,
    include_packages=None,
    only_user_installed=False,
):
    records = fetch_opkg_status_records(host, user)
    installed = []
    depends_by_package = {}
    for record in records:
        package_name = record.get("Package")
        status_value = record.get("Status", "")
        if not package_name or "installed" not in status_value.lower():
            continue
        if only_user_installed and "user" not in status_value.lower():
            continue
        installed.append(package_name)
        depends_by_package[package_name] = parse_depends(record.get("Depends", ""))

    if include_packages:
        installed = [package_name for package_name in installed if package_name in include_packages]
    if exclude_packages:
        installed = [package_name for package_name in installed if package_name not in exclude_packages]
    installed = sorted(set(installed))

    dep_map = {}
    dep_count = {}
    installed_set = set(installed)
    for package_name in installed:
        depends = [d for d in depends_by_package.get(package_name, []) if d in installed_set]
        dep_map[package_name] = sorted(set(depends))
        dep_count[package_name] = len(dep_map[package_name])
    return installed, dep_map, dep_count


def write_backup_packages_file(host, user):
    user_installed = get_user_installed_packages(host, user)
    content = "\n".join(user_installed)
    if content:
        content += "\n"

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as handle:
            handle.write(content)
            temp_path = handle.name

        remote_tmp = "/tmp/backup_packages.txt"
        subprocess.run(
            scp_base_cmd(host, user) + [temp_path, f"{user}@{host}:{remote_tmp}"],
            check=True,
        )
        result = run_ssh(host, user, f"mv {remote_tmp} /etc/backup_packages.txt")
        if result.returncode != 0:
            raise RuntimeError(f"Failed to write /etc/backup_packages.txt: {result.stderr.strip()}")
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)

    LOG.info("Updated /etc/backup_packages.txt with %d user-installed packages.", len(user_installed))
    return user_installed
