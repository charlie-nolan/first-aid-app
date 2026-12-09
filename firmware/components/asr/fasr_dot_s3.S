// fasr_dot_s3.S - int8 dot product on the ESP32-S3 vector unit (PIE): 16 multiply-adds per instruction.
// int32_t fq_dot16(const int8_t *a, const int8_t *b, int n16)
//   a, b: 16-byte aligned; n16 >= 1 blocks of 16 bytes. Exact integer sum (40-bit ACCX, low 32 bits read).
// Written for this engine; the load-while-multiply pattern follows Espressif's esp-nn
// (esp_nn_dot_s8_aligned_esp32s3, Apache License 2.0, see LICENSE-esp-nn.txt). No esp-nn code is linked.
    .text
    .align  4
    .global fq_dot16
    .type   fq_dot16, @function
fq_dot16:
    entry   a1, 32
    ee.zero.accx
    ee.vld.128.ip   q0, a2, 16
    ee.vld.128.ip   q1, a3, 16
    addi    a4, a4, -1
    beqz    a4, .Llast
    loopgtz a4, .Lloop_end
    ee.vmulas.s8.accx.ld.ip  q0, a2, 16, q0, q1
    ee.vld.128.ip   q1, a3, 16
.Lloop_end:
.Llast:
    ee.vmulas.s8.accx  q0, q1
    nop
    nop
    rur.accx_0 a2
    retw.n
    .size   fq_dot16, . - fq_dot16

// int32_t fq_dot16u(const int8_t *a, const int8_t *b, int n16)
//   a 16-byte aligned, b any alignment; reads up to 16 bytes past b + 16 * n16 (callers keep that readable).
//   Unaligned loads as in esp-nn's esp_nn_dot_s8_unaligned_esp32s3 (ee.ld.128.usar + ee.src.q.qup).
    .align  4
    .global fq_dot16u
    .type   fq_dot16u, @function
fq_dot16u:
    entry   a1, 32
    ee.zero.accx
    ee.ld.128.usar.ip   q0, a3, 16
    loopgtz a4, .Lu_end
    ee.vld.128.ip       q1, a2, 16
    ee.ld.128.usar.ip   q2, a3, 16
    ee.src.q.qup        q4, q0, q2
    ee.vmulas.s8.accx   q4, q1
.Lu_end:
    nop
    nop
    rur.accx_0 a2
    retw.n
    .size   fq_dot16u, . - fq_dot16u

// void fq_dot16_rows(const int8_t *x, int xstride, const int8_t *w, int n16, int T, int32_t *out)
//   out[t] = dot(x + t * xstride, w) for t < T: one weight row against every frame in one call (the N64 "microcode"
//   idea: one small routine per job instead of a call per dot product). x, w 16-byte aligned; xstride a multiple of 16.
    .align  4
    .global fq_dot16_rows
    .type   fq_dot16_rows, @function
fq_dot16_rows:
    entry   a1, 32
    beqz    a6, .Lr_done
    addi    a10, a5, -1             // inner blocks after the first
.Lr_t:
    mov     a8, a2                  // this frame
    mov     a9, a4                  // the weight row
    ee.zero.accx
    ee.vld.128.ip   q0, a8, 16
    ee.vld.128.ip   q1, a9, 16
    beqz    a10, .Lr_last
    loopgtz a10, .Lr_end
    ee.vmulas.s8.accx.ld.ip  q0, a8, 16, q0, q1
    ee.vld.128.ip   q1, a9, 16
.Lr_end:
.Lr_last:
    ee.vmulas.s8.accx  q0, q1
    nop
    nop
    rur.accx_0 a11
    s32i    a11, a7, 0
    addi    a7, a7, 4
    add     a2, a2, a3
    addi    a6, a6, -1
    bnez    a6, .Lr_t
.Lr_done:
    retw.n
    .size   fq_dot16_rows, . - fq_dot16_rows
