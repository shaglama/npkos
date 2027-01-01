# Detours

Places where npkos does something in a roundabout way because Nitpick or its tools can't do it directly yet. Each one says when it can go. Whoever updates the compiler in `.github/ci/pins.env` goes through this list ([M19.10](steps/19-self-hosting.md)).

Add a line with each new detour, in the same pull request. The findings have the reasons and a small program for each.

## In the code today

| | Detour | Where | Costs | Can go when |
| :--- | :--- | :--- | :--- | :--- |
| W01 | The stack check's `%fs` becomes `%gs` in LLVM's assembly text | `scripts/build.sh` | a step of the build | [N01](../research/findings.md#n01-a-program-cannot-say-where-its-stack-limit-is): `npkc` has an option for it |
| W02 | A script looks for the words that belong to raw memory | `scripts/check-repo.py` | it reads text, not meaning | [N02](../research/findings.md#n02---extra-pickyno-wild-and-no-sys-are-specified-but-not-built): `--extra-picky=no-wild` and `no-sys` work for each module |
| W03 | Every name is imported by itself | all modules | long import lines | [N04](../research/findings.md#n04-a-wildcard-import-costs-time-that-grows-with-the-square-of-the-names): wildcards are fast. Even then, names say more |
| W04 | A hidden owning string releases a token on every exit | [hold.npk](../src/nucleus/hold.npk) | 24 bytes per owner and a [check of the compiler's layout](../scripts/check-holds.py) | [N07](../research/findings.md#n07-a-type-cannot-say-what-happens-when-a-value-goes-away): a type can name a function for its end |
| W05 | Give each shared type a private typed accessor | [Shared objects](../src/nucleus/shared/ref_probe.npk) | One checked function per type | [N08](../research/findings.md#n08-generic-code-cannot-point-to-a-type-that-holds-a-list) allows generic pointer conversions for types with a `List` |
| W06 | Put a hidden trait object in its own shared structure | [Sample source](../src/nucleus/shared/samples.npk) | A wrapper around each method | [N09](../research/findings.md#n09-a-type-that-is-nested-too-deeply-is-refused-as-if-it-held-a-list) permits deeper types |
| W07 | Keep frames for infallible allocations and preallocate a block before a compiler call that must be able to refuse | [Reserve](../src/nucleus/reserve.npk) and [fallible lists](../src/nucleus/storage.npk) | 1/256 of RAM bounded to 2–64 MiB, one live reservation per context and matching the prelude's growth rules | [N10](../research/findings.md#n10-memory-that-runs-out-is-always-the-end) is resolved for lists and strings |
| W08 | Full-width results go through a pointer, and kernel addresses can omit the high bit | `src/nucleus/door.npk` and `floor.ll` | extra storage until inlining | [N11](../research/findings.md#n11-a-machine-operation-cannot-return-a-number-below-zero): a form of `sys` that returns the plain value |
| W09 | Each access to a device's register is an operation of the door | `src/nucleus/door.npk` and `floor.ll` | one wrapper for each width | [N06](../research/findings.md#n06-a-read-from-a-device-can-disappear): volatile loads and stores |
| W10 | `raw data(@h)` instead of `h.data()` | [lock.npk](../src/nucleus/lock.npk) | explicit argument | [N12](../research/findings.md#n12-a-generic-function-cannot-be-called-with-a-dot) allows generic calls with a dot |
| W13 | Each part of the kernel gets a small test kernel | `tests/kernel/` | a separate link and boot for each | compiling large kernels is fast enough to run the tests together |
| W14 | LLVM merges repeated constants before linking | `scripts/build.sh` | one pass over globals | [N14](../research/findings.md#n14-duplicate-constants-at--o0) is resolved by a common linker setting |
| W15 | LLVM gets the missing `noinline` attributes for token cleanup and two test images | `scripts/build.sh` | eight function names to keep in sync | [N15](../research/findings.md#n15-noinline-is-missing-from-the-llvm-output) is resolved and the optimized heap still calls token cleanup separately and the stack probes, breakpoint and three-caller trace still work at both levels |
| W16 | The host test supplies slices of lists to a separate function that builds the map | `tests/host/memory_map_test.npk` | buffer setup in the test | [N16](../research/findings.md#n16-reading-a-field-can-load-the-whole-structure-in-llvm-ir) is resolved and large inline arrays compile efficiently at both levels |
| W17 | The door provides an atomic release store for spin locks | `src/nucleus/spin.npk` and `floor.ll` | one machine operation and a check of the linked IR | a Nitpick intrinsic can express the release store ([N20](../research/findings.md#n20-atomic-stores-and-spin-locks)) |
| W18 | Bind each local lock and guard once. Keep an atomic field in guards and private pages to prevent replacement through a pointer | [The checker](../scripts/check-repo.py) and the [guard](../src/nucleus/lock.npk) and [page](../src/nucleus/page.npk) types | An extra field and a rule about named bindings | [N21](../research/findings.md#n21-assigning-a-new-guard-while-its-data-is-borrowed) is resolved for direct assignments and aliases |
| W19 | Read the two slot addresses into scalar locals before returning a paired guard | [lock.npk](../src/nucleus/lock.npk) | Two bindings | the compiler accepts direct field reads in [N22](../research/findings.md#n22-a-copied-number-can-make-a-returned-borrow-fail) |
| W20 | A branch returning an empty slice of a hidden field ties a private slice to its owner | [page_bytes](../src/nucleus/page.npk) | One byte in the owner and a branch | the compiler can express the lifetime in [N23](../research/findings.md#n23-tying-a-raw-slice-to-its-owner) and still refuses an escaping slice or subslice |
| W21 | Check shared fields, reference assignments and whole stores through pointers and accessor results. Keep an atomic marker on `Ref` | [The reference](../src/nucleus/ref.npk) and [checker](../scripts/sharing.py) | Restricted forms and manual review of indirect aliases | the compiler enforces the same ownership and shared mutation rules, including [N24](../research/findings.md#n24-replacing-a-reference-or-a-whole-shared-object) |
| W22 | Bind a returned pointer before taking a field address | [References](../tests/accept/references.npk) | One local and a repository check | the compiler keeps the borrow through the [inline form](../research/findings.md#n25-an-inline-dereference-can-lose-the-borrow) |
| W23 | Move a job's `Kept` out of a single-element list. Keep submission private and check for borrowed fields | [Jobs](../src/nucleus/jobs.npk) and [checker](../scripts/sharing.py) | One reserved block per waiting job and manual review of indirect borrows | the compiler supports taking an owner through a borrowed slot and enforces the [job lifetime](../research/findings.md#n28-moving-a-job-between-threads) |
| W24 | Take a reference to a fixed join handle under the exchange lock | [Peer join test](../src/nucleus/job_probe.npk) | One shared object per transferred handle in this test | a [popped owner](../research/findings.md#n29-returning-a-popped-owner-through-a-guard) can leave the guard's scope safely |
| W25 | Store the key and position in one slice of entries | [Ready queue](../src/kernel/turns.npk) | Two indices into the same slice | the compiler accepts [independent mutable slices](../research/findings.md#n30-writing-through-one-of-two-slices) in one returned structure |
| W26 | Divide a wide dividend by shifts and subtraction | [Clock scale](../src/formats/scale.npk) | Up to 64 steps outside the read path | [N27](../research/findings.md#n27-wide-division-needs-runtime-helpers) is resolved for both quotient and remainder at both levels |
| W27 | Borrow the shared page once and pass its address to private callbacks | [KVM clock](../src/nucleus/kvm.npk) | Restricted imports and a manual lifetime check | repeated calls through a function parameter can take the pointer directly ([N32](../research/findings.md#n32-repeating-a-call-through-a-function-parameter)) |
| W28 | Pass a fresh counted owner to each attempt | [Initialization probe](../src/nucleus/once_probe.npk) | An extra reference per call in the test | the maker can take the job's existing field on both calls ([N32](../research/findings.md#n32-repeating-a-call-through-a-function-parameter)) |
| W29 | Bind an unused enum field by name | [Locality](../src/formats/locality.npk) | An extra name in a pattern | the compiler accepts two discards in one pattern ([N33](../research/findings.md#n33-underscores-in-an-enum-pattern)) |
| W30 | Prefix header constants with `LINUX_` | [ABI generator](../scripts/abi.py) | Longer names | a freestanding prelude leaves [the header names](../research/findings.md#n34-linux-constants-in-the-prelude) free |

## Planned

These come with the cards that need them. Move a line up when its code is merged, and correct it if it turned out differently.

| | Detour | Comes with | Can go when |
| :--- | :--- | :--- | :--- |
| W11 | Functions for strings are taken out of the compiler's runtime with `llvm-extract` | [M2.13](steps/02-memory.md) | the compiler ships them as a part of their own |
| W12 | Every test kernel lists all errors in its `failsafe`; a script writes the list | [M1.9](steps/01-machine.md) | one module can handle errors for several roots |
