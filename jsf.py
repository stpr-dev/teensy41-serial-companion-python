"""
jsf.py — Jenkins Small Fast PRNG, pure Python.

Bit-identical to the C++ Jsf<uint32_t> and Jsf<uint64_t> template classes
for the same seed.

Usage:
    rng32 = Jsf32(seed=42)
    v = rng32()                  # raw uint32
    f = rng32.next_float()       # [0.0, 1.0)

    rng64 = Jsf64(seed=42)
    v = rng64()                  # raw uint64
"""

import argparse
from pathlib import Path

_MASK32 = 0xFFFF_FFFF
_MASK64 = 0xFFFF_FFFF_FFFF_FFFF

_SEED_A = 0xF1EA_5EED  # same magic for both widths (upper 32 bits zero in 64-bit)


def _rotl(x: int, k: int, bits: int) -> int:
    mask = (1 << bits) - 1
    return ((x << k) | (x >> (bits - k))) & mask


class Jsf32:
    """32-bit Jenkins Small Fast PRNG."""

    __slots__ = ("_a", "_b", "_c", "_d")

    _ROT_A = 27
    _ROT_B = 17
    _MASK = _MASK32

    def __init__(self, seed: int = 0) -> None:
        self._a = self._b = self._c = self._d = 0
        self.seed(seed)

    def seed(self, s: int) -> None:
        s &= self._MASK
        self._a = _SEED_A & self._MASK
        self._b = self._c = self._d = s
        for _ in range(20):
            self()  # warm-up

    def __call__(self) -> int:
        rot = _rotl
        M = self._MASK
        a, b, c, d = self._a, self._b, self._c, self._d
        e = (a - rot(b, self._ROT_A, 32)) & M
        self._a = (b ^ rot(c, self._ROT_B, 32)) & M
        self._b = (c + d) & M
        self._c = (d + e) & M
        self._d = (e + self._a) & M
        return self._d

    def next_float(self) -> float:
        """Float in [0.0, 1.0) using upper 23 bits."""
        return (self() >> 9) * (1.0 / (1 << 23))

    def next_in_range(self, lo: int, hi: int) -> int:
        return lo + self() % (hi - lo + 1)

    def fill_uint(self, n: int):
        import numpy as np

        out = np.empty(n, dtype=np.uint32)
        for i in range(n):
            out[i] = self()
        return out

    def fill_float(self, n: int):
        import numpy as np

        out = np.empty(n, dtype=np.float32)
        for i in range(n):
            out[i] = self.next_float()
        return out


class Jsf64:
    """64-bit Jenkins Small Fast PRNG."""

    __slots__ = ("_a", "_b", "_c", "_d")

    _ROT_A = 7
    _ROT_B = 13
    _ROT_C = 37
    _MASK = _MASK64

    def __init__(self, seed: int = 0) -> None:
        self._a = self._b = self._c = self._d = 0
        self.seed(seed)

    def seed(self, s: int) -> None:
        s &= self._MASK
        self._a = _SEED_A  # upper 32 bits are zero, same as C++
        self._b = self._c = self._d = s
        for _ in range(20):
            self()

    def __call__(self) -> int:
        rot = _rotl
        M = self._MASK
        a, b, c, d = self._a, self._b, self._c, self._d
        e = (a - rot(b, self._ROT_A, 64)) & M
        self._a = (b ^ rot(c, self._ROT_B, 64)) & M
        self._b = (c + rot(d, self._ROT_C, 64)) & M
        self._c = (d + e) & M
        self._d = (e + self._a) & M
        return self._d

    def next_float(self) -> float:
        """Float in [0.0, 1.0) using upper 53 bits."""
        return (self() >> 11) * (1.0 / (1 << 53))

    def next_in_range(self, lo: int, hi: int) -> int:
        return lo + self() % (hi - lo + 1)

    def fill_uint(self, n: int):
        import numpy as np

        out = np.empty(n, dtype=np.uint64)
        for i in range(n):
            out[i] = self()
        return out

    def fill_float(self, n: int):
        import numpy as np

        out = np.empty(n, dtype=np.float32)
        for i in range(n):
            out[i] = self.next_float()
        return out


# ---------------------------------------------------------------------------
# Cross-check helper
# ---------------------------------------------------------------------------


def verify_sequence() -> None:
    parser = argparse.ArgumentParser(description="Verify JSF RNG sequence")
    parser.add_argument(
        "--file", type=Path, help="Input file for RNG sequence verification"
    )
    parser.add_argument("--seed", type=int, default=42, help="Seed value for RNG")

    args = parser.parse_args()

    file: Path = Path(args.file)
    seed: int = args.seed

    if not file.exists():
        raise FileNotFoundError(f"Input file '{file}' does not exist")

    jsf = Jsf32(seed)

    # Assume that it is a binary file, LE. Read the file, group 2 samples as
    # uint16_t, get RNG, truncate it to uint16_t and see if they match
    with file.open("rb") as f:
        for idx, chunk in enumerate(iter(lambda: f.read(2), b"")):
            if not chunk:
                break

            sample = int.from_bytes(chunk, byteorder="little")
            expected = jsf() & 0xFFFF
            if sample != expected:
                print(
                    f"Verification failed at index {idx}: expected {expected}, got {sample}"
                )
                break
        else:
            print("Verification successful for all samples")


if __name__ == "__main__":
    verify_sequence()
