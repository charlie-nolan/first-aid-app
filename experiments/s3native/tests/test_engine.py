"""M4 gate: the C engine is bit-exact with the Python reference flow on every logged stage."""
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from framework.bank import Bank  # noqa: E402
from framework.flow import Flow, Params  # noqa: E402
from tests.test_flow import _bank  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("cc") and not shutil.which("gcc"), reason="no C compiler")

VARIANTS = [Params(), replace(Params(), use_vq=True), replace(Params(), topk_frames=1, word_margin=-800, repel_weight=1.0),
            replace(Params(), life_margin=-1500, open_margin=0.1, min_open=0.2), replace(Params(), topk_cards=3, topk_frames=7)]


@pytest.mark.parametrize("vi", range(len(VARIANTS)))
def test_c_matches_python(vi):
    from framework.cengine import Engine
    conds, ear, utts, b = _bank(30)
    blob = b.to_bytes()
    bank = Bank.from_bytes(blob)
    p = VARIANTS[vi]
    py, c = Flow(bank, p), Engine(blob, bank.word_table())
    n = 0
    for u in utts:
        if u["split"] == "train":
            continue
        r, q = py.run(u["frames"]), c.run(u["frames"], p)
        assert (r.life_hit, r.life_frame, r.life_card) == (q["life_hit"], q["life_frame"], q["life_card"]), u["id"]
        assert [tuple(t) for t in r.top8] == q["top8"], u["id"]
        assert [(L["card"], L["hit_score"], L["repel"]) for L in r.listener] == q["listener"], u["id"]
        assert [c_ for c_, _ in r.judge] == [c_ for c_, _ in q["judge"]], u["id"]
        assert all(abs(a - b_) < 1e-12 for (_, a), (_, b_) in zip(r.judge, q["judge"])), u["id"]
        assert (r.action, r.opened, r.question) == (q["action"], q["opened"], q["question"]), u["id"]
        assert r.blanks == q["blanks"], u["id"]
        assert [m for _, m, _ in r.cost] == q["macs"], u["id"]
        n += 1
    assert n > 50
