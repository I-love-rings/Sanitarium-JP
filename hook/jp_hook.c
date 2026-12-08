/*
 * Sanitarium（Amazon Games 版 Asylum_EN.exe）日本語表示フック
 *
 * Asylum_EN.exe の Text まわりの関数の先頭を jmp で差し替え、GBK（2 バイト文字）の文字列を
 * DotGothic16 の字形で描けるようにする。exe_patch.py がこの obj を exe の新しいセクションに
 * 組み込む（再配置は exe_patch.py が解決。exe の ASLR は切る）。
 *
 *   0x4439f0 int  getWidth(const char *text)            → jp_getwidth
 *   0x443a50 int  getWidth(const char *text, int len)   → jp_getwidthn
 *   0x443630 void draw(const char *text)                → jp_draw
 *   0x443730 void draw(const char *text, int len)       → jp_drawn
 *   0x4432c0 int  draw(a1, a2, centering, x, y, spacing, width, text)（折り返し） → jp_wrap
 *
 * 文字列に 0x81 以上のバイトがあれば「日本語モード」とし、全角・半角とも DotGothic16 で描く。
 * 日本語を含まない文字列（クレジットの人名、セーブ名など）は元のフォントで描く。
 * 字の色は、そのとき読み込まれているフォント（A〜Z の字形）でいちばん多い色を使う。
 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

#include "jp_glyphs.h" /* build_hook_data.py が作る: JP_NGLYPH, jp_codes[], jp_adv[], jp_bits[][JP_CELL_H] */

#define G(addr, type) (*(type *)(addr))
#define FONT_ID    G(0x45610c, u32)
#define FONT_FLAGS G(0x456110, u8)
#define POS_X      G(0x456104, int)
#define POS_Y      G(0x456108, int)
#define TRANS_NUM  G(0x456114, int)
#define SCREEN     G(0x456b8c, u8 *)
#define CLIP       ((int *)0x453500) /* left, right, top, bottom（いずれも含む） */
#define TRANS_TBL  G(0x453600, u32)
#define TRANS_BASE G(0x4535fc, u32)
#define TRANS_CNT  G(0x4534d3, u8)
#define PACK_BASE(p) G(0x453714 + (p) * 24, u8 *)
#define PACK_OFFS(p) G(0x453718 + (p) * 24, u32 *)

typedef u8 **(__cdecl *getres_t)(u32);
typedef void (__cdecl *drawchar_t)(int);
typedef int (__cdecl *lock_t)(void *);
typedef void (__cdecl *unlock_t)(void *);
#define getres        ((getres_t)0x43e720)
#define orig_drawchar ((drawchar_t)0x443530)
#define sdl_lock      ((lock_t)0x444fd3)
#define sdl_unlock    ((unlock_t)0x444fd9)

void *memset(void *d, int c, unsigned n) {
    u8 *p = (u8 *)d;
    while (n--) *p++ = (u8)c;
    return d;
}

/* ------------------------------------------------------------ フォント情報 */
static u32 cur_font = 0xffffffffu;
static u8 f_color = 0xff, f_outline = 0; /* f_outline: 縁取りの色（0 = 縁取りなし） */
static int f_scale = 1, f_yoff = -2;
static u32 hist[256], h_total;
#define PALETTE G(0x456b88, u8 *) /* SDL_Palette *（+4: SDL_Color *colors） */

static int lum(const u8 *cols, int i) {
    const u8 *c = cols + i * 4;
    return c[0] * 3 + c[1] * 6 + c[2]; /* 0〜2550 */
}

