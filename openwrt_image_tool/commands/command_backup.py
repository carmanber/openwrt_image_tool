from datetime import datetime

from .command_common import collect_indexes, package_groups_from_config
from ..helpers.constants import BACKUP_DIR, LOG, RESCUE_PACKAGES_DIR
from ..downloads import download_package, resolve_required_packages
from ..router import (
    collect_router_info,
    create_sysupgrade_backup,
    download_backup_file,
    write_backup_packages_file,
)


def run_backup_command(args):
    info = collect_router_info(args.host, args.user, forced_profile=None)
    package_groups = package_groups_from_config(include_required=False)

    if not args.skip_create:
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        remote_backup_path = f"/tmp/backup-{timestamp}.tar.gz"
        local_backup_path = BACKUP_DIR / f"backup-{timestamp}.tar.gz"

        write_backup_packages_file(args.host, args.user)
        create_sysupgrade_backup(args.host, args.user, remote_backup_path)
        download_backup_file(args.host, args.user, remote_backup_path, local_backup_path)

    if not args.skip_prepare:
        indexes = collect_indexes(args.host, args.user, info)
        root_packages = resolve_required_packages(indexes, package_groups)
        selected_names = [root_packages[name] for name, _, _ in package_groups if name in root_packages]
        for package_name in selected_names:
            package_data = indexes[package_name]
            download_package(package_data["base_url"], package_data["filename"], RESCUE_PACKAGES_DIR)
        LOG.info("Prepared %d rescue package files in %s", len(selected_names), RESCUE_PACKAGES_DIR.resolve())

    if args.skip_create and args.skip_prepare:
        LOG.warning("Both --skip-create and --skip-prepare are enabled. Nothing to do.")
