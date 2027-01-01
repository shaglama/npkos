# Faults during a word exchange

On 2027-01-01 I used QEMU 8.2.2 on a 16-vCPU Linux guest on an Intel Xeon
Gold 6146 at 3.20 GHz. Each Q35 test guest had one processor and 128 MiB.
The KVM runs used nested virtualization.

```sh
scripts/build.sh -O0 tests/kernel/copy_test.npk
scripts/build.sh -O2 tests/kernel/copy_test.npk
scripts/boot-test.py --cpu max 'program copy ranges'
scripts/boot-test.py --cpu qemu64 'program copy ranges'
scripts/boot-test.py --kvm 'program copy ranges'
```

The [probe](../src/nucleus/copy_probe.npk) leaves page zero writable and
page one absent. With a spin lock held it reads the first word of page
one and tries to exchange zero for 99. Both operations must report
`EFAULT`. Neither can wait for a page while the caller holds the lock.

Initially the [fault classifier](../src/floor/x86_64/copy.asm) accepted only
supervisor write faults at the locked instruction. KVM passed at both
levels. On both TCG models the exchange reached the panic handler at
`smap_exchange+4` with CR2 and RDI equal to 4096 and error code zero.
That code describes a supervisor read of a missing page. The instruction
starts at its LOCK prefix, four bytes from the patch start.

The exchange now accepts codes 0, 2 and 3 at that exact instruction.
A read protection fault (1) still goes to the normal handler. An aligned
load accepts only 0 and 1. Both sites require the kernel code selector,
a program root and CR2 equal to the aligned program operand. A
[synthetic frame](../tests/kernel/copy_test.asm) on the test's own stack
exercises codes 0 through 31 at both instruction addresses, including
the codes the current machine doesn't produce. The test checks both RIP
and RAX for the exact recovery or unchanged refusal. The byte copies
keep their direction and count checks.

On a fault the saved accumulator becomes 2³² before the return through
the access flag clear. Otherwise the interrupted comparison could appear
to have observed the expected value. Skipping that store for exchanges
failed the hole, read-only and synthetic frame checks in all six boots.
The real read-only case tries both a match and a mismatch because
[CMPXCHG](https://intel.github.io/SDM/instruction/CMPXCHG.html) needs
a writable destination for both.

I also linked separate test images with one fault return changed at a
time. Adding three to the address of `smap_peek.done` or
`smap_exchange.done` skipped CLAC. The missing-page check failed for
both images at both levels on `max` and KVM. Skipping the exchange clear
also failed the read-only case. On `qemu64` the skipped instruction was
a no-op, so the live access flag stayed clear. Checking RIP still caught
both changes at both levels. The normal images passed with SMAP enabled
and masked.