/* 字の色と縁取りの色を、いまのパレットの明るさで選ぶ（フォントの A〜Z で多く使われている色の中から） */
static void pick_colors(void) {
    u8 *pal = PALETTE, *cols;
    int i, best = -1, dark = -1, lb = -1, ld = 1 << 30, most = 0;
    for (i = 1; i < 256; i++) if (hist[i] > hist[most]) most = i;
    f_color = most ? (u8)most : 0xff;
    f_outline = 0;
    if (!pal || !h_total) return;
    cols = *(u8 **)(pal + 4);
    if (!cols) return;
    for (i = 1; i < 256; i++) {
        int l;
        if (hist[i] * 12 < h_total) continue; /* 少ししか使われていない色は候補にしない */
        l = lum(cols, i);
        if (l > lb) { lb = l; best = i; }
        if (l < ld) { ld = l; dark = i; }
    }
    if (best < 0) return;
    if (lb < 150) return; /* 画面が真っ暗（フェード中）なら決めない */
    f_color = (u8)best;
    if (dark >= 0 && dark != best && hist[dark] * 8 >= h_total && lb - ld > 600) f_outline = (u8)dark;
}

static void font_info(void) {
    u32 id = FONT_ID;
    if (id != cur_font) {
        cur_font = id;
        f_scale = 1; f_yoff = -2; h_total = 0;
        for (int i = 0; i < 256; i++) hist[i] = 0;
        if (id) {
            u32 pack = (id >> 16) & 0x7fff, idx = id & 0xffff;
            u8 *base = PACK_BASE(pack);
            u32 *offs = PACK_OFFS(pack);
            if (base && offs) {
                u8 *raw = base + offs[idx];
                u32 content = *(u32 *)(raw + 8);
                int n = *(short *)(raw + 0x18), c, i, top = 1000, bottom = -1000;
                if (n > 'Z') {
                    for (c = 'A'; c <= 'Z'; c++) {
                        u8 *p = raw + content + ((u32 *)(raw + 0x1c))[c];
                        int y = *(short *)(p + 10), h = *(short *)(p + 12), w = *(short *)(p + 14);
                        u8 *d = p + 16;
                        if (w <= 0 || h <= 0 || w > 200 || h > 200) continue;
                        if (c == 'H') { top = y; bottom = y + h; } /* 大文字の上端・下端は H で測る */
                        for (i = 0; i < w * h; i++) if (d[i]) { hist[d[i]]++; h_total++; }
                    }
                    if (bottom > top) {
                        int cap = bottom - top;            /* 大文字の高さ（元のフォント 57 で 11） */
                        f_scale = cap >= 20 ? 2 : 1;
                        /* DotGothic16 の 'A' の下端はセルの 14 行目。元のフォントの大文字の下端にそろえる */
                        f_yoff = bottom - 15 * f_scale;
                    }
                }
            }
        }
    }
    pick_colors(); /* パレットはシーンやフェードで変わるので毎回選び直す */
}

/* ------------------------------------------------------------ 字形 */
static int glyph_find(u32 code) {
    int lo = 0, hi = JP_NGLYPH - 1;
    while (lo <= hi) {
        int mid = (lo + hi) >> 1;
        u32 v = jp_codes[mid];
        if (v == code) return mid;
        if (v < code) lo = mid + 1; else hi = mid - 1;
    }
    return -1;
}

static int has_jp(const u8 *s) {
    if (!s) return 0;
    while (*s) { if (*s >= 0x81) return 1; s++; }
    return 0;
}

/* 1 文字読む。戻り値は消費バイト数。*code に文字コード（ASCII は 0x00〜0x7f、GBK は lead<<8|trail） */
static int next_char(const u8 *s, int left, u32 *code) {
    u8 c = s[0];
    if (c >= 0x81 && c <= 0xfe && left >= 2 && s[1]) { *code = ((u32)c << 8) | s[1]; return 2; }
    *code = c;
    return 1;
}

static int orig_width(u8 c) {
    u8 *fr = *getres(FONT_ID) + (u32)c * 16;
    return *(short *)(fr + 0xe) + *(short *)(fr + 8) - FONT_FLAGS;
}

