import logging
from pathlib import Path

PROFILE_PACKAGE_GROUPS = {
    "rtl8152": [
        ("kmod-usb-net", ["kmod-usb-net"], True),
        ("kmod-usb-net-rtl8152", ["kmod-usb-net-rtl8152"], True),
    ],
    "asix_ax88179": [
        ("kmod-usb-net", ["kmod-usb-net"], True),
        ("kmod-usb-net-asix", ["kmod-usb-net-asix"], True),
        (
            "kmod-usb-net-ax88179",
            [
                "kmod-usb-net-asix-ax88179",
                "kmod-usb-net-ax88179_178a",
                "kmod-usb-net-ax88179",
            ],
            True,
        ),
    ],
    "cdc_ncm": [
        ("kmod-usb-net", ["kmod-usb-net"], True),
        ("kmod-usb-net-cdc-ncm", ["kmod-usb-net-cdc-ncm"], True),
    ],
    "cdc_ether": [
        ("kmod-usb-net", ["kmod-usb-net"], True),
        ("kmod-usb-net-cdc-ether", ["kmod-usb-net-cdc-ether"], True),
    ],
    "unknown": [
        ("kmod-usb-net", ["kmod-usb-net"], True),
    ],
}

PROFILE_CHOICES = sorted(PROFILE_PACKAGE_GROUPS.keys())

FAST_EXACT_PACKAGES = {
    "rtl8152": [
        "kmod-usb-net",
        "kmod-usb-net-rtl8152",
        "kmod-usb-net-cdc-ether",
        "kmod-usb-net-cdc-ncm",
        "kmod-crypto-sha256",
        "r8152-firmware",
    ],
}

LOG = logging.getLogger("openwrt_image_tool")
SSH_CONTROL_PATH = "/tmp/usb-net-rescue-%r@%h:%p"
PACKAGES_DIR = Path("packages")
LOGS_DIR = Path("logs")
UPGRADE_DIR = Path("upgrade")
IMAGE_DIR = Path("image")
BACKUP_DIR = Path("backup")
RESCUE_PACKAGES_DIR = Path("rescue_packages")
CONFIG_PATH = Path("config.yaml")
PROFILE_CATALOG_CACHE_TTL_SECONDS = 24 * 60 * 60
INDEX_CACHE_TTL_SECONDS = 15 * 60
