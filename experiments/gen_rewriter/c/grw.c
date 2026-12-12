/* GRW1 reference decoder: tiny word-level transformer, int8 weights, fenced
 * greedy decoding with a KV cache. Portable C99 for the host; the firmware
 * thread ports it to the S3 (PSRAM weights, vector dot kernel).
 *
 * Fence trick: the output layer only scores the allowed word ids (the copy
 * fence, ~30-80 words), so the [V x d] table is read one row per input token
 * plus one row per allowed word, never in full. It can stay in flash.
 *
 * host build: cc -O2 -o grw grw.c -lm
 * run:        ./grw model.grw parity.bin      (prints match count + timing)
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef struct { int rows, cols; const float *s; const int8_t *w; } mat8;
typedef struct {
    const float *ln1w, *ln1b, *ln2w, *ln2b;
    mat8 qkv, proj, ff1, ff2;
    mat8 *e1, *e2;            /* per expert: e1 [ff_exp][d], e2 [d][ff_exp] */
} layer_t;
typedef struct {
    uint32_t V, d, L, H, ff, ctx, nexp, ffe;
    mat8 tok, pos;
    layer_t *ly;
    const float *lnfw, *lnfb;
    mat8 cq, ck;              /* copy head */
    const float *gw, *gb;
    float *hk;                /* copy keys of prompt positions [ctx][d] */
    float *kc, *vc;           /* KV cache [L][ctx][d] */
    float *x, *y, *q, *att, *hid;
    uint8_t *blob;
} grw_t;

static const uint8_t *base;
static const uint8_t *al16(const uint8_t *p) { return base + (((p - base) + 15) & ~(size_t)15); }
static const uint8_t *rd_mat(const uint8_t *p, mat8 *m, int rows, int cols) {
    m->rows = rows; m->cols = cols;
    m->s = (const float *)p; p = al16(p + 4 * rows);
    m->w = (const int8_t *)p; p = al16(p + (size_t)rows * cols);
    return p;
}
static const uint8_t *rd_vec(const uint8_t *p, const float **v, int n) { *v = (const float *)p; return al16(p + 4 * n); }

int grw_load(grw_t *g, const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) return -1;
    fseek(f, 0, SEEK_END); long n = ftell(f); fseek(f, 0, SEEK_SET);
    /* weights are read in place; on the S3 this blob is mmapped flash / PSRAM.
       Every array is 16-byte aligned in the file. */
    g->blob = aligned_alloc(16, (n + 15) & ~15L);
    if (fread(g->blob, 1, n, f) != (size_t)n) { fclose(f); return -2; }
    fclose(f);
    if (memcmp(g->blob, "GRW1", 4)) return -3;
    memcpy(&g->V, g->blob + 4, 32);
    base = g->blob;
    const uint8_t *p = al16(g->blob + 36);
    uint32_t d = g->d;
    p = rd_mat(p, &g->tok, g->V, d);
    p = rd_mat(p, &g->pos, g->ctx, d);
    g->ly = calloc(g->L, sizeof(layer_t));
    for (uint32_t i = 0; i < g->L; i++) {
        layer_t *l = &g->ly[i];
        p = rd_vec(p, &l->ln1w, d); p = rd_vec(p, &l->ln1b, d);
        p = rd_mat(p, &l->qkv, 3 * d, d);
        p = rd_mat(p, &l->proj, d, d);
        p = rd_vec(p, &l->ln2w, d); p = rd_vec(p, &l->ln2b, d);
        p = rd_mat(p, &l->ff1, g->ff, d);
        p = rd_mat(p, &l->ff2, d, g->ff);
        if (g->nexp) {
            l->e1 = calloc(g->nexp, sizeof(mat8)); l->e2 = calloc(g->nexp, sizeof(mat8));
            for (uint32_t e = 0; e < g->nexp; e++) {
                p = rd_mat(p, &l->e1[e], g->ffe, d);
                p = rd_mat(p, &l->e2[e], d, g->ffe);
            }
        }
    }
    p = rd_vec(p, &g->lnfw, d); p = rd_vec(p, &g->lnfb, d);
    p = rd_mat(p, &g->cq, d, d); p = rd_mat(p, &g->ck, d, d);
    p = rd_vec(p, &g->gw, d); p = rd_vec(p, &g->gb, 1);
    if ((long)(p - g->blob) != n) return -4;
    size_t kv = (size_t)g->L * g->ctx * d;
    g->kc = calloc(kv, 4); g->vc = calloc(kv, 4);
    uint32_t big = g->ff > g->ffe ? g->ff : g->ffe;
    if (3 * d > big) big = 3 * d;
    g->x = calloc(d, 4); g->y = calloc(d, 4); g->q = calloc(big, 4);
    g->att = calloc(g->ctx, 4); g->hid = calloc(big, 4);
    g->hk = calloc((size_t)g->ctx * d, 4);
    return 0;
}

