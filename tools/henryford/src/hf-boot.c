/*
 * hf-boot: Henry Ford boot chooser screen for the SP-16 (firmware 1.60). DRAFT.
 *
 * It ships inside the stick's encrypted autoexec.bin. At power-on the small
 * installed loader (/root/pdj/hf-loader.sh, started by one line in apl_start
 * after the boot logo) mounts the stick and runs autoexec.bin through
 * Pioneer's own /root/pdj/decrypt_autoexec.sh with HF_STAGE=boot; the
 * payload's feature.sh then runs this program and acts on its exit code.
 *
 *   Shows two options. PAD 1, a tap on the left half, or the push encoder on
 *   the left box picks Henry Ford; PAD 2, a tap on the right half, BACK, or
 *   the timeout (default 8 s) picks stock 1.60.
 *   Exit code: 10 = Henry Ford, 0 = stock 1.60 (also on any error).
 *
 * Safety rules (from the Henry Ford plan):
 *   - hard time cap with alarm() (default 30 s), whatever happens;
 *   - never calls fw_setenv, never opens /dev/watchdog, never reads
 *     /proc/udev_usb* (that read blocks and can swallow the app's USB notices),
 *     never sends a panel output frame (so it can never send a 0xF0+ byte);
 *   - restores the screen it found (the TORAIZ logo) and turns the panel
 *     driver's polling timer back off before it returns.
 *
 * Build: arm-fsl-linux-gnueabi-gcc -std=gnu99 -static -O2 -march=armv7-a -o hf-boot hf-boot.c -lrt
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <unistd.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <time.h>
#include <dirent.h>
#include <sys/types.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/time.h>
#include <linux/fb.h>

#include "font8x8.h"

/* ---------------- settings ---------------- */

static const char *fb_path = "/dev/fb0";
static const char *panel_path = "/dev/subucom_spi0.1";
static const char *stick_dir = "/media/usb1/sda1";
static const char *log_path = "/tmp/hf-boot/hf-boot.log";
static int hard_cap = 30;           /* s, absolute limit for the whole program */

/* from HENRYFORD.CFG */
static int cfg_timeout = 8;         /* s before the default starts */
static int cfg_default_hf = 0;      /* 0 = stock 1.60 */
static int cfg_touch = 1;
static int cfg_touch_invert_x = 0;
static int cfg_touch_split = 512;
static int cfg_pad_threshold = 150;
static char cfg_label[40] = "HENRY FORD";

/* ---------------- logging ---------------- */

static FILE *logf;
static struct timeval t0;

static long ms_since_start(void)
{
    struct timeval t;
    gettimeofday(&t, NULL);
    return (t.tv_sec - t0.tv_sec) * 1000L + (t.tv_usec - t0.tv_usec) / 1000L;
}

static void logm(const char *fmt, ...)
{
    va_list ap;
    if (!logf) return;
    fprintf(logf, "[%6ld ms] ", ms_since_start());
    va_start(ap, fmt);
    vfprintf(logf, fmt, ap);
    va_end(ap);
    fputc('\n', logf);
    fflush(logf);
}

static long now_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000L + ts.tv_nsec / 1000000L;
}

/* ---------------- screen ---------------- */

static int fb_fd = -1;
static int W = 800, H = 480, STRIDE = 1600;
static size_t fb_len;
static unsigned short *canvas;      /* what we draw */
static unsigned char *saved;        /* what was on the screen before (the logo) */
static int saved_ok;

#define RGB(r, g, b) (unsigned short)((((r) >> 3) << 11) | (((g) >> 2) << 5) | ((b) >> 3))

