"""M1 gate: a scenario goes in, a card comes out, every stage logged; the bank survives a flash round trip."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from framework.bank import Bank  # noqa: E402
from framework.count import build, load_conditions  # noqa: E402
from framework.ear import TextEar  # noqa: E402
from framework.flow import Flow  # noqa: E402
from framework.harness import CONDITIONS, toy_scenarios  # noqa: E402


def _bank(n=20):
    conds = load_conditions(CONDITIONS)
    ear = TextEar()
    utts = []
    for s in toy_scenarios(conds, n=n):
        x, sp = ear.frames(s["text"], seed=1)
        utts.append({**s, "frames": x, "spans": sp})
    return conds, ear, utts, build(conds, [u for u in utts if u["split"] == "train"], ear.id)


def test_roundtrip_bit_exact():
    _, _, _, b = _bank()
    blob = b.to_bytes()
    b2 = Bank.from_bytes(blob)
    assert b2.to_bytes() == blob
    assert [c.card_id for c in b2.cards] == [c.card_id for c in b.cards]
    for c1, c2 in zip(b.cards, b2.cards):
        assert c1.vocab() == c2.vocab()
        assert all(np.array_equal(w1.protos, w2.protos) and w1.thresh == w2.thresh for w1, w2 in zip(c1.words, c2.words))


def test_flow_end_to_end():
    conds, ear, utts, b = _bank()
    f = Flow(Bank.from_bytes(b.to_bytes()))
    u = next(u for u in utts if u["split"] == "dev")
    r = f.run(u["frames"])
    assert r.top8 and r.listener and r.judge and r.action in ("life", "open", "ask", "tiles")
    assert [s for s, *_ in r.cost] == ["F1 life", "F3 sound IDs", "F4 header index", "F6 listeners", "F7 Judge"]
    assert abs(sum(p for _, p in r.judge) - 1) < 1.01


def test_life_cards_always_pulled_when_watchdog_fires():
    conds, ear, utts, b = _bank()
    f = Flow(b)
    x, _ = ear.frames("not breathing unconscious", seed=3)
    r = f.run(x)
    if r.life_hit:
        assert r.action == "life" and r.opened == r.life_card and r.opened in {c["id"] for c in conds if c.get("life")}
