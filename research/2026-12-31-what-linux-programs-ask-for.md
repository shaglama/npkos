# What Linux programs ask for

**Question.** Linux on x86-64 has 385 system calls. Which of them do ordinary programs need, and in which order do they become useful?

**Answer.** 32 everyday programs, from a static "hello" to Chrome, make 172 different calls between them. Ten are enough for the first program, 41 for a shell, 69 for the usual command line tools. The rest arrives a few at a time.

Tried on 2026-12-31 on Ubuntu with Linux 7.0, glibc and strace. [`trace.sh`](linux-programs/trace.sh) runs the programs (30 seconds), [`count.py`](linux-programs/count.py) counts, and [`calls.tsv`](linux-programs/calls.tsv) has the result.

## System calls, one program after the other

| | Program | Calls | New ones |
| --: | :--- | --: | :--- |
| 1 | static Nitpick "hello" | 10 | arch_prctl execve exit_group fcntl getpid mmap mprotect rt_sigaction sigaltstack write |
| 2 | static C "hello" with glibc | 14 | brk fstat getrandom ioctl prlimit64 readlinkat rseq set_robust_list set_tid_address |
| 3 | the same, linked dynamically | 20 | access close munmap openat pread64 read |
| 4 | busybox `sh` with a pipe and files | 41 | clock_nanosleep clone dup2 getdents64 getgid getppid getuid lseek newfstatat pipe2 prctl readlink rt_sigprocmask rt_sigreturn sendfile setgid setuid uname unlink wait4 |
| 5 | bash with a loop and a pipe | 53 | chdir clone3 exit futex getegid geteuid getpgrp getresgid getresuid gettid madvise poll sched_getaffinity sched_yield statfs statx |
| 6 | 20 of the coreutils, `ps` | 69 | chmod connect copy_file_range dup faccessat2 fadvise64 getcwd getgroups listxattr mkdir renameat2 rmdir socket splice symlink umask unlinkat utimensat vfork |
| 7 | the Nitpick compiler | 17 | clock_gettime |
| 8 | gcc | 36 | getrusage sysinfo |
| 9 | Python with threads and a child | 45 | close_range epoll_create1 open |
| 10 | `git clone` of a local repository | 51 | link rename |
| 11 | Perl | 33 | |
| 12 | curl, without a server | 33 | eventfd2 getsockname getsockopt setsockopt |
| 13 | Node.js | 48 | capget epoll_pwait io_uring_enter io_uring_setup |
| 14 | gdb, running a program | 55 | personality ptrace setfsgid setfsuid setpgid |
| 15 | tar, find, awk, sort | 61 | creat fchdir fstatfs mkdirat mremap openat2 |
| 16 | ps, top, free, lscpu, vmstat | 48 | dup3 |
| 17 | ip, ss, ping | 53 | bind capset getxattr recvmsg sendmsg sendto setitimer |
| 18 | ssh-keygen, ssh | 44 | |
| 19 | rsync | 48 | fchmod kill renameat socketpair |
| 20 | make, CMake | 68 | epoll_ctl mknodat pselect6 writev |
| 21 | bubblewrap: a sandbox | 55 | mount pivot_root recvfrom signalfd4 umount2 unshare |
| 22 | strace | 34 | |
| 23 | less and man on a pseudoterminal | 60 | fdatasync flock fsync seccomp setsid |
| 24 | apt, dpkg | 51 | msync |
| 25 | mkfs.ext4, e2fsck, lsblk, dd | 58 | fallocate ftruncate pwrite64 |
| 26 | xz, zstd, gzip, openssl | 55 | fchown landlock_create_ruleset landlock_restrict_self |
| 27 | llc, llvm-mc, ld.lld | 40 | |
| 28 | QEMU with KVM | 49 | memfd_create ppoll readv tgkill |
| 29 | Xvfb | 64 | epoll_wait listen setresuid |
| 30 | dbus-daemon | 60 | epoll_pwait2 inotify_add_watch inotify_init1 lsm_get_self_attr pidfd_open timerfd_create timerfd_settime |
| 31 | pipewire, without a session | 59 | sched_get_priority_max sched_get_priority_min sched_getparam sched_getscheduler sched_setscheduler setpriority |
| 32 | Chrome without a window: one page | 116 | chroot getpriority inotify_init lstat pkey_alloc pkey_mprotect recvmmsg restart_syscall shutdown stat waitid |

