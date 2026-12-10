/* ui.c - see ui.h. Screen layout (250 x 122, landscape):
 *
 *   header  window number + node label ............ page/pages  battery
 *   body    passage text (cart_page), a picture, or a list
 *   footer  the passage's citation (or caption, or the disclaimer)
 *
 * Every page of a passage shows that passage's citation, so a reader never
 * sees manual text without its source. The only words written here rather than
 * taken from the cartridge are UI labels (menu items, "Library", the battery
 * lock note); medical wording always comes from the cartridge. */
#include "ui.h"
#include <string.h>
#include <stdbool.h>
#include <stdio.h>

#define MAXP 64                          /* passages per node we can page through */
#define LIST_MAX 16

/* ---------------------------------------------------------------- drawing */
static void fb_clear(cart_fb_t *fb) { memset(fb->bits, 0, (size_t)fb->stride * fb->h); }
static void fb_px(cart_fb_t *fb, int x, int y) {
    if (x >= 0 && y >= 0 && x < fb->w && y < fb->h) fb->bits[y * fb->stride + (x >> 3)] |= 0x80 >> (x & 7);
}
static void fb_hline(cart_fb_t *fb, int x0, int x1, int y) { for (int x = x0; x <= x1; x++) fb_px(fb, x, y); }
static void fb_xor_rect(cart_fb_t *fb, int x0, int y0, int w, int h) {
    for (int y = y0; y < y0 + h; y++)
        for (int x = x0; x < x0 + w; x++)
            if (x >= 0 && y >= 0 && x < fb->w && y < fb->h) fb->bits[y * fb->stride + (x >> 3)] ^= 0x80 >> (x & 7);
}

/* font style = family * sizes + size (romkit: 0-2 Lexend, 3-5 Bitter) */
static unsigned ST(const ui_t *u, unsigned size) { return u->s->family * cart_font_sizes(u->c) + size; }

typedef struct { int lh0, hdr_h, ftr_y, body_y, body_h; } lay_t;
#define FONT(u) ((u)->font_fit != 0xFF ? (u)->font_fit : (u)->s->font)   /* reading size, or the pace page's fitted size */
static lay_t layout(const ui_t *u) {
    lay_t l; l.lh0 = cart_font_line_height(u->c, ST(u, 0));
    l.hdr_h = l.lh0 + 1;
    l.ftr_y = UI_H - l.lh0 - 1;
    l.body_y = l.hdr_h + 3;
    l.body_h = l.ftr_y - 2 - l.body_y;
    return l;
}
static int base_of(const ui_t *u, unsigned size, int top) { int lh = cart_font_line_height(u->c, ST(u, size)); return top + lh - lh / 4; }

/* Draw s at (x, baseline), cut with "..." to fit maxw. Returns width drawn. */
static int draw_fit(ui_t *u, cart_fb_t *fb, unsigned size, int bold, int x, int base, int maxw, const char *s) {
    if (cart_draw_str(u->c, ST(u, size), bold, 0, 0, 0, s) <= maxw) return cart_draw_str(u->c, ST(u, size), bold, fb, x, base, s);
    char t[96]; size_t n = strlen(s); if (n > sizeof t - 4) n = sizeof t - 4;
    while (n > 0) {
        memcpy(t, s, n); strcpy(t + n, "...");
        if (cart_draw_str(u->c, ST(u, size), bold, 0, 0, 0, t) <= maxw) break;
        n--;
    }
    if (!n) strcpy(t, "...");
    return cart_draw_str(u->c, ST(u, size), bold, fb, x, base, t);
}
static int draw_right(ui_t *u, cart_fb_t *fb, unsigned size, int bold, int xr, int base, const char *s) {
    int w = cart_draw_str(u->c, ST(u, size), bold, 0, 0, 0, s);
    cart_draw_str(u->c, ST(u, size), bold, fb, xr - w, base, s);
    return w;
}
/* Word-wrap a plain C string (UI messages only). When it doesn't fit in h, the last line ends in "...". */
static void draw_wrap(ui_t *u, cart_fb_t *fb, unsigned size, int x, int y, int w, int h, const char *s) {
    int lh = cart_font_line_height(u->c, ST(u, size)), cy = y;
    char line[96];
    while (*s && cy + lh <= y + h) {
        size_t n = 0, brk = 0;
        while (s[n] && s[n] != '\n' && n < sizeof line - 1) {
            memcpy(line, s, n + 1); line[n + 1] = 0;
            if (cart_draw_str(u->c, ST(u, size), 0, 0, 0, 0, line) > w) break;
            n++;
            if (s[n] == ' ') brk = n;
        }
        if (s[n] && s[n] != '\n' && brk) n = brk;
        if (!n && *s != '\n') n = 1;
        const char *rest = s + n; while (*rest == ' ' || *rest == '\n') rest++;
        if (*rest && cy + 2 * lh > y + h) {                /* last line that fits, text left over: cut with "..." */
            char t[96]; size_t k = 0;
            for (const char *q = s; *q && k < sizeof t - 1; q++) t[k++] = *q == '\n' ? ' ' : *q;
            t[k] = 0;
            draw_fit(u, fb, size, 0, x, base_of(u, size, cy), w, t);
            return;
        }
        memcpy(line, s, n); line[n] = 0;
        cart_draw_str(u->c, ST(u, size), 0, fb, x, base_of(u, size, cy), line);
        cy += lh; s += n;
        while (*s == ' ' || *s == '\n') s++;
    }
}
static const char *T(ui_t *u, uint16_t id, char *buf, size_t cap) {
    if (id == CART_NONE) { buf[0] = 0; return buf; }
    cart_text(u->c, id, 0, buf, cap);
    for (char *p = buf; *p; p++) if (*p == CART_TXT_HEADING || *p == CART_TXT_BULLET || *p == '\n') *p = ' ';
    return buf;
}

/* --------------------------------------------------------- picture drawing */
typedef struct { cart_fb_t *fb; int x0, y0, ymax, crop; } pic_ctx_t;
static void pic_row(void *user, int y, const uint8_t *row, int bpr) {
    pic_ctx_t *p = user; int yy = p->y0 + y;
    if (yy < 0 || yy > p->ymax) return;
    for (int x = 0; x < bpr * 8; x++)
        if (row[x >> 3] & (0x80 >> (x & 7))) fb_px(p->fb, p->x0 + x - p->crop, yy);
}
static void draw_pic(ui_t *u, cart_fb_t *fb, uint16_t id, int y0, int h, cart_pic_t *out) {
    cart_pic_t p;
    if (cart_pic(u->c, id, &p)) return;
    pic_ctx_t ctx = { fb, 0, y0 + (h - (int)p.h) / 2, y0 + h - 1, 0 };
    if (p.w > UI_W) ctx.crop = (p.w - UI_W) / 2; else ctx.x0 = (UI_W - p.w) / 2;   /* pan pictures: centre crop for now */
    if (ctx.y0 < y0) ctx.y0 = y0;                                                  /* too tall: top-align */
    cart_pic_decode(&p, pic_row, &ctx);
    if (out) *out = p;
}

/* ------------------------------------------------------- node page layout */
#define CH_MAX 64                        /* choices shown per node */
static int vis_choices(ui_t *u, const cart_node_t *n, uint8_t *out);
typedef struct {
    const cart_node_t *n;
    int fig, nomatch, npas, per, choice_pages, total, nch, grid;
    uint8_t pp[MAXP];                    /* pages per passage */
    uint8_t ch[CH_MAX];                  /* visible choice indexes */
    uint16_t about; int ap;              /* reference shelf: catalog line on a manual's first screen */
} pages_t;
enum { SEG_FIG, SEG_PAS, SEG_NOMATCH, SEG_CHOICES, SEG_ABOUT };

static int tree_is_ref(const cart_t *c, uint16_t t);
/* The catalog line for a reference-shelf manual, shown before its chapter list:
 * cartridge string "ABOUT#<tree index>" (string names are at most 31 chars, so
 * the index rather than the title). CART_NONE for anything else. */
static uint16_t about_text(ui_t *u, uint16_t id) {
    const cart_node_t *n = cart_node(u->c, id);
    if (!n || !tree_is_ref(u->c, n->tree)) return CART_NONE;
    cart_tree_t tr = cart_tree(u->c, n->tree);
    if (tr.root != id) return CART_NONE;
    char name[16]; snprintf(name, sizeof name, "ABOUT#%u", (unsigned)n->tree);
    return cart_string(u->c, name);
}
static void node_pages(ui_t *u, uint16_t id, pages_t *P) {
    lay_t l = layout(u);
    memset(P, 0, sizeof *P);
    P->n = cart_node(u->c, id);
    if (!P->n) { P->total = 1; return; }
    P->fig = P->n->figure != CART_NONE;
    P->about = about_text(u, id);
    if (P->about != CART_NONE) {
        int k = cart_page(u->c, P->about, ST(u, FONT(u)), 0, 0, 4, l.body_y, UI_W - 8, l.body_h, u->scratch, sizeof u->scratch);
        P->ap = k < 1 ? 1 : k;
        P->total += P->ap;
    }
    P->nomatch = (P->n->flags & CART_NODE_NO_MATCH) != 0;
    P->npas = P->n->n_passages + P->n->n_lookalikes; if (P->npas > MAXP) P->npas = MAXP;
    for (int i = 0; i < P->npas; i++) {
        cart_passage_t ps = cart_node_passage(u->c, P->n, i);
        int k = cart_page(u->c, ps.text, ST(u, FONT(u)), 0, 0, 4, l.body_y, UI_W - 8, l.body_h, u->scratch, sizeof u->scratch);
        P->pp[i] = (uint8_t)(k < 1 ? 1 : k > 255 ? 255 : k);
        P->total += P->pp[i];
    }
    P->per = l.body_h / cart_font_line_height(u->c, ST(u, FONT(u))); if (P->per < 1) P->per = 1;
    P->nch = vis_choices(u, P->n, P->ch);
    P->grid = u->has_window_keys && P->nch && P->nch <= 4;   /* one answer per corner button */
    P->choice_pages = !P->nch ? 0 : P->grid ? 1 : (P->nch + P->per - 1) / P->per;
    P->total += P->fig + P->nomatch + P->choice_pages;
    if (!P->total) P->total = 1;
}
static int locate(const pages_t *P, int page, int *index, int *sub) {
    if (P->ap) { if (page < P->ap) { *index = 0; *sub = page; return SEG_ABOUT; } page -= P->ap; }
    if (P->fig) { if (page == 0) { *index = 0; *sub = 0; return SEG_FIG; } page--; }
    for (int i = 0; i < P->npas; i++) { if (page < P->pp[i]) { *index = i; *sub = page; return SEG_PAS; } page -= P->pp[i]; }
    if (P->nomatch) { if (page == 0) { *index = 0; *sub = 0; return SEG_NOMATCH; } page--; }
    *index = 0; *sub = page; return SEG_CHOICES;
}
static int first_choice_page(const pages_t *P) { return P->total - P->choice_pages; }

/* ----------------------------------------------------------------- state */
static ui_window_t *W(ui_t *u) { return &u->s->win[u->s->cur]; }

/* Sticky context filter: choices and sections that don't fit the chosen state /
 * season / activity are hidden. Emergency nodes always show (cart_node_visible). */
#define VIS_MAX 128     /* trees shown; tree indices are uint8_t (0xFF = none), so keep this < 255 */
static int vis_choices(ui_t *u, const cart_node_t *n, uint8_t *out) {
    int k = 0;
    for (unsigned i = 0; n && i < n->n_choices && k < CH_MAX; i++)
        if (cart_node_visible(u->c, cart_node_choice(u->c, n, i).to, &u->s->ctx)) out[k++] = (uint8_t)i;
    return k;
}
/* Unreviewed trees (the packer's unreviewed flag) are whole manuals that no
 * one has signed off for first aid yet. They are listed and read like any tree,
 * but every page says "Unreviewed", and they never fill the default windows.
 * Libraries packed before the flag existed only mark them with shelf
 * "reference", so that still counts. */
