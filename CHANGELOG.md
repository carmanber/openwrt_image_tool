# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0-beta.1] - 2026-03-09

### Added
- Added `LICENSE` (MIT).
- Added `README.md` with usage, command overview, project layout, and runtime folders.
- Added `CHANGELOG.md`.
- Added `restore` command flow for interactive backup selection (`*.tar.gz` and `*.tar`), upload, confirm, restore, wait-online, and optional rescue run.
- Added `install` command flow for interactive profile selection and sysupgrade image download into `image/`.
- Added per-domain module split:
  - `openwrt_image_tool/main`
  - `openwrt_image_tool/commands`
  - `openwrt_image_tool/downloads`
  - `openwrt_image_tool/router`
  - `openwrt_image_tool/ui`
  - `openwrt_image_tool/helpers`

### Changed
- Refactored command orchestration into dedicated command modules:
  - `command_backup.py`
  - `command_rescue.py`
  - `command_restore.py`
  - `command_install.py`
  - `command_upgrade.py`
  - shared logic in `command_common.py`
- Refactored downloads into focused modules:
  - `artifacts.py` (release/imagebuilder/hash download logic)
  - `indexes.py` (package index parsing, dependency resolution, cache)
  - `catalog.py` (profile discovery and sysupgrade profile helpers)
- Refactored router logic into focused modules:
  - `transport.py` (ssh/scp/ping/wait operations)
  - `metadata.py` (router info, USB family detection, backup metadata)
  - `packages.py` (opkg/status/package helper logic)
- Reorganized package layout while preserving CLI behavior and entrypoint compatibility.
- Improved `.gitignore` for Python caches, local runtime artifacts, and local config.

### Fixed
- Fixed restore backup discovery to include both `.tar.gz` and `.tar` files.
- Fixed command wiring after module split by preserving compatibility imports/wrappers where needed.

### Notes
- Existing behavior for command flags and flow was preserved during refactors.
