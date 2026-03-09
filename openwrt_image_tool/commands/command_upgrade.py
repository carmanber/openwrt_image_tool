from pathlib import Path

from .command_common import build_custom_sysupgrade_image, collect_indexes, package_groups_from_config
from ..helpers.constants import LOG, PACKAGES_DIR, UPGRADE_DIR
from ..downloads import (
    default_imagebuilder_host,
    download_and_verify,
    fetch_sha256sums,
    latest_stable_release,
    resolve_imagebuilder_filename,
    resolve_install_order,
    resolve_required_packages,
    sha256_file,
)
from ..router import collect_router_info


def run_upgrade_command(args):
    info = collect_router_info(args.host, args.user, forced_profile=None)
    release = args.release or latest_stable_release()
    target, subtarget = info["target"].split("/", 1)

    dir_url = f"https://downloads.openwrt.org/releases/{release}/targets/{target}/{subtarget}"
    sums = fetch_sha256sums(dir_url)

    if args.image:
        image_path = Path(args.image)
        if not image_path.exists():
            raise RuntimeError(f"Image file not found: {image_path}")
        expected = sums.get(image_path.name)
        if not expected:
            raise RuntimeError(f"{image_path.name} not found in {dir_url}/sha256sums")
        actual = sha256_file(image_path)
        if actual != expected:
            raise RuntimeError(f"SHA256 mismatch for {image_path}: expected {expected} got {actual}")
        LOG.info("SHA256 OK: %s", image_path)
    else:
        sysupgrade_name = f"openwrt-{release}-{target}-{subtarget}-{args.profile}-squashfs-sysupgrade.img.gz"
        if sysupgrade_name not in sums:
            raise RuntimeError(f"{sysupgrade_name} not found in {dir_url}/sha256sums")
        dest_path = download_and_verify(dir_url, sysupgrade_name, UPGRADE_DIR)
        LOG.info("Sysupgrade image ready: %s", dest_path)

    host_suffix = args.imagebuilder_host or default_imagebuilder_host()
    imagebuilder_name = resolve_imagebuilder_filename(sums, release, target, subtarget, host_suffix)
    if not imagebuilder_name:
        raise RuntimeError(
            f"No ImageBuilder tarball found in {dir_url}/sha256sums for {target}/{subtarget}."
        )
    imagebuilder_path = download_and_verify(dir_url, imagebuilder_name, PACKAGES_DIR)
    LOG.info("ImageBuilder ready: %s", imagebuilder_path)

    if args.skip_build:
        LOG.warning("Skipping custom image build (--skip-build enabled).")
        return

    package_groups = package_groups_from_config(include_required=True)
    package_indexes = collect_indexes(args.host, args.user, info)
    root_packages = resolve_required_packages(package_indexes, package_groups)
    full_install_order = resolve_install_order(
        "safe",
        info.get("usb_nic_family", "unknown"),
        package_indexes,
        package_groups,
        root_packages,
    )
    build_custom_sysupgrade_image(
        imagebuilder_path,
        target,
        subtarget,
        args.profile,
        full_install_order,
    )