static int tree_is_ref(const cart_t *c, uint16_t t) {
    if (t >= c->n_trees) return 0;
    cart_tree_t tr = cart_tree(c, t);
    if (tr.unreviewed) return 1;
    if (tr.shelf == CART_NONE) return 0;
    char b[16]; cart_text(c, tr.shelf, 0, b, sizeof b);
    return strcmp(b, "reference") == 0;
}
#define REF_MARK "Unreviewed"
/* A manual on the reference shelf (not a draft topic): only manuals read on continuously across sections. */
static int tree_is_manual(const cart_t *c, uint16_t t) {
    if (t >= c->n_trees) return 0;
    cart_tree_t tr = cart_tree(c, t);
    if (tr.shelf == CART_NONE) return 0;
    char b[16]; cart_text(c, tr.shelf, 0, b, sizeof b);
    return strcmp(b, "reference") == 0;
}
static int vis_trees(ui_t *u, uint8_t *out) {
    int k = 0;
    for (unsigned t = 0; t < u->c->n_trees && k < VIS_MAX; t++)
        if (cart_node_visible(u->c, cart_tree(u->c, (uint16_t)t).root, &u->s->ctx)) out[k++] = (uint8_t)t;
    return k;
}

/* Library folders: a tree with a cartridge string "GROUP#<tree index>" belongs to
 * the folder of that name. The top level lists folders (in order of their first
 * tree) and any ungrouped trees; a folder lists its trees. A folder entry is
 * LIB_FOLDER + its first tree's index. Cartridges without GROUP# strings get the
 * old flat list. */
#define LIB_FOLDER 0x100
static int tree_group(ui_t *u, unsigned t, char *b, size_t cap) {
    char name[16]; snprintf(name, sizeof name, "GROUP#%u", t);
    uint16_t id = cart_string(u->c, name);
    if (id == CART_NONE) { if (cap) b[0] = 0; return 0; }
    cart_text(u->c, id, 0, b, cap);
    return b[0] != 0;
}
static int lib_entries(ui_t *u, uint16_t *out) {
    uint8_t v[VIS_MAX]; int k = vis_trees(u, v), n = 0;
    char g[40], h[40];
    if (u->lib_folder != 0xFF) {
        tree_group(u, u->lib_folder, h, sizeof h);
        for (int i = 0; i < k; i++)
            if (tree_group(u, v[i], g, sizeof g) && !strcmp(g, h)) out[n++] = v[i];
        return n;
    }
    for (int i = 0; i < k; i++) {
        if (!tree_group(u, v[i], g, sizeof g)) { out[n++] = v[i]; continue; }
        int seen = 0;
        for (int j = 0; j < i && !seen; j++) if (tree_group(u, v[j], h, sizeof h) && !strcmp(g, h)) seen = 1;
        if (!seen) out[n++] = (uint16_t)(LIB_FOLDER + v[i]);
    }
    return n;
}

void ui_init(ui_t *u, const cart_t *c, ui_saved_t *s) {
    u->c = c; u->s = s;
    u->font_fit = 0xFF; u->pace_node = CART_NONE;
    int fresh = 0;
    if (s->magic != UI_SAVED_MAGIC || s->build_id != c->build_id || s->cur >= UI_WINDOWS) {
        fresh = 1;
        memset(s, 0, sizeof *s);
        s->magic = UI_SAVED_MAGIC; s->build_id = c->build_id; s->font = 0;            /* smallest size: most text per page */
        /* window 1 = home tree, then the other trees in order, skipping the reference shelf */
        int t = c->n_trees ? c->home_tree % c->n_trees : 0;
        for (int i = 0; i < UI_WINDOWS; i++) {
            for (unsigned k = 0; i && k < c->n_trees && tree_is_ref(c, (uint16_t)t); k++) t = (t + 1) % c->n_trees;
            s->win[i].node = c->n_trees ? cart_tree(c, (uint16_t)t).root : 0;
            if (c->n_trees) t = (t + 1) % c->n_trees;
        }
    }
    unsigned nf = cart_font_sizes(c);
    if (nf && s->font >= nf) s->font = (uint8_t)(nf - 1);
    if (s->family >= cart_font_families(c)) s->family = 0;
    /* Boot and wake open the Home tiles (Injury / Survival); TALK there goes back
     * to the page being read. The Library is a menu item (Charlie, 2026-11-08:
     * not a default page). A fresh start's reading window is the first topic that
     * isn't a reference book. */
    if (fresh && c->n_trees && tree_is_ref(c, c->home_tree % c->n_trees))
        for (unsigned t = 0; t < c->n_trees; t++)
            if (!tree_is_ref(c, (uint16_t)t)) { s->win[0].node = cart_tree(c, (uint16_t)t).root; break; }
    u->mode = M_HOME; u->back_mode = M_READ; u->list_sel = 0; u->lib_folder = 0xFF;
    u->home_lvl = 0; u->home_page = 0;   /* Home tiles on every boot and wake (Charlie, 2026-11-08) */
}

static void clamp_page(ui_t *u) {
    pages_t P; node_pages(u, W(u)->node, &P);
    if (W(u)->page >= P.total) W(u)->page = (uint8_t)(P.total - 1);
    if (P.n && W(u)->sel >= P.nch) W(u)->sel = 0;
}
static void go_node(ui_t *u, uint16_t node) {
    ui_window_t *w = W(u);
    if (!cart_node(u->c, node)) return;
    if (node != w->node) {
        if (w->nhist == UI_HIST) { memmove(w->hist, w->hist + 1, sizeof w->hist - sizeof w->hist[0]); w->nhist--; }
        w->hist[w->nhist++] = w->node;
    }
    w->node = node; w->page = 0; w->sel = 0;
    u->mode = M_READ;
}

/* Continuous reading on the reference shelf (CrossInk-style): the sections of a
 * manual are read in order, depth first from its root, and DOWN past the last
 * page of one section opens the next. leaf_walk finds the section after
 * (dir > 0), before (dir < 0) or at (dir == 0) `target`, and the menu path to it
 * from the root, so BACK still leads to its chapter list. */
#define WALK_DEPTH 12
static int leaf_walk(ui_t *u, uint16_t root, uint16_t target, int dir, uint16_t *leaf, uint16_t *path, int *plen) {
    uint16_t sn[WALK_DEPTH]; uint8_t sc[WALK_DEPTH]; int d = 0, found = 0;
    uint16_t prev = CART_NONE, ppath[WALK_DEPTH]; int pplen = 0;
    sn[0] = root; sc[0] = 0; d = 1;
    while (d > 0) {
        const cart_node_t *n = cart_node(u->c, sn[d - 1]);
        if (!n) return 0;
        if (n->n_choices == 0) {                                   /* a section */
            uint16_t id = sn[d - 1];
            if (found && dir > 0) { *leaf = id; *plen = d - 1; memcpy(path, sn, sizeof sn[0] * (d - 1)); return 1; }
            if (id == target) {
                if (dir == 0) { *leaf = id; *plen = d - 1; memcpy(path, sn, sizeof sn[0] * (d - 1)); return 1; }
                if (dir < 0) { if (prev == CART_NONE) return 0; *leaf = prev; *plen = pplen; memcpy(path, ppath, sizeof ppath[0] * pplen); return 1; }
                found = 1;
            }
            prev = id; pplen = d - 1; memcpy(ppath, sn, sizeof sn[0] * (d - 1));
            d--;
        } else if (sc[d - 1] < n->n_choices && d < WALK_DEPTH) {
            uint16_t to = cart_node_choice(u->c, n, sc[d - 1]++).to;
            sn[d] = to; sc[d] = 0; d++;
        } else d--;
    }
    return 0;
}
/* Open section `leaf` with BACK history = its menu path (newest UI_HIST kept). */
static void open_at(ui_t *u, uint16_t leaf, const uint16_t *path, int plen, int last_page) {
    ui_window_t *w = W(u);
    int k = plen > UI_HIST ? plen - UI_HIST : 0;
    w->nhist = 0;
    for (int i = k; i < plen; i++) w->hist[w->nhist++] = path[i];
    w->node = leaf; w->page = 0; w->sel = 0;
    if (last_page) { pages_t P; node_pages(u, leaf, &P); w->page = (uint8_t)(P.total - 1); }
    u->mode = M_READ;
}
static int flow(ui_t *u, int dir) {                          /* 1 if it moved to another section */
    ui_window_t *w = W(u);
    const cart_node_t *n = cart_node(u->c, w->node);
    if (!n || n->n_choices || !tree_is_manual(u->c, n->tree)) return 0;      /* drafts stop at the card's end */
    uint16_t leaf, path[WALK_DEPTH]; int plen;
    if (!leaf_walk(u, cart_tree(u->c, n->tree).root, w->node, dir, &leaf, path, &plen)) return 0;
    if (leaf == w->node) return 0;                                         /* no other section: stay put */
    open_at(u, leaf, path, plen, dir < 0);
    return 1;
}

/* Text size or font changed: page counts change, so go to the start of the
 * passage being read instead of a page number that now means something else. */
static int cur_passage(ui_t *u) {                 /* passage index, or -1 picture, -2 no-match, -3 choices */
    pages_t P; node_pages(u, W(u)->node, &P);
    int idx, sub, seg = locate(&P, W(u)->page, &idx, &sub);
    return seg == SEG_PAS ? idx : seg == SEG_FIG ? -1 : seg == SEG_NOMATCH ? -2 : -3;
}
static void to_passage(ui_t *u, int k) {
    pages_t P; node_pages(u, W(u)->node, &P);
    int p = 0;
    if (k == -1) p = 0;
    else if (k == -3) p = first_choice_page(&P) + W(u)->sel / P.per;
    else if (k == -2) p = P.total - P.choice_pages - 1;
    else { p = P.fig; for (int i = 0; i < k && i < P.npas; i++) p += P.pp[i]; }
    W(u)->page = (uint8_t)(p < 0 ? 0 : p);
}

