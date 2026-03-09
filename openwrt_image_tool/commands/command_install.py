from ..helpers.constants import IMAGE_DIR, LOG
from ..downloads import (
    download_and_verify,
    fetch_profiles_entries_from_downloads,
    latest_stable_release,
    resolve_profile_sysupgrade_image_name,
)
from ..ui.init_ui import choose_router_profile


def prompt_release(default_release):
    prompt = f"OpenWrt release to download [{default_release}]: "
    entered = input(prompt).strip()
    return entered or default_release


def run_install_command(args):
    default_release = latest_stable_release()
    selected_release = args.release or prompt_release(default_release)
    entries = fetch_profiles_entries_from_downloads(release=selected_release)
    selected_router = choose_router_profile(entries)
    target = selected_router["target"]
    subtarget = selected_router["subtarget"]
    profile = selected_router["profile"]

    image_name = resolve_profile_sysupgrade_image_name(selected_release, target, subtarget, profile)
    dir_url = f"https://downloads.openwrt.org/releases/{selected_release}/targets/{target}/{subtarget}"
    dest_path = download_and_verify(dir_url, image_name, IMAGE_DIR)
    LOG.info("Install image ready: %s", dest_path.resolve())