static int fb_open(void)
{
    struct fb_var_screeninfo v;
    struct fb_fix_screeninfo f;
    ssize_t got;
    fb_fd = open(fb_path, O_RDWR);
    if (fb_fd < 0) { logm("fb: open %s: %s", fb_path, strerror(errno)); return -1; }
    if (ioctl(fb_fd, FBIOGET_VSCREENINFO, &v) == 0 && ioctl(fb_fd, FBIOGET_FSCREENINFO, &f) == 0) {
        if (v.bits_per_pixel != 16) { logm("fb: %u bpp, need 16", v.bits_per_pixel); close(fb_fd); fb_fd = -1; return -1; }
        W = (int)v.xres; H = (int)v.yres; STRIDE = (int)f.line_length;
        if (v.yoffset || v.xoffset) logm("fb: pan offset %u,%u ignored", v.xoffset, v.yoffset);
    } else {
        logm("fb: no screeninfo (%s), assuming 800x480 RGB565", strerror(errno));
    }
    if (W <= 0 || H <= 0 || W > 4096 || H > 4096 || STRIDE < W * 2) { logm("fb: bad geometry"); close(fb_fd); fb_fd = -1; return -1; }
    fb_len = (size_t)STRIDE * (size_t)H;
    canvas = calloc(1, fb_len);
    saved = malloc(fb_len);
    if (!canvas || !saved) { close(fb_fd); fb_fd = -1; return -1; }
    got = pread(fb_fd, saved, fb_len, 0);
    saved_ok = (got == (ssize_t)fb_len);
    logm("fb: %dx%d stride %d, saved %s", W, H, STRIDE, saved_ok ? "ok" : "FAILED (will leave our screen)");
    return 0;
}

static void fb_flush(void)
{
    if (fb_fd >= 0) (void)!pwrite(fb_fd, canvas, fb_len, 0);
}

static void fb_restore(void)          /* async-signal-safe */
{
    if (fb_fd >= 0 && saved_ok) (void)!pwrite(fb_fd, saved, fb_len, 0);
}

static void fill(int x, int y, int w, int h, unsigned short c)
{
    int i, j;
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > W) w = W - x;
    if (y + h > H) h = H - y;
    for (j = 0; j < h; j++) {
        unsigned short *row = (unsigned short *)((char *)canvas + (size_t)(y + j) * STRIDE) + x;
        for (i = 0; i < w; i++) row[i] = c;
    }
}

static void frame(int x, int y, int w, int h, int t, unsigned short c)
{
    fill(x, y, w, t, c); fill(x, y + h - t, w, t, c);
    fill(x, y, t, h, c); fill(x + w - t, y, t, h, c);
}

static int text_w(const char *s, int scale) { return (int)strlen(s) * 8 * scale; }

static void text(int x, int y, const char *s, int scale, unsigned short c)
{
    for (; *s; s++, x += 8 * scale) {
        unsigned char ch = (unsigned char)*s;
        int r, b;
        if (ch > 127) ch = '?';
        for (r = 0; r < 8; r++)
            for (b = 0; b < 8; b++)
                if (font8x8_basic[ch][r] & (1 << b)) fill(x + b * scale, y + r * scale, scale, scale, c);
    }
}

static void text_c(int cx, int y, const char *s, int scale, unsigned short c) { text(cx - text_w(s, scale) / 2, y, s, scale, c); }

#define C_BG     RGB(12, 14, 20)
#define C_FG     RGB(235, 235, 235)
#define C_DIM    RGB(140, 145, 155)
#define C_BOX    RGB(40, 44, 56)
#define C_SEL    RGB(255, 196, 0)
#define C_HF     RGB(90, 180, 255)
#define C_STOCK  RGB(200, 200, 200)
#define C_BAR    RGB(255, 196, 0)

