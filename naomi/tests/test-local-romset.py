#!/usr/bin/env python3
"""Exercise local mwalk.zip extraction using synthetic CRC-matched ROM payloads."""
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "naomi" / "prepare-local-romset.py"
CHECKER = runpy.run_path(str(ROOT / "naomi" / "check-romset.py"))
EXPECTED = CHECKER["EXPECTED"]
CRCS = CHECKER["EXPECTED_CRC32"]


def crc_suffix(prefix: bytes, target: int) -> bytes:
    """Find four suffix bytes that make zlib.crc32(prefix + suffix) == target."""
    zero = b"\0" * 4
    base = zlib.crc32(prefix + zero) & 0xFFFFFFFF
    columns = []
    for bit in range(32):
        candidate = bytearray(4)
        candidate[bit // 8] = 1 << (bit % 8)
        columns.append((zlib.crc32(prefix + candidate) & 0xFFFFFFFF) ^ base)

    basis = {}
    for bit, column in enumerate(columns):
        value, mask = column, 1 << bit
        while value:
            pivot = value.bit_length() - 1
            if pivot in basis:
                value ^= basis[pivot][0]
                mask ^= basis[pivot][1]
            else:
                basis[pivot] = (value, mask)
                break

    value, mask = target ^ base, 0
    while value:
        pivot = value.bit_length() - 1
        if pivot not in basis:
            raise AssertionError("CRC32 suffix matrix is singular")
        value ^= basis[pivot][0]
        mask ^= basis[pivot][1]

    suffix = bytearray(4)
    for bit in range(32):
        if (mask >> bit) & 1:
            suffix[bit // 8] |= 1 << (bit % 8)
    result = bytes(suffix)
    assert zlib.crc32(prefix + result) & 0xFFFFFFFF == target
    return result


def payload(name: str) -> bytes:
    size = EXPECTED[name]
    prefix = bytes(size - 4)
    return prefix + crc_suffix(prefix, CRCS[name])


def run(archive: Path, destination: Path, success: bool):
    result = subprocess.run(
        [sys.executable, str(HELPER), str(archive), str(destination)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if success and result.returncode != 0:
        raise AssertionError(result.stdout)
    if not success and result.returncode == 0:
        raise AssertionError("Invalid archive was unexpectedly accepted")
    return result.stdout


def main():
    with tempfile.TemporaryDirectory(prefix="lindelani-romset-test-") as temp:
        root = Path(temp)
        valid_zip = root / "valid.zip"
        with zipfile.ZipFile(valid_zip, "w", compression=zipfile.ZIP_STORED) as archive:
            for name in EXPECTED:
                archive.writestr("nested/path/" + name, payload(name))

        destination = root / "extracted"
        output = run(valid_zip, destination, True)
        assert "Validated and extracted all 19" in output
        for name in EXPECTED:
            data = (destination / name).read_bytes()
            assert len(data) == EXPECTED[name]
            assert zlib.crc32(data) & 0xFFFFFFFF == CRCS[name]

        bad_zip = root / "bad-crc.zip"
        first = next(iter(EXPECTED))
        with zipfile.ZipFile(bad_zip, "w") as archive:
            archive.writestr(first, bytes(EXPECTED[first]))
        bad_dest = root / "bad-output"
        assert "CRC32 mismatch" in run(bad_zip, bad_dest, False)
        assert not bad_dest.exists()

        duplicate_zip = root / "duplicate.zip"
        good_payload = payload(first)
        with zipfile.ZipFile(duplicate_zip, "w") as archive:
            archive.writestr(first, good_payload)
            archive.writestr("nested/" + first, good_payload)
        duplicate_dest = root / "duplicate-output"
        assert "Duplicate ROM filename" in run(duplicate_zip, duplicate_dest, False)
        assert not duplicate_dest.exists()

    print("Local mwalk.zip extraction, size/CRC validation, and duplicate rejection passed.")


if __name__ == "__main__":
    main()
