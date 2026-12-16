# YARA: nginx detection + version

Find nginx installs on Linux, Windows and macOS, and report their version,
**without running anything**. This includes nginx-based servers that rename
themselves (OpenResty, Tengine, Angie) and builds whose version banner was
patched out.

nginx has no version metadata outside its own strings: on Linux nothing in the
file says which package it came from, and the Windows `nginx.exe` has no
version resource. Every build tested compiles its `nginx -v` banner into the
binary, so the rules read the version from there.

The header check (`../is_executable.yar`) and `../sync_rules.py` are shared with
the PHP, Node.js and Apache rules: see [../README.md](../README.md). The scan
scripts embed these rules with the others, and `../versions.awk` reports them
as product `nginx` (or `freenginx`, or a fork's own lowercased name such as
`openresty`); see [summary format](../README.md#summary-format).

## Files

| File | What it's for |
|---|---|
| `nginx_detect.yar` | The rules. Its `Nginx_Detect_IsExecutable` is copied from `../is_executable.yar` by `../sync_rules.py`. |

## Rules in `nginx_detect.yar`

| Rule | Matches | Version from |
|---|---|---|
| `Nginx_Runtime_Version` | nginx (or freenginx) main binary | `$ver` = `nginx version: nginx/<version>[ (<build>)]` |
| `Nginx_Fork_Version` | nginx-based main binary with its own name, e.g. OpenResty | `$fork` = ` version: <name>/<version>` (the fork's own version) |
| `Nginx_Binary_Broad` | Catch-all: any nginx main binary, also one with no readable banner | none (`unknown`) |

A plain nginx binary matches `Nginx_Runtime_Version` and `Nginx_Binary_Broad`.
A fork matches `Nginx_Fork_Version` and `Nginx_Binary_Broad`, never
`Nginx_Runtime_Version`, so a file never gets two version lines.

Dynamic modules (`ngx_*_module.so`) are **not** reported. They carry the module
signature but no version string, and the nginx binary that loads them is found
anyway.

## Signatures

| Marker | Where | Used for |
|---|---|---|
| `nginx version: nginx/<version>`, optionally ` (<build>)` | `ngx_show_version_info()`: `"nginx version: " NGINX_VER_BUILD` | the version. `NGINX_VER_BUILD` adds ` (Ubuntu)` etc. when the build sets `--build`. `Server: nginx/<version>` and the error-page footer hold the same version but add nothing. |
| `configure arguments: ` | the `nginx -V` output | marks a main binary: in every nginx binary tested, in none of the 50 dynamic modules |
| `[48],[48],[48],` + 20-48 `0`/`1` flags | `NGX_MODULE_SIGNATURE` (pointer, `sig_atomic_t` and `time_t` sizes, then build features), e.g. `8,4,8,0000111111010111001111111111111110`; `4,4,4,...` in the 32-bit Windows build | marks nginx: in every binary and every dynamic module since 1.9.11 (when dynamic modules arrived). In none of the negative samples. |
| `nginx.conf` | `NGX_CONF_PATH` (`conf/nginx.conf` by default) | marks a main binary for the broad rule, together with the signature |

`Nginx_Runtime_Version` needs the banner plus `configure arguments: ` **or**
the signature, so it also covers nginx older than 1.9.11 (no signature).
`Nginx_Fork_Version` needs both markers, because a fork's banner is a generic
`<name>/<version>` shape.

## Usage

The scan scripts run these rules with the others. On their own:

```bash
yr scan --recursive --print-strings nginx/nginx_detect.yar /usr | awk -f versions.awk | sort -u
```

(run from `YARA/`; drop the `awk` to see the raw matches)

## Tested

Each row is a `yr scan -s` of the real binary (yr 1.22.0). The expected
version is the binary's own `nginx -V` output, or for Windows and macOS the
release it came from.

| Platform / source | Binary | Reported | Rules |
|---|---|---|---|
| Ubuntu 24.04 x86_64 and arm64, `nginx` | `/usr/sbin/nginx` | `nginx/1.24.0 (Ubuntu)` | Runtime + Broad |
| Ubuntu 18.04 x86_64, `nginx` | `/usr/sbin/nginx` | `nginx/1.14.0 (Ubuntu)` | Runtime + Broad |
| Debian 12 x86_64, `nginx` | `/usr/sbin/nginx` | `nginx/1.22.1` | Runtime + Broad |
| Alpine 3.21 x86_64, `nginx` | `/usr/sbin/nginx` | `nginx/1.26.3` | Runtime + Broad |
| Rocky Linux 9 x86_64, `nginx` | `/usr/sbin/nginx` | `nginx/1.20.1` | Runtime + Broad |
| Amazon Linux 2023 arm64, `nginx` | `/usr/sbin/nginx` | `nginx/1.30.5` | Runtime + Broad |
| nginx.org Docker image `nginx:mainline` x86_64 | `/usr/sbin/nginx` | `nginx/1.31.11` | Runtime + Broad |
| nginx.org Docker image `nginx:stable-alpine` arm64 | `/usr/sbin/nginx` | `nginx/1.30.9` | Runtime + Broad |
| ingress-nginx controller v1.12.1 x86_64 | `/usr/bin/nginx` | `nginx/1.25.5` | Runtime + Broad |
| OpenResty `openresty/openresty:alpine` x86_64 | `/usr/local/openresty/nginx/sbin/nginx` | `openresty/1.31.9.1` | Fork + Broad |
| Windows, nginx.org `nginx-1.30.9.zip` (PE32) | `nginx.exe` | `nginx/1.30.9` | Runtime + Broad |
| macOS arm64, Homebrew bottle | `bin/nginx` | `nginx/1.31.10` | Runtime + Broad |

Not reported (correctly):
- every dynamic module shipped with the builds above: 50 files, including
  `ngx_stream_module`, `ngx_http_js_module`, `ngx_http_geoip_module` and
  OpenResty's
- Ubuntu 24.04 `apache2`, `php8.3`, `curl`, `libcurl`, `mod_proxy.so`
- the ingress-nginx Go controller and its helper binaries, which manage nginx
  but aren't nginx

Through the scan scripts (summary lines as reported):

| Where | Script | Result |
|---|---|---|
| Containers: Debian 12, Ubuntu 26.04, Rocky 9, Amazon Linux 2023, UBI 9, openSUSE Leap 15, each with its distro `nginx` installed (`-t /usr`) | `yara_x_scan_linux.sh` | `/usr/sbin/nginx nginx <version>`, matching `nginx -v` on each (1.20.1-1.30.5) |
| Containers: `nginx:mainline`, `openresty/openresty:alpine`, whole disk | `yara_x_scan_linux.sh` | `nginx 1.31.11` for `nginx` and `nginx-debug`; `openresty 1.31.9.1` (one line) |
| Ubuntu 24.04 container: distro nginx, a renamed copy, `ngx_stream_module.so` | `yara_x_scan_linux.sh` | both binaries `nginx 1.24.0`; the module not reported |
| macOS (Intel), whole disk with a planted Homebrew nginx and a renamed copy | `yara_x_scan_macos.sh` | both `nginx 1.31.10`; no other nginx lines |
| Windows Server 2022, all drives with a planted nginx.org `nginx.exe` and a renamed copy | `yara_x_scan_windows.ps1` | both `nginx 1.30.9`; no other nginx lines |

Not tested yet: Tengine and Angie (Angie's image registry refused an anonymous
pull), freenginx, nginx older than 1.9.11, and a build with a patched-out
banner (`Nginx_Binary_Broad` should still report it as `unknown`). The summary
handling of freenginx, a fork name and the `unknown` case was checked with
synthetic `yr` output only.