/* ------------------------------------------------------------- the menu */
enum { MI_SEARCH, MI_FORM, MI_CPR, MI_FLASH, MI_SOS, MI_IR, MI_MESH, MI_FONT, MI_FAMILY, MI_CLEAN, MI_CONTEXT, MI_HOME, MI_LIBRARY, MI_WINDOW, MI_SIG_OFF, MI_SLEEP, MI_COUNT };
_Static_assert(LIST_MAX >= MI_COUNT, "menu_items can list every item once: it[LIST_MAX] must hold them all");
#ifndef CONFIG_LIB_FULL_REFRESH_EVERY
#define CONFIG_LIB_FULL_REFRESH_EVERY 15
#endif
static int menu_items(const ui_t *u, int *out) {
    int n = 0;
    if (u->menu_cpr) out[n++] = MI_CPR;
    if (u->has_search) out[n++] = MI_SEARCH;
    if (u->has_form && u->vs && (u->vs->kind == VS_FORM || u->vs->kind == VS_SKIP)) out[n++] = MI_FORM;           /* opened from a CPR page: hold DOWN, TALK starts the pace */
    out[n++] = MI_FLASH; out[n++] = MI_SOS;
    if (u->has_ir) out[n++] = MI_IR;
    if (u->has_mesh) out[n++] = MI_MESH;
    out[n++] = MI_FONT;
    if (cart_font_families(u->c) > 1) out[n++] = MI_FAMILY;
    out[n++] = MI_CLEAN;
    if (cart_ctx_dims(u->c)) out[n++] = MI_CONTEXT;
    out[n++] = MI_HOME; out[n++] = MI_LIBRARY;
    if (!u->has_window_keys) out[n++] = MI_WINDOW;
    if (!u->menu_cpr) out[n++] = MI_CPR;
    out[n++] = MI_SIG_OFF; out[n++] = MI_SLEEP;
    return n;
}
static void menu_label(const ui_t *u, int item, char *b, size_t cap) {
    static const char *sizes[] = { "small", "medium", "large" };
    const char *on = "  [on]";
    switch (item) {
    case MI_SEARCH:  snprintf(b, cap, "Search by word"); break;
    case MI_FORM:    snprintf(b, cap, "Back to the questions"); break;
    case MI_CPR:     snprintf(b, cap, "CPR pace light%s", u->signal == SIG_CPR ? on : ""); break;
    case MI_FLASH:   snprintf(b, cap, "Flashlight%s", u->signal == SIG_FLASHLIGHT ? on : ""); break;
    case MI_SOS:     snprintf(b, cap, "SOS flash (white)%s", u->signal == SIG_SOS_WHITE ? on : ""); break;
    case MI_IR:      snprintf(b, cap, "SOS flash (IR)%s", u->signal == SIG_IR ? on : ""); break;
    case MI_MESH:    snprintf(b, cap, "Mesh SOS radio%s", u->s->mesh_on ? on : ""); break;
    case MI_FONT:    snprintf(b, cap, "Text size: %s", sizes[u->s->font % 3]); break;
    case MI_FAMILY:  snprintf(b, cap, "Font: %s", cart_font_family_name(u->c, u->s->family)); break;
    case MI_CLEAN:   snprintf(b, cap, "Clean screen every %d pages", u->s->clean ? u->s->clean : CONFIG_LIB_FULL_REFRESH_EVERY); break;
    case MI_CONTEXT: snprintf(b, cap, "Where and when..."); break;
    case MI_HOME:    snprintf(b, cap, "Home"); break;
    case MI_LIBRARY: snprintf(b, cap, "Library"); break;
    case MI_WINDOW:  snprintf(b, cap, "Next window (%d of %d)", u->s->cur + 1, UI_WINDOWS); break;
    case MI_SIG_OFF: snprintf(b, cap, "All signals off"); break;
    default:         snprintf(b, cap, "Sleep now"); break;
    }
}

/* ------------------------------------------------------------- rendering */
/* Battery outline 15 x 8 with a nub, filled in 11 steps; a charging bolt is
 * cut out of the fill. Drawn right-aligned at xr, centred in a header of height
 * hh. Returns its width. */
static int battery_icon(cart_fb_t *fb, int xr, int hh, int pct, int charging) {
    const int w = 15, h = 8, x0 = xr - w + 1, y0 = (hh - h) / 2;
    fb_hline(fb, x0, x0 + w - 3, y0); fb_hline(fb, x0, x0 + w - 3, y0 + h - 1);
    for (int y = y0; y < y0 + h; y++) { fb_px(fb, x0, y); fb_px(fb, x0 + w - 3, y); }
    for (int y = y0 + 2; y < y0 + h - 2; y++) { fb_px(fb, x0 + w - 2, y); fb_px(fb, x0 + w - 1, y); }
    int fw = (pct * 10 + 50) / 100; if (pct > 0 && fw < 1) fw = 1;     /* inside is 10 px wide */
    for (int y = y0 + 2; y < y0 + h - 2; y++) fb_hline(fb, x0 + 2, x0 + 1 + fw, y);
    if (charging) {                                     /* small bolt, XOR so it shows on fill and on blank */
        static const int8_t bolt[][2] = { {6,0},{5,1},{4,2},{5,2},{6,2},{6,3},{5,4},{4,5} };
        for (unsigned i = 0; i < sizeof bolt / sizeof bolt[0]; i++) {
            int x = x0 + 1 + bolt[i][0], y = y0 + 1 + bolt[i][1];
            if (x >= 0 && y >= 0 && x < fb->w && y < fb->h) fb->bits[y * fb->stride + (x >> 3)] ^= 0x80 >> (x & 7);
        }
    }
    return w;
}
static void header(ui_t *u, cart_fb_t *fb, const char *left, const char *right) {
    lay_t l = layout(u);
    char r[40];
    int base = base_of(u, 0, 0);
    int xr = UI_W - 2;
    if (u->battery_pct >= 0) {                          /* battery icon at the far right, % to its left */
        xr -= battery_icon(fb, xr, l.hdr_h, u->battery_pct, u->charging) + 3;
        char p[8]; snprintf(p, sizeof p, "%d%%", u->battery_pct);
        xr -= draw_right(u, fb, 0, 0, xr, base, p) + 6;
    }
    snprintf(r, sizeof r, "%s%s%s", u->signal == SIG_CPR ? "PACE  " : "", u->listening ? "MIC  " : "", right ? right : "");
    int rw = draw_right(u, fb, 0, 0, xr, base, r) + (UI_W - 2 - xr);
    draw_fit(u, fb, 0, 1, 2, base, UI_W - 10 - rw, left);
    fb_hline(fb, 0, UI_W - 1, l.hdr_h);
}
static void footer(ui_t *u, cart_fb_t *fb, const char *s) {
    lay_t l = layout(u);
    fb_hline(fb, 0, UI_W - 1, l.ftr_y);
    draw_fit(u, fb, 0, 0, 2, base_of(u, 0, l.ftr_y + 1), UI_W - 4, s);
}
static void draw_list(ui_t *u, cart_fb_t *fb, const char *title, const char *right, int n, int sel,
                      void (*label)(ui_t *, int, char *, size_t), const char *foot) {
    lay_t l = layout(u);
    unsigned size = FONT(u);
    int lh = cart_font_line_height(u->c, ST(u, size)), per = l.body_h / lh; if (per < 1) per = 1;
    int top = (sel / per) * per;
    char b[96];
    header(u, fb, title, right);
    for (int i = top; i < n && i < top + per; i++) {
        int y = l.body_y + (i - top) * lh;
        label(u, i, b, sizeof b);
        draw_fit(u, fb, size, 0, 6, base_of(u, size, y), UI_W - 12, b);
        if (i == sel) fb_xor_rect(fb, 2, y, UI_W - 4, lh);
    }
    if (foot) footer(u, fb, foot);
}
static void lbl_choice(ui_t *u, int i, char *b, size_t cap) {
    cart_choice_t ch = cart_node_choice(u->c, cart_node(u->c, W(u)->node), (unsigned)i);
    T(u, ch.label, b, cap);
}
static void lbl_tree(ui_t *u, int i, char *b, size_t cap) {
    uint16_t e[VIS_MAX]; lib_entries(u, e);
    if (e[i] >= LIB_FOLDER) {                                   /* folder: name and how many inside */
        char g[40]; tree_group(u, e[i] - LIB_FOLDER, g, sizeof g);
        uint8_t keep = u->lib_folder; u->lib_folder = (uint8_t)(e[i] - LIB_FOLDER);
        uint16_t in[VIS_MAX]; int n = lib_entries(u, in);
        u->lib_folder = keep;
        snprintf(b, cap, "%s (%d)", g, n);
        return;
    }
    char t[64]; T(u, cart_tree(u->c, e[i]).title, t, sizeof t);
    snprintf(b, cap, "%s%s", tree_is_ref(u->c, e[i]) ? REF_MARK ": " : "", t);
}
/* context picker: a dimension's values are "Any" then each labelled bit */
static int ctx_values(ui_t *u, uint8_t *out) {          /* out[0] = 0xFF ("Any"), then bits */
    uint16_t nm; unsigned sh, wd; int k = 0;
    out[k++] = 0xFF;
    if (cart_ctx_dim(u->c, u->ctx_dim, &nm, &sh, &wd)) return k;
    for (unsigned b = sh; b < sh + wd && b < 96; b++) if (cart_ctx_label(u->c, b) != CART_NONE) out[k++] = (uint8_t)b;
    return k;
}
static int ctx_chosen(ui_t *u, unsigned dim, char *b, size_t cap) {   /* "Washington", "Any" */
    uint16_t nm; unsigned sh, wd; size_t w = 0; int n = 0; char t[40];
    b[0] = 0;
    if (!cart_ctx_dim(u->c, dim, &nm, &sh, &wd))
        for (unsigned i = sh; i < sh + wd && i < 96; i++)
            if (u->s->ctx.w[i >> 5] >> (i & 31) & 1) {
                T(u, cart_ctx_label(u->c, i), t, sizeof t);
                if (t[0] >= 'a' && t[0] <= 'z') t[0] -= 32;
                w += (size_t)snprintf(b + w, w < cap ? cap - w : 0, "%s%s", n++ ? ", " : "", t);
                if (w >= cap) break;
            }
    if (!n) snprintf(b, cap, "Any");
    return n;
}
static void lbl_dim(ui_t *u, int i, char *b, size_t cap) {
    uint16_t nm; unsigned sh, wd; char name[24], val[64];
    cart_ctx_dim(u->c, (unsigned)i, &nm, &sh, &wd);
    T(u, nm, name, sizeof name); if (name[0] >= 'a' && name[0] <= 'z') name[0] -= 32;
    ctx_chosen(u, (unsigned)i, val, sizeof val);
    snprintf(b, cap, "%s: %s", name, val);
}
static void lbl_value(ui_t *u, int i, char *b, size_t cap) {
    uint8_t v[97]; ctx_values(u, v);
    if (v[i] == 0xFF) { snprintf(b, cap, "Any"); return; }
    T(u, cart_ctx_label(u->c, v[i]), b, cap);
    if (b[0] >= 'a' && b[0] <= 'z') b[0] -= 32;
    if (u->s->ctx.w[v[i] >> 5] >> (v[i] & 31) & 1) strncat(b, "  [on]", cap - strlen(b) - 1);
}
static void lbl_menu(ui_t *u, int i, char *b, size_t cap) { int it[LIST_MAX]; menu_items(u, it); menu_label(u, it[i], b, cap); }
static void lbl_pick(ui_t *u, int i, char *b, size_t cap) { const cart_node_t *n = cart_node(u->c, u->picks[i]); T(u, n ? n->label : CART_NONE, b, cap); }

/* Answer screen: up to 4 answers, each in the corner next to its button
 * (TL = WIN_L, TR = WIN_R, BL = UP, BR = DOWN). One press answers. */
static const ui_btn_t CORNER[4] = { B_WIN_L, B_WIN_R, B_UP, B_DOWN };
static int corner_of(ui_btn_t b) { for (int i = 0; i < 4; i++) if (CORNER[i] == b) return i; return -1; }
static void fb_corner_mark(cart_fb_t *fb, int corner, int y_top, int y_bot) {
    int right = corner & 1, bottom = corner >> 1;
    for (int r = 0; r < 7; r++) {                            /* filled right triangle in the screen corner */
        int y = bottom ? y_bot - r : y_top + r;
        for (int x = 0; x < 7 - r; x++) fb_px(fb, right ? UI_W - 1 - x : x, y);
    }
}
/* Voice boards: the corner mark is the tile's number (1-4, reading order), white on
 * black, so "say the number" and "press the button by it" point at the same corner. */
