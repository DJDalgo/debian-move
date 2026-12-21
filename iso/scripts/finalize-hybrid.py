"""Verify the hybrid image and remove only xorriso's trailing zero alignment bytes."""

import os
import stat
import struct
import sys
import zlib


def require(condition):
    if not condition:
        raise ValueError("The ISO, GPT or trailing padding is inconsistent. Image left unchanged.")


def gpt(image, lba, peer):
    image.seek(512 * lba)
    header = bytearray(image.read(512))
    require(len(header) == 512 and header[:8] == b"EFI PART")
    size, checksum = struct.unpack_from("<II", header, 12)
    header[16:20] = bytes(4)
    require(92 <= size <= 512 and zlib.crc32(header[:size]) == checksum)
    require(struct.unpack_from("<QQ", header, 24) == (lba, peer))
    start, count, entry, digest = struct.unpack_from("<QIII", header, 72)
    require(1 <= count <= 4096 and entry == 128 and 2 <= start < max(lba, peer))
    require(start * 512 + count * entry <= max(lba, peer) * 512)
    image.seek(start * 512)
    table = image.read(count * entry)
    require(len(table) == count * entry and zlib.crc32(table) == digest)
    return header[40:72], table


def finalize(image):
    metadata = os.fstat(image.fileno())
    require(stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1)
    image.seek(16 * 2048)
    descriptor = image.read(2048)
    require(len(descriptor) == 2048 and descriptor[:7] == b"\x01CD001\x01")
    blocks = struct.unpack_from("<I", descriptor, 80)[0]
    require(blocks == struct.unpack_from(">I", descriptor, 84)[0])
    require(descriptor[128:132] == b"\x00\x08\x08\x00")
    end = blocks * 2048
    require(32 * 2048 < end <= metadata.st_size <= end + 1024**2)
    last = end // 512 - 1
    require(gpt(image, 1, last) == gpt(image, last, 1))
    image.seek(end)
    require(image.read() == bytes(metadata.st_size - end))
    if end != metadata.st_size:
        image.truncate(end)
        os.fsync(image.fileno())
    print(f"Verified both GPT copies and ISO size ({end} bytes).")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].endswith(".iso"):
        raise SystemExit("Pass the temporary build ISO.")
    with os.fdopen(os.open(sys.argv[1], os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK), "r+b") as output:
        finalize(output)
