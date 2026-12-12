/* Host check for the bench port: runs grw_core (float and int8 paths) on model.grw + parity.bin, as the
 * S3 bench does, with the C fallback for the int8 dot.
 *   cc -O2 -I../main -o grw_host grw_host.c ../main/grw_core.c -lm && ./grw_host model.grw parity.bin */
#include "grw_core.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
int32_t fq_dot16(const int8_t *a, const int8_t *b, int n16) { int32_t s = 0; for (int i = 0; i < 16 * n16; i++) s += a[i] * b[i]; return s; }
static void *zal(size_t n) { void *p = aligned_alloc(16, (n + 15) & ~(size_t)15); if (p) memset(p, 0, (n + 15) & ~(size_t)15); return p; }
static int64_t now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000000LL + t.tv_nsec / 1000; }
static uint8_t *slurp(const char *p, long *n) {
    FILE *f = fopen(p, "rb"); if (!f) return NULL;
    fseek(f, 0, SEEK_END); *n = ftell(f); rewind(f);
    uint8_t *b = zal(*n); if (fread(b, 1, *n, f) != (size_t)*n) return NULL; fclose(f); return b;
}
int main(int argc, char **argv) {
    if (argc < 3) return 1;
    long mn, pn; uint8_t *m = slurp(argv[1], &mn), *pb = slurp(argv[2], &pn);
    if (!m || !pb) return 1;
    for (int mode = 0; mode < 2; mode++) {
        grw_t g; memset(&g, 0, sizeof g);
        int rc = grw_open(&g, m, mn, zal, zal);
        if (rc) { printf("open %d\n", rc); return 1; }
        g.int8 = mode; g.now_us = now;
        const uint32_t *p = (const uint32_t *)pb; uint32_t n = *p++, match = 0, pt = 0, ot = 0; int64_t tp = 0, to = 0;
        for (uint32_t i = 0; i < n; i++) {
            uint32_t topic = *p++, np = *p++; const uint32_t *pr = p; p += np;
            uint32_t na = *p++; const uint32_t *a = p; p += na;
            uint32_t ne = *p++; const uint32_t *e = p; p += ne;
            uint32_t o[512]; int no = grw_decode(&g, pr, np, a, na, topic, o, 120);
            int ok = no == (int)ne && !memcmp(o, e, 4 * ne); match += ok;
            if (!ok) printf("  %s case %u differs (got %d ids, want %u)\n", mode ? "int8" : "float", i, no, ne);
            pt += np; ot += no; tp += g.t_prompt_us; to += g.t_out_us;
        }
        printf("%s: parity %u/%u  prompt %.0f tok/s  output %.0f tok/s\n", mode ? "int8 " : "float", match, n,
               pt / (tp / 1e6), ot / (to / 1e6));
    }
    return 0;
}