static int num_style(const ui_t *u) { unsigned nf = cart_font_sizes(u->c); return ST(u, nf > 1 ? 1 : 0); }
static int num_box_w(ui_t *u) {
    if (!u->voice_numbers) return 7;
    return cart_draw_str(u->c, num_style(u), 1, 0, 0, 0, "4") + 5;
}
static void fb_corner_num(ui_t *u, cart_fb_t *fb, int corner, int y_top, int y_bot) {
    int right = corner & 1, bottom = corner >> 1, st = num_style(u);
    int lh = cart_font_line_height(u->c, (unsigned)st), bw = num_box_w(u);
    char d[2] = { (char)('1' + corner), 0 };
    int x = right ? UI_W - bw : 0, y = bottom ? y_bot - lh + 1 : y_top;
    cart_draw_str(u->c, (unsigned)st, 1, fb, x + 3, y + lh - lh / 4, d);
    fb_xor_rect(fb, x, y, bw, lh);
}
static void draw_answers(ui_t *u, cart_fb_t *fb, int n, char lab[][64]) {
    lay_t l = layout(u);
    int top = l.body_y - 2, bot = l.ftr_y - 1, mid = (top + bot) / 2, cx = UI_W / 2;
    unsigned size = FONT(u);
    int rows = n > 2 ? 2 : 1, bw = num_box_w(u);
    if (rows == 2) fb_hline(fb, 0, UI_W - 1, mid);
    for (int y = top; y <= bot; y++) fb_px(fb, cx, y);           /* full height, also for 2 tiles */
    for (int i = 0; i < n && i < 4; i++) {
        int right = i & 1, bottom = i >> 1;
        int y0 = bottom ? mid + 2 : top + 1, y1 = bottom ? bot - 1 : (rows == 2 ? mid - 1 : bot - 1);
        int x0 = right ? cx + 4 : bw + 3, w = cx - bw - 7;
        if (!lab[i][0]) continue;                                /* blank tile: no mark either */
        if (u->voice_numbers) fb_corner_num(u, fb, i, top + 1, bot - 1);
        else fb_corner_mark(fb, i, top + 1, bot - 1);
        draw_wrap(u, fb, size, x0, y0 + 1, w, y1 - y0, lab[i]);
    }
}

static void render_read(ui_t *u, cart_fb_t *fb) {
    lay_t l = layout(u);
    ui_window_t *w = W(u);
    char left[64], right[16], lab[48], cite[96];
    pages_t P; node_pages(u, w->node, &P);
    if (!P.n) { header(u, fb, "Bad node", 0); return; }
    int ref = tree_is_ref(u->c, P.n->tree);
    if (ref && !P.n->n_choices && P.n->tree < UI_LAST_TREES) u->s->last[P.n->tree] = w->node;   /* resume here next time */
    if (P.choice_pages && w->page >= first_choice_page(&P))     /* keep the page in step with the highlight */
        w->page = (uint8_t)(first_choice_page(&P) + w->sel / P.per);
    T(u, P.n->label, lab, sizeof lab);
    snprintf(left, sizeof left, "%d  %s", u->s->cur + 1, lab);       /* window number, label */
    snprintf(right, sizeof right, "%d/%d", w->page + 1, P.total);
    header(u, fb, left, right);

    if (u->low_battery && !(P.n->flags & CART_NODE_EMERGENCY)) {          /* battery reserve: emergency pages only */
        draw_wrap(u, fb, 1, 6, l.body_y, UI_W - 12, l.body_h,
                  "Battery low. Crank to open this page. Emergency pages stay open.");
        footer(u, fb, T(u, cart_string(u->c, "DISCLAIMER"), cite, sizeof cite));
        return;
    }
    int idx, sub, seg = locate(&P, w->page, &idx, &sub);
    if (seg == SEG_ABOUT) {
        cart_page(u->c, P.about, ST(u, FONT(u)), sub, fb, 4, l.body_y, UI_W - 8, l.body_h, u->scratch, sizeof u->scratch);
        footer(u, fb, REF_MARK " reference shelf: not signed off");
    } else if (seg == SEG_FIG) {
        cart_pic_t p = {0};
        draw_pic(u, fb, P.n->figure, l.body_y, l.body_h, &p);
        char cap[64]; T(u, p.caption, cap, sizeof cap); T(u, p.citation, lab, sizeof lab);
        /* caption and citation are capped so both fit in cite[96]; the footer cuts to its width anyway */
        snprintf(cite, sizeof cite, "%.48s%s%.44s", cap, cap[0] && lab[0] ? " - " : "", lab);
        footer(u, fb, cite);
    } else if (seg == SEG_PAS) {
        cart_passage_t ps = cart_node_passage(u->c, P.n, (unsigned)idx);
        int y = l.body_y, h = l.body_h;
        if (idx >= P.n->n_passages && sub == 0) {                            /* look-alike passages are marked */
            cart_draw_str(u->c, ST(u, 0), 1, fb, 4, base_of(u, 0, y), "LOOK-ALIKE:");
        }
        cart_page(u->c, ps.text, ST(u, FONT(u)), sub, fb, 4, y, UI_W - 8, h, u->scratch, sizeof u->scratch);
        if (ref) { char c2[80]; T(u, ps.citation, c2, sizeof c2); snprintf(cite, sizeof cite, REF_MARK " - %s", c2); footer(u, fb, cite); }
        else footer(u, fb, T(u, ps.citation, cite, sizeof cite));
    } else if (seg == SEG_NOMATCH) {
        draw_wrap(u, fb, 2, 6, l.body_y, UI_W - 12, l.body_h, T(u, cart_string(u->c, "NO_MATCH"), cite, sizeof cite));
        footer(u, fb, T(u, cart_string(u->c, "DISCLAIMER"), cite, sizeof cite));
    } else if (P.grid) {
        char ab[4][64];
        for (int i = 0; i < P.nch; i++) lbl_choice(u, P.ch[i], ab[i], sizeof ab[i]);
        draw_answers(u, fb, P.nch, ab);
        footer(u, fb, u->voice_numbers ? "Press or say a number. Tap TALK: read again" : "Press the button by your answer. TALK: read again");
    } else {
        unsigned size = FONT(u); int lh = cart_font_line_height(u->c, ST(u, size));
        int top = sub * P.per;
        char b[64];
        for (int i = top; i < P.nch && i < top + P.per; i++) {
            int y = l.body_y + (i - top) * lh;
            lbl_choice(u, P.ch[i], b, sizeof b);
            if (u->voice_numbers && i < 4) {                   /* first four answers can be said by number */
                char t[80]; snprintf(t, sizeof t, "%d  %s", i + 1, b); memcpy(b, t, sizeof b); b[sizeof b - 1] = 0;
            }
            draw_fit(u, fb, size, 0, 6, base_of(u, size, y), UI_W - 12, b);
            if (i == w->sel) fb_xor_rect(fb, 2, y, UI_W - 4, lh);
        }
        if (ref) footer(u, fb, REF_MARK " reference shelf: not signed off");
        else footer(u, fb, T(u, cart_string(u->c, "DISCLAIMER"), cite, sizeof cite));
    }
}

static void render_wake(ui_t *u, cart_fb_t *fb) {
    lay_t l = layout(u);
    char b[96];
    unsigned big = cart_font_sizes(u->c) ? cart_font_sizes(u->c) - 1 : 0;
    uint16_t t = cart_string(u->c, "WAKE_911");
    if (t != CART_NONE) cart_page(u->c, t, ST(u, big), 0, fb, 8, 10, UI_W - 16, l.ftr_y - 14, u->scratch, sizeof u->scratch);
    fb_hline(fb, 0, UI_W - 1, l.ftr_y);
    T(u, cart_string(u->c, "DISCLAIMER"), b, sizeof b);
    int rw = 0;
    if (u->battery_pct >= 0) { char r[12]; snprintf(r, sizeof r, "%d%%%s", u->battery_pct, u->charging ? "+" : ""); rw = draw_right(u, fb, 0, 0, UI_W - 2, base_of(u, 0, l.ftr_y + 1), r); }
    draw_fit(u, fb, 0, 0, 2, base_of(u, 0, l.ftr_y + 1), UI_W - 10 - rw, b);
}

static ui_act_t after_(ui_t *u, ui_act_t a, uint16_t node0, uint8_t mode0);
static void render_home(ui_t *u, cart_fb_t *fb);
static void render_form(ui_t *u, cart_fb_t *fb);
static void render_search(ui_t *u, cart_fb_t *fb);
static void render_rec(ui_t *u, cart_fb_t *fb);
void ui_render(ui_t *u, cart_fb_t *fb) {
    char b[64];
    fb_clear(fb);
    if (!cart_font_sizes(u->c)) return;                 /* cartridge without fonts: nothing we can draw */
    clamp_page(u);
    switch (u->mode) {
    case M_WAKE: render_wake(u, fb); break;
    case M_READ: render_read(u, fb); break;
    case M_LIBRARY: {
        uint16_t e[VIS_MAX]; int n = lib_entries(u, e);
        char t[40] = "Library";
        if (u->lib_folder != 0xFF) tree_group(u, u->lib_folder, t, sizeof t);
        draw_list(u, fb, t, 0, n, u->list_sel, lbl_tree, 0);
        break;
    }
    case M_CTX_DIMS: draw_list(u, fb, "Where and when", 0, (int)cart_ctx_dims(u->c), u->list_sel, lbl_dim, "Pages that don't fit are hidden"); break;
    case M_CTX_VALUES: { uint8_t v[97]; draw_list(u, fb, "Pick one", 0, ctx_values(u, v), u->list_sel, lbl_value, 0); break; }
    case M_MENU: { int it[LIST_MAX]; draw_list(u, fb, "Menu", 0, menu_items(u, it), u->list_sel, lbl_menu, "Hold BACK: front light"); break; }
    case M_HOME: render_home(u, fb); break;
    case M_FORM: render_form(u, fb); break;
    case M_SEARCH: render_search(u, fb); break;
    case M_REC: render_rec(u, fb); break;
    case M_PICK:
        if (u->has_window_keys) {
            char ab[4][64];
            for (int i = 0; i < u->npicks; i++) lbl_pick(u, i, ab[i], sizeof ab[i]);
            header(u, fb, "Did you mean...", 0);
            draw_answers(u, fb, u->npicks, ab);
            footer(u, fb, u->voice_numbers ? "Press or say a number. BACK: cancel" : "Press the button by your answer. BACK: cancel");
        } else draw_list(u, fb, "Did you mean...", 0, u->npicks, u->list_sel, lbl_pick, 0);
        break;
    case M_MSG: { lay_t l = layout(u); header(u, fb, "", 0); draw_wrap(u, fb, 1, 6, l.body_y, UI_W - 12, l.body_h, u->msg ? u->msg : "");
                  footer(u, fb, T(u, cart_string(u->c, "DISCLAIMER"), b, sizeof b)); break; }
    }
}

void ui_render_sleep(ui_t *u, cart_fb_t *fb) {
    /* built-in picture, with one line under it (Charlie, 2026-11-07: no 911 blurb) */
    memcpy(fb->bits, ui_sleep_art, (size_t)UI_STRIDE * UI_H);
    if (!cart_font_sizes(u->c)) return;
    const char *b = "Press any button to wake";
    unsigned st = ST(u, 0);
    int w = cart_draw_str(u->c, st, 0, 0, 0, 0, b);
    int x = (UI_W - w) / 2; if (x < 2) x = 2;
    cart_draw_str(u->c, st, 0, fb, x, UI_H - 2, b);
}

