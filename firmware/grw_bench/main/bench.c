/* grw bench (EXPERIMENT ONLY, never part of the device firmware): runs the GRW1 rewriter decoder on the S3
 * and prints parity and speed for several setups. The model + parity cases come as one "GRWB" blob that
 * tools/grw_pack.py writes, flashed into the library partition at GRW_BLOB_OFF (see README.md). */
#include <stdio.h>
#include <string.h>
#include "grw_core.h"
#include "esp_heap_caps.h"
#include "esp_partition.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

#ifndef GRW_BLOB_OFF
#define GRW_BLOB_OFF 0
#endif
static int64_t now(void) { return esp_timer_get_time(); }
static void *zal_ps(size_t n) { void *p = heap_caps_aligned_calloc(16, 1, n, MALLOC_CAP_SPIRAM); return p; }
static void *zal_in(size_t n) { void *p = heap_caps_aligned_calloc(16, 1, n, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT); return p ? p : zal_ps(n); }
static size_t in_free(void) { return heap_caps_get_free_size(MALLOC_CAP_INTERNAL); }
static size_t ps_free(void) { return heap_caps_get_free_size(MALLOC_CAP_SPIRAM); }

/* ---- weights copied to PSRAM ---- */
static void to_psram(void *ctx, grw_mat8 *m) {
    size_t n = (size_t)m->rows * m->cols; int8_t *p = heap_caps_aligned_alloc(16, n, MALLOC_CAP_SPIRAM);
    if (!p) { *(int *)ctx = 1; return; }
    memcpy(p, m->w, n); m->w = p;
}
static void free_copy(void *ctx, grw_mat8 *m) { (void)ctx; heap_caps_free((void *)m->w); }
static void max_mat(void *ctx, grw_mat8 *m) { size_t n = (size_t)m->rows * m->cols; if (n > *(size_t *)ctx) *(size_t *)ctx = n; }

/* ---- double-buffered prefetch: core 0 copies the next matrix into internal RAM while core 1 computes ---- */
static struct {
    int8_t *buf[2]; size_t cap; const grw_mat8 *held[2];
    int pending; SemaphoreHandle_t go, done; const grw_mat8 *job; int job_i;
    unsigned hits, misses;
} PF;
static void pf_task(void *a) {
    for (;;) {
        xSemaphoreTake(PF.go, portMAX_DELAY);
        memcpy(PF.buf[PF.job_i], PF.job->w, (size_t)PF.job->rows * PF.job->cols);
        xSemaphoreGive(PF.done);
    }
}
static const int8_t *pf_fetch(void *ctx, const grw_mat8 *m, const grw_mat8 *next) {
    if (PF.pending) { xSemaphoreTake(PF.done, portMAX_DELAY); PF.pending = 0; }
    int idx = PF.held[0] == m ? 0 : PF.held[1] == m ? 1 : -1;
    if (idx < 0) PF.misses++; else PF.hits++;
    if (next && next != m && (size_t)next->rows * next->cols <= PF.cap) {
        int tgt = idx == 0 ? 1 : 0;
        PF.held[tgt] = next; PF.job = next; PF.job_i = tgt; PF.pending = 1;
        xSemaphoreGive(PF.go);
    }
    return idx < 0 ? m->w : PF.buf[idx];
}

typedef struct { const char *name; int int8, psram, prefetch; } setup_t;
static const setup_t SETUPS[] = {
    { "A float, weights in flash",          0, 0, 0 },
    { "B float, weights in PSRAM",          0, 1, 0 },
    { "C int8 kernel, weights in flash",    1, 0, 0 },
    { "D int8 kernel, weights in PSRAM",    1, 1, 0 },
    { "E int8 kernel, PSRAM + prefetch",    1, 1, 1 },
};

