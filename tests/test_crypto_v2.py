"""Conformance tests for pietlib.crypto v2: xorshift32, multi-block SHA-256, HMAC-SHA256, AES-128 decrypt."""

from __future__ import annotations

import hashlib
import hmac
import unittest

from pietlib import (
    emit_char,
    emit_hex_u32,
    emit_newline,
    push_const,
    read_num,
    seq,
)
from pietlib.aes import aes128_decrypt_block, aes128_emit_block
from pietlib.crypto import (
    hmac_sha256,
    hmac_sha256_prepare,
    sha256_blocks,
    sha256_emit_digest,
    sha256_pad_blocks,
    xorshift32,
)
from tests.test_crypto_bits import run_npiet, run_npiet_and_pietcc


class TestCryptoV2(unittest.TestCase):
    def test_xorshift32(self) -> None:
        s = 2463534242
        expected_vals = []
        cur = s
        for _ in range(4):
            cur ^= (cur << 13) & 0xFFFFFFFF
            cur ^= (cur >> 17) & 0xFFFFFFFF
            cur ^= (cur << 5) & 0xFFFFFFFF
            expected_vals.append(f"{cur:08x}")

        w = seq(
            push_const(s),
            xorshift32(), emit_hex_u32(),
        )
        # Chain 4 steps printing each
        from pietlib import dup, pop
        w = seq(
            push_const(s),
            xorshift32(), dup(), emit_hex_u32(), emit_char(","),
            xorshift32(), dup(), emit_hex_u32(), emit_char(","),
            xorshift32(), dup(), emit_hex_u32(), emit_char(","),
            xorshift32(), emit_hex_u32(),
            emit_newline(),
        )
        expected = ",".join(expected_vals) + "\n"
        out_n, out_p = run_npiet_and_pietcc(w)
        self.assertEqual(out_n, expected)
        self.assertEqual(out_p, expected)

    def test_sha256_multiblock_matches_hashlib(self) -> None:
        # 2-block message (>55 bytes)
        msg = b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"  # 56 bytes -> 2 blocks!
        blocks = sha256_pad_blocks(msg)
        self.assertEqual(len(blocks), 2)

        # Read 2 blocks in reverse order (block_2 then block_1), then num_blocks=2
        w = seq(
            *[read_num() for _ in range(32)],
            push_const(2),
            sha256_blocks(),
            sha256_emit_digest(),
            emit_newline(),
        )
        words_rev = blocks[1] + blocks[0]
        stdin_text = "\n".join(str(x) for x in words_rev) + "\n"
        expected = hashlib.sha256(msg).hexdigest() + "\n"
        self.assertEqual(run_npiet(w, stdin_text=stdin_text), expected)

    def test_hmac_sha256_matches_python_hmac(self) -> None:
        key = b"key"
        msg = b"The quick brown fox jumps over the lazy dog"
        k_words, msg_blocks = hmac_sha256_prepare(key, msg)
        self.assertEqual(len(msg_blocks), 1)

        w = seq(
            *[read_num() for _ in range(32)],
            hmac_sha256(),
            sha256_emit_digest(),
            emit_newline(),
        )
        stdin_text = "\n".join(str(x) for x in (k_words + msg_blocks[0])) + "\n"
        expected = hmac.new(key, msg, hashlib.sha256).hexdigest() + "\n"
        self.assertEqual(run_npiet(w, stdin_text=stdin_text), expected)

    def test_aes128_decrypt_matches_nist_fips197(self) -> None:
        w = seq(
            *[read_num() for _ in range(32)],
            aes128_decrypt_block(),
            aes128_emit_block(),
            emit_newline(),
        )
        vectors = [
            # NIST FIPS 197 Appendix B (ciphertext -> plaintext)
            (
                bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c"),
                bytes.fromhex("3925841d02dc09fbdc118597196a0b32"),
                "3243f6a8885a308d313198a2e0370734\n",
            ),
            # NIST FIPS 197 Appendix C.1 (ciphertext -> plaintext)
            (
                bytes.fromhex("000102030405060708090a0b0c0d0e0f"),
                bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a"),
                "00112233445566778899aabbccddeeff\n",
            ),
        ]
        for key, ct, expected in vectors:
            with self.subTest(key=key.hex()):
                stdin_text = "\n".join(str(b) for b in (key + ct)) + "\n"
                self.assertEqual(run_npiet(w, stdin_text=stdin_text), expected)


if __name__ == "__main__":
    unittest.main()