static int char_width(u32 code, int jp) {
    if (!jp) return code < 0x100 ? orig_width((u8)code) : 0;
    if (code < 0x20) return 0;
    {
        int g = glyph_find(code);
        if (g < 0) g = glyph_find(code < 0x100 ? '?' : 0xA3BF); /* 無い字は ？ */
        return g < 0 ? 8 * f_scale : jp_adv[g] * f_scale;
    }
}

static void put_glyph(int g) {
    u8 *surf = SCREEN;
    int pitch, sw, sh, cl, cr, ct, cb, row, col, sx, sy, scale = f_scale;
    u8 *pix, *tbl = 0, color = f_color;
    if (!surf || g < 0) return;
    pitch = *(int *)(surf + 0x10);
    pix = *(u8 **)(surf + 0x14);
    sw = *(int *)(surf + 8);
    sh = *(int *)(surf + 0xc);
    cl = CLIP[0] < 0 ? 0 : CLIP[0];
    cr = CLIP[1] > sw - 1 ? sw - 1 : CLIP[1];
    ct = CLIP[2] < 0 ? 0 : CLIP[2];
    cb = CLIP[3] > sh - 1 ? sh - 1 : CLIP[3];
    if (TRANS_NUM) {
        int t = TRANS_NUM;
        u32 tb = (t >= 0 && t < (int)TRANS_CNT) ? ((u32)t << 16) + TRANS_BASE : TRANS_TBL;
        tbl = (u8 *)tb;
    }
    if (sdl_lock(surf) != 0) return;
    pix = *(u8 **)(surf + 0x14);
    if (f_outline) {
        /* 縁取り: 字の点の周り 8 方向で、字でない点を縁取りの色で塗る */
        for (row = -1; row <= JP_CELL_H; row++) {
            for (col = -1; col <= 16; col++) {
                int dy, dx, hit = 0;
                if (row >= 0 && row < JP_CELL_H && col >= 0 && col < 16 && (jp_bits[g][row] & (0x8000u >> col))) continue;
                for (dy = -1; dy <= 1 && !hit; dy++) {
                    int r = row + dy;
                    if (r < 0 || r >= JP_CELL_H) continue;
                    for (dx = -1; dx <= 1; dx++) {
                        int c2 = col + dx;
                        if (c2 >= 0 && c2 < 16 && (jp_bits[g][r] & (0x8000u >> c2))) { hit = 1; break; }
                    }
                }
                if (!hit) continue;
                for (sy = 0; sy < scale; sy++) {
                    int y = POS_Y + f_yoff + row * scale + sy;
                    if (y < ct || y > cb) continue;
                    for (sx = 0; sx < scale; sx++) {
                        int x = POS_X + col * scale + sx;
                        u8 *d;
                        if (x < cl || x > cr) continue;
                        d = pix + y * pitch + x;
                        *d = tbl ? tbl[((u32)f_outline << 8) | *d] : f_outline;
                    }
                }
            }
        }
    }
    for (row = 0; row < JP_CELL_H; row++) {
        u32 bits = jp_bits[g][row];
        if (!bits) continue;
        for (col = 0; col < 16; col++) {
            if (!(bits & (0x8000u >> col))) continue;
            for (sy = 0; sy < scale; sy++) {
                int y = POS_Y + f_yoff + row * scale + sy;
                if (y < ct || y > cb) continue;
                for (sx = 0; sx < scale; sx++) {
                    int x = POS_X + col * scale + sx;
                    u8 *d;
                    if (x < cl || x > cr) continue;
                    d = pix + y * pitch + x;
                    *d = tbl ? tbl[((u32)color << 8) | *d] : color;
                }
            }
        }
    }
    sdl_unlock(surf);
}

static void draw_code(u32 code, int jp) {
    if (!jp) { if (code < 0x100) orig_drawchar((int)code); return; }
    if (code < 0x20) return;
    {
        int g = glyph_find(code);
        if (g < 0) g = glyph_find(code < 0x100 ? '?' : 0xA3BF);
        if (code != 0x20 && code != 0xA1A1) put_glyph(g);
        POS_X += (g < 0 ? 8 : jp_adv[g]) * f_scale;
    }
}

