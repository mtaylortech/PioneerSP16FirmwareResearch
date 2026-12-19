/* Test stand-in for EP085_Main_R: threads plus a crash handler that copies the shape of
 * Pioneer's 1.60 handler (writes /root/pdj/SIGSEGV.txt with a backtrace, pauses as if saving to
 * reserve4, then freezes itself under gdbserver localhost:2345 --attach <pid>).
 * Crashes (NULL write in crash_leaf) when /tmp/crash-now appears. */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <signal.h>
#include <pthread.h>
#include <execinfo.h>
#include <sys/syscall.h>

static void handler(int sig)
{
    void *bt[64];
    int n, i;
    char cmd[128];
    FILE *f = fopen("/root/pdj/SIGSEGV.txt", "w");
    if (f) {
        fprintf(f, "received SIG%d\n<< backtrace >>\n<< PID[%d] TID[%ld] THREAD[%s] >>\n", sig, getpid(), (long)syscall(SYS_gettid), "worker");
        n = backtrace(bt, 64);
        for (i = 0; i < n; i++) fprintf(f, "  [%d] %p\n", i, bt[i]);
        fclose(f);
    }
    sleep(2);                                   /* stands in for the reserve4 copy */
    snprintf(cmd, sizeof cmd, "/root/pdj/gdbserver localhost:2345 --attach %d", getpid());
    system(cmd);
    _exit(1);
}

__attribute__((noinline)) void crash_leaf(volatile int *p) { *p = 0x1234; }
__attribute__((noinline)) void crash_mid(int k) { volatile int *p = 0; if (k > 0) crash_leaf(p); __asm__ volatile("" ::: "memory"); }
__attribute__((noinline)) void crash_top(void) { crash_mid(3); __asm__ volatile("" ::: "memory"); }

static void *idle(void *a) { (void)a; for (;;) pause(); return NULL; }
static void *worker(void *a)
{
    (void)a;
    for (;;) {
        if (access("/tmp/crash-now", F_OK) == 0) { unlink("/tmp/crash-now"); crash_top(); }
        usleep(100000);
    }
    return NULL;
}

int main(void)
{
    pthread_t t;
    int i;
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = handler;
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);
    for (i = 0; i < 3; i++) pthread_create(&t, NULL, idle, NULL);
    pthread_create(&t, NULL, worker, NULL);
    for (;;) pause();
}
