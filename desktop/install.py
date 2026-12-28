"""Per-user installation, with no registry or administrator changes."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

SOURCE = Path(__file__).resolve().parent
HOME = Path.home()
WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"


def main():
    if WIN:
        default = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "SYFU"
    elif MAC:
        default = HOME / "Applications/SYFU.app/Contents/Resources"
    else:
        default = HOME / ".local/opt/SYFU"
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", type=Path)
    args = parser.parse_args()
    dest = (args.target or default).resolve()
    if dest.exists() or dest.is_relative_to(SOURCE):
        raise SystemExit("Choose a fresh installation directory. Your existing files were left alone.")
    shutil.copytree(SOURCE, dest, symlinks=True)
    if not args.target:
        if WIN:
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", """
$programs = [Environment]::GetFolderPath('Programs')
$link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $programs 'SYFU.lnk'))
$link.TargetPath = Join-Path $env:SYFU_INSTALL 'runtime/pythonw.exe'
$link.Arguments = '-I -B launch.py'
$link.WorkingDirectory = $env:SYFU_INSTALL
$link.Save()
"""], check=True, env={**os.environ, "SYFU_INSTALL":str(dest)})
        elif MAC:
            import plistlib
            binary = dest.parent / "MacOS/SYFU"
            binary.parent.mkdir()
            binary.write_text('#!/bin/sh\ncd "$(dirname "$0")/../Resources" || exit 1\nexec ./SYFU.command\n')
            binary.chmod(0o755)
            (dest.parent / "Info.plist").write_bytes(plistlib.dumps(
                dict(CFBundleExecutable="SYFU", CFBundleIdentifier="app.syfu.local",
                     CFBundleName="SYFU", CFBundlePackageType="APPL")))
        else:
            shortcut = HOME / ".local/share/applications/syfu.desktop"
            shortcut.parent.mkdir(parents=True, exist_ok=True)
            shortcut.write_text('[Desktop Entry]\nName=SYFU\nType=Application\nTerminal=false\n'
                                f'Exec="{dest}/SYFU.command"\nCategories=Office;\n')
    print("Installed SYFU in", dest)


if __name__ == "__main__":
    main()
