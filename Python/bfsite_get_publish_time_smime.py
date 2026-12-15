#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.9"
# dependencies = ["asn1crypto", "cryptography"]
# ///
"""
This python script takes 1 argument as a site gather url

It will read the S/MIME signature at the end of the gather payload
and print the signatures, the certificates in it, the site version,
and how long ago the site was signed.

Checks each signature's content digest and RSA signature, and which
certificates in the bundle signed which. The site certificate's issuer
(the BigFix registrar) is not in the bundle, so that last link is not checked.

Exit code: 0 if no validation errors, else the number of errors (max 255).
Expired certificates are reported but not counted as errors.

Run with: uv run bfsite_get_publish_time_smime.py <url>
Related: smime_read.py, bfsite_get_id.py
"""

import base64
import datetime
import hashlib
import re
import sys
import urllib.request

import asn1crypto.cms
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_der_public_key


def get_smime_signature(data):
    """return the PKCS7 signature in the site gather payload as DER bytes"""
    # signature is base64 after the pkcs7 part headers, up to the closing boundary
    match = re.search(
        rb"Content-Type: application/x-pkcs7-signature.*?\r?\n\r?\n(.+?)\r?\n--",
        data,
        re.S,
    )
    if not match:
        raise RuntimeError("No S/MIME signature found")
    return base64.b64decode(match.group(1))


def get_signed_content(data):
    """return the bytes the signatures cover: the first MIME part,
    without the line breaks next to its boundaries"""
    boundary = re.escape(re.search(rb'boundary="([^"]+)"', data).group(1))
    return re.search(
        rb"--" + boundary + rb"\r?\n(.*?)\r?\n--" + boundary, data, re.S
    ).group(1)


def get_bessite_version(data):
    """get bes site version, same as bfsite_get_version_modtime.py"""
    return int(re.search(rb"(?:\n|\r\n?)Version: (\d+)(?:\n|\r\n?)", data).group(1))


def get_signed_attr(signer_info, name):
    """return the first value of a signed attribute, or None"""
    for attr in signer_info["signed_attrs"]:
        if attr["type"].native == name:
            return attr["values"][0].native
    return None


def rsa_verify(cert, signature, message, hash_name):
    """True if signature over message is valid for cert's RSA public key"""
    key = load_der_public_key(cert.public_key.dump())
    try:
        key.verify(
            signature, message, padding.PKCS1v15(), getattr(hashes, hash_name.upper())()
        )
        return True
    except InvalidSignature:
        return False


def cert_signed_by(cert, certs):
    """describe which cert in the bundle signed this cert"""
    issuers = [i for i in certs if i.subject == cert.issuer]
    if not issuers:
        return "issuer not in bundle"
    for issuer in issuers:
        if rsa_verify(
            issuer,
            cert["signature_value"].native,
            cert["tbs_certificate"].dump(),
            cert["signature_algorithm"].hash_algo,
        ):
            return f"verified by serial {issuer.serial_number}"
    return "SIGNATURE INVALID"


def print_certificates(certificates, signer_serials, bes_site_url, now):
    """print each certificate once, with a line per copy, and return the
    number of validation errors.
    BigFix includes the same certificate once per hash algorithm."""
    errors = 0
    certs = [c.chosen for c in certificates]
    groups = {}
    for cert in certs:
        groups.setdefault((cert.serial_number, cert.subject.dump()), []).append(cert)

    for (serial, _), copies in groups.items():
        cert = copies[0]
        print()
        subject = cert.subject.human_friendly
        site = re.search(r"Sitename:([^,;]+)", subject)
        if site:
            print("Site certificate:", site.group(1))
            gather = re.search(r"GatherURL:([^,;\s]+)", subject)
            if gather:
                # compare without the http/https scheme
                same = gather.group(1).split("://")[-1] == bes_site_url.split("://")[-1]
                errors += not same
                print(
                    "  Gather URL:   ",
                    gather.group(1),
                    "(matches)" if same else "(DOES NOT MATCH requested URL)",
                )
        else:
            role = " (signer)" if serial in signer_serials else ""
            print(f"Certificate: {subject}{role}")
        print("  Serial number:", serial)

        # use the earliest dates across copies, in case they ever differ
        not_before = min(
            x["tbs_certificate"]["validity"]["not_before"].native for x in copies
        )
        not_after = min(
            x["tbs_certificate"]["validity"]["not_after"].native for x in copies
        )
        print(f"  Valid:         {not_before} to {not_after}")
        days_left = (not_after - now).days
        if days_left < 0:
            print(f"  Expires in:    EXPIRED {-days_left} days ago")
        else:
            print(f"  Expires in:    {days_left} days")
        for x in copies:
            key = x.public_key
            signed_by = cert_signed_by(x, certs)
            errors += signed_by == "SIGNATURE INVALID"
            print(
                f"  Copy:          {x['signature_algorithm']['algorithm'].native}, "
                f"key {key.algorithm} {key.bit_size}, "
                f"issued by {x.issuer.native.get('common_name', x.issuer.human_friendly)}, "
                f"{signed_by}"
            )
    return errors


def main(bes_site_url):
    now = datetime.datetime.now(datetime.timezone.utc)
    print(f"BES Site URL: {bes_site_url}")
    with urllib.request.urlopen(bes_site_url) as response:
        data = response.read()
    signed_data = asn1crypto.cms.ContentInfo.load(get_smime_signature(data))["content"]
    content = get_signed_content(data)

    print()
    print("Signatures:", len(signed_data["signer_infos"]))
    errors = 0 if len(signed_data["signer_infos"]) else 1
    sign_times = []
    signer_serials = set()
    for signer_info in signed_data["signer_infos"]:
        digest_alg = signer_info["digest_algorithm"]["algorithm"].native
        sign_time = get_signed_attr(signer_info, "signing_time")
        if sign_time:
            sign_times.append(sign_time)
        serial = signer_info["sid"].chosen["serial_number"].native
        signer_serials.add(serial)

        # content is unchanged since signing
        digest_ok = hashlib.new(digest_alg, content).digest() == get_signed_attr(
            signer_info, "message_digest"
        )
        # RSA signature is over the signed attributes (which hold the digest),
        # re-tagged from [0] IMPLICIT to SET (0x31) as the CMS standard requires
        signed_attrs = b"\x31" + signer_info["signed_attrs"].dump()[1:]
        rsa_ok = any(
            rsa_verify(
                c.chosen, signer_info["signature"].native, signed_attrs, digest_alg
            )
            for c in signed_data["certificates"]
            if c.chosen.serial_number == serial
        )
        errors += (not digest_ok) + (not rsa_ok)
        print(
            f"  {digest_alg:<7} {sign_time}  serial {serial}  "
            f"digest {'OK' if digest_ok else 'MISMATCH'}  "
            f"RSA {'OK' if rsa_ok else 'INVALID'}"
        )

    errors += print_certificates(
        signed_data["certificates"], signer_serials, bes_site_url, now
    )

    print()
    print("BES Site Version:  ", get_bessite_version(data))
    if sign_times:
        newest = max(sign_times)
        print("Max signature time:", newest)
        age = now - newest
        hours = int(age.total_seconds() / 3600)
        print(f"Signed:             {hours} hours ago. ({age.days} days ago)")

    if errors:
        print()
        print(f"VALIDATION ERRORS: {errors}")
    # exit codes only go to 255, and 256 would wrap round to 0
    return min(errors, 255)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(main(sys.argv[1]))
    sys.exit(main("http://sync.bigfix.com/cgi-bin/bfgather/manvuln"))
