/* S3-native flow engine. See s3n_engine.h. The dot product is the only hot loop; on the S3 it maps
 * to ee.vmulas.s8 (ESP-NN / our PIE kernel), here it is plain C so the PC build is the reference. */
#include "s3n_engine.h"
#include <math.h>
#include <string.h>
#include <zlib.h>

#define D S3N_EAR_DIM
#define NEG_INF (-(1 << 30))

static inline int32_t dot8(const int8_t *a, const int8_t *b) {
    int32_t s = 0;
    for (int i = 0; i < D; i++) s += (int32_t)a[i] * (int32_t)b[i];
    return s;
}

int s3n_bank_open(s3n_bank *b, const uint8_t *buf, uint32_t len) {
    memset(b, 0, sizeof *b);
    if (len < sizeof(s3n_bank_header)) return -1;
    const s3n_bank_header *h = (const s3n_bank_header *)buf;
    if (memcmp(h->magic, S3N_MAGIC, 4) || h->version != S3N_VERSION || h->dim != D) return -2;
    if (crc32(0L, buf + sizeof *h, len - sizeof *h) != h->crc32) return -3;
    if (h->n_cards > S3N_MAX_CARDS) return -4;
    b->buf = buf; b->h = h;
    b->idx = (const s3n_index_entry *)(buf + h->index_off);
    b->codebook = (const int8_t *)(buf + h->index_off + h->n_cards * sizeof(s3n_index_entry));
    b->life = (const s3n_life_table *)(buf + h->life_off);
    b->life_ent = (const s3n_life_entry *)(buf + h->life_off + sizeof(s3n_life_table));
    b->life_protos = (const int8_t *)(b->life_ent + b->life->n);
    return 0;
}

void s3n_params_default(s3n_params *p) {
    p->life_margin = 0; p->topk_frames = 3; p->topk_cards = S3N_TOPK_CARDS; p->use_vq = 0; p->word_margin = 0;
    p->repel_weight = 0.5; p->hit_weight = 1.0; p->header_weight = 0.3; p->blank_bonus = 0.15;
    p->open_margin = 0.25; p->min_open = 0.45; p->temp = 1500.0;
}

static inline const int8_t *frame(const int8_t *frames, const int8_t *cb, const int32_t *ids, int vq, int t) {
    return vq ? cb + (size_t)ids[t] * D : frames + (size_t)t * D;
}

/* max over frames and protos */
static int32_t maxdot(const int8_t *frames, const int8_t *cb, const int32_t *ids, int vq, int T,
                      const int8_t *protos, int n) {
    int32_t best = NEG_INF;
    for (int t = 0; t < T; t++)
        for (int k = 0; k < n; k++) {
            int32_t s = dot8(frame(frames, cb, ids, vq, t), protos + (size_t)k * D);
            if (s > best) best = s;
        }
    return best;
}

/* floor division like Python's // */
static inline int64_t floordiv(int64_t a, int64_t b) { int64_t q = a / b; return (a % b != 0 && ((a < 0) != (b < 0))) ? q - 1 : q; }

typedef struct { int card; int32_t hit_score, repel, head; int nfill; int fill_id[S3N_MAX_BLANKS], fill_word[S3N_MAX_BLANKS];
                 const s3n_record_header *rh; const uint8_t *rec; } listen_t;

