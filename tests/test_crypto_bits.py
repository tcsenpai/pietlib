"""Conformance tests for pietlib.bits, pietlib.encoding, and pietlib.crypto (including SHA-256)."""

from __future__ import annotations

import base64
import hashlib
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

from pietlib import (
    Widget,
    adler32_finish,
    adler32_init,
    adler32_step,
    aes128_emit_block,
    aes128_encrypt_block,
    and_bits,
    caesar_lower,
    crc32_finish,
    crc32_init,
    crc32_step,
    djb2_init,
    djb2_step,
    emit_base64_triple,
    emit_char,
    emit_hex_byte,
    emit_hex_u32,
    emit_newline,
    finalize_program,
    fnv1a_32_init,
    fnv1a_32_step,
    luhn_check_digit,
    mod_pow,
    not_bits,
    or_bits,
    out_char,
    out_num,
    pick,
    push_const,
    read_num,
    rotl_bits,
    rotr_bits,
    seq,
    sha256_block,
    sha256_emit_digest,
    sha256_pad_bytes,
    xor_bits,
    xor_byte,
    xor_low_byte,
    write_png,
)


def run_npiet(widget: Widget, stdin_text: str = "") -> str:
    grid = finalize_program(widget)
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "prog.png"
        write_png(grid, png, codel_size=1)
        return subprocess.run(
            ["npiet", "-q", str(png)],
            input=stdin_text,
            text=True,
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout


def run_npiet_and_pietcc(widget: Widget, stdin_text: str = "") -> tuple[str, str]:
    grid = finalize_program(widget)
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "prog.png"
        write_png(grid, png, codel_size=1)
        out_npiet = subprocess.run(
            ["npiet", "-q", str(png)],
            input=stdin_text,
            text=True,
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout
        raw_pietcc = subprocess.run(
            ["pietcc", "-s", "1", "-i", str(png)],
            input=stdin_text,
            text=True,
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout
        marker = "\nExecutionState {"
        out_pietcc = raw_pietcc.split(marker, 1)[0] if marker in raw_pietcc else raw_pietcc
        out_pietcc = out_pietcc.replace("Enter number: ", "")
        return out_npiet, out_pietcc


class TestBitsEncodingCrypto(unittest.TestCase):
    def test_bits_ops(self) -> None:
        a = 0xDEADBEEF
        b = 0xCAFEBABE
        w = seq(
            push_const(a), push_const(b), xor_bits(32), emit_hex_u32(), emit_char(","),
            push_const(a), push_const(b), and_bits(32), emit_hex_u32(), emit_char(","),
            push_const(a), push_const(b), or_bits(32), emit_hex_u32(), emit_char(","),
            push_const(a), not_bits(32), emit_hex_u32(), emit_char(","),
            push_const(a), rotr_bits(32, 7), emit_hex_u32(), emit_char(","),
            push_const(a), rotl_bits(32, 13), emit_hex_u32(), emit_char(","),
            push_const(a), push_const(0x5A), xor_low_byte(), emit_hex_u32(),
            emit_newline(),
        )
        rotr7 = ((a >> 7) | ((a & 0x7F) << 25)) & 0xFFFFFFFF
        rotl13 = (((a << 13) | (a >> 19)) & 0xFFFFFFFF)
        expected = (
            f"{a ^ b:08x},{a & b:08x},{a | b:08x},{(~a) & 0xFFFFFFFF:08x},"
            f"{rotr7:08x},{rotl13:08x},{a ^ 0x5A:08x}\n"
        )
        out_n, out_p = run_npiet_and_pietcc(w)
        self.assertEqual(out_n, expected)
        self.assertEqual(out_p, expected)

    def test_encoding_hex_and_base64(self) -> None:
        data = b"Man"
        w = seq(
            push_const(0x0A), emit_hex_byte(), emit_char(" "),
            push_const(data[0]), push_const(data[1]), push_const(data[2]),
            emit_base64_triple(),
            emit_newline(),
        )
        expected = f"0a {base64.b64encode(data).decode()}\n"
        out_n, out_p = run_npiet_and_pietcc(w)
        self.assertEqual(out_n, expected)
        self.assertEqual(out_p, expected)

    def test_mod_pow_rsa_roundtrip(self) -> None:
        # Toy RSA: p=61, q=53 -> n=3233, phi=3120, e=17, d=2753
        msg = 65
        n, e, d = 3233, 17, 2753
        w = seq(
            push_const(msg), push_const(e), push_const(n), mod_pow(),
            pick(1), out_num(), emit_char(" "),
            push_const(d), push_const(n), mod_pow(),
            out_num(), emit_newline(),
        )
        ct = pow(msg, e, n)
        expected = f"{ct} {msg}\n"
        out_n, out_p = run_npiet_and_pietcc(w)
        self.assertEqual(out_n, expected)
        self.assertEqual(out_p, expected)

    def test_adler32_djb2_fnv1a_crc32(self) -> None:
        msg = b"piet!"
        adler_w = seq(
            adler32_init(),
            *[seq(push_const(b), adler32_step()) for b in msg],
            adler32_finish(),
            emit_hex_u32(),
        )
        djb2_w = seq(
            djb2_init(),
            *[seq(push_const(b), djb2_step()) for b in msg],
            emit_hex_u32(),
        )
        fnv_w = seq(
            fnv1a_32_init(),
            *[seq(push_const(b), fnv1a_32_step()) for b in msg],
            emit_hex_u32(),
        )
        crc_w = seq(
            crc32_init(),
            *[seq(push_const(b), crc32_step()) for b in msg],
            crc32_finish(),
            emit_hex_u32(),
        )

        # Reference calculations
        exp_adler = zlib.adler32(msg) & 0xFFFFFFFF
        exp_djb2 = 5381
        for b in msg:
            exp_djb2 = (exp_djb2 * 33 + b) & 0xFFFFFFFF
        exp_fnv = 2166136261
        for b in msg:
            exp_fnv = ((exp_fnv ^ b) * 16777619) & 0xFFFFFFFF
        exp_crc = zlib.crc32(msg) & 0xFFFFFFFF

        w = seq(
            adler_w, emit_char(","),
            djb2_w, emit_char(","),
            fnv_w, emit_char(","),
            crc_w, emit_newline(),
        )
        expected = f"{exp_adler:08x},{exp_djb2:08x},{exp_fnv:08x},{exp_crc:08x}\n"
        out_n, out_p = run_npiet_and_pietcc(w)
        self.assertEqual(out_n, expected)
        self.assertEqual(out_p, expected)

    def test_caesar_xor_luhn(self) -> None:
        w = seq(
            push_const(ord("z")), caesar_lower(13), out_char(), emit_char(","),
            push_const(0x41), push_const(0x23), xor_byte(), out_num(), emit_char(","),
            push_const(67), luhn_check_digit(), out_num(),
            emit_newline(),
        )
        expected = f"m,{0x41 ^ 0x23},3\n"
        out_n, out_p = run_npiet_and_pietcc(w)
        self.assertEqual(out_n, expected)
        self.assertEqual(out_p, expected)

    def test_sha256_matches_hashlib(self) -> None:
        # Read 16 padded 32-bit words from stdin, run real FIPS 180-4 SHA-256 in Piet!
        w = seq(
            *[read_num() for _ in range(16)],
            sha256_block(),
            sha256_emit_digest(),
            emit_newline(),
        )
        for msg in (b"", b"abc", b"piet"):
            with self.subTest(msg=msg):
                words = sha256_pad_bytes(msg)
                stdin_text = "\n".join(str(x) for x in words) + "\n"
                expected = hashlib.sha256(msg).hexdigest() + "\n"
                out_n = run_npiet(w, stdin_text=stdin_text)
                self.assertEqual(out_n, expected)


    def test_aes128_matches_nist_fips197_vectors(self) -> None:
        # Read 16 key bytes + 16 plaintext bytes from stdin, run full 10-round FIPS 197 AES-128 in Piet!
        w = seq(
            *[read_num() for _ in range(32)],
            aes128_encrypt_block(),
            aes128_emit_block(),
            emit_newline(),
        )
        vectors = [
            # NIST FIPS 197 Appendix B
            (
                bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c"),
                bytes.fromhex("3243f6a8885a308d313198a2e0370734"),
                "3925841d02dc09fbdc118597196a0b32\n",
            ),
            # NIST FIPS 197 Appendix C.1
            (
                bytes.fromhex("000102030405060708090a0b0c0d0e0f"),
                bytes.fromhex("00112233445566778899aabbccddeeff"),
                "69c4e0d86a7b0430d8cdb78070b4c55a\n",
            ),
        ]
        for key, pt, expected in vectors:
            with self.subTest(key=key.hex()):
                stdin_text = "\n".join(str(b) for b in (key + pt)) + "\n"
                out_n = run_npiet(w, stdin_text=stdin_text)
                self.assertEqual(out_n, expected)


if __name__ == "__main__":
    unittest.main()
