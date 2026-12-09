#!/usr/bin/env python3
"""Repack only the four original T34 positive cases for offline CI."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import stat
import sys
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

# Official libwps SourceForge transport published 2026-11-23. Its additional
# members are never extracted or supplied to a document parser. The four
# byte-for-byte original positives are attested by Actions job 130332726280.
SOURCE_SHA = "d18cf41de805f424e0b4587ac30b943aa568a32525121d7f4a732c036bef1670"
OUTPUT_SHA = "b1db5cfeb1d0d04f8e0f0b59534cc62642e97f3d391cc56a0bf96e77b0fa9da1"
ACCEPTED = (
    ("wps/Works-3.0-Windows-Works_for_Windows_2.0_Works_for_DOS_WP-various.wps",
     "604a0eed56fe48438be122fe181308bed8b4200201325110a1f923180d41f074"),
    ("wps/Works-4.5-Windows-2columns.wps",
     "49d52d6c9f532366f4565893e3924b8eddfd6ef193c1e6903fdb7aed3400788d"),
    ("wps/Works-2.00A-DOS-SIMPLE.WPS",
     "e4ff4a08411b088ca2e6ed9b0c993af5665c53c991ff5c8636571257d70df4b4"),
    ("wps/Works-4.5-Windows-Works_for_Windows_2.0_Works_for_DOS-various.wps",
     "3bc755128550a265722a7a423ee5a7094e302bb2a421dcf8a8d55a101225b8ab"),
)
MAX_TRANSPORT = 1_800_000
MAX_PROOF_ARCHIVE = 600_000
MAX_MEMBERS = 500
MAX_PROOF_BYTES = 60_000


def prepare(source: Path, destination: Path) -> None:
    if source.is_symlink() or not source.is_file():
        raise ValueError("Invalid Works upstream archive")
    with source.open("rb") as handle:
        raw = handle.read(MAX_TRANSPORT + 1)
    if len(raw) > MAX_TRANSPORT or sha256(raw).hexdigest() != SOURCE_SHA:
        raise ValueError("Works upstream archive SHA-256 or size mismatch")
    payload = BytesIO()
    total = 0
    with ZipFile(BytesIO(raw)) as upstream, ZipFile(payload, "w", allowZip64=False) as selected:
        members = upstream.infolist()
        if len(members) > MAX_MEMBERS:
            raise ValueError("Works upstream member count exceeded")
        for index, (name, digest) in enumerate(ACCEPTED, 1):
            matches = [member for member in members if member.filename == name]
            if len(matches) != 1:
                raise ValueError("Missing or duplicate approved Works member")
            member = matches[0]
            kind = stat.S_IFMT(member.external_attr >> 16)
            if (member.is_dir() or kind not in (0, stat.S_IFREG) or member.flag_bits & 1
                    or member.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                    or not 16 <= member.file_size <= MAX_PROOF_BYTES
                    or not member.compress_size or member.file_size > 100 * member.compress_size):
                raise ValueError("Approved Works member metadata invalid")
            total += member.file_size
            if total > MAX_PROOF_BYTES:
                raise ValueError("Approved Works member total exceeds proof budget")
            with upstream.open(member) as stream:
                data = stream.read(member.file_size + 1)
            if len(data) != member.file_size or sha256(data).hexdigest() != digest:
                raise ValueError("Approved Works member SHA-256 or size mismatch")
            item = ZipInfo(f"works-original-{index:02}.wps")
            item.create_system = 3
            item.external_attr = (stat.S_IFREG | 0o644) << 16
            selected.writestr(item, data)  # STORED, normalized metadata; reproducible.
    result = payload.getvalue()
    if len(result) > MAX_PROOF_ARCHIVE or sha256(result).hexdigest() != OUTPUT_SHA:
        raise ValueError("Prepared Works proof archive SHA-256 or size mismatch")
    with destination.open("xb") as output:
        output.write(result)
    print(f"T34_PREPARED {len(ACCEPTED)} verified originals, bytes={len(result)}, sha256={OUTPUT_SHA}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: prepare-t34-works-corpus.py UPSTREAM_ZIP OUTPUT_ZIP")
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
