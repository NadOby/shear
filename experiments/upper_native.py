"""Verify and execute the offline GH-205 LLVM experiment."""

import ctypes
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def check_native(ir, oracle):
    """Compare native and hosted results for borrowed NUL-terminated ASCII."""
    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "upper.ll").write_text(ir, encoding="ascii")
        for command in (
            ["llvm-as", "upper.ll", "-o", "upper.bc"],
            ["opt", "-passes=verify", "-disable-output", "upper.bc"],
            ["llc", "-O0", "-relocation-model=pic", "-filetype=obj",
             "upper.bc", "-o", "upper.o"],
            ["clang", "-shared", "upper.o", "-o", "upper.so"],
        ):
            subprocess.run(command, cwd=root, check=True)

        library = ctypes.CDLL(str(root / "upper.so"))
        upper = library.upper
        upper.argtypes = (ctypes.c_void_p,)
        upper.restype = ctypes.c_void_p
        for value in ("add", "sub", "mul", "lt", "unknown", "", "ad", "addx",
                      "ADD", " sub", "mul ", "ltt"):
            expected = oracle(value)
            encoded = value.encode("ascii")
            buffers = (ctypes.create_string_buffer(encoded),
                       ctypes.create_string_buffer(encoded))
            first, second = map(ctypes.addressof, buffers)
            if first == second:
                raise AssertionError("borrowed inputs must occupy distinct storage")
            for address in (first, second):
                result = upper(address)
                actual = None if result is None else ctypes.string_at(result).decode("ascii")
                if actual != expected:
                    raise AssertionError(
                        f"upper({value!r}): native {actual!r}, hosted {expected!r}"
                    )
            print(repr(value), repr(expected), "matched twice")
