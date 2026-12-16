<#
.SYNOPSIS
    Self-contained YARA-X scan for Windows that finds PHP, Node.js, Apache and nginx installs and their versions.

.DESCRIPTION
    Windows counterpart of bash/yara_x_scan_macos.sh:
      1. downloads the YARA-X CLI (yr.exe) release
      2. verifies the SHA256 of the download against a pinned value
      3. unpacks it into a temporary folder (removed on exit)
      4. scans the target (recursively) with the YARA rules embedded below
         (copies of YARA/php/php_detect.yar, YARA/node/node_detect.yar,
         YARA/apache/apache_detect.yar and YARA/nginx/nginx_detect.yar, one
         rule file so PHP, Node.js, Apache and nginx are found in one scan)
      5. writes results + a log to OutputDir; for text format:
           yara_results_<host>_<time>.raw.text  full yr output (rules, meta, strings)
           yara_results_<host>_<time>.text      "path<TAB>product<TAB>version",
                                                one line per product in a file
         product is php, node, electron, apache, mod_http2 or nginx (or
         freenginx, or an nginx fork's own name such as openresty); an
         Electron framework gets a node and an electron line. Apache is reported on
         libhttpd.dll, which holds the server core (httpd.exe is a launcher).
         Files matched with no version string (PHP extensions without a
         version resource, Node addons) are listed with version "unknown".
         json / ndjson write a single yara_results_<host>_<time>.json / .ndjson.

    This script is not the source of truth for its embedded YARA rules:
    YARA/sync_rules.py copies them in from the rule files under YARA/ (php/,
    node/, apache/, nginx/, each with the header check from
    YARA/is_executable.yar).
    Edit those, then run `python3 YARA/sync_rules.py` (CI fails if the copy
    here is out of date). ConvertTo-VersionSummary is a hand-kept port of
    YARA/versions.awk: change both together. The rest of the script is edited
    here. YARA/make_bigfix_content.py embeds the whole script in the BigFix
    task, so regenerate it after any change.

    With no -Path, every local fixed drive (DriveType 3) is scanned. Network,
    removable and optical drives are skipped. Note that some USB disks and
    mounted VHDs report themselves as fixed and are scanned too.

    Junctions and directory symlinks are not followed (avoids loops and scanning
    the same files twice). File symlinks list with no size and are skipped like
    empty files (their target is scanned where it lives); other file-level
    reparse points are scanned: they can be real local files (deduplicated
    volumes, hydrated OneDrive files).

    Run as Administrator for a full scan; otherwise protected folders are logged
    as unreadable and skipped.

    yr.exe is x64 only (YARA-X ships no Windows ARM64 build); on Windows on ARM
    it runs under x64 emulation.

    Skipped by default (each skip is reported while running; files over the size
    cap are listed in the log). A skipped folder that contains the target is not
    skipped, and none of the skips apply when the target is a single file. To
    scan just one skipped folder, target it (e.g. -Path C:\Windows\WinSxS);
    -NoSkips turns off all of these skips except empty files, cloud
    placeholders and this script's own folders.
      - Files of MaxMB (512) MB or more: PHP builds are ~20-40 MB, the largest
        known (FrankenPHP, static PHP in Go) ~180 MB, node.exe 8.x-25.x
        22-91 MB, Electron frameworks 125-350 MB (macOS); this cuts
        pagefile.sys, VM disks, WSL/Docker .vhdx, media. Use -MaxMB 0 to
        include.
      - Images, media, archives, installers, documents, fonts, web/source/text
        files, C headers, debug symbols (.pdb), event logs, databases,
        component manifests, BigFix Fixlet files (.fxf) and virtual disks: the
        rules only match executables (by header). Files with no extension, .exe,
        .dll, .so, .o are kept.
      - Empty files.
      - Cloud placeholders (OneDrive Files On-Demand, Dropbox, iCloud, etc.):
        files and folders with the Offline, RecallOnOpen or RecallOnDataAccess
        attribute are only online, and reading them would download them.
      - System folders that can't hold a PHP, Node.js, Apache or nginx install, on every
        scanned drive:
          \Windows\WinSxS               component store: Microsoft side-by-side
                                        components only, mostly hard links to
                                        System32 (double scan), 100k+ files
          \Windows\SoftwareDistribution Windows Update download cache
          \Windows\servicing            component servicing store: manifests,
                                        100k+ files on a server
          \Windows\assembly, \Windows\Microsoft.NET  .NET framework and
                                        native-image caches
          \ProgramData\Microsoft\Windows Defender  antivirus definitions
          \Users\*\AppData\Local\BigFix\Enterprise Console  BigFix Console
                                        cache (can be many GB)
          \$Recycle.Bin                 deleted files, not installs
          \System Volume Information    restore points/shadow copy data, not
                                        readable even as Administrator
          \pagefile.sys, \hiberfil.sys, \swapfile.sys  locked by the OS
        The rest of C:\Windows is scanned on purpose: old PHP setup guides told
        people to copy php5ts.dll / php.ini into C:\Windows\System32.
      - This script's own output and temp folders (old results contain matched
        strings).
    Nothing where PHP, Node.js, Apache or nginx is plausible is skipped: C:\xampp,
    C:\wamp*, C:\laragon, C:\php*, C:\Apache24, C:\nginx*, C:\tools (Chocolatey),
    Program Files, Program Files (x86) (IIS PHP Manager / Web PI),
    ProgramData, user profiles (nvm, Electron apps in AppData\Local\Programs).

    The scan runs at BelowNormal priority (this PowerShell process and yr.exe)
    and yr uses 1 thread (-Threads 2 for faster scans), so a full scan doesn't take over the
    machine. It's meant to run unattended; in an interactive session the
    priority stays lowered until that PowerShell window is closed.

    Exit codes: 0 = scan ran, no matches; 1 = scan ran, matches found;
                2 = usage error; 3 = download/verify/unpack error; 4 = scan error

    Release: https://github.com/VirusTotal/yara-x/releases/tag/v1.22.0
    Related: https://github.com/jgstew/tools/tree/master/YARA
             https://github.com/jgstew/tools/blob/master/bash/yara_x_scan_macos.sh

.PARAMETER Path
    One or more files or folders to scan. Default: all local fixed drives.
    With powershell.exe -File, list several targets separated by spaces
    (-Path C:\xampp D:\web), not commas: -File passes "A,B" as one path.

.PARAMETER OutputDir
    Folder to write results into. Default: .\yara_results

.PARAMETER Format
    yr output format: text, json or ndjson. Default: text

.PARAMETER KeepArchive
    Keep the downloaded yr release zip in OutputDir, to reuse later with
    -YaraXArchive <OutputDir> (its SHA256 is checked again).

.PARAMETER YaraXArchive
    Use a local yr release zip instead of downloading: the file, or a folder
    holding it under its release name (e.g. a BigFix prefetch folder). Its
    SHA256 is still checked.

.PARAMETER MaxMB
    Skip files of MaxMB MB or larger; 0 = no limit. Default: 512, or 0 with -NoSkips

.PARAMETER Threads
    Number of yr scan threads. Default: 1 (2 finishes sooner, at about twice the peak CPU)

.PARAMETER ExcludePath
    Folders to skip, comma-separated (-ExcludePath D:\backup,E:\media). A
    folder that contains the target is not skipped.

.PARAMETER NoSkips
    Turn off the default skips listed above: system folders, non-executable
    file types and the size cap (unless -MaxMB is given). Empty files and
    online-only cloud files are still skipped. -ExcludePath still applies.
    To scan just one skipped folder, target it with -Path instead.

.PARAMETER Help
    Show this help.

.PARAMETER ExtraArgs
    Catch-all for arguments after -Path: those that are not options are more
    targets; an unknown option is a usage error (exit code 2).

.EXAMPLE
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\yara_x_scan_windows.ps1

    Scan all local fixed drives, writing results to .\yara_results.

.EXAMPLE
    .\yara_x_scan_windows.ps1 -Path C:\xampp, D:\web -OutputDir C:\Temp\yara -KeepArchive

.EXAMPLE
    .\yara_x_scan_windows.ps1 -Format ndjson -MaxMB 0

.NOTES
    Works with Windows PowerShell 5.1 and PowerShell 7+.
    To download:
      Invoke-WebRequest -UseBasicParsing -OutFile yara_x_scan_windows.ps1 https://raw.githubusercontent.com/jgstew/tools/master/powershell/yara_x_scan_windows.ps1
#>
# Status lines go to the console via Write-Host (the information stream since
# PS 5.0, so 6> can redirect them) and keep stdout free for callers.
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidUsingWriteHost', '', Justification = 'Console status output')]
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string[]]$Path,

    [string]$OutputDir = (Join-Path -Path (Get-Location).ProviderPath -ChildPath 'yara_results'),

    # Validated in the script body (not ValidateSet/[int]) so bad values exit with code 2
    [string]$Format = 'text',

    [switch]$KeepArchive,

    [string]$YaraXArchive,

    # Omitted = 512, or 0 with -NoSkips (see Invoke-Main)
    [string]$MaxMB,

    [string]$Threads = '1',

    [string[]]$ExcludePath,

    [switch]$NoSkips,

    [switch]$Help,

    # More targets, or unknown options (exit code 2 instead of a binding error)
    [Parameter(ValueFromRemainingArguments = $true, DontShow = $true)]
    [string[]]$ExtraArgs
)

