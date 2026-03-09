import subprocess
import time
from pathlib import Path

from ..helpers.constants import LOG, SSH_CONTROL_PATH


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def ssh_base_cmd(host, user):
    return [
        "ssh",
        "-o",
        "ControlMaster=auto",
        "-o",
        "ControlPersist=300",
        "-o",
        f"ControlPath={SSH_CONTROL_PATH}",
        f"{user}@{host}",
    ]


def scp_base_cmd(host, user):
    return [
        "scp",
        "-O",
        "-o",
        "ControlMaster=auto",
        "-o",
        "ControlPersist=300",
        "-o",
        f"ControlPath={SSH_CONTROL_PATH}",
    ]


def run_ssh(host, user, remote_cmd):
    return run(ssh_base_cmd(host, user) + [remote_cmd])


def wait_for_internet():
    while True:
        result = run(["ping", "-c", "1", "1.1.1.1"])
        if result.returncode == 0:
            LOG.info("Internet reachable.")
            return
        LOG.info("Waiting for Internet connection...")
        time.sleep(5)


def is_internet_reachable():
    result = run(["ping", "-c", "1", "1.1.1.1"])
    return result.returncode == 0


def scp_packages(host, user, dest, package_files):
    if not package_files:
        raise RuntimeError("No package files provided for SCP.")

    local_files = []
    for filename in package_files:
        local_path = dest / Path(filename).name
        if not local_path.exists():
            raise RuntimeError(f"Package file not found for SCP: {local_path}")
        local_files.append(str(local_path))

    LOG.info("Copying %d package files to router...", len(local_files))
    subprocess.run(
        scp_base_cmd(host, user) + local_files + [f"{user}@{host}:/tmp/usb-net-rescue/"],
        check=True,
    )


def install_packages(host, user, package_files, phase_name):
    if not package_files:
        LOG.info("Skipping install phase (%s): no packages to install.", phase_name)
        return
    LOG.info("Installing packages (%s)...", phase_name)
    remote_files = " ".join(f"/tmp/usb-net-rescue/{Path(filename).name}" for filename in package_files)
    subprocess.run([*ssh_base_cmd(host, user), f"opkg install {remote_files}"], check=True)


def check_router_connectivity(host, user):
    result = run_ssh(host, user, "ping -c1 1.1.1.1")
    return result.returncode == 0


def test_connectivity(host, user):
    LOG.info("Testing connectivity...")
    if check_router_connectivity(host, user):
        LOG.info("WAN connectivity test successful.")
    else:
        LOG.warning("WAN connectivity test failed.")


def reset_remote_package_dir(host, user):
    LOG.info("Resetting remote package folder: /tmp/usb-net-rescue")
    result = run_ssh(host, user, "rm -rf /tmp/usb-net-rescue && mkdir -p /tmp/usb-net-rescue")
    if result.returncode != 0:
        raise RuntimeError(f"Failed to reset remote package folder: {result.stderr.strip()}")


def create_sysupgrade_backup(host, user, remote_backup_path):
    result = run_ssh(host, user, f"sysupgrade -b {remote_backup_path}")
    if result.returncode != 0:
        raise RuntimeError(f"sysupgrade backup failed: {result.stderr.strip()}")
    LOG.info("Created router backup: %s", remote_backup_path)


def download_backup_file(host, user, remote_backup_path, local_backup_path):
    local_backup_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        scp_base_cmd(host, user) + [f"{user}@{host}:{remote_backup_path}", str(local_backup_path)],
        check=True,
    )
    LOG.info("Downloaded backup to local: %s", local_backup_path.resolve())


def upload_backup_file(host, user, local_backup_path, remote_backup_path):
    subprocess.run(
        scp_base_cmd(host, user) + [str(local_backup_path), f"{user}@{host}:{remote_backup_path}"],
        check=True,
    )
    LOG.info("Uploaded backup to router: %s", remote_backup_path)


def wait_for_router_online(host, user):
    LOG.info("Waiting for router to come back online...")
    while True:
        result = run(["ssh", "-o", "ConnectTimeout=5", f"{user}@{host}", "true"])
        if result.returncode == 0:
            LOG.info("Router is back online.")
            return
        time.sleep(5)
