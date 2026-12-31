# M14: Containers and systemd

Namespaces, control groups and the filters that keep programs in. Containers use them, but so do systemd, browsers and Flatpak.

**Ends with**: Debian boots with systemd as process 1, without failed units; `podman run` and `docker run` work; Chrome's sandbox reports that all of its layers are active.

**Read first**: `namespaces(7)` and the page of each kind, `cgroups(7)`, and Linux's [document on control groups, version 2](https://docs.kernel.org/admin-guide/cgroup-v2.html). Earlier cards prepared this: numbers belong to a `PidSpace` ([M6.1](06-processes.md)), rights are asked with a user namespace ([M6.12](06-processes.md)), mounts have a namespace ([M7.22](07-files.md)), and the network is a `NetSpace` ([M11.1](11-network.md)).

### M14.1 Namespaces

**After** M7.23

**Files** `src/kernel/namespaces.npk`, `src/linux/calls_namespaces.npk`, `src/files/proc/ns.npk`, `tests/linux/namespaces.c`

**Read** `namespaces(7)`, `unshare(2)`, `setns(2)`, `ioctl_nsfs(2)`

**Do** `Namespaces` is one published value per process with eight members. `clone`, `unshare` and `setns` replace it. `/proc/PID/ns/*` are links to files that keep a namespace alive, also by a mount. `ioctl`s on them: the owner, the parent, the kind; `listns`.

The simple kinds with this card: UTS (names), IPC (M7.27 is ready for it), time (offsets for the two clocks, taken over by children), control groups (the root that one sees), and mounts.

`setns` with a descriptor of a process changes several at once.

**Done when** the tests agree with Linux for each kind; `unshare`, `nsenter` and `lsns` work.

**Must catch** a namespace that lives on because its own file is mounted inside of it.

**State** open

### M14.2 Numbers of their own

**After** M14.1

**Files** `src/kernel/numbers.npk`, `tests/linux/pid_namespace.c`

**Read** `pid_namespaces(7)`

**Do** Up to 32 levels. A process has a number in its own and in each outer namespace, and each call answers with those of the caller. The first process inside is its process 1: it adopts orphans, gets only signals that it handles from inside, but `SIGKILL` from outside, and when it ends, everybody inside is killed. `unshare` concerns only children. `/proc` shows the namespace of its mount.

**Done when** the tests agree with Linux, among them numbers in `SCM_CREDENTIALS`, `si_pid`, `F_GETLK` and `fcntl` owners.

**Must catch** a number of the outside that is visible inside: it must be 0.

**State** open

### M14.3 Users of their own

**After** M14.2

**Files** `src/kernel/{credentials,user_namespace}.npk`, `src/files/{rights,mounts}.npk`, `tests/linux/user_namespace.c`

**Read** `user_namespaces(7)`, `mount_setattr(2)` for mounts with translation

**Do** Anybody can make one and has all rights inside of it, and nothing more outside. The maps `uid_map` and `gid_map` with up to 340 lines, written once, with the rules for `setgroups`. Each object belongs to a namespace, and each check names it. Unknown users are 65,534.

This turns code that only root could reach before into code that everybody can reach. So go through every `allowed()` in the kernel and decide which namespace counts; make a table, and review it twice. Which file systems a user may mount: tmpfs, `proc`, `sys` under conditions, `devpts`, `mqueue`, overlay, FUSE, `bpf` not.

Mounts that translate users (`MOUNT_ATTR_IDMAP`) for tmpfs, ext4, overlay, FAT.

**Done when** the tests agree; `bwrap`, rootless `podman` and Chrome's sandbox make theirs; the table is in `docs/`.

**Must catch** a device node made inside that opens a real device.

**State** open

### M14.4 Networks of their own

**After** M14.1, M11.14, M11.15

**Files** `src/net/space.npk`, `tests/linux/net_namespace.c`

**Read** `network_namespaces(7)`

**Do** Each has its own interfaces, addresses, routes, tables of the firewall, ports, abstract Unix names, settings and `/proc/net`. It starts with only `lo`, which is down. Interfaces move between them (`IFLA_NET_NS_FD`), virtual ones die with it, and real ones go back. Numbers for other namespaces in netlink.

The end of a namespace takes time: sockets, timers, connections. It runs as a job.

**Done when** 1,000 namespaces with `veth` pairs come and go without a leak; `ip netns` works.

**Must catch** a packet on its way that keeps a namespace alive, or outlives it.

**State** open

### M14.5 Control groups

