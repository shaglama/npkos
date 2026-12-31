/* Gives one USB device to the Linux inside of this process.
 *
 * Linux has a driver for USB devices that are plugged into another computer, vhci_hcd. This file is
 * that other computer. It speaks the protocol (docs.kernel.org/usb/usbip_protocol.html) over a
 * socket pair inside of the library, and passes every transfer on through /dev/bus/usb. So Linux
 * stays unchanged, and the device's real controller stays with the kernel outside.
 *
 * Transfers at a fixed rate (isochronous) are missing here. driver-test.c says how to build it, and
 * what is said there about the license holds here, too.
 */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/usbdevice_fs.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include <lkl.h>
#include <lkl_host.h>

/* The header of every message, 48 bytes, in network byte order. */
struct message {
    uint32_t command, number, device, in, endpoint;
    union {
        struct { uint32_t flags, length, frame, packets, interval; uint8_t setup[8]; } submit;
        struct { int32_t status; uint32_t length, frame, packets, errors, zero[2]; } answer;
        struct { uint32_t number, zero[6]; } unlink;
    };
};
_Static_assert(sizeof(struct message) == 48, "the protocol's header has 48 bytes");

enum { SUBMIT = 1, UNLINK = 2, SUBMITTED = 3, UNLINKED = 4 };

struct request {
    struct request *next;
    uint32_t number, unlink;            /* unlink: the number of the message that cancelled it */
    int in, control;
    unsigned char *buffer;
    struct usbdevfs_urb urb;            /* has a list without a length at its end */
};

static int usb, outer;                  /* the device outside, our end of the socket inside */
static struct request *waiting;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER, writing = PTHREAD_MUTEX_INITIALIZER;
static unsigned char kind[256];         /* the kind of transfer for each endpoint's address */
static unsigned char interfaces[32];
static int interface_count;
static long transfers, cancelled, bytes;

static int read_all(void *to, size_t n)
{
    for (size_t got = 0; got < n;) {
        long r = lkl_sys_read(outer, (char *)to + got, n - got);
        if (r <= 0) return -1;
        got += r;
    }
    return 0;
}

static void send_message(struct message *m, const void *data, size_t n)
{
    pthread_mutex_lock(&writing);
    lkl_sys_write(outer, (const char *)m, sizeof *m);
    for (size_t sent = 0; sent < n;) {
        long r = lkl_sys_write(outer, (const char *)data + sent, n - sent);
        if (r <= 0) break;
        sent += r;
    }
    pthread_mutex_unlock(&writing);
}

static void answer(uint32_t number, int status, const void *data, size_t length, int in)
{
    struct message m = { .command = htonl(SUBMITTED), .number = htonl(number) };
    m.answer.status = htonl(status);
    m.answer.length = htonl(length);
    m.answer.packets = 0xffffffff;
    send_message(&m, data, in ? length : 0);
}

/* The device's own descriptors: which endpoint does what, and which interfaces there are. */
static void read_descriptors(void)
{
    unsigned char d[4096];
    ssize_t n = pread(usb, d, sizeof d, 0);
    interface_count = 0;
    for (ssize_t i = 0; i + 2 <= n && d[i] >= 2 && i + d[i] <= n; i += d[i]) {
        if (d[i + 1] == 5 && d[i] >= 7) kind[d[i + 2]] = d[i + 3] & 3;
        if (d[i + 1] == 4 && d[i] >= 9 && d[i + 3] == 0 && interface_count < 32)
            interfaces[interface_count++] = d[i + 2];
    }
}

static void claim(int on)
{
    for (int i = 0; i < interface_count; i++) {
        unsigned int number = interfaces[i];
        if (on) {
            struct usbdevfs_ioctl off = { .ifno = number, .ioctl_code = USBDEVFS_DISCONNECT };
            ioctl(usb, USBDEVFS_IOCTL, &off);
            if (ioctl(usb, USBDEVFS_CLAIMINTERFACE, &number)) perror("claim");
        } else ioctl(usb, USBDEVFS_RELEASEINTERFACE, &number);
    }
}

/* Three requests change what the kernel outside knows about the device, so it has calls for them. */
static int special(const uint8_t *s, int *status)
{
    unsigned value = s[2] | s[3] << 8, index = s[4] | s[5] << 8;
    int r;
    if (s[0] == 0x00 && s[1] == 9) {                                /* SET_CONFIGURATION */
        claim(0);
        r = ioctl(usb, USBDEVFS_SETCONFIGURATION, &value);
        claim(1);
    } else if (s[0] == 0x01 && s[1] == 11) {                        /* SET_INTERFACE */
        struct usbdevfs_setinterface set = { .interface = index, .altsetting = value };
        r = ioctl(usb, USBDEVFS_SETINTERFACE, &set);
    } else if (s[0] == 0x02 && s[1] == 1 && value == 0) {           /* CLEAR_FEATURE, halt */
        r = ioctl(usb, USBDEVFS_CLEAR_HALT, &index);
    } else return 0;
    *status = r < 0 ? -errno : 0;
    return 1;
}

