# grw bench: the GRW1 rewriter decoder on the S3 (experiment only)

A bench measurement for the generative rewriter experiment
(`experiments/gen_rewriter` on branch `claude/project-thread-v3xgc9`). **Not part of the device firmware**:
the beta has no generative model, and nothing here is linked into it.

`main/grw_core.c` is `experiments/gen_rewriter/c/grw.c` read from a buffer (mmapped flash). Its float
path is the reference's arithmetic, operation for operation. The bench runs every parity case under five
setups and prints parity, prompt and output tokens/s, ms per step and RAM used:

| | Matrix-vector math | Layer weights read from |
|---|---|---|
| A | float (reference) | mmapped flash |
| B | float | PSRAM copy |
| C | int8 activations on the vector unit (`fq_dot16`) | mmapped flash |
| D | int8 | PSRAM copy |
| E | int8 | PSRAM, next matrix prefetched into internal RAM by core 0 (double buffer) |

The embedding table and fenced output rows are always read in place from flash. The int8 setups quantize
each input vector to int8, so they are not bit-exact; the bar is the same output ids.

## Run

1. Pack: `python3 tools/grw_pack.py model.grw parity.bin grwb.bin`
2. Build: plain `idf.py -B <dir> -D SDKCONFIG=<dir>/sdkconfig build`; Plus: add
   `-D "SDKCONFIG_DEFAULTS=sdkconfig.defaults;sdkconfig.plus" -D GRW_BLOB_OFF=0x900000`.
3. Flash the app at 0x10000, and the blob into the library partition:
   - **plain:** library + 0 = **0x210000**. This overwrites the start of the voice cart, so reflash the
     beta ("Flash beta") afterwards.
   - **Plus:** library + 0x900000 = **0xA10000**, past the large cart, so the cart survives. Reflash only the
     beta app afterwards.
4. Read the serial lines starting with `GRW`.

## PC check

`host/grw_host.c` runs the same core on the PC, with a C stand-in for the int8 dot product. `host/mkfake.py`
plus `host/refdump.c` make random GRW1 models, with outputs from the reference decoder, to check the port
before the real model is available.
