import curses
from datetime import datetime

from ..helpers.config_io import write_config_yaml
from ..helpers.constants import CONFIG_PATH, LOG
from ..downloads import fetch_profiles_entries_from_downloads
from ..router import (
    collect_installed_package_details,
    collect_router_info,
)


class UserCancelled(Exception):
    pass


def run_single_select_screen(title, items):
    def _ui(stdscr):
        curses.curs_set(0)
        idx = 0
        sort_desc = False
        filter_term = ""
        while True:
            ordered = sorted(items, reverse=sort_desc)
            if filter_term:
                current = [item for item in ordered if filter_term.lower() in item.lower()]
            else:
                current = ordered

            idx = max(0, min(idx, len(current) - 1 if current else 0))
            stdscr.erase()
            height, width = stdscr.getmaxyx()
            stdscr.addstr(0, 0, title[: width - 1])
            sort_label = "Z-A" if sort_desc else "A-Z"
            stdscr.addstr(1, 0, f"UP/DOWN move | ENTER select | b back | / search | s sort({sort_label}) | q cancel"[: width - 1])
            stdscr.addstr(2, 0, f"Filter: {filter_term}"[: width - 1])

            start = max(0, idx - (height - 5) // 2)
            end = min(len(current), start + height - 4)
            for i in range(start, end):
                prefix = ">" if i == idx else " "
                stdscr.addstr(i - start + 4, 0, f"{prefix} {current[i]}"[: width - 1])
            if not current:
                stdscr.addstr(4, 0, "<no match>"[: width - 1])
            stdscr.refresh()
            key = stdscr.getch()
            if key in (ord("q"), 27):
                return None
            if key in (ord("b"), curses.KEY_BACKSPACE, 127):
                return "__back__"
            if key in (curses.KEY_UP, ord("k")):
                if current:
                    idx = max(0, idx - 1)
            elif key in (curses.KEY_DOWN, ord("j")):
                if current:
                    idx = min(len(current) - 1, idx + 1)
            elif key == ord("s"):
                sort_desc = not sort_desc
                idx = 0
            elif key == ord("/"):
                curses.echo()
                stdscr.addstr(height - 1, 0, "Search: ")
                stdscr.clrtoeol()
                filter_term = stdscr.getstr(height - 1, 8).decode(errors="ignore").strip()
                curses.noecho()
                idx = 0
            elif key in (10, 13):
                if current:
                    return current[idx]

    return curses.wrapper(_ui)


def choose_router_profile(entries):
    vendors = sorted({entry["vendor"] for entry in entries})
    while True:
        chosen_vendor = run_single_select_screen("Select vendor", vendors)
        if not chosen_vendor:
            raise UserCancelled()
        if chosen_vendor == "__back__":
            continue

        by_vendor = [entry for entry in entries if entry["vendor"] == chosen_vendor]
        models = sorted({entry["model"] for entry in by_vendor})
        while True:
            chosen_model = run_single_select_screen(f"Vendor: {chosen_vendor} | Select model", models)
            if not chosen_model:
                raise UserCancelled()
            if chosen_model == "__back__":
                break

            by_model = [entry for entry in by_vendor if entry["model"] == chosen_model]
            devices = sorted({entry["device"] for entry in by_model})
            while True:
                chosen_device = run_single_select_screen(
                    f"Vendor: {chosen_vendor} | Model: {chosen_model} | Select device",
                    devices,
                )
                if not chosen_device:
                    raise UserCancelled()
                if chosen_device == "__back__":
                    break

                selected = next(entry for entry in by_model if entry["device"] == chosen_device)
                LOG.info(
                    "Selected router: %s / %s / %s -> profile=%s",
                    selected["vendor"],
                    selected["model"],
                    selected["device"],
                    selected["profile"],
                )
                return selected


def apply_status_closure(statuses, dep_map, source_state):
    queue = [name for name, state in statuses.items() if state == source_state]
    seen = set(queue)
    while queue:
        package_name = queue.pop(0)
        for dep in dep_map.get(package_name, []):
            current = statuses.get(dep)
            if source_state == "critical":
                if current != "critical":
                    statuses[dep] = "critical"
            elif source_state == "required":
                if current == "":
                    statuses[dep] = "required"
            if dep not in seen:
                seen.add(dep)
                queue.append(dep)


def apply_critical_closure(statuses, dep_map):
    apply_status_closure(statuses, dep_map, "critical")


def apply_required_closure(statuses, dep_map):
    apply_status_closure(statuses, dep_map, "required")


def run_package_selection_screen(installed, dep_map, dep_count):
    statuses = {name: "" for name in installed}

    def sort_list(mode):
        if mode == "alpha":
            return sorted(installed)
        return sorted(installed, key=lambda package_name: (-dep_count.get(package_name, 0), package_name))

    def _ui(stdscr):
        curses.curs_set(0)
        sort_mode = "deps"
        filter_term = ""
        cursor = 0

        while True:
            full = sort_list(sort_mode)
            if filter_term:
                current = [pkg for pkg in full if filter_term.lower() in pkg.lower()]
            else:
                current = full
            if not current:
                current = ["<no package matches filter>"]
            cursor = max(0, min(cursor, len(current) - 1))

            stdscr.erase()
            height, width = stdscr.getmaxyx()
            stdscr.addstr(0, 0, f"Package Selection | sort={sort_mode} | filter={filter_term}"[: width - 1])
            stdscr.addstr(
                1,
                0,
                "UP/DOWN move | space cycle | x critical | o required | / filter | s sort | ENTER save | q cancel"[: width - 1],
            )

            start = max(0, cursor - (height - 4) // 2)
            end = min(len(current), start + height - 3)
            for i in range(start, end):
                pkg = current[i]
                marker = " "
                if pkg in statuses:
                    marker = "X" if statuses[pkg] == "critical" else ("O" if statuses[pkg] == "required" else " ")
                pointer = ">" if i == cursor else " "
                depn = dep_count.get(pkg, 0)
                line = f"{pointer} [{marker}] {pkg} (deps={depn})"
                stdscr.addstr(i - start + 3, 0, line[: width - 1])
            stdscr.refresh()

            key = stdscr.getch()
            if key in (ord("q"), 27):
                return None
            if key in (curses.KEY_UP, ord("k")):
                cursor = max(0, cursor - 1)
            elif key in (curses.KEY_DOWN, ord("j")):
                cursor = min(len(current) - 1, cursor + 1)
            elif key == ord("s"):
                sort_mode = "alpha" if sort_mode == "deps" else "deps"
            elif key == ord("/"):
                curses.echo()
                stdscr.addstr(height - 1, 0, "Filter: ")
                stdscr.clrtoeol()
                filter_term = stdscr.getstr(height - 1, 8).decode(errors="ignore").strip()
                curses.noecho()
                cursor = 0
            elif key == ord("x"):
                pkg = current[cursor]
                if pkg in statuses:
                    statuses[pkg] = "critical"
                    apply_critical_closure(statuses, dep_map)
            elif key == ord("o"):
                pkg = current[cursor]
                if pkg in statuses and statuses[pkg] != "critical":
                    statuses[pkg] = "required"
                    apply_required_closure(statuses, dep_map)
            elif key == ord(" "):
                pkg = current[cursor]
                if pkg in statuses:
                    state = statuses[pkg]
                    if state == "":
                        statuses[pkg] = "required"
                        apply_required_closure(statuses, dep_map)
                    elif state == "required":
                        statuses[pkg] = "critical"
                        apply_critical_closure(statuses, dep_map)
                    else:
                        statuses[pkg] = ""
            elif key in (10, 13):
                return statuses

    result = curses.wrapper(_ui)
    if result is None:
        raise UserCancelled()
    return result


def run_init(args):
    entries = fetch_profiles_entries_from_downloads()
    selected_router = choose_router_profile(entries)
    router_info = collect_router_info(args.host, args.user, forced_profile=None)

    router_release = str(router_info.get("release", "")).strip()
    router_target = str(router_info.get("target", "")).strip()
    if router_target and "/" in router_target:
        target_value, subtarget_value = router_target.split("/", 1)
    else:
        target_value = selected_router["target"]
        subtarget_value = selected_router["subtarget"]

    only_user_installed = False
    if args.init_show_default:
        LOG.info("Init configured to show default image packages.")
    else:
        only_user_installed = True
        LOG.info("Init filtering enabled: showing user-installed packages from opkg status.")

    LOG.info("Reading installed packages from router...")
    installed, dep_map, dep_count = collect_installed_package_details(
        args.host,
        args.user,
        only_user_installed=only_user_installed,
    )
    if only_user_installed and not installed:
        LOG.warning("No user-installed packages detected from opkg status; showing all installed packages.")
        installed, dep_map, dep_count = collect_installed_package_details(
            args.host,
            args.user,
            only_user_installed=False,
        )
    statuses = run_package_selection_screen(installed, dep_map, dep_count)
    apply_required_closure(statuses, dep_map)
    apply_critical_closure(statuses, dep_map)

    critical = sorted([pkg for pkg, state in statuses.items() if state == "critical"])
    required = sorted([pkg for pkg, state in statuses.items() if state == "required"])

    config = {
        "router": {
            "host": args.host,
            "user": args.user,
            "vendor": selected_router["vendor"],
            "model": selected_router["model"],
            "device": selected_router["device"],
            "version": router_release,
            "profile": selected_router["profile"],
            "release": router_release,
            "target": target_value,
            "subtarget": subtarget_value,
        },
        "packages": {
            "critical": critical,
            "required": required,
        },
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    write_config_yaml(config, CONFIG_PATH)
    LOG.info("Init completed: %d critical, %d required.", len(critical), len(required))