**After** M14.1, M6.17

**Files** `src/kernel/groups/{tree,core}.npk`, `src/files/cgroup.npk`, `tests/linux/cgroup.c`

**Read** the [document](https://docs.kernel.org/admin-guide/cgroup-v2.html), "Core Interface Files"

**Do** Version 2 only; version 1 is refused, as systemd does by now. A tree of groups in a file system of the kind of `/sys`: `cgroup.procs`, `cgroup.threads`, `type`, `controllers`, `subtree_control`, `events` (with `poll` and `inotify`), `max.depth`, `max.descendants`, `stat`, `freeze`, `kill`. Moving processes, the rule "no processes in inner nodes", threaded groups, giving a part of the tree to a user, `nsdelegate`, `CLONE_INTO_CGROUP`, extended attributes.

A controller is a trait: a state for each group, and calls for "made", "gone", "a thread comes", "a thread goes". Counting must be cheap: per processor, added up when somebody asks.

**Done when** systemd's own test program for groups passes; freezing 100 busy processes takes less than 100 ms, and `cgroup.kill` leaves none of a group that forks as fast as it can.

**Must catch** a process that forks while it is moved: the child must land in the new group.

**State** open

### M14.6 Shares of processors, processes and disks

**After** M14.5, M10.1

**Files** `src/kernel/groups/{processor,sets,processes,disks}.npk`, `src/kernel/fair.npk`

**Do** `cpu`: weights as levels in the fair scheduler, or as a flat product of weights (decide by measurement), `cpu.max` with a quota for each period, `cpu.idle`, `cpu.stat`, `uclamp` stored. `cpuset`: processors and memory nodes, partitions. `pids`: a limit, `EAGAIN`. `io`: `io.max` with a bucket per disk, `io.weight` as a fair share, `io.stat`; writes of the cache count for who made them. `misc`, `hugetlb`.

**Done when** two groups with weights 100 and 300 share 4 processors 1 to 3 within 3%; a quota of 20% is kept to within 1%; a group limited to 10 MB/s stays below it, also for writes through the cache.

**Must catch** a quota that isn't refilled for a group that sleeps at the end of a period.

**State** open

### M14.7 Shares of memory

**After** M14.5, M10.2

**Files** `src/kernel/groups/memory.npk`, `src/kernel/{reclaim,out_of_memory}.npk`

**Do** Each frame of a program, the cache, tmpfs, page tables, stacks, sockets and large kernel objects count for a group. That is a number in the frame's record. `memory.current`, `peak`, `max`, `high` (slows down), `low` and `min` (protection), `swap.*`, `events`, `stat`, `oom.group`, `reclaim`, `zswap.*` absent. Beyond the limit, pages of this group are reclaimed; if that isn't enough, a process of this group is killed.

The generations of M10.2 exist per group, so that one group's pressure doesn't push out another's pages.

**Done when** a build limited to 512 MiB runs in 512 MiB and leaves the page cache of others alone; `memory.current` is 0 after everything has ended.

**Must catch** a group that is deleted while pages of the cache still count for it.

**State** open

### M14.8 Pressure

**After** M14.7

**Files** `src/kernel/pressure.npk`, `tests/linux/pressure.c`

**Read** Linux's [document on pressure stall information](https://docs.kernel.org/accounting/psi.html)

**Do** For processors, memory and disks: how much of the time some or all threads were waiting for them, over 10, 60 and 300 seconds, in `/proc/pressure` and in each group; triggers with `poll`. `systemd-oomd` and Android's killer of processes need it. The state changes at each switch, so this must cost only a few cycles.

**Done when** the numbers agree with Linux's under the same load to within 10%; a trigger fires.

**Must catch** a thread that ends while it waits, and counts as waiting forever.

**State** open

### M14.9 Landlock

**After** M7.8

**Files** `src/kernel/landlock.npk`, `src/linux/calls_landlock.npk`, `tests/linux/landlock.c`

**Read** `landlock(7)`, Linux's [document](https://docs.kernel.org/userspace-api/landlock.html)

**Do** A program limits itself: rules for folders with 16 kinds of access, for TCP ports, and scopes for signals and abstract sockets. Layers add up, up to 16, and are taken over by children. The version of the interface that npkos answers with must be true: begin with 1, and raise it with each part.

It sits at the same places in the common code that rights use, and is asked after them.

**Done when** the tests from Linux's `selftests` run on Linux and npkos with the same result (they are test programs, not part of npkos); `xz`, which uses it, works.

**Must catch** a rename that carries a file into a folder with more rights.

**State** open

### M14.10 Extended BPF, interpreted

**After** M14.6, M11.17

**Files** `src/formats/bpf/{instructions,checker}.npk`, `src/kernel/bpf/{machine,maps,programs}.npk`, `src/linux/calls_bpf.npk`, `tests/host/bpf.npk`

**Read** [RFC 9669](https://www.rfc-editor.org/rfc/rfc9669), the instruction set; `bpf(2)`

**Do** Small programs that run in the kernel. systemd and `runc` use them to limit devices (`BPF_PROG_TYPE_CGROUP_DEVICE`), network and binds. Only these kinds at first: groups' devices, sockets, `sockopt`, `sysctl`, and socket filters. Maps: arrays, hashes, longest match, per processor.

A checker walks all paths and knows for each register: a number with its range, a pointer into the context, a map or the stack with its bounds. Everything it can't prove is refused; loops only with a visible limit. **The interpreter checks every access again.** It is slower, and it means that a mistake in the checker isn't a hole in the kernel, which it often was in Linux. No compiler to machine code ([D19](../decisions.md#d19-classic-bpf-early-extended-bpf-late)).

Tracing and `bpftrace` would need Linux's inner structures (BTF), which npkos doesn't have. Refuse those kinds with `EINVAL`.

**Done when** the programs of systemd, `runc` and `crun` are accepted and do what they should; the host test runs 1,000,000 random accepted programs without a wrong access.

**Must catch** a range that the checker gets wrong for 32-bit operations: the interpreter must stop it.

**State** open

### M14.11 Keys

**After** M14.3

**Files** `src/kernel/keys.npk`, `src/linux/calls_keys.npk`, `tests/linux/keys.c`

**Read** `keyrings(7)`, `keyctl(2)`

**Do** Rings of keys for thread, process, session, user and user session, with rights, quotas, times, and the kinds `user`, `logon`, `keyring`, `big_key`. `add_key`, `request_key` (with its helper program), and the 30 or so commands of `keyctl`. systemd, `cryptsetup`, Kerberos and `runc` use them.

**Done when** the suite of `keyutils` passes with a list.

**Must catch** a ring that contains itself through another one: `EDEADLK`.

**State** open

### M14.12 systemd

**After** M14.8, M14.10, M14.11, M10.6, M11.13, M9.14

**Files** `tests/suites/systemd/`, `tests/rootfs/debian-systemd.toml`

**Do** Boot Debian with systemd from the disk. Go through each failed unit and each warning in the journal and find its reason with the comparison of traces. `systemctl`, `journalctl`, `logind`, `networkd`, `resolved`, `timesyncd`, `tmpfiles`, `udevd`, timers, sockets, user sessions, `systemd-nspawn`, `systemd-run` with every option for protection (`ProtectSystem`, `PrivateDevices`, `RestrictNamespaces`, …).

`systemd-analyze` measures the time to boot against Linux.

**Done when** `systemctl is-system-running` answers `running`, a hundred times in a row; systemd's test suite has a list; Fedora boots, too.

**Must catch** a unit that says it is protected when the kernel ignored the option.

**State** open

### M14.13 Containers

**After** M14.4, M14.12, M10.9

**Files** `tests/suites/containers/`

**Do** `bwrap`, `runc`, `crun`, `podman` with and without root, `docker`, `buildah`, and Kubernetes in one node (`k3s`). The conformance tests of the Open Container Initiative's `runtime-tools`. Networks with `netavark`, `pasta`, `slirp4netns`. Checkpoints (`criu`) aren't planned.

A page for users: what works, and what doesn't.

**Done when** the suites have their lists; 200 containers run at once; an image is built and pushed to a registry in another container.

**Must catch** a container that sees a file of the host through `/proc/self/exe`.

**State** open

### M14.14 The sandboxes of browsers and apps

**After** M14.13, M14.9

**Files** `tests/suites/sandbox/`

**Do** Chrome's (`chrome://sandbox` or its test programs), Firefox's, Flatpak, Snap as far as it goes without AppArmor. They combine user namespaces, `chroot`, `seccomp` with notifications, and `ptrace` rules in unusual ways.

Then attack them: run the published programs that broke out of containers on Linux, as far as they are about ideas and not about Linux's own mistakes, and see that they fail.

**Done when** both browsers' tests of the sandbox pass, and a Flatpak app without a window runs.

**Must catch** a way out through a directory descriptor that was open before `chroot`.

**State** open
