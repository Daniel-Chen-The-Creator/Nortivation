"""Build native installers from a clean checkout. Run with the target OS and CPU."""

import io
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from importlib import metadata
from pathlib import Path

import resvg_py
from launcher import VERSION
from PIL import Image
from registration import write_registration

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build" / "desktop"
DIST = ROOT / "dist"
RELEASE = ROOT / "release"
APP = "Nortivation"
BUNDLE = DIST / f"{APP}.app"
IDENTIFIER = "ca.nortivation.planner"
ARM = platform.machine().lower() in {"arm64", "aarch64"}


def run(*args):
    subprocess.run([str(arg) for arg in args], cwd=ROOT, check=True)


def assets():
    """Use the existing vector mark as the native icon on both platforms."""
    svg = ROOT / "nortivation/web/mark.svg"
    png = resvg_py.svg_to_bytes(svg_path=str(svg), width=1024, height=1024)
    logo = Image.open(io.BytesIO(png)).convert("RGBA")
    logo.resize((40, 40), Image.Resampling.LANCZOS).save(BUILD / "desktop-icon.png")
    logo.save(
        BUILD / "Nortivation.ico",
        sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)],
    )
    logo.save(BUILD / "Nortivation.icns")


def notices():
    """Carry the runtime's license and the dependency notices distributed in wheels."""
    file = BUILD / "ThirdPartyNotices.txt"
    with file.open("w", encoding="utf-8") as out:
        for path in (ROOT / "LICENSE", ROOT / "nortivation/web/Inter-LICENSE.txt"):
            out.write(path.read_text(encoding="utf-8") + "\n\n")
        std = Path(sysconfig.get_path("stdlib"))
        for path in (
            std / "LICENSE.txt",
            std.parent / "LICENSE.txt",
            Path(sys.base_prefix) / "LICENSE.txt",
        ):
            if path.is_file():
                out.write(f"Python {platform.python_version()}\n")
                out.write(path.read_text(encoding="utf-8", errors="replace") + "\n\n")
                break
        else:
            raise FileNotFoundError("Use a Python distribution containing LICENSE.txt.")
        for d in sorted(metadata.distributions(), key=lambda d: d.metadata["Name"]):
            if d.metadata["Name"].lower() in {"pip", "ruff", "reportlab", "resvg_py"}:
                continue
            for resource in sorted(d.files or []):
                if not any(
                    p.lower().startswith(("license", "licence", "notice", "copying"))
                    for p in resource.parts
                ):
                    continue
                path = Path(d.locate_file(resource))
                if path.is_file() and path.suffix.lower() not in {
                    ".pyc",
                    ".py",
                    ".so",
                    ".dll",
                    ".pyd",
                }:
                    out.write(f"\n{d.metadata['Name']} {d.version} / {path.name}\n")
                    out.write(path.read_text(encoding="utf-8", errors="replace") + "\n")


def flow_runtime():
    """Package the official Playwright driver, not a browser or a user profile."""
    package = metadata.distribution("playwright")
    base = Path("playwright/driver")
    node = base / ("node.exe" if os.name == "nt" else "node")
    yield "--add-binary", package.locate_file(node), "flow-runtime"
    yield "--add-data", ROOT / "desktop/flow_portal.cjs", "desktop"
    yield "--add-data", ROOT / "desktop/quercus_portal.cjs", "desktop"
    # Use the wheel's inventory. A developer may also have downloaded browsers
    # or created files in this directory that must never be redistributed.
    for path in package.files or ():
        if not path.is_relative_to(base):
            continue
        relative = path.relative_to(base)
        if relative.as_posix() in {
            "LICENSE",
            "package/LICENSE",
            "package/NOTICE",
            "package/ThirdPartyNotices.txt",
            "package/package.json",
            "package/browsers.json",
            "package/index.js",
        } or relative.is_relative_to("package/lib"):
            dest = (Path("flow-runtime") / relative.parent).as_posix()
            yield "--add-data", package.locate_file(path), dest