static void listen(const s3n_bank *b, const s3n_params *p, int ci, const int8_t *x, const int32_t *ids, int T,
                   int32_t head, listen_t *L, int64_t *macs) {
    const s3n_index_entry *e = &b->idx[ci];
    const uint8_t *rec = b->buf + e->rec_off;
    const s3n_record_header *rh = (const s3n_record_header *)rec;
    const s3n_card_word *cw = (const s3n_card_word *)(rec + rh->words_off);
    const int8_t *protos = (const int8_t *)(rec + rh->protos_off);
    int nw = rh->n_words;
    int32_t hit[64]; uint64_t hitmask = 0, allowed = nw >= 64 ? ~0ULL : ((1ULL << nw) - 1), lifemask = 0;
    for (int i = 0; i < nw; i++) {
        int32_t s = maxdot(x, b->codebook, ids, p->use_vq, T, protos + (size_t)cw[i].proto0 * D, cw[i].n_protos);
        *macs += (int64_t)T * cw[i].n_protos * D;
        int32_t th = cw[i].thresh + p->word_margin;
        if (s >= th) { hit[i] = s - th; hitmask |= 1ULL << i; }
        if (cw[i].flags & S3N_WORD_LIFE) lifemask |= 1ULL << i;
    }
    L->card = ci; L->rh = rh; L->rec = rec; L->head = head; L->nfill = 0;
    const s3n_blank *bl = (const s3n_blank *)(rec + rh->blanks_off);
    for (int j = 0; j < rh->n_blanks && L->nfill < S3N_MAX_BLANKS; j++) {
        int best = -1; int32_t bv = 0;
        for (int i = 0; i < nw; i++) {
            if (!(bl[j].legal >> i & 1) || !(hitmask >> i & 1) || !(allowed >> i & 1)) continue;
            if (best < 0 || hit[i] > bv || (hit[i] == bv && i > best)) { best = i; bv = hit[i]; }   /* max((hit, i)) */
        }
        if (best >= 0) {
            L->fill_id[L->nfill] = bl[j].blank_id; L->fill_word[L->nfill] = cw[best].word_id; L->nfill++;
            allowed &= bl[j].zoom | lifemask;
        }
    }
    int32_t hs = 0;
    for (int i = 0; i < nw; i++) if ((hitmask >> i & 1) && (allowed >> i & 1)) hs += hit[i];
    L->hit_score = hs;
    L->repel = rh->n_repel ? maxdot(x, b->codebook, ids, p->use_vq, T, (const int8_t *)(rec + rh->repel_off), rh->n_repel) : 0;
    *macs += (int64_t)T * rh->n_repel * D;
}

