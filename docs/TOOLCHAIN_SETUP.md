# Reproducible NAOMI toolchain setup

This is the toolchain bootstrap procedure for the NAOMI 1 port. It follows the official [Softdrink117/libnaomi setup instructions](https://github.com/Softdrink117/libnaomi) and deliberately keeps the compiler/toolchain installation separate from this game repository.

## Host requirements

The manual setup below uses a Linux x86-64 build host. On Windows, the repository's `build-naomi.bat` wrapper provides the supported Docker Desktop route: it builds inside a Linux container without requiring you to install or operate a separate Ubuntu/WSL environment. Do not try to run the GNU cross-toolchain build directly from PowerShell or a Windows-native shell.

The libnaomi README lists `build-essential`, `texinfo`, `autoconf`, Python 3.6+, and archive utilities (including `unzip`) as minimum prerequisites. Also install the normal download tools (`curl` or `wget`) and Python venv/pip support provided by the distribution.

On Ubuntu/Debian, the baseline packages are:

```sh
sudo apt update
sudo apt install build-essential texinfo autoconf unzip curl wget \
    git cmake python3 python3-venv python3-pip
```

The build itself should run as the normal user. The toolchain prefix is user-owned and user-writable; avoid running its build commands with `sudo`.

The local trace-recompiler workflow uses upstream CMake 3.20 or newer to build MoonDancer's headless interpreter on the development PC. The `build-full.sh` helper checks this before starting; install a current distribution CMake package if your Ubuntu release provides an older version.
The same workflow requires Python 3.10 or newer for the pinned recompiler scripts. The helper checks this before compiling the headless host.

## Obtain the audited libnaomi checkout

Clone libnaomi once and pin the exact revision audited for this project. Keep this checkout outside `n1-lindelani`:

```sh
git clone https://github.com/Softdrink117/libnaomi.git
cd libnaomi
git checkout 50ab64dce9643e3f09eb46a62297b6510a1ae630
```

The following compiler setup copies the `setup/` scripts from this checkout. Keep the checkout available; it is reused later to build and install libnaomi itself.

## Build the compiler toolchains

The versions currently specified by libnaomi's setup Makefile are:

| Component | Version | Purpose |
| --- | ---: | --- |
| SH-4 GCC | 9.4.0 | NAOMI main CPU |
| ARM GCC | 8.5.0 | AICA sound CPU |
| Binutils | 2.34 | Both targets |
| Newlib | 4.1.0 | SH-4 C runtime |
| GMP | 6.1.0 | GCC build dependency |
| MPFR | 3.1.4 | GCC build dependency |
| MPC | 1.0.3 | GCC build dependency |

The setup Makefile defaults to `/opt/toolchains/naomi`. Create that directory and copy the contents of libnaomi's `setup/` directory into it. Keep the directory user-owned:

```sh
sudo mkdir -p /opt/toolchains/naomi
sudo chown "$USER":"$(id -gn)" /opt/toolchains/naomi
cp -a /path/to/libnaomi/setup/. /opt/toolchains/naomi/
cd /opt/toolchains/naomi
./download.sh
./unpack.sh
```

Build both target toolchains. The ARM compiler is needed for libnaomi's AICA-side audio binary even though the game itself runs on the SH-4:

```sh
make makejobs=-j2
```

The setup Makefile's default parallelism follows the host CPU count. Using `makejobs=-j2` keeps peak build memory and resource use more predictable. Its default `erase=1` removes intermediate build directories after each completed toolchain stage, reducing disk usage. If a stage fails, inspect the corresponding log under `/opt/toolchains/naomi/logs/` before retrying.

GDB is optional for the first compile and is not required to produce a NAOMI ROM. It can be added later with `make gdb`.

After a successful build, activate the environment:

```sh
source /opt/toolchains/naomi/env.sh
```

The setup cleanup script deletes downloaded archives, unpacked compiler sources, intermediate build directories and logs. It does **not** remove the installed compilers and libraries under the toolchain prefix. Run it only after confirming the toolchains were installed successfully:

```sh
./cleanup.sh
```

## Build and install libnaomi

Use the inspected libnaomi revision below rather than following a moving branch. This is the revision whose Makefiles, setup scripts and video APIs were audited for this port:

- Repository: https://github.com/Softdrink117/libnaomi
- Inspected commit: `50ab64dce9643e3f09eb46a62297b6510a1ae630`

Use the already-pinned checkout, activate the toolchain environment, then build and install the required libraries and helper tools:

```sh
cd /path/to/libnaomi
sh /path/to/n1-lindelani/naomi/prepare-libnaomi.sh /path/to/libnaomi
source /opt/toolchains/naomi/env.sh
rm -rf /opt/toolchains/naomi/tools/pyenv
make -j1 pyenv
make -j1 install
```

Before building, run the project's patch helper against the pinned libnaomi checkout. It verifies the exact commit and applies the compatibility patch idempotently; if the patch is already applied, it leaves the checkout unchanged. It also checks for a dedicated marker in `libnaomi/audio.c`, and upgrades an existing checkout that already has the older two-hunk safety fix but predates the marker. After `make install`, the full-game build helper checks that the installed `$NAOMI_SH_BASE/lib/libnaomi.a` archive contains that marker, so an old or unpatched installed library is rejected instead of silently used. In the audited revision, both stereo and mono ringbuffer writers compare a signed available-sample count with an unsigned requested count. A negative availability value can therefore be converted to a very large unsigned value, allowing a write when the ringbuffer has no safe space. The patch explicitly returns zero writable samples when availability is zero or negative, and performs the remaining comparisons as unsigned only after that check. It does not change any declared libnaomi API; it adds an unheadered marker symbol used only by the build check.

Create the Python environment before compiling the AICA helper tools: the toolchain bootstrap can leave an empty `tools/pyenv` directory, which makes the upstream `pyenv` target appear up to date. Removing that directory and running `make -j1 pyenv` ensures the interpreter and Pillow are installed before library compilation. Then `make -j1 install` builds the required libraries, refreshes the Python environment, and copies the patched libraries, headers, linker scripts, Makefile rules and helper tools into `/opt/toolchains/naomi`. The project CI and Windows Docker wrapper use this explicit ordering and avoid the upstream default target, which also builds examples and tests not needed for this port. The game project's `Makefile` includes the installed `tools/Makefile.base`, which is generated from libnaomi's `Makefile.external.base`.

No optional third-party graphics libraries are required for this port's initial build. Do not run `make -C 3rdparty install` unless a specific required dependency is identified.

## Verify the environment before building the game

In the same shell:

```sh
source /opt/toolchains/naomi/env.sh
test -x /opt/toolchains/naomi/sh-elf/bin/sh-elf-gcc
test -x /opt/toolchains/naomi/sh-elf/bin/sh-elf-g++
test -x /opt/toolchains/naomi/sh-elf/bin/sh-elf-nm
test -x /opt/toolchains/naomi/tools/pyenv/bin/python3
test -f /opt/toolchains/naomi/tools/Makefile.base
```

Then build the current diagnostic ROM:

```sh
cd /path/to/n1-lindelani/naomi
make
```

Expected output is `lindelani.bin`. Preserve the accompanying `build/naomi.elf` locally for symbolized debugging. Do not commit the `build/` directory or upload repeated intermediate artifacts to GitHub Actions.

## Reproducibility and safety notes

- Keep the toolchain and libnaomi checkout outside the game repository. The libnaomi source inspection is pinned above; record the exact Git commit IDs of any later updates when a build is confirmed.
- The versions above are the versions in libnaomi's setup Makefile, not a claim that a build has already succeeded in this project.
- Do not place game ROMs, FD1094 keys, decrypted data, generated ROM-derived C files or proprietary assets in the toolchain checkout, CI, or this repository.
- NetDIMM capacity is storage capacity, not extra NAOMI system RAM.
- A successful compiler build is only a build milestone. It does not establish that the ROM boots on real NAOMI 1 hardware or that gameplay meets the 57.23 Hz frame budget.