static void run(void *arg) {
    vTaskDelay(pdMS_TO_TICKS(1500));
    const esp_partition_t *part = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, "library");
    const uint8_t *rom = NULL; esp_partition_mmap_handle_t mh;
    if (!part || esp_partition_mmap(part, 0, part->size, ESP_PARTITION_MMAP_DATA, (const void **)&rom, &mh) != ESP_OK) { printf("GRW no library partition\n"); vTaskDelete(0); }
    const uint8_t *b = rom + GRW_BLOB_OFF; uint32_t h[5]; memcpy(h, b, sizeof h);
    if (memcmp(b, "GRWB", 4) || GRW_BLOB_OFF + h[3] + h[4] > part->size) { printf("GRW no GRWB blob at library+0x%x\n", GRW_BLOB_OFF); vTaskDelete(0); }
    const uint8_t *model = b + h[1]; size_t mlen = h[2]; const uint32_t *pc = (const uint32_t *)(b + h[3]);
    printf("GRW model %u bytes, %u cases; internal free %u largest %u, psram free %u\n", (unsigned)mlen, (unsigned)pc[0],
           (unsigned)in_free(), (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT), (unsigned)ps_free());
    PF.go = xSemaphoreCreateBinary(); PF.done = xSemaphoreCreateBinary();
    xTaskCreatePinnedToCore(pf_task, "grw_pf", 3072, NULL, 5, NULL, 0);
    for (int si = 0; si < (int)(sizeof SETUPS / sizeof SETUPS[0]); si++) {
        const setup_t *S = &SETUPS[si];
        size_t in0 = in_free(), ps0 = ps_free();
        static grw_t g; memset(&g, 0, sizeof g);
        int rc = grw_open(&g, model, mlen, zal_ps, zal_in);
        if (rc) { printf("GRW %s: open failed %d\n", S->name, rc); continue; }
        g.int8 = S->int8; g.now_us = now;
        int oom = 0;
        if (S->psram) grw_each_mat(&g, to_psram, &oom);
        if (oom) { printf("GRW %s: no PSRAM for the weights\n", S->name); continue; }
        if (S->prefetch) {
            size_t mx = 0; grw_each_mat(&g, max_mat, &mx);
            size_t lg = heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
            PF.cap = mx; if (2 * PF.cap + 24576 > lg) PF.cap = lg > 24576 + 32768 ? ((lg - 24576) / 2) & ~(size_t)15 : 0;
            if (PF.cap) {
                PF.buf[0] = heap_caps_aligned_alloc(16, PF.cap, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
                PF.buf[1] = heap_caps_aligned_alloc(16, PF.cap, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
            }
            if (!PF.cap || !PF.buf[0] || !PF.buf[1]) { printf("GRW %s: no internal RAM for 2 buffers\n", S->name); continue; }
            PF.held[0] = PF.held[1] = NULL; PF.pending = 0; PF.hits = PF.misses = 0;
            g.fetch = pf_fetch;
            printf("GRW   prefetch buffers 2 x %u bytes (largest matrix %u)\n", (unsigned)PF.cap, (unsigned)mx);
        }
        size_t in1 = in_free(), ps1 = ps_free();
        size_t in_min = in1, ps_min = ps1;
        const uint32_t *p = pc; uint32_t n = *p++, match = 0, pt = 0, ot = 0; int64_t tp = 0, to = 0, worst = 0;
        for (uint32_t i = 0; i < n; i++) {
            uint32_t topic = *p++, np = *p++; const uint32_t *pr = p; p += np;
            uint32_t na = *p++; const uint32_t *a = p; p += na;
            uint32_t ne = *p++; const uint32_t *e = p; p += ne;
            static uint32_t o[512];
            int no = grw_decode(&g, pr, np, a, na, topic, o, 120);
            int ok = no == (int)ne && !memcmp(o, e, 4 * ne); match += ok;
            if (!ok) printf("GRW   case %u differs (got %d ids, want %u)\n", (unsigned)i, no, (unsigned)ne);
            pt += np; ot += no > 0 ? no : 0; tp += g.t_prompt_us; to += g.t_out_us;
            if (g.t_prompt_us + g.t_out_us > worst) worst = g.t_prompt_us + g.t_out_us;
            if (in_free() < in_min) in_min = in_free();
            if (ps_free() < ps_min) ps_min = ps_free();
        }
        if (PF.pending) { xSemaphoreTake(PF.done, portMAX_DELAY); PF.pending = 0; }
        printf("GRW %s: parity %u/%u | prompt %.1f tok/s, output %.1f tok/s | per step: mean %.0f ms, worst %.0f ms "
               "(prompt %.0f + output %.0f ms) | RAM used: internal %u, PSRAM %u bytes (+ %u model in flash)",
               S->name, (unsigned)match, (unsigned)n, pt / (tp / 1e6), ot / (to / 1e6), (tp + to) / 1e3 / n, worst / 1e3,
               tp / 1e3 / n, to / 1e3 / n, (unsigned)(in0 - in_min), (unsigned)(ps0 - ps_min), (unsigned)mlen);
        if (S->prefetch) printf(" | prefetch hits %u misses %u", PF.hits, PF.misses);
        printf("\n");
        if (S->prefetch) { heap_caps_free(PF.buf[0]); heap_caps_free(PF.buf[1]); PF.buf[0] = PF.buf[1] = NULL; }
        if (S->psram) grw_each_mat(&g, free_copy, NULL);
        heap_caps_free(g.kc); heap_caps_free(g.vc); heap_caps_free(g.hk); heap_caps_free(g.x); heap_caps_free(g.y);
        heap_caps_free(g.q); heap_caps_free(g.att); heap_caps_free(g.hid);
        for (uint32_t i = 0; i < g.L; i++) { heap_caps_free(g.ly[i].e1); heap_caps_free(g.ly[i].e2); }
        heap_caps_free(g.ly);
    }
    printf("GRW done (static scratch in .bss: ~33 KB internal, not counted above)\n");
    vTaskDelete(0);
}
void app_main(void) { xTaskCreatePinnedToCore(run, "grw", 16384, NULL, 5, NULL, 1); }