/* out[r] = s[r] * sum_c w[r][c] * in[c]  -- the hot loop (vector unit on the S3) */
static void matvec(const mat8 *m, const float *in, float *out) {
    for (int r = 0; r < m->rows; r++) {
        const int8_t *w = m->w + (size_t)r * m->cols;
        float acc = 0;
        for (int c = 0; c < m->cols; c++) acc += w[c] * in[c];
        out[r] = acc * m->s[r];
    }
}
static void rowdeq(const mat8 *m, int r, float *out) {
    const int8_t *w = m->w + (size_t)r * m->cols;
    for (int c = 0; c < m->cols; c++) out[c] = w[c] * m->s[r];
}
static void layernorm(const float *x, const float *w, const float *b, float *y, int n) {
    float mu = 0, var = 0;
    for (int i = 0; i < n; i++) mu += x[i];
    mu /= n;
    for (int i = 0; i < n; i++) var += (x[i] - mu) * (x[i] - mu);
    var /= n;
    float inv = 1.0f / sqrtf(var + 1e-5f);
    for (int i = 0; i < n; i++) y[i] = (x[i] - mu) * inv * w[i] + b[i];
}
static float gelu(float v) { return 0.5f * v * (1.0f + erff(v * 0.70710678f)); }

/* push one token at position t through the stack; leaves the final hidden in g->y */
static void step(grw_t *g, int id, int t, int topic) {
    int d = g->d, H = g->H, hd = d / H;
    float tmp[1024];
    rowdeq(&g->tok, id, g->x);
    rowdeq(&g->pos, t, tmp);
    for (int i = 0; i < d; i++) g->x[i] += tmp[i];
    for (uint32_t li = 0; li < g->L; li++) {
        layer_t *l = &g->ly[li];
        float *K = g->kc + ((size_t)li * g->ctx) * d, *Vv = g->vc + ((size_t)li * g->ctx) * d;
        layernorm(g->x, l->ln1w, l->ln1b, g->y, d);
        matvec(&l->qkv, g->y, g->q);                 /* q | k | v */
        memcpy(K + (size_t)t * d, g->q + d, 4 * d);
        memcpy(Vv + (size_t)t * d, g->q + 2 * d, 4 * d);
        float *o = tmp;
        for (int h = 0; h < H; h++) {
            const float *qh = g->q + h * hd;
            float mx = -1e30f, sc = 1.0f / sqrtf((float)hd);
            for (int j = 0; j <= t; j++) {
                const float *kj = K + (size_t)j * d + h * hd;
                float s = 0;
                for (int c = 0; c < hd; c++) s += qh[c] * kj[c];
                g->att[j] = s * sc;
                if (g->att[j] > mx) mx = g->att[j];
            }
            float z = 0;
            for (int j = 0; j <= t; j++) { g->att[j] = expf(g->att[j] - mx); z += g->att[j]; }
            for (int c = 0; c < hd; c++) {
                float acc = 0;
                for (int j = 0; j <= t; j++) acc += g->att[j] * Vv[(size_t)j * d + h * hd + c];
                o[h * hd + c] = acc / z;
            }
        }
        matvec(&l->proj, o, g->y);
        for (int i = 0; i < d; i++) g->x[i] += g->y[i];
        layernorm(g->x, l->ln2w, l->ln2b, g->y, d);
        matvec(&l->ff1, g->y, g->hid);
        for (uint32_t i = 0; i < g->ff; i++) g->hid[i] = gelu(g->hid[i]);
        float add[1024];
        matvec(&l->ff2, g->hid, add);
        if (g->nexp) {
            float eo[1024];
            matvec(&l->e1[topic], g->y, g->hid);
            for (uint32_t i = 0; i < g->ffe; i++) g->hid[i] = gelu(g->hid[i]);
            matvec(&l->e2[topic], g->hid, eo);
            for (int i = 0; i < d; i++) add[i] += eo[i];
        }
        for (int i = 0; i < d; i++) g->x[i] += add[i];
    }
    layernorm(g->x, g->lnfw, g->lnfb, g->y, d);
}

#define EOS_ID 3
#define N_SPECIAL 13

/* fenced greedy pointer-generator decode; returns number of output ids.
 * p(w) = g * softmax_over_fence(h . tok[w]) + (1-g) * sum_{prompt j with id w} att_j
 * Only the fenced rows of tok are read; copy keys are computed once per prompt. */