/* --------------------------------------------------------------- events */
static void step(ui_t *u, int dir, int wrap) {
    ui_window_t *w = W(u);
    pages_t P; node_pages(u, w->node, &P);
    int fc = first_choice_page(&P);
    if (P.choice_pages && w->page >= fc) {                 /* in the choice list: move the highlight */
        int s = w->sel + dir;
        if (s < 0) { w->sel = 0; w->page = (uint8_t)(fc > 0 ? fc - 1 : 0); return; }
        if (s >= P.nch) { if (wrap) { w->sel = 0; w->page = 0; } return; }
        w->sel = (uint8_t)s; w->page = (uint8_t)(fc + s / P.per);
        return;
    }
    int p = w->page + dir;
    if ((p < 0 || p >= P.total) && !P.choice_pages && flow(u, dir < 0 ? -1 : 1)) return;   /* next/previous section */
    if (p < 0) p = 0;
    if (p >= P.total) p = wrap ? 0 : P.total - 1;
    w->page = (uint8_t)p;
    if (P.choice_pages && p == fc) w->sel = 0;
}
static void list_step(ui_t *u, int n, int dir) {
    int s = u->list_sel + dir;
    if (s < 0) s = n - 1;
    if (s >= n) s = 0;
    u->list_sel = (uint8_t)s;
}
/* CPR pages: cards flagged by the packer (CPR tree, cards that say CPR or chest compressions,
 * cards linking into the CPR tree), or for older cartridges any card of the tree titled "CPR". */
static int cpr_page(ui_t *u, uint16_t id) {
    const cart_node_t *n = cart_node(u->c, id);
    if (n && (n->flags & CART_NODE_CPR)) return 1;
    if (!n || n->tree >= u->c->n_trees) return 0;
    char t[16]; T(u, cart_tree(u->c, n->tree).title, t, sizeof t);
    return (t[0] | 0x20) == 'c' && (t[1] | 0x20) == 'p' && (t[2] | 0x20) == 'r' && (t[3] == 0 || t[3] == ' ');
}
static int in_cpr_tree(ui_t *u) { return cpr_page(u, W(u)->node); }
static void open_menu(ui_t *u) {
    u->menu_cpr = (u->mode == M_READ || u->mode == M_WAKE) && in_cpr_tree(u);
    u->back_mode = u->mode == M_WAKE ? M_READ : u->mode; u->mode = M_MENU; u->list_sel = 0;
}
static void open_library(ui_t *u) {                       /* opens on the folder holding the current topic */
    u->mode = M_LIBRARY; u->list_sel = 0; u->lib_folder = 0xFF;
    const cart_node_t *n = cart_node(u->c, W(u)->node);
    if (!n) return;
    char g[40], h[40];
    if (tree_group(u, n->tree, g, sizeof g)) {
        uint8_t v[VIS_MAX]; int k = vis_trees(u, v);
        for (int i = 0; i < k; i++) if (tree_group(u, v[i], h, sizeof h) && !strcmp(g, h)) { u->lib_folder = v[i]; break; }
    }
    uint16_t e[VIS_MAX]; int k = lib_entries(u, e);
    for (int i = 0; i < k; i++) if (e[i] == n->tree) u->list_sel = (uint8_t)i;
}
/* Open a topic or manual: a manual resumes where it was last read. */
static void open_tree(ui_t *u, unsigned t) {
    uint16_t root = cart_tree(u->c, (uint16_t)t).root;
    uint16_t last = t < UI_LAST_TREES ? u->s->last[t] : 0, leaf, path[WALK_DEPTH]; int plen;
    const cart_node_t *ln = last ? cart_node(u->c, last) : 0;
    u->mode = M_READ;
    if (ln && ln->tree == t && leaf_walk(u, root, last, 0, &leaf, path, &plen)) open_at(u, leaf, path, plen, 0);
    else { W(u)->nhist = 0; W(u)->node = CART_NONE; go_node(u, root); W(u)->nhist = 0; }   /* BACK from its first page goes back up */
}

/* ------------------------------------------------------------- Home tiles
 * Charlie, 2026-11-08: the first screen is two tiles, Injury and Survival; each
 * opens into more tiles (its Library folders, then their topics), and a topic's
 * questions are tiles too (the answer screens). One corner button per tile; a
 * level with more than 4 entries shows 3 and a "More" tile. Survival = the
 * Survival and Terrain folders; every other folder is Injury. */
static const char *HOME_CAT[2] = { "Injury", "Survival" };
static int home_cat_of(ui_t *u, unsigned t) {
    char g[40];
    if (!tree_group(u, t, g, sizeof g)) return 0;
    return !strcmp(g, "Survival") || !strcmp(g, "Terrain");
}
static int home_rank(ui_t *u, unsigned t) {               /* 0 signed off, 1 draft topic, 2 manual (shelf "reference") */
    if (!tree_is_ref(u->c, (uint16_t)t)) return 0;
    cart_tree_t tr = cart_tree(u->c, (uint16_t)t);
    char b[16] = "";
    if (tr.shelf != CART_NONE) cart_text(u->c, tr.shelf, 0, b, sizeof b);
    return strcmp(b, "reference") ? 1 : 2;
}
static int home_entries(ui_t *u, uint16_t *out) {          /* lvl 0: 0/1; lvl 1: folders (LIB_FOLDER+t) and loose trees; lvl 2: trees */
    int n = 0;
    if (u->home_lvl == 0) { out[0] = 0; out[1] = 1; return 2; }
    uint16_t e[VIS_MAX]; uint8_t keep = u->lib_folder;
    u->lib_folder = u->home_lvl == 2 ? u->home_grp : 0xFF;
    int k = lib_entries(u, e);
    u->lib_folder = keep;
    for (int pass = 0; pass < 3; pass++)                     /* signed-off topics, then draft topics, then manuals */
        for (int i = 0; i < k; i++) {
            unsigned t = e[i] >= LIB_FOLDER ? e[i] - LIB_FOLDER : e[i];
            if (u->home_lvl == 1 && home_cat_of(u, t) != u->home_cat) continue;
            if (e[i] < LIB_FOLDER && home_rank(u, t) != pass) continue;
            if (e[i] >= LIB_FOLDER && pass) continue;
            out[n++] = e[i];
        }
    return n;
}
static int home_tiles(ui_t *u, uint16_t *e, int n, int *idx) {   /* entries on this page; idx[i] = -1 is "More" */
    if (n <= 4) { for (int i = 0; i < n; i++) idx[i] = i; return n; }
    int pages = (n + 2) / 3; if (u->home_page >= pages) u->home_page = 0;
    int m = 0;
    for (int i = u->home_page * 3; i < n && m < 3; i++) idx[m++] = i;
    while (m < 3) idx[m++] = -2;                             /* blank, so "More" stays bottom right */
    idx[m++] = -1;
    (void)e; return m;
}
static void home_label(ui_t *u, uint16_t v, char *b, size_t cap) {
    if (u->home_lvl == 0) { snprintf(b, cap, "%s", HOME_CAT[v & 1]); return; }
    if (v >= LIB_FOLDER) { tree_group(u, v - LIB_FOLDER, b, cap); return; }
    char t[64]; T(u, cart_tree(u->c, v).title, t, sizeof t);
    snprintf(b, cap, "%s%s", tree_is_ref(u->c, v) ? REF_MARK ": " : "", t);
}
static void open_home(ui_t *u) { u->mode = M_HOME; u->list_sel = 0; }
static void home_up(ui_t *u) {
    if (u->home_lvl == 2) {
        u->home_lvl = 1; u->home_page = 0;
        uint16_t e[VIS_MAX];
        if (home_entries(u, e) <= 1) u->home_lvl = 0;          /* the folder level was skipped on the way in */
    } else u->home_lvl = 0;
    u->home_page = 0; u->list_sel = 0;
}
static void home_pick(ui_t *u, uint16_t v) {
    u->home_page = 0; u->list_sel = 0;
    if (u->home_lvl == 0) {
        u->home_cat = (uint8_t)v; u->home_lvl = 1;
        uint16_t e[VIS_MAX]; int n = home_entries(u, e);
        if (n == 1 && e[0] >= LIB_FOLDER) { u->home_grp = (uint8_t)(e[0] - LIB_FOLDER); u->home_lvl = 2; }   /* one folder: open it */
    } else if (v >= LIB_FOLDER) { u->home_grp = (uint8_t)(v - LIB_FOLDER); u->home_lvl = 2; }
    else open_tree(u, v);
}
static void render_home(ui_t *u, cart_fb_t *fb) {
    uint16_t e[VIS_MAX]; int n = home_entries(u, e);
    char title[48];
    if (u->home_lvl == 0) snprintf(title, sizeof title, "Home");
    else if (u->home_lvl == 1) snprintf(title, sizeof title, "%s", HOME_CAT[u->home_cat & 1]);
    else tree_group(u, u->home_grp, title, sizeof title);
    if (!u->has_window_keys) {                               /* no corner buttons: a plain list */
        header(u, fb, title, 0);
        lay_t l = layout(u); unsigned size = FONT(u);
        int lh = cart_font_line_height(u->c, ST(u, size)), per = l.body_h / lh; if (per < 1) per = 1;
        int top = (u->list_sel / per) * per; char b[96];
        for (int i = top; i < n && i < top + per; i++) {
            int y = l.body_y + (i - top) * lh;
            home_label(u, e[i], b, sizeof b);
            draw_fit(u, fb, size, 0, 6, base_of(u, size, y), UI_W - 12, b);
            if (i == u->list_sel) fb_xor_rect(fb, 2, y, UI_W - 4, lh);
        }
        footer(u, fb, u->home_lvl ? "TALK: open. BACK: up" : "TALK: open. BACK: back to reading");
        return;
    }
    int idx[4], m = home_tiles(u, e, n, idx);
    char ab[4][64];
    for (int i = 0; i < m; i++) {
        if (idx[i] == -2) ab[i][0] = 0;
        else if (idx[i] < 0) snprintf(ab[i], sizeof ab[i], "More...");
        else home_label(u, e[idx[i]], ab[i], sizeof ab[i]);
    }
    char right[16] = "";
    if (n > 4) snprintf(right, sizeof right, "%d/%d", u->home_page + 1, (n + 2) / 3);
    header(u, fb, title, right);
    if (!n) { lay_t l = layout(u); draw_wrap(u, fb, 1, 6, l.body_y, UI_W - 12, l.body_h, "Nothing here yet."); }
    else if (u->home_lvl == 0) {                              /* the two big tiles: largest text */
        uint8_t keep = u->s->font; unsigned nf = cart_font_sizes(u->c);
        if (nf) u->s->font = (uint8_t)(nf - 1);
        draw_answers(u, fb, m, ab);
        u->s->font = keep;
    } else draw_answers(u, fb, m, ab);
    if (u->voice_numbers) footer(u, fb, u->home_lvl ? "Press or say a number. BACK: up" : "Say a number or the problem. TALK: reading");
    else footer(u, fb, u->home_lvl ? "Press the button by a tile. BACK: up" : "Press the button by a tile. TALK: back to reading");
}

static void talk_short(ui_t *u) {
    ui_window_t *w = W(u);
    pages_t P; node_pages(u, w->node, &P);
    if (!P.n) return;
    if (P.grid && w->page >= first_choice_page(&P)) { w->page = 0; w->sel = 0; }   /* answer screen: read again */
    else if (P.choice_pages && w->page >= first_choice_page(&P)) {
        cart_choice_t ch = cart_node_choice(u->c, P.n, P.ch[w->sel]);
        go_node(u, ch.to);
    } else if (P.choice_pages) { w->page = (uint8_t)first_choice_page(&P); w->sel = 0; }
}
static void back(ui_t *u) {
    ui_window_t *w = W(u);
    if (w->nhist) { w->node = w->hist[--w->nhist]; w->page = 0; w->sel = 0; }
    else open_home(u);                                     /* top of a topic: back to its Home tiles */
}

