/* S3-native flow engine (F1, F3, F4, F6, F7) in C99. Reads the bank file defined in s3n_format.h
 * straight from memory (flash on the device), no malloc: the caller owns every buffer.
 * Must stay bit-exact with experiments/s3native/framework/flow.py (tests/test_engine.py). */
#pragma once
#include <stdint.h>
#include "../framework/s3n_format.h"

#define S3N_MAX_CARDS 256
#define S3N_MAX_PULL (S3N_TOPK_CARDS + 8)
#define S3N_MAX_BLANKS 8

typedef struct {
    int32_t life_margin, topk_frames, topk_cards, use_vq, word_margin;
    double repel_weight, hit_weight, header_weight, blank_bonus, open_margin, min_open, temp;
} s3n_params;

enum { S3N_ACT_TILES = 0, S3N_ACT_OPEN = 1, S3N_ACT_ASK = 2, S3N_ACT_LIFE = 3 };

typedef struct {
    int32_t life_hit, life_frame, life_card;
    int32_t n_top, top_card[S3N_TOPK_CARDS], top_score[S3N_TOPK_CARDS];
    int32_t n_pulled, pull_card[S3N_MAX_PULL], hit_score[S3N_MAX_PULL], repel[S3N_MAX_PULL];
    int32_t n_judge, judge_card[3];
    double judge_pct[3];
    int32_t action, opened, question;
    int32_t n_blanks, blank_id[S3N_MAX_BLANKS], blank_word[S3N_MAX_BLANKS];  /* word = bank word-table id */
    int64_t macs[5];                                                         /* F1 F3 F4 F6 F7 */
} s3n_result;

typedef struct {
    const uint8_t *buf;
    const s3n_bank_header *h;
    const s3n_index_entry *idx;
    const int8_t *codebook;
    const s3n_life_table *life;
    const s3n_life_entry *life_ent;
    const int8_t *life_protos;
} s3n_bank;

int s3n_bank_open(s3n_bank *b, const uint8_t *buf, uint32_t len);   /* 0 = ok */
void s3n_params_default(s3n_params *p);
/* frames: T x S3N_EAR_DIM int8; scratch: >= T * 4 bytes */
void s3n_run(const s3n_bank *b, const s3n_params *p, const int8_t *frames, int32_t T,
             int32_t *scratch, s3n_result *r);
