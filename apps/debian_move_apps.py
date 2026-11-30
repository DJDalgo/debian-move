#!/usr/bin/python3
"""Inventory Windows registry apps and apply a reviewed Debian package plan."""

import argparse
import json
import os
import platform
import re
import stat
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

SCHEMA_VERSION = 1
MAX_HIVE_BYTES = 512 * 1024 * 1024
MAX_PLAN_BYTES = 8 * 1024 * 1024
MAX_VALUE_BYTES = 4096
UNINSTALL = ("Microsoft", "Windows", "CurrentVersion", "Uninstall")
WINDOWS_KEYS = (
    ("system", UNINSTALL),
    ("system_32bit", ("WOW6432Node", *UNINSTALL)),
)
USER_KEYS = (
    ("user", ("Software", *UNINSTALL)),
    ("user_32bit", ("Software", "WOW6432Node", *UNINSTALL)),
)


@dataclass(frozen=True)
class Application:
    name: str
    version: str | None
    publisher: str | None
    scope: str


@dataclass(frozen=True)
class Recommendation:
    name: str
    package: str
    match: str
    details: str | None = None


CATALOG = (
    (r"mozilla firefox(?: esr)?(?: [\d.]+)?(?: \([^()]+\))?",
     Recommendation("Firefox ESR", "firefox-esr", "native", "Debian's extended-support release.")),
    (r"google chrome|microsoft edge",
     Recommendation("Chromium", "chromium", "alternative")),
    (r"vlc media player(?: [\d.]+)?",
     Recommendation("VLC", "vlc", "native")),
    (r"gimp(?: [\d.]+)?",
     Recommendation("GIMP", "gimp", "native")),
    (r"inkscape(?: [\d.]+)?",
     Recommendation("Inkscape", "inkscape", "native")),
    (r"libreoffice(?: [\d.]+)?(?: \([^()]+\))?",
     Recommendation("LibreOffice", "libreoffice", "native")),
    (r"microsoft (?:office|365)(?: [\w .&+-]+)?",
     Recommendation("LibreOffice", "libreoffice", "alternative",
                    "Check important files and macros for compatibility.")),
    (r"audacity(?: [\d.]+)?",
     Recommendation("Audacity", "audacity", "native")),
    (r"filezilla(?: client)?(?: [\d.]+)?",
     Recommendation("FileZilla", "filezilla", "native")),
    (r"obs studio(?: [\d.]+)?(?: \([^()]+\))?",
     Recommendation("OBS Studio", "obs-studio", "native")),
    (r"7-zip(?: [\d.]+)?(?: \([^()]+\))?",
     Recommendation("7-Zip", "7zip", "native", "Debian packages the command-line tools.")),
    (r"notepad\+\+(?: \([^()]+\))?",
     Recommendation("Geany", "geany", "alternative")),
    (r"sumatrapdf(?: [\d.]+)?",
     Recommendation("Document Viewer", "evince", "alternative")),
)
ALLOWED_PACKAGES = frozenset(item.package for _, item in CATALOG)


class AppError(Exception):
    pass


def clean_text(value):
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if not isinstance(value, str):
        return None
    value = " ".join("".join(c for c in value if c.isprintable()).split())
    return value[:256] or None


def recommendation_for(name):
    normalized = clean_text(name)
    if normalized is not None:
        for pattern, option in CATALOG:
            if re.fullmatch(pattern, normalized.casefold()):
                return option
    return None


def find_node(hive, path):
    node = hive.root()
    for part in path:
        node = hive.node_get_child(node, part)
        if not node:
            break
    return node


def value_as(hive, handle, types, reader):
    if not handle:
        return None
    data_type, length = hive.value_type(handle)
    if data_type not in types or length > MAX_VALUE_BYTES:
        return None
    return reader(handle)


def read_apps(hive, paths):
    applications = []
    for scope, path in paths:
        root = find_node(hive, path)
        if not root:
            continue
        for node in hive.node_children(root):
            fields = {
                hive.value_key(handle).casefold(): handle for handle in hive.node_values(node)
            }
            if value_as(hive, fields.get("systemcomponent"), (4,), hive.value_dword) == 1:
                continue
            if "parentkeyname" in fields:
                continue
            release = value_as(hive, fields.get("releasetype"), (1, 2), hive.value_string)
            if (clean_text(release) or "").casefold() in {
                "update", "security update", "hotfix", "update rollup",
            }:
                continue
            name = clean_text(value_as(hive, fields.get("displayname"), (1, 2), hive.value_string))
            if name:
                version = value_as(hive, fields.get("displayversion"), (1, 2), hive.value_string)
                publisher = value_as(hive, fields.get("publisher"), (1, 2), hive.value_string)
                applications.append(Application(name, clean_text(version), clean_text(publisher), scope))
    return applications


def open_hive_descriptor(opened):
    if sys.platform != "linux":
        raise AppError("Registry discovery requires Linux and the Debian python3-hivex package.")
    if os.geteuid() == 0:
        raise AppError("Read registry hives as a regular user with access to the files.")
    try:
        import hivex
    except ImportError as error:
        raise AppError("Install the python3-hivex package to read Windows registry hives.") from error

    class ReadOnlyHive(hivex.Hivex):
        # Debian's binding leaves _o unset when opening a malformed hive fails.
        def __del__(self):
            if hasattr(self, "_o"):
                super().__del__()

    metadata = os.fstat(opened.fileno())
    if not stat.S_ISREG(metadata.st_mode) or not 0 < metadata.st_size <= MAX_HIVE_BYTES:
        raise AppError("Select a nonempty regular hive file of at most 512 MiB.")
    return ReadOnlyHive(f"/proc/self/fd/{opened.fileno()}", write=False)