/* ------------------------------------------------------------ 差し替える関数 */
static int g_mode = -1; /* jp_wrap の間は文章全体で決めたモードを使う */

static int width_n(const u8 *s, int n, int jp) {
    int w = 0;
    if (jp) font_info();
    while (n > 0 && *s) {
        u32 code;
        int k = next_char(s, n, &code);
        w += char_width(code, jp);
        s += k; n -= k;
    }
    return w;
}

static void draw_n(const u8 *s, int n, int jp) {
    if (jp) {
        /* 日本語は英語より幅が広く、画面の端のラベル（メニューのアイコン名など）が
           画面外にはみ出すことがある。はみ出す分だけ内側へずらす */
        u8 *surf = SCREEN;
        int w = width_n(s, n, 1), sw = surf ? *(int *)(surf + 8) : 640;
        if (POS_X + w > sw - 2) POS_X = sw - 2 - w;
        if (POS_X < 2) POS_X = 2;
    }
    while (n > 0 && *s) {
        u32 code;
        int k = next_char(s, n, &code);
        draw_code(code, jp);
        s += k; n -= k;
    }
}

static int mode_of(const u8 *s) { return g_mode >= 0 ? g_mode : has_jp(s); }

int __cdecl jp_getwidth(const u8 *s) {
    if (!s) return 0;
    return width_n(s, 0x7fffffff, mode_of(s));
}

int __cdecl jp_getwidthn(const u8 *s, int n) {
    if (!s || n == 0) return 0;
    return width_n(s, n, mode_of(s));
}

void __cdecl jp_draw(const u8 *s) {
    if (!s) return;
    draw_n(s, 0x7fffffff, mode_of(s));
}

void __cdecl jp_drawn(const u8 *s, int n) {
    if (!s || n == 0) return;
    draw_n(s, n, mode_of(s));
}

/* 行頭に置かない文字（GBK） */
static int no_start(u32 c) {
    switch (c) {
    case 0xA1A2: /* 、 */ case 0xA1A3: /* 。 */ case 0xA3AC: /* ， */ case 0xA3AE: /* ． */
    case 0xA1B9: /* 」 */ case 0xA1BB: /* 』 */ case 0xA3A9: /* ） */ case 0xA1B3: /* 〕 */
    case 0xA3A1: /* ！ */ case 0xA3BF: /* ？ */ case 0xA1AD: /* … */ case 0xA1AA: /* ― */
    case 0xA1AB: /* ～ */ case 0xA1A4: /* ・ */ case 0xA960: /* ー */ case 0xA1A6: /* ˉ */
    case 0xA4C3: /* っ */ case 0xA4E3: case 0xA4E5: case 0xA4E7: /* ゃゅょ */
    case 0xA4A1: case 0xA4A3: case 0xA4A5: case 0xA4A7: case 0xA4A9: /* ぁぃぅぇぉ */
    case 0xA5C3: case 0xA5E3: case 0xA5E5: case 0xA5E7: /* ッャュョ */
    case 0xA5A1: case 0xA5A3: case 0xA5A5: case 0xA5A7: case 0xA5A9: /* ァィゥェォ */
    case '.': case ',': case '!': case '?': case ')': case '\'': case '"':
        return 1;
    }
    return 0;
}

static int no_end(u32 c) {
    return c == 0xA1B8 /* 「 */ || c == 0xA1BA /* 『 */ || c == 0xA3A8 /* （ */ || c == 0xA1B2 /* 〔 */;
}

