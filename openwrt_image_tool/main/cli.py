import argparse

from ..helpers.constants import PACKAGES_DIR, PROFILE_CHOICES


def build_parser():
    examples = (
        "Examples:\n"
        "  python3 openwrt_image_tool.py router --host openwrt\n"
        "  python3 openwrt_image_tool.py router --host openwrt --mode fast --force-profile rtl8152\n"
        "  python3 openwrt_image_tool.py backup --host openwrt\n"
    )
    parser = argparse.ArgumentParser(
        description="Download USB Ethernet packages for OpenWrt and install only the selected profile.",
        epilog=examples,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_common_options(command_parser, include_mode=True):
        command_parser.add_argument("--host", required=False, help="Router hostname or IP.")
        command_parser.add_argument("--user", default="root", help="SSH user (default: root).")
        if include_mode:
            command_parser.add_argument(
                "--mode",
                default="fast",
                choices=["fast", "safe"],
                help="fast: exact package set when available, safe: dependency closure.",
            )
        command_parser.add_argument(
            "--dest",
            default=str(PACKAGES_DIR),
            help="Local folder used to store downloaded packages/artifacts.",
        )

    router_parser = subparsers.add_parser("router", help="Collect metadata from router over SSH.")
    add_common_options(router_parser)
    router_parser.add_argument(
        "--force-profile",
        choices=PROFILE_CHOICES,
        help="Override USB NIC autodetection with a specific package profile.",
    )
    router_parser.add_argument(
        "--install-required",
        action="store_true",
        help="After critical install succeeds, install required packages from config via online opkg.",
    )

    rescue_parser = subparsers.add_parser("rescue", help="Alias of router mode for USB rescue install.")
    add_common_options(rescue_parser)
    rescue_parser.add_argument(
        "--force-profile",
        choices=PROFILE_CHOICES,
        help="Override USB NIC autodetection with a specific package profile.",
    )
    rescue_parser.add_argument(
        "--install-required",
        action="store_true",
        help="After critical install succeeds, install required packages from config via online opkg.",
    )

    backup_parser = subparsers.add_parser(
        "backup",
        help="Create sysupgrade backup on router and prepare local rescue packages from critical config.",
    )
    add_common_options(backup_parser, include_mode=False)
    backup_parser.add_argument(
        "--skip-create",
        action="store_true",
        help="Skip backup generation/scp step.",
    )
    backup_parser.add_argument(
        "--skip-prepare",
        action="store_true",
        help="Skip rescue package download step.",
    )

    restore_parser = subparsers.add_parser("restore", help="Restore a backup archive to the router.")
    restore_parser.add_argument("--host", required=False, help="Router hostname or IP.")
    restore_parser.add_argument("--user", default="root", help="SSH user (default: root).")

    install_parser = subparsers.add_parser("install", help="Interactively select device and download sysupgrade image.")
    install_parser.add_argument(
        "--release",
        help="OpenWrt release to use (default: prompt with latest stable). Example: 24.10.4",
    )

    upgrade_parser = subparsers.add_parser("upgrade", help="Build custom OpenWrt upgrade image from config.")
    add_common_options(upgrade_parser, include_mode=False)
    upgrade_parser.add_argument(
        "--release",
        help="OpenWrt release to download (default: latest stable). Example: 24.10.4",
    )
    upgrade_parser.add_argument(
        "--profile",
        required=False,
        help="Device profile string used in sysupgrade filename (e.g. rpi-4).",
    )
    upgrade_parser.add_argument(
        "--image",
        metavar="PATH",
        help="Optional path to an existing sysupgrade image to verify instead of downloading.",
    )
    upgrade_parser.add_argument(
        "--imagebuilder-host",
        default=None,
        help="ImageBuilder host suffix (default: auto). Example: Linux-x86_64",
    )
    upgrade_parser.add_argument(
        "--skip-build",
        action="store_true",
        help="Skip local ImageBuilder execution (useful on non-Linux hosts).",
    )

    init_parser = subparsers.add_parser("init", help="Interactive configuration setup.")
    init_parser.add_argument("--host", required=False, help="Router hostname or IP.")
    init_parser.add_argument("--user", default="root", help="SSH user (default: root).")
    init_parser.add_argument(
        "--init-show-default",
        action="store_true",
        help="Show all installed packages in init package selection (disables opkg user-installed filtering).",
    )

    return parser
