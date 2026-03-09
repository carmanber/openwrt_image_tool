import logging
from datetime import datetime

from .constants import CONFIG_PATH, LOG, LOGS_DIR


def yaml_scalar(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if text == "" or any(ch in text for ch in [":", "#", "\n", "\"", "'"]):
        return "\"" + text.replace("\\", "\\\\").replace("\"", "\\\"") + "\""
    return text


def to_yaml(data, indent=0):
    pad = " " * indent
    if isinstance(data, dict):
        lines = []
        for key, value in data.items():
            if isinstance(value, (dict, list)):
                lines.append(f"{pad}{key}:")
                lines.append(to_yaml(value, indent + 2))
            else:
                lines.append(f"{pad}{key}: {yaml_scalar(value)}")
        return "\n".join(lines)
    if isinstance(data, list):
        lines = []
        for value in data:
            if isinstance(value, (dict, list)):
                lines.append(f"{pad}-")
                lines.append(to_yaml(value, indent + 2))
            else:
                lines.append(f"{pad}- {yaml_scalar(value)}")
        return "\n".join(lines)
    return f"{pad}{yaml_scalar(data)}"


def write_config_yaml(data, path=CONFIG_PATH):
    path.write_text(to_yaml(data) + "\n", encoding="utf-8")
    LOG.info("Saved config to %s", path.resolve())


def configure_logging():
    LOGS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_file = LOGS_DIR / f"log-{stamp}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )
    LOG.info("Logging to %s", log_file.resolve())


def read_config_package_lists(path=CONFIG_PATH):
    if not path.exists():
        raise RuntimeError(
            f"Config file not found: {path}. "
            "Please run `openwrt_image_tool.py init --host <router>` first."
        )

    critical = []
    required = []
    section = None

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        if stripped == "critical:":
            section = "critical"
            continue
        if stripped == "required:":
            section = "required"
            continue
        if stripped.startswith("- "):
            package_name = stripped[2:].strip().strip('"')
            if not package_name:
                continue
            if section == "critical":
                critical.append(package_name)
            elif section == "required":
                required.append(package_name)

    return critical, required


def read_config_router_defaults(path=CONFIG_PATH):
    if not path.exists():
        raise RuntimeError(
            f"Config file not found: {path}. "
            "Please run `openwrt_image_tool.py init --host <router>` first."
        )

    router = {}
    in_router = False
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        if stripped == "router:":
            in_router = True
            continue
        if in_router and not line.startswith("  "):
            break
        if not in_router:
            continue
        if ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        router[key.strip()] = value.strip().strip('"').strip("'")

    return router