/* s から 1 単位（折り返さないかたまり）の長さを返す。*w に幅 */
static int unit_len(const u8 *s, int jp, int *w) {
    u32 code;
    int n = 0, k;
    *w = 0;
    k = next_char(s, 2, &code);
    if (code == ' ') { *w = char_width(code, jp); return 1; }
    if (!jp || code < 0x80) {
        /* ASCII の単語：空白・制御文字・（日本語モードでは）全角文字まで */
        while (s[n] && s[n] != ' ' && s[n] != 1 && s[n] != 2 && !(jp && s[n] >= 0x81)) {
            *w += char_width(s[n], jp);
            n++;
        }
        if (n == 0) { *w = char_width(s[0], jp); n = 1; }
    } else {
        n = k; *w = char_width(code, jp);
        /* 開き括弧は次の字とつなげる */
        while (no_end(code) && s[n] && s[n] != 1 && s[n] != 2) {
            k = next_char(s + n, 2, &code);
            *w += char_width(code, jp); n += k;
        }
    }
    /* 行頭禁止の字は前の単位にくっつける */
    for (;;) {
        u32 c2;
        int k2;
        if (!s[n] || s[n] == 1 || s[n] == 2 || s[n] == ' ') break;
        k2 = next_char(s + n, 2, &c2);
        if (!no_start(c2)) break;
        *w += char_width(c2, jp); n += k2;
    }
    return n;
}

/* 段落（次の改行まで）を幅 w で折り返したときの行数 */
static int count_lines(const u8 *p, int jp, int w) {
    int lines = 1, lw = 0;
    const u8 *ls = p;
    while (*p && *p != 1 && *p != 2) {
        int uw, n = unit_len(p, jp, &uw);
        if (lw + uw > w && p != ls) {
            lines++; lw = 0;
            while (*p == ' ') p++;
            ls = p;
            continue;
        }
        lw += uw; p += n;
    }
    return lines;
}

/* 日本語は、行数を変えずに各行の長さがそろう幅を探す（最後の行に 2〜3 字だけ残るのを防ぐ） */
static int balanced_width(const u8 *p, int jp, int width) {
    int n, lo, hi;
    if (!jp) return width;
    n = count_lines(p, jp, width);
    if (n < 2) return width;
    lo = width / 2; hi = width;
    while (lo < hi) {
        int m = (lo + hi) / 2;
        if (count_lines(p, jp, m) <= n) hi = m; else lo = m + 1;
    }
    return hi;
}

/* 両端そろえ: 字と字の間へ extra ピクセルを均等に配って描く（広がりすぎる行はそのまま） */
static void draw_justified(const u8 *s, int n, int extra) {
    const u8 *t = s;
    int m = n, cnt = 0, i = 0;
    while (m > 0 && *t) { u32 c; int k = next_char(t, m, &c); cnt++; t += k; m -= k; }
    if (cnt < 2 || extra <= 0 || extra > (cnt - 1) * 4) { draw_n(s, n, 1); return; }
    while (n > 0 && *s) {
        u32 code;
        int k = next_char(s, n, &code);
        draw_code(code, 1);
        i++;
        if (i < cnt) POS_X += extra * i / (cnt - 1) - extra * (i - 1) / (cnt - 1);
        s += k; n -= k;
    }
}

int __cdecl jp_wrap(int a1, int a2, int centering, int x, int y, int spacing, int width, const u8 *text) {
    int jp, index = 0, printed = 0;
    const u8 *p;
    if (!text || !*text) return 0;
    jp = has_jp(text);
    g_mode = jp;
    if (jp) font_info();
    p = text;
    int eff = centering == 0 ? width : balanced_width(p, jp, width);
    for (;;) {
        const u8 *ls = p, *le;
        int lw = 0, done = 0, hard = 0;
        /* 1 行分を集める */
        for (;;) {
            int uw, n;
            if (!*p) { done = 1; break; }
            if (*p == 1 || *p == 2) { p++; hard = 1; break; }
            n = unit_len(p, jp, &uw);
            if (lw + uw > eff && p != ls) break;
            lw += uw; p += n;
        }
        le = p;
        if (le > ls && (le[-1] == 1 || le[-1] == 2)) le--;
        while (le > ls && le[-1] == ' ') le--; /* 行末の空白は数えない */
        if (index >= a1 && index <= a1 + a2) {
            int n = (int)(le - ls);
            if (centering == 1) {
                POS_X = x + (width - width_n(ls, n, jp)) / 2;
                POS_Y = y;
                draw_n(ls, n, jp);
            } else if (centering == 0) {
                POS_X = x;
                POS_Y = y;
                /* 文の途中で折り返した行は字間を少し広げて右端を枠にそろえる */
                if (jp && !done && !hard) draw_justified(ls, n, eff - width_n(ls, n, jp));
                else draw_n(ls, n, jp);
            }
            y += spacing;
            printed++;
        }
        index++;
        if (done) break;
        if (hard) { eff = centering == 0 ? width : balanced_width(p, jp, width); continue; } /* 改行の後は（末尾でも）次の行へ。元の処理と同じく空行も 1 行と数える */
        while (*p == ' ') p++; /* 折り返した行頭の空白は飛ばす */
        if (!*p) break;
    }
    g_mode = -1;
    return printed;
}

