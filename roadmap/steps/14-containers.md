# M14: Containers and systemd

Namespaces, control groups and the filters that keep programs in. Containers use them, but so do systemd, browsers and Flatpak.

**Ends with**: Debian boots with systemd as process 1, without failed units; `podman run` and `docker run` work; Chrome's sandbox reports that all of its layers are active.

**Read first**: `namespaces(7)` and the page of each kind, `cgroups(7)`, and Linux's [document on control groups, version 2](https://docs.kernel.org/admin-guide/cgroup-v2.html). Earlier cards prepared this: numbers belong to a `PidSpace` ([M6.1](06-processes.md)), rights are asked with a user namespace ([M6.13](06-processes.md)), mounts have a namespace ([M7.22](07-files.md)), and the network is a `NetSpace` ([M11.1](11-network.md)).

### M14.1 Namespaces

**After** M7.17, M7.23, M7.28

**Files** `src/kernel/namespaces.npk`, `src/linux/calls_namespaces.npk`, `src/files/proc/ns.npk`, `tests/linux/namespaces.c`

**Read** `namespaces(7)`, `time_namespaces(7)`, `unshare(2)`, `setns(2)`, `ioctl_nsfs(2)`

**Do** `Namespaces` is one published value for each **thread**, not for each process. `runc` and `docker` are written in Go: one of their threads enters a container's network while the others stay outside. `unshare` and `setns` replace the value of the calling thread; `clone` makes the one of the child.

It has nine members: mounts, names (UTS), IPC, network, control groups, numbers, time, and the last two once more, for future children. `unshare` changes only that second copy. A thread's own numbers never change. Its time can: `setns` into another time namespace changes both copies, if the process has a single thread (else `EUSERS`), and with them the page behind the vDSO ([M16.4](16-performance.md)). The user namespace belongs to the credentials ([M14.3](#m143-users-of-their-own)).

`/proc/PID/ns/` has ten links, among them `pid_for_children` and `time_for_children`, to files that keep a namespace alive, also by a mount. `ioctl`s on them: the owner, the parent, the kind; `listns`.

The simple kinds with this card: UTS (names), IPC (M7.28 is ready for it), time (two offsets, written to `timens_offsets` before the first child starts), control groups (the root that one sees), and mounts.

`setns` with a descriptor of a process changes several at once.

**Done when** the tests agree with Linux for each kind; `unshare`, `nsenter` and `lsns` work; a directory on which another namespace has mounted something can be removed, and the mount is gone there ([M7.22](07-files.md)).

**Must catch** a namespace that lives on because its own file is mounted inside of it; `unshare` in one thread that changes the others; a process that has changed its time and still reads the old one.

**State** open

### M14.2 Numbers of their own

**After** M14.1

**Files** `src/kernel/numbers.npk`, `tests/linux/pid_namespace.c`

**Read** `pid_namespaces(7)`

**Do** Up to 32 levels. A process has a number in its own and in each outer namespace, and each call answers with those of the caller. The first process inside is its process 1. It adopts orphans. From inside it gets only signals that it handles, but `SIGKILL` and `SIGSTOP` from outside always work. When it ends, everybody inside is killed, and from then on `fork` into this namespace fails with `ENOMEM`. `unshare` concerns only children. `/proc` shows the namespace of its mount.

**Done when** the tests agree with Linux, among them numbers in `SCM_CREDENTIALS`, `si_pid`, `F_GETLK` and `fcntl` owners.

**Must catch** a number of the outside that is visible inside: it must be 0.

**State** open

### M14.3 Users of their own

**After** M14.2

**Files** `src/kernel/{credentials,user_namespace}.npk`, `src/files/rights.npk`, `tests/linux/user_namespace.c`

**Read** `user_namespaces(7)`; `capabilities(7)`, "File capability extended attribute versioning" and what follows

**Do** Anybody can make one and has all rights inside of it, and nothing more outside. The maps `uid_map` and `gid_map` with up to 340 lines, written once, with the rules for `setgroups`. At most 32 inside of each other. Unknown users are 65,534.