"Not used here" doesn't mean "not needed". Simple calls such as `pause`, `alarm` or `accept4` are missing only because none of these programs happened to make them. The table gives an order, not a limit.

## More than system calls

- **`ioctl`** has 88 different requests in these traces, and 56 of them are QEMU's for `/dev/kvm`. The other 32:
  - terminals: `TCGETS2`, `TCSETS2`, `TCSETSW2`, `TCSBRK`, `TIOCGWINSZ`, `TIOCGPGRP`, `TIOCSCTTY`, `TIOCGPTN`, `TIOCGPTPEER`, `TIOCSPTLCK`. glibc already uses `TCGETS2`, not only the old `TCGETS`;
  - disks: `BLKGETSIZE`, `BLKGETSIZE64`, `BLKSSZGET`, `BLKPBSZGET`, `BLKROGET`, `FDGETPRM`;
  - files: `FIOCLEX`, `FIONBIO`, `FICLONE` (strace calls it `BTRFS_IOC_CLONE`), `FS_IOC_FIEMAP`, `F2FS_IOC_GET_FEATURES`;
  - the network: `SIOCGIFNAME`, `SIOCGIFINDEX`, `SIOCETHTOOL`, `SIOCGIWNAME`, `SIOCGIWESSID`;
  - graphics: `DRM_IOCTL_VERSION`, `DRM_IOCTL_GET_CAP`, one request of a driver, `UDMABUF_CREATE`, `DMA_BUF_IOCTL_EXPORT_SYNC_FILE`.
- **Sockets**: Unix stream, datagram and seqpacket; TCP and UDP over IPv4 and IPv6; ping sockets (`SOCK_DGRAM` with `IPPROTO_ICMP`); netlink for routes, socket diagnosis and device events.
- **`/proc`**: `self/exe`, `self/maps`, `self/fd`, `self/status`, `self/task`, `self/mountinfo`, `self/cgroup`, `PID/{stat,statm,status,cmdline,cgroup,oom_score_adj}`, `filesystems`, `meminfo`, `stat`, `cpuinfo`, `uptime`, `loadavg`, `mounts`, `vmstat`, `tty/drivers`, and under `sys`: `kernel/{pid_max,osrelease,cap_last_cap,overflowuid,random/boot_id}`, `vm/{overcommit_memory,max_map_count}`, `crypto/fips_enabled`, `fs/inotify/max_user_watches`, `user/max_user_namespaces`.
- **`/sys`**: `devices/system/cpu/{online,possible,present}`, `devices/system/node`, `dev/block`, `dev/char`, `block`, `class/{dmi,power_supply}`, `fs/cgroup` with `cgroup.controllers`, `cpu.max`, `memory.max` and `memory.high`, and for graphics the PCI device's `vendor`, `device`, `subsystem_vendor`, `subsystem_device`, `uevent` and `subsystem`.
- **`/dev`**: `null`, `zero`, `urandom`, `tty`, `ptmx`, `pts/N`, `shm`, `fd/N`, `kvm`, `fuse`, `dri/cardN`, `dri/renderDN`, `udmabuf`, `loop-control`, `snd/controlC0`.

Programs also ask for many files that don't exist, and expect `ENOENT`.

## What this means for the plan

- The first program needs little. The shell is the first big step: `clone`, `execve`, `wait4`, pipes, signals and directories at once.
- A call that isn't there must answer `ENOSYS`, and must be logged. Many programs try a new call first and fall back to an old one, `io_uring` and Landlock among them.
- Files in `/proc` are part of the interface as much as the calls are. Of the 32 programs, 15 open `/proc/filesystems`, 14 use `/proc/self/exe`, 11 read `/proc/self/maps`, 6 `/proc/meminfo` and 5 `/proc/cpuinfo`.