def freeze():
    BUILD.mkdir(parents=True, exist_ok=True)
    registration = write_registration(BUILD, os.environ)
    RELEASE.mkdir(exist_ok=True)
    assets()
    notices()
    icon = "Nortivation.icns" if sys.platform == "darwin" else "Nortivation.ico"
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--clean",
        "--noconfirm",
        "--onedir",
        "--windowed",
        "--noupx",
        "--name",
        APP,
        "--paths",
        ROOT,
        "--specpath",
        BUILD,
        "--distpath",
        DIST,
        "--workpath",
        BUILD / "work",
        "--icon",
        BUILD / icon,
        "--osx-bundle-identifier",
        IDENTIFIER,
        "--collect-data",
        "certifi",
        "--copy-metadata",
        "pdfplumber",
        "--copy-metadata",
        "pdfminer.six",
        "--copy-metadata",
        "icalendar",
        "--copy-metadata",
        "uvicorn",
        "--copy-metadata",
        "msal",
        "--hidden-import",
        "msal.oauth2cli.authcode",
        "--exclude-module",
        "reportlab",
        "--exclude-module",
        "pytest",
    ]
    if sys.platform == "linux":
        # Standalone CPython can load its private Tcl/Tk from the interpreter's
        # runpath even when PyInstaller's dependency scan of _tkinter cannot.
        import tkinter

        tcl, tk = tkinter.TclVersion, tkinter.TkVersion
        for name in (f"libtcl{tcl}.so", f"libtk{tk}.so", f"libtcl{tcl:g}tk{tk}.so"):
            library = Path(sys.base_prefix) / "lib" / name
            if library.is_file():
                args += ["--add-binary", f"{library}:."]
    if sys.platform == "darwin":
        args += [
            "--target-architecture",
            "arm64" if ARM else "x86_64",
            "--copy-metadata",
            "keyring",
            "--hidden-import",
            "keyring.backends.macOS",
        ]
    if sys.platform == "win32":
        args += [
            "--hidden-import",
            "msal_extensions.windows",
            "--copy-metadata",
            "msal-extensions",
        ]
        version = tuple(int(x) for x in VERSION.split(".")) + (0,)
        info = BUILD / "version.txt"
        info.write_text(
            f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={version}, prodvers={version}, mask=0x3f, flags=0,
  OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
  StringStruct('FileDescription','Nortivation student planner'),
  StringStruct('ProductName','Nortivation'), StringStruct('FileVersion','{VERSION}'),
  StringStruct('ProductVersion','{VERSION}'), StringStruct('OriginalFilename','Nortivation.exe')
  ])]), VarFileInfo([VarStruct('Translation',[1033,1200])])])""",
            encoding="utf-8",
        )
        args += ["--version-file", info]
    # Explicit allowlist. Do not recursively copy the user's project or data folder.
    for kind, src, dest in flow_runtime():
        args += [kind, f"{src}:{dest}"]
    for src, dest in [
        (ROOT / "examples/timetable.csv", "examples"),
        (ROOT / "LICENSE", "."),
        (BUILD / "desktop-icon.png", "."),
        (BUILD / "ThirdPartyNotices.txt", "."),
        (registration, "nortivation"),
        *(
            (
                ROOT / "integrations" / "power-automate" / name,
                "integrations/power-automate",
            )
            for name in (
                "Nortivation-Outlook-OneDrive.zip",
                "Nortivation-Outlook-OneDrive-Solution.zip",
                "Nortivation-Power-Automate.html",
            )
        ),
        *(
            (ROOT / "nortivation/web" / name, "nortivation/web")
            for name in [
                "index.html",
                "app.js",
                "styles.css",
                "today.css",
                "floating.js",
                "floating.css",
                "icons.js",
                "brief.js",
                "brief.css",
                "coach.js",
                "coach.css",
                "outlook.js",
                "outlook.css",
                "power-automate.js",
                "flow-quick.js",
                "power-automate.css",
                "inter.woff2",
                "Inter-LICENSE.txt",
                "mark.svg",
                "ridge.svg",
                "focus-spring.webp",
                "focus-summer.webp",
                "focus-autumn.webp",
                "focus-winter.webp",
            ]
        ),
    ]:
        args += ["--add-data", f"{src}:{dest}"]
    run(*args, ROOT / "desktop/launcher.py")
    private = {".env", "planner.sqlite3", "credentials.json", "token.json"}
    for p in DIST.rglob("*"):
        if (
            p.name.lower().startswith((".env.", ".outlook-", "chatgpt-"))
            or p.name.lower() in private
            or p.suffix.lower()
            in {
                ".db",
                ".sqlite",
                ".sqlite3",
                ".ics",
                ".pdf",
            }
        ):
            raise RuntimeError(f"Unexpected file in distribution: {p.name}")


def mac_installer():
    arch = "Apple-Silicon" if ARM else "Intel"
    dmg = RELEASE / f"Nortivation-macOS-{arch}.dmg"
    plist = BUNDLE / "Contents/Info.plist"
    info = plistlib.loads(plist.read_bytes())
    info.update(
        CFBundleName=APP,
        CFBundleDisplayName=APP,
        CFBundleVersion=VERSION,
        CFBundleShortVersionString=VERSION,
        LSApplicationCategoryType="public.app-category.education",
        NSAppleEventsUsageDescription="Send the study reminders you enable using Apple Mail.",
    )
    plist.write_bytes(plistlib.dumps(info))
    # Local ad-hoc signature only. This is not an Apple Developer ID.
    run("codesign", "--force", "--sign", "-", "--timestamp=none", BUNDLE)
    run("codesign", "--verify", "--deep", "--strict", BUNDLE)
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        src = Path(tmp)
        run("ditto", "--norsrc", BUNDLE, src / BUNDLE.name)
        (src / "Applications").symlink_to("/Applications", target_is_directory=True)
        run(
            "hdiutil",
            "create",
            "-ov",
            "-fs",
            "HFS+",
            "-volname",
            APP,
            "-srcfolder",
            src,
            "-format",
            "UDZO",
            dmg,
        )
    run("hdiutil", "verify", dmg)
    return dmg


def windows_installer():
    compiler = shutil.which("iscc")
    if not compiler:
        for parent in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            for suffix in ["Inno Setup 6", "Programs/Inno Setup 6", "Inno Setup 7"]:
                path = Path(os.environ.get(parent, "")) / suffix / "ISCC.exe"
                if path.is_file():
                    compiler = str(path)
                    break
            if compiler:
                break
    if not compiler:
        raise FileNotFoundError("Install Inno Setup 6 and add ISCC to PATH.")
    if ARM or sys.maxsize <= 2**32:
        raise RuntimeError("Use a Windows x64 Python runtime.")
    run(
        compiler,
        f"/DAppVersion={VERSION}",
        f"/DProjectDir={ROOT}",
        ROOT / "desktop/installer.iss",
    )
    return RELEASE / "Nortivation-Windows-x64-Setup.exe"


if __name__ == "__main__":
    freeze()
    if sys.platform == "darwin":
        output = mac_installer()
    elif sys.platform == "win32":
        output = windows_installer()
    else:
        output = DIST / APP / APP  # For a headless Linux smoke test only.
    print(f"{output.name} · {output.stat().st_size:,} bytes")