Set-StrictMode -Version 3.0
$ErrorActionPreference = 'Stop'

$YaraXVersion = '1.22.0'
$YaraXAsset   = "yara-x-v$YaraXVersion-x86_64-pc-windows-msvc.zip"
$YaraXUrl     = "https://github.com/VirusTotal/yara-x/releases/download/v$YaraXVersion/$YaraXAsset"
# GitHub-computed asset digest for v1.22.0 (releases API, assets[].digest)
$YaraXSha256  = 'eac36a58699b94d3732a7fe1d8453fe89e0077bb18ac2c99b4c2ee102a431f2e'

# Same base list as NONBINARY_EXTS in bash/yara_x_scan_macos.sh: extensions of files
# that can't start with an executable header. The last two lines are Windows-only: debug
# symbols, installers/cabinets, import libraries, event logs, ESE databases;
# then (measured on a server: none of these held an executable) component and
# policy manifests, BigFix Fixlet files, VS extensions, app resources, crash
# dumps, WebAssembly and virtual disks.
$NonBinaryExtensions = @(
    'jpg', 'jpeg', 'png', 'gif', 'heic', 'tif', 'tiff', 'bmp', 'webp', 'ico', 'icns', 'svg', 'svgz',
    'mov', 'mp4', 'm4v', 'avi', 'mkv', 'mp3', 'm4a', 'aac', 'wav', 'aiff', 'caf', 'flac',  # codespell:ignore caf
    'pdf', 'zip', 'gz', 'tgz', 'xz', 'bz2', 'zst', '7z', 'rar', 'dmg', 'pkg', 'xip', 'iso', 'jar', 'whl',
    'docx', 'xlsx', 'pptx', 'doc', 'xls', 'ppt', 'pages', 'numbers', 'key',
    'txt', 'md', 'rst', 'json', 'js', 'mjs', 'cjs', 'ts', 'tsx', 'jsx', 'map', 'css', 'scss', 'html', 'htm',
    'xml', 'plist', 'strings', 'nib', 'car', 'py', 'pyc', 'rb', 'php', 'java', 'class', 'go', 'rs',
    'c', 'cc', 'cpp', 'h', 'hpp', 'm', 'swift', 'yml', 'yaml', 'toml', 'ini', 'csv', 'tsv', 'log',
    'sqlite', 'db', 'sqlite-wal', 'sqlite-shm', 'ttf', 'otf', 'woff', 'woff2', 'mo', 'po', 'lock', 'sum',
    'pdb', 'cab', 'msi', 'msp', 'nupkg', 'lib', 'cat', 'etl', 'evtx', 'edb', 'chm',
    'manifest', 'mum', 'mfl', 'adml', 'admx', 'fxf', 'vsix', 'pak', 'data', 'ttc', 'dmp', 'wasm', 'vhd', 'vhdx'
)

# System folders / files skipped on every scanned drive (see help for why)
# Program Files\WindowsApps stays in scope: MSIX/Store packages are installed software.
$SystemSkipDirs  = @('Windows\WinSxS', 'Windows\SoftwareDistribution', 'Windows\servicing', 'Windows\assembly',
                     'Windows\Microsoft.NET', 'ProgramData\Microsoft\Windows Defender', '$Recycle.Bin',
                     'System Volume Information')
# Skipped in every user profile on a scanned drive (see help)
$ProfileSkipDirs = @('AppData\Local\BigFix\Enterprise Console')
$SystemSkipFiles = @('pagefile.sys', 'hiberfil.sys', 'swapfile.sys')

# FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS.
# Numeric because .NET Framework's FileAttributes enum has no names for the last two.
$CloudAttributeMask = 0x1000 -bor 0x40000 -bor 0x400000

# ---- embedded YARA rule -----------------------------------------------------
# PHP, Node.js, Apache and nginx install detection + version, in one rule file
# so all are found in one scan. Copied from YARA/php/php_detect.yar,
# YARA/node/node_detect.yar, YARA/apache/apache_detect.yar and
# YARA/nginx/nginx_detect.yar by YARA/sync_rules.py - edit there, not here.
# The version is in the printed strings ($ver, $pv, $rel, $electron,
# $_module_ver, $fork).
$EmbeddedRule = @'
/*
  PHP install detection + version, all OSes (Linux ELF, Windows PE, macOS Mach-O).

  Deliberately broad: PHP_Binary_Broad flags anything that looks PHP-related so
  nothing is missed; the other rules carry the exact version string. Run with
  `yara -s` (or `yr scan -s`) to print the matched version text.

  Rules:
    PHP_Runtime_Version     - PHP core runtime; $ver holds the exact version,
                              incl. distro suffix (e.g. 8.1.2-1ubuntu2.27)
    PHP_Windows_VersionInfo - any PE whose version resource says ProductName=PHP
                              (php.exe, php-cgi.exe, php8ts.dll, ext\php_*.dll);
                              $pv holds ProductVersion
    PHP_Binary_Broad        - catch-all: any executable with any PHP marker

  No modules are imported so the rules also work in embedded YARA engines
  (osquery, EDRs) that are built without the pe/elf/macho modules.

  See README.md for tested samples and the API number -> branch table.
*/

// Condition copied from is_executable.yar by sync_rules.py - edit it there
private rule PHP_Detect_IsExecutable
{
  condition:
    // ELF executable (2) or shared object (3, also PIE executables); e_type is
    // in the byte order given by EI_DATA (1 = little, 2 = big endian)
    (uint32(0) == 0x464C457F and
      ((uint8(5) == 1 and (uint16(16) == 2 or uint16(16) == 3)) or
       (uint8(5) == 2 and (uint16be(16) == 2 or uint16be(16) == 3))))
    // PE: MZ header whose e_lfanew (0x3C) points at "PE\0\0"
    or (uint16(0) == 0x5A4D and uint32(uint32(0x3C)) == 0x00004550)
    // Mach-O 32/64 execute (2), dylib (6) or bundle (8, e.g. PHP extensions)
    or ((uint32(0) == 0xFEEDFACE or uint32(0) == 0xFEEDFACF) and
        (uint32(12) == 2 or uint32(12) == 6 or uint32(12) == 8))
    // same, byte-swapped (big-endian) Mach-O
    or ((uint32(0) == 0xCEFAEDFE or uint32(0) == 0xCFFAEDFE) and
        (uint32be(12) == 2 or uint32be(12) == 6 or uint32be(12) == 8))
    // Mach-O universal (CAFEBABE) with 1-19 architectures whose first slice
    // passes the thin Mach-O check above, so universal static libraries (.a),
    // object files and dSYMs are rejected. Java .class files also start with
    // CAFEBABE, but bytes 4-7 hold their class version (major >= 45), not an
    // architecture count. The header is big-endian; the first slice's offset
    // is at 16 (fat_arch.offset).
    or (uint32(0) == 0xBEBAFECA and uint32be(4) > 0 and uint32be(4) < 20 and
        (((uint32(uint32be(16)) == 0xFEEDFACE or uint32(uint32be(16)) == 0xFEEDFACF) and
          (uint32(uint32be(16) + 12) == 2 or uint32(uint32be(16) + 12) == 6 or
           uint32(uint32be(16) + 12) == 8)) or
         ((uint32(uint32be(16)) == 0xCEFAEDFE or uint32(uint32be(16)) == 0xCFFAEDFE) and
          (uint32be(uint32be(16) + 12) == 2 or uint32be(uint32be(16) + 12) == 6 or
           uint32be(uint32be(16) + 12) == 8))))
    // same for the rare 64-bit universal header (CAFEBABF): fat_arch_64.offset
    // is 8 bytes at 16; slices sit well below 4 GB, so its low half (20) is used
    or (uint32(0) == 0xBFBAFECA and uint32be(4) > 0 and uint32be(4) < 20 and
        (((uint32(uint32be(20)) == 0xFEEDFACE or uint32(uint32be(20)) == 0xFEEDFACF) and
          (uint32(uint32be(20) + 12) == 2 or uint32(uint32be(20) + 12) == 6 or
           uint32(uint32be(20) + 12) == 8)) or
         ((uint32(uint32be(20)) == 0xCEFAEDFE or uint32(uint32be(20)) == 0xCFFAEDFE) and
          (uint32be(uint32be(20) + 12) == 2 or uint32be(uint32be(20) + 12) == 6 or
           uint32be(uint32be(20) + 12) == 8))))
}

