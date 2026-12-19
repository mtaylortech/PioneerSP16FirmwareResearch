/*
 * hf-stackscan: Henry Ford crash backtrace helper for the SP-16 (firmware 1.60).
 *
 * When the 1.60 app crashes, Pioneer's handler freezes it and starts
 *   /root/pdj/gdbserver localhost:2345 --attach <pid>
 * The 3.0 kernel only lets the tracer read another process's memory, so this
 * tool talks to that gdbserver (GDB remote protocol, read-only packets only:
 * ?, qSupported, qfThreadInfo/qsThreadInfo, Hg, g, m) and prints, per thread:
 * the registers, the crash signal frame if one is on the stack (the real
 * crash PC, LR, SP and fault address), and the likely return addresses found
 * on the stack, each checked against the instruction before it (BL/BLX).
 * It never writes memory or registers and never resumes or kills the app.
 * When it closes the connection, gdbserver 7.2 says "will reopen the
 * connection" and keeps the app stopped, so a person can still attach later.
 *
 * Also reads /proc/<pid>/maps and /proc/<pid>/task/<tid>/stat (PC and SP as
 * the kernel saw them) without any tracing.
 *
 * Build (vetted vendor compiler):
 *   arm-fsl-linux-gnueabi-gcc -static -O2 -march=armv7-a -o hf-stackscan hf-stackscan.c
 *
 * Usage: hf-stackscan [-H host] [-p port] [-s stack_bytes] [-n max_frames]
 *                     [-t seconds] [-P] PID
 *   -P  /proc only (skip gdbserver)
 * Exit: 0 ok, 1 usage, 2 /proc problem, 3 gdbserver not reachable (the /proc
 * part is still printed).
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <errno.h>
#include <signal.h>
#include <dirent.h>
#include <fcntl.h>
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>

#define MAXMAPS 2048
#define MAXTHREADS 256

struct map { unsigned long lo, hi, off; char perms[5]; char path[160]; };
static struct map maps[MAXMAPS];
static int nmaps;

static int sock = -1;
static unsigned pkt_max = 1024;          /* bytes of memory per 'm' request */
static int rsp_packets;
static int verbose;

static void die_alarm(int s) { (void)s; fprintf(stdout, "\n!! time limit reached, output may be partial\n"); fflush(stdout); _exit(4); }

/* ---------------- /proc ---------------- */

static int load_maps(int pid)
{
    char fn[64], line[512];
    FILE *f;
    snprintf(fn, sizeof fn, "/proc/%d/maps", pid);
    f = fopen(fn, "r");
    if (!f) return -1;
    nmaps = 0;
    while (nmaps < MAXMAPS && fgets(line, sizeof line, f)) {
        struct map *m = &maps[nmaps];
        int pos = 0;
        m->path[0] = 0;
        if (sscanf(line, "%lx-%lx %4s %lx %*s %*s %n", &m->lo, &m->hi, m->perms, &m->off, &pos) < 4) continue;
        if (pos > 0) {
            char *p = line + pos;
            size_t l = strcspn(p, "\n");
            if (l >= sizeof m->path) l = sizeof m->path - 1;
            memcpy(m->path, p, l); m->path[l] = 0;
        }
        nmaps++;
    }
    fclose(f);
    return 0;
}

static struct map *find_map(unsigned long a)
{
    int i;
    for (i = 0; i < nmaps; i++) if (a >= maps[i].lo && a < maps[i].hi) return &maps[i];
    return NULL;
}

/* Code = an executable mapping of a file (or the kernel's vdso/sigpage). Old binaries without a
 * GNU_STACK note get executable stacks and heap, so "x" alone is not enough. */
static int is_code(unsigned long a)
{
    struct map *m = find_map(a);
    return m && m->perms[2] == 'x' && (m->path[0] == '/' || !strcmp(m->path, "[vdso]") || !strcmp(m->path, "[sigpage]"));
}

static char exe_path[256];
static unsigned long known_sp[256];
static int nknown_sp;

static const char *base_name(const char *p)
{
    const char *s = strrchr(p, '/');
    return s ? s + 1 : (*p ? p : "?");
}

