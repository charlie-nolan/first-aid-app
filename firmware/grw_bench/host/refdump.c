/* Fills the expected outputs of cases.bin with the REFERENCE decoder (grw.c, included), writing parity.bin. */
#define GRW_NO_MAIN
#include GRW_REF
static uint32_t rd(FILE *f) { uint32_t v; if (fread(&v, 4, 1, f) != 1) exit(9); return v; }
int main(int argc, char **argv) {
    grw_t g = {0}; if (grw_load(&g, argv[1])) return 1;
    FILE *f = fopen(argv[2], "rb"), *o = fopen(argv[3], "wb");
    uint32_t n = rd(f); fwrite(&n, 4, 1, o);
    for (uint32_t i = 0; i < n; i++) {
        uint32_t t = rd(f), np = rd(f), p[512], na, a[512], ne, out[512];
        for (uint32_t j = 0; j < np; j++) p[j] = rd(f);
        na = rd(f); for (uint32_t j = 0; j < na; j++) a[j] = rd(f);
        ne = rd(f); for (uint32_t j = 0; j < ne; j++) rd(f);
        int no = grw_decode(&g, p, np, a, na, t, out, 120);
        fwrite(&t, 4, 1, o); fwrite(&np, 4, 1, o); fwrite(p, 4, np, o); fwrite(&na, 4, 1, o); fwrite(a, 4, na, o);
        ne = no; fwrite(&ne, 4, 1, o); fwrite(out, 4, ne, o);
    }
    fclose(o); return 0;
}