/* ------------------------------------------------------------------
 * 周りのキャラの声（環境音・アニメの効果音として鳴る声）の字幕
 *
 *   0x440c50 int playSound(ResourceId id, int loop, int volume, int pan) の先頭 → jp_playsound
 *     鳴らした音が amb_snd[] にあれば「いま鳴っている声」として覚える。
 *   0x40e162（毎フレーム、会話字幕を描いた直後）→ jp_frame
 *     その声が鳴っている間、会話字幕（Interaction Subtitles）がオンなら字幕を画面下に描く。
 * 字幕の文章は RES.000 の末尾に足した項目（amb_txt[] の番号）。
 * ------------------------------------------------------------------ */
#include "jp_ambient.h" /* build_patch.py が作る: AMB_N, amb_snd[]（昇順）, amb_txt[] */

typedef int (__cdecl *isplaying_t)(u32);
typedef u8 *(__cdecl *gettext_t)(u32);
typedef void (__cdecl *loadfont_t)(u32);
typedef int (__cdecl *drawtext_t)(int, int, int, int, int, const u8 *);
#define is_playing ((isplaying_t)0x43f3f0)
#define get_text   ((gettext_t)0x442a60)
#define load_font  ((loadfont_t)0x4439a0)
#define draw_text  ((drawtext_t)0x443290) /* draw(centering, x, y, spacing, width, text) */
#define SUBS_ON    G(0x4576e4, int)       /* Interaction_Subtitles */
#define FONT_NPC   G(0x457a9c, u32)       /* 会話字幕で Max 以外に使うフォント */
#define SPEECH_SND G(0x451aac, u32)       /* 会話（Speech）で鳴らしている音 */

static u32 amb_cur;
static int amb_idx = -1;

#ifdef JP_DEBUG
static u32 dbg_last[4];
#endif

void __cdecl jp_amb_note(u32 res) {
    int lo = 0, hi = AMB_N - 1;
#ifdef JP_DEBUG
    dbg_last[3] = dbg_last[2]; dbg_last[2] = dbg_last[1]; dbg_last[1] = dbg_last[0]; dbg_last[0] = res;
#endif
    while (lo <= hi) {
        int m = (lo + hi) >> 1;
        if (amb_snd[m] == res) { amb_idx = m; amb_cur = res; return; }
        if (amb_snd[m] < res) lo = m + 1; else hi = m - 1;
    }
}