static void describe(unsigned long a, char *out, size_t n)
{
    struct map *m = find_map(a);
    if (!m) { snprintf(out, n, "(unmapped)"); return; }
    if (exe_path[0] && !strcmp(m->path, exe_path))      /* the app is not position-independent: */
        snprintf(out, n, "%s @0x%lx", base_name(m->path), a);   /* print its link address */
    else
        snprintf(out, n, "%s+0x%lx", base_name(m->path), a - m->lo + m->off);
}

/* PC and SP from /proc/<pid>/task/<tid>/stat (fields 29 kstkesp, 30 kstkeip). */
static int stat_regs(int pid, int tid, unsigned long *pc, unsigned long *sp, char *comm, size_t ncomm, char *state)
{
    char fn[80], buf[1024], *p, *q;
    int fd, n, field;
    unsigned long v;
    snprintf(fn, sizeof fn, "/proc/%d/task/%d/stat", pid, tid);
    fd = open(fn, O_RDONLY);
    if (fd < 0) return -1;
    n = read(fd, buf, sizeof buf - 1);
    close(fd);
    if (n <= 0) return -1;
    buf[n] = 0;
    p = strchr(buf, '(');
    q = strrchr(buf, ')');
    if (!p || !q || q < p) return -1;
    if (comm) { size_t l = (size_t)(q - p - 1); if (l >= ncomm) l = ncomm - 1; memcpy(comm, p + 1, l); comm[l] = 0; }
    p = q + 2;                 /* field 3: state */
    if (state) *state = *p;
    *pc = *sp = 0;
    for (field = 3; *p; field++) {
        v = strtoul(p, NULL, 10);
        if (field == 29) *sp = v;
        if (field == 30) { *pc = v; break; }
        p = strchr(p, ' ');
        if (!p) break;
        p++;
    }
    return 0;
}

static int list_tasks(int pid, int *tids, int max)
{
    char fn[64];
    DIR *d;
    struct dirent *e;
    int n = 0;
    snprintf(fn, sizeof fn, "/proc/%d/task", pid);
    d = opendir(fn);
    if (!d) return 0;
    while ((e = readdir(d)) && n < max) {
        int t = atoi(e->d_name);
        if (t > 0) tids[n++] = t;
    }
    closedir(d);
    return n;
}

/* ---------------- GDB remote protocol (read-only) ---------------- */

