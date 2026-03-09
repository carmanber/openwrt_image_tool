#!/usr/bin/env python3

from pathlib import Path

from .cli import build_parser
from ..commands import run_backup_command, run_install_command, run_rescue_flow, run_restore_command, run_upgrade_command
from ..helpers.config_io import configure_logging, read_config_router_defaults
from ..helpers.constants import BACKUP_DIR, IMAGE_DIR, LOG, PACKAGES_DIR, RESCUE_PACKAGES_DIR, UPGRADE_DIR
from ..ui.init_ui import UserCancelled, run_init
from ..router import wait_for_internet


def apply_config_defaults(args):
    if args.command in {"init", "install"}:
        if getattr(args, "host", None):
            return args
        if args.command == "install":
            return args
        try:
            router_defaults = read_config_router_defaults()
            if router_defaults.get("host"):
                args.host = router_defaults["host"]
                if not getattr(args, "user", None) or args.user == "root":
                    args.user = router_defaults.get("user", args.user)
                return args
        except Exception:
            pass

        try:
            entered_host = input("Router host (hostname or IP): ").strip()
        except EOFError as exc:
            raise RuntimeError(
                "Host not provided for init. "
                "Pass --host or run interactively to enter it."
            ) from exc
        if not entered_host:
            raise RuntimeError("Host is required for init.")
        args.host = entered_host
        return args

    router_defaults = read_config_router_defaults()

    if not getattr(args, "host", None):
        args.host = router_defaults.get("host")
    if not getattr(args, "user", None) or args.user == "root":
        args.user = router_defaults.get("user", args.user)
    if hasattr(args, "profile") and not getattr(args, "profile", None):
        args.profile = router_defaults.get("profile")
    if hasattr(args, "release") and not getattr(args, "release", None):
        args.release = router_defaults.get("release") or router_defaults.get("version")
    if hasattr(args, "target") and not getattr(args, "target", None):
        target = router_defaults.get("target")
        subtarget = router_defaults.get("subtarget")
        if target and subtarget:
            args.target = f"{target}/{subtarget}"

    if not getattr(args, "host", None):
        raise RuntimeError(
            "Host not provided and missing in config.yaml. "
            "Please run `openwrt_image_tool.py init --host <router>` first."
        )
    if args.command in {"upgrade"} and not getattr(args, "profile", None):
        raise RuntimeError(
            "Profile not provided and missing in config.yaml. "
            "Please run `openwrt_image_tool.py init --host <router>` first."
        )
    return args


def ensure_runtime_dirs(args):
    dest_value = getattr(args, "dest", str(PACKAGES_DIR))
    Path(dest_value).mkdir(exist_ok=True)
    BACKUP_DIR.mkdir(exist_ok=True)
    IMAGE_DIR.mkdir(exist_ok=True)
    PACKAGES_DIR.mkdir(exist_ok=True)
    RESCUE_PACKAGES_DIR.mkdir(exist_ok=True)
    UPGRADE_DIR.mkdir(exist_ok=True)


def main():
    parser = build_parser()
    args = parser.parse_args()
    args = apply_config_defaults(args)
    ensure_runtime_dirs(args)
    configure_logging()

    try:
        if args.command == "init":
            run_init(args)
            return

        if args.command == "install":
            wait_for_internet()
            run_install_command(args)
            return

        if args.command == "upgrade":
            wait_for_internet()
            run_upgrade_command(args)
            return

        if args.command == "backup":
            run_backup_command(args)
            return

        if args.command == "restore":
            run_restore_command(args, run_rescue_flow)
            return

        if args.command in {"router", "rescue"}:
            run_rescue_flow(args)
            return

    except UserCancelled:
        LOG.info("Init cancelled by user.")
        return
    except Exception:
        LOG.exception("USB network rescue failed.")
        raise


if __name__ == "__main__":
    main()
