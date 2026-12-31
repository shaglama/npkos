#!/usr/bin/env bash
# Run everyday programs under strace: trace.sh DIRECTORY
# It writes one trace per program there. count.py makes the table from them.
# A program that is not installed is left out. Everything happens in DIRECTORY, except that
# 14-git reads this repository. 12-curl and 18-ssh fail on purpose: nobody listens there.
set -uo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
llvm=${LLVM_BIN:-/usr/lib/llvm-20/bin}
npk=$repo/.tools/npk
mkdir -p "$1" && cd "$1" || exit 1

"$npk/npkc" "$repo/research/linux-programs/hello.npk" -o hello.ll
"$llvm/llc" -filetype=obj -relocation-model=static hello.ll -o hello.o
"$llvm/ld.lld" -static -o hello hello.o "$npk/npkrt.o"
printf '#include <stdio.h>\nint main(void) { puts("hi"); return 0; }\n' > t.c
gcc -static -o t_static t.c
gcc -o t_dynamic t.c
mkdir -p src session && chmod 700 session
printf 'int f(int x) { return x; }\n' > src/f.c
printf 'int f(int);\nint main(void) { return f(0); }\n' > src/m.c
printf 'm: m.o f.o\n\tgcc -o m m.o f.o\n' > src/Makefile
printf 'cmake_minimum_required(VERSION 3.20)\nproject(x C)\nadd_executable(x m.c f.c)\n' > src/CMakeLists.txt
seq 1 200000 > numbers
truncate -s 64M disk

run() { # run NAME PROGRAM...: trace it, for at most $limit seconds
    command -v "$2" > /dev/null || { echo "$1: no $2 here"; return; }
    timeout "${limit:-40}" strace -f -qq -o "$1.trace" "${@:2}" > /dev/null 2>&1 < /dev/null
    echo "$1: $?"
}

run 01-nitpick-static ./hello &
run 02-c-static ./t_static &
run 03-c-dynamic ./t_dynamic &
run 04-busybox-sh busybox sh -c 'ls -l / | wc -l; echo $((1+2)) > x; cat x; rm x; sleep 0.01' &
run 05-bash bash -c 'for i in 3 1 2; do echo $i; done | sort > /dev/null; f() { local a=$1; echo $a; }; x=$(f 5); test -f /etc/passwd && cd /tmp && pwd' &
run 06-coreutils sh -c 'ls -lR /etc/apt; cp /etc/passwd p; mv p q; chmod 600 q; ln -s q l; stat q; df .; du -s src; touch q; rm q l; mkdir d; rmdir d; date; id; uname -a; ps aux; head -c 9 /dev/urandom' &
run 07-npkc "$npk/npkc" "$repo/research/linux-programs/hello.npk" -o o.ll &
run 08-gcc gcc -O2 t.c -o t2 &
run 09-python python3 -c 'import json,ssl,sqlite3,subprocess,threading; threading.Thread(target=print).start(); subprocess.run(["true"])' &
wait
run 10-git git clone -q "$repo" copy &
run 11-perl perl -e 'open F, "/etc/passwd"; print <F>; system("true")' &
run 12-curl curl -s http://127.0.0.1:9/ &
run 13-node node -e 'require("fs").readFileSync("/etc/passwd"); setTimeout(()=>{},5)' &
run 14-gdb gdb -nx -batch -ex run ./t_dynamic &
run 15-text-tools sh -c 'tar cf t.tar /etc/apt && tar xf t.tar && find etc -name "*.list" | xargs -r grep -c deb; awk "{s+=\$1} END {print s}" numbers; sort -R numbers | uniq | wc -l' &
run 16-ps-top sh -c 'ps aux; top -b -n1; free; uptime; lscpu; vmstat 1 1' &
run 17-ip-ss-ping sh -c 'ip addr; ip route; ss -tlnp; ping -c1 127.0.0.1' &
run 18-ssh sh -c 'ssh-keygen -q -t ed25519 -N "" -f key; ssh -o BatchMode=yes -p 9 127.0.0.1 true' &
wait
run 19-rsync rsync -a src/ dst/ &
run 20-make-cmake sh -c 'make -j4 -C src; cmake -S src -B bld && cmake --build bld -j4' &
run 21-bwrap bwrap --ro-bind / / --proc /proc --dev /dev --unshare-all true &
run 22-strace strace -f -o /dev/null sh -c 'true | true' &
run 23-less-man sh -c 'printf q | script -qc "less numbers" /dev/null; printf q | script -qc "man ls" /dev/null' &
run 24-apt-dpkg sh -c 'apt list --installed; dpkg -l; apt-cache show bash' &
run 25-disk-tools sh -c 'mkfs.ext4 -q -F disk; e2fsck -fy disk; lsblk; mount; dd if=/dev/zero of=z bs=1M count=8 oflag=direct; losetup -a' &
run 26-compress sh -c 'xz -T4 -k numbers; zstd -q -T4 numbers; gzip -k numbers; sha256sum numbers; openssl genrsa 2048' &
run 27-llvm sh -c "$llvm/llc -O2 hello.ll -o h.s; $llvm/llvm-mc -filetype=obj h.s -o h.o; $llvm/ld.lld -r h.o -o h2.o" &
run 28-qemu-kvm qemu-system-x86_64 -nodefaults -machine q35 -m 64M -display none -serial stdio -no-reboot -device isa-debug-exit,iobase=0x501,iosize=4 -accel kvm -cpu host -kernel "$repo/build/O2/npkos.elf" &
wait
limit=4 run 29-xvfb Xvfb :97 -nolisten tcp &
limit=4 run 30-dbus dbus-daemon --session --nofork --print-address &
XDG_RUNTIME_DIR=$PWD/session limit=4 run 31-pipewire pipewire &
limit=30 run 32-chrome google-chrome --headless=new --disable-gpu --user-data-dir="$PWD/chrome" --no-first-run --dump-dom 'data:text/html,<p>hi' &
wait
