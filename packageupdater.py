#!/usr/bin/env python3
import subprocess
import tarfile
import requests
from dataclasses import dataclass
from pathlib import Path
import os
import shutil
import json
from datetime import date

@dataclass
class PIOPackage:
    name: str
    download_urls: dict[str, str]
    package_template: str
    extra_cmds : dict[str, str]
    # Files that must come out of the archive executable. See
    # normalize_tarball() for why this is not done with chmod.
    exec_files : tuple = ()

# Our fork, built from a pinned upstream commit, like wlink below: upstream
# only publishes a moving "nightly" (no release since v0.3.0, 2024-10, which
# predates CH570/CH572 and CH32H417 support) and no longer builds for Intel
# Macs. The fork's release branch adds the macos-x64 build back.
WCHISP_TAG = "v0.3.0-cfg.2"
WCHISP_REL = f"https://github.com/Community-PIO-CH32V/wchisp/releases/download/{WCHISP_TAG}"

WCHISP_PKG = PIOPackage(
    "tool-wchisp",
    {
        "windows_amd64": f"{WCHISP_REL}/wchisp-{WCHISP_TAG}-win-x64.zip",
        #"windows_x86": "",
        # No Windows ARM64 or ARM32 builds.
        # Linux
        "linux_x86_64": f"{WCHISP_REL}/wchisp-{WCHISP_TAG}-linux-x64.tar.gz",
        #"linux_i686": "",
        "linux_aarch64": f"{WCHISP_REL}/wchisp-{WCHISP_TAG}-linux-aarch64.tar.gz",
        #"linux_armv7l": "",
        #"linux_armv6l": "",
        # Mac (Intel and ARM are separate)
        "darwin_x86_64": f"{WCHISP_REL}/wchisp-{WCHISP_TAG}-macos-x64.tar.gz",
        "darwin_arm64": f"{WCHISP_REL}/wchisp-{WCHISP_TAG}-macos-arm64.tar.gz"
    },
    package_template="""{
  "name": "tool-wchisp",
  "version": "0.31.230228",
  "description": "WCH ISP Tool in Rust. Community-PIO-CH32V build of a pinned upstream commit, with Intel macOS, the config rom-ram-split command (code flash/SRAM split), config set and the datasheet config defaults of the CH58x, CH59x and CH570/CH572.",
  "keywords": [
    "tools",
    "uploader",
    "risc-v"
  ],
  "homepage": "https://github.com/ch32-rs/wchisp",
  "license": "GPL-2.0-only",
  "system": [
    "windows_x86",
    "windows_amd64"
  ],
  "repository": {
    "type": "git",
    "url": "https://github.com/Community-PIO-CH32V/wchisp"
  }
}""",
    # chmod is handled by normalize_tarball() now, on any host. The archives
    # hold one wchisp-<artifact>/ folder, which build_package() flattens.
    extra_cmds= {},
    exec_files=("wchisp",)
)

# Our fork, not ch32-rs/wlink: upstream cannot program the CH32H4 family, and
# the fork also carries the fixes this platform's boards need. A pinned tag
# rather than "nightly", so re-running this script on a different day produces
# the same binaries -- the previous config mixed v0.1.1 with nightly for
# darwin_x86_64 alone, which meant one platform silently tracked a moving
# target. Bump this one line to take a newer fork release.
WLINK_TAG = "v0.1.3-rst.1"
WLINK_REL = f"https://github.com/Community-PIO-CH32V/wlink/releases/download/{WLINK_TAG}"

WLINK_PKG = PIOPackage(
    "tool-wlink",
    {
        # explicitly use x86 build because it's compatible with the WCH drivers as well!
        # (The fork does publish a win-x64 zip; this stays on x86 deliberately.)
        "windows_amd64": f"{WLINK_REL}/wlink-{WLINK_TAG}-win-x86.zip",
        "windows_x86": f"{WLINK_REL}/wlink-{WLINK_TAG}-win-x86.zip",
        # No Windows ARM64 or ARM32 builds.
        # Linux
        "linux_x86_64": f"{WLINK_REL}/wlink-{WLINK_TAG}-linux-x64.tar.gz",
        #"linux_i686": "",
        #"linux_aarch64": "",
        #"linux_armv7l": "",
        #"linux_armv6l": "",
        # Mac (Intel and ARM are separate)
        "darwin_x86_64": f"{WLINK_REL}/wlink-{WLINK_TAG}-macos-x64.tar.gz",
        "darwin_arm64": f"{WLINK_REL}/wlink-{WLINK_TAG}-macos-arm64.tar.gz"
    },
    package_template="""{
  "name": "tool-wlink",
  "version": "0.24.240627",
  "description": "An open source WCH-Link library/command line tool written in Rust. Community-PIO-CH32V fork, which adds CH32H4 (QingKe V5) programming, the rom-ram-split command (code flash/SRAM split) and the option-bytes command (USER, DATA0/DATA1).",
  "keywords": [
    "tools",
    "uploader",
    "risc-v"
  ],
  "homepage": "https://github.com/Community-PIO-CH32V/wlink",
  "license": "MIT",
  "system": [
    "windows_x86",
    "windows_amd64"
  ],
  "repository": {
    "type": "git",
    "url": "https://github.com/Community-PIO-CH32V/wlink"
  }
}""",
    # The chmod entries that used to live here are gone: they only ever worked
    # when this script ran on a Unix host, and normalize_tarball() now sets the
    # bit in the archive on any host.
    extra_cmds= {},
    exec_files=("wlink",)
)