void __cdecl jp_amb_draw(void) {
    const u8 *t;
    int lines;
#ifdef JP_DEBUG
    {
        static u8 buf[64];
        int k, j, n = 0;
        for (k = 0; k < 4; k++) {
            for (j = 7; j >= 0; j--) buf[n++] = "0123456789ABCDEF"[(dbg_last[k] >> (j * 4)) & 15];
            buf[n++] = ' ';
        }
        buf[n++] = 'S'; buf[n++] = '0' + (SUBS_ON & 7); buf[n++] = 'A'; buf[n++] = '0' + (amb_idx >= 0);
        buf[n] = 0;
        load_font(FONT_NPC);
        draw_text(0, 20, 4, 16, 600, buf);
    }
#endif
    if (amb_idx < 0) return;
    if (!is_playing(amb_cur)) { amb_idx = -1; return; }
    if (!SUBS_ON) return;
    if (SPEECH_SND == amb_cur) return; /* 会話として字幕付きで鳴っている */
    t = get_text(0x80000000u | amb_txt[amb_idx]);
    if (!t || !*t) return;
    load_font(FONT_NPC);
    lines = draw_text(2, 20, 0, 16, 600, t);
    if (lines < 1) lines = 1;
    if (lines > 4) lines = 4;
    draw_text(1, 20, 470 - lines * 16, 16, 600, t);
}

/* playSound の先頭 6 バイト（push ebp / mov ebp,esp / sub esp,0x18）の代わり */
__attribute__((naked)) void jp_playsound(void) {
    __asm__ volatile(
        "pushl 4(%esp)\n\t"
        "call _jp_amb_note\n\t"
        "addl $4, %esp\n\t"
        "pushl %ebp\n\t"
        "movl %esp, %ebp\n\t"
        "subl $0x18, %esp\n\t"
        "pushl $0x440c56\n\t"
        "ret\n\t");
}

/* 0x40e162: cmp dword ptr [0x457a40], 5（7 バイト）の代わり */
__attribute__((naked)) void jp_frame(void) {
    __asm__ volatile(
        "pushal\n\t"
        "call _jp_amb_draw\n\t"
        "popal\n\t"
        "cmpl $5, 0x457a40\n\t"
        "pushl $0x40e169\n\t"
        "ret\n\t");
}

/* ------------------------------------------------------------------
 * 元のゲームの不具合の回避: ウィンドウが最小化されているとき、マウス座標の換算で
 * SDL_GetWindowSurface が NULL を返し 0x43efad で落ちる（"An unknown exception has occurred."）。
 * 0x43ef9b（mov ecx,[0x453524] / mov esi,eax / add esp,4 の 11 バイト）→ jp_mouse_fix
 * NULL のときは換算をせずに先へ進む。
 * ------------------------------------------------------------------ */
__attribute__((naked)) void jp_mouse_fix(void) {
    __asm__ volatile(
        "testl %eax, %eax\n\t"
        "jz 1f\n\t"
        "movl 0x453524, %ecx\n\t"
        "movl %eax, %esi\n\t"
        "addl $4, %esp\n\t"
        "pushl $0x43efa6\n\t"
        "ret\n"
        "1:\n\t"
        "addl $4, %esp\n\t"
        "popl %esi\n\t"
        "pushl $0x43efc9\n\t"
        "ret\n\t");
}



/* ------------------------------------------------------------------
 * 会話の選択肢（キーワード）にカーソルを当てたとき、その語の後ろに黒い四角を塗る
 * fillRect(x - 1, y + 5, 幅 + 2, 18, 0)（0x41e8ed）が、日本語の字形では上の行の下側まで
 * かかってしまう。四角を日本語の字形の高さ（y + f_yoff から 16 ドット）に合わせる。
 * ------------------------------------------------------------------ */
typedef void (__cdecl *fillrect_t)(int, int, int, int, int);
#define fill_rect ((fillrect_t)0x43e4c0)

void __cdecl jp_kwbox(int x, int y, int w, int h, int color) {
    font_info();
    if (h == 18) {
        /* 字の点は字形の 2〜16 行目にある。行の間隔は 16 ドットなので、四角も 1〜16 行目の
           16 ドットに収め、上下の行の字にかからないようにする */
        y = y - 5 + f_yoff + 1 * f_scale;
        h = 16 * f_scale;
    }
    fill_rect(x, y, w, h, color);
}

__attribute__((naked)) void jp_kwbox_stub(void) {
    __asm__ volatile(
        "call _jp_kwbox\n\t"
        "pushl $0x41e8f2\n\t"
        "ret\n\t");
}
