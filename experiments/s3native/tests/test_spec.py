"""M0 gate: Python spec and the generated C header agree on every struct size and field offset."""
import subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from framework import spec  # noqa: E402


def test_header_is_current():
    here = Path(spec.__file__).with_name("s3n_format.h")
    assert here.read_text() == spec.c_header() + "\n", "run: python -m framework.spec --header framework/s3n_format.h"


def test_c_sizes_and_offsets_match():
    lines = ['#include <stdio.h>', '#include <stddef.h>', '#include "s3n_format.h"', "int main(void){"]
    for s in spec.STRUCTS:
        lines.append(f'printf("{s.name} %zu\\n", sizeof({s.name}));')
        for n, *_ in s.fields:
            lines.append(f'printf("{s.name}.{n} %zu\\n", offsetof({s.name}, {n}));')
    lines.append("return 0;}")
    with tempfile.TemporaryDirectory() as d:
        c = Path(d) / "t.c"; c.write_text("\n".join(lines))
        exe = Path(d) / "t"
        subprocess.run(["gcc", "-std=c11", "-Wall", "-Werror", f"-I{Path(spec.__file__).parent}", str(c), "-o", str(exe)], check=True)
        got = dict(l.rsplit(" ", 1) for l in subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout.split("\n") if l)
    import struct
    for s in spec.STRUCTS:
        assert int(got[s.name]) == s.size
        off = 0
        for n, f, *_ in s.fields:
            assert int(got[f"{s.name}.{n}"]) == off, (s.name, n)
            off += struct.calcsize("<" + f)


def test_fixed_sizes():
    assert spec.BANK_HEADER.size == 64
    assert spec.INDEX_ENTRY.size % 4 == 0
    assert spec.CARD_VOCAB_MAX == 64  # zoom/legal/tile masks are uint64


def test_pack_roundtrip():
    b = spec.BANK_HEADER.pack(magic=spec.MAGIC, version=1, n_cards=10, dim=spec.EAR_DIM)
    d = spec.BANK_HEADER.unpack(b)
    assert d["magic"] == b"S3NB" and d["n_cards"] == 10 and d["dim"] == 64
