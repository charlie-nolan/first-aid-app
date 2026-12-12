"""Tiny decoder-only transformer, word-level vocab, optional per-topic MoE FFN.

MoE here is routed by the card's topic (known before decoding), not per token:
the device loads one expert from flash once per card, so each token only reads
trunk + one expert.
"""
import math

import torch
import torch.nn as nn
import torch.nn.functional as F

SPECIALS = ["<pad>", "<unk>", "<bos>", "<eos>", "<src>", "<who>", "<part>", "<sit>",
            "<kit>", "<t1>", "<t2>", "<out>", "<lm>"]


N_SPECIAL = len(SPECIALS)
EOS = SPECIALS.index("<eos>")


class Vocab:
    def __init__(self, words):
        self.itos = list(SPECIALS) + [w for w in words if w not in SPECIALS]
        self.stoi = {w: i for i, w in enumerate(self.itos)}

    def __len__(self):
        return len(self.itos)

    def enc(self, toks):
        u = self.stoi["<unk>"]
        return [self.stoi.get(t, u) for t in toks]

    def dec(self, ids):
        return [self.itos[i] for i in ids]


class Block(nn.Module):
    def __init__(self, d, h, ff, n_exp=0, ff_exp=0):
        super().__init__()
        self.h = h
        self.ln1 = nn.LayerNorm(d)
        self.qkv = nn.Linear(d, 3 * d, bias=False)
        self.proj = nn.Linear(d, d, bias=False)
        self.ln2 = nn.LayerNorm(d)
        self.ff1 = nn.Linear(d, ff, bias=False)
        self.ff2 = nn.Linear(ff, d, bias=False)
        self.n_exp = n_exp
        if n_exp:
            self.e1 = nn.Parameter(torch.randn(n_exp, d, ff_exp) * d ** -0.5)
            self.e2 = nn.Parameter(torch.zeros(n_exp, ff_exp, d))

    def forward(self, x, topic=None):
        B, T, D = x.shape
        q, k, v = self.qkv(self.ln1(x)).view(B, T, 3, self.h, D // self.h).permute(2, 0, 3, 1, 4)
        a = F.scaled_dot_product_attention(q, k, v, is_causal=True)
        x = x + self.proj(a.transpose(1, 2).reshape(B, T, D))
        y = self.ln2(x)
        out = self.ff2(F.gelu(self.ff1(y)))
        if self.n_exp:
            w1, w2 = self.e1[topic], self.e2[topic]          # B x d x f, B x f x d
            out = out + torch.bmm(F.gelu(torch.bmm(y, w1)), w2)
        return x + out


class TinyLM(nn.Module):
    def __init__(self, vocab_size, d=192, layers=4, heads=6, ff=768, ctx=192,
                 n_exp=0, ff_exp=0):
        super().__init__()
        self.cfg = dict(vocab_size=vocab_size, d=d, layers=layers, heads=heads, ff=ff,
                        ctx=ctx, n_exp=n_exp, ff_exp=ff_exp)
        self.tok = nn.Embedding(vocab_size, d)
        self.pos = nn.Embedding(ctx, d)
        self.blocks = nn.ModuleList(Block(d, heads, ff, n_exp, ff_exp) for _ in range(layers))
        self.lnf = nn.LayerNorm(d)
        # copy head: each output word may point at a prompt position (source / slot word)
        self.cq = nn.Linear(d, d, bias=False)
        self.ck = nn.Linear(d, d, bias=False)
        self.gate = nn.Linear(d, 1)
        self.apply(self._init)

    @staticmethod
    def _init(m):
        if isinstance(m, (nn.Linear, nn.Embedding)):
            nn.init.normal_(m.weight, std=0.02)

    def hidden(self, idx, topic=None):
        T = idx.shape[1]
        x = self.tok(idx) + self.pos(torch.arange(T, device=idx.device))
        if topic is None:
            topic = torch.zeros(idx.shape[0], dtype=torch.long, device=idx.device)
        for b in self.blocks:
            x = b(x, topic)
        return self.lnf(x)

    def forward(self, idx, topic=None):
        return self.hidden(idx, topic) @ self.tok.weight.T   # tied output

    def logprobs(self, idx, topic, n_prompt, allowed=None):
        """Pointer-generator log p(next token) for every position.
        n_prompt[b]: positions < n_prompt are the prompt (copy sources).
        allowed[b]: bool [V] fence; the vocab softmax is taken over it only, so
        the device never has to score all V words."""
        B, T = idx.shape
        V = self.tok.weight.shape[0]
        h = self.hidden(idx, topic)
        vl = h @ self.tok.weight.T
        vl[..., :N_SPECIAL] = float("-inf")
        vl[..., EOS] = (h @ self.tok.weight[EOS])
        if allowed is not None:
            vl = vl.masked_fill(~allowed[:, None, :], float("-inf"))
        pv = F.softmax(vl, -1)
        sc = (self.cq(h) @ self.ck(h).transpose(1, 2)) / math.sqrt(h.shape[-1])
        pos = torch.arange(T, device=idx.device)
        keyok = (pos[None, :] < n_prompt[:, None]) & (idx >= N_SPECIAL)           # B x T
        causal = pos[None, :, None] >= pos[None, None, :]                         # 1 x T x T
        m = keyok[:, None, :] & causal
        sc = sc.masked_fill(~m, float("-inf"))
        has = m.any(-1, keepdim=True)
        att = torch.where(has, F.softmax(sc.masked_fill(~has, 0.0), -1), torch.zeros_like(sc))
        pc = torch.zeros(B, T, V, device=idx.device).scatter_add_(2, idx[:, None, :].expand(B, T, T), att)
        g = torch.sigmoid(self.gate(h)).masked_fill(~has, 1.0)
        return torch.log(g * pv + (1 - g) * pc + 1e-9)

    def n_params(self, active=False):
        n = sum(p.numel() for p in self.parameters())
        if active and self.cfg["n_exp"]:
            per = sum(b.e1[0].numel() + b.e2[0].numel() for b in self.blocks)
            n -= per * (self.cfg["n_exp"] - 1)
        return n


def build_prompt(vocab, src_toks, slots, tier):
    seq = ["<bos>", "<src>"] + src_toks
    for tag, key in (("<who>", "who"), ("<part>", "part"), ("<sit>", "situation"), ("<kit>", "kit")):
        seq += [tag] + (slots.get(key) or "").lower().split()
    seq += ["<t%d>" % tier, "<out>"]
    return vocab.enc(seq)


@torch.no_grad()
def generate(model, vocab, prompt_ids, allowed_ids=None, topic=0, max_new=80,
             temperature=0.0, gen=None):
    """Greedy (or sampled) pointer-generator decode. allowed_ids = the copy fence
    (None = unfenced: vocab over all words, copy over prompt)."""
    model.eval()
    ids = list(prompt_ids)
    V = len(vocab)
    allowed = None
    if allowed_ids is not None:
        allowed = torch.zeros(1, V, dtype=torch.bool)
        allowed[0, list(allowed_ids)] = True
        allowed[0, EOS] = True
    n_prompt = torch.tensor([len(prompt_ids)])
    t = torch.tensor([topic])
    out = []
    for _ in range(max_new):
        if len(ids) >= model.cfg["ctx"]:
            break
        lp = model.logprobs(torch.tensor([ids]), t, n_prompt, allowed)[0, -1]
        if temperature > 0:
            nxt = int(torch.multinomial(F.softmax(lp / temperature, -1), 1, generator=gen))
        else:
            nxt = int(lp.argmax())
        if nxt == EOS:
            break
        ids.append(nxt)
        out.append(nxt)
    return out