/* sel: 0 = Henry Ford (left), 1 = stock (right) */
static void draw(int sel, long remain_ms, long total_ms, int paused, const char *status)
{
    int bw = 340, bh = 200, by = 110, lx = 40, rx = W - 40 - 340;
    char line[80];
    fill(0, 0, W, H, C_BG);
    text_c(W / 2, 28, "CHOOSE WHAT TO START", 3, C_FG);
    text_c(W / 2, 66, "Henry Ford stick found", 2, C_DIM);

    fill(lx, by, bw, bh, C_BOX);
    fill(rx, by, bw, bh, C_BOX);
    if (sel == 0) frame(lx - 6, by - 6, bw + 12, bh + 12, 6, C_SEL);
    else frame(rx - 6, by - 6, bw + 12, bh + 12, 6, C_SEL);
    {
        char lab[40];
        size_t n = strlen(cfg_label);
        int sc = (n <= 13) ? 3 : 2;
        snprintf(lab, sizeof lab, "%s", cfg_label);
        if (text_w(lab, sc) > bw - 20) lab[(bw - 20) / (8 * sc)] = 0;
        text_c(lx + bw / 2, by + 60, lab, sc, C_HF);
    }
    text_c(lx + bw / 2, by + 120, "PAD 1", 2, C_FG);
    text_c(lx + bw / 2, by + 146, "or tap here", 2, C_DIM);
    text_c(rx + bw / 2, by + 60, "STOCK 1.60", 3, C_STOCK);
    text_c(rx + bw / 2, by + 120, "PAD 2", 2, C_FG);
    text_c(rx + bw / 2, by + 146, "or tap here", 2, C_DIM);

    if (status) {
        text_c(W / 2, 352, status, 3, C_SEL);
    } else if (paused) {
        snprintf(line, sizeof line, "Waiting for your choice (%ld s)", (remain_ms + 999) / 1000);
        text_c(W / 2, 346, line, 2, C_FG);
    } else {
        snprintf(line, sizeof line, "Starting %s in %ld s", cfg_default_hf ? cfg_label : "STOCK 1.60", (remain_ms + 999) / 1000);
        text_c(W / 2, 346, line, 2, C_FG);
        fill(100, 376, W - 200, 10, C_BOX);
        if (total_ms > 0) fill(100, 376, (int)((long)(W - 200) * remain_ms / total_ms), 10, C_BAR);
    }
    text_c(W / 2, 410, "Turn the push encoder to move, push to start.", 2, C_DIM);
    text_c(W / 2, 436, "BACK starts STOCK 1.60.", 2, C_DIM);
    fb_flush();
}

/* ---------------- panel ---------------- */

/* subucom_spi ioctls ('p'), as the 1.60 app issues them (docs/control-panel/transport.md) */
#define SUBUCOM_RD_BITS_PER_WORD  0x80027003u
#define SUBUCOM_WR_BITS_PER_WORD  0x40027003u
#define SUBUCOM_WR_ENDIAN         0x40017009u
#define SUBUCOM_WR_RX_BYTES       0x40047004u
#define SUBUCOM_WR_TIMER_INTERVAL 0x40047002u
#define SUBUCOM_RD_TIMER_STATUS   0x80017001u
#define SUBUCOM_WR_TIMER_STATUS   0x40017001u

static int panel_fd = -1;
static int panel_timer_was = -1;

static void panel_open(void)
{
    unsigned short bits = 0;
    unsigned char endian = 1, ts = 0;
    unsigned int rx = 128, interval = 3;
    panel_fd = open(panel_path, O_RDWR | O_NONBLOCK);
    if (panel_fd < 0) { logm("panel: open %s: %s (screen-only, timeout decides)", panel_path, strerror(errno)); return; }
    /* Same setup the app does in Device::PanelMicon (0x384c00). Failures are logged, not fatal. */
    if (ioctl(panel_fd, SUBUCOM_RD_BITS_PER_WORD, &bits) != 0) logm("panel: RD_BITS_PER_WORD: %s", strerror(errno));
    if (bits != 32) { bits = 32; if (ioctl(panel_fd, SUBUCOM_WR_BITS_PER_WORD, &bits) != 0) logm("panel: WR_BITS_PER_WORD: %s", strerror(errno)); }
    if (ioctl(panel_fd, SUBUCOM_WR_ENDIAN, &endian) != 0) logm("panel: WR_ENDIAN: %s", strerror(errno));
    if (ioctl(panel_fd, SUBUCOM_WR_RX_BYTES, &rx) != 0) logm("panel: WR_RX_BYTES: %s", strerror(errno));
    if (ioctl(panel_fd, SUBUCOM_WR_TIMER_INTERVAL, &interval) != 0) logm("panel: WR_TIMER_INTERVAL: %s", strerror(errno));
    if (ioctl(panel_fd, SUBUCOM_RD_TIMER_STATUS, &ts) == 0) panel_timer_was = ts;
    ts = 1;
    if (ioctl(panel_fd, SUBUCOM_WR_TIMER_STATUS, &ts) != 0) logm("panel: timer on: %s", strerror(errno));
    logm("panel: open, timer was %d", panel_timer_was);
}

