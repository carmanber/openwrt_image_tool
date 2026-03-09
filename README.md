# openwrt-image-tool

CLI toolkit to manage OpenWrt recovery/upgrade workflows from your laptop.

Current release target: `v1.0.0-beta.1`.

## Features

- `init`: interactive setup (router profile + package classification)
- `rescue`: install critical USB/network packages on router
- `backup`: create router backup and prepare local rescue package cache
- `restore`: restore a local backup to router and optionally run rescue
- `upgrade`: download/verify sysupgrade + ImageBuilder and build custom image
- `install`: interactive sysupgrade image downloader

## Project layout

- `openwrt_image_tool/main`: CLI parser and main dispatch
- `openwrt_image_tool/commands`: command implementations
- `openwrt_image_tool/router`: SSH/SCP transport and router metadata/package helpers
- `openwrt_image_tool/downloads`: OpenWrt downloads/index/profile logic
- `openwrt_image_tool/ui`: curses-based init UI
- `openwrt_image_tool/helpers`: constants, logging, config I/O

## Requirements

- Python 3.10+
- OpenSSH client (`ssh`, `scp`)
- For image build on `upgrade`: Linux host with `make` and `tar`

## Quick start

```bash
python3 openwrt_image_tool.py init --host openwrt
python3 openwrt_image_tool.py rescue
```

## Command examples

```bash
# Rescue using detected USB profile (fast mode by default)
python3 openwrt_image_tool.py rescue --host openwrt

# Rescue and then install config-required packages online
python3 openwrt_image_tool.py rescue --install-required

# Create backup + prepare local rescue packages
python3 openwrt_image_tool.py backup

# Restore backup (interactive selection)
python3 openwrt_image_tool.py restore

# Build custom upgrade image from config package set
python3 openwrt_image_tool.py upgrade

# Download a sysupgrade image interactively
python3 openwrt_image_tool.py install
```

## Runtime folders (generated)

- `logs/`: timestamped logs
- `backup/`: downloaded backup archives
- `rescue_packages/`: cached rescue `.ipk` files
- `packages/`: downloaded indexes/ImageBuilder/cache
- `upgrade/`: generated custom sysupgrade image
- `image/`: downloaded sysupgrade images

## Configuration

`init` writes local `config.yaml` at repo root. It stores:

- router defaults (`host`, `user`, `profile`, `release`, `target`, `subtarget`)
- package categories:
  - `critical`: used by rescue/backup prepare
  - `required`: optional online install stage (`--install-required`)

Most commands read defaults from this file; CLI flags still override values.

## Notes

- This tool does not flash firmware automatically.
- `restore` uses `sysupgrade -r` and waits for router reconnect.
- All destructive actions require explicit operator confirmation in the UI/CLI.

## License

MIT. See `LICENSE`.