static ui_act_t menu_select(ui_t *u, ui_act_t a) {
    int it[LIST_MAX]; int n = menu_items(u, it);
    if (u->list_sel >= n) return a;
    int item = it[u->list_sel], sig = -1;
    switch (item) {
    case MI_CPR:   sig = u->signal == SIG_CPR ? SIG_OFF : SIG_CPR; break;
    case MI_FLASH: sig = u->signal == SIG_FLASHLIGHT ? SIG_OFF : SIG_FLASHLIGHT; break;
    case MI_SOS:   sig = u->signal == SIG_SOS_WHITE ? SIG_OFF : SIG_SOS_WHITE; break;
    case MI_IR:    sig = u->signal == SIG_IR ? SIG_OFF : SIG_IR; break;
    case MI_SIG_OFF: sig = SIG_OFF; if (u->s->mesh_on) { u->s->mesh_on = 0; a.mesh = 1; } break;
    case MI_MESH:  u->s->mesh_on = !u->s->mesh_on; a.mesh = 1; break;
    case MI_FONT:  { int k = cur_passage(u); unsigned nf = cart_font_sizes(u->c); u->s->font = (uint8_t)((u->s->font + 1) % (nf ? nf : 1)); to_passage(u, k); return a; }
    case MI_FAMILY: { int k = cur_passage(u); u->s->family = (uint8_t)((u->s->family + 1) % cart_font_families(u->c)); to_passage(u, k); return a; }
    case MI_CLEAN: {                               /* 5 -> 10 -> 15 -> 30 -> 5 */
        int v = u->s->clean ? u->s->clean : CONFIG_LIB_FULL_REFRESH_EVERY;
        u->s->clean = (uint8_t)(v < 10 ? 10 : v < 15 ? 15 : v < 30 ? 30 : 5);
        a.ctx_changed = 1;                         /* saved to flash with the context */
        return a;
    }
    case MI_CONTEXT: u->mode = M_CTX_DIMS; u->list_sel = 0; return a;
    case MI_SEARCH:  u->mode = M_SEARCH; u->squery[0] = 0; u->nhits = 0; u->hsel = 0; return a;
    case MI_FORM:    u->mode = M_FORM; return a;
    case MI_HOME:    open_home(u); return a;
    case MI_LIBRARY: open_library(u); return a;
    case MI_WINDOW: u->s->cur = (uint8_t)((u->s->cur + 1) % UI_WINDOWS); u->mode = M_READ; return a;
    case MI_SLEEP: a.sleep_now = 1; return a;
    }
    if (sig >= 0) { a.signal = (int8_t)sig; u->signal = (uint8_t)sig; }
    if (item == MI_CPR) u->mode = u->back_mode;      /* straight back to the CPR page, pace running */
    return a;
}

/* ------------------------------------------------- board voice: the form and keyword search
 * Buttons first: every form screen works without speaking.
 *   Form:   TALK tap = pick the highlighted choice   hold TALK = say the answer
 *           DOWN / UP = next / previous choice (DOWN runs on into the next question)
 *           WIN_R / WIN_L = next / previous question   hold DOWN = the likely cards (skip)
 *           BACK = back to reading (the questions stay: Menu > Back to the questions)
 *   Search: hold TALK and say one word; 4 x 2 tiles, life cards white on black
 *           DOWN / UP = next / previous tile, WIN_R / WIN_L = page, TALK tap = open, BACK = leave */
static const char *vs_heard(ui_t *u, char *b, size_t cap) {
    if (u->vs_status[0]) return u->vs_status;
    if (u->vs->heard[0]) { snprintf(b, cap, "Heard: %s", u->vs->heard); return b; }
    return "Voice";
}
static void lbl_vs_card(ui_t *u, int i, char *b, size_t cap) { snprintf(b, cap, "%d  %s", i + 1, u->vs->cards[i].title); }
static void render_form(ui_t *u, cart_fb_t *fb) {
    vs_screen_t *v = u->vs; lay_t l = layout(u); char h[160];
    if (!v) { header(u, fb, "Voice", 0); return; }
    if (v->kind == VS_FORM && v->nf) {
        /* Stage 1 (EXPERT_BANKS_SPEC.md): what was heard, the chips (blanks already filled), the open question */
        vs_field_t *f = &v->f[u->vs_f < v->nf ? u->vs_f : 0];
        char r[16]; snprintf(r, sizeof r, "%d/%d", u->vs_f + 1, v->nf);
        header(u, fb, vs_heard(u, h, sizeof h), r);
        int y = l.body_y - 1, lh0 = cart_font_line_height(u->c, ST(u, 0));
        if (v->nchips) {                                   /* the chips row: one rounded box per filled blank */
            int x = 2;
            for (int i = 0; i < v->nchips; i++) {
                char ct[160];                              /* "yes" / "no" alone says nothing: "swelling: yes" */
                if (strlen(v->chip[i].label) <= 3) {
                    snprintf(ct, sizeof ct, "%.40s: %.8s", v->chip[i].key, v->chip[i].label);
                    for (char *q = ct; *q; q++) if (*q == '_') *q = ' ';
                } else snprintf(ct, sizeof ct, "%.48s", v->chip[i].label);
                int tw = cart_draw_str(u->c, ST(u, 0), 0, 0, 0, 0, ct) + 8;
                if (x + tw > UI_W - 2) {                   /* no room: "+n" */
                    char more[8]; snprintf(more, sizeof more, "+%d", v->nchips - i);
                    draw_fit(u, fb, 0, 0, x + 1, base_of(u, 0, y + 1), UI_W - x - 2, more);
                    break;
                }
                for (int xx = x + 2; xx < x + tw - 2; xx++) { fb_px(fb, xx, y); fb_px(fb, xx, y + lh0 + 2); }
                for (int yy = y + 2; yy < y + lh0 + 1; yy++) { fb_px(fb, x, yy); fb_px(fb, x + tw - 1, yy); }
                fb_px(fb, x + 1, y + 1); fb_px(fb, x + tw - 2, y + 1); fb_px(fb, x + 1, y + lh0 + 1); fb_px(fb, x + tw - 2, y + lh0 + 1);
                cart_draw_str(u->c, ST(u, 0), 0, fb, x + 4, base_of(u, 0, y + 1), ct);
                if (u->vs_onchip && i == u->vs_chip) fb_xor_rect(fb, x + 1, y + 1, tw - 2, lh0 + 1);
                x += tw + 3;
            }
            y += lh0 + 5;
            fb_hline(fb, 0, UI_W - 1, y - 2);
        }
        int lq = cart_font_line_height(u->c, ST(u, 1));
        draw_fit(u, fb, 1, 1, 3, base_of(u, 1, y), UI_W - 6, f->key[0] == '@' ? "Which is it?" : f->q);
        y += lq + 1;
        bool tiles = u->has_window_keys && f->nch <= 4;    /* Plus: one corner button per answer */
        if (tiles) {
            int tw = UI_W / 2, th = (l.ftr_y - y - 1) / 2;
            for (int i = 0; i < f->nch; i++) {
                int x0 = (i % 2) * tw, y0 = y + (i / 2) * th;
                for (int xx = x0 + 1; xx < x0 + tw - 1; xx++) { fb_px(fb, xx, y0); fb_px(fb, xx, y0 + th - 1); }
                for (int yy = y0; yy < y0 + th; yy++) { fb_px(fb, x0 + 1, yy); fb_px(fb, x0 + tw - 2, yy); }
                fb_corner_mark(fb, i, y0 + 1, y0 + th - 2);
                draw_wrap(u, fb, 0, x0 + 8, y0 + 2, tw - 14, th - 3, f->ch[i].label);
            }
        } else {
            int per = (l.ftr_y - y - 1) / lh0; if (per < 1) per = 1;
            int top = (u->vs_c / per) * per;
            for (int i = top; i < f->nch && i < top + per; i++) {
                int yy = y + (i - top) * lh0; char t[64];
                snprintf(t, sizeof t, "%d  %.58s", i + 1, f->ch[i].label);
                draw_fit(u, fb, 0, 0, 6, base_of(u, 0, yy), UI_W - 12, t);
                if (i == u->vs_c && !u->vs_onchip) fb_xor_rect(fb, 2, yy, UI_W - 4, lh0);
            }
        }
        footer(u, fb, u->vs_status[0] ? u->vs_status
                    : u->vs_onchip ? "TALK clear this one  DOWN next  BACK done"
                    : tiles ? (v->nchips ? "Corner = answer  hold UP chips  TALK say" : "Corner = answer  hold TALK say  BACK read")
                    : v->nchips ? "TALK pick  DOWN next (then chips)  BACK read" : "TALK pick  hold TALK say  DOWN next  BACK read");
    } else if (v->kind == VS_SKIP && v->ncards) {
        draw_list(u, fb, "Likely cards", 0, v->ncards, u->vs_card, lbl_vs_card,
                  u->vs_status[0] ? u->vs_status : "TALK open  DOWN next  BACK read");
    } else {
        header(u, fb, vs_heard(u, h, sizeof h), 0);
        const char *m = v->kind == VS_CARD ? v->card.title
                      : v->msg[0] ? v->msg : v->kind == VS_AGAIN ? "Didn't catch that. Hold TALK and say it again."
                      : "Hold TALK and say what happened.";
        draw_wrap(u, fb, 1, 6, l.body_y, UI_W - 12, l.body_h, m);
        footer(u, fb, u->has_search && v->kind != VS_CARD ? "Hold TALK: say it again  Menu: Search by word" : "Hold TALK: speak   BACK: reading");
    }
}
static void render_search(ui_t *u, cart_fb_t *fb) {
    lay_t l = layout(u); char h[120];
    int np = (u->nhits + 7) / 8, pg = u->hsel / 8;
    if (!u->squery[0] || u->nhits <= 0) {
        header(u, fb, "Search by word", 0);
        const char *m = u->vs_status[0] ? u->vs_status : !u->squery[0] ? "Hold TALK and say one word, like burn or ankle."
                      : u->nhits < 0 ? "Didn't catch that. Hold TALK and say one word." : "No cards for that word. Hold TALK and say another.";
        draw_wrap(u, fb, 1, 6, l.body_y, UI_W - 12, l.body_h, m);
        footer(u, fb, "Hold TALK: say a word   BACK: leave");
        return;
    }
    snprintf(h, sizeof h, "'%s'", u->squery);
    char r[24]; snprintf(r, sizeof r, "%d/%d", pg + 1, np);
    header(u, fb, h, r);
    int cw = UI_W / 4, ch = (l.ftr_y - l.body_y + 1) / 2;
    for (int i = 0; i < 8; i++) {
        int k = pg * 8 + i;
        if (k >= u->nhits) break;
        int x0 = (i % 4) * cw, y0 = l.body_y - 2 + (i / 4) * ch;
        draw_wrap(u, fb, 0, x0 + 3, y0 + 2, cw - 6, ch - 4, u->hits[k].title);
        if (u->hits[k].life) fb_xor_rect(fb, x0 + 1, y0 + 1, cw - 2, ch - 2);
        for (int x = x0; x < x0 + cw; x++) { fb_px(fb, x, y0); fb_px(fb, x, y0 + ch - 1); }
        for (int y = y0; y < y0 + ch; y++) { fb_px(fb, x0, y); fb_px(fb, x0 + cw - 1, y); }
        if (k == u->hsel) {                               /* highlight: an inner frame, XOR so it shows on black */
            fb_xor_rect(fb, x0 + 2, y0 + 2, cw - 4, 1); fb_xor_rect(fb, x0 + 2, y0 + ch - 3, cw - 4, 1);
            fb_xor_rect(fb, x0 + 2, y0 + 3, 1, ch - 6); fb_xor_rect(fb, x0 + cw - 3, y0 + 3, 1, ch - 6);
        }
    }
    footer(u, fb, u->vs_status[0] ? u->vs_status : "TALK: open  DOWN/UP: move  BACK: leave");
}
static void vs_move(ui_t *u, int d) {
    vs_screen_t *v = u->vs;
    if (v->kind == VS_FORM && v->nf) {
        int c = u->vs_c + d, f = u->vs_f;
        if (c >= v->f[f].nch) { f = (f + 1) % v->nf; c = 0; }
        if (c < 0) { f = (f + v->nf - 1) % v->nf; c = v->f[f].nch - 1; }
        u->vs_f = (uint8_t)f; u->vs_c = (uint8_t)c;
    } else if (v->kind == VS_SKIP && v->ncards) u->vs_card = (uint8_t)((u->vs_card + d + v->ncards) % v->ncards);
}
static ui_act_t form_event(ui_t *u, ui_btn_t b, ui_evkind_t k, ui_act_t a) {
    vs_screen_t *v = u->vs;
    if (!v) { u->mode = M_READ; return a; }
    u->vs_status[0] = 0;
    if (b == B_UP && k == E_LONG && v->kind == VS_FORM && v->nchips) { u->vs_onchip = 1; u->vs_chip = 0; return a; }
    if (b == B_DOWN && k == E_LONG) { a.vf = VF_SKIP; snprintf(u->vs_status, sizeof u->vs_status, "Looking for cards..."); return a; }
    if (k != E_SHORT) { a.redraw = RD_NONE; return a; }
    bool form = v->kind == VS_FORM && v->nf;
    bool tiles = form && u->has_window_keys && v->f[u->vs_f].nch <= 4 && !u->vs_onchip;
    if (form && u->vs_onchip) {                          /* on the chips row */
        if (b == B_TALK) { a.vf = VF_CLEAR; snprintf(u->vs_status, sizeof u->vs_status, "Clearing: %s", v->chip[u->vs_chip].label); }
        else if (b == B_DOWN || b == B_WIN_R) { if (++u->vs_chip >= v->nchips) { u->vs_onchip = 0; u->vs_chip = 0; } }
        else if (b == B_UP || b == B_WIN_L) { if (u->vs_chip) u->vs_chip--; else u->vs_onchip = 0; }
        else if (b == B_BACK) u->vs_onchip = 0;
        else a.redraw = RD_NONE;
        return a;
    }
    if (tiles && corner_of(b) >= 0) {                    /* Plus: a corner button answers */
        int c = corner_of(b);
        if (c < v->f[u->vs_f].nch) { u->vs_c = (uint8_t)c; a.vf = VF_PICK; snprintf(u->vs_status, sizeof u->vs_status, "Picked: %s", v->f[u->vs_f].ch[c].label); }
        else a.redraw = RD_NONE;
        return a;
    }
    if (b == B_TALK) {
        if (v->kind == VS_FORM && v->nf) { a.vf = VF_PICK; snprintf(u->vs_status, sizeof u->vs_status, "Picked: %s", v->f[u->vs_f].ch[u->vs_c].label); }
        else if (v->kind == VS_SKIP && v->ncards) { a.vf = VF_OPEN; snprintf(u->vs_status, sizeof u->vs_status, "Opening..."); }
        else a.redraw = RD_NONE;
    } else if (b == B_DOWN) {
        bool last = form && u->vs_f == v->nf - 1 && u->vs_c == v->f[u->vs_f].nch - 1;
        if (last && v->nchips) { u->vs_onchip = 1; u->vs_chip = 0; }   /* past the last choice: onto the chips */
        else vs_move(u, +1);
    }
    else if (b == B_UP) { if (form && v->nchips && u->has_window_keys) { u->vs_onchip = 1; u->vs_chip = 0; } else vs_move(u, -1); }
    else if ((b == B_WIN_R || b == B_WIN_L) && v->kind == VS_FORM && v->nf) {
        u->vs_f = (uint8_t)((u->vs_f + (b == B_WIN_R ? 1 : v->nf - 1)) % v->nf); u->vs_c = 0;
    } else if (b == B_BACK) u->mode = M_READ;
    else a.redraw = RD_NONE;
    return a;
}
static ui_act_t search_event(ui_t *u, ui_btn_t b, ui_evkind_t k, ui_act_t a) {
    if (k != E_SHORT) { a.redraw = RD_NONE; return a; }
    u->vs_status[0] = 0;
    int n = u->nhits > 0 ? u->nhits : 0, np = (n + 7) / 8;
    if (b == B_BACK) { u->mode = M_READ; return a; }
    if (!n) { a.redraw = RD_NONE; return a; }
    if (b == B_DOWN) u->hsel = (int16_t)((u->hsel + 1) % n);
    else if (b == B_UP) u->hsel = (int16_t)((u->hsel + n - 1) % n);
    else if (b == B_WIN_R) { u->hsel = (int16_t)(((u->hsel / 8 + 1) % np) * 8); }
    else if (b == B_WIN_L) { u->hsel = (int16_t)(((u->hsel / 8 + np - 1) % np) * 8); }
    else if (b == B_TALK) {
        uint16_t nd = u->hits[u->hsel].cart_node;
        if (nd == CART_NONE || !cart_node(u->c, nd)) { snprintf(u->vs_status, sizeof u->vs_status, "That card isn't in this library."); return a; }
        go_node(u, nd); u->ret_mode = M_SEARCH; u->ret_node = nd;
    } else a.redraw = RD_NONE;
    return a;
}
ui_act_t ui_vscreen(ui_t *u) {
    ui_act_t a = { RD_PARTIAL, 0, -1, VO_NONE, 0, 0, 0, 0, 0 };
    uint16_t node0 = W(u)->node; uint8_t mode0 = (uint8_t)u->mode;
    u->listening = 0; u->vs_f = u->vs_c = u->vs_card = 0; u->vs_onchip = u->vs_chip = 0; u->vs_status[0] = 0;
    if (u->vs->kind == VS_CARD && u->vs->card.cart_node != CART_NONE && cart_node(u->c, u->vs->card.cart_node)) {
        go_node(u, u->vs->card.cart_node); u->ret_mode = M_FORM; u->ret_node = u->vs->card.cart_node;
    } else u->mode = M_FORM;
    return after_(u, a, node0, mode0);
}
ui_act_t ui_vsearch(ui_t *u) {
    ui_act_t a = { RD_PARTIAL, 0, -1, VO_NONE, 0, 0, 0, 0, 0 };
    u->listening = 0; u->hsel = 0; u->vs_status[0] = 0; u->mode = M_SEARCH;
    return a;
}

