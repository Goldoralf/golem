# SPDX-License-Identifier: GPL-3.0-or-later
"""Une carte qui ne parle que S24_3LE (XR18, 2027-01-01) : bridge/roundtrip.py convertit lui-même, « hw: » ne le fait pas."""
import struct

from bridge import roundtrip as R


def test_24_bits_aller_retour():
    vals = [2 ** 31 - 256, -2 ** 31, 256, -256, 0]
    b = bytearray(struct.pack("<5i", *vals))
    packed = R._pack24(b)
    assert len(packed) == 15 and packed[:3] == b"\xff\xff\x7f"
    assert R._unpack24(packed) == b