static void panel_close(void)       /* async-signal-safe */
{
    unsigned char ts = panel_timer_was > 0 ? 1 : 0;   /* back to how we found it (normally off) */
    if (panel_fd < 0) return;
    ioctl(panel_fd, SUBUCOM_WR_TIMER_STATUS, &ts);
    close(panel_fd);
    panel_fd = -1;
}

static unsigned crc_x25(const unsigned char *p, int n)
{
    unsigned crc = 0xFFFF;
    int i, b;
    for (i = 0; i < n; i++) {
        crc ^= p[i];
        for (b = 0; b < 8; b++) crc = (crc & 1) ? (crc >> 1) ^ 0x8408 : crc >> 1;
    }
    return crc ^ 0xFFFF;
}

struct input {
    int valid;
    unsigned char btn[5];       /* bytes 0x01..0x05 */
    int pad_max[16], pad_min[16];
    int tx, ty;                 /* 0x3FF = no touch */
    short enc0;                 /* push encoder counter */
};

static int be16(const unsigned char *p) { return (p[0] << 8) | p[1]; }

static int parse_record(const unsigned char *r, struct input *in)
{
    int i;
    memset(in, 0, sizeof *in);
    if (crc_x25(r, 124) != (unsigned)(r[124] | (r[125] << 8))) return -1;
    if (r[0] != 1) return -2;
    memcpy(in->btn, r + 1, 5);
    for (i = 0; i < 16; i++) { in->pad_max[i] = be16(r + 0x06 + 2 * i); in->pad_min[i] = be16(r + 0x3F + 2 * i); }
    in->tx = be16(r + 0x2C); in->ty = be16(r + 0x2E);
    in->enc0 = (short)be16(r + 0x3C);
    in->valid = 1;
    return 0;
}

static int pad_down(const struct input *in, int i)
{
    return in->pad_max[i] >= cfg_pad_threshold && in->pad_min[i] >= 60 && in->pad_min[i] <= 0xFFFE;
}
static int touching(const struct input *in) { return in->tx < 0x3F0 || in->ty < 0x3F0; }
#define BTN_ENC_PUSH(in) ((in)->btn[0] & 0x02)
#define BTN_BACK(in)     ((in)->btn[0] & 0x04)

/* ---------------- config ---------------- */

