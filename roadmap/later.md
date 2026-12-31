# What comes later

Version 1.0 leaves these out. Nothing on this page is refused for good: it waits for somebody who wants it. Then it becomes a card, in the milestone that the last column names, and its line here goes away.

Until then a program that asks for one of them gets the answer of a Linux that was built without it. [The differences from Linux](architecture.md#where-npkos-differs-from-linux) say how that looks. What npkos will never have, such as Linux's modules, is there and in the [decisions](decisions.md), not here.

"There" and "works" on this page mean version 1.0, with all its cards done.

## Already planned, but not for 1.0

[M17.11](steps/17-security.md) memory that even the kernel doesn't see, [M18.15](steps/18-real-machines.md) five levels of page tables, [M18.16](steps/18-real-machines.md) a second kernel after a crash, [M20.6](steps/20-second-architecture.md) Linux's interface for ARM, [M20.7](steps/20-second-architecture.md) programs for 32-bit x86, [M20.8](steps/20-second-architecture.md) RISC-V.

## What will be missed first

| | By whom | Why not in 1.0 | Belongs to |
| :--- | :--- | :--- | :--- |
| ALSA's sequencer, `/dev/snd/seq` | musicians: PipeWire takes keyboards with MIDI from there | a second interface, as large as the one for sound itself | M15 |
| Btrfs and XFS in the kernel | Fedora and openSUSE install Btrfs, Red Hat XFS | their layouts are published, but each is larger than ext4. In a process they work ([M10.18](steps/10-storage.md)), only not as the root | M10 |
| Bonding, two cables as one | servers | npkos's first servers are virtual machines | M11 |
| Kernel TLS | web servers under load | OpenSSL and nginx do without; it saves a copy | M11 |
| Computing on graphics cards: `/dev/kfd`, CUDA | everybody who trains or runs models | the card belongs to a virtual machine ([M15.17](steps/15-screen-and-sound.md)). CUDA needs modules of NVIDIA | M15 |
| Sleep onto the disk | laptops that are left alone for days | the picture of memory has to be written by a kernel whose drivers have stopped already | M18 |
| BPF for `tc`, XDP, tracing and schedulers | Cilium, `bpftrace`, `sched_ext` | each brings its own set of functions, and an interpreter is too slow for packets. A compiler for BPF comes first | M14 |

## Memory and processes

| | By whom | Why not in 1.0 | Belongs to |
| :--- | :--- | :--- | :--- |
| `kprobes` and BTF | scripts that look into the kernel | they name functions and structures of Linux, so they wouldn't fit even then | M16 |
| Checkpoints (`criu`) | those who move running containers | it wants many details that nobody else asks for, such as `TCP_REPAIR` and `/proc/PID/map_files` | M14 |
| Joining equal pages (KSM) | hosts with many similar guests | one guest can find out what is in the memory of another; many turn it off | M10 |
| `zswap` | servers that swap | `zram` does nearly the same ([M10.15](steps/10-storage.md)) | M10 |
| A promised longest delay, as with `PREEMPT_RT` | control of machines, recording studios | first the delays have to be known ([M16.1](steps/16-performance.md)) | M3 |
| `virtio-mem`: memory of a guest that grows and shrinks in small pieces | clouds, Kata Containers | whole blocks can be added ([M18.13](steps/18-real-machines.md)), and a balloon gives pages back | M18 |
| `resctrl`, shares of caches | servers with many tenants | only some processors have it | M14 |
| SGX | few; newer desktop processors don't have it any more | | M17 |
| Guests whose memory is encrypted (SEV, TDX), both as host and as guest | clouds | much code in the nucleus, and hardware for tests | M13 |
| `binder` | Android in a container (Waydroid) | nothing else uses it | M14 |
| Changing the kernel while it runs | servers that never restart | the kernel is one piece, and a restart is simpler | M18 |

## Disks

| | By whom | Why not in 1.0 | Belongs to |
| :--- | :--- | :--- | :--- |
| Snapshots and thin volumes of LVM | servers, `virt-manager` | Linux's documents describe how to use them, not how they lie on the disk | M10 |
| RAID 4, 5 and 6 | home servers | after a power failure, data and parity can disagree. That takes a journal of its own, and long tests | M10 |
| A fast disk in front of a slow one (`dm-cache`, `bcache`), `dm-integrity`, multipath | servers | few machines have them | M10 |
| iSCSI, NVMe over TCP | servers without disks of their own | NBD works ([M13.7](steps/13-linux-drivers.md)) | M10 |
| Quotas | machines with many users | control groups cover containers; the rest is rare | M10 |
| Encryption and verity of single files | Android, some home folders | LUKS and `dm-verity` cover whole disks ([M10.16](steps/10-storage.md)) | M10 |
| UDF | DVDs and Blu-rays | a process can read them ([M10.18](steps/10-storage.md)) | M10 |
| `ublk` | disks served by programs | NBD and VDUSE do the same, a little slower | M13 |
| Zoned disks, persistent memory | few servers | | M10 |

## Network

[M11.24](steps/11-network.md) lists the families and protocols that aren't there, and what a program can do instead. These are the ones that would come first, after bonding and kernel TLS:

| | By whom | Why not in 1.0 | Belongs to |
| :--- | :--- | :--- | :--- |
| BBR | servers with visitors far away | [its description](https://datatracker.ietf.org/doc/draft-ietf-ccwg-bbr/) is still a draft (version 07, November 2026). CUBIC is there ([M11.9](steps/11-network.md)) | M11 |
| Spanning tree of bridges | networks with a ring | the bridges of containers and virtual machines have no ring | M11 |
| IPsec, GRE, IP in IP, Geneve, PPP | company networks, old DSL lines | WireGuard and VXLAN are there | M11 |
| IPVS | Kubernetes in one of its modes | it has one for `nftables`, too | M11 |
| MPTCP | phones, some servers | programs go back to TCP | M11 |
| AF_XDP, RDMA | the fastest servers | DPDK works ([M13.4](steps/13-linux-drivers.md)) | M11 |
| Azure's fast network cards | large machines there | the slow way works ([M12.21](steps/12-native-drivers.md)) | M12 |
| Time stamps made by the network card | clocks that agree to less than a microsecond | without them `chrony` is good to tens of microseconds | M12 |

## Devices

[M13.17](steps/13-linux-drivers.md) goes through all classes and decides. These are known already:

| | By whom | Why not in 1.0 | Belongs to |
| :--- | :--- | :--- | :--- |
| Cameras on MIPI | laptops with Intel's processors since about 2021 | each model is wired in another way, and the picture has to be computed from raw data | M15 |
| EHCI and older USB controllers | computers from before 2015 | 1.0 starts with that year | M12 |
| Being a USB device, or passing one on over the network | small boards, thin clients | PCs have no controller for the first | M12 |
| FireWire, tapes, floppy disks | archives, studios | Linux's drivers can run in a process, if somebody has the hardware to try it | M13 |
| Network cards that split themselves into many (SR-IOV) | servers with many virtual machines | each card's own driver has to do it. A bridge works for all of them ([M11.14](steps/11-network.md)) | M12 |
| Memory on the bus (CXL) | large servers | nobody here has one | M18 |
| Messages of the kernel over the network (`netconsole`) | servers without a serial port | the last ones survive in the firmware ([M18.9](steps/18-real-machines.md)) | M11 |

## Safety

| | By whom | Why not in 1.0 | Belongs to |
| :--- | :--- | :--- | :--- |
| Measuring each program before it starts (IMA) | rules for some servers | `dm-verity` and a signed start cover the whole system ([M18.12](steps/18-real-machines.md)) | M17 |
| SELinux or AppArmor | Fedora, Ubuntu | [M17.12](steps/17-security.md) decides; Landlock and `seccomp` are there | M17 |
