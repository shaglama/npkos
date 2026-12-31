/* Boots Linux as a library in an ordinary process, gives it one device, and uses the device with
 * Linux's own driver. A PCI device comes through VFIO, a USB device through usb-bridge.c.
 *
 *     driver-test 0000:00:03.0 disk|net [LOGLEVEL]
 *     driver-test /dev/bus/usb/001/002 disk|net [LOGLEVEL]
 *
 * Build it inside LKL's tree, in tools/lkl, after `make`:
 *
 *     gcc -O2 -D_FILE_OFFSET_BITS=64 -Iinclude -o drv driver-test.c usb-bridge.c liblkl.a \
 *         -lpthread -lrt -static
 *
 * The program that comes out contains Linux, so it is under the GPL, version 2. It is a test and is
 * not part of npkos. For comparison, this makes the same test for the driver of the kernel it runs on:
 *
 *     gcc -O2 -DNATIVE -o native driver-test.c -static
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <fcntl.h>
#include <grp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

#ifndef NATIVE
#include <lkl.h>
#include <lkl_host.h>
int usb_bridge(const char *path);
void usb_bridge_report(void);
#else
#include <net/if.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#define LKL_O_RDONLY O_RDONLY
#define LKL_S_IFBLK S_IFBLK
#define LKL_MKDEV makedev
#define LKL_AF_INET AF_INET
#define LKL_SOCK_STREAM SOCK_STREAM
#define lkl_sockaddr_in sockaddr_in
#define lkl_sockaddr sockaddr
#define lkl_s_addr s_addr
#define lkl_sys_open open
#define lkl_sys_read read
#define lkl_sys_close close
#define lkl_sys_mknod mknod
#define lkl_sys_socket socket
#define lkl_sys_connect connect
#define lkl_sys_send send
#define lkl_sys_recv recv
#define lkl_strerror(r) ((r) ? "failed" : "Success")
#define lkl_mount_fs(name) ((void)0)
#define lkl_if_up(index) 0                      /* guest-init has done both */
#define lkl_if_set_ipv4(index, address, mask) 0
static int lkl_ifname_to_ifindex(const char *name) { int i = if_nametoindex(name); return i ? i : -1; }
#endif

static double now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}

/* Reads the first disk from start to end. */
static int disk(void)
{
    static char buffer[1 << 20];
    lkl_mount_fs("proc");
    unsigned major = 0, minor = 0;
    unsigned long long blocks = 0;
    char name[32] = "";
    for (int i = 0; i < 100 && !name[0]; i++) {
        int fd = lkl_sys_open("/proc/partitions", LKL_O_RDONLY, 0);
        long n = lkl_sys_read(fd, buffer, sizeof buffer - 1);
        lkl_sys_close(fd);
        buffer[n > 0 ? n : 0] = 0;
        for (char *l = strtok(buffer, "\n"); l; l = strtok(NULL, "\n"))
            if (sscanf(l, " %u %u %llu %31s", &major, &minor, &blocks, name) == 4) break; else name[0] = 0;
        if (!name[0]) usleep(100000);
    }
    if (!name[0]) { printf("RESULT no disk\n"); return 1; }

    lkl_sys_mknod("/disk", LKL_S_IFBLK | 0600, LKL_MKDEV(major, minor));
    int fd = lkl_sys_open("/disk", LKL_O_RDONLY, 0);
    static char page[1 << 20] __attribute__((aligned(4096)));
    double t = now();
    long total = 0, n, sum = 0;
    while ((n = lkl_sys_read(fd, page, 1 << 20)) > 0) {
        for (long i = 0; i < n; i += 4096) sum += (unsigned char)page[i];
        total += n;
    }
    t = now() - t;
    printf("RESULT disk %s, read %ld MiB in %.2f s, checksum %ld, last read %ld\n",
           name, total >> 20, t, sum, n);
    return 0;
}

/* Sends 2,000 blocks of 4 KiB to an echo service over TCP and compares what comes back. */
static int net(void)
{
    int index = -1;
    for (int i = 0; i < 50 && index < 0; i++) {
        index = lkl_ifname_to_ifindex("eth0");
        if (index < 0) index = lkl_ifname_to_ifindex("usb0");
        if (index < 0) usleep(100000);
    }
    if (index < 0) { printf("RESULT no network card\n"); return 1; }
    printf("up %d\n", lkl_if_up(index));
    printf("address %d\n", lkl_if_set_ipv4(index, inet_addr("10.0.2.15"), 24));

    struct lkl_sockaddr_in to = { .sin_family = LKL_AF_INET, .sin_port = htons(7) };
    to.sin_addr.lkl_s_addr = inet_addr("10.0.2.100");
    long r = -1;
    int s = -1;
    for (int i = 0; i < 40 && r < 0; i++) {
        s = lkl_sys_socket(LKL_AF_INET, LKL_SOCK_STREAM, 0);
        r = lkl_sys_connect(s, (struct lkl_sockaddr *)&to, sizeof to);
        if (r < 0) { lkl_sys_close(s); usleep(250000); }
    }
    printf("connect %ld %s\n", r, lkl_strerror(r));
    if (r < 0) { printf("RESULT no connection\n"); return 1; }

    static char out[4096], in[4096];
    long good = 0;
    double t = now();
    for (int k = 0; k < 2000; k++) {
        memset(out, k, sizeof out);
        lkl_sys_send(s, out, sizeof out, 0);
        long got = 0;
        while (got < (long)sizeof in) {
            long n = lkl_sys_recv(s, in + got, sizeof in - got, 0);
            if (n <= 0) break;
            got += n;
        }
        if (got == sizeof in && !memcmp(in, out, sizeof in)) good++;
    }
    printf("RESULT network, %ld of 2000 blocks came back whole in %.2f s\n", good, now() - t);
    return 0;
}

int main(int argc, char **argv)
{
    long r;
#ifndef NATIVE
    struct rlimit all = { RLIM_INFINITY, RLIM_INFINITY };
    setrlimit(RLIMIT_MEMLOCK, &all);
    if (getuid() == 0 && (setgroups(0, NULL) || setgid(1000) || setuid(1000))) return 9;

    char words[200];
    int at_usb = !strncmp(argv[1], "/dev/", 5);
    snprintf(words, sizeof words, "mem=256M loglevel=%s %s%s", argc > 3 ? argv[3] : "4",
             at_usb ? "" : "lkl_pci=vfio", at_usb ? "" : argv[1]);
    lkl_init(&lkl_host_ops);
    r = lkl_start_kernel(words);
    printf("start %ld, user %d\n", r, getuid());
    if (at_usb && usb_bridge(argv[1])) return 1;
#endif
    r = !strcmp(argv[2], "disk") ? disk() : net();
#ifndef NATIVE
    if (at_usb) usb_bridge_report();
#endif
    fflush(stdout);
    _exit(r);
}