static void read_cfg(void)
{
    char p[300], line[200];
    FILE *f;
    snprintf(p, sizeof p, "%s/HENRYFORD.CFG", stick_dir);
    f = fopen(p, "r");
    if (!f) return;
    while (fgets(line, sizeof line, f)) {
        char *k = line, *v = strchr(line, '=');
        size_t l;
        if (!v || line[0] == '#') continue;
        *v++ = 0;
        l = strcspn(v, "\r\n"); v[l] = 0;
        while (*k == ' ') k++;
        if (!strcmp(k, "timeout")) cfg_timeout = atoi(v);
        else if (!strcmp(k, "default")) cfg_default_hf = !strcmp(v, "henryford");
        else if (!strcmp(k, "touch")) cfg_touch = strcmp(v, "off") != 0;
        else if (!strcmp(k, "touch_invert_x")) cfg_touch_invert_x = atoi(v) != 0;
        else if (!strcmp(k, "touch_split")) cfg_touch_split = atoi(v);
        else if (!strcmp(k, "pad_threshold")) cfg_pad_threshold = atoi(v);
        else if (!strcmp(k, "label")) {
            size_t i, o = 0;
            for (i = 0; v[i] && o + 1 < sizeof cfg_label; i++)
                if (v[i] >= 32 && v[i] < 127) cfg_label[o++] = (char)((v[i] >= 'a' && v[i] <= 'z') ? v[i] - 32 : v[i]);
            cfg_label[o] = 0;
            if (!o) snprintf(cfg_label, sizeof cfg_label, "HENRY FORD");
        }
    }
    fclose(f);
    if (cfg_timeout < 2) cfg_timeout = 2;
    if (cfg_timeout > 30) cfg_timeout = 30;
    if (cfg_touch_split < 50 || cfg_touch_split > 1000) cfg_touch_split = 512;
    if (cfg_pad_threshold < 20 || cfg_pad_threshold > 1000) cfg_pad_threshold = 150;
    logm("cfg: timeout=%d default=%s touch=%d invert_x=%d split=%d pad_threshold=%d label=%s",
         cfg_timeout, cfg_default_hf ? "henryford" : "stock", cfg_touch, cfg_touch_invert_x, cfg_touch_split, cfg_pad_threshold, cfg_label);
}

/* ---------------- exit paths ---------------- */

static void on_alarm(int s)
{
    (void)s;
    fb_restore();
    panel_close();
    if (logf) { static const char m[] = "hard time cap reached: starting stock 1.60\n"; (void)!write(fileno(logf), m, sizeof m - 1); }
    _exit(0);
}

static void usage(void)
{
    fprintf(stderr, "usage: hf-boot [--fb PATH] [--panel PATH] [--stick DIR] [--log PATH] [--hard-cap S]\n"
                    "exit 10 = Henry Ford, 0 = stock 1.60\n");
}

#define EXIT_HF 10