THIS_DIR = Path(__file__).resolve().parent


def normalize_tarball(path: Path, exec_files: tuple):
    """Set sane permissions inside a finished package.

    `pio pkg pack` takes each file's mode from the filesystem, and Windows has
    no executable bit: everything comes out 0o666, so an extracted `wlink` on
    Linux or macOS is "Permission denied" and the uploader appears broken.
    chmod cannot fix it from here -- cmd.exe has none, and Git's cannot set the
    bit on NTFS -- so the modes are written into the archive instead. On a Unix
    host this is a no-op in effect, which is the point: the packages come out
    identical wherever they were built.
    """
    tmp = path.with_suffix(".tmp")
    with tarfile.open(path, "r:gz") as src, tarfile.open(tmp, "w:gz") as dst:
        for m in src.getmembers():
            if m.isdir():
                m.mode = 0o755
            elif m.isfile():
                m.mode = 0o755 if Path(m.name).name in exec_files else 0o644
            dst.addfile(m, src.extractfile(m) if m.isfile() else None)
    path.unlink()
    tmp.rename(path)


def build_package(package: PIOPackage):
    base_dir = THIS_DIR / package.name
    print(f"Downloading {package.name} into {base_dir}")
    if base_dir.exists():
        shutil.rmtree(base_dir)
    base_dir.mkdir()
    # One version for the whole run, so a build straddling midnight cannot
    # stamp two different datecodes on the same set of packages.
    template_version = json.loads(package.package_template)["version"]
    major, minor, _ = str(template_version).split(".")
    built_version = f"{major}.{minor}.{date.today().strftime('%y%m%d')}"
    for systype in package.download_urls.keys():
        url = package.download_urls[systype]
        print("Key: " + systype +  " URL: " + url)
        local_filename = base_dir / os.path.split(url)[1]
        # Download. raise_for_status() matters: without it a 404 writes GitHub's
        # error page into the archive file, and the failure only surfaces later
        # as an unpack error that names the file rather than the wrong URL.
        with requests.get(url, stream=True) as r:
            r.raise_for_status()
            with open(local_filename, 'wb') as f:
                shutil.copyfileobj(r.raw, f)
        # Unpack. The directory is keyed by SYSTYPE, not by archive name: the
        # two Windows entries share one download on purpose, and a shared
        # unpack directory made the second one extract on top of the first --
        # which left windows_x86 carrying two copies of wlink.exe, one of them
        # in a wlink-win-x86/ subdirectory, at twice the size.
        unpacked_dir = base_dir / f"{package.name}-{systype}"
        if unpacked_dir.exists():
            shutil.rmtree(unpacked_dir)
        shutil.unpack_archive(local_filename, extract_dir=unpacked_dir)
        # if the unpack directory only contains one directory, then move all of the files out there
        do_move = False
        for _, dirnames, filenames in os.walk(str(unpacked_dir)):
            #print("In " + str(unpacked_dir) + " got files and dirs")
            #print(str(dirnames))
            #print(str(filenames))
            if len(dirnames) == 1 and len(filenames) == 0:
                do_move = True
            break
        if do_move:
            source = list(unpacked_dir.glob("*"))[0]
            for filename in os.listdir(source):
                shutil.move(os.path.join(str(source), filename), os.path.join(str(unpacked_dir), filename))
            os.rmdir(source)
        # Put package.json into it
        package_json = json.loads(package.package_template)
        package_json["version"] = built_version
        # only one systype currently
        package_json["system"] = [ 
            systype
        ]
        (unpacked_dir / "package.json").write_text(json.dumps(package_json, indent=2))
        # execute any extra commands
        if systype in package.extra_cmds:
            cmd = package.extra_cmds[systype]
            try:
                subprocess.check_call(cmd, shell=True, cwd=str(unpacked_dir))
            except Exception as exc:
                print("Failed to execute command: " + str(cmd))
                print(repr(exc))            
        # create PIO package from directory
        try:
            # cwd, because pack writes the tarball into the current directory
            # and the next step looks for it beside this script.
            subprocess.check_call(f"pio pkg pack \"{str(unpacked_dir)}\"",
                                  shell=True, cwd=str(THIS_DIR))
        except Exception as exc:
            print("Failed to package pack directory " + str(unpacked_dir))
            print(repr(exc))
            continue
        tarball = THIS_DIR / f"{package.name}-{systype}-{built_version}.tar.gz"
        if tarball.is_file():
            normalize_tarball(tarball, package.exec_files)
        else:
            print("WARNING: expected " + str(tarball) + ", not found -- "
                  "permissions inside the archive were not normalized")
    print("=== Done generating packages === ")
    # Only the ones just built. A plain {name}-* glob also lists last run's
    # tarballs, which are still lying in this directory, and publishing one of
    # those by copy-paste would push a stale binary under a fresh version.
    pattern = f"{package.name}-*-{built_version}.tar.gz"
    for genned_file in sorted(THIS_DIR.glob(pattern)):
        print("pio pkg publish --type tool --owner \"community-ch32v\" --notify \"" + str(genned_file) + "\"")
def main():
    # Build only what is named on the command line (tool-wchisp, tool-wlink);
    # all packages without arguments.
    import sys
    packages = {p.name: p for p in (WCHISP_PKG, WLINK_PKG)}
    for name in sys.argv[1:] or packages:
        build_package(packages[name])

if __name__ == '__main__':
    main()