/* ------------------------------------------------- training mode (PC recording)
 * The PC script (firmware/tether/rec_tether.py) picks the prompt; it shows here and on the PC.
 * Hold TALK and say it; the clip goes to the PC. DOWN = skip, BACK = record the last one again,
 * UP = previous prompt. Closing the PC script ends the mode. */
static void render_rec(ui_t *u, cart_fb_t *fb) {
    lay_t l = layout(u); char h[48];
    snprintf(h, sizeof h, "Training: %s", u->rec_mode[0] ? u->rec_mode : "...");
    char r[16]; snprintf(r, sizeof r, "%d", u->rec_n);
    header(u, fb, h, r);
    unsigned big = cart_font_sizes(u->c) > 2 ? 2 : 1;
    if (u->rec_answer[0]) {
        draw_wrap(u, fb, 0, 6, l.body_y, UI_W - 12, l.body_h / 2, u->rec_prompt);
        draw_wrap(u, fb, big, 6, l.body_y + l.body_h / 2, UI_W - 12, l.body_h / 2, u->rec_answer);
    } else draw_wrap(u, fb, big, 6, l.body_y, UI_W - 12, l.body_h, u->rec_prompt[0] ? u->rec_prompt : "Waiting for the PC...");
    footer(u, fb, u->listening ? "Listening... let go when done" : u->rec_status[0] ? u->rec_status : "Hold TALK: say it  DOWN: skip  BACK: redo");
}
ui_act_t ui_rec(ui_t *u, int on) {
    ui_act_t a = { RD_PARTIAL, 0, -1, VO_NONE, 0, 0, 0, 0, 0 };
    if (on && u->mode != M_REC) { u->back_mode = u->mode == M_REC ? M_READ : u->mode; u->mode = M_REC; }
    else if (!on && u->mode == M_REC) u->mode = u->back_mode == M_REC ? M_READ : u->back_mode;
    return a;
}