int main(int argc, char **argv)
{
    int i, choice = -1, sel, paused = 0, have_prev = 0, touch_on = 0, last_tx = 0x3FF;
    long t_start, deadline, total, hard_end, touch_t0 = 0;
    static unsigned char last_raw[128];
    struct input prev, cur;
    const char *why = "timeout";

    memset(&prev, 0, sizeof prev);
    memset(&cur, 0, sizeof cur);
    gettimeofday(&t0, NULL);
    for (i = 1; i < argc; i++) {
        const char *a = argv[i], *v = (i + 1 < argc) ? argv[i + 1] : NULL;
        if (!strcmp(a, "--fb") && v) { fb_path = v; i++; }
        else if (!strcmp(a, "--panel") && v) { panel_path = v; i++; }
        else if (!strcmp(a, "--stick") && v) { stick_dir = v; i++; }
        else if (!strcmp(a, "--log") && v) { log_path = v; i++; }
        else if (!strcmp(a, "--hard-cap") && v) { hard_cap = atoi(v); i++; }
        else { usage(); return 0; }
    }
    if (hard_cap < 5 || hard_cap > 60) hard_cap = 30;
    signal(SIGALRM, on_alarm);
    signal(SIGPIPE, SIG_IGN);
    alarm((unsigned)hard_cap);
    logf = fopen(log_path, "a");
    logm("hf-boot draft 2 start, stick %s", stick_dir);
    read_cfg();

    if (fb_open() < 0) { logm("no screen: default without asking"); choice = cfg_default_hf; why = "no screen"; goto chosen; }
    panel_open();

    sel = cfg_default_hf ? 0 : 1;
    total = cfg_timeout * 1000L;
    t_start = now_ms();
    deadline = t_start + total;
    hard_end = t_start + (long)(hard_cap - 3) * 1000L;
    if (hard_end < deadline) hard_end = deadline;
    draw(sel, total, total, 0, NULL);
    while (choice < 0) {
        long now = now_ms(), remain;
        if (!paused && now >= deadline) { choice = cfg_default_hf; why = "timeout"; break; }
        if (now >= hard_end) { choice = cfg_default_hf; why = "no final choice"; break; }
        remain = paused ? hard_end - now : deadline - now;
        if (panel_fd >= 0) {
            unsigned char rec[128];
            struct pollfd pf;
            pf.fd = panel_fd; pf.events = POLLIN; pf.revents = 0;
            if (poll(&pf, 1, 100) > 0 && (pf.revents & (POLLIN | POLLERR | POLLHUP | POLLNVAL))) {
                ssize_t n = read(panel_fd, rec, sizeof rec);
                if (n == 0 || (n < 0 && errno != EAGAIN && errno != EINTR) || (pf.revents & (POLLERR | POLLNVAL))) {
                    logm("panel: read gave %ld (%s): screen-only from now on", (long)n, n < 0 ? strerror(errno) : "end of file");
                    panel_close();
                    continue;
                }
                usleep(10000);   /* if the driver's poll always says ready, do not spin */
                if (n == 128 && have_prev && memcmp(rec, last_raw, 128) == 0) n = -2;   /* same snapshot again: skip */
                if (n == 128) memcpy(last_raw, rec, 128);
                if (n == 128 && parse_record(rec, &cur) == 0) {
                    if (!have_prev) {
                        /* The baseline is the first record after 300 ms, so early all-zero records cannot
                         * make a pad held at power-on look like a new press. */
                        if (now - t_start >= 300) { prev = cur; have_prev = 1; logm("panel: baseline record"); }
                    } else {
                        int p;
                        short d = (short)(cur.enc0 - prev.enc0);
                        for (p = 0; p < 2 && choice < 0; p++)
                            if (pad_down(&cur, p) && !pad_down(&prev, p)) { choice = (p == 0); why = p == 0 ? "PAD 1" : "PAD 2"; }
                        if (choice < 0 && BTN_BACK(&cur) && !BTN_BACK(&prev)) { choice = 0; why = "BACK"; }
                        if (choice < 0 && BTN_ENC_PUSH(&cur) && !BTN_ENC_PUSH(&prev)) { choice = (sel == 0); why = "encoder push"; }
                        if (choice < 0 && d != 0) { sel = !sel; paused = 1; logm("encoder %d: selection %s", d, sel ? "stock" : "henryford"); }
                        if (choice < 0 && cfg_touch) {        /* a tap acts on release, at the last position */
                            if (touching(&cur)) { if (!touch_on) touch_t0 = now; touch_on = 1; last_tx = cur.tx; }
                            else {
                                if (touch_on && now - touch_t0 >= 40) {   /* a real tap, not a one-sample brush */
                                    int left = cfg_touch_invert_x ? (last_tx >= cfg_touch_split) : (last_tx < cfg_touch_split);
                                    logm("tap x=%d -> %s", last_tx, left ? "left" : "right");
                                    choice = left; why = "tap";
                                }
                                touch_on = 0;
                            }
                        }
                        prev = cur;
                    }
                } else if (n == 128) logm("panel: bad record (CRC or type %u)", rec[0]);
            }
        } else {
            usleep(100000);
        }
        if (choice < 0) {
            static long last_draw;
            if (now - last_draw >= 200) { draw(sel, remain, total, paused, NULL); last_draw = now; }
        }
    }
    logm("choice: %s (%s)", choice ? cfg_label : "STOCK 1.60", why);
    draw(choice ? 0 : 1, 0, total, 0, choice ? "STARTING HENRY FORD" : "STARTING STOCK 1.60");
    usleep(400000);

chosen:
    panel_close();
    fb_restore();
    logm("done, exit %d", choice == 1 ? EXIT_HF : 0);
    return choice == 1 ? EXIT_HF : 0;
}
