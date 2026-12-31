# M11: The network

A native stack, from the card to the socket, that Linux's own tools configure and don't notice.

**Ends with**: npkos in QEMU gets an address by DHCP, `apt` installs over HTTPS, `sshd` and `nginx` serve the host, `ip`, `ss`, `nft` and `tcpdump` work, and packetdrill's scripts pass.

**Read first**: [Network](../architecture.md#network), decision [D13](../decisions.md#d13-the-network-stack-is-native). The RFCs named in the cards are the specification; what they leave open is decided by how Linux behaves on the wire, seen with `tcpdump`.

The pattern for each protocol: a parser in `src/formats/`, a pure state machine in `src/net/` that gets a packet and the time and answers with what to do, and a thin part that holds the locks. So the difficult half runs in host tests, against made-up time and made-up losses.

A socket has two kinds of locks. For each direction a sleeping lock, which a program holds while it copies. And one spin lock for its state and its queues, which nobody holds while copying. The threads of the network take only the spin lock. So a program whose memory is slow, because it shows a file that a hanging process serves, stops nobody but itself.

The order: direction, state, then a bucket of a table. A packet comes from the other side. It finds the socket in the bucket, takes a `Ref` to it, lets go of the bucket, and only then locks the state and looks whether it still is the right one.

### M11.1 Packets and interfaces

**After** M7.26, M9.16

**Files** `src/net/{packet,interface,loopback}.npk`, `src/linux/ioctl_interface.npk`, `tests/kernel/net_test.npk`

**Do** A `Packet` owns its bytes: one buffer with room in front for headers, and optionally up to 17 pages behind: its own, or those of a file that `sendfile` sends. For the card its own are lent ([M9.3](09-devices.md)), and the others pinned ([M9.16](09-devices.md)). It moves from owner to owner, and whoever drops it frees it. Reading a header copies it out through a parser. Marks for checksums, times, the interface it came from, and the mark that programs can set.

An `Interface` is a trait for sending, with a name of up to 15 bytes, a number, an address, an MTU, flags, counters. Received packets go to one of the threads for the network, chosen by a hash of the addresses, so that packets of one connection stay in order. Under load the driver's thread takes up to 64 packets at a time and leaves interrupts off meanwhile.

The loopback interface `lo` is the first. Everything belongs to a `NetSpace` value, for the namespaces of [M14.4](14-containers.md).

`SIOCGIFCONF`, `SIOCGIFFLAGS` and relatives, `/proc/net/dev`, `/sys/class/net`.

**Done when** a million packets go around through `lo` and none is lost or left over; `ifconfig` of busybox shows it.

**Must catch** a packet that is handed on and used afterwards: the compiler must refuse it (`tests/refuse/`).

**State** open

### M11.2 The virtio network card

**After** M9.5, M11.1

**Files** `src/drivers/virtio/net.npk`, `scripts/run.sh`

**Read** the virtio standard, 5.1

**Do** Receive into lent buffers that are filled up again at once, send, address, status of the link, MTU, several pairs of queues with the control queue, filters for addresses. The header of 12 bytes. Checksums and large segments come with M11.20, joined buffers (`MRG_RXBUF`) here.

**Done when** frames that a Python program sends through a socket of QEMU come back from an echo test unchanged, 1,000,000 of all sizes; a device that announces a frame longer than its buffer is stopped.

**Must catch** a receive queue that runs dry under load and never starts again, and one that isn't filled after a reset of the device ([M9.5](09-devices.md)).

**State** open

### M11.3 Ethernet and ARP

**After** M11.2

**Files** `src/formats/{ethernet,arp}.npk`, `src/net/{ethernet,neighbours}.npk`, `tests/host/neighbours.npk`

**Read** RFC 826, RFC 5227, RFC 4861 section 7.3 for the states

**Do** Send and receive frames by type, broadcast, several addresses, VLAN tags recognized. The table of neighbours with the states that `ip neigh` shows: incomplete, reachable, stale, delay, probe, failed, permanent. While an address is unknown, up to 101 packets with 212,992 bytes wait for it, and the oldest goes first (`unres_qlen` and `unres_qlen_bytes`). The table is limited (128, 512, 1,024) and old entries go.

It is the same structure that IPv6 uses later, so the protocol is a parameter.

**Done when** the pure part runs through all states in the host test; `arping` from the host gets answers; 10,000 made-up neighbours don't fill the memory.

**Must catch** an answer that nobody asked for and that replaces a permanent entry.

**State** open

### M11.4 IPv4, routes and ICMP

**After** M11.3

**Files** `src/formats/{ipv4,icmp,checksum}.npk`, `src/net/{ipv4,routes,fragments,icmp}.npk`, `tests/host/{routes,fragments}.npk`

**Read** RFC 791, 792, 1122, 1812, 1191, 1858 and 3128 (attacks with overlapping pieces), 6864

**Do** Check the header, options accepted but source routes refused, forwarding if `ip_forward` is on, TTL.

- **Routes**: the longest match in a tree by bits, then by metric; several tables and rules (`ip rule`), several next hops, types `unreachable`, `blackhole`, `prohibit`; which source address is chosen. Published, so that looking one up takes no lock.
- **Fragments**: put together with limits for memory (4 MiB) and time (30 s); overlapping pieces are thrown away whole. Large packets are divided, unless "don't fragment" says no; then ICMP tells, and the path's MTU is remembered.
- **ICMP**: echo, unreachable, time exceeded, with limits per second. Errors reach the socket that caused them.

**Done when** `ping` in both directions with sizes up to 65,507 bytes; `traceroute`; the host test sends 1,000,000 random pieces in random order and gets the same packets as a simple model.

**Must catch** pieces that together are longer than 65,535 bytes.

**State** open

### M11.5 Setting it up with netlink

**After** M9.14, M11.4

**Files** `src/net/netlink.npk`, `src/linux/netlink/{link,address,route,neighbour,rule}.npk`, `src/formats/netlink.npk`, `tests/linux/rtnetlink.c`

**Read** `netlink(7)`, `rtnetlink(7)`, the header files `linux/rtnetlink.h`, `linux/if_link.h`; Linux's [netlink handbook](https://docs.kernel.org/userspace-api/netlink/intro.html)

**Do** Messages with nested attributes, parsed strictly: length, type, padding. Requests with `ACK`, `DUMP`, `CREATE`, `EXCL`, `REPLACE`; long answers in several parts, with a mark if the table has changed meanwhile; error messages with text; groups that hear of changes.

`NEWLINK`, `DELLINK`, `GETLINK`, `SETLINK`, the same for addresses, routes, neighbours and rules, and `GETNSID`. Describe the attributes in `abi/netlink/*.toml` and write the parsers with a script.

The old `ioctl`s for addresses and routes end in the same functions.

**Done when** `ip` with `-d -s` shows the same as a Linux guest that is set up in the same way; `ip monitor` reports changes. (Programs that ask for an address by DHCP need [M11.18](#m1118-raw-packets).)

**Must catch** an attribute whose length is 0 or goes beyond the message.

**State** open

### M11.6 UDP

**After** M11.4

**Files** `src/formats/udp.npk`, `src/net/{udp,ports,groups}.npk`, `tests/linux/udp.c`

**Read** RFC 768, 1122, 3376 (IGMPv3); `udp(7)`, `ip(7)`

**Do** Bind to addresses and ports, choose free ones between 32,768 and 60,999 at random, `SO_REUSEADDR`, `SO_REUSEPORT` with a fair choice, connected sockets, errors from ICMP, `IP_RECVERR` with its queue, `IP_PKTINFO`, `IP_TTL`, `IP_TOS`, `UDP_CORK`, broadcast. Groups (`IP_ADD_MEMBERSHIP`, by source, too) and the messages about them. The receive queue is limited by bytes, and what is lost is counted.

Sockets for `ping` without rights (`IPPROTO_ICMP` with `SOCK_DGRAM`).

**Done when** DNS with glibc and `systemd-resolved` works; the tests agree with Linux; `iperf3 -u` loses nothing at 1 Gbit/s.

**Must catch** a packet for one connected socket that reaches another with the same port.

**State** open

### M11.7 TCP: a connection

**After** M11.6

**Files** `src/formats/tcp.npk`, `src/net/tcp/{state,input,output}.npk`, `tests/host/tcp/*.npk`

**Read** RFC 9293, completely; RFC 6528, 6691, 7323

**Do** The pure machine for one connection: `input(@state, segment, now)` and `timer(@state, now)` answer with a list of what to do: send this segment, tell the user, start this timer. All 11 states, opening from both sides, also at the same time, closing in every order, half closed, reset, urgent data as Linux treats it.

Numbers wrap around: compare them with functions of their own, and make the type `Sequence` so that nobody uses `<`. Options: MSS, window scale, time stamps with the protection against old segments. Windows, silly windows, Nagle, delayed acknowledgements (40 to 200 ms), zero-window probes.

A simulator joins two machines with a network that loses, doubles, delays and reorders by a seed.

**Done when** the simulator moves 10 MiB in both directions through 10,000 networks with up to 30% loss, always with the right bytes and an end on both sides; a third party that sends random segments changes nothing.

**Must catch** a segment that begins before the window and reaches into it.

**State** open

### M11.8 TCP: what is lost

**After** M11.7

**Files** `src/net/tcp/{retransmit,ranges}.npk`, `tests/host/tcp/`

**Read** RFC 6298, 2018, 2883, 8985 (RACK-TLP), 6937, 5682

**Do** Measure the round-trip time. As long as nothing was measured, wait 1 second before the first repetition, afterwards never less than 200 ms. Double the time with each repetition. Give up after 5 of the answer to a first segment (`tcp_synack_retries`), and 15 of data (`tcp_retries2`). The first segment itself has a rule of its own: 4 repetitions one second apart (`tcp_syn_linear_timeouts`), then 6 more, whose times begin at 1 second again and double (`tcp_syn_retries`). So `connect` ends with `ETIMEDOUT` after about 131 seconds. Selective acknowledgements in both directions. RACK: a segment is lost if one that was sent sufficiently later has arrived. A probe for the tail. Undo when a repetition was not needed.

Out-of-order data is limited by the receive buffer.

**Done when** the simulator shows for each RFC's examples what it says; a loss of 1% costs less throughput than with the timer alone by a factor that the test names.

**Must catch** a sender that, after a timeout, sends everything again although selective acknowledgements have arrived.

**State** open

### M11.9 TCP: how fast

**After** M11.8

**Files** `src/net/tcp/{congestion,cubic,reno,pacing}.npk`

**Read** RFC 5681, 9438 (CUBIC), 6928, 3168 (ECN), 9406 (HyStart++)

**Do** Congestion control is a trait, chosen per socket (`TCP_CONGESTION`). CUBIC first, Reno for comparison. Start with 10 segments. ECN if the other side asks. Send evenly spread if `SO_MAX_PACING_RATE` or the algorithm wants it. Buffers grow with the product of speed and delay, up to 32 MiB for receiving (`tcp_rmem`; less on a machine with little memory) and 4 MiB for sending (`tcp_wmem`).

**Done when** in the simulator two connections share a line evenly to within 10% after 30 seconds; on a line of 100 Mbit/s with 100 ms one connection reaches 90%; a Linux guest and npkos share a bottleneck (`tc netem` on the host) fairly.

**Must catch** a window that grows while the program has nothing to send.

**State** open

### M11.10 TCP: servers

**After** M11.7

**Files** `src/net/tcp/{listen,table,cookies,wait}.npk`, `src/linux/calls_socket.npk`

**Read** RFC 4987, 5961, 7413; `listen(2)`, `accept(2)`

**Do** The table of connections with a lock for each bucket. Half-open connections are small and don't have a socket. The two limits, for half-open and waiting ones (`somaxconn` 4,096); beyond them cookies: the state is in the number that we send, a keyed hash (SipHash). `TIME_WAIT` for 60 seconds as a small entry, too, reused when time stamps allow. `SO_REUSEPORT` groups, `accept4`, keepalive (7,200 s, 75 s, 9 times), `TCP_DEFER_ACCEPT`, `TCP_USER_TIMEOUT`, Fast Open with its cookies, orphans.

A reset counts only with exactly the number that is expected. If the number is another one inside the window, the answer is a challenge: an acknowledgement, to which an honest sender replies with the right number. Each connection sends at most one of these in 500 ms (`tcp_invalid_ratelimit`). A limit for all connections together would be a hole: whoever counts the answers learns whether a guessed connection exists (CVE-2016-5696).

**Done when** a server on npkos takes 10,000 connections per second from the host for a minute, and memory is back afterwards; `hping3`-like floods with false senders leave it working.

**Must catch** a listener that is closed while connections wait to be accepted; a reset with a guessed number that ends a connection.

**State** open

### M11.11 The options of sockets

**After** M11.9, M11.10

**Files** `src/linux/socket_options.npk`, `tests/linux/socket_options.c`

**Read** `socket(7)`, `ip(7)`, `tcp(7)`, `udp(7)`

**Do** Put all options of `SOL_SOCKET`, `IPPROTO_IP`, `IPPROTO_TCP` and `IPPROTO_UDP` into `abi/socket_options.toml`, each with type, range, who may set it, start value, and one of three marks: works, is remembered, or answers `ENOPROTOOPT`. `TCP_INFO` with all fields that npkos knows. `TCP_CORK`, `TCP_NODELAY`, `TCP_QUICKACK`, `TCP_NOTSENT_LOWAT`, `TCP_REPAIR` (refused), `SO_LINGER`, `SO_BINDTODEVICE`, `SO_TIMESTAMPING` in software, `SO_INCOMING_CPU`, `SO_BUSY_POLL`.

**Done when** the test sets and reads each option with several lengths and values on both systems, and only what is on the list differs.

**Must catch** an option of 4 bytes that is given 3.

**State** open

### M11.12 IPv6

**After** M11.5, M11.10

**Files** `src/formats/{ipv6,icmp6}.npk`, `src/net/{ipv6,discovery,address_choice}.npk`, `tests/linux/ipv6.c`

**Read** RFC 8200, 5722, 4291, 4443, 4861, 4862, 6724, 8981, 7217, 3810, 8201

**Do** Extension headers with a limit for their number, fragments (overlapping ones are thrown away whole), neighbour discovery with the table of M11.3, router advertisements, addresses made from them (stable and temporary ones), detection of doubles, groups with MLD, choice of the source, `::1`, link-local addresses with their scope, and sockets that serve both versions with mapped addresses (`IPV6_V6ONLY`). The options of `IPPROTO_IPV6`. Routes are the same structure with 128 bits.

**Done when** the tests agree with Linux; npkos gets addresses from QEMU's router and from `radvd`; the relevant scripts of the IPv6 Ready logo programme or `scapy` pass.

**Must catch** an advertisement that comes from another network (hop limit below 255).

**State** open

### M11.13 Asking about the network

**After** M11.12

**Files** `src/linux/netlink/{diag,generic,ethtool}.npk`, `src/linux/proc_net.npk`

**Read** `sock_diag(7)`; Linux's [netlink specifications](https://docs.kernel.org/netlink/specs/index.html)

**Do** `sock_diag` for TCP, UDP, Unix, packet and netlink sockets, with filters, memory and `TCP_INFO`: `ss` uses it. Generic netlink with its controller, `ethtool` in both forms, `devlink` refused. `/proc/net/*`: `tcp`, `udp`, `unix`, `route`, `snmp`, `netstat`, `sockstat`, `packet`, `arp`, `if_inet6` and so on. The settings in `/proc/sys/net`.

**Done when** `ss -tulpanm`, `netstat`, `nstat`, `ethtool` and `ip -s` agree with a Linux guest that does the same.

**Must catch** a list that changes while it is read and shows a connection twice.

**State** open

### M11.14 Interfaces without hardware

**After** M11.5

**Files** `src/net/virtual/{tun,veth,bridge,vlan,dummy,macvlan}.npk`, `src/linux/netlink/link.npk`

**Read** Linux's [description of TUN/TAP](https://docs.kernel.org/networking/tuntap.html); IEEE 802.1D for the learning of bridges; `bridge(8)`

**Do** TUN and TAP with several queues and the virtio header, which VPNs and virtual machines use; `veth` pairs; a bridge that learns addresses, ages them, with VLANs, but without the spanning tree; VLANs; `dummy`; `macvlan`. Each is made by `RTM_NEWLINK` with `IFLA_INFO_KIND`.

**Done when** two `NetSpace` values in one kernel, joined by `veth` and a bridge, talk; `openvpn` works over TUN; a program that opens TAP with four queues gets each packet once.

**Must catch** a circle of two bridges: packets must not multiply without end. (Limit the depth.)

**State** open

### M11.15 The firewall

**After** M11.5

**Files** `src/net/filter/{hooks,machine,sets}.npk`, `src/linux/netlink/nftables.npk`, `tests/host/filter.npk`

**Read** `nft(8)`; `linux/netfilter/nf_tables.h`; the [nftables wiki](https://wiki.nftables.org/)

**Do** The five places where a packet can be stopped. Tables, chains with priorities and policies, rules, sets, maps, all changed in one transaction, published as one value. A rule is a list of expressions over registers: number 0 is the verdict, and 64 bytes for data are used as 4 registers of 16 bytes (numbers 1 to 4) or as 16 of 4 bytes (numbers 8 to 23). `payload`, `meta`, `cmp`, `bitwise`, `lookup`, `immediate`, `counter`, `limit`, `reject`, `log`, `queue`, … about 30. `ct`, `nat` and `masq` come with the next card. The checker knows that every register is written before it is read, and that jumps don't form circles.

`iptables` in its `nft` variant uses the same, with `compat` expressions for a few old matches. Programs to divert packets: `NFQUEUE`, `NFLOG`.

**Done when** the test suite of `nftables` passes with a list; the rules that `ufw` writes work, but for those that need connections.

**Must catch** a transaction that fails in the middle and leaves half of it; a rule that writes one of the 16 registers and reads it through one of the 4 before the rest was written.

**State** open

### M11.16 Connections and translated addresses

**After** M11.15

**Files** `src/net/filter/{connections,translate}.npk`, `src/linux/netlink/conntrack.npk`, `tests/host/connections.npk`

**Read** RFC 5382, 4787, 5508; `conntrack(8)`

**Do** A table of connections by both directions, with the states of TCP, UDP, ICMP and the rest, times for each, a limit, and "related" for errors and for FTP. NAT for sources and targets, masquerade, ports chosen again if they are taken, and packets that come back translated in the other direction, with corrected checksums, also in the ICMP errors that carry a packet inside.

The expressions `ct`, `nat`, `masq`, `redir` and `notrack` for [M11.15](#m1115-the-firewall).

**Done when** a second virtual machine that is connected only to npkos reaches the internet through it, and a port of npkos leads into it; `firewalld` and `ufw` set up all of their rules; the simulator with 100,000 connections finds each one's answer.

**Must catch** two connections that get the same outer port to the same target.

**State** open

### M11.17 The firewall and bridges

**After** M11.14, M11.16

**Files** `src/net/filter/{bridge,matches}.npk`, `src/net/virtual/{vxlan,ipvlan}.npk`, `tests/linux/bridge_filter.sh`

**Read** RFC 7348; Linux's descriptions of [bridges](https://docs.kernel.org/networking/bridge.html) and [IPVLAN](https://docs.kernel.org/networking/ipvlan.html)

**Do** What Docker and Kubernetes need on top:

- A bridge hands packets from port to port, below IPv4 and IPv6. If `bridge-nf-call-iptables` in `/proc/sys/net/bridge/` is 1, they go through the rules of IPv4 as well: before routing, forwarded, after routing, with connection tracking and translation. Without the last two, a container that asks for the address of a service, and is served by another one on the same bridge, gets an answer from an address that it never asked. `bridge-nf-call-ip6tables` and `bridge-nf-call-arptables` do the same for their rules.
- On Linux this folder comes with the module `br_netfilter`, and the values are 1 then. Here nobody tells the kernel that a program asked for a module ([M8.13](08-linux-userland.md)). So the folder is always there, and the values are 0 at first, which is what a Linux without the module does. Docker and Kubernetes set them.
- The matches that `iptables-nft` asks for by name: `addrtype`, `conntrack`, `mark`, `comment`, `multiport`, `statistic`, `recent`, and the targets `MASQUERADE`, `SNAT`, `DNAT`, `REDIRECT`, `REJECT`, `MARK`.
- VXLAN, for networks that reach over several machines, and `ipvlan`.
- IPVS and the old `iptables-legacy` are refused, with a line under [Where npkos differs](../architecture.md#where-npkos-differs-from-linux).

**Done when** a rule for forwarded packets stops two machines on one bridge from talking if the setting is 1, and doesn't if it is 0; the rules that Docker and `kube-proxy` write, stored in `tests/data/`, are accepted and do the same as on Linux; npkos and a Linux talk over VXLAN.

**Must catch** a packet that runs through the same rules twice, once for the bridge and once for the route.

**State** open

### M11.18 Raw packets

**After** M6.21, M11.11

**Files** `src/net/{raw,packet_socket,socket_filter}.npk`, `tests/linux/packet.c`

**Read** `packet(7)`, `raw(7)`; `linux/filter.h`

**Do** Raw sockets for IPv4 and IPv6; packet sockets, cooked and raw, with the shared rings of version 2 and 3, `PACKET_FANOUT`, and statistics; classic BPF as a filter on every socket (`SO_ATTACH_FILTER`), with the extensions that `libpcap` uses.

The ring is memory that a program can write at any time. It is treated as such.

**Done when** `dhclient`, busybox's `udhcpc` and `systemd-networkd` get an address from QEMU; `tcpdump`, `arping`, `nmap` and Wireshark's `dumpcap` work, and what `tcpdump` on npkos writes agrees with what the host sees.

**Must catch** a program that changes the ring's state words while the kernel fills it.

**State** open

### M11.19 Who may send first

**After** M11.9

**Files** `src/net/queues/{fifo,fq_codel,fq,netem,tbf}.npk`, `src/linux/netlink/traffic.npk`

**Read** RFC 8290 (FQ-CoDel), 8289; `tc(8)`

**Do** Each interface has a queue discipline: `fq_codel` by default, `noqueue` for virtual ones, `mq` over several queues, `fq` for paced sending, `pfifo_fast`, `tbf`, `netem` for tests. Classes (`htb`) and filters (`tc-u32`, `flower`) as far as programs need them.

**Done when** a download at full speed raises the ping to the gateway by less than 10 ms on a line of 100 Mbit/s; `tc -s qdisc` shows the numbers.

**Must catch** a queue that keeps a packet when the last one that would have pushed it has gone.

**State** open

### M11.20 Fewer, larger packets

**After** M11.2, M11.9

**Files** `src/net/{segments,join,steering}.npk`, `src/drivers/virtio/net.npk`, `src/linux/calls_socket.npk`

**Do** Leave checksums to the card. Hand segments of up to 64 KiB to the card or divide them at the last moment. Join received segments of one connection before they climb up the stack. Several queues with a hash, and the thread of a connection on the processor of its program. `sendfile` from the file cache without a copy; `MSG_ZEROCOPY` with its notifications; `UDP_SEGMENT` and `UDP_GRO`, which QUIC uses.

Measure each step before and after, and leave out what brings less than 5%.

**Done when** `iperf3` in QEMU with vhost reaches 70% of a Linux guest's speed in both directions with one connection, and with 8.

**Must catch** joined segments that are divided again at other places: TCP must accept that, and forwarding must not change the sizes.

**State** open

### M11.21 WireGuard

**After** M10.16, M11.6, M11.12, M11.13, M11.14

**Files** `src/net/wireguard/*.npk`, `src/structures/{curve25519,poly1305,blake2s}.npk`, `src/linux/netlink/wireguard.npk`

**Read** [WireGuard's paper](https://www.wireguard.com/papers/wireguard.pdf) and [protocol](https://www.wireguard.com/protocol/); RFC 7748, 7693, 8439

**Do** A good example of what Nitpick is for: a small protocol, no allocation for strangers, keys that are erased. The handshake, the timers, cookies under load, the window against repetition, roaming, and the generic netlink family that `wg` uses.

The cryptographic parts have constant running time: no branch and no index depends on a secret. A test on the machine code (`-O2`) looks for that.

See first whether another Nitpick project has them by then ([D28](../decisions.md#d28-pure-parts-come-from-nitpicks-other-projects-where-they-exist)).

**Done when** `wg-quick` sets up a tunnel to a Linux machine, `iperf3` runs through it for an hour, and the test vectors of the RFCs pass.

**Must catch** a packet that is accepted twice.

**State** open

### M11.22 The network against its suites

**After** M11.17, M11.18, M11.19, M11.20, M11.21

**Files** `tests/suites/{packetdrill,network}/`, `research/`

**Do** [packetdrill](https://github.com/google/packetdrill) with its scripts for TCP; gVisor's and LTP's tests for sockets; `scapy` scripts for broken packets; an hour of fuzzing for each parser with whole packets into the interface; `apt`, `curl`, `ssh`, `nginx`, `git` over the network as real loads.

Compare speed and delay with Linux in the same virtual machine: `iperf3`, `netperf` with small requests, `wrk` on `nginx`.

**Done when** the milestone's goal is reached; every failure has a line; the numbers are in `research/`.

**Must catch** the planted faults of this milestone.

**State** open

### M11.23 A fuzzer for the whole interface

**After** M7.15, M8.12, M11.10

**Files** `tests/fuzz/syzkaller/`, `scripts/syzkaller.sh`, `.github/workflows/nightly.yml`

**Read** [syzkaller's documentation](https://github.com/google/syzkaller/tree/master/docs)

**Do** The random program of [M5.16](05-first-programs.md) knows only numbers. syzkaller knows what they mean: it opens something, uses the descriptor in the next call, does so from many threads at once, and shortens whatever stopped the kernel to a few lines of C. It runs on the host, starts QEMU, and talks to the guest by `ssh`.

- A pinned version, built outside of our repository. It finds out by itself which calls npkos has.
- It recognizes a crash by the text on the serial port. So the first line of our report begins with words that it knows, `Kernel panic - not syncing:`, followed by our own.
- It works without knowing which code it reaches. [M17.7](17-security.md) changes that.
- Two hours each night, and a weekend before each release. Every finding becomes a small test in `tests/linux/`.

**Done when** 24 hours on 4 virtual machines at both levels are over, and each finding is repaired or has a card.

**Must catch** a mistake that is planted in a rarely used call: it is found within a day.

**State** open

### M11.24 Families and protocols that aren't there

**After** M11.22

**Files** `src/linux/calls_socket.npk`, `tests/linux/families.c`, `roadmap/later.md`

**Do** Linux has more than anybody needs at once. For version 1.0 these are left out, and the answer is the one that a Linux built without them gives: `EAFNOSUPPORT`, `EPROTONOSUPPORT` or `EOPNOTSUPP`, and `ENOENT` if a socket is asked for TLS (`TCP_ULP`). Programs then go on without them, and this card makes sure of that.

| | Instead |
| :--- | :--- |
| IPsec (`xfrm`) | WireGuard, TUN; strongSwan can work in a process |
| MPTCP, QUIC in the kernel, kernel TLS | programs go back to TCP and do it themselves |
| SCTP, RDS, TIPC, CAN, `AF_XDP` | nothing |
| All others in `bits/socket.h`, such as AppleTalk, X.25, ATM, NFC, MPLS, SMC and `PF_KEY` | nothing. Most were made for networks that are gone |
| PPP, GRE, IP in IP | nothing |
| Bonding, VRF, MACsec, Open vSwitch | nothing; they are for servers with several cards |
| NFS server | `nfs-ganesha`, in a process |
| iSCSI, NVMe over TCP | nothing; NBD for disks over the network ([M13.7](13-linux-drivers.md)) |

Whoever needs one of them writes a card here. The first candidates are bonding and kernel TLS.

**Done when** the test asks for each of them in every way there is, and gets the answer of a Linux without it; `ip`, `systemd-networkd` and NetworkManager say clearly what is missing and set up the rest.

**Must catch** a family that is announced in `/proc/net/protocols` and doesn't work.

**State** open

### M11.25 A machine on the network

**After** M8.15, M11.13, M11.18

**Files** `tests/suites/network/first.py`, `scripts/try.sh`, `docs/`

**Do** Each part works in its own test. Now all of them together, the way somebody uses them, and with nothing but the files of a release:

- QEMU starts with a network card, and a port of the host leads to port 22 of npkos. `udhcpc` gets address, route and name server.
- `ssh` from the host opens a shell with a key, `scp` copies 1 GiB in each direction, and `top` works in the session.
- `apt` and `apk` install a package from an archive on the host, and `curl` gets a page over HTTPS from there. By hand the same from the Internet, with the usual certificates.
- `git clone`, `ping`, `dig`, `ss`.

The larger suites come with [M11.22](#m1122-the-network-against-its-suites).

**Done when** the test runs in CI in less than two minutes, and by hand 100 times in a row; a page in `docs/` says how to do this at home, and somebody else has followed it.

**Must catch** a network that is up and whose name server is missing. The test has to say which step failed, not only that time ran out.

**State** open

### M11.26 Folders on servers

**After** M10.18, M11.13, M11.14, M11.16

**Files** `docs/`, the package of [M10.18](10-storage.md), `research/`

**Read** `nfs(5)`, `mount.cifs(8)`; RFC 8881 (NFS 4.1); Microsoft's "[MS-SMB2]"

**Do** NFS and SMB come from Linux in the same kind of process as the file systems of M10.18. But this process needs a way to the server, and Linux as a library brings its own network. So it gets a TAP interface with a private address, and npkos passes its packets on with a translated one ([M11.16](#m1116-connections-and-translated-addresses)).

Try it on Linux first, and compare it with programs that need no kernel at all, `fuse-nfs` with `libnfs` and one with `libsmbclient`: which of them passes more tests, how fast each is, and how Kerberos gets its tickets. Write down why one was chosen.

`mount -t nfs` and `mount -t cifs` find it through helpers, `/sbin/mount.nfs` and `/sbin/mount.cifs`. So `/etc/fstab` and desktops work as usual.

**Done when** a folder of a Linux server over NFS 4.2 and one of Samba over SMB 3.1.1 are mounted from `/etc/fstab`; 10,000 files copied there and back are the same; a lock that npkos holds keeps a Linux away; the server is started again in the middle of a copy, and the copy goes on.

**Must catch** a server that never answers again: `SIGKILL` ends whoever waits, and `umount -f` works.

**State** open