rule PHP_Runtime_Version
{
  meta:
    description = "PHP core runtime (CLI/CGI/FPM/mod_php/libphp/php*ts.dll/php8.dll/embedded); $ver = exact version"
    confidence = "high"
  strings:
    // Compile-time literal "X-Powered-By: PHP/" PHP_VERSION in main/SAPI.c.
    // Present regardless of expose_php. Suffix covers distro builds (8.1.2-1ubuntu2.27)
    // and pre-releases (8.5.0RC1).
    $ver = /X-Powered-By: PHP\/[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{1,3}[0-9A-Za-z.+~_-]{0,40}/
  condition:
    PHP_Detect_IsExecutable and $ver
}

rule PHP_Windows_VersionInfo
{
  meta:
    description = "Windows PE with PHP version resource; $pv = ProductVersion (exact version)"
    confidence = "high"
  strings:
    // UTF-16LE "ProductName" <NUL + 0-2 bytes alignment pad> "PHP\0"
    $pname = { 50 00 72 00 6F 00 64 00 75 00 63 00 74 00 4E 00 61 00 6D 00 65 00 [2-4] 50 00 48 00 50 00 00 00 }
    $pv = /ProductVersion\x00[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{1,3}[0-9A-Za-z.\-]{0,20}/ wide
  condition:
    // A real PE (MZ + PE signature). #pv >= 0 is always true: $pv is only
    // there so -s prints the version
    uint16(0) == 0x5A4D and PHP_Detect_IsExecutable and $pname and #pv >= 0
}

rule PHP_Binary_Broad
{
  meta:
    description = "Broad catch-all: executable containing any PHP runtime/extension marker"
    confidence = "medium"
  strings:
    $xpb    = "X-Powered-By: PHP/"
    $zend   = "Zend Engine v"
    // ZEND_MODULE_BUILD_ID, e.g. API20220829,NTS / API20250925,TS - also in extensions
    $api    = /API20[0-9]{6},N?TS/
    $pname  = { 50 00 72 00 6F 00 64 00 75 00 63 00 74 00 4E 00 61 00 6D 00 65 00 [2-4] 50 00 48 00 50 00 00 00 }
    $grp    = "The PHP Group" ascii wide
    $ini    = "php.ini"
    $fmt    = "PHP %s (%s)"
  condition:
    PHP_Detect_IsExecutable and
    (
      $xpb or $zend or $api or $pname
      or ($grp and ($ini or $fmt))
    )
}

/*
  Node.js install detection + version, all OSes (Linux ELF, Windows PE, macOS Mach-O).

  Finds standalone node / node.exe, distro libnode, and Node embedded in other
  software (Electron, single-executable applications, vercel/pkg, apps that
  bundle libnode). Deliberately broad: Node_Binary_Broad flags anything that
  looks Node-related so nothing is missed; the other rules carry the exact
  version string. Run with `yara -s` (or `yr scan -s`) to print the matched
  version text.

  Rules:
    Node_Runtime_Version  - Node runtime or a runtime embedding Node; $ver holds
                            the exact version (node.js/v22.23.4), or for pkg
                            builds with no inspector $rel (the release URL)
    Node_Electron_Version - Electron framework; $electron holds Electron's
                            version, $ver the embedded Node version (none
                            in very old Electron, around 2.x)
    Node_Binary_Broad     - catch-all: any executable with any Node marker,
                            incl. native addons (.node) and the distro node
                            launchers that load libnode

  Bun is not detected and not excluded: Bun-compiled executables match only
  Node_Binary_Broad (an accepted false positive, reported with no version).

  No modules are imported so the rules also work in embedded YARA engines
  (osquery, EDRs) that are built without the pe/elf/macho modules.

  See README.md for tested samples and the ABI number -> Node major table.
*/

// Condition copied from is_executable.yar by sync_rules.py - edit it there
private rule Node_Detect_IsExecutable
{
  condition:
    // ELF executable (2) or shared object (3, also PIE executables); e_type is
    // in the byte order given by EI_DATA (1 = little, 2 = big endian)
    (uint32(0) == 0x464C457F and
      ((uint8(5) == 1 and (uint16(16) == 2 or uint16(16) == 3)) or
       (uint8(5) == 2 and (uint16be(16) == 2 or uint16be(16) == 3))))
    // PE: MZ header whose e_lfanew (0x3C) points at "PE\0\0"
    or (uint16(0) == 0x5A4D and uint32(uint32(0x3C)) == 0x00004550)
    // Mach-O 32/64 execute (2), dylib (6) or bundle (8, e.g. PHP extensions)
    or ((uint32(0) == 0xFEEDFACE or uint32(0) == 0xFEEDFACF) and
        (uint32(12) == 2 or uint32(12) == 6 or uint32(12) == 8))
    // same, byte-swapped (big-endian) Mach-O
    or ((uint32(0) == 0xCEFAEDFE or uint32(0) == 0xCFFAEDFE) and
        (uint32be(12) == 2 or uint32be(12) == 6 or uint32be(12) == 8))
    // Mach-O universal (CAFEBABE) with 1-19 architectures whose first slice
    // passes the thin Mach-O check above, so universal static libraries (.a),
    // object files and dSYMs are rejected. Java .class files also start with
    // CAFEBABE, but bytes 4-7 hold their class version (major >= 45), not an
    // architecture count. The header is big-endian; the first slice's offset
    // is at 16 (fat_arch.offset).
    or (uint32(0) == 0xBEBAFECA and uint32be(4) > 0 and uint32be(4) < 20 and
        (((uint32(uint32be(16)) == 0xFEEDFACE or uint32(uint32be(16)) == 0xFEEDFACF) and
          (uint32(uint32be(16) + 12) == 2 or uint32(uint32be(16) + 12) == 6 or
           uint32(uint32be(16) + 12) == 8)) or
         ((uint32(uint32be(16)) == 0xCEFAEDFE or uint32(uint32be(16)) == 0xCFFAEDFE) and
          (uint32be(uint32be(16) + 12) == 2 or uint32be(uint32be(16) + 12) == 6 or
           uint32be(uint32be(16) + 12) == 8))))
    // same for the rare 64-bit universal header (CAFEBABF): fat_arch_64.offset
    // is 8 bytes at 16; slices sit well below 4 GB, so its low half (20) is used
    or (uint32(0) == 0xBFBAFECA and uint32be(4) > 0 and uint32be(4) < 20 and
        (((uint32(uint32be(20)) == 0xFEEDFACE or uint32(uint32be(20)) == 0xFEEDFACF) and
          (uint32(uint32be(20) + 12) == 2 or uint32(uint32be(20) + 12) == 6 or
           uint32(uint32be(20) + 12) == 8)) or
         ((uint32(uint32be(20)) == 0xCEFAEDFE or uint32(uint32be(20)) == 0xCFFAEDFE) and
          (uint32be(uint32be(20) + 12) == 2 or uint32be(uint32be(20) + 12) == 6 or
           uint32be(uint32be(20) + 12) == 8))))
}

rule Node_Runtime_Version
{
  meta:
    description = "Node.js runtime (node, node.exe, libnode, or a runtime embedding Node: Electron, SEA, pkg); $ver = exact Node version"
    confidence = "high"
  strings:
    // Inspector /json/version "Browser" value: "node.js/" NODE_VERSION. In
    // every official build 8.17.0-25.9.0, distro libnode, Electron and SEA.
    // A suffix only after "-" (-rc.1, -nightly...): the compiler can merge the
    // literal with the next string (linux-x64 24.22.1: "v24.22.1Protocol-...")
    $ver = /node\.js\/v[0-9]{1,2}\.[0-9]{1,3}\.[0-9]{1,3}(-[0-9A-Za-z.]{1,20})?/
    // process.release.sourceUrl / headersUrl. Also in Bun (Node compatibility),
    // so it only counts together with the NODE_MODULE ABI symbol, which Bun
    // lacks; needed for vercel/pkg builds, which have no inspector string.
    // No "not Bun" exclusion: it could hide a real Node binary whose embedded
    // JavaScript mentions Bun.
    $rel = /https:\/\/nodejs\.org\/download\/release\/v[0-9]{1,2}\.[0-9]{1,3}\.[0-9]{1,3}/
    // NODE_MODULE registration symbol, ABI = NODE_MODULE_VERSION (10.x and later)
    $abi = /node_register_module_v[0-9]{2,3}/
  condition:
    Node_Detect_IsExecutable and ($ver or ($rel and $abi))
}

rule Node_Electron_Version
{
  meta:
    description = "Electron framework (embeds Node.js); $electron = Electron version, $ver = embedded Node version"
    confidence = "high"
  strings:
    // Electron user agent. Both keep a "-" suffix (31.0.0-nightly.20240101), the
    // same as Node_Runtime_Version's $ver, so one file gives one node version
    $electron = /Electron\/[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}(-[0-9A-Za-z.]{1,20})?/
    $ver = /node\.js\/v[0-9]{1,2}\.[0-9]{1,3}\.[0-9]{1,3}(-[0-9A-Za-z.]{1,20})?/
    // Old Electron (2.x) has no node.js/v, only the NODE_MODULE registration
    // function; it is then reported by its Electron version alone
    $reg = "node_module_register"
  condition:
    Node_Detect_IsExecutable and $electron and ($ver or $reg)
}

rule Node_Binary_Broad
{
  meta:
    description = "Broad catch-all: Node runtime, libnode launcher, or native addon (.node)"
    confidence = "medium"
  strings:
    $ver    = "node.js/v"
    $rel    = "https://nodejs.org/download/release/v"
    $abi    = /node_register_module_v[0-9]{2,3}/   // NODE_MODULE ABI, also in addons
    $napi   = "napi_register_module_v1"              // N-API addon export
    $napiim = "napi_module_register"                 // N-API addon import
    $start  = "_ZN4node5StartEiPPc"                  // distro launcher importing node::Start from libnode
    $reg    = "node_module_register"                 // NODE_MODULE: legacy (non-N-API) addons, old runtimes
  condition:
    // Also matches Bun-compiled executables (release URL, N-API): an accepted
    // false positive, reported as "node unknown"
    Node_Detect_IsExecutable and any of them
}

/*
  Apache HTTP Server (httpd) + mod_http2 detection + version, all OSes (Linux
  ELF, Windows PE, macOS Mach-O).

  Signatures based on jeffschafer's Apache mod_http2 scanner. Run with
  `yara -s` (or `yr scan -s`) to print the matched version text.

  Rules:
    Apache_HTTPD_Version - the file holding the httpd core: httpd on Linux and
                           macOS, libhttpd.dll on Windows (httpd.exe is a small
                           launcher); $ver holds the exact version (Apache/2.4.67)
    Apache_HTTP2_Module  - mod_http2 (mod_http2.so, or httpd with it built in);
                           $_module_ver is a candidate module version only

  No modules are imported so the rules also work in embedded YARA engines
  (osquery, EDRs) that are built without the pe/elf/macho modules.
*/

// Condition copied from is_executable.yar by sync_rules.py - edit it there
private rule Apache_Detect_IsExecutable
{
  condition:
    // ELF executable (2) or shared object (3, also PIE executables); e_type is
    // in the byte order given by EI_DATA (1 = little, 2 = big endian)
    (uint32(0) == 0x464C457F and
      ((uint8(5) == 1 and (uint16(16) == 2 or uint16(16) == 3)) or
       (uint8(5) == 2 and (uint16be(16) == 2 or uint16be(16) == 3))))
    // PE: MZ header whose e_lfanew (0x3C) points at "PE\0\0"
    or (uint16(0) == 0x5A4D and uint32(uint32(0x3C)) == 0x00004550)
    // Mach-O 32/64 execute (2), dylib (6) or bundle (8, e.g. PHP extensions)
    or ((uint32(0) == 0xFEEDFACE or uint32(0) == 0xFEEDFACF) and
        (uint32(12) == 2 or uint32(12) == 6 or uint32(12) == 8))
    // same, byte-swapped (big-endian) Mach-O
    or ((uint32(0) == 0xCEFAEDFE or uint32(0) == 0xCFFAEDFE) and
        (uint32be(12) == 2 or uint32be(12) == 6 or uint32be(12) == 8))
    // Mach-O universal (CAFEBABE) with 1-19 architectures whose first slice
    // passes the thin Mach-O check above, so universal static libraries (.a),
    // object files and dSYMs are rejected. Java .class files also start with
    // CAFEBABE, but bytes 4-7 hold their class version (major >= 45), not an
    // architecture count. The header is big-endian; the first slice's offset
    // is at 16 (fat_arch.offset).
    or (uint32(0) == 0xBEBAFECA and uint32be(4) > 0 and uint32be(4) < 20 and
        (((uint32(uint32be(16)) == 0xFEEDFACE or uint32(uint32be(16)) == 0xFEEDFACF) and
          (uint32(uint32be(16) + 12) == 2 or uint32(uint32be(16) + 12) == 6 or
           uint32(uint32be(16) + 12) == 8)) or
         ((uint32(uint32be(16)) == 0xCEFAEDFE or uint32(uint32be(16)) == 0xCFFAEDFE) and
          (uint32be(uint32be(16) + 12) == 2 or uint32be(uint32be(16) + 12) == 6 or
           uint32be(uint32be(16) + 12) == 8))))
    // same for the rare 64-bit universal header (CAFEBABF): fat_arch_64.offset
    // is 8 bytes at 16; slices sit well below 4 GB, so its low half (20) is used
    or (uint32(0) == 0xBFBAFECA and uint32be(4) > 0 and uint32be(4) < 20 and
        (((uint32(uint32be(20)) == 0xFEEDFACE or uint32(uint32be(20)) == 0xFEEDFACF) and
          (uint32(uint32be(20) + 12) == 2 or uint32(uint32be(20) + 12) == 6 or
           uint32(uint32be(20) + 12) == 8)) or
         ((uint32(uint32be(20)) == 0xCEFAEDFE or uint32(uint32be(20)) == 0xCFFAEDFE) and
          (uint32be(uint32be(20) + 12) == 2 or uint32be(uint32be(20) + 12) == 6 or
           uint32be(uint32be(20) + 12) == 8))))
}

rule Apache_HTTPD_Version
{
  meta:
    description = "Apache httpd core (httpd, libhttpd.dll); $ver = server version"
    confidence = "high"
  strings:
    // AP_SERVER_BASEVERSION ("Apache" "/" AP_SERVER_BASEREVISION), one literal
    // in the core. Also in other software (user agent lists, proxies), so it
    // only counts together with a $core marker. Modules built against httpd
    // (mod_ssl, mod_proxy) have it too.
    $ver = /Apache\/2\.[0-9]{1,2}\.[0-9]{1,3}/
    // Only in the core: the directive name from its command table, and its
    // error message when the host name can't be resolved (AH00558 in 2.4).
    // The directive name as a whole C string: mod_security2 has "ServerTokens"
    // in a message, and "ModSecurity for Apache/2.9.7" matches $ver
    $core1 = "\x00ServerTokens\x00"
    $core2 = "Could not reliably determine the server's fully qualified domain name"
  condition:
    Apache_Detect_IsExecutable and $ver and any of ($core*)
}

rule Apache_HTTP2_Module
{
  meta:
    description = "Apache mod_http2; $_module_ver = candidate module version"
    confidence = "high"
  strings:
    // Not "http2_module": it is also inside mod_proxy_http2's proxy_http2_module
    $module_identity = "mod_http2_init_counter"
    $module_log = "mod_http2 (v%s, feats="
    // MOD_HTTP2_VERSION as a bare C string, reported as the mod_http2 version.
    // Candidate evidence only: any bare "2.x.y" string matches, and the same
    // mod_http2 version ships with several httpd releases. Optional - the
    // leading "_" lets it go unused in the condition while `-s` still prints it.
    // A suffix only after "-": RHEL's separate mod_http2 package has "2.0.26-git"
    $_module_ver = /\x002\.[0-9]\.[0-9]{1,3}(-[0-9A-Za-z.]{1,20})?\x00/
  condition:
    Apache_Detect_IsExecutable and
    ($module_identity or $module_log)
}

/*
  nginx detection + version, all OSes (Linux ELF, Windows PE, macOS Mach-O).

  nginx has no version metadata outside its own strings (no package-manager
  data inside the file, no PE version resource on Windows), but every build
  compiles its version into the "nginx -v" banner, "nginx version: "
  NGINX_VER_BUILD, so it is read from there. Run with `yara -s` (or
  `yr scan -s`) to print the matched version text.

  Rules:
    Nginx_Runtime_Version - nginx or freenginx; $ver holds the exact version
                            and any build suffix (nginx/1.24.0 (Ubuntu))
    Nginx_Fork_Version    - builds that rename NGINX_VER: OpenResty
                            (openresty/1.31.9.1), Tengine, Angie, or a custom
                            server name; $fork holds the name and its version
    Nginx_Binary_Broad    - catch-all: any nginx main binary, including one
                            whose banner was patched out

  Dynamic modules (ngx_*_module.so) are not reported: they carry the module
  signature but no version string, and the nginx binary that loads them is
  found anyway.

  No modules are imported so the rules also work in embedded YARA engines
  (osquery, EDRs) that are built without the pe/elf/macho modules.

  See README.md for tested samples.
*/

// Condition copied from is_executable.yar by sync_rules.py - edit it there
private rule Nginx_Detect_IsExecutable
{
  condition:
    // ELF executable (2) or shared object (3, also PIE executables); e_type is
    // in the byte order given by EI_DATA (1 = little, 2 = big endian)
    (uint32(0) == 0x464C457F and
      ((uint8(5) == 1 and (uint16(16) == 2 or uint16(16) == 3)) or
       (uint8(5) == 2 and (uint16be(16) == 2 or uint16be(16) == 3))))
    // PE: MZ header whose e_lfanew (0x3C) points at "PE\0\0"
    or (uint16(0) == 0x5A4D and uint32(uint32(0x3C)) == 0x00004550)
    // Mach-O 32/64 execute (2), dylib (6) or bundle (8, e.g. PHP extensions)
    or ((uint32(0) == 0xFEEDFACE or uint32(0) == 0xFEEDFACF) and
        (uint32(12) == 2 or uint32(12) == 6 or uint32(12) == 8))
    // same, byte-swapped (big-endian) Mach-O
    or ((uint32(0) == 0xCEFAEDFE or uint32(0) == 0xCFFAEDFE) and
        (uint32be(12) == 2 or uint32be(12) == 6 or uint32be(12) == 8))
    // Mach-O universal (CAFEBABE) with 1-19 architectures whose first slice
    // passes the thin Mach-O check above, so universal static libraries (.a),
    // object files and dSYMs are rejected. Java .class files also start with
    // CAFEBABE, but bytes 4-7 hold their class version (major >= 45), not an
    // architecture count. The header is big-endian; the first slice's offset
    // is at 16 (fat_arch.offset).
    or (uint32(0) == 0xBEBAFECA and uint32be(4) > 0 and uint32be(4) < 20 and
        (((uint32(uint32be(16)) == 0xFEEDFACE or uint32(uint32be(16)) == 0xFEEDFACF) and
          (uint32(uint32be(16) + 12) == 2 or uint32(uint32be(16) + 12) == 6 or
           uint32(uint32be(16) + 12) == 8)) or
         ((uint32(uint32be(16)) == 0xCEFAEDFE or uint32(uint32be(16)) == 0xCFFAEDFE) and
          (uint32be(uint32be(16) + 12) == 2 or uint32be(uint32be(16) + 12) == 6 or
           uint32be(uint32be(16) + 12) == 8))))
    // same for the rare 64-bit universal header (CAFEBABF): fat_arch_64.offset
    // is 8 bytes at 16; slices sit well below 4 GB, so its low half (20) is used
    or (uint32(0) == 0xBFBAFECA and uint32be(4) > 0 and uint32be(4) < 20 and
        (((uint32(uint32be(20)) == 0xFEEDFACE or uint32(uint32be(20)) == 0xFEEDFACF) and
          (uint32(uint32be(20) + 12) == 2 or uint32(uint32be(20) + 12) == 6 or
           uint32(uint32be(20) + 12) == 8)) or
         ((uint32(uint32be(20)) == 0xCEFAEDFE or uint32(uint32be(20)) == 0xCFFAEDFE) and
          (uint32be(uint32be(20) + 12) == 2 or uint32be(uint32be(20) + 12) == 6 or
           uint32be(uint32be(20) + 12) == 8))))
}

rule Nginx_Runtime_Version
{
  meta:
    description = "nginx (or freenginx) main binary; $ver = exact version, with any distro build suffix"
    confidence = "high"
  strings:
    // The "nginx -v" banner: "nginx version: " NGINX_VER_BUILD, i.e.
    // NGINX_VER ("nginx/" NGINX_VERSION) plus " (" NGX_BUILD ")" when the
    // build sets one, as Ubuntu does ("nginx/1.24.0 (Ubuntu)"). One literal in
    // every build checked, 1.14 through 1.31, on all three OSes. "Server: "
    // NGINX_VER and the error page footer hold the same version but not the
    // banner prefix, so they would add nothing.
    $ver = /nginx version: (nginx|freenginx)\/[0-9]{1,2}\.[0-9]{1,3}\.[0-9]{1,3}( \([0-9A-Za-z .+~_:\/-]{1,40}\))?/
    // Main-binary only, never in a dynamic module: the "nginx -V" line, there
    // in every version
    $conf = "configure arguments: "
    // NGX_MODULE_SIGNATURE: pointer, sig_atomic_t and time_t sizes, then one
    // flag per build feature (8,4,8,0000111111010111001111111111111110; 4,4,4,...
    // in the 32-bit Windows build). In every binary and dynamic module since
    // 1.9.11.
    $sig = /[48],[48],[48],[01]{20,48}/
  condition:
    // $conf keeps this working for nginx older than 1.9.11 (no $sig) and $sig
    // for a build with a trimmed -V; either one confirms the banner is nginx's
    Nginx_Detect_IsExecutable and $ver and ($conf or $sig)
}

rule Nginx_Fork_Version
{
  meta:
    description = "nginx-based server with its own NGINX_VER (OpenResty, Tengine, Angie, custom); $fork = name/version"
    confidence = "high"
  strings:
    // "<prog> version: <NAME>/<version>": OpenResty keeps the nginx prefix
    // ("nginx version: openresty/1.31.9.1"); Tengine and Angie are expected to
    // print their own name in both places. The version is the fork's own:
    // OpenResty's is the nginx core version plus its own release digit.
    // Starts at " version: ", not at <prog>: an optional leading word would
    // match again at every letter of it (nginx, ginx, inx, ...).
    $fork = / version: [A-Za-z][0-9A-Za-z_.-]{0,30}\/[0-9]{1,2}\.[0-9]{1,3}\.[0-9]{1,3}[0-9A-Za-z.+~_-]{0,20}/
    $conf = "configure arguments: "
    $sig  = /[48],[48],[48],[01]{20,48}/
  condition:
    // Both nginx markers: a fork's banner is a generic shape, so it only counts
    // in a binary that is unmistakably nginx. Plain nginx is left to
    // Nginx_Runtime_Version, so a file never gets two version lines.
    Nginx_Detect_IsExecutable and $fork and $conf and $sig and
    not Nginx_Runtime_Version
}

rule Nginx_Binary_Broad
{
  meta:
    description = "Broad catch-all: nginx (or nginx-based) main binary, with or without a readable version"
    confidence = "medium"
  strings:
    $conf  = "configure arguments: "
    // NGX_CONF_PATH, "conf/nginx.conf" by default; distros set /etc/nginx/nginx.conf
    $nconf = "nginx.conf"
    $sig   = /[48],[48],[48],[01]{20,48}/
  condition:
    // $sig says nginx; $conf / $nconf say main binary rather than a module
    Nginx_Detect_IsExecutable and $sig and ($conf or $nconf)
}
'@

$Utf8NoBom = New-Object -TypeName System.Text.UTF8Encoding -ArgumentList $false

function Write-ScanLog
{
    param([Parameter(Mandatory = $true)][string]$Message)
    Write-Host ('[{0}] {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message)
}

function Write-UsageError
{
    # Plain message on stderr, without the error-record noise of Write-Error
    param([Parameter(Mandatory = $true)][string]$Message)
    [Console]::Error.WriteLine("ERROR: $Message")
}

function Test-IsWindowsHost
{
    return [System.Environment]::OSVersion.Platform -eq [System.PlatformID]::Win32NT
}

function Test-IsAdministrator
{
    $principal = New-Object -TypeName System.Security.Principal.WindowsPrincipal -ArgumentList ([System.Security.Principal.WindowsIdentity]::GetCurrent())
    return $principal.IsInRole([System.Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Get-FixedDriveRoot
{
    # DriveType Fixed = Win32_LogicalDisk DriveType 3; skips network, removable, optical
    foreach ($drive in [System.IO.DriveInfo]::GetDrives())
    {
        if ($drive.DriveType -eq [System.IO.DriveType]::Fixed -and $drive.IsReady)
        {
            $drive.RootDirectory.FullName
        }
    }
}

function Test-PathWithin
{
    # True when $Child is $Parent or somewhere below it (case-insensitive, like NTFS)
    param([string]$Child, [string]$Parent)
    $c = $Child.TrimEnd('\', '/')
    $p = $Parent.TrimEnd('\', '/')
    if ($c.Equals($p, [System.StringComparison]::OrdinalIgnoreCase)) { return $true }
    return $c.StartsWith($p + [System.IO.Path]::DirectorySeparatorChar, [System.StringComparison]::OrdinalIgnoreCase)
}

function Get-YaraX
{
    # Downloads (or copies -ArchivePath), verifies and unpacks yr.exe into
    # $WorkDir; returns its path. With -KeepDir, the verified archive is also
    # copied there. Throws on any failure (the caller maps that to exit code 3).
    param(
        [Parameter(Mandatory = $true)][string]$WorkDir,
        [string]$ArchivePath,
        [string]$KeepDir
    )

    $zipPath = Join-Path -Path $WorkDir -ChildPath $YaraXAsset

    if ($ArchivePath)
    {
        # A folder holding the zip under its release name (BigFix prefetch), or the zip itself
        if (Test-Path -LiteralPath $ArchivePath -PathType Container)
        {
            $ArchivePath = Join-Path -Path $ArchivePath -ChildPath $YaraXAsset
        }
        if (-not (Test-Path -LiteralPath $ArchivePath -PathType Leaf))
        {
            throw "yr archive not found: $ArchivePath"
        }
        Write-ScanLog "Using local archive $ArchivePath"
        Copy-Item -LiteralPath $ArchivePath -Destination $zipPath -Force
    }
    else
    {
        # Windows PowerShell 5.1 may default to TLS 1.0/1.1, which GitHub refuses
        [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor [System.Net.SecurityProtocolType]::Tls12

        Write-ScanLog "Downloading $YaraXUrl"
        $oldProgress = $ProgressPreference
        $ProgressPreference = 'SilentlyContinue'  # the progress bar makes 5.1 downloads very slow
        try
        {
            for ($attempt = 1; $attempt -le 3; $attempt++)
            {
                try
                {
                    Invoke-WebRequest -Uri $YaraXUrl -OutFile $zipPath -UseBasicParsing -TimeoutSec 120
                    break
                }
                catch
                {
                    if ($attempt -eq 3) { throw "download failed: $($_.Exception.Message)" }
                    Write-ScanLog "Download attempt $attempt failed ($($_.Exception.Message)), retrying"
                    Start-Sleep -Seconds (2 * $attempt)
                }
            }
        }
        finally
        {
            $ProgressPreference = $oldProgress
        }
    }

    $actual = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $YaraXSha256)
    {
        throw "SHA256 mismatch for $YaraXAsset`n  expected: $YaraXSha256`n  actual:   $actual"
    }
    Write-ScanLog "SHA256 verified: $actual"

    if ($KeepDir)
    {
        # A failed copy only costs a download next time, so it doesn't stop the scan
        try
        {
            Copy-Item -LiteralPath $zipPath -Destination $KeepDir -Force
            Write-ScanLog "Kept $(Join-Path -Path $KeepDir -ChildPath $YaraXAsset) (reuse with -YaraXArchive $KeepDir)"
        }
        catch
        {
            Write-ScanLog "WARNING: could not keep the archive in ${KeepDir}: $($_.Exception.Message)"
        }
    }

    $binDir = Join-Path -Path $WorkDir -ChildPath 'bin'
    try
    {
        Expand-Archive -LiteralPath $zipPath -DestinationPath $binDir -Force
    }
    catch
    {
        throw "failed to unpack ${YaraXAsset}: $($_.Exception.Message)"
    }
    $yr = Join-Path -Path $binDir -ChildPath 'yr.exe'
    if (-not (Test-Path -LiteralPath $yr -PathType Leaf))
    {
        throw 'yr.exe not found in archive'
    }
    return $yr
}

function Invoke-NativeToFile
{
    # Runs $FilePath with $Arguments; stdout bytes go to $StdoutPath unchanged
    # (no PowerShell re-encoding, so non-ASCII paths survive), stderr is returned.
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$StdoutPath
    )

    # ProcessStartInfo.ArgumentList is .NET Core only, so build a quoted string.
    # Our arguments are file paths and flags: no embedded quotes or trailing '\'.
    $psi = New-Object -TypeName System.Diagnostics.ProcessStartInfo
    $psi.FileName = $FilePath
    $psi.Arguments = ($Arguments | ForEach-Object { if ($_ -match '[\s"]') { '"' + $_ + '"' } else { $_ } }) -join ' '
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardErrorEncoding = $Utf8NoBom

    $process = [System.Diagnostics.Process]::Start($psi)
    # Background scan: keep the machine responsive. Best effort; yr runs either way.
    try { $process.PriorityClass = [System.Diagnostics.ProcessPriorityClass]::BelowNormal } catch { $null = $_ }
    # Read stderr asynchronously so neither pipe can fill up and block yr
    $stderrTask = $process.StandardError.ReadToEndAsync()
    $out = [System.IO.File]::Create($StdoutPath)
    try
    {
        $process.StandardOutput.BaseStream.CopyTo($out)
    }
    finally
    {
        $out.Dispose()
    }
    $process.WaitForExit()
    return [pscustomobject]@{
        ExitCode = $process.ExitCode
        Stderr   = $stderrTask.Result
    }
}

function ConvertTo-ExtendedPath
{
    # C:\x -> \\?\C:\x, \\server\share -> \\?\UNC\server\share. The prefix turns off
    # Win32 path parsing: no MAX_PATH (260) limit, even with LongPathsEnabled=0
    # and on .NET Framework, and trailing dots/spaces in names are kept.
    param([Parameter(Mandatory = $true)][string]$Path)
    if ($Path.StartsWith('\\?\')) { return $Path }
    if ($Path.StartsWith('\\')) { return '\\?\UNC\' + $Path.Substring(2) }
    return '\\?\' + $Path
}

function Get-ScanFile
{
    <#
    Walks $Root with an explicit stack (fast, and one unreadable folder doesn't
    stop the walk) and writes the files to scan to $ListWriter, one per line.
    Returns counters for the skips.

    A folder that fails with "not found" / "path too long" before any entry was
    read (path over 260 chars, or a name ending in '.' or ' ') is listed again
    with the \\?\ prefix; everything below it keeps the prefix, which yr
    accepts, so those paths appear as \\?\C:\... in the results.
    #>
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [Parameter(Mandatory = $true)][System.IO.TextWriter]$ListWriter,
        [Parameter(Mandatory = $true)][System.IO.TextWriter]$LogWriter,
        [System.Collections.Generic.HashSet[string]]$SkipDirs,
        [System.Collections.Generic.HashSet[string]]$SkipRootFiles,
        [System.Collections.Generic.HashSet[string]]$SkipExtensions,
        [long]$MaxBytes = 0,
        [bool]$SkipCloud = $true
    )

    $stats = [pscustomobject]@{ Listed = 0L; SizeSkipped = 0L; ExtSkipped = 0L; EmptySkipped = 0L; CloudSkipped = 0L; LinksSkipped = 0L; Errors = 0L }
    $dirAttr = [int][System.IO.FileAttributes]::Directory
    $reparseAttr = [int][System.IO.FileAttributes]::ReparsePoint

    # Windows only: retry a folder that "doesn't exist" or is "too long" with the
    # \\?\ prefix (see Get-ScanFile help); never on other OSes or twice
    $canExtend = [System.IO.Path]::DirectorySeparatorChar -eq '\'

    $stack = New-Object -TypeName 'System.Collections.Generic.Stack[string]'
    $stack.Push($Root)
    while ($stack.Count -gt 0)
    {
        $dir = $stack.Pop()
        $isDriveRoot = $dir -eq [System.IO.Path]::GetPathRoot($dir)
        $attempt = $dir
        $seen = 0
        while ($null -ne $attempt)
        {
            $retry = $null
            try
            {
                $dirInfo = New-Object -TypeName System.IO.DirectoryInfo -ArgumentList $attempt
                # Lazy enumeration: Attributes and Length come from the directory
                # listing itself, no extra per-file system call
                foreach ($entry in $dirInfo.EnumerateFileSystemInfos())
                {
                    $seen++
                    $attr = [int]$entry.Attributes
                    if ($attr -band $dirAttr)
                    {
                        if ($null -ne $SkipDirs -and $SkipDirs.Contains($entry.FullName)) { continue }
                        # Junctions, directory symlinks and volume mount points have a
                        # LinkType; other reparse folders (OneDrive) are real folders.
                        # LinkType is a PowerShell extended property (5.0+); if it is
                        # missing, treat every reparse folder as a link to be safe.
                        if ($attr -band $reparseAttr)
                        {
                            $linkType = $entry.PSObject.Properties['LinkType']
                            if ($null -eq $linkType -or $linkType.Value)
                            {
                                $stats.LinksSkipped++
                                continue
                            }
                        }
                        if ($SkipCloud -and ($attr -band $CloudAttributeMask))
                        {
                            $stats.CloudSkipped++
                            continue
                        }
                        $stack.Push($entry.FullName)
                        continue
                    }

                    if ($SkipCloud -and ($attr -band $CloudAttributeMask))
                    {
                        $stats.CloudSkipped++
                        continue
                    }
                    if ($isDriveRoot -and $null -ne $SkipRootFiles -and $SkipRootFiles.Contains($entry.Name)) { continue }
                    if ($null -ne $SkipExtensions)
                    {
                        $ext = $entry.Extension
                        if ($ext.Length -gt 1 -and $SkipExtensions.Contains($ext.Substring(1)))
                        {
                            $stats.ExtSkipped++
                            continue
                        }
                    }
                    if ($entry.Length -eq 0)
                    {
                        $stats.EmptySkipped++
                        continue
                    }
                    if ($MaxBytes -gt 0 -and $entry.Length -ge $MaxBytes)
                    {
                        $LogWriter.WriteLine("skipped (>= $($MaxBytes / 1MB) MB): $($entry.FullName)")
                        $stats.SizeSkipped++
                        continue
                    }
                    $ListWriter.WriteLine($entry.FullName)
                    $stats.Listed++
                }
            }
            catch
            {
                $cause = $_.Exception.GetBaseException()
                if ($canExtend -and $seen -eq 0 -and -not $attempt.StartsWith('\\?\') -and
                    ($cause -is [System.IO.DirectoryNotFoundException] -or $cause -is [System.IO.PathTooLongException]))
                {
                    $retry = ConvertTo-ExtendedPath -Path $attempt
                }
                else
                {
                    # Access denied, folder removed during the walk, ...
                    # Files listed before the error are kept.
                    $LogWriter.WriteLine("error listing ${attempt}: $($_.Exception.Message)")
                    $stats.Errors++
                }
            }
            $attempt = $retry
        }
    }
    return $stats
}

function ConvertTo-VersionSummary
{
    <#
    PowerShell port of YARA/versions.awk - keep in sync.
    Reads `yr scan --print-meta --print-strings` text output and returns sorted,
    unique "path<TAB>product<TAB>version" lines, one per product found in a
    file (php, node, electron, apache, mod_http2, nginx, freenginx, or an nginx
    fork's own name such as openresty). Versions: php from $ver / $pv; node
    from $ver, or from $rel (the release URL) when no $ver matched; electron
    from $electron; apache from $ver; mod_http2 from $_module_ver; nginx from
    $ver (freenginx/... is product freenginx); a fork from $fork
    (" version: openresty/1.31.9.1" is product openresty, with no extra
    "nginx unknown" line). Matched files with no version string get "unknown".
    #>
    param([Parameter(Mandatory = $true)][string]$RawPath)

    # rule line: "<RULE> <path>", or with --print-meta "<RULE> [k="v",...] <path>".
    # The meta pattern skips quoted values, so a ']' inside a description is fine.
    $ruleLine = [regex]'^(?<rule>PHP|Node|Apache_HTTP2|Apache|Nginx)_\S* (?:\[(?:"(?:[^"\\]|\\.)*"|[^\]"])*\] )?(?<path>.*)$'
    # string line: "0xOFFSET:LENGTH:$id: <matched text>"
    $stringLine = [regex]':\$(?<id>ver|pv|rel|electron|_module_ver|fork): '
    $version = [regex]'[0-9]+\.[0-9]+\.[0-9]+[0-9A-Za-z.+~_-]*'
    # product per rule-name prefix (the ruleLine "rule" group)
    $products = @{ PHP = 'php'; Node = 'node'; Apache = 'apache'; Apache_HTTP2 = 'mod_http2'; Nginx = 'nginx' }

    $results = New-Object -TypeName 'System.Collections.Generic.HashSet[string]' -ArgumentList ([System.StringComparer]::Ordinal)
    # "path<TAB>product" keys: matched, versioned, and $rel versions per key
    $seen = New-Object -TypeName 'System.Collections.Generic.List[string]'
    $versioned = New-Object -TypeName 'System.Collections.Generic.HashSet[string]' -ArgumentList ([System.StringComparer]::Ordinal)
    $relVersions = New-Object -TypeName 'System.Collections.Generic.List[string]'
    $file = $null
    $product = $null

    $reader = New-Object -TypeName System.IO.StreamReader -ArgumentList $RawPath, $Utf8NoBom
    try
    {
        while ($null -ne ($line = $reader.ReadLine()))
        {
            $m = $ruleLine.Match($line)
            if ($m.Success)
            {
                $file = $m.Groups['path'].Value
                $product = $products[$m.Groups['rule'].Value]
                $seen.Add("$file`t$product")
                continue
            }
            $s = $stringLine.Match($line)
            if ($null -ne $file -and $s.Success)
            {
                # UTF-16 matches ($pv) are printed with escaped NULs: 8\x00.\x002\x00...
                $text = $line.Replace('\x00', '')
                $space = $text.IndexOf(' ')
                $text = $text.Substring($space + 1)
                # nginx-based products named in the banner: "<name>/<version>"
                $p = $product
                if ($s.Groups['id'].Value -eq 'fork')
                {
                    $text = $text -replace '^ version: ', ''
                    $slash = $text.IndexOf('/')
                    $p = $text.Substring(0, $slash).ToLowerInvariant()
                    $text = $text.Substring($slash + 1)
                }
                elseif ($product -eq 'nginx' -and $text.Contains('freenginx/')) { $p = 'freenginx' }
                $v = $version.Match($text)
                if (-not $v.Success) { continue }
                switch ($s.Groups['id'].Value)
                {
                    'electron' { [void]$results.Add("$file`telectron`t$($v.Value)") }
                    'rel' { $relVersions.Add("$file`t$product`t$($v.Value)") }
                    default
                    {
                        [void]$results.Add("$file`t$p`t$($v.Value)")
                        [void]$versioned.Add("$file`t$product")
                    }
                }
            }
        }
    }
    finally
    {
        $reader.Dispose()
    }
    foreach ($r in $relVersions)
    {
        $key = $r.Substring(0, $r.LastIndexOf("`t"))
        if (-not $versioned.Contains($key)) { [void]$results.Add($r) }
    }
    foreach ($key in $seen)
    {
        if ($versioned.Contains($key)) { continue }
        $prefix = "$key`t"
        $fromRel = $false
        foreach ($r in $relVersions) { if ($r.StartsWith($prefix, [System.StringComparison]::Ordinal)) { $fromRel = $true; break } }
        if (-not $fromRel) { [void]$results.Add("$key`tunknown") }
    }
    $sorted = [string[]]@($results)
    [System.Array]::Sort($sorted, [System.StringComparer]::Ordinal)
    return , $sorted
}

function Invoke-Main
{
    # Takes the script's parameters explicitly (dot-sourced tests call it the
    # same way) and returns the exit code
    param(
        [string[]]$Path,
        [string]$OutputDir,
        [string]$Format,
        [switch]$KeepArchive,
        [string]$YaraXArchive,
        [string]$MaxMB,
        [string]$Threads = '1',
        [string[]]$ExcludePath,
        [switch]$NoSkips,
        [switch]$Help,
        [string[]]$ExtraArgs
    )

    if ($Help)
    {
        Get-Help -Name $PSCommandPath -Full | Out-String | Write-Host
        return 0
    }

    # ---- options --------------------------------------------------------------
    # powershell.exe -File can't pass arrays ("-Path A,B" arrives as one string),
    # so extra arguments that aren't options are more targets: -Path A B
    $allPaths = @($Path | Where-Object { $_ })
    $extra = @($ExtraArgs | Where-Object { $_ })
    foreach ($extraArg in $extra)
    {
        if ($extraArg.StartsWith('-'))
        {
            Write-UsageError "Unknown argument: $extraArg (see -Help)"
            return 2
        }
        $allPaths += $extraArg
    }
    $Format = $Format.ToLowerInvariant()
    if ($Format -notin @('text', 'json', 'ndjson'))
    {
        Write-UsageError "Invalid -Format '$Format' (use text, json or ndjson)."
        return 2
    }
    # -NoSkips lifts the size cap too, unless -MaxMB is given
    if (-not $PSBoundParameters.ContainsKey('MaxMB')) { $MaxMB = if ($NoSkips) { '0' } else { '512' } }
    if ($MaxMB -notmatch '^[0-9]{1,7}$')
    {
        Write-UsageError "Invalid -MaxMB '$MaxMB' (whole number of MB, 0 = no limit)."
        return 2
    }
    $maxBytes = [long]$MaxMB * 1MB
    if ($Threads -notmatch '^[0-9]{1,3}$' -or [int]$Threads -lt 1)
    {
        Write-UsageError "Invalid -Threads '$Threads' (number of threads, 1 or more)."
        return 2
    }

    if (-not (Test-IsWindowsHost))
    {
        Write-UsageError 'This script is for Windows only (see bash/ for macOS and Linux).'
        return 2
    }

    $targets = @()
    if ($allPaths.Count -gt 0)
    {
        foreach ($p in $allPaths)
        {
            if (-not (Test-Path -LiteralPath $p))
            {
                Write-UsageError "Target path does not exist: $p"
                return 2
            }
            # Full provider path; trailing separator kept only on a drive root
            $full = (Resolve-Path -LiteralPath $p).ProviderPath
            if ($full -ne [System.IO.Path]::GetPathRoot($full)) { $full = $full.TrimEnd('\', '/') }
            $targets += $full
        }
    }
    else
    {
        $targets = @(Get-FixedDriveRoot)
        if ($targets.Count -eq 0)
        {
            Write-UsageError 'No local fixed drives found.'
            return 2
        }
    }

    # ---- output files ---------------------------------------------------------
    if (-not (Test-Path -LiteralPath $OutputDir -PathType Container))
    {
        $null = New-Item -Path $OutputDir -ItemType Directory -Force
    }
    $OutputDir = (Resolve-Path -LiteralPath $OutputDir).ProviderPath
    $hostName = [System.Environment]::MachineName
    $timestamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $resultBase = Join-Path -Path $OutputDir -ChildPath "yara_results_${hostName}_$timestamp"
    $summaryFile = $null
    if ($Format -eq 'text')
    {
        $resultFile = "$resultBase.raw.text"
        $summaryFile = "$resultBase.text"
    }
    else
    {
        $resultFile = "$resultBase.$Format"
    }
    $logFile = Join-Path -Path $OutputDir -ChildPath "yara_scan_${hostName}_$timestamp.log"

    $workDir = Join-Path -Path ([System.IO.Path]::GetTempPath()) -ChildPath ('yara_x_scan_' + [guid]::NewGuid().ToString('N'))
    $null = New-Item -Path $workDir -ItemType Directory -Force
    $logWriter = New-Object -TypeName System.IO.StreamWriter -ArgumentList $logFile, $false, $Utf8NoBom
    try
    {
        # ---- download, verify, unpack -------------------------------------------
        try
        {
            $keepDir = $null
            if ($KeepArchive -and $YaraXArchive)
            {
                Write-ScanLog "Not keeping the archive (-KeepArchive): it is already local at $YaraXArchive"
            }
            elseif ($KeepArchive)
            {
                $keepDir = $OutputDir
            }
            $yr = Get-YaraX -WorkDir $workDir -ArchivePath $YaraXArchive -KeepDir $keepDir
            $yrVersion = (& $yr --version 2>&1 | Out-String).Trim()
            if ($LASTEXITCODE -ne 0) { throw "yr --version failed: $yrVersion" }
            Write-ScanLog "Unpacked $yrVersion"
        }
        catch
        {
            Write-ScanLog "ERROR: $($_.Exception.Message)"
            return 3
        }

        $ruleFile = Join-Path -Path $workDir -ChildPath 'embedded_rule.yar'
        [System.IO.File]::WriteAllText($ruleFile, $EmbeddedRule, $Utf8NoBom)

        # ---- build list of files to scan ------------------------------------------
        # Unattended background scan: the file walk (this process) runs at
        # BelowNormal like yr.exe (see Invoke-NativeToFile). Best effort.
        try { [System.Diagnostics.Process]::GetCurrentProcess().PriorityClass = [System.Diagnostics.ProcessPriorityClass]::BelowNormal } catch { $null = $_ }
        if (-not (Test-IsAdministrator))
        {
            Write-Warning 'Not running as Administrator - protected folders will be skipped (see log)'
        }

        $skipExt = $null
        if (-not $NoSkips)
        {
            $skipExt = New-Object -TypeName 'System.Collections.Generic.HashSet[string]' -ArgumentList ([string[]]$NonBinaryExtensions), ([System.StringComparer]::OrdinalIgnoreCase)
            Write-ScanLog 'Skipping non-executable file types (use -NoSkips to include)'
        }
        # Always, even with -NoSkips: reading online-only files would download them
        Write-ScanLog 'Skipping online-only cloud files'
        if ($maxBytes -gt 0)
        {
            Write-ScanLog "Skipping files of $MaxMB MB or more (use -MaxMB 0 to include)"
        }
        if (-not $NoSkips)
        {
            Write-ScanLog "Skipping system folders: $($SystemSkipDirs -join ', '), Users\*\$($ProfileSkipDirs -join ', Users\*\') (target one with -Path, or -NoSkips, to include)"
        }
        # powershell.exe -File passes "A,B" as one string, so split on commas here
        $excludeDirs = @()
        foreach ($x in @($ExcludePath | Where-Object { $_ } | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ }))
        {
            if (-not (Test-Path -LiteralPath $x -PathType Container))
            {
                Write-ScanLog "WARNING: -ExcludePath folder not found, ignored: $x"
                continue
            }
            $excludeDirs += (Resolve-Path -LiteralPath $x).ProviderPath.TrimEnd('\', '/')
        }

        $scanList = Join-Path -Path $workDir -ChildPath 'scan_list.txt'
        $listWriter = New-Object -TypeName System.IO.StreamWriter -ArgumentList $scanList, $false, $Utf8NoBom
        $listWriter.NewLine = "`n"
        $totals = @{ Listed = 0L; SizeSkipped = 0L; ExtSkipped = 0L; EmptySkipped = 0L; CloudSkipped = 0L; LinksSkipped = 0L; Errors = 0L }
        try
        {
            foreach ($target in $targets)
            {
                # An explicitly named file is always scanned
                if (Test-Path -LiteralPath $target -PathType Leaf)
                {
                    $listWriter.WriteLine($target)
                    $totals.Listed++
                    continue
                }

                # Never scan our own output (old results contain matched strings) or temp folder
                $skipDirs = New-Object -TypeName 'System.Collections.Generic.HashSet[string]' -ArgumentList ([System.StringComparer]::OrdinalIgnoreCase)
                foreach ($d in @($OutputDir, $workDir.TrimEnd('\', '/')))
                {
                    if (-not (Test-PathWithin -Child $target -Parent $d)) { [void]$skipDirs.Add($d) }
                }
                foreach ($d in $excludeDirs)
                {
                    if (Test-PathWithin -Child $target -Parent $d) { Write-ScanLog "Not skipping $d (-ExcludePath): it contains $target" }
                    else { [void]$skipDirs.Add($d); Write-ScanLog "Skipping $d (-ExcludePath)" }
                }
                $skipRootFiles = $null
                if (-not $NoSkips)
                {
                    $root = [System.IO.Path]::GetPathRoot($target)
                    $systemDirs = @($SystemSkipDirs | ForEach-Object { Join-Path -Path $root -ChildPath $_ })
                    foreach ($userProfile in @(Get-ChildItem -LiteralPath (Join-Path -Path $root -ChildPath 'Users') -Directory -Force -ErrorAction SilentlyContinue))
                    {
                        $systemDirs += @($ProfileSkipDirs | ForEach-Object { Join-Path -Path $userProfile.FullName -ChildPath $_ })
                    }
                    foreach ($d in $systemDirs)
                    {
                        # A skip whose folder contains the target is turned off
                        if (-not (Test-PathWithin -Child $target -Parent $d)) { [void]$skipDirs.Add($d) }
                    }
                    $skipRootFiles = New-Object -TypeName 'System.Collections.Generic.HashSet[string]' -ArgumentList ([string[]]$SystemSkipFiles), ([System.StringComparer]::OrdinalIgnoreCase)
                }

                Write-ScanLog "Listing files under $target"
                $stats = Get-ScanFile -Root $target -ListWriter $listWriter -LogWriter $logWriter `
                    -SkipDirs $skipDirs -SkipRootFiles $skipRootFiles -SkipExtensions $skipExt `
                    -MaxBytes $maxBytes -SkipCloud $true
                foreach ($k in @($totals.Keys)) { $totals[$k] += $stats.$k }
            }
        }
        finally
        {
            $listWriter.Dispose()
        }

        if ($totals.Errors -gt 0) { Write-ScanLog "$($totals.Errors) folder(s) could not be listed (see $logFile)" }
        if ($totals.LinksSkipped -gt 0) { Write-ScanLog "Did not follow $($totals.LinksSkipped) junction(s)/symlink(s)" }
        if ($totals.CloudSkipped -gt 0) { Write-ScanLog "Skipped $($totals.CloudSkipped) online-only cloud file(s)/folder(s)" }
        if ($totals.SizeSkipped -gt 0) { Write-ScanLog "Skipped $($totals.SizeSkipped) file(s) of $MaxMB MB or more (listed in $logFile)" }
        if ($null -ne $skipExt) { Write-ScanLog "Skipped $($totals.ExtSkipped) non-executable file type(s)" }
        if ($totals.EmptySkipped -gt 0) { Write-ScanLog "Skipped $($totals.EmptySkipped) empty file(s)" }
        Write-ScanLog "Found $($totals.Listed) file(s) to scan"

        # ---- scan -----------------------------------------------------------------
        Write-ScanLog "Scanning with $Threads thread(s) at low priority..."
        Write-ScanLog "Results: $resultFile"
        try
        {
            $scan = Invoke-NativeToFile -FilePath $yr -StdoutPath $resultFile -Arguments @(
                'scan', '--scan-list', '--print-meta', '--print-strings', '--threads', $Threads,
                '--output-format', $Format, $ruleFile, $scanList)
        }
        catch
        {
            Write-ScanLog "ERROR: could not run yr: $($_.Exception.Message)"
            return 4
        }
        # yr reports per-file errors (e.g. access denied, locked files) on stderr,
        # still scans the rest and exits 0; non-zero means the scan itself failed
        if ($scan.Stderr) { $logWriter.Write($scan.Stderr) }
        if ($scan.ExitCode -ne 0)
        {
            Write-ScanLog "ERROR: yr exited with code $($scan.ExitCode) (see $logFile)"
            return 4
        }

        if ($null -ne $summaryFile)
        {
            $lines = ConvertTo-VersionSummary -RawPath $resultFile
            [System.IO.File]::WriteAllLines($summaryFile, $lines, $Utf8NoBom)
            Write-ScanLog "Versions: $summaryFile ($($lines.Count) line(s))"
        }

        # Any output in text/ndjson mode means at least one match; json always prints an object
        if ($Format -eq 'json')
        {
            $matched = [bool](Select-String -LiteralPath $resultFile -Pattern '"rule"' -SimpleMatch -Quiet)
        }
        else
        {
            $matched = (Get-Item -LiteralPath $resultFile).Length -gt 0
        }
        if ($matched)
        {
            Write-ScanLog "MATCHES FOUND - see $resultFile"
            return 1
        }
        Write-ScanLog 'No matches.'
        return 0
    }
    finally
    {
        $logWriter.Dispose()
        $logItem = Get-Item -LiteralPath $logFile -ErrorAction SilentlyContinue
        if ($null -ne $logItem)
        {
            if ($logItem.Length -eq 0)
            {
                Remove-Item -LiteralPath $logFile -Force
            }
            else
            {
                $lineCount = @(Get-Content -LiteralPath $logFile).Count
                Write-ScanLog "$lineCount skip/warning/error line(s) in $logFile"
            }
        }
        Remove-Item -LiteralPath $workDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

# Dot-sourcing (". .\yara_x_scan_windows.ps1") only loads the functions, for testing
if ($MyInvocation.InvocationName -ne '.')
{
    $mainArgs = @{
        Path               = $Path
        OutputDir          = $OutputDir
        Format             = $Format
        KeepArchive        = $KeepArchive
        YaraXArchive       = $YaraXArchive
        MaxMB              = $MaxMB
        Threads            = $Threads
        ExcludePath        = $ExcludePath
        NoSkips            = $NoSkips
        Help               = $Help
        ExtraArgs          = $ExtraArgs
    }
    # Pass -MaxMB on only when given, so Invoke-Main can tell "omitted" from "-MaxMB ''"
    if (-not $PSBoundParameters.ContainsKey('MaxMB')) { $mainArgs.Remove('MaxMB') }
    exit (Invoke-Main @mainArgs)
}