static ui_act_t event_(ui_t *u, ui_btn_t b, ui_evkind_t k, int held_ms) {
    ui_act_t a = { RD_PARTIAL, 0, -1, VO_NONE, 0, 0, 0, 0, 0 };

    if (b == B_BACK && k == E_LONG) { a.light_step = 1; a.redraw = RD_NONE; return a; }   /* front light, any screen */

    /* push-to-talk: TALK down starts listening, release recognises. A quick tap is a normal TALK press. */
    if (b == B_TALK && u->has_voice && k == E_PRESS &&
        (u->mode == M_WAKE || u->mode == M_READ || u->mode == M_HOME || u->mode == M_PICK || u->mode == M_FORM || u->mode == M_SEARCH || u->mode == M_REC)) u->talk_armed = 1;
    if (b == B_TALK && u->talk_armed) {               /* only presses that started on a reading screen */
        if (k == E_PRESS) { a.voice = VO_START; a.redraw = RD_NONE; return a; }
        if (k == E_LONG) { u->listening = 1; return a; }                  /* show MIC */
        if (k == E_SHORT) { a.redraw = RD_NONE; return a; }
        if (k == E_RELEASE) {
            u->talk_armed = 0;
            if (held_ms >= 400) { u->listening = 0; a.voice = VO_STOP; a.redraw = RD_NONE; return a; }
            a.voice = VO_CANCEL; u->listening = 0;
            if (u->mode == M_WAKE) { u->mode = M_READ; return a; }
            k = E_SHORT;                               /* a quick tap: this screen's normal TALK press */
        }
    }
    if (k != E_SHORT && k != E_LONG) { a.redraw = RD_NONE; return a; }

    switch (u->mode) {
    case M_WAKE:
        if (b == B_DOWN && k == E_LONG) open_menu(u);
        else u->mode = M_READ;
        break;
    case M_READ:
        if (k == E_LONG) {
            if (b == B_DOWN) open_menu(u);
            else if (b == B_UP) open_library(u);
            else if (b == B_WIN_L || b == B_WIN_R) {               /* text size */
                unsigned nf = cart_font_sizes(u->c); int k = cur_passage(u);
                if (b == B_WIN_L && u->s->font > 0) u->s->font--;
                if (b == B_WIN_R && u->s->font + 1u < nf) u->s->font++;
                to_passage(u, k);
            } else if (b == B_TALK) talk_short(u);
            else a.redraw = RD_NONE;
            break;
        }
        {                                                  /* answer screen: a corner button answers */
            ui_window_t *w = W(u); pages_t P; node_pages(u, w->node, &P);
            int c = corner_of(b);
            if (P.grid && c >= 0 && w->page >= first_choice_page(&P)) {
                if (c < P.nch) { go_node(u, cart_node_choice(u->c, P.n, P.ch[c]).to); break; }
                if (b == B_UP) { step(u, -1, 0); break; }       /* spare bottom-left: back to the text */
                a.redraw = RD_NONE; break;
            }
        }
        if (b == B_DOWN) step(u, +1, !u->has_window_keys);
        else if (b == B_UP) step(u, -1, 0);
        else if (b == B_TALK) talk_short(u);
        else if (b == B_BACK && u->ret_mode && W(u)->node == u->ret_node) { u->mode = (ui_mode_t)u->ret_mode; u->ret_mode = 0; }
        else if (b == B_BACK) back(u);
        else if (b == B_WIN_L) u->s->cur = (uint8_t)((u->s->cur + UI_WINDOWS - 1) % UI_WINDOWS);
        else if (b == B_WIN_R) u->s->cur = (uint8_t)((u->s->cur + 1) % UI_WINDOWS);
        break;
    case M_LIBRARY: case M_MENU: case M_PICK: {
        int it[LIST_MAX];
        uint8_t v[VIS_MAX];
        uint16_t e[VIS_MAX];
        int n = u->mode == M_LIBRARY ? lib_entries(u, e) : u->mode == M_MENU ? menu_items(u, it) : u->npicks;
        (void)v;
        if (b == B_DOWN && k == E_LONG && u->mode != M_MENU) { open_menu(u); break; }
        if (u->mode == M_PICK && u->has_window_keys && k == E_SHORT && corner_of(b) >= 0) {
            int c = corner_of(b);
            if (c < u->npicks) go_node(u, u->picks[c]); else a.redraw = RD_NONE;
            break;
        }
        if (b == B_DOWN) list_step(u, n, +1);
        else if (b == B_UP) list_step(u, n, -1);
        else if (b == B_BACK && u->mode == M_LIBRARY && u->lib_folder != 0xFF) {   /* up out of a folder */
            uint8_t f = u->lib_folder; u->lib_folder = 0xFF; u->list_sel = 0;
            int m = lib_entries(u, e);
            for (int i = 0; i < m; i++) if (e[i] == LIB_FOLDER + f) u->list_sel = (uint8_t)i;
        }
        else if (b == B_BACK) u->mode = u->mode == M_MENU ? u->back_mode : M_READ;
        else if (b == B_TALK && n) {
            if (u->mode == M_LIBRARY && e[u->list_sel] >= LIB_FOLDER) { u->lib_folder = (uint8_t)(e[u->list_sel] - LIB_FOLDER); u->list_sel = 0; }
            else if (u->mode == M_LIBRARY) open_tree(u, e[u->list_sel]);
            else if (u->mode == M_PICK) go_node(u, u->picks[u->list_sel]);
            else a = menu_select(u, a);
        } else a.redraw = RD_NONE;
        break;
    }
    case M_HOME: {
        uint16_t e[VIS_MAX]; int n = home_entries(u, e);
        if (k == E_LONG) { if (b == B_DOWN) open_menu(u); else a.redraw = RD_NONE; break; }
        if (!u->has_window_keys) {
            if (b == B_DOWN && n) list_step(u, n, +1);
            else if (b == B_UP && n) list_step(u, n, -1);
            else if (b == B_TALK && n) home_pick(u, e[u->list_sel < n ? u->list_sel : 0]);
            else if (b == B_BACK) { if (u->home_lvl) home_up(u); else u->mode = M_READ; }
            else a.redraw = RD_NONE;
            break;
        }
        int c = corner_of(b);
        if (c >= 0) {
            int idx[4], m = home_tiles(u, e, n, idx);
            if (c >= m || idx[c] == -2) { a.redraw = RD_NONE; break; }
            if (idx[c] < 0) u->home_page++;                  /* "More" */
            else home_pick(u, e[idx[c]]);
        } else if (b == B_TALK) u->mode = M_READ;            /* back to the page being read */
        else if (b == B_BACK) { if (u->home_lvl) home_up(u); else a.redraw = RD_NONE; }
        else a.redraw = RD_NONE;
        break;
    }
    case M_CTX_DIMS: case M_CTX_VALUES: {
        uint8_t v[97];
        int n = u->mode == M_CTX_DIMS ? (int)cart_ctx_dims(u->c) : ctx_values(u, v);
        if (b == B_DOWN) list_step(u, n, +1);
        else if (b == B_UP) list_step(u, n, -1);
        else if (b == B_BACK) {
            if (u->mode == M_CTX_VALUES) { u->mode = M_CTX_DIMS; u->list_sel = u->ctx_dim; }
            else { u->mode = M_MENU; u->list_sel = 0; }
        } else if (b == B_TALK && u->mode == M_CTX_DIMS) { u->ctx_dim = u->list_sel; u->mode = M_CTX_VALUES; u->list_sel = 0; }
        else if (b == B_TALK) {                              /* one value per dimension; "Any" clears it */
            cart_ctx_clear_dim(u->c, &u->s->ctx, u->ctx_dim);
            if (v[u->list_sel] != 0xFF) cart_tags_set(&u->s->ctx, v[u->list_sel]);
            a.ctx_changed = 1;
            u->mode = M_CTX_DIMS; u->list_sel = u->ctx_dim;
        } else a.redraw = RD_NONE;
        break;
    }
    case M_MSG:
        u->mode = u->back_mode;
        break;
    case M_FORM: return form_event(u, b, k, a);
    case M_SEARCH: return search_event(u, b, k, a);
    case M_REC:
        if (k != E_SHORT) { a.redraw = RD_NONE; break; }
        if (b == B_DOWN) a.rc = RC_SKIP;
        else if (b == B_BACK) a.rc = RC_REDO;
        else if (b == B_UP) a.rc = RC_BACK;
        a.redraw = RD_NONE;                              /* the PC answers with the next prompt */
        break;
    }
    return a;
}

/* ------------------------------------------------------------- voice */
static void say(ui_t *u, const char *m) {
    u->back_mode = u->mode == M_WAKE || u->mode == M_MSG ? M_READ : u->mode;
    u->mode = M_MSG; u->msg = m;
}
/* A number = pressing the button by that tile. Numbers only answer while the tiles
 * are on screen; on the question's text pages a number first brings up the tiles. */
static ui_act_t voice_number(ui_t *u, int k, ui_act_t a) {
    if (u->mode == M_HOME || u->mode == M_PICK) {
        if (u->has_window_keys) return ui_event(u, CORNER[k], E_SHORT, 0);
        if (u->mode == M_PICK) { if (k < u->npicks) go_node(u, u->picks[k]); return a; }
        uint16_t e[VIS_MAX]; int n = home_entries(u, e);
        if (k < n) home_pick(u, e[k]);
        return a;
    }
    if (u->mode != M_READ) { a.redraw = RD_NONE; return a; }
    ui_window_t *w = W(u); pages_t P; node_pages(u, w->node, &P);
    if (!P.nch) { say(u, "No numbered answers on this page. Say back, again or home."); return a; }
    if (w->page < first_choice_page(&P)) { w->page = (uint8_t)first_choice_page(&P); w->sel = 0; return a; }
    if (k >= P.nch) { say(u, "No answer with that number here. Say another, or press its button."); return a; }
    go_node(u, cart_node_choice(u->c, P.n, P.ch[k]).to);
    return a;
}
static ui_act_t voice_key(ui_t *u, const int *cmd, const float *prob, int n, ui_act_t a) {
    int k = UI_VOICE_KEY_OF(cmd[0]);
    /* A wrong branch in a diagnostic tree costs more than asking again: be strict.
     * Too unsure, or a different number scored almost as high: ask again. */
    int close = n > 1 && UI_VOICE_IS_KEY(cmd[1]) && cmd[1] != cmd[0] && prob[0] - prob[1] < 0.10f;
    if (prob[0] * 100 < u->key_min_pct || (k <= VK_4 && close)) {
        say(u, "Say the number again, or press the button by your answer.");
        return a;
    }
    if (u->mode == M_WAKE || u->mode == M_MSG) u->mode = u->mode == M_MSG ? u->back_mode : M_READ;
    switch (k) {
    case VK_HOME: u->mode = M_HOME; u->home_lvl = 0; u->home_page = 0; u->list_sel = 0; return a;
    case VK_BACK:
        if (u->mode == M_HOME) { if (u->home_lvl) home_up(u); else u->mode = M_READ; }
        else if (u->mode == M_PICK) u->mode = M_READ;
        else if (u->mode == M_READ) back(u);
        return a;
    case VK_AGAIN:
        if (u->mode == M_READ) { W(u)->page = 0; W(u)->sel = 0; } else a.redraw = RD_NONE;
        return a;
    default: return voice_number(u, k, a);
    }
}

static ui_act_t voice_(ui_t *u, const int *cmd, const float *prob, int n) {
    ui_act_t a = { RD_PARTIAL, 0, -1, VO_NONE, 0, 0, 0, 0, 0 };
    u->listening = 0;
    if (n > 0 && u->voice_numbers && UI_VOICE_IS_KEY(cmd[0])) return voice_key(u, cmd, prob, n, a);
    u->npicks = 0;
    for (int i = 0; i < n && u->npicks < 3; i++) {             /* distinct nodes, best first */
        if (cmd[i] < 0) continue;                              /* a voice key below a phrase: ignore */
        uint16_t nd = cart_cmd_node(u->c, (uint16_t)cmd[i]);
        if (nd == CART_NONE) continue;
        int dup = 0; for (int j = 0; j < u->npicks; j++) dup |= u->picks[j] == nd;
        if (!dup) u->picks[u->npicks++] = nd;
    }
    if (!u->npicks) say(u, u->voice_numbers ? "Didn't catch that. Hold TALK and say it again, say a number, or use the buttons."
                                            : "Didn't catch that. Hold TALK and say it again, or use the buttons.");
    else if (u->npicks == 1 || prob[0] >= 0.5f) go_node(u, u->picks[0]);
    else { u->mode = M_PICK; u->list_sel = 0; }               /* low confidence: let the reader pick */
    return a;
}

/* ---------------------------------------------------- CPR pages (Charlie 11-17)
 * Opening a CPR page always draws with a deep refresh, so it is crisp and black.
 * While the pace light runs, its page is fitted to the largest text size that
 * shows the whole card on one screen (else the smallest), and the reader is
 * brought back to it after a pause (ui_pace_return, called by main). */
static void fit_font(ui_t *u) {
    uint8_t was = u->font_fit;
    u->font_fit = 0xFF;
    if (u->signal != SIG_CPR || u->mode != M_READ || W(u)->node != u->pace_node) return;
    unsigned nf = cart_font_sizes(u->c); if (!nf) return;
    pages_t P;
    for (int f = (int)nf - 1; f >= 0; f--) {
        u->font_fit = (uint8_t)f;
        node_pages(u, W(u)->node, &P);
        int text = P.ap; for (int i = 0; i < P.npas; i++) text += P.pp[i];
        if (text <= 1) break;
    }
    if (u->font_fit != was) W(u)->page = 0;
}
static ui_act_t after_(ui_t *u, ui_act_t a, uint16_t node0, uint8_t mode0) {
    if (u->signal == SIG_CPR) { if (u->pace_node == CART_NONE) u->pace_node = W(u)->node; }
    else u->pace_node = CART_NONE;
    fit_font(u);
    int opened = u->mode == M_READ && (W(u)->node != node0 || mode0 != M_READ);
    if (a.redraw != RD_NONE && opened && cpr_page(u, W(u)->node)) a.redraw = RD_DEEP;
    return a;
}
ui_act_t ui_event(ui_t *u, ui_btn_t b, ui_evkind_t k, int held_ms) {
    uint16_t node0 = W(u)->node; uint8_t mode0 = (uint8_t)u->mode;
    return after_(u, event_(u, b, k, held_ms), node0, mode0);
}
ui_act_t ui_voice(ui_t *u, const int *cmd, const float *prob, int n) {
    uint16_t node0 = W(u)->node; uint8_t mode0 = (uint8_t)u->mode;
    return after_(u, voice_(u, cmd, prob, n), node0, mode0);
}
int ui_pace_return(ui_t *u) {
    if (u->signal != SIG_CPR || u->pace_node == CART_NONE) return 0;
    if (u->mode == M_READ && W(u)->node == u->pace_node) return 0;
    if (W(u)->node != u->pace_node) go_node(u, u->pace_node);
    u->mode = M_READ; W(u)->page = 0;
    fit_font(u);
    return 1;
}
