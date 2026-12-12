/* grw_core.c: see grw_core.h. The float path is the reference's arithmetic, operation for operation. */
#include "grw_core.h"
#include <math.h>
#include <string.h>

int32_t fq_dot16(const int8_t *a, const int8_t *b, int n16);    /* asr component: ee.vmulas on the S3 */

static const uint8_t *base;
static const uint8_t *al16(const uint8_t *p) { return base + (((p - base) + 15) & ~(size_t)15); }
static const uint8_t *rd_mat(const uint8_t *p, grw_mat8 *m, int rows, int cols) {
    m->rows = rows; m->cols = cols;
    m->s = (const float *)p; p = al16(p + 4 * rows);
    m->w = (const int8_t *)p; p = al16(p + (size_t)rows * cols);
    return p;
}
static const uint8_t *rd_vec(const uint8_t *p, const float **v, int n) { *v = (const float *)p; return al16(p + 4 * n); }

int grw_open(grw_t *g, const uint8_t *blob, size_t n, grw_alloc_fn big, grw_alloc_fn fast) {
    if (n < 36 || memcmp(blob, "GRW1", 4)) return -3;
    if ((uintptr_t)blob & 15) return -5;
    memcpy(&g->V, blob + 4, 32);
    base = blob;
    const uint8_t *p = al16(blob + 36);
    uint32_t d = g->d;
    p = rd_mat(p, &g->tok, g->V, d);
    p = rd_mat(p, &g->pos, g->ctx, d);
    g->ly = fast(g->L * sizeof(grw_layer));
    if (!g->ly) return -6;
    for (uint32_t i = 0; i < g->L; i++) {
        grw_layer *l = &g->ly[i];
        p = rd_vec(p, &l->ln1w, d); p = rd_vec(p, &l->ln1b, d);
        p = rd_mat(p, &l->qkv, 3 * d, d);
        p = rd_mat(p, &l->proj, d, d);
        p = rd_vec(p, &l->ln2w, d); p = rd_vec(p, &l->ln2b, d);
        p = rd_mat(p, &l->ff1, g->ff, d);
        p = rd_mat(p, &l->ff2, d, g->ff);
        if (g->nexp) {
            l->e1 = fast(g->nexp * sizeof(grw_mat8)); l->e2 = fast(g->nexp * sizeof(grw_mat8));
            if (!l->e1 || !l->e2) return -6;
            for (uint32_t e = 0; e < g->nexp; e++) {
                p = rd_mat(p, &l->e1[e], g->ffe, d);
                p = rd_mat(p, &l->e2[e], d, g->ffe);
            }
        }
    }
    p = rd_vec(p, &g->lnfw, d); p = rd_vec(p, &g->lnfb, d);
    p = rd_mat(p, &g->cq, d, d); p = rd_mat(p, &g->ck, d, d);
    p = rd_vec(p, &g->gw, d); p = rd_vec(p, &g->gb, 1);
    if ((size_t)(p - blob) != n) return -4;
    if (d > 1024 || g->ff > 1024 || g->ffe > 1024 || 3 * d > 1024 || g->ctx > 512) return -7;   /* fixed scratch below */
    size_t kv = (size_t)g->L * g->ctx * d;
    g->kc = big(kv * 4); g->vc = big(kv * 4);
    uint32_t bg = g->ff > g->ffe ? g->ff : g->ffe;
    if (3 * d > bg) bg = 3 * d;
    g->x = fast(d * 4); g->y = fast(d * 4); g->q = fast(bg * 4);
    g->att = fast(g->ctx * 4); g->hid = fast(bg * 4);
    g->hk = big((size_t)g->ctx * d * 4);
    if (!g->kc || !g->vc || !g->x || !g->y || !g->q || !g->att || !g->hid || !g->hk) return -6;
    return 0;
}

void grw_each_mat(grw_t *g, void (*f)(void *ctx, grw_mat8 *m), void *ctx) {
    for (uint32_t i = 0; i < g->L; i++) {
        grw_layer *l = &g->ly[i];
        f(ctx, &l->qkv); f(ctx, &l->proj); f(ctx, &l->ff1); f(ctx, &l->ff2);
        for (uint32_t e = 0; e < g->nexp; e++) { f(ctx, &l->e1[e]); f(ctx, &l->e2[e]); }
    }
    f(ctx, &g->cq); f(ctx, &g->ck);
}

