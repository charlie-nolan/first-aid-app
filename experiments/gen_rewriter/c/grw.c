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
    if ((long)(p - g->blob) != n) return -4;
    size_t kv = (size_t)g->L * g->ctx * d;
    g->kc = calloc(kv, 4); g->vc = calloc(kv, 4);
    uint32_t big = g->ff > g->ffe ? g->ff : g->ffe;
    if (3 * d > big) big = 3 * d;
    g->x = calloc(d, 4); g->y = calloc(d, 4); g->q = calloc(big, 4);
    g->att = calloc(g->ctx, 4); g->hid = calloc(big, 4);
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

/* fenced greedy decode; returns number of output ids */
int grw_decode(grw_t *g, const uint32_t *prompt, int np, const uint32_t *allowed, int na,
               int topic, uint32_t *out, int max_out) {
    int t = 0, no = 0;
    for (; t < np; t++) step(g, prompt[t], t, topic);
    float row[1024];
    while (no < max_out && t < (int)g->ctx) {
        /* score EOS + each allowed word: dot(hidden, tok row) -- only na+1 rows read */
        int best = EOS_ID;
        rowdeq(&g->tok, EOS_ID, row);
        float bs = 0;
        for (uint32_t c = 0; c < g->d; c++) bs += g->y[c] * row[c];
        for (int a = 0; a < na; a++) {
            if (allowed[a] < N_SPECIAL) continue;
            rowdeq(&g->tok, allowed[a], row);
            float s = 0;
            for (uint32_t c = 0; c < g->d; c++) s += g->y[c] * row[c];
            if (s > bs) { bs = s; best = allowed[a]; }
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