void s3n_run(const s3n_bank *b, const s3n_params *p, const int8_t *x, int32_t T, int32_t *scratch, s3n_result *r) {
    memset(r, 0, sizeof *r);
    r->life_frame = -1; r->life_card = -1; r->opened = -1; r->question = -1;
    const s3n_bank_header *h = b->h;
    int n = h->n_cards;
    /* F1 life watchdog: per-prototype thresholds; the strongest margin picks the life card */
    int nl = b->life->n;
    int32_t best_m = NEG_INF; int best_k = -1;
    for (int t = 0; t < T && nl; t++)
        for (int k = 0; k < nl; k++) {
            int32_t m = dot8(x + (size_t)t * D, b->life_protos + (size_t)k * D) - (b->life_ent[k].thresh + p->life_margin);
            if (m >= 0 && !r->life_hit) { r->life_hit = 1; r->life_frame = t; }
            if (m > best_m) { best_m = m; best_k = k; }
        }
    if (r->life_hit) r->life_card = b->life_ent[best_k].card_id;
    r->macs[0] = (int64_t)T * nl * D;
    /* F3 sound IDs */
    int32_t *ids = scratch, *fs = scratch + T;
    for (int t = 0; t < T; t++) {
        int32_t best = NEG_INF; int bi = 0;
        for (int k = 0; k < S3N_CODEBOOK_K; k++) { int32_t s = dot8(x + (size_t)t * D, b->codebook + (size_t)k * D); if (s > best) { best = s; bi = k; } }
        ids[t] = bi;
    }
    r->macs[1] = (int64_t)T * S3N_CODEBOOK_K * D;
    /* F4 header index: score every card, stable sort, keep topk */
    int32_t head[S3N_MAX_CARDS]; int order[S3N_MAX_CARDS];
    int64_t m4 = 0;
    for (int c = 0; c < n; c++) {
        const s3n_index_entry *e = &b->idx[c];
        order[c] = c;
        if (!e->n_protos) { head[c] = NEG_INF; continue; }
        for (int t = 0; t < T; t++) {
            int32_t m = NEG_INF;
            for (int k = 0; k < e->n_protos; k++) { int32_t s = dot8(x + (size_t)t * D, (const int8_t *)e->protos + k * D); if (s > m) m = s; }
            fs[t] = m;
        }
        m4 += (int64_t)T * e->n_protos * D;
        int k = p->topk_frames < T ? p->topk_frames : T;
        int64_t sum = 0;                                   /* sum of the k largest (partial selection) */
        for (int j = 0; j < k; j++) {
            int bi = j;
            for (int t = j + 1; t < T; t++) if (fs[t] > fs[bi]) bi = t;
            int32_t tmp = fs[j]; fs[j] = fs[bi]; fs[bi] = tmp;
            sum += fs[j];
        }
        head[c] = (int32_t)floordiv(sum, k) + e->thresh;
    }
    r->macs[2] = m4;
    for (int i = 1; i < n; i++) {                          /* stable insertion sort, score descending */
        int v = order[i], j = i - 1;
        while (j >= 0 && head[order[j]] < head[v]) { order[j + 1] = order[j]; j--; }
        order[j + 1] = v;
    }
    int ktop = p->topk_cards < n ? p->topk_cards : n;
    r->n_top = ktop;
    for (int i = 0; i < ktop; i++) { r->top_card[i] = b->idx[order[i]].card_id; r->top_score[i] = head[order[i]]; }
    /* pull: top cards, plus every life card when the watchdog fired */
    int pull[S3N_MAX_PULL], np = 0;
    for (int i = 0; i < ktop; i++) pull[np++] = order[i];
    if (r->life_hit) {
        int lc = -1;
        for (int c = 0; c < n; c++) if (b->idx[c].card_id == r->life_card) lc = c;
        int in = 0; for (int i = 0; i < np; i++) in |= pull[i] == lc;
        if (lc >= 0 && !in && np < S3N_MAX_PULL) pull[np++] = lc;
    }
    /* F6 listeners */
    listen_t L[S3N_MAX_PULL];
    int64_t m6 = 0;
    for (int i = 0; i < np; i++) listen(b, p, pull[i], x, ids, T, head[pull[i]], &L[i], &m6);
    r->macs[3] = m6;
    r->n_pulled = np;
    for (int i = 0; i < np; i++) { r->pull_card[i] = b->idx[L[i].card].card_id; r->hit_score[i] = L[i].hit_score; r->repel[i] = L[i].repel; }
    /* F7 Judge */
    if (np == 0) { r->action = S3N_ACT_TILES; return; }
    double raw[S3N_MAX_PULL] = {0}, pct[S3N_MAX_PULL] = {0}, zmax = -1e300, tot = 0;
    for (int i = 0; i < np; i++) {
        const s3n_record_header *rh = L[i].rh;
        double rep = (double)L[i].repel - (double)L[i].head; if (rep < 0) rep = 0;
        int nb = rh->n_blanks > 1 ? rh->n_blanks : 1;
        raw[i] = p->hit_weight * L[i].hit_score + p->header_weight * L[i].head - p->repel_weight * rep
               + p->blank_bonus * (double)(S3N_EAR_NORM * S3N_EAR_NORM) * L[i].nfill / nb + rh->prior;
        raw[i] /= p->temp;
        if (raw[i] > zmax) zmax = raw[i];
    }
    for (int i = 0; i < np; i++) { pct[i] = exp(raw[i] - zmax); tot += pct[i]; }
    for (int i = 0; i < np; i++) pct[i] /= tot;
    int jo[S3N_MAX_PULL] = {0};
    for (int i = 0; i < np; i++) jo[i] = i;
    for (int i = 1; i < np; i++) { int v = jo[i], j = i - 1; while (j >= 0 && pct[jo[j]] < pct[v]) { jo[j + 1] = jo[j]; j--; } jo[j + 1] = v; }
    r->n_judge = np < 3 ? np : 3;
    for (int i = 0; i < r->n_judge; i++) { r->judge_card[i] = b->idx[L[jo[i]].card].card_id; r->judge_pct[i] = pct[jo[i]]; }
    r->macs[4] = 20 * np;
    double top = pct[jo[0]], second = np > 1 ? pct[jo[1]] : 0.0;
    int op = -1;
    if (r->life_hit) { r->action = S3N_ACT_LIFE; for (int i = 0; i < np; i++) if (b->idx[L[i].card].card_id == r->life_card) op = i; }
    else if (b->idx[L[jo[0]].card].flags & S3N_CARD_LIFE) { r->action = S3N_ACT_OPEN; op = jo[0]; }
    else if (top >= p->min_open && top - second >= p->open_margin) { r->action = S3N_ACT_OPEN; op = jo[0]; }
    else if (top >= p->min_open) {
        const listen_t *T0 = &L[jo[0]];
        const s3n_blank *bl = (const s3n_blank *)(T0->rec + T0->rh->blanks_off);
        int q = -1;
        for (int j = 0; j < T0->rh->n_blanks && q < 0; j++) {
            int filled = 0; for (int f = 0; f < T0->nfill; f++) filled |= T0->fill_id[f] == bl[j].blank_id;
            if (!filled && bl[j].question != 0xFF) q = bl[j].question;
        }
        if (q >= 0) { r->action = S3N_ACT_ASK; op = jo[0]; r->question = q; } else r->action = S3N_ACT_TILES;
    } else r->action = S3N_ACT_TILES;
    if (op >= 0) {
        r->opened = b->idx[L[op].card].card_id;
        r->n_blanks = L[op].nfill;
        for (int f = 0; f < L[op].nfill; f++) { r->blank_id[f] = L[op].fill_id[f]; r->blank_word[f] = L[op].fill_word[f]; }
    }
}
