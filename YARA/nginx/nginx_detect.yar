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
