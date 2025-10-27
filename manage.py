#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Sequence

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
UI_DIR = ROOT / "ui"

BACKEND_STAMP = VENV_DIR / ".pip-installed"
UI_STAMP = UI_DIR / ".pnpm-installed"
UI_BUILD_STAMP = UI_DIR / ".build-stamp"

PYPROJECT_FILES = [ROOT / "requirements.txt"]
UI_STATIC_FILES = [
    UI_DIR / "package.json",
    UI_DIR / "pnpm-lock.yaml",
    UI_DIR / "pnpm-workspace.yaml",
    UI_DIR / "svelte.config.js",
    UI_DIR / "svelte.config.ts",
    UI_DIR / "vite.config.ts",
    UI_DIR / "tsconfig.json",
    UI_DIR / "eslint.config.js",
]
UI_SOURCE_DIRS = [UI_DIR / "src", UI_DIR / "static"]


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "bootstrap":
            bootstrap()
        elif args.command == "build":
            build(force=args.force)
        elif args.command == "launch":
            launch()
        elif args.command == "dev":
            dev()
        elif args.command == "rebuild-ui":
            rebuild_ui()
        elif args.command == "clean":
            clean()
        elif args.command == "clean-profile":
            clean_profile()
        else:
            parser.print_help()
            return 1
        return 0
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return 130


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Cross-platform helper for bootstrapping and running Gemini Browser."
    )
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("bootstrap", help="Install backend and UI dependencies.")

    build_parser = subparsers.add_parser("build", help="Ensure the UI bundle is up to date.")
    build_parser.add_argument(
        "--force",
        action="store_true",
        help="Force a UI rebuild even if sources appear unchanged.",
    )

    subparsers.add_parser("launch", help="Bootstrap, build, then start Uvicorn.")
    subparsers.add_parser("dev", help="Bootstraps dependencies and starts Uvicorn with --reload.")
    subparsers.add_parser("rebuild-ui", help="Force a fresh pnpm build of the Svelte UI bundle.")
    subparsers.add_parser("clean", help="Remove virtualenv, build cache, and compiled UI assets.")
    subparsers.add_parser("clean-profile", help="Delete the persisted Chromium user profile.")
    return parser


def bootstrap() -> None:
    ensure_backend_deps()
    ensure_ui_deps()


def build(*, force: bool) -> None:
    bootstrap()
    build_ui(force=force)


def launch() -> None:
    bootstrap()
    build_ui(force=False)
    run_uvicorn(reload=False)


def dev() -> None:
    bootstrap()
    run_uvicorn(reload=True)


def rebuild_ui() -> None:
    ensure_ui_deps()
    build_ui(force=True)


def clean() -> None:
    if VENV_DIR.exists():
        print(f"Removing virtual environment at {VENV_DIR}")
        shutil.rmtree(VENV_DIR, ignore_errors=True)
    for stamp in (BACKEND_STAMP, UI_STAMP, UI_BUILD_STAMP):
        if stamp.exists():
            stamp.unlink(missing_ok=True)
    build_dir = UI_DIR / "build"
    if build_dir.exists():
        print(f"Removing UI build directory {build_dir}")
        shutil.rmtree(build_dir, ignore_errors=True)


def clean_profile() -> None:
    try:
        from app.config import get_config
    except ModuleNotFoundError:
        print(
            "Unable to locate application configuration (missing dependency?). "
            "Install requirements first or activate the virtualenv."
        )
        return

    profile_dir = get_config().browser.user_data_dir
    if profile_dir.exists():
        print(f"Removing browser profile at {profile_dir}")
        shutil.rmtree(profile_dir, ignore_errors=True)
    else:
        print(f"No profile directory found at {profile_dir}; nothing to clean.")