static void submit(struct message *m)
{
    uint32_t length = ntohl(m->submit.length), flags = ntohl(m->submit.flags);
    struct request *r = calloc(1, sizeof *r);
    r->number = ntohl(m->number);
    r->in = ntohl(m->in) == 1;
    int endpoint = ntohl(m->endpoint) & 15;
    r->control = endpoint == 0;
    r->buffer = calloc(1, length + 8);
    if (r->control) memcpy(r->buffer, m->submit.setup, 8);
    unsigned char *data = r->buffer + (r->control ? 8 : 0);
    if (!r->in && length && read_all(data, length)) return;

    int status;
    if (r->control && special(m->submit.setup, &status)) {
        answer(r->number, status, NULL, 0, r->in);
        free(r->buffer); free(r);
        return;
    }
    int address = endpoint | (r->in ? 0x80 : 0);
    r->urb.type = r->control ? USBDEVFS_URB_TYPE_CONTROL
                : kind[address] == 3 ? USBDEVFS_URB_TYPE_INTERRUPT : USBDEVFS_URB_TYPE_BULK;
    r->urb.endpoint = r->control ? 0 : address;
    r->urb.flags = (flags & 1 && r->in ? USBDEVFS_URB_SHORT_NOT_OK : 0)
                 | (flags & 0x40 && !r->in ? USBDEVFS_URB_ZERO_PACKET : 0);
    r->urb.buffer = r->buffer;
    r->urb.buffer_length = length + (r->control ? 8 : 0);
    r->urb.usercontext = r;

    pthread_mutex_lock(&lock);
    int bad = !r->control && kind[address] == 1 ? EINVAL : ioctl(usb, USBDEVFS_SUBMITURB, &r->urb) ? errno : 0;
    if (!bad) { r->next = waiting; waiting = r; transfers++; }
    pthread_mutex_unlock(&lock);
    if (bad) {
        printf("transfer on endpoint %02x refused: %s\n", address, strerror(bad));
        answer(r->number, -bad, NULL, 0, r->in);
        free(r->buffer); free(r);
    }
}

/* A cancelled transfer gets one answer, not two: either it was still on its way, and only the
 * cancellation is answered, or it had ended, and the cancellation is answered with 0. */
static void unlink_request(struct message *m)
{
    uint32_t which = ntohl(m->unlink.number);
    pthread_mutex_lock(&lock);
    struct request *r = waiting;
    while (r && r->number != which) r = r->next;
    if (r && ioctl(usb, USBDEVFS_DISCARDURB, &r->urb) == 0) { r->unlink = ntohl(m->number); cancelled++; }
    else r = NULL;
    pthread_mutex_unlock(&lock);
    if (r) return;                                                  /* from_device() answers */
    struct message a = { .command = htonl(UNLINKED), .number = m->number };
    send_message(&a, NULL, 0);
}

static void *from_linux(void *none)
{
    struct message m;
    while (!read_all(&m, sizeof m)) {
        if (ntohl(m.command) == SUBMIT) submit(&m);
        else if (ntohl(m.command) == UNLINK) unlink_request(&m);
        else { printf("message %u?\n", ntohl(m.command)); break; }
    }
    return none;
}

static void *from_device(void *none)
{
    struct usbdevfs_urb *urb;
    for (;;) {
        if (ioctl(usb, USBDEVFS_REAPURB, &urb)) {
            if (errno == EINTR) continue;
            printf("the device is gone: %s\n", strerror(errno));
            return none;
        }
        struct request *r = urb->usercontext;
        pthread_mutex_lock(&lock);
        for (struct request **p = &waiting; *p; p = &(*p)->next)
            if (*p == r) { *p = r->next; break; }
        uint32_t unlink = r->unlink;
        bytes += urb->actual_length;
        pthread_mutex_unlock(&lock);
        if (unlink) {
            struct message a = { .command = htonl(UNLINKED), .number = htonl(unlink) };
            a.answer.status = htonl(-ECONNRESET);
            send_message(&a, NULL, 0);
        } else answer(r->number, urb->status, r->buffer + (r->control ? 8 : 0), urb->actual_length, r->in);
        free(r->buffer); free(r);
    }
}

void usb_bridge_report(void)
{
    printf("bridge: %ld transfers, %ld cancelled, %ld KiB\n", transfers, cancelled, bytes >> 10);
}

/* PATH is /dev/bus/usb/BUS/DEVICE. Returns 0 once Linux has the device. */
int usb_bridge(const char *path)
{
    if ((usb = open(path, O_RDWR)) < 0) { perror(path); return -1; }
    read_descriptors();
    claim(1);
    int speed = ioctl(usb, USBDEVFS_GET_SPEED);

    int ends[2];
    long r = lkl_sys_socketpair(LKL_AF_UNIX, LKL_SOCK_STREAM, 0, ends);
    if (r < 0) { printf("no socket: %s\n", lkl_strerror(r)); return -1; }
    outer = ends[1];
    pthread_t thread;
    pthread_create(&thread, NULL, from_linux, NULL);
    pthread_create(&thread, NULL, from_device, NULL);

    lkl_mount_fs("sysfs");
    int port = speed >= 5 ? 8 : 0;      /* the first 8 ports are for USB 2, the next 8 for USB 3 */
    char line[64];
    int n = snprintf(line, sizeof line, "%d %d %u %d", port, ends[0], 1u << 16 | 2, speed);
    int attach = lkl_sys_open("/sysfs/devices/platform/vhci_hcd.0/attach", LKL_O_WRONLY, 0);
    r = attach < 0 ? attach : lkl_sys_write(attach, line, n);
    printf("attach at speed %d: %ld %s\n", speed, r, r < 0 ? lkl_strerror(r) : "");
    return r < 0 ? -1 : 0;
}
