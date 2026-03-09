import platform
import shutil
import subprocess

from ..helpers.config_io import read_config_package_lists
from ..helpers.constants import LOG, PACKAGES_DIR, UPGRADE_DIR
from ..downloads import collect_indexes_from_feed_map
from ..router import collect_feed_urls


def package_groups_from_config(include_required=True):
    critical_packages, required_packages = read_config_package_lists()
    source_packages = list(critical_packages)
    if include_required:
        source_packages.extend(required_packages)

    package_roots = []
    for package_name in source_packages:
        if package_name not in package_roots:
            package_roots.append(package_name)
    if not package_roots:
        raise RuntimeError(
            "No package roots found in config.yaml. "
            "Please run `openwrt_image_tool.py init --host <router>`."
        )
    return [(package_name, [package_name], True) for package_name in package_roots]


def build_custom_sysupgrade_image(imagebuilder_archive, target, subtarget, profile, package_names):
    host_os = platform.system().lower()
    if host_os != "linux":
        raise RuntimeError(
            "Custom image build with OpenWrt ImageBuilder requires a Linux host. "
            f"Current host is '{platform.system()}'. "
            "Use a Linux VM/container, or run upgrade with --skip-build to only download/verify artifacts."
        )

    archive_name = imagebuilder_archive.name
    for extension in (".tar.xz", ".tar.zst", ".tar.gz", ".tar"):
        if archive_name.endswith(extension):
            archive_name = archive_name[: -len(extension)]
            break
    imagebuilder_dir = PACKAGES_DIR / archive_name

    if not imagebuilder_dir.exists():
        LOG.info("Extracting ImageBuilder archive: %s", imagebuilder_archive)
        subprocess.run(["tar", "-xf", str(imagebuilder_archive), "-C", str(PACKAGES_DIR)], check=True)
    if not imagebuilder_dir.exists():
        raise RuntimeError(f"Could not find extracted ImageBuilder directory: {imagebuilder_dir}")

    packages_arg = " ".join(package_names)
    LOG.info("Building custom sysupgrade image with %d packages from config.", len(package_names))
    subprocess.run(
        ["make", "image", f"PROFILE={profile}", f"PACKAGES={packages_arg}"],
        cwd=imagebuilder_dir,
        check=True,
    )

    output_dir = imagebuilder_dir / "bin" / "targets" / target / subtarget
    if not output_dir.exists():
        raise RuntimeError(f"ImageBuilder output directory not found: {output_dir}")

    candidates = sorted(output_dir.glob(f"*{profile}*sysupgrade*.img.gz"))
    if not candidates:
        candidates = sorted(output_dir.glob("*sysupgrade*.img.gz"))
    if not candidates:
        raise RuntimeError(f"No sysupgrade image produced in {output_dir}")

    source_image = candidates[-1]
    destination_image = UPGRADE_DIR / "openwrt-custom-sysupgrade.img.gz"
    shutil.copy2(source_image, destination_image)
    LOG.info("Custom sysupgrade image ready: %s", destination_image.resolve())
    return destination_image


def collect_indexes(host, user, info):
    feed_urls = collect_feed_urls(host, user)
    return collect_indexes_from_feed_map(feed_urls, info, "router mode")


def prompt_yes_explicit(question):
    answer = input(question).strip()
    return answer == "Y"