def ensure_backend_deps() -> None:
    requirements = ROOT / "requirements.txt"
    if not requirements.exists():
        raise RuntimeError("requirements.txt is missing; cannot install backend dependencies.")

    if not VENV_DIR.exists():
        create_virtualenv()

    needs_install = not BACKEND_STAMP.exists() or stamp_outdated(BACKEND_STAMP, [requirements])
    if needs_install:
        venv_python = get_venv_python()
        run_command([venv_python, "-m", "pip", "install", "--upgrade", "pip"], cwd=ROOT)
        run_command([venv_python, "-m", "pip", "install", "-r", str(requirements)], cwd=ROOT)
        BACKEND_STAMP.touch()
    else:
        print("Backend dependencies already satisfied.")


def ensure_ui_deps() -> None:
    ui_package = UI_DIR / "package.json"
    if not ui_package.exists():
        raise RuntimeError("ui/package.json is missing; cannot install UI dependencies.")

    if not pnpm_available():
        raise RuntimeError(
            "pnpm was not found on PATH. Install pnpm (https://pnpm.io/installation) and try again."
        )

    needs_install = not UI_STAMP.exists() or stamp_outdated(
        UI_STAMP, [UI_DIR / "pnpm-lock.yaml", UI_DIR / "package.json"]
    )

    if needs_install:
        run_command(["pnpm", "install", "--frozen-lockfile"], cwd=UI_DIR)
        UI_STAMP.touch()
    else:
        print("UI dependencies already satisfied.")


def build_ui(*, force: bool) -> None:
    if force or ui_sources_newer_than_stamp():
        print("Building Svelte UI bundle...")
        run_command(["pnpm", "run", "build"], cwd=UI_DIR)
        UI_BUILD_STAMP.touch()
    else:
        print("UI build artifacts are up to date.")


def run_uvicorn(*, reload: bool) -> None:
    venv_python = get_venv_python()
    cmd = [venv_python, "-m", "uvicorn", "app.main:app"]
    if reload:
        cmd.append("--reload")
    run_command(cmd, cwd=ROOT, passthrough=True)


def stamp_outdated(stamp_path: Path, watched_files: Iterable[Path]) -> bool:
    if not stamp_path.exists():
        return True
    stamp_mtime = stamp_path.stat().st_mtime
    for file_path in watched_files:
        if file_path.exists() and file_path.stat().st_mtime > stamp_mtime:
            return True
    return False


def ui_sources_newer_than_stamp() -> bool:
    if not UI_BUILD_STAMP.exists():
        return True
    stamp_mtime = UI_BUILD_STAMP.stat().st_mtime
    for path in iter_ui_sources():
        try:
            if path.stat().st_mtime > stamp_mtime:
                return True
        except FileNotFoundError:
            return True
    return False


def iter_ui_sources() -> Iterable[Path]:
    for static_path in UI_STATIC_FILES:
        if static_path.exists():
            yield static_path
    for directory in UI_SOURCE_DIRS:
        if directory.exists():
            for path in directory.rglob("*"):
                if path.is_file():
                    yield path


def get_venv_python() -> str:
    if os.name == "nt":
        python_path = VENV_DIR / "Scripts" / "python.exe"
    else:
        python_path = VENV_DIR / "bin" / "python"
    if not python_path.exists():
        raise RuntimeError(f"{python_path} is missing; run 'python manage.py bootstrap' to recreate the venv.")
    return str(python_path)


def create_virtualenv() -> None:
    print(f"Creating virtual environment at {VENV_DIR}")
    run_command([sys.executable, "-m", "venv", str(VENV_DIR)], cwd=ROOT)


def pnpm_available() -> bool:
    return shutil.which("pnpm") is not None


def run_command(
    cmd: Sequence[str | Path],
    *,
    cwd: Path,
    passthrough: bool = False,
) -> None:
    display = " ".join(str(part) for part in cmd)
    print(f"> {display}")
    if passthrough:
        subprocess.run(list(map(str, cmd)), cwd=str(cwd), check=True)
    else:
        subprocess.run(list(map(str, cmd)), cwd=str(cwd), check=True)


if __name__ == "__main__":
    sys.exit(main())