static int8_t xq[1024] __attribute__((aligned(16)));
/* out[r] = s[r] * sum_c w[r][c] * in[c] */
static void matvec(grw_t *g, const grw_mat8 *m, const grw_mat8 *next, const float *in, float *out) {
    const int8_t *W = g->fetch ? g->fetch(g->fetch_ctx, m, next) : m->w;
    if (g->int8 && !(m->cols & 15)) {
        float mx = 0;
        for (int c = 0; c < m->cols; c++) { float a = fabsf(in[c]); if (a > mx) mx = a; }
        float sx = mx > 0 ? mx / 127.0f : 1.0f, inv = 1.0f / sx;
        for (int c = 0; c < m->cols; c++) xq[c] = (int8_t)lrintf(in[c] * inv);
        for (int r = 0; r < m->rows; r++)
            out[r] = (float)fq_dot16(xq, W + (size_t)r * m->cols, m->cols >> 4) * sx * m->s[r];
        return;
    }
    for (int r = 0; r < m->rows; r++) {
        const int8_t *w = W + (size_t)r * m->cols;
        float acc = 0;
        for (int c = 0; c < m->cols; c++) acc += w[c] * in[c];
        out[r] = acc * m->s[r];
    }
}
static void rowdeq(const grw_mat8 *m, int r, float *out) {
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

/* the matrix used after the last one of a token: the copy key (prompt) or copy query (output) */
static const grw_mat8 *after_tok;
static void step(grw_t *g, int id, int t, int topic) {
    int d = g->d, H = g->H, hd = d / H;
    static float tmp[1024], add[1024], eo[1024];
    rowdeq(&g->tok, id, g->x);
    rowdeq(&g->pos, t, tmp);
    for (int i = 0; i < d; i++) g->x[i] += tmp[i];
    for (uint32_t li = 0; li < g->L; li++) {
        grw_layer *l = &g->ly[li];
        const grw_mat8 *nextl = li + 1 < g->L ? &g->ly[li + 1].qkv : after_tok;
        float *K = g->kc + ((size_t)li * g->ctx) * d, *Vv = g->vc + ((size_t)li * g->ctx) * d;
        layernorm(g->x, l->ln1w, l->ln1b, g->y, d);
        matvec(g, &l->qkv, &l->proj, g->y, g->q);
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
        matvec(g, &l->proj, &l->ff1, o, g->y);
        for (int i = 0; i < d; i++) g->x[i] += g->y[i];
        layernorm(g->x, l->ln2w, l->ln2b, g->y, d);
        matvec(g, &l->ff1, &l->ff2, g->y, g->hid);
        for (uint32_t i = 0; i < g->ff; i++) g->hid[i] = gelu(g->hid[i]);
        matvec(g, &l->ff2, g->nexp ? &l->e1[topic] : nextl, g->hid, add);
        if (g->nexp) {
            matvec(g, &l->e1[topic], &l->e2[topic], g->y, g->hid);
            for (uint32_t i = 0; i < g->ffe; i++) g->hid[i] = gelu(g->hid[i]);
            matvec(g, &l->e2[topic], nextl, g->hid, eo);
            for (int i = 0; i < d; i++) add[i] += eo[i];
        }
        for (int i = 0; i < d; i++) g->x[i] += add[i];
    }
    layernorm(g->x, g->lnfw, g->lnfb, g->y, d);
}

#define EOS_ID 3
#define N_SPECIAL 13

int grw_decode(grw_t *g, const uint32_t *prompt, int np, const uint32_t *allowed, int na,
               int topic, uint32_t *out, int max_out) {
    int d = g->d, t = 0, no = 0;
    if (np > (int)g->ctx || np > 512 || na + 1 > 1024) return -1;
    int64_t t0 = g->now_us ? g->now_us() : 0;
    for (; t < np; t++) {
        after_tok = &g->ck;
        step(g, prompt[t], t, topic);
        matvec(g, &g->ck, t + 1 < np ? &g->ly[0].qkv : &g->cq, g->y, g->hk + (size_t)t * d);
    }
    int64_t t1 = g->now_us ? g->now_us() : 0;
    static float row[1024], q[1024], pv[1024], sc[512];
    while (no < max_out && t < (int)g->ctx) {
        float gl = g->gb[0];
        for (int c = 0; c < d; c++) gl += g->gw[c] * g->y[c];
        float gate = 1.0f / (1.0f + expf(-gl));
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
        matvec(g, &g->cq, &g->ly[0].qkv, g->y, q);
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
        after_tok = &g->cq;
        step(g, best, t, topic);
        t++;
    }
    int64_t t2 = g->now_us ? g->now_us() : 0;
    g->t_prompt_us = t1 - t0; g->t_out_us = t2 - t1;
    return no;
}
