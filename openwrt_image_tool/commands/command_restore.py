from datetime import datetime
from types import SimpleNamespace

from .command_common import prompt_yes_explicit
from ..helpers.constants import BACKUP_DIR, LOG
from ..ui.init_ui import UserCancelled, run_single_select_screen
from ..router import run_ssh, upload_backup_file, wait_for_router_online


def select_backup_file():
    candidates = [path for path in BACKUP_DIR.glob("*.tar.gz") if path.is_file()]
    candidates.extend([path for path in BACKUP_DIR.glob("*.tar") if path.is_file()])
    candidates = sorted(set(candidates), key=lambda path: path.stat().st_mtime, reverse=True)
    if not candidates:
        raise RuntimeError(f"No backup files (*.tar.gz or *.tar) found in {BACKUP_DIR.resolve()}")

    labels = []
    label_to_path = {}
    for path in candidates:
        stats = path.stat()
        size_kb = int(stats.st_size / 1024)
        mtime = datetime.fromtimestamp(stats.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        label = f"{path.name} | {size_kb}KB | {mtime}"
        labels.append(label)
        label_to_path[label] = path

    selected_label = run_single_select_screen("Select backup to restore", labels)
    if not selected_label or selected_label == "__back__":
        raise UserCancelled()
    return label_to_path[selected_label]


def run_restore_command(args, run_rescue_flow):
    selected_backup = select_backup_file()
    stats = selected_backup.stat()
    size_kb = int(stats.st_size / 1024)
    mtime = datetime.fromtimestamp(stats.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    LOG.info("Selected backup: %s (%dKB, %s)", selected_backup.name, size_kb, mtime)

    remote_backup_path = f"/tmp/{selected_backup.name}"
    upload_backup_file(args.host, args.user, selected_backup, remote_backup_path)
    upload_backup_file(args.host, args.user, selected_backup, remote_backup_path)

    if not prompt_yes_explicit(f"Restore backup {selected_backup.name} to {args.host}? [Y/n]: "):
        LOG.info("Restore cancelled by user.")
        return

    LOG.info("Starting restore via sysupgrade -r ...")
    result = run_ssh(args.host, args.user, f"sysupgrade -r {remote_backup_path}")
    if result.returncode != 0:
        LOG.warning("Restore command returned non-zero; router may be rebooting (%s).", result.stderr.strip())

    wait_for_router_online(args.host, args.user)

    if prompt_yes_explicit("Run rescue now? [Y/n]: "):
        rescue_args = SimpleNamespace(
            command="rescue",
            host=args.host,
            user=args.user,
            mode="fast",
            force_profile=None,
            install_required=False,
        )
        run_rescue_flow(rescue_args)
    else:
        LOG.info("Rescue skipped.")
