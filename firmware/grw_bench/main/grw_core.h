/* grw_core: the GRW1 rewriter decoder (experiments/gen_rewriter/c/grw.c on branch claude/project-thread-v3xgc9),
 * ported for the S3 bench. BENCH EXPERIMENT ONLY: nothing here is linked into the device firmware.
 * Same math as the reference; the model is read in place from a buffer (mmapped flash on the S3).
 * Options per run: int8 activations on the vector unit (fq_dot16), and a weight-fetch hook (PSRAM copy,
 * double-buffered prefetch into internal RAM). */
#pragma once
#include <stddef.h>
#include <stdint.h>

typedef struct { int rows, cols; const float *s; const int8_t *w; } grw_mat8;
typedef struct {
    const float *ln1w, *ln1b, *ln2w, *ln2b;
    grw_mat8 qkv, proj, ff1, ff2;
    grw_mat8 *e1, *e2;
} grw_layer;
typedef struct grw grw_t;
/* returns the weight bytes to use for m now; next = the matrix the decoder will use after m (prefetch hint) */
typedef const int8_t *(*grw_fetch_fn)(void *ctx, const grw_mat8 *m, const grw_mat8 *next);
struct grw {
    uint32_t V, d, L, H, ff, ctx, nexp, ffe;
    grw_mat8 tok, pos;
    grw_layer *ly;
    const float *lnfw, *lnfb;
    grw_mat8 cq, ck;
    const float *gw, *gb;
    float *hk, *kc, *vc, *x, *y, *q, *att, *hid;
    /* options */
    int int8;                       /* 1: quantize each input vector to int8 and use the int8 dot kernel */
    grw_fetch_fn fetch; void *fetch_ctx;
    int64_t (*now_us)(void);
    /* last decode: time spent on prompt tokens and on output tokens */
    int64_t t_prompt_us, t_out_us;
};
typedef void *(*grw_alloc_fn)(size_t n);     /* 16-byte aligned, zeroed */
int grw_open(grw_t *g, const uint8_t *blob, size_t n, grw_alloc_fn big, grw_alloc_fn fast);
int grw_decode(grw_t *g, const uint32_t *prompt, int np, const uint32_t *allowed, int na,
               int topic, uint32_t *out, int max_out);
/* every weight matrix in decoding order, for relocating weights (PSRAM copy): calls f on each */
void grw_each_mat(grw_t *g, void (*f)(void *ctx, grw_mat8 *m), void *ctx);
