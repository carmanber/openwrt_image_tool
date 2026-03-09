from pathlib import Path

from .command_common import collect_indexes, package_groups_from_config
from ..helpers.config_io import read_config_package_lists
from ..helpers.constants import LOG, RESCUE_PACKAGES_DIR
from ..downloads import download_package, resolve_install_order, resolve_required_packages
from ..router import (
    check_router_connectivity,
    collect_router_info,
    install_packages,
    install_required_packages_online,
    is_internet_reachable,
    reset_remote_package_dir,
    scp_packages,
    test_connectivity,
    wait_for_internet,
)


def prepare_rescue_packages_with_cache(full_install_order, packages):
    package_files = {}
    missing = []
    for package_name in full_install_order:
        package_data = packages[package_name]
        filename = package_data["filename"]
        package_files[package_name] = filename
        local_path = RESCUE_PACKAGES_DIR / Path(filename).name
        if not local_path.exists():
            missing.append((package_data["base_url"], filename))

    if not missing:
        LOG.info("All required rescue package files already present in %s", RESCUE_PACKAGES_DIR.resolve())
        return package_files

    if not is_internet_reachable():
        LOG.warning("Internet is not reachable and %d package files are missing; waiting for internet...", len(missing))
        wait_for_internet()

    for base_url, filename in missing:
        download_package(base_url, filename, RESCUE_PACKAGES_DIR)

    return package_files


def run_rescue_flow(args):
    info = collect_router_info(args.host, args.user, forced_profile=args.force_profile)
    packages = collect_indexes(args.host, args.user, info)
    reset_remote_package_dir(args.host, args.user)

    package_groups = package_groups_from_config(include_required=False)
    LOG.info("Using %d critical root packages from config.yaml.", len(package_groups))

    root_packages = resolve_required_packages(packages, package_groups)
    full_install_order = resolve_install_order(
        args.mode,
        info.get("usb_nic_family", "unknown"),
        packages,
        package_groups,
        root_packages,
    )
    package_files = prepare_rescue_packages_with_cache(full_install_order, packages)
    selected_package_files = [package_files[name] for name in full_install_order if name in package_files]

    scp_packages(args.host, args.user, RESCUE_PACKAGES_DIR, selected_package_files)
    install_packages(args.host, args.user, selected_package_files, "Selected USB profile")
    test_connectivity(args.host, args.user)

    if getattr(args, "install_required", False):
        _, required_packages = read_config_package_lists()
        required_unique = []
        for package_name in required_packages:
            if package_name not in required_unique:
                required_unique.append(package_name)

        if not required_unique:
            LOG.info("No required packages configured in config.yaml.")
        else:
            if check_router_connectivity(args.host, args.user):
                LOG.info("Pre-check connectivity is OK. Installing required packages via opkg...")
            else:
                LOG.warning(
                    "Pre-check connectivity failed before required package install; proceeding anyway."
                )

            installed_required, failed_required = install_required_packages_online(
                args.host,
                args.user,
                required_unique,
            )
            LOG.info(
                "Required package install summary: installed=%d failed=%d",
                len(installed_required),
                len(failed_required),
            )
            if installed_required:
                LOG.info("Required packages installed: %s", ", ".join(installed_required))
            if failed_required:
                LOG.warning("Required packages failed: %s", ", ".join(failed_required))

            test_connectivity(args.host, args.user)
