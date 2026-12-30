# Linux x86-64 AppImage

The [Linux AppImage test workflow](../.github/workflows/linux.yml) builds an
unsigned test package for pull requests and manual runs. It has read-only
repository access. It cannot publish a release or update an installed app.
The target is a graphical Linux x86-64 desktop with glibc, X11 or XWayland,
and a default browser. The CI baseline is Ubuntu 24.04. Other distributions,
display servers and older glibc versions need independent verification.

## Try a trusted build

1. Choose a successful run for a commit you trust. Download the
   `test-linux-x86_64` artifact from GitHub Actions within seven days.
2. Unzip it into an empty folder. Keep the AppImage and its matching
   `.sha256` file together. Verify the checksum before opening the app.
3. Quit any previous Nortivation instance. In the file manager, allow
   execution in the AppImage's permissions and open it. The package includes
   Python and Tk. The planner opens in your browser on `127.0.0.1:8765`.

These commands perform the checksum and launch steps from that folder.
The checksum detects damaged downloads. Check the workflow and commit as
well, since a checksum shipped alongside a build cannot verify its author.

```sh
sha256sum --check Nortivation-v*-Linux-x86_64.AppImage.sha256 &&
chmod +x Nortivation-v*-Linux-x86_64.AppImage &&
./Nortivation-v*-Linux-x86_64.AppImage
```

If the desktop blocks FUSE mounts, the same verified file can extract and
run without FUSE. Allow extra disk space. Close the first instance before
launching another copy.

```sh
./Nortivation-v*-Linux-x86_64.AppImage --appimage-extract-and-run
```

Use **Quit** in the desktop controller to exit. Normal launches use the
existing Nortivation profile. Back up your planner before testing a new
build. Linux does not support the desktop updater, automatic Quercus browser
handoff or persistent native Outlook token vault. A window manager can
restrict floating-window positioning and stacking.

## Build and check from source

Use a clean checkout on Linux x86-64 with Python 3.12, Tk and a virtual
environment. The smoke test needs port 8765 free. On a desktop, the two
test commands can run directly. The hosted runner supplies Xvfb for CI.

```sh
python -m pip install -r desktop/requirements.txt
xvfb-run -a python -m checks.native_floating
python desktop/linux_appimage.py
(cd release && sha256sum --check Nortivation-v*-Linux-x86_64.AppImage.sha256)
xvfb-run -a python desktop/check.py --appimage release/Nortivation-v*-Linux-x86_64.AppImage
```

The [builder](../desktop/linux_appimage.py) uses the desktop PyInstaller
allowlist and packages only the frozen distribution, launcher, desktop
entry, icon and notices. For an offline build after installing dependencies,
add `--tools /path/to/tools` to the builder command. The directory must
contain the two named files below. Both download and offline paths check
file sizes and SHA-256 before using either tool.

The [smoke test](../desktop/check.py) starts the AppImage with
`--appimage-extract-and-run --smoke-test`, an empty application PATH and
temporary profiles. It checks bundled assets, focus history, duplicate launch,
restart, sample mail and school sync controls. It never signs in to a school.
The separate native timer check exercises actual Tk controls. It skips
window-manager assertions when Xvfb runs alone. Check stacking, minimizing,
placement and ordinary file-manager launch on a real target desktop.

## Tool provenance

The official download tags are mutable. If an upstream file changes, the
build stops. Review the upstream revision, release metadata, dependencies
and notices before updating either pin.

| Official file | Reviewed revision | SHA-256 |
| --- | --- | --- |
| [appimagetool-x86_64.AppImage](https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage) | [11d54c9, build 370](https://github.com/AppImage/appimagetool/tree/11d54c9acc7f246df1398050a4b880314ac76862) | `e8c1169c4af66c3184d7ee110713d4be04befe671fa358e2c1591ee840553b03` |
| [runtime-x86_64](https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64) | [fedfad5](https://github.com/AppImage/type2-runtime/tree/fedfad51acc2860b2916a1eef32ba4a500ff31ef) | `617aa77314d57c8b8e4fae9c3f0b35af7b30d5529cb69e98f64f92510ed98a46` |

[appimagetool](https://github.com/AppImage/appimagetool/blob/11d54c9acc7f246df1398050a4b880314ac76862/LICENSE)
is a build-only tool. The image embeds the official
[Type 2 runtime](https://github.com/AppImage/type2-runtime/blob/fedfad51acc2860b2916a1eef32ba4a500ff31ef/LICENSE).
Its MIT notice, third-party license texts, libfuse source and patch locations,
and relinking instructions ship in [AppImageNotices.txt](../desktop/appimage-notices.txt).
For the runtime's own summary use `--appimage-help`. To read both notice files
without starting the planner, use `--appimage-extract` in an empty directory
and look under `squashfs-root/` for `AppImageNotices.txt` and
`usr/lib/Nortivation/_internal/ThirdPartyNotices.txt`.
