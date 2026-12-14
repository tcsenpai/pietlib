"""Conformance tests for pietlib.encoding v2 (decode_hex, Base64 pad/decode, Base58)."""

from __future__ import annotations

import base64
import unittest

from pietlib import (
    emit_char,
    emit_newline,
    out_num,
    push_const,
    seq,
)
from pietlib.encoding import (
    BASE58_ALPHABET,
    decode_base64_quad,
    decode_hex_byte,
    emit_base58_bytes,
    emit_base58_u32,
    emit_base64_bytes,
)
from tests.test_crypto_bits import run_npiet, run_npiet_and_pietcc


def _b58_ref(data: bytes) -> str:
    n_zeros = 0
    for b in data:
        if b == 0:
            n_zeros += 1
        else:
            break
    num = int.from_bytes(data, "big")
    out = []
    while num > 0:
        num, rem = divmod(num, 58)
        out.append(BASE58_ALPHABET[rem])
    return ("1" * n_zeros) + "".join(reversed(out))


class TestEncodingV2(unittest.TestCase):
    def assertDual(self, widget, expected: str) -> None:
        out_n, out_p = run_npiet_and_pietcc(widget)
        self.assertEqual(out_n, expected)
        self.assertEqual(out_p, expected)

    def test_decode_hex_byte(self) -> None:
        w = seq(
            push_const(ord("a")), push_const(ord("F")), decode_hex_byte(), out_num(), emit_char(","),
            push_const(ord("0")), push_const(ord("9")), decode_hex_byte(), out_num(), emit_char(","),
            push_const(ord("z")), push_const(ord("1")), decode_hex_byte(), out_num(), emit_char(","),
            push_const(ord("1")), push_const(ord("?")), decode_hex_byte(), out_num(),
            emit_newline(),
        )
        self.assertDual(w, "175,9,-1,-1\n")

    def test_emit_base64_bytes_with_padding(self) -> None:
        samples = [b"M", b"Ma", b"Man", b"piet!", b"Hello!"]
        parts = []
        for i, data in enumerate(samples):
            if i > 0:
                parts.append(emit_char("|"))
            parts.extend(push_const(b) for b in data)
            parts.append(emit_base64_bytes(len(data)))
        parts.append(emit_newline())
        expected = "|".join(base64.b64encode(d).decode() for d in samples) + "\n"
        self.assertDual(seq(*parts), expected)

    def test_decode_base64_quad(self) -> None:
        quads = ["TWFu", "TWE=", "TQ==", "T=AA", "T!AA"]
        parts = []
        for i, q in enumerate(quads):
            if i > 0:
                parts.append(emit_char("|"))
            parts.extend(push_const(ord(c)) for c in q)
            parts.append(decode_base64_quad())
            # [b0, b1, b2, count] -> print count, b2, b1, b0
            parts.extend(
                [
                    out_num(), emit_char(":"),
                    out_num(), emit_char(","),
                    out_num(), emit_char(","),
                    out_num(),
                ]
            )
        parts.append(emit_newline())
        # TWFu -> b"Man" (77,97,110), count=3 -> prints 3:110,97,77
        # TWE= -> b"Ma" (77,97,0), count=2 -> prints 2:0,97,77
        # TQ== -> b"M" (77,0,0), count=1 -> prints 1:0,0,77
        # T=AA / T!AA -> invalid -> -1:0,0,0
        expected = "3:110,97,77|2:0,97,77|1:0,0,77|-1:0,0,0|-1:0,0,0\n"
        self.assertDual(seq(*parts), expected)

    def test_emit_base58_u32_and_bytes(self) -> None:
        # Test u32 including 0 and >= 2^31 (npiet roll safety!)
        u32_vals = [0, 57, 58, 0xDEADBEEF]
        parts = []
        for i, v in enumerate(u32_vals):
            if i > 0:
                parts.append(emit_char(","))
            parts.append(push_const(v))
            parts.append(emit_base58_u32())
        parts.append(emit_newline())

        def b58_u32(x: int) -> str:
            if x == 0:
                return "1"
            out = []
            while x > 0:
                x, r = divmod(x, 58)
                out.append(BASE58_ALPHABET[r])
            return "".join(reversed(out))

        expected_u32 = ",".join(b58_u32(v) for v in u32_vals) + "\n"
        self.assertDual(seq(*parts), expected_u32)

        # Test byte-array Base58 (leading zeros, all zeros, multi-byte payload)
        byte_samples = [
            b"\x00\x00\x00",
            b"\x00\x01\x02",
            b"Hello!",
            bytes.fromhex("0000deadbeef"),
        ]
        bparts = []
        for i, data in enumerate(byte_samples):
            if i > 0:
                bparts.append(emit_char("|"))
            bparts.extend(push_const(b) for b in data)
            bparts.append(emit_base58_bytes(len(data)))
        bparts.append(emit_newline())
        expected_b = "|".join(_b58_ref(d) for d in byte_samples) + "\n"
        self.assertEqual(run_npiet(seq(*bparts)), expected_b)


if __name__ == "__main__":
    unittest.main()