This turns code that only root could reach before into code that everybody can reach. Each object belongs to a user namespace, also each namespace of another kind: to the one in which it was made. A right counts only for what belongs to its own namespace or to one below. So go through every `allowed()` in the kernel and decide whose namespace counts; make a table, and review it twice. What such a user may mount is a card of its own ([M14.16](#m1416-mounts-made-by-ordinary-users)).

Two rules are easily forgotten:

- A map that contains user 0 of the parent needs `CAP_SETFCAP`: of the writer, if it is in the parent, else of whoever made the namespace.
- Rights that a file gives (`security.capability`) are stored with the user who is root inside (`VFS_CAP_REVISION_3`). They count in that namespace and in those below it, and nowhere else.

**Done when** the tests agree; `unshare -Ur`, `newuidmap` and Chrome's sandbox make theirs; the table is in `docs/`.

**Must catch** a right in a namespace that counts for something of its parent; a file with rights from inside of a container that gives them to a user outside.

**State** open

### M14.4 Networks of their own

**After** M11.14, M11.15, M14.1

**Files** `src/net/space.npk`, `tests/linux/net_namespace.c`

**Read** `network_namespaces(7)`

**Do** Each has its own interfaces, addresses, routes, tables of the firewall, ports, abstract Unix names, settings and `/proc/net`. It starts with only `lo`, which is down. Interfaces move between them (`IFLA_NET_NS_FD`), virtual ones die with it, and real ones go back. Numbers for other namespaces in netlink.

The end of a namespace takes time: sockets, timers, connections. It runs as a job.

**Done when** 1,000 namespaces with `veth` pairs come and go without a leak; `ip netns` works.

**Must catch** a packet on its way that keeps a namespace alive, or outlives it.

**State** open

### M14.5 Control groups

**After** M6.18, M7.19, M7.21, M14.1

**Files** `src/kernel/groups/{tree,core}.npk`, `src/files/cgroup.npk`, `tests/linux/cgroup.c`

**Read** the [document](https://docs.kernel.org/admin-guide/cgroup-v2.html), "Core Interface Files"

**Do** Version 2 only; version 1 is refused, as systemd does by now. A tree of groups in a file system of the kind of `/sys`: `cgroup.procs`, `cgroup.threads`, `type`, `controllers`, `subtree_control`, `events` (with `poll` and `inotify`), `max.depth`, `max.descendants`, `stat`, `freeze`, `kill`. Moving processes (a child belongs to the group that its parent has in the moment when it's made, so a `fork` during a move may end in either), the rule "no processes in inner nodes", threaded groups, giving a part of the tree to a user, `nsdelegate`, `CLONE_INTO_CGROUP`, extended attributes.

A controller is a trait: a state for each group, and calls for "made", "gone", "a thread comes", "a thread goes". Counting must be cheap: per processor, added up when somebody asks.

**Done when** systemd's own test program for groups passes; freezing 100 busy processes takes less than 100 ms, and `cgroup.kill` leaves none of a group that forks as fast as it can.

**Must catch** a process that forks while it is moved, and whose child is in both groups' lists, or in neither.

**State** open

### M14.6 Shares of processors, processes and disks

**After** M10.1, M10.12, M14.5

**Files** `src/kernel/groups/{processor,sets,processes,disks}.npk`, `src/kernel/fair.npk`

**Do** `cpu`: at each level of the tree, time is divided by weight among those children that want to run, so each group has an entry in the queue of its parent. Weights that are multiplied once from the top down to the thread would be simpler, and wrong: of two equal groups, one with three busy children and one with one, the first would get three quarters. `cpu.max` with a quota for each period, `cpu.idle`, `cpu.stat`, `uclamp` stored.

`cpuset`: processors and memory nodes, partitions. `pids`: a limit, `EAGAIN`. `io`: `io.max` with a bucket per disk, `io.weight` as a fair share, `io.stat`. Writes of the cache count for nobody until files have a group that pays for them ([M14.7](#m147-shares-of-memory)). `misc`, `hugetlb`.

**Done when** two groups with weights 100 and 300 share 4 processors 1 to 3 within 3%; two equal ones share them by halves, although one has three busy groups in it and the other has one, also after some of these fall asleep; a quota of 20% is kept to within 1%; a group limited to 10 MB/s stays below it with `O_DIRECT`.

**Must catch** a quota that isn't refilled for a group that sleeps at the end of a period.

**State** open

### M14.7 Shares of memory

**After** M10.14, M10.21, M14.5, M14.6

**Files** `src/kernel/groups/memory.npk`, `src/nucleus/frames.npk`, `src/kernel/{reclaim,out_of_memory}.npk`

**Read** the document of [M14.5](#m145-control-groups), "Memory" and "Writeback"

**Do** Every frame of programs, the cache, tmpfs, page tables and stacks counts for the group that asked for it first, until it is given back. One that many share counts once. A process that moves to another group leaves its memory behind.

- **Where it is written.** The record of [M2.4](02-memory.md) is full. A second table behind the frame table has 4 bytes for each frame: the number of its group. It is made when the first group turns `memory` on, and costs a thousandth of memory. A swapped page keeps its number in the table of the swap area.
- **What is smaller than a frame** shares one with things of other groups: sockets and their buffers, open files, nodes, mappings. Each has a `Charge`, an owner like `Page`: it names the group, and gives the bytes back when the object ends.
- **A deleted group** leaves the tree, and lives on until its last charge is gone. `cgroup.stat` counts these (`nr_dying_descendants`).
- **Limits**: `memory.current`, `peak`, `max`, `high` (slows down), `low` and `min` (protection), `swap.*`, `events`, `stat`, `oom.group`, `reclaim`; `zswap.*` is absent. Beyond the limit, pages of this group are reclaimed; if that isn't enough, a process of this group is killed. The generations of [M10.2](10-storage.md) exist per group, so that one group's pressure doesn't push out another's pages.
- **Writing back** is paid by file, as on Linux. Each file has one group that pays in `io` ([M14.6](#m146-shares-of-processors-processes-and-disks)). If another one makes most of the changed pages for some time, it takes over. Whoever changes pages faster than its disk limit lets them out is slowed down.

**Done when** a build limited to 512 MiB runs in 512 MiB and leaves the page cache of others alone; a group limited to 10 MB/s stays below it, also for writes through the cache, and also when it goes on with a file that another group began; `memory.current` is 0 after a group's processes have ended and its files were deleted.

**Must catch** a group that is deleted while pages of the cache still count for it; a page that is counted twice after it was swapped out and in.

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

**After** M7.8, M7.26, M11.10

**Files** `src/kernel/landlock.npk`, `src/linux/calls_landlock.npk`, `tests/linux/landlock.c`

**Read** `landlock(7)`, Linux's [document](https://docs.kernel.org/userspace-api/landlock.html)

**Do** A program limits itself: rules for folders with 16 kinds of access, for TCP ports, and scopes for signals and abstract sockets. Layers add up, up to 16, and are taken over by children. The version of the interface that npkos answers with must be true: begin with 1, and raise it with each part.

It sits at the same places in the common code that rights use, and is asked after them.

**Done when** the tests from Linux's `selftests` run on Linux and npkos with the same result (they are test programs, not part of npkos); `xz`, which uses it, works.

**Must catch** a rename that carries a file into a folder with more rights.

**State** open

### M14.10 Extended BPF, checked and interpreted

**After** M7.24

**Files** `src/formats/bpf/{instructions,checker,machine}.npk`, `tests/host/bpf.npk`, `docs/`

**Read** [RFC 9669](https://www.rfc-editor.org/rfc/rfc9669), the instruction set; `bpf(2)`; Linux's [document on its checker](https://docs.kernel.org/bpf/verifier.html)

**Do** Small programs that run in the kernel. This card has the two parts that are pure and run on the host: the one that accepts or refuses a program, and the one that runs it. What they may reach comes from outside, by a trait. [M14.17](#m1417-extended-bpf-for-groups-and-sockets) connects them with the kernel.

**The checker** walks all paths. At each instruction it knows, for every register and for each of the 64 places of 8 bytes on the stack:

- whether it was written at all,
- whether it holds a number, with its range, or a pointer into the context, a map or the stack, with its bounds; also if a register was only put on the stack for a while.

It has a table for each function that a program may call, with the kinds of its arguments and which size belongs to which pointer, and one for each kind of program: which fields of the context it may read, and which it may write. Everything it can't prove is refused. 60 branches in a row have 2⁶⁰ paths, so it remembers the states, registers and stack, that it has already seen at a place, and gives up after 1,000,000 instructions, as Linux does. It keeps its work in a list, not on the kernel's stack.

**The interpreter checks every access again.** Its registers carry a mark that says whether they hold a number or a pointer, and into what. It stops after 1,000,000 steps, which no accepted program needs, because each step is one that the checker has seen. This is slower, and it means that a mistake in the checker isn't a hole in the kernel, which it often was in Linux. A program that was stopped counts as one that said no: the device stays closed, the packet is dropped, and the log says so. No compiler to machine code ([D19](../decisions.md#d19-classic-bpf-early-extended-bpf-late)).

`docs/` says which programs Linux accepts and npkos doesn't.

**Done when** the programs that systemd and `runc` load, stored in `tests/data/`, are accepted; the host test runs 1,000,000 random accepted programs, and the interpreter never has to stop one.

**Must catch** a range that the checker gets wrong for 32-bit operations: the interpreter must stop it; a place on the stack that is read before it was written.

**State** open

### M14.11 Keys

**After** M14.3

**Files** `src/kernel/keys.npk`, `src/linux/calls_keys.npk`, `tests/linux/keys.c`

**Read** `keyrings(7)`, `keyctl(2)`

**Do** Rings of keys for thread, process, session, user and user session, with rights, quotas, times, and the kinds `user`, `logon`, `keyring`, `big_key`. `add_key`, `request_key` (with its helper program), and the 30 or so commands of `keyctl`. systemd, `cryptsetup`, Kerberos and `runc` use them.

**Done when** the suite of `keyutils` passes with a list.

**Must catch** a ring that contains itself through another one: `EDEADLK`.

**State** open

### M14.12 Mounts that appear when they are needed

**After** M7.11, M7.16, M7.23

**Files** `src/files/autofs.npk`, `src/linux/calls_mounts.npk`, `tests/linux/autofs.c`

**Read** Linux's [document on autofs](https://docs.kernel.org/filesystems/autofs.html) and the one on [its control device](https://docs.kernel.org/filesystems/autofs-mount-control.html); `linux/auto_fs.h`, `linux/auto_dev-ioctl.h`

**Do** systemd's `.automount` units, among them the one for `binfmt_misc`, and the program `automount` for folders on servers. A mount point of the kind `autofs` stands for a file system that isn't there yet. Whoever walks into it waits, and a process with a pipe gets a packet with the name. It mounts what belongs there and answers, and the walk goes on.

Protocol 5: direct and indirect mounts, and packets that ask to take a mount off that nobody has used for some time. `/dev/autofs` with its 14 requests, because the process has to find its mounts again after it was started anew. The process itself and its group walk through without waiting.

**Done when** a test program for both kinds does the same on Linux and npkos; `systemd-mount --automount=yes` works, once systemd runs.

**Must catch** the process that ends while somebody waits. Who waits can still be killed, and gets `ENOENT` once the pipe turns out to be closed.

**State** open

### M14.13 systemd

**After** M7.21, M7.29, M8.11, M8.13, M9.14, M10.4, M10.19, M11.13, M14.8, M14.11, M14.12, M14.16, M14.17

**Files** `tests/suites/systemd/`, `tests/rootfs/debian-systemd.toml`

**Do** Boot Debian with systemd from the disk. Go through each failed unit and each warning in the journal and find its reason with the comparison of traces. `systemctl`, `journalctl`, `logind`, `networkd`, `resolved`, `timesyncd`, `tmpfiles`, `udevd`, timers, sockets, user sessions, `systemd-nspawn`, `systemd-run` with every option for protection (`ProtectSystem`, `PrivateDevices`, `RestrictNamespaces`, …).

Make a table of all options in `systemd.exec(5)` and `systemd.resource-control(5)` that protect or limit something: which work, and what systemd does about the others. One is known: `RestrictFileSystems=` needs a kind of BPF program that npkos doesn't have (LSM). Then, says the manual, it "has no effect", and only the most talkative log mentions it. So the table goes into `docs/`.

`systemd-analyze` measures the time to boot against Linux.

**Done when** `systemctl is-system-running` answers `running`, a hundred times in a row; the cloud images of Debian and Ubuntu start with npkos as their kernel, and grow at the first boot; systemd's test suite has a list; Fedora boots, too, installed on ext4.

**Must catch** a unit that says it is protected when the kernel ignored the option, and which isn't in the table.

**State** open

### M14.14 Containers

**After** M10.10, M11.17, M14.13

**Files** `tests/suites/containers/`

**Do** `bwrap`, `runc`, `crun`, `podman` with and without root, `docker`, `buildah`, and Kubernetes in one node (`k3s` with its usual network, `flannel`). The conformance tests of the Open Container Initiative's `runtime-tools`. Networks with `netavark`, `pasta`, `slirp4netns`. Checkpoints (`criu`) are [for later](../later.md#memory-and-processes).

A page for users: what works, and what doesn't. Until [M17.14](17-security.md) is done, it also says that a container isn't a wall against programs that one doesn't trust.

**Done when** the suites have their lists; 200 containers run at once; an image is built and pushed to a registry in another container.

**Must catch** a container that sees a file of the host through `/proc/self/exe`.

**State** open

### M14.15 The sandboxes of browsers and apps

**After** M14.9, M14.14

**Files** `tests/suites/sandbox/`

**Do** Chrome's (`chrome://sandbox` or its test programs), Firefox's, Flatpak, Snap as far as it goes without AppArmor. They combine user namespaces, `chroot`, `seccomp` with notifications, and `ptrace` rules in unusual ways.

Then attack them: run the published programs that broke out of containers on Linux, as far as they are about ideas and not about Linux's own mistakes, and see that they fail.

**Done when** both browsers' tests of the sandbox pass, and a Flatpak app without a window runs.

**Must catch** a way out through a directory descriptor that was open before `chroot`.

**State** open

### M14.16 Mounts made by ordinary users

**After** M8.11, M10.7, M10.8, M10.10, M10.11, M14.3, M14.4

**Files** `src/files/{mounts,overlay,rights}.npk`, `tests/linux/user_mounts.c`

**Read** `mount_namespaces(7)`, "Restrictions on mount namespaces"; `mount_setattr(2)`; the [overlay document](https://docs.kernel.org/filesystems/overlayfs.html), "Permission model"

**Do** Whoever is root in a user namespace of their own, with a mount namespace, may mount some file systems. For others it also takes the right in the namespace that the file system shows. Tried on Linux 7.0 on 2026-12-31:

| | Whose owner is asked |
| :--- | :--- |
| `tmpfs`, `ramfs`, `devpts`, `binfmt_misc`, overlay, FUSE | the mount namespace's |
| `proc` | the one of numbers |
| `sysfs` | the network's |
| `mqueue` | that of IPC |
| `cgroup2` | that of control groups |
| `bpf`, `hugetlbfs`, `debugfs`, `tracefs`, whatever is on a disk | the first user namespace |

`binfmt_misc` exists once for each user namespace. Whoever has none of their own gets the next one outside.

What keeps that harmless:

- **Mounts from outside are locked** when the new mount namespace has another owner. They can't be taken off one by one, so nobody looks below them. Read-only, `nosuid`, `nodev`, `noexec` and the settings for access times can't be changed.
- **A fresh `proc` or `sysfs`** is refused if a locked mount covers a part of the one that is visible. Otherwise a container would get back what was hidden from it. What somebody covered themselves doesn't count.
- **Devices** on such a mount open nothing, except the terminals of a `devpts`. Set-user-ID counts only for users that the namespace knows, and never for somebody outside of it.
- **An overlay** made inside keeps its notes in `user.overlay.*` (`userxattr`). Each access is checked twice: the caller against the file as the overlay shows it, and whoever mounted it against the layer below. With the newer calls that is the thread that does `FSCONFIG_CMD_CREATE`, or the one that set `override_creds`.

Mounts that translate users (`MOUNT_ATTR_IDMAP`) for tmpfs, ext4, FAT and overlays, whose layers may be translated as well: first the layer's translation, then the overlay's.

**Done when** a test makes the table above on both systems; `bwrap` starts a shell on an overlay, with both ways to mount.

**Must catch** a device node made inside that opens a real device; a fresh `proc` that shows what the outer one hides; `remount` that takes away `nosuid`.

**State** open

### M14.17 Extended BPF for groups and sockets

**After** M11.18, M14.6, M14.10

**Files** `src/kernel/bpf/{maps,programs}.npk`, `src/files/bpf.npk`, `src/linux/calls_bpf.npk`, `tests/linux/bpf.c`

**Read** `bpf(2)`, `linux/bpf.h`

**Do** systemd and the runtimes of containers limit devices, addresses and ports with such programs. npkos has the kinds that they load, and no others at first. Compare the list with the versions that the tests pin:

| Who | Kind (`BPF_PROG_TYPE_…`) | Attached as (`BPF_…`) |
| :--- | :--- | :--- |
| `DeviceAllow=`, `runc`, `crun` | `CGROUP_DEVICE` | `CGROUP_DEVICE` |
| `IPAddressAllow=`, `IPAccounting=`, `RestrictNetworkInterfaces=` | `CGROUP_SKB` | `CGROUP_INET_INGRESS`, `CGROUP_INET_EGRESS` |
| `SocketBindAllow=` | `CGROUP_SOCK_ADDR` | `CGROUP_INET4_BIND`, `CGROUP_INET6_BIND` |
| `systemd-networkd`, which watches settings | `CGROUP_SYSCTL` | `CGROUP_SYSCTL` |
| programs with a filter for their own socket | `SOCKET_FILTER` | the option `SO_ATTACH_BPF` |

- **Attaching** to a group: `BPF_PROG_ATTACH`, `DETACH` and `QUERY`, with the rules for groups below it (`BPF_F_ALLOW_MULTI`, `BPF_F_ALLOW_OVERRIDE`, `BPF_F_REPLACE`), and the same as a descriptor (`BPF_LINK_CREATE`).
- **Maps**: arrays, hashes, longest match, per processor, arrays of groups, and the ring for messages (`BPF_MAP_TYPE_RINGBUF`).
- **`bpffs`** at `/sys/fs/bpf`: names that keep programs and maps alive.
- The functions for maps, time, random numbers and bytes of packets (`skb_load_bytes`), and what each kind needs.

`libbpf` tries out what a kernel can do, one feature after the other, and goes on without those that answer `EINVAL`. Tracing would need Linux's inner structures (BTF), which npkos doesn't have. Programs in the path of packets (`tc`, XDP) and those that decide about rights (LSM) don't come with 1.0. All these kinds are refused with `EINVAL`.

**Done when** each option of the table does what it should under systemd's own test programs; `runc` and `crun` limit devices; `bpftool prog` and `bpftool map` list everything.

**Must catch** a program that goes on running after its group was deleted; a group below that takes away a limit from above.

**State** open