int grw_decode(grw_t *g, const uint32_t *prompt, int np, const uint32_t *allowed, int na,
               int topic, uint32_t *out, int max_out) {
    int d = g->d, t = 0, no = 0;
    for (; t < np; t++) {
        step(g, prompt[t], t, topic);
        matvec(&g->ck, g->y, g->hk + (size_t)t * d);
    }
    static float row[1024], q[1024], pv[1024], sc[512];
    while (no < max_out && t < (int)g->ctx) {
        float gl = g->gb[0];
        for (int c = 0; c < d; c++) gl += g->gw[c] * g->y[c];
        float gate = 1.0f / (1.0f + expf(-gl));
        /* vocab part over EOS + fence */
        int nv = na + 1;
        float mx = -1e30f;
        for (int a = 0; a < nv; a++) {
            uint32_t w = a < na ? allowed[a] : EOS_ID;
            if (w < N_SPECIAL && w != EOS_ID) { pv[a] = -1e30f; continue; }
            rowdeq(&g->tok, w, row);
            float s = 0;
            for (int c = 0; c < d; c++) s += g->y[c] * row[c];
            pv[a] = s;
            if (s > mx) mx = s;
        }
        float z = 0;
        for (int a = 0; a < nv; a++) { pv[a] = pv[a] <= -1e29f ? 0 : expf(pv[a] - mx); z += pv[a]; }
        /* copy part over prompt positions holding real words */
        matvec(&g->cq, g->y, q);
        float cm = -1e30f, cz = 0, isd = 1.0f / sqrtf((float)d);
        int any = 0;
        for (int j = 0; j < np; j++) {
            if (prompt[j] < N_SPECIAL) { sc[j] = -1e30f; continue; }
            float s = 0;
            const float *k = g->hk + (size_t)j * d;
            for (int c = 0; c < d; c++) s += q[c] * k[c];
            sc[j] = s * isd; any = 1;
            if (sc[j] > cm) cm = sc[j];
        }
        if (!any) gate = 1.0f;
        for (int j = 0; j < np; j++) { sc[j] = sc[j] <= -1e29f ? 0 : expf(sc[j] - cm); cz += sc[j]; }
        /* combine; candidates = fence + EOS (prompt words are inside the fence) */
        int best = EOS_ID; float bp = -1;
        for (int a = 0; a < nv; a++) {
            uint32_t w = a < na ? allowed[a] : EOS_ID;
            if (w < N_SPECIAL && w != EOS_ID) continue;
            float p = gate * pv[a] / z, cp = 0;
            if (any) for (int j = 0; j < np; j++) if (prompt[j] == w) cp += sc[j];
            if (any) p += (1 - gate) * cp / cz;
            if (p > bp) { bp = p; best = w; }
        }
        if (best == EOS_ID) break;
        out[no++] = best;
        step(g, best, t, topic);
        t++;
    }
    return no;
}

#ifndef GRW_NO_MAIN
static uint32_t rd32(FILE *f) { uint32_t v; if (fread(&v, 4, 1, f) != 1) exit(9); return v; }
int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "usage: grw model.grw parity.bin\n"); return 1; }
    grw_t g = {0};
    int rc = grw_load(&g, argv[1]);
    if (rc) { fprintf(stderr, "load failed %d\n", rc); return 1; }
    FILE *f = fopen(argv[2], "rb");
    uint32_t n = rd32(f), match = 0, toks = 0;
    double secs = 0;
    for (uint32_t i = 0; i < n; i++) {
        uint32_t topic = rd32(f), np = rd32(f), p[512], na, a[512], ne, e[512], o[512];
        for (uint32_t j = 0; j < np; j++) p[j] = rd32(f);
        na = rd32(f); for (uint32_t j = 0; j < na; j++) a[j] = rd32(f);
        ne = rd32(f); for (uint32_t j = 0; j < ne; j++) e[j] = rd32(f);
        clock_t c0 = clock();
        int no = grw_decode(&g, p, np, a, na, topic, o, 120);
        secs += (double)(clock() - c0) / CLOCKS_PER_SEC;
        toks += np + no;
        int ok = (uint32_t)no == ne && !memcmp(o, e, 4 * ne);
        match += ok;
        if (!ok) printf("case %u differs (got %d ids, want %u)\n", i, no, ne);
    }
    printf("parity %u/%u  host %.1f tokens/s (prompt+output)\n", match, n, toks / secs);
    return match == n ? 0 : 2;
}
#endif