static int hexval(int c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static int rd1(void)
{
    unsigned char c;
    int r = (int)recv(sock, &c, 1, 0);
    if (r != 1) return -1;
    return c;
}

static int send_pkt(const char *body)
{
    char buf[512];
    unsigned sum = 0;
    size_t i, l = strlen(body);
    int tries;
    if (l + 5 > sizeof buf) return -1;
    for (i = 0; i < l; i++) sum += (unsigned char)body[i];
    snprintf(buf, sizeof buf, "$%s#%02x", body, sum & 0xff);
    for (tries = 0; tries < 3; tries++) {
        int c;
        if (send(sock, buf, strlen(buf), 0) < 0) return -1;
        do { c = rd1(); } while (c >= 0 && c != '+' && c != '-');
        if (c == '+') { rsp_packets++; return 0; }
        if (c < 0) return -1;
    }
    return -1;
}

/* Reads one reply packet, expands run-length encoding, acks it. */
static int recv_pkt(char *out, size_t max)
{
    int c, c1, c2;
    size_t n = 0;
    unsigned sum = 0;
    for (;;) {
        do { c = rd1(); } while (c >= 0 && c != '$');
        if (c < 0) return -1;
        n = 0; sum = 0;
        for (;;) {
            c = rd1();
            if (c < 0) return -1;
            if (c == '#') break;
            sum += (unsigned)c;
            if (c == '*' && n > 0) {          /* run-length: repeat last char (next-29) times */
                int r = rd1();
                if (r < 0) return -1;
                sum += (unsigned)r;
                r -= 29;
                while (r-- > 0 && n + 1 < max) { out[n] = out[n - 1]; n++; }
                continue;
            }
            if (c == '}') {                   /* escaped byte */
                int e = rd1();
                if (e < 0) return -1;
                sum += (unsigned)e;
                c = e ^ 0x20;
            }
            if (n + 1 < max) out[n++] = (char)c;
        }
        c1 = rd1(); c2 = rd1();
        if (c1 < 0 || c2 < 0) return -1;
        out[n] = 0;
        if (hexval(c1) < 0 || hexval(c2) < 0 || (unsigned)((hexval(c1) << 4) | hexval(c2)) != (sum & 0xff)) {
            send(sock, "-", 1, 0);
            continue;
        }
        send(sock, "+", 1, 0);
        return (int)n;
    }
}

static char rbuf[70000];

static int cmd(const char *body)
{
    if (send_pkt(body) < 0) return -1;
    for (;;) {
        int n = recv_pkt(rbuf, sizeof rbuf);
        if (n < 0) return -1;
        if (n > 0 && rbuf[0] == 'O' && rbuf[1] != 'K') continue;   /* console output, skip */
        return n;
    }
}

static int rsp_connect(const char *host, int port, int tmo)
{
    struct sockaddr_in a;
    struct timeval tv;
    int one = 1;
    sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) return -1;
    tv.tv_sec = tmo; tv.tv_usec = 0;
    setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
    setsockopt(sock, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = htons((unsigned short)port);
    if (inet_aton(host, &a.sin_addr) == 0) return -1;
    if (connect(sock, (struct sockaddr *)&a, sizeof a) < 0) { close(sock); sock = -1; return -1; }
    return 0;
}

/* Memory read through gdbserver. Returns bytes read (may be short at an unreadable page). */
static long rsp_read(unsigned long addr, unsigned char *dst, unsigned long len)
{
    unsigned long done = 0;
    char q[64];
    while (done < len) {
        unsigned long chunk = len - done, i;
        int n;
        if (chunk > pkt_max) chunk = pkt_max;
        snprintf(q, sizeof q, "m%lx,%lx", addr + done, chunk);
        n = cmd(q);
        if (n <= 0 || rbuf[0] == 'E') break;
        for (i = 0; i + 1 < (unsigned long)n && i / 2 < chunk; i += 2) {
            int h = hexval(rbuf[i]), l = hexval(rbuf[i + 1]);
            if (h < 0 || l < 0) return (long)done;
            dst[done++] = (unsigned char)((h << 4) | l);
        }
        if ((unsigned long)n / 2 < chunk) break;
    }
    return (long)done;
}

static unsigned long le32(const unsigned char *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((unsigned long)p[3] << 24); }

static int rsp_read32(unsigned long addr, unsigned long *v)
{
    unsigned char b[4];
    if (rsp_read(addr, b, 4) != 4) return -1;
    *v = le32(b);
    return 0;
}

/* Is the instruction just before return address r a call? */
static const char *call_kind(unsigned long r)
{
    unsigned long w;
    if (r & 1) {                                   /* Thumb return address */
        unsigned long a = (r & ~1UL);
        unsigned hw1, hw2;
        if (a < 4 || rsp_read32(a - 4, &w) < 0) return NULL;
        hw1 = w & 0xffff; hw2 = (w >> 16) & 0xffff;
        if ((hw1 & 0xf800) == 0xf000 && (hw2 & 0xc000) == 0xc000) return "bl";      /* 32-bit BL/BLX */
        if ((hw2 & 0xff87) == 0x4780) return "blx";                                  /* 16-bit BLX Rm */
        return NULL;
    }
    if ((r & 3) || r < 4 || rsp_read32(r - 4, &w) < 0) return NULL;
    if ((w & 0xf0000000UL) != 0xf0000000UL && (w & 0x0f000000UL) == 0x0b000000UL) return "bl";
    if ((w & 0xfe000000UL) == 0xfa000000UL) return "blx";                           /* BLX imm */
    if ((w & 0x0ffffff0UL) == 0x012fff30UL) return "blx";                           /* BLX Rm */
    if ((w & 0x0ffff000UL) == 0x051ff000UL || (w & 0x0e10f000UL) == 0x0410f000UL) return "ldr-pc"; /* ldr pc,[..] after mov lr,pc */
    return NULL;
}

struct regs { unsigned long r[16]; unsigned long cpsr; int have_cpsr; };

static int parse_g(const char *s, int n, struct regs *rg)
{
    int i, j;
    memset(rg, 0, sizeof *rg);
    if (n < 128) return -1;
    for (i = 0; i < 16; i++) {
        unsigned long v = 0;
        for (j = 0; j < 4; j++) {
            int h = hexval(s[i * 8 + j * 2]), l = hexval(s[i * 8 + j * 2 + 1]);
            if (h < 0 || l < 0) return -1;            /* 'x' = unavailable */
            v |= (unsigned long)((h << 4) | l) << (8 * j);
        }
        rg->r[i] = v;
    }
    /* Without a target description: r0-r15, f0-f7 (12 bytes each), fps, cpsr = 336 hex digits,
     * cpsr at 328. With a VFP description the FPA registers have size 0 and cpsr follows pc. */
    if (n >= 136) {
        unsigned long v = 0;
        int at = (n == 336) ? 328 : 128;
        for (j = 0; j < 4; j++) {
            int h = hexval(s[at + j * 2]), l = hexval(s[at + j * 2 + 1]);
            if (h < 0 || l < 0) { v = 0; break; }
            v |= (unsigned long)((h << 4) | l) << (8 * j);
        }
        rg->cpsr = v; rg->have_cpsr = 1;
    }
    return 0;
}

static const char *rname[16] = { "r0","r1","r2","r3","r4","r5","r6","r7","r8","r9","r10","fp","ip","sp","lr","pc" };

static void print_frame(int k, unsigned long a, const char *note)
{
    char d[200];
    describe(a, d, sizeof d);
    printf("    #%-2d 0x%08lx  %-40s %s\n", k, a, d, note ? note : "");
}

/* Scan a stack copy for an ARM signal frame. Two layouts (arch/arm/kernel/signal.c):
 *  rt (handler with SA_SIGINFO): siginfo (128 B), then ucontext; si_signo at +0, uc_link at +132,
 *     uc_mcontext at +148.
 *  classic (plain signal()/sa_handler): ucontext first; uc_flags = 0x5ac3c35a (a marker the
 *     kernel writes; uc_link is left as whatever was on the stack), uc_mcontext at +20. No
 *     siginfo, so no signal number.
 * uc_mcontext = trap_no, error_code, oldmask, r0..r10, fp, ip, sp, lr, pc, cpsr, fault_address. */
struct sigframe { int found, rt; unsigned long at, signo, code, addr, r[16], cpsr, fault, trap, err; };

static int frame_at(const unsigned char *st, unsigned long len, unsigned long o, unsigned long mc, struct sigframe *sf)
{
    unsigned long cpsr, pc, sp;
    int i;
    if (o + mc + 84 > len) return 0;
    cpsr = le32(st + o + mc + 76);
    pc = le32(st + o + mc + 72);
    sp = le32(st + o + mc + 64);
    if ((cpsr & 0x1f) != 0x10 || !find_map(sp)) return 0;
    if (!is_code(pc) && pc != le32(st + o + mc + 80)) return 0;
    sf->trap = le32(st + o + mc); sf->err = le32(st + o + mc + 4);
    for (i = 0; i <= 10; i++) sf->r[i] = le32(st + o + mc + 12 + 4 * i);
    sf->r[11] = le32(st + o + mc + 56); sf->r[12] = le32(st + o + mc + 60);
    sf->r[13] = sp; sf->r[14] = le32(st + o + mc + 68); sf->r[15] = pc;
    sf->cpsr = cpsr; sf->fault = le32(st + o + mc + 80);
    return 1;
}

static void find_sigframe(const unsigned char *st, unsigned long base, unsigned long len, struct sigframe *sf)
{
    unsigned long o;
    memset(sf, 0, sizeof *sf);
    for (o = 0; o + 104 <= len; o += 4) {
        unsigned long w = le32(st + o);
        if (w == 0x5ac3c35aUL && frame_at(st, len, o, 20, sf)) {        /* 3.0 never writes uc_link here */
            sf->found = 1; sf->rt = 0; sf->at = base + o;
            return;
        }
        if ((w == 4 || w == 5 || w == 6 || w == 7 || w == 8 || w == 11) && o + 232 <= len &&
            le32(st + o + 128) == 0 && le32(st + o + 132) == 0 && frame_at(st, len, o, 148, sf)) {
            sf->found = 1; sf->rt = 1; sf->at = base + o; sf->signo = w;
            sf->code = le32(st + o + 8); sf->addr = le32(st + o + 12);
            return;
        }
    }
}

static int scan_frames(unsigned long sp, unsigned long bytes, int maxf, int first_k, unsigned long skip_to)
{
    static unsigned char st[262144];
    struct map *m = find_map(sp);
    unsigned long len, o;
    long got;
    int k = first_k, checked = 0;
    if (!m) { printf("    (sp 0x%08lx is not in any mapping)\n", sp); return k; }
    len = m->hi - sp;
    if (len > bytes) len = bytes;
    if (len > sizeof st) len = sizeof st;
    got = rsp_read(sp, st, len);
    if (got <= 0) { printf("    (stack not readable at 0x%08lx)\n", sp); return k; }
    printf("    stack scan: 0x%08lx..0x%08lx (%ld bytes)\n", sp, sp + (unsigned long)got, got);
    for (o = 0; o + 4 <= (unsigned long)got && k < maxf; o += 4) {
        unsigned long w = le32(st + o);
        const char *kind;
        char note[48];
        if (sp + o < skip_to) continue;
        if (!is_code(w & ~1UL)) continue;
        kind = checked < 400 ? call_kind(w) : NULL;
        checked++;
        if (!kind) continue;
        snprintf(note, sizeof note, "sp+0x%lx after %s", o, kind);
        print_frame(k++, w, note);
    }
    return k;
}

/* The thread that crashed may not be one gdbserver lists (without libthread_db it sees only
 * the main thread), but its stack is in the same address space. Thread stacks are the
 * read-write anonymous mappings that sit right above a no-access guard mapping, plus [stack].
 * Search the top `top` bytes of each for a signal frame. */
static int search_sigframes(unsigned long top, int maxf)
{
    static unsigned char st[262144];
    unsigned long seen[16];
    int i, nseen = 0, regions = 0;
    for (i = 0; i < nmaps + nknown_sp && regions < 160; i++) {
        struct map *m;
        unsigned long lo, len, o;
        long got;
        if (i < nmaps) {             /* the top of every thread stack */
            int is_stack, guarded;
            m = &maps[i];
            is_stack = strcmp(m->path, "[stack]") == 0;
            guarded = i > 0 && maps[i - 1].hi == m->lo && strncmp(maps[i - 1].perms, "---", 3) == 0 && m->path[0] == 0;
            if (strncmp(m->perms, "rw", 2) != 0 || !(is_stack || guarded)) continue;
            len = m->hi - m->lo;
            if (len > top) len = top;
            if (len > sizeof st) len = sizeof st;
            lo = m->hi - len;
        } else {                     /* upward from each SP the kernel reports (3.0 kernels) */
            lo = known_sp[i - nmaps] & ~3UL;
            m = find_map(lo);
            if (!m) continue;
            len = m->hi - lo;
            if (len > top) len = top;
            if (len > sizeof st) len = sizeof st;
            if (lo >= m->hi - top) continue;   /* already covered by the top-of-stack pass */
        }
        regions++;
        got = rsp_read(lo, st, len);
        if (verbose) {
            unsigned long q, hits = 0;
            for (q = 0; q + 4 <= (unsigned long)(got > 0 ? got : 0); q += 4) if (le32(st + q) == 11) hits++;
            unsigned long nz = 0, first = 0;
            for (q = 0; q + 4 <= (unsigned long)(got > 0 ? got : 0); q += 4) if (le32(st + q)) { if (!nz) first = q; nz++; }
            printf("  region 0x%08lx-0x%08lx read %ld of %lu bytes from 0x%08lx, words==11: %lu, nonzero %lu from +0x%lx\n", m->lo, m->hi, got, len, lo, hits, nz, first);
            for (q = 0; q + 232 <= (unsigned long)(got > 0 ? got : 0); q += 4)
                if (le32(st + q) == 11)
                    printf("    @%08lx link %08lx cpsr %08lx pc %08lx sp %08lx\n", lo + q, le32(st + q + 132), le32(st + q + 224), le32(st + q + 220), le32(st + q + 212));
        }
        if (got <= 0) continue;
        for (o = 0; o + 104 <= (unsigned long)got; ) {
            struct sigframe sf;
            int k, dup = 0;
            find_sigframe(st + o, lo + o, (unsigned long)got - o, &sf);
            if (!sf.found) break;
            for (k = 0; k < nseen; k++) if (seen[k] == sf.at) dup = 1;
            if (!dup && nseen < 16) {
                int stale = 0;
                for (k = 0; k < nknown_sp; k++)
                    if (find_map(known_sp[k]) == m && sf.at < known_sp[k]) stale = 1;
                seen[nseen++] = sf.at;
                if (stale) printf("\n(the next frame is below a live thread's stack pointer: probably left over from an earlier, handled signal)");
                if (sf.rt)
                    printf("\n** SIGNAL FRAME (rt) at 0x%08lx (stack 0x%08lx-0x%08lx): signal %lu code %ld si_addr 0x%08lx fault_address 0x%08lx trap %lu err 0x%lx\n",
                           sf.at, m->lo, m->hi, sf.signo, (long)sf.code, sf.addr, sf.fault, sf.trap, sf.err);
                else
                    printf("\n** SIGNAL FRAME (classic) at 0x%08lx (stack 0x%08lx-0x%08lx): fault_address 0x%08lx trap %lu err 0x%lx (trap 14 = data abort: bad memory access)\n",
                           sf.at, m->lo, m->hi, sf.fault, sf.trap, sf.err);
                printf("   registers at the crash:\n");
                for (k = 0; k < 16; k++) printf("    %-3s %08lx%s", rname[k], sf.r[k], (k % 4 == 3) ? "\n" : "");
                printf("    cpsr %08lx (%s)\n", sf.cpsr, (sf.cpsr & 0x20) ? "thumb" : "arm");
                printf("   crash backtrace (frame 0 = crash pc, 1 = lr, then likely return addresses above the crash sp):\n");
                print_frame(0, sf.r[15], "crash pc");
                print_frame(1, sf.r[14], "crash lr");
                scan_frames(sf.r[13], 16384, maxf, 2, 0);
            }
            o = sf.at - lo + 4;
        }
    }
    printf("\nsignal-frame search: %d stack regions, %d frame(s) found\n", regions, nseen);
    return nseen;
}

static void usage(void)
{
    fprintf(stderr, "usage: hf-stackscan [-H host] [-p port] [-s stack_bytes] [-n max_frames] [-t seconds] [-P] PID\n");
}

int main(int argc, char **argv)
{
    const char *host = "127.0.0.1";
    int port = 2345, maxf = 40, tmo = 180, proc_only = 0, opt, pid, i, n;
    unsigned long stack_bytes = 16384;
    int tids[MAXTHREADS], ntids;
    char exe[256];
    ssize_t el;

    while ((opt = getopt(argc, argv, "H:p:s:n:t:Pv")) != -1) {
        switch (opt) {
        case 'H': host = optarg; break;
        case 'p': port = atoi(optarg); break;
        case 's': stack_bytes = strtoul(optarg, NULL, 0); break;
        case 'n': maxf = atoi(optarg); break;
        case 't': tmo = atoi(optarg); break;
        case 'P': proc_only = 1; break;
        case 'v': verbose = 1; break;
        default: usage(); return 1;
        }
    }
    if (optind >= argc) { usage(); return 1; }
    pid = atoi(argv[optind]);
    if (pid <= 0) { usage(); return 1; }
    if (stack_bytes > 262144) stack_bytes = 262144;

    signal(SIGALRM, die_alarm);
    signal(SIGPIPE, SIG_IGN);
    alarm((unsigned)tmo);
    setvbuf(stdout, NULL, _IOLBF, 0);

    printf("hf-stackscan 1 pid=%d\n", pid);
    {
        char fn[64];
        snprintf(fn, sizeof fn, "/proc/%d/exe", pid);
        el = readlink(fn, exe, sizeof exe - 1);
        exe[el > 0 ? el : 0] = 0;
        snprintf(exe_path, sizeof exe_path, "%s", exe);
        printf("exe: %s\n", exe);
    }
    if (load_maps(pid) < 0) { printf("cannot read /proc/%d/maps: %s\n", pid, strerror(errno)); return 2; }

    /* Part 1: /proc view of every thread (no tracing needed). */
    ntids = list_tasks(pid, tids, MAXTHREADS);
    printf("\n== threads from /proc (%d)\n", ntids);
    for (i = 0; i < ntids; i++) {
        unsigned long pc, sp;
        char comm[32] = "", st = '?', d[200];
        if (stat_regs(pid, tids[i], &pc, &sp, comm, sizeof comm, &st) < 0) continue;
        if (sp && nknown_sp < 256) known_sp[nknown_sp++] = sp;
        describe(pc, d, sizeof d);
        printf("  tid %-6d %-16s state %c  pc 0x%08lx %-32s sp 0x%08lx\n", tids[i], comm, st, pc, pc ? d : "", sp);
    }

    if (proc_only) return 0;

    /* Part 2: gdbserver. */
    printf("\n== gdbserver %s:%d\n", host, port);
    if (rsp_connect(host, port, 10) < 0) { printf("not reachable: %s\n", strerror(errno)); return 3; }
    n = cmd("qSupported");
    if (n > 0) {
        char *p = strstr(rbuf, "PacketSize=");
        if (p) {
            unsigned long ps = strtoul(p + 11, NULL, 16);
            if (ps > 64) { ps = (ps - 32) / 2; if (ps < pkt_max) pkt_max = (unsigned)ps; if (ps > 4096) pkt_max = 4096; }
        }
        printf("qSupported: %.120s\n", rbuf);
    }
    n = cmd("?");
    printf("stop reply: %.120s\n", n > 0 ? rbuf : "(none)");

    {
        static char list[8192];
        size_t ll = 0;
        int k;
        list[0] = 0;
        n = cmd("qfThreadInfo");
        while (n > 0 && rbuf[0] == 'm') {
            size_t l = strlen(rbuf + 1);
            if (ll + l + 2 < sizeof list) { if (ll) list[ll++] = ','; memcpy(list + ll, rbuf + 1, l); ll += l; list[ll] = 0; }
            n = cmd("qsThreadInfo");
        }
        ntids = 0;
        {
            char *s = list, *tok;
            while ((tok = strsep(&s, ",")) && ntids < MAXTHREADS) {
                char *dot = strchr(tok, '.');
                long t = strtol(dot ? dot + 1 : (tok[0] == 'p' ? tok + 1 : tok), NULL, 16);
                if (t > 0) tids[ntids++] = (int)t;
            }
        }
        printf("threads via gdbserver: %d\n", ntids);

        for (k = 0; k < ntids; k++) {
            char q[64], comm[32] = "?", st = '?';
            struct regs rg;
            unsigned long dpc, dsp;
            stat_regs(pid, tids[k], &dpc, &dsp, comm, sizeof comm, &st);
            printf("\n-- thread %d (%s)\n", tids[k], comm);
            snprintf(q, sizeof q, "Hg%x", tids[k]);
            n = cmd(q);
            if (n < 0) { printf("    lost connection\n"); break; }
            if (strcmp(rbuf, "OK") != 0) { printf("    gdbserver refused this thread (%.40s)\n", rbuf); continue; }
            n = cmd("g");
            if (n <= 0 || rbuf[0] == 'E' || parse_g(rbuf, n, &rg) < 0) { printf("    registers unavailable (%.40s)\n", n > 0 ? rbuf : ""); continue; }
            for (i = 0; i < 16; i++) printf("    %-3s %08lx%s", rname[i], rg.r[i], (i % 4 == 3) ? "\n" : "");
            if (rg.have_cpsr) printf("    cpsr %08lx (%s)\n", rg.cpsr, (rg.cpsr & 0x20) ? "thumb" : "arm");
            print_frame(0, rg.r[15], "pc");
            print_frame(1, rg.r[14], "lr");

            scan_frames(rg.r[13], stack_bytes, maxf, 2, 0);
        }
    }
    printf("\n== signal frames (the crash itself)\n");
    search_sigframes(131072, maxf);

    /* Threads gdbserver did not list: their stacks, from the SP the kernel reports (3.0 kernels do). */
    {
        int ptids[MAXTHREADS], np = list_tasks(pid, ptids, MAXTHREADS), j, k2, listed;
        for (j = 0; j < np; j++) {
            unsigned long pc, sp;
            char comm[32] = "", st = '?';
            listed = 0;
            for (k2 = 0; k2 < ntids; k2++) if (tids[k2] == ptids[j]) listed = 1;
            if (listed || stat_regs(pid, ptids[j], &pc, &sp, comm, sizeof comm, &st) < 0 || !sp) continue;
            printf("\n-- thread %d (%s), from /proc pc/sp\n", ptids[j], comm);
            print_frame(0, pc, "pc (kernel view)");
            scan_frames(sp, 4096, maxf, 1, 0);
        }
    }
    printf("\n== done (%d packets); closing the connection (gdbserver keeps the app stopped)\n", rsp_packets);
    close(sock);
    return 0;
}