def inspect_hive(path, keys):
    if sys.platform != "linux":
        raise AppError("Registry discovery requires Linux and the Debian python3-hivex package.")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as opened:
            return read_apps(open_hive_descriptor(opened), keys)
    except (OSError, RuntimeError, UnicodeError, ValueError) as error:
        raise AppError("Could not read the selected Windows registry hive.") from error


def build_plan(applications, source):
    records = []
    packages = set()
    ordered = sorted(
        set(applications), key=lambda app: (app.name.casefold(), app.name, app.scope,
                                            app.version or "", app.publisher or "")
    )
    for app in ordered:
        recommendation = recommendation_for(app.name)
        record = asdict(app)
        record["recommendation"] = asdict(recommendation) if recommendation else None
        records.append(record)
        if recommendation:
            packages.add(recommendation.package)
    return {
        "schema_version": SCHEMA_VERSION,
        "source": source,
        "applications": records,
        "packages": sorted(packages),
    }


def print_plan(plan):
    print("Synthetic example" if plan["source"] == "fixture" else "Windows app inventory")
    if not plan["applications"]:
        print("No apps were found in the supported uninstall keys.")
    for app in plan["applications"]:
        option = app["recommendation"]
        print(f"{app['name']} ({app['scope']})")
        if option:
            print(f"  {option['match'].title()} — {option['name']} ({option['package']})")
            if option["details"]:
                print(f"  {option['details']}")
        else:
            print("  No match in the current catalog.")


def load_packages(path, choices, apply):
    try:
        if not path.is_file():
            raise AppError("Select a regular app plan file.")
        with path.open("rb") as opened:
            payload = opened.read(MAX_PLAN_BYTES + 1)
        if len(payload) > MAX_PLAN_BYTES:
            raise AppError("The app plan exceeds the 8 MiB limit.")
        plan = json.loads(payload)
    except (OSError, ValueError, RecursionError) as error:
        raise AppError("Could not read the app plan.") from error
    if (
        not isinstance(plan, dict)
        or type(plan.get("schema_version")) is not int
        or plan["schema_version"] != SCHEMA_VERSION
        or plan.get("source") not in ("fixture", "windows_registry")
        or not isinstance(plan.get("packages"), list)
        or any(not isinstance(item, str) or item not in ALLOWED_PACKAGES for item in plan["packages"])
    ):
        raise AppError("The plan has an unsupported schema or contains a package outside the catalog.")
    if apply and plan["source"] != "windows_registry":
        raise AppError("Test plans can only be simulated. Generate a Windows registry plan to install apps.")
    available = set(plan["packages"])
    selected = set(choices) if choices else available
    if not selected or not selected <= available:
        raise AppError("Select at least one package listed in the reviewed plan.")
    return sorted(selected)


def run_apt(packages, apply):
    if not packages or any(package not in ALLOWED_PACKAGES for package in packages):
        raise AppError("Only the reviewed catalog packages can be sent to APT.")
    if sys.platform != "linux":
        raise AppError("Package installation and simulation require Debian 13.")
    try:
        release = platform.freedesktop_os_release()
    except OSError as error:
        raise AppError("Could not verify the Debian release.") from error
    if release.get("ID") != "debian" or release.get("VERSION_CODENAME") != "trixie":
        raise AppError("This package catalog targets Debian 13 (trixie).")
    command = ["/usr/bin/apt-get", "--no-remove", "--no-install-recommends"]
    command.append("--assume-yes" if apply else "--simulate")
    if apply and os.geteuid() != 0:
        command.insert(0, "/usr/bin/sudo")
    print(f"{'Installing' if apply else 'Simulating'}: {', '.join(packages)}", flush=True)
    try:
        return subprocess.run([*command, "install", "--", *packages], check=False).returncode
    except OSError as error:
        raise AppError("Could not start APT. For an actual install, use a Debian administrator account.") from error


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    scan = subparsers.add_parser("scan", help="Inventory apps and suggest Debian packages")
    scan.add_argument("--software", type=Path, help="Path to an offline Windows SOFTWARE hive")
    scan.add_argument("--user-hive", type=Path, help="Optional NTUSER.DAT for one authorised profile")
    scan.add_argument("--json", action="store_true", help="Print a versioned package plan")
    install = subparsers.add_parser("install", help="Simulate or apply a reviewed app plan")
    install.add_argument("--plan", required=True, type=Path, help="Plan generated by scan --json")
    install.add_argument("--package", action="append", default=[], help="Select a package from the plan")
    install.add_argument("--apply", action="store_true", help="Install selected packages after reviewing the plan")
    args = parser.parse_args(argv)

    try:
        if args.command == "install":
            packages = load_packages(args.plan, args.package, args.apply)
            return run_apt(packages, args.apply)
        if args.user_hive and not args.software:
            parser.error("--user-hive requires --software")
        if args.software:
            apps = inspect_hive(args.software, WINDOWS_KEYS)
            if args.user_hive:
                apps.extend(inspect_hive(args.user_hive, USER_KEYS))
            plan = build_plan(apps, "windows_registry")
        else:
            plan = build_plan([
                Application("7-Zip 25.01 (x64 edition)", "25.01", "Igor Pavlov", "system"),
                Application("Notepad++ (64-bit x64)", None, None, "user"),
                Application("Unmapped sample application", None, None, "system"),
            ], "fixture")
        if args.json:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
        else:
            print_plan(plan)
        return 0
    except AppError as error:
        print(error, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
