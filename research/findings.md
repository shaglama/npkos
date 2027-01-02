# What npkos found out about Nitpick

For the people who work on the compiler. Each finding has a program that shows it, what npkos does instead, and what would let us stop doing that. A number is never used twice. A finding that is settled stays, with the compiler commit that settled it.

Seen with compiler `2ab8d2c4` unless a line says otherwise.

## N01: a program cannot say where its stack limit is

Every function compares the stack pointer with `%fs:0x70`. LLVM chooses that place for Linux targets. A kernel wants `%fs` left to the user's program, whose thread pointer it is, and keeps its own data at `%gs`.

- **To see it**: compile anything and look for `cmpq %fs:112, %rsp` in the assembly.
- **What npkos does**: `scripts/build.sh` lets LLVM write assembly text, changes the segment in exactly this instruction, and stops if any other `%fs` is left.
- **What would help**: an option of `npkc` for the segment and the offset, which needs a check that `npkc` emits itself or a change in LLVM.

## N02: `--extra-picky=no-wild` and `no-sys` are specified, but not built

[BUILTIN_REFERENCE.md](https://github.com/alternative-intelligence-cp/nitpick/blob/2ab8d2c4b258d516400371dc8211d513b915d3cf/meta/specs/BUILTIN_REFERENCE.md) says that they ban manual memory and direct system calls. The compiler knows only `no-wildx`.

- **To see it**: `npkc a.npk --extra-picky=no-sys` answers `unknown argument`.
- **What npkos does**: `scripts/check-repo.py` looks for the words that belong to raw memory outside of `src/nucleus/`.
- **What would help**: both options, and a way to allow them for some modules, since a kernel has modules of both kinds.

## N03: an example of `#wild_ptr` in the reference does not compile

Section 1.5 of `MEMORY_REFERENCE.md` has `wild int8->:page = #wild_ptr<int8->>(addr);`. The compiler refuses it with ``expected `int8->`, found `int8->->` ``. `BUILTIN_REFERENCE.md` has the form that works, `#wild_ptr<int8>(addr)`.

The element can itself be atomic. [The page table editor](../src/nucleus/edits.npk) uses `#wild_ptr<atomic<uint64>>(at) =>! atomic<uint64>->` on an aligned entry in RAM. On 2026-12-31 on an Intel Xeon Gold 6146, `scripts/build.sh -O2 tests/kernel/flush_test.npk` and the same command with `-O0` both gave `cmpxchg` with `seq_cst` for success and failure in `npk.edits.replace` in the generated `flush_test.ll`. Both assembly files contained `lock cmpxchgq` for that function. Device registers still require the door ([N06](#n06-a-read-from-a-device-can-disappear)).

## N04: a wildcard import costs time that grows with the square of the names

`use "./a.npk".*;` asks for each symbol of `a` by its position, and [each answer walks the list of symbols twice](https://github.com/alternative-intelligence-cp/nitpick/blob/2ab8d2c4b258d516400371dc8211d513b915d3cf/src/frontend/symbols.npk#L1351). The names that `a` imported itself are in the list, too.

- **To see it**: generate modules of 100 one-line functions each, where every module imports the ten before it, and time `npkc`. On an Intel Xeon Gold 6146, 31 December 2026:

  | Modules | `use "./m1.npk".*;` | `use "./m1.npk".{f1_0, f1_1};` |
  | --: | --: | --: |
  | 50 | 16.2 s | 1.4 s |
  | 100 | 34.2 s | 2.1 s |
  | 200 | 70.9 s | 4.1 s |

  In a real program, npkdebug with 26,000 lines, `npkc` spent 36 of 60 samples in these two functions.
- **What npkos does**: it imports by name. `scripts/check-repo.py` refuses a wildcard.
- **What would help**: a walk over the list from one end to the other, or an array of the symbols of a scope.

## N05: a generic function used as a value has no code

The compiler accepts the name of a generic function where a function value is expected. It writes the address of `npk.n05.work` into the program, but no function of that name.

- **To see it**: compile this, and look for a definition of `@"npk.n05.work"` in the output. There is none, so the linker stops with an undefined symbol.

  ```nitpick
  mod:n05;

  struct:Work = { func NIL(int64) never fails:run; };
  func:work<T> = NIL(int64:_~n) never fails { pass NIL; };

  func:main = int32(cstring[]:argv) {
      Work:w = Work{ run: work };
      drop w.run(argv.len);
      exit 0i32;
  };
  ```

- **What npkos does**: it uses a trait object where a kernel in C would use a table of functions.
- **What would help**: a refusal, or the instance that the expected type asks for.

## N06: a read from a device can disappear

A load through a `wild` pointer is an ordinary load for LLVM. If nobody uses the value, the load goes away, and two loads may become one. For a device, reading is an action.

- **To see it**: at `-O2`, this function is empty.

  ```nitpick
  pub func:clear_status = NIL(int64:address) never fails {
      wild uint32->:status = #wild_ptr<uint32>(address);
      discard(<-status);
      discard(<-status);
      pass NIL;
  };
  ```

- **What npkos does**: every access to a device's registers is an operation of the door, with a `volatile` load or store in the floor.
- **What would help**: `#volatile_load` and `#volatile_store`, or a `volatile` pointer type.

## N07: a type cannot say what happens when a value goes away

Only the compiler's own types have an end that runs code. A guard, a counted reference or a page of memory needs one as well.

- **What npkos does**: such a value holds a `string` whose text is the thing to give back, as [described here](2026-12-31-a-kernel-in-nitpick.md#owners-that-give-something-back). It costs 24 bytes where 8 would do, and everything goes through one function that first has to find out what it got. An `OwnedFd` would work, too, but has room for 31 bits only, and may not sit in a type that generic code points to.
- **What would help**: a function that a structure names for its end, called wherever the compiler frees a string today.

At pin `2ab8d2c4` the [hold test](../src/nucleus/hold_probe.npk) moves a structure containing a hidden string into a growing `List`. The generated list cleanup drops every occupied element before freeing its buffer. [The IR check](../scripts/check-holds.py) follows the wrapper's field drop to the capacity test and the call to `npk_dalloc`.

## N08: generic code cannot point to a type that holds a `List`

`NITPICK-TYPE-107` refuses a generic function that contains `wild`, `=>!` or `#wild_ptr` for any type argument that holds a `List`, a trait object or an `OwnedFd`. The rule prevents a borrowed address from hiding in raw memory, but a `List` owns its memory.

- **To see it**: `at` compiles for a `Table` without the list.

  ```nitpick
  struct:Place<T> = { int64:address; };
  func:at<T> = T->(Place<T>->:p) never fails { pass #wild_ptr<T>(p.address) =>! T->; };
  struct:Table = { List<int64>:entries; };
  // …
  Place<Table>:p = Place{ address: argv.len };
  Table->:t = raw at(@p);
  ```

- **What npkos does**: each shared type has its own [typed accessor](../roadmap/patterns.md#a-shared-object) in a fixed form.
- **What would help**: to let a `List` count as an owner here, as a `string` does.

## N09: a type that is nested too deeply is refused as if it held a `List`

To know whether a change can move something that a pointer points to, the compiler walks through the type. It stops after eight steps, and then assumes the worst.

- **To see it**: this compiles. With one more level, an `S6` around the `S5`, it is refused with `NITPICK-BORROW-015`: "this write-capable access of `o` conflicts with the pointer into an element of the `List`". There is no `List` in the program.

  ```nitpick
  struct:S1 = { int64:n; };
  struct:S2 = { S1:inner; };
  struct:S3 = { S2:inner; };
  struct:S4 = { S3:inner; };
  struct:S5 = { S4:inner; };
  struct:State = { int64:position; S5:deep; };
  struct:Open = { State:state; };

  func:state_of = State->(Open->:o) never fails { pass @o.state; };
  func:position_of = int64->(State->:s) never fails { pass @s.position; };

  func:advance = int64(Open->:o) never fails {
      State->:s = raw state_of(o);
      s.position += 1i64;
      int64->:n = raw position_of(s);
      <-n = 2i64;
      pass s.position;
  };
  ```

- **What npkos does**: its own types are flat, and a function that changes a deep state takes a pointer to that state.
- **What would help**: a deeper walk, since the answers are remembered anyway, or a message that says it was the depth.

## N10: memory that runs out is always the end

`List`, `string_concat`, text in backquotes and trait objects stop the program with `HeapOom` when there is no memory. There is no form that returns an error. A program may live with that. A kernel must not stop because a user asked for too much.

A nonempty `string_slice` also needs heap space for an owned copy. [The command line parser](../src/formats/words.npk) takes ranges of a `fixed uint8[]` view to borrow the input instead. These views can travel back to the caller in a structure when the caller owns the bytes.

In the [pinned runtime](https://github.com/alternative-intelligence-cp/nitpick/blob/2ab8d2c4b258d516400371dc8211d513b915d3cf/runtime/npkrt.ll#L5980-L6276), `npk_alloc` and `npk_alloc_managed` share a size check. The unsigned upper bound also rejects negative inputs. `npk_calloc` rejects either negative operand even when the other is zero, then checks the product for overflow. `npk_ralloc(null, n)` makes a fresh allocation, including for zero. Resizing an existing block to zero and passing null to `npk_dalloc` both trap. The runtime avoids the heap mutex during `failsafe`. Keep the [kernel panic path](../src/kernel/panic.npk) independent of allocation and release.

At `2ab8d2c4`, [the prelude](https://github.com/alternative-intelligence-cp/nitpick/blob/2ab8d2c4b258d516400371dc8211d513b915d3cf/src/prelude/prelude.npk#L2280-L2320) allocates at least one slot for `list_init`. A vacant list can also have capacity zero. `list_reserve` takes a count **in addition** to the length. On a nonempty list of length 6 and capacity 8, requesting 3 more slots allocates space for 16. The [fallible wrappers](../src/nucleus/storage.npk) in [M2.12](../roadmap/steps/02-memory.md#m212-when-memory-runs-out) reserve that exact allocation before the call. They reject zero-sized element types because the next growth of a live list would ask `npk_ralloc` for zero bytes.

To check what [M2.13](../roadmap/steps/02-memory.md) needs, run the following from npkos with `runtime` pointing to the pinned compiler's `runtime/npkrt.ll`. With LLVM 20.1.8 the undefined names are `memcpy`, `npk_alloc_internal`, `npk_heap_bad` and `npk_quarantine`. The last one is a variable read by the optional check for poisoned bytes.

```sh
mkdir -p build
llvm=${LLVM_BIN:-/usr/lib/llvm-20/bin}
"$llvm/llvm-extract" --func=npk_string_concat --func=npk_string_slice --func=npk_int_to_string \
    "$runtime" -o build/strings.bc
"$llvm/llvm-nm" --undefined-only build/strings.bc
```

The [build](../scripts/toolchain.sh) extracts each function separately with the relative path `runtime/npkrt.ll`. LLVM records that path in the bitcode. Passing an absolute path would make the hash depend on the temporary checkout. Only concatenation needs all four symbols. The other two functions have just `npk_alloc_internal` in the output of `llvm-nm`. Slicing also calls LLVM's byte-copy intrinsic.

The pinned runtime returns an empty concatenation or slice with capacity zero. Integer conversion keeps its digits at the base of a 24-byte allocation, including for the smallest signed integer. [The guest](../tests/kernel/text_test.npk) checks the live counts during and after each operation. A [borrowed string](../src/nucleus/text_probe.npk) can use a local slice's `.ptr` and `.len` together. Neither borrowed header outlives its source.

- **What npkos does**: sizes that a user chooses go through [fallible storage](../src/nucleus/storage.npk). Small compiler blocks may use a reserve.
- **What would help**: `list_try_push` and `list_try_reserve`, a string builder that can fail, and a fallible way to make a trait object.

## N11: a machine operation cannot return a number below zero

`sys` takes every negative result for an error, as Linux's system calls mean it. Addresses in a kernel are negative numbers, and so is every second random or 64-bit value of the hardware.

- **What npkos does**: such an operation writes its result through a pointer to a local variable, or leaves out the top bit, which the caller puts back.
- **Kernel addresses** have a further constraint. In `address_of<T>(T->:place)`, giving `sys` both the pointer parameter and `@value` for a local output is refused (`NITPICK-BORROW-002`). The compiler cannot tell that the operation never stores the local pointer through the parameter. The [floor](../src/floor/x86_64/floor.ll) checks bit 63 before clearing it, and [the caller](../src/nucleus/door.npk) sets it again.
- **What would help**: a second form that returns the plain value.

## N12: a generic function cannot be called with a dot

`b.inside()` finds an ordinary function `inside`, but not a generic one: `NITPICK-TYPE-007`, "expected `Box<T>->`, found `Box<int64>`". `inside(@b)` works.

- **To see it**: `func:inside<T> = T->(Box<T>->:b) never fails { pass @b.value; };` with `struct:Box<T> = { T:value; };`.
- **What npkos does**: it writes `raw data(@guard)`.
- **What would help**: the same deduction as in an ordinary call, or a message that says why not.

## N13: the linkers place an orphan global offset table differently

A weak function may be absent. When the floor tests its address against zero, LLVM can load that address from a global offset table (`.got`). The kernel's linker script has no rule for that section. With npkld `899f075a` it went after `.rodata` in the read-only segment. With LLD 20.1.8 it went after `.bss` in the writable segment.

- **To see it**, remove `dso_local` from the declaration of `test_sys6` in [floor.ll](../src/floor/x86_64/floor.ll). Run `scripts/test.sh` and compare `readelf -WS build/O0/npkos{,.reference}.elf`. The first image comparison fails.
- **What npkos does** is tell LLVM that the symbol can only come from this image. The address then fits in the instruction, and neither linker needs the table. A kernel without test assembly still sees zero.
- **What would help** if a future kernel needs the table is to give it an explicit place in the linker script and check both images again.

## N14: duplicate constants at -O0

The [test for named checks](../tests/kernel/check_test.npk) says `"text"` three times. LLVM 20.1.8 can put all three copies in `.rodata.cst4`, a section that lets the linker merge identical entries. npkld `899f075a` keeps one copy even with `-O0`. LLD with `-O0` keeps all three. Both choices work separately, but the addresses in the images can differ.

- **To see it**, remove `,constmerge` from [build.sh](../scripts/build.sh), run `scripts/test.sh` and look at the ends of `objdump -s -j .rodata build/O0/check_test{,.reference}.elf`.
- **What npkos does** is run LLVM's `constmerge` pass after unused globals are removed, at both levels. This leaves the image comparison intact.
- **What would help** is an option to give both linkers the same rule for merging and ordering these constants.

## N15: noinline is missing from the LLVM output

The pinned compiler accepts `noinline` on a function. Its LLVM definition has no `noinline` attribute. In the [interrupt stack test](../tests/kernel/interrupt_stack.npk), LLVM at `-O2` inlined both helpers into the inspector. The inspector then checked for a 40 KiB frame even on the path that needed only 20 KiB.

- **To see it**, run `.tools/npk/npkc tests/kernel/interrupt_stack.npk -o build/probe.ll` and look at the definition of `npk.interrupt_stack.twenty`. Even a function this small shows the omission.

  ```nitpick
  noinline func:separate = int64(int64:n) never fails { pass n; };
  ```

- **What npkos does** is give LLVM the attribute by name through `forceattrs` in [build.sh](../scripts/build.sh). One test checks both stack sizes. Another places a hardware breakpoint on the call to `registers` and checks the frame chain through three Nitpick callers. In kernels with the heap, keeping [return_token](../src/nucleus/tokens.npk) separate also keeps the unmap's register saves out of the ordinary free path.
- **What would help** is for `npkc` to emit the attribute. The test should still check how much stack the optimized code actually uses.

## N16 Reading a field can load the whole structure in LLVM IR

Reading `t.count` through a pointer to a table gives LLVM a load of the entire table followed by `extractvalue`. This matters for a memory map with thousands of entries. LLVM can discard the other fields, but it must first process the large aggregate. The final instruction in this example reads just the count.

- **To see it**, save this as `build/field.npk` and append the `failsafe` from [memory_map_test.npk](../tests/host/memory_map_test.npk).

  ```nitpick
  mod:field;
  struct:Table = { uint64[4096]:items; int64:count; };
  func:amount = int64(Table->:t) never fails { pass t.count; };
  func:main = int32(cstring[]:_~argv) {
      Table[1]:t = [];
      exit (raw amount(@t[0])) =>! int32;
  };
  ```

  On 2026-12-31 on x86-64 (Intel Xeon Gold 6146, KVM), `.tools/npk/npkc build/field.npk -o build/field.ll` gave `load %"npk.field.Table"` in `npk.field.amount`. With `/usr/lib/llvm-20/bin/llc -O0 build/field.ll -o build/field.s` the read became `movq 32768(%rax), %rax`.
- **What npkos does** is keep counts beside slices in [the map](../src/formats/memory_map.npk). The caller supplies storage. The host test fills lists and passes slices to `run_cases`. Constructing the map from those slices there also avoids `NITPICK-BORROW-015` when the compiler sees a write through the map and the original list in the same scope.
- **What would help** is to address the field first and load only that field.

On 2026-12-31 on an Intel Xeon Gold 6146, the larger case in [the stack test](../src/nucleus/stack_probe.npk) reached an LLVM 20.1.8 crash. Replacing `(<-serial) == ~0u64` with `s.area_serial == ~0u64` in `rollback` and running `scripts/build.sh -O0 tests/kernel/stack_areas.npk` produced a whole `KernelState` load. `llc` stopped in X86 instruction selection for `npk.stack_probe.rollback`. Taking the field address first passes at both optimization levels.

On 2027-01-01, `scripts/build.sh -O0 tests/kernel/once_test.npk` with compiler `2ab8d2c4` gave `load %"npk.once.Once<Pair>"` before `wake_all(item.pending)`. The same happened when registering on the list. The extra fields include the atomic state and the slot a worker may be filling. [Once](../src/nucleus/once.npk) takes the field address first and [CI](../scripts/check-once.py) checks both levels for the aggregate load.

## N17 An uncalled function can add an error to failsafe

The pinned compiler includes a panic from an uncalled function in a module imported only for its error name. This is a conservative result from the reachability check. It affects which errors a kernel must acknowledge, even if LLVM will remove the function.

Save the following in `build/requests.npk`.

```nitpick
mod:requests;
pub error:EarlyClosed;
pub func:unused = NIL() never fails { !!! EarlyClosed; };
```

Save these lines in `build/example.npk` and append `failsafe` from [the frame map test](../tests/host/frame_map_test.npk).

```nitpick
mod:example;
use "./requests.npk".{EarlyClosed};
func:main = int32(cstring[]:_~argv) { exit 0i32; };
```

On 2026-12-31 on an Intel Xeon Gold 6146, `.tools/npk/npkc build/example.npk --reach build/list` reported `NITPICK-REACH-002` and listed `requests: EarlyClosed`. Removing the last line of `requests.npk` while keeping the import made the example compile.

[The panic handler](../src/kernel/panic.npk) imports [the error declaration](../src/nucleus/frame_errors.npk) separately from [the allocator](../src/nucleus/early.npk). Kernels that use the allocator name `EarlyClosed` in `failsafe`.

The same applies to `HeapBadHold`. Importing [runtime.npk](../src/nucleus/runtime.npk) in the panic handler makes even the early trap test acknowledge the heap and frame errors. A kernel that needs compiler allocation imports `HeapBadHold` from the runtime itself. The floor accepts the string cleanup references that the compiler emits at `-O0` in other images and traps on any actual release there.

## N18 Zeroed arrays respect sealed fields

The compiler refuses `[]` for an array whose elements have a field sealed by another module. This preserves the module's constructor rules even for an array of one element. [The page table probe](../src/nucleus/table_probe.npk) uses `apply` to obtain a `Batch` directly from the operation it tests.

There is a useful exception at pin `2ab8d2c4`. The prelude's `List` has sealed fields, yet `List<uint64>[1]:box = [];` produces a vacant element with count and capacity zero. An uninitialized local is refused on use with `NITPICK-ASSIGN-001`. [The boot test](../src/nucleus/reserve_probe.npk) checks the array form by asking for zero extra elements and then seven. The first operation leaves the capacity at zero and the second sets it to seven. Run `scripts/boot-test.py 'memory reserve under pressure'`. An [array of byte owners](../tests/refuse/zero_bytes.npk) still gets `NITPICK-TYPE-118`.

Save this in `build/m219/guarded.npk`.

```nitpick
mod:guarded;
pub struct:Token = { sealed int64:value; };
pub func:make_token = Token() never fails { pass Token{ value: 1i64 }; };
```

Save the next part in `build/m219/zeros.npk` and append `failsafe` from [the frame map test](../tests/host/frame_map_test.npk).

```nitpick
mod:zeros;
use "./guarded.npk".{Token, make_token};
func:main = int32(cstring[]:_~argv) {
    Token[1]:items = [];
    exit items[0].value =>! int32;
};
```

On 2026-12-31 on an Intel Xeon Gold 6146, `.tools/npk/npkc build/m219/zeros.npk -o build/m219/zeros.ll` reported `NITPICK-TYPE-118`. Initializing `items` with `[raw make_token()]` compiled.

An array of optionals can start empty. In the same example `Token?[1]:items = [];` starts with `items[0] == NIL`. Assign `items[0] = raw make_token();` before taking the value. [The area test](../src/nucleus/area_probe.npk) uses this form for 200 live owners at both optimization levels.

## N19 A pointer to a function value in a generic call

Save this as `build/parameter.npk` and append the `failsafe` from [the frame map test](../tests/host/frame_map_test.npk).

```nitpick
mod:parameter;
func:accept<T> = NIL(T->:place) never fails { pass NIL; };
func:callable = NIL(func int32() never fails:resume) never fails {
    drop accept(@resume);
    pass NIL;
};
func:done = int32() never fails { pass 0i32; };
func:main = int32(cstring[]:_~argv) { drop callable(done); exit 0i32; };
```

On 2026-12-31 on an Intel Xeon Gold 6146, `.tools/npk/npkc build/parameter.npk -o build/parameter.ll` reported `NITPICK-TYPE-007`. Both the expected and actual types print as `func int32() never fails->`. Supplying the type argument explicitly has the same result.

[The stack switch](../src/nucleus/door.npk) gives `@resume` directly to `sys` and uses the generic `address_of` for the array of integer addresses. The floor loads the function pointer before it changes stacks.

A function value can also be stored directly in a typed field. At pin `2ab8d2c4`, [PendingAreas](../src/nucleus/door.npk) originally had two integer fields and `func NIL() never fails:finish`. Its emitted LLVM type was `{ i64, i64, ptr }`. [The drain](../src/nucleus/deferred.npk) now uses `func NIL(bool) never fails` with a flag for a root switch. It copies the function to a local and calls it at both optimization levels. Only a nonempty queue supplies a valid function.

## N20 Atomic stores and spin locks

Nitpick's [atomic methods](https://github.com/alternative-intelligence-cp/nitpick/blob/2ab8d2c4b258d516400371dc8211d513b915d3cf/meta/specs/CONCURRENCY_REFERENCE.md#43-strict-sequential-consistency) specify sequential consistency. At pin `2ab8d2c4` a spin lock can use `word.compare_exchange(0i64, 1i64)` to acquire the word. The corresponding `word.store(0i64)` compiles to an exchange on x86-64. Unlocking needs to publish the critical section to the next successful acquisition.

To see the original store, run `git show b6323a8:src/nucleus/spin.npk`. With that version, `scripts/build.sh -O2 tests/kernel/heap_test.npk` on 2026-12-31 on an Intel Xeon Gold 6146 gave `seq_cst` for both operations in `build/O2/heap_test.ll` and `xchgq` for the unlock in `build/O2/heap_test.s`.

[The spin lock](../src/nucleus/spin.npk) now uses door operation 45 to store zero atomically with release ordering. The successful compare-and-exchange retains sequential consistency. [The check](../scripts/check-heap.py) inspects both sides in linked IR. The operation can go if a Nitpick intrinsic expresses this ordering directly. Ordinary stores to the lock word cannot substitute for an atomic release.

## N21 Assigning a new guard while its data is borrowed

At pin `2ab8d2c4`, `move(h)` while a pointer from `data(@h)` is live gives `NITPICK-BORROW-013`. But the compiler accepts `h = raw lock_take(second);` at the same point. The old guard's cleanup would release the first lock, leaving the pointer in use without the lock. Replacing the lock itself can overwrite its word and the protected value. This also works with a guard passed as a `move` parameter.

The [original model](https://github.com/shaglama/npkos/blob/60513293eb2a114d94400f7ea9fbae7f072815a2/tests/support/guard.npk) used an empty string for the owner and did no locking. The compiler tests now use the [kernel types](../src/nucleus/lock.npk). To reproduce both original cases from the repository root, use the same revision for the model and examples.

```sh
mkdir -p build/m210/{support,cases}
git show 6051329:tests/support/guard.npk >build/m210/support/guard.npk
for name in replace_guard replace_lock; do
    git show "6051329:tests/rules/$name.case" >"build/m210/cases/$name.npk"
    .tools/npk/npkc "build/m210/cases/$name.npk" --extra-picky=no-wildx -o "build/m210/$name.ll"
done
```

Both compiled on 2026-12-31 on an Intel Xeon Gold 6146. Making the guard `fixed` blocks `@h` itself (`NITPICK-TYPE-071`). [The repository check](../scripts/check-repo.py) requires a local `Held`, `HeldPair` or `Lock` to be initialized at its declaration and rejects later assignments, including assignments to parameters. This is a rule about named bindings. It cannot infer the contents of arbitrary structures or generic type arguments.

An [indirect store](../tests/refuse/overwrite_guard.npk) through a pointer to the guard also compiled with the prototype's two fields. A hidden `atomic<int8>` makes the compiler reject the whole store with `NITPICK-BORROW-016`. The lock word already provides that protection for `Lock`. Changing the marker to plain `int8` made the indirect store compile again. A compiler check for replacement of a borrowed owner, including through aliases, would let us drop these workarounds.

The same issue affects [paired guards](../src/nucleus/lock.npk). The [direct assignment](../tests/rules/replace_pair.case) compiles. The [indirect assignment](../tests/refuse/overwrite_pair.npk) gives `NITPICK-BORROW-016` with the atomic member and compiled in a disposable build with that member changed to `int8`.

## N22 A copied number can make a returned borrow fail

Save this as `build/m234/field.npk` after `mkdir -p build/m234`. The only pointer in the return value points into the caller's `Item`. The local supplies a number.

```nitpick
mod:field;
struct:Item = { int64:value; };
struct:Slot = { uint64:number; };
struct:View = { uint64:number; int64->:p; };

func:view = View(Item->:a) never fails {
    Slot:s = Slot{ number: 7u64 };
    pass View{ number: s.number, p: @a.value };
};
```

On 2026-12-31 on an Intel Xeon Gold 6146, `.tools/npk/npkc build/m234/field.npk --extra-picky=no-wildx -o build/m234/field.ll` gave `NITPICK-BORROW-001` on the return. Writing `uint64:n = s.number;` before it and returning `View{ number: n, p: @a.value }` compiled.

[Paired guards](../src/nucleus/lock.npk) copy both slot addresses into scalar locals for this reason. The workaround can go when the compiler accepts the direct reads and still refuses to return a pair with a local lock on the [left](../tests/refuse/escape_left.npk) or [right](../tests/refuse/escape_right.npk).

## N23 Tying a raw slice to its owner

A compile-only experiment for [M2.14](../roadmap/steps/02-memory.md#m214-pages-with-an-owner) uses the same lifetime branch as the [shared object accessor](../roadmap/patterns.md#a-shared-object). The compiler cannot infer ownership from a number used as an address. Passing the owner by pointer does not by itself tie the returned slice to that owner.

Save this as `build/m235/lifetime.npk`. The address stands for storage that the caller would have to validate and keep alive. This example checks types only.

```nitpick
mod:lifetime;

struct:Owner = { int64:address; uint8[1]:anchor; };

func:view = uint8[](Owner->:p) never fails {
    if (p.address == 0i64) { !!! Unreachable; }
    wild uint8[]:s = #wild_slice<uint8>(#wild_ptr<uint8>(p.address), 4096i64);
    pass s =>! uint8[];
};

func:escape = uint8[](int64:address) never fails {
    Owner:item = Owner{ address: address, anchor: [] };
    pass raw view(@item);
};
```

`.tools/npk/npkc build/m235/lifetime.npk --extra-picky=no-wildx -o build/m235/lifetime.ll` accepts the return from `escape`. Replace `!!! Unreachable;` with `pass p.anchor[0i64...0i64];` and it gives `NITPICK-BORROW-001` on that return. The branch makes the borrow visible even if a constructor rules out zero. It can go when the language can express that lifetime directly. The nucleus still has to establish the address, length and exclusive ownership.

[The page implementation](../src/nucleus/page.npk) now uses this branch. On 2026-12-31 on an Intel Xeon Gold 6146, `scripts/compile-test.py` refused [returning a private slice](../tests/refuse/return_page.npk) or [a subslice](../tests/refuse/page_subview.npk) with `NITPICK-BORROW-001`. Sharing, replacing the owner or replacing a box containing it while the slice was live gave `NITPICK-BORROW-015`. Replacing the empty-slice return with `!!! Unreachable;` in a disposable copy made all five compile.

The [indirect assignment](../tests/refuse/overwrite_page.npk) check is separate. Changing the page's hidden `atomic<int8>` marker to `int8` made it compile. The atomic member rules out whole stores through an alias ([N21](#n21-assigning-a-new-guard-while-its-data-is-borrowed)). To check either change against the original cases, run the following from the copy.

```sh
for name in return_page page_subview share_borrowed replace_page replace_boxed_page overwrite_page; do
    .tools/npk/npkc "tests/refuse/$name.npk" --extra-picky=no-wildx -o "build/$name.ll"
done
```

## N24 Replacing a reference or a whole shared object

At pin `2ab8d2c4`, the [guard assignment problem](#n21-assigning-a-new-guard-while-its-data-is-borrowed) also occurs with `Ref<T>`. The [model at #51](https://github.com/shaglama/npkos/blob/0e5edd8de8b5013f1cd0a866954f1be68ae27fcf/src/nucleus/shared/rule_probe.npk) had no constructor. This test compiles a function that takes its owners as arguments and never runs it.

```sh
mkdir -p build/m223
{
    echo 'mod:replacement;'
    git show 0e5edd8:src/nucleus/shared/rule_probe.npk | sed -n '/^trait:Shared/,/^func:none/p'
    sed -n '/^struct:Info/,$p' tests/rules/replace_reference.case
} >build/m223/replacement.npk
.tools/npk/npkc build/m223/replacement.npk --extra-picky=no-wildx -o build/m223/replacement.ll
```

On 2026-12-31 on an Intel Xeon Gold 6146 this compiled. The assignment can end the lifetime of the first object while `view` still points to it. The [repository rule](../scripts/check-repo.py) refuses the assignment, including the line break and comment. The marker alone cannot prevent direct assignment.

The marker does protect against a whole store through a pointer. Without it the [alias case](../tests/refuse/overwrite_reference.npk) compiled. With it the compiler gave `NITPICK-BORROW-016`. Use a payload with no atomic fields to test this. The compiler can already see an atomic in `T` through the zero-length array in `Ref<T>`.

A separate test, saved as `build/m223/whole.npk`, shows why checking each field is insufficient.

```nitpick
mod:whole;
struct:Info = { fixed int64:number; };
func:replace = NIL(Info->:target, Info:next) never fails {
    <-target = next;
    pass NIL;
};
```

`.tools/npk/npkc build/m223/whole.npk --extra-picky=no-wildx -o build/m223/whole.ll` accepted this too. The field is fixed within a value, but a caller can replace the value. Replacing a value [directly through the accessor](../tests/rules/overwrite_result.case) also compiled. [The shared type check](../scripts/sharing.py) rejects both that form and stores through named pointers to shared structures and implementations of their traits. This is a source convention. Reviewers still need to follow indirect aliases, enclosing objects and generic calls.

The model calls its trait `SampleSource` because `Reader` is already declared by the prelude (`NITPICK-RESOLVE-001`).

The compiler also accepts `# /* comment */ wild_ptr<int64>(address)`. The [boundary test](../tests/rules/split_pointer.case) uses a newline after the comment. Scan the two tokens together when looking for raw memory operations outside the nucleus.

## N25 An inline dereference can lose the borrow

On 2026-12-31 on an Intel Xeon Gold 6146, pin `2ab8d2c4` accepted a move of the owner while a guard into its payload was live. This example is compiled only.

```sh
mkdir -p build/m211
tail -n +2 tests/rules/inline_borrow.case >build/m211/drop_reference.npk
.tools/npk/npkc build/m211/drop_reference.npk --extra-picky=no-wildx -o build/m211/unchecked.ll
scripts/compile-test.py
```

The generated `bad` calls `lock_take`, then `lose`, then `data`. Naming the pointer first in [the compiler case](../tests/refuse/drop_reference.npk) makes the move fail with `NITPICK-BORROW-013`. [The repository case](../tests/rules/inline_borrow.case) checks the inline form. Bind a returned pointer to a local before taking the address of a field through it.

Two other limits affect the [reference API](../src/nucleus/ref.npk). Taking `@k.token` from a plain `Kept<T>:k` parameter gives `NITPICK-TYPE-085` because the parameter is lent. Pass the hold by value to `hold_slot` to read its length. Returning a guard taken through a local pointer to a shared object can give `NITPICK-BORROW-001`. Keep both pointer and guard with the [operation on the object](../src/nucleus/shared/ref_probe.npk).

## N26 Moving a generic optional slot

At pin `2ab8d2c4`, [the ID table](../src/structures/ids.npk) moves a `T?` through a pointer with `ids.slots[n] = move(<-item);`. With `T = List<int64>` the source becomes `NIL`. With `T = int64` it still contains the integer. Explicitly write `<-item = NIL;` after the move and clear vacated slots the same way on removal.

On 2026-12-31 on an Intel Xeon Gold 6146, `scripts/host-test.sh` passed at both levels. Omitting the explicit clear in `ids_insert` made [the scalar test](../tests/host/ids_test.npk) return 1 at both levels. Running only its two `owners()` calls still returned zero.

The compiler treats the pointer argument as a possible source of a view even for an integer. Add this function to a copy of [the acceptance case](../tests/accept/ids.npk) under `build/m225/` and compile it with `.tools/npk/npkc build/m225/ids.npk --extra-picky=no-wildx -o build/m225/ids.ll`.

```nitpick
func:add_one = int64(Ids<int64>->:ids) {
    int64?:item = 12i64;
    pass relay ids_insert(ids, 0i64, @item);
};
```

The call gets `NITPICK-BORROW-002`. Declare the optional input in the same scope as the table, or pass both pointers down as in `transfer`. This keeps the possible source alive as long as the table.

Exchanging the two owners through the same pointers can also block a wrapper. Save this as `build/m226/pointer.npk`.

```nitpick
mod:pointer;
struct:Pool<T> = { List<T?>:nodes; };
func:exchange<T> = NIL(Pool<T>->:t, T?->:item) never fails {
    T?:prior = move(t.nodes[0i64]);
    T?:incoming = move(<-item);
    t.nodes[0i64] = move(incoming);
    <-item = move(prior);
    pass NIL;
};
func:forward = NIL(Pool<List<int64>>->:t, List<int64>?->:item) never fails {
    drop exchange(t, item);
    pass NIL;
};
```

On the same pin, `.tools/npk/npkc build/m226/pointer.npk --extra-picky=no-wildx -o build/m226/pointer.ll` gives `NITPICK-BORROW-015` at the call in `forward`. The compiler treats the old value in `item` as a live borrow into the list. [Tree insertion](../src/structures/tree.npk) returns the previous owner in the result and clears the input on success. [The wrapper](../tests/accept/ordered.npk) then compiles. [Copying the owner](../tests/refuse/copy_tree.npk) still fails with `NITPICK-TYPE-017`.

A [table slot](../src/structures/table.npk) with `T?[1]:item` can lend its element as a `fixed T?[]` slice. In [the host test](../tests/host/table_test.npk), `fixed uint8[]:bytes = view[0i64]?.name ??! Unreachable;` reads a name from an entry that also owns a list. The entire lookup uses the existing storage. The slot array matters because the compiler follows the borrow through the slice.

At pin `2ab8d2c4`, run `scripts/compile-test.py` for [the accepted scope](../tests/accept/collisions.npk). [Writing through the view](../tests/refuse/write_table_view.npk) gives `NITPICK-TYPE-086`. [Growth](../tests/refuse/grow_table_view.npk) and [removal](../tests/refuse/remove_table_view.npk) within its lifetime give `NITPICK-BORROW-015`. [Returning a view into a local](../tests/refuse/return_table_view.npk) gives `NITPICK-BORROW-001`.

## N27 Wide division needs runtime helpers

On 2026-12-31 with `npkc` at `2ab8d2c4` and LLVM 20.1.8, both signed and unsigned 128-bit products of widened 64-bit values can use native instructions. A variable 128-bit division can put a call to a library function in the object file. The kernel links without that library.

Use a copy of the [trap test](../tests/kernel/traps.npk) in `build/`. The command length keeps the divisor unknown through optimization. The exit code uses the low bits of the quotient.

```sh
mkdir -p build/m3-review
sed -e 's/^mod:traps;/mod:wide_probe;/' \
    -e 's|pass a / b;|pass (((a => int128) << 80i128) / (b => int128)) =>! int64;|' \
    -e 's/int64:n = argv.len;.*/fixed uint8[]:bytes = string_bytes(test); int64:n = bytes.len + argv.len;/' \
    -e 's/    if (raw test.eq("divide")).*/    if (n > 0i64) { exit (raw divide(n + 1i64, n)) =>! int32; }/' \
    tests/kernel/traps.npk >build/m3-review/wide_probe.npk
scripts/build.sh -O0 build/m3-review/wide_probe.npk
scripts/build.sh -O2 build/m3-review/wide_probe.npk
```

Both links fail with `NPKLD-SYM-002` for `__divti3`. With a constant zero divisor at link time, `-O2` can remove the division and hide the dependency. For the four operations separately, compile this module as `build/m3-review/wide.npk`.

```nitpick
mod:wide;
pub func:scale = uint128(uint64:cycles, uint64:factor) never fails {
    pass (cycles => uint128) * (factor => uint128);
};
pub func:signed_scale = int128(int64:x, int64:y) never fails {
    pass (x => int128) * (y => int128);
};
pub func:quotient = uint128(uint128:x, uint128:y) never fails { pass x / y; };
pub func:signed_quotient = int128(int128:x, int128:y) never fails { pass x / y; };
pub func:remainder = uint128(uint128:x, uint128:y) never fails { pass x % y; };
pub func:signed_remainder = int128(int128:x, int128:y) never fails { pass x % y; };
```

```sh
source scripts/common.sh
p=build/m3-review/wide
.tools/npk/npkc "$p.npk" --extra-picky=no-wildx -o "$p.ll"
for level in O0 O2; do
    "$LLVM_BIN/opt" "-$level" "$p.ll" -o "$p.$level.bc"
    "$LLVM_BIN/llc" "-$level" -filetype=obj -relocation-model=static -code-model=kernel \
        -mattr=-mmx,-sse,-sse2,-x87,+soft-float "$p.$level.bc" -o "$p.$level.o"
    "$LLVM_BIN/llvm-nm" -u "$p.$level.o" | grep 'ti3$'
done
```

Each object needs `__divti3`, `__modti3`, `__udivti3` and `__umodti3`. No multiply helper appears. [M3.5](../roadmap/steps/03-threads-and-time.md#m35-what-time-it-is) can use a wide product and a shift on each clock read. For the occasional quotient, divide with bounded shifts and subtraction in Nitpick. Keep the test with a runtime divisor until the backend lowers these operations directly or there is a reviewed freestanding implementation of the helpers.

## N28 Moving a job between threads

On 2027-01-01, `npkc` at `2ab8d2c4` on an Intel Xeon Gold 6146 rejects the
[return of a job borrowing a local](../tests/refuse/borrowed_job.npk) with `NITPICK-BORROW-001`.
It accepts the following replacement for `expired`. Compile only. The queued job would still
point into the caller's stack after `submit` returns.

```sh
mkdir -p build/m317
sed '/^func:expired/,$d' tests/refuse/borrowed_job.npk >build/m317/borrowed_job.npk
cat >>build/m317/borrowed_job.npk <<'EOF'
use "../../src/nucleus/switching.npk".{thread_start};
func:submit = NIL() never fails {
    int64:local = 42i64;
    dyn Job:task = Borrowed{ place: @local } => dyn Job;
    discard(raw thread_start("bad", move(task)));
    pass NIL;
};
EOF
.tools/npk/npkc build/m317/borrowed_job.npk --extra-picky=no-wildx -o build/m317/borrowed.ll
```

A move transfers the box. The address inside can still refer to the old stack.
Keep [submission](../src/nucleus/switching.npk) inside the nucleus. The
[repository check](../scripts/sharing.py) rejects pointer and slice fields in jobs and
follows named structures and type arguments. Review aliases, other dynamic types and
the actual construction site as well. This check cannot prove a lifetime.

A second restriction applies when the worker takes its owner from the thread record.
Compile this as `build/m317/take.npk` with the same flags.

```nitpick
mod:take;
struct:Slot = { string?:name; };
func:remove = string(Slot->:s) never fails {
    string?:name = move(s.name);
    s.name = NIL;
    pass move(name) ??! Unreachable;
};
```

`move(s.name)` gets `NITPICK-TYPE-104` because the pointer borrows the slot. Reading
`s.name ??! Unreachable` directly gets `NITPICK-TYPE-046` because it would copy an owner.
[Jobs](../src/nucleus/jobs.npk) use `list_pop` from a one-element list to transfer
a `Kept` through the borrowed record. Reserve the list before making the job runnable.

## N29 Returning a popped owner through a guard

On 2027-01-01 with `npkc` at `2ab8d2c4` on an Intel Xeon Gold 6146, save
this as `build/m335/guarded_pop.npk`.

```nitpick
mod:guarded_pop;
use "../../src/nucleus/jobs.npk".{Join};
use "../../src/nucleus/lock.npk".{Lock, Held, lock_take, data};
func:receive = Join(Lock<List<Join>>->:items) never fails {
    Held<List<Join>>:h = raw lock_take(items);
    List<Join>->:l = raw data(@h);
    pass raw list_pop(l);
};
```

```sh
.tools/npk/npkc build/m335/guarded_pop.npk --extra-picky=no-wildx -o build/m335/test.ll
```

The compiler reports `NITPICK-BORROW-001` on the return. A local first and
`pass move(j)` get the same refusal. The handle owns its reference and key,
yet the compiler treats the value as a borrow through `h`.

The [join test](../src/nucleus/job_probe.npk) stores each handle in a
counted object and takes a reference under the guard. The guard ends before
joining. A `fixed Join` field can lend its value but cannot lend its address
(`NITPICK-TYPE-071`). The [two entry points](../src/nucleus/switching.npk)
use the same operation and take the result under the same lock.

Try the direct form again when the compiler can distinguish an owning element
from a value containing a borrow through the guard. It must keep rejecting
an [escaping pointer](../tests/refuse/return_field.npk).

A related restriction appears on publication. In a scratch copy of
[jobs.npk](../src/nucleus/jobs.npk), inline `publish` at the end of
`run_job` and take the lock with `raw lock_take(@c.state)`. The two writes
to `s.saved` and `s.done` then get `NITPICK-BORROW-015`. The compiler
traces the pointer back through `@r` to the list even after `list_pop` and
`ref_from`. Passing the lock address to `publish` keeps the guard and
both writes in a function that only needs the lock.

## N30 Writing through one of two slices

With compiler `2ab8d2c4`, save this as `build/two.npk`, append the `failsafe`
from [the host queue test](../tests/host/turns.npk) and run
`.tools/npk/npkc build/two.npk --extra-picky=no-wildx -o build/two.ll`.

```nitpick
mod:two;

struct:Pair = { uint8[]:bytes; int64[]:positions; };
func:pair = Pair(uint8[]:a, int64[]:b) never fails {
    pass Pair{ bytes: a, positions: b };
};
func:put = NIL(Pair->:p) never fails {
    p.positions[0] = 1i64;
    pass NIL;
};
func:main = int32(cstring[]:_~argv) {
    uint8[1]:a = [];
    int64[1]:b = [];
    Pair:p = raw pair(a[0i64...1i64], b[0i64...1i64]);
    drop put(@p);
    exit 0i32;
};
```

The call to `put` gets `NITPICK-BORROW-015`. The diagnostic says that
the view of `b` held by `p` conflicts with a write through that view.
Remove the `bytes` field, the local `a` and its argument, parameter and
initializer. The same write then compiles.

[The FIFO](../src/kernel/turns.npk) uses one slice with both fields in
each entry. The ring offset indexes the key and the worker number indexes
the position. Revisit separate slices when the checker accepts writes
through the sole view of each independent array.

## N31 Passing a reconstructed pointer to a callback

Save this compile-only example as `build/borrow.npk`. Run
`.tools/npk/npkc build/borrow.npk --extra-picky=no-wildx -o build/borrow.ll`.

```nitpick
mod:borrow;

func:probe = bool(int64:place, func bool(uint64->) never fails:visit) never fails {
    uint64->:word = #wild_ptr<uint64>(place) =>! uint64->;
    pass raw visit(word);
};
```

Compiler `2ab8d2c4` reports `NITPICK-BORROW-009` at `word` in the call.
It treats the indirect call as a possible store through a pointer whose
target it cannot name. Remove the callback parameter and add this function
above `probe`. The same call then compiles.

```nitpick
func:visit = bool(uint64->:v) never fails { pass <-v == 0u64; };
```

For a [sleeping lock](../src/nucleus/unlock.npk), cleanup keeps the
validated pointer. The [scheduler](../src/nucleus/switching.npk) compares
the numeric address with queued addresses and returns the next ticket.
Only cleanup dereferences the word during handoff. Revisit pointer
parameters if the compiler can express the effects of indirect calls.

## N32 Repeating a call through a function parameter

On 2027-01-01, compiler `2ab8d2c4` refused this module with
`.tools/npk/npkc repeat.npk --extra-picky=no-wildx -o repeat.ll`.

```nitpick
mod:repeat;
pub func:twice = uint32(int64->:p, func uint32(int64->) never fails:sample) never fails {
    uint32:first = raw sample(p);
    uint32:last = raw sample(p);
    pass first | last;
};
```

Both calls get `NITPICK-BORROW-015`. Each is a possible write through a pointer
with a possible view held by the other call, even though both return numbers.
Removing the function parameter and declaring the following function before
`twice` makes the same calls compile.

```nitpick
func:sample = uint32(int64->:p) never fails { pass (<-p) =>! uint32; };
```

The [KVM clock](../src/nucleus/kvm.npk) borrows the page once and passes
its address as a number to private callbacks. The [repository check](../scripts/check-repo.py)
limits who can supply them. Neither the real callbacks nor the test callbacks
may retain that address past disable.

The [initialization probe](../src/nucleus/once_probe.npk) also calls a function that takes a callback twice, once on entry and again after an error. With compiler `2ab8d2c4` on 2027-01-01, replacing both occurrences of `raw keep(@r), make_pair` with `self.input, make_pair` and compiling `tests/kernel/once_test.npk` with `--extra-picky=no-wildx` gave `NITPICK-BORROW-015` on the job and `NITPICK-BORROW-002` at its invocation. The checker treats the call as a possible store of a view of the job into the cell. A fresh counted owner for each call compiles. The cell only stores the returned pair of integers.

## N33 Underscores in an enum pattern

On 2027-01-01, `.tools/npk/npkc arms.npk --extra-picky=no-wildx -o arms.ll`
gave `NITPICK-EMIT-002` at the returned underscore with compiler `2ab8d2c4`.

```nitpick
mod:arms;
pub enum:Row = { Cpu(uint32, uint32, uint32); };
pub func:number = uint32(Row:r) never fails {
    pick (r) { (Row.Cpu(id, unused, _)) { pass _; } }
};
```

Returning `id` compiles. Returning `id` with `Row.Cpu(id, _, _)` gives
`NITPICK-RESOLVE-001` for a repeated name. [Locality](../src/formats/locality.npk)
uses distinct names. A discard should be repeatable and the frontend
should reject reading it as a value.

## N34 Linux constants in the prelude

On 2027-01-01, `.tools/npk/npkc build/abi/flags.npk --extra-picky=no-wildx -o build/abi/flags.ll`
with compiler `2ab8d2c4` gave `NITPICK-RESOLVE-001` on the second line.

```nitpick
mod:flags;
pub fixed uint64:O_CREAT = 64u64;
```

The prelude reserves this name and other file flags and mode bits even in a
module that imports nothing. `LINUX_O_CREAT` compiles. [The generator](../scripts/abi.py)
uses that prefix for every macro so a later addition to the prelude cannot
take over the original header name. A freestanding prelude without Linux
bindings would allow the original spellings.

## N35 Raising an error through a parameter

With compiler `2ab8d2c4`, `--reach` can omit an error that reaches `failsafe`.
Save this as `build/raised.npk` and append the `failsafe` from
[frame_map_test.npk](../tests/host/frame_map_test.npk), changing only the
wildcard arm to `(*) { exit 71i32; }`.

```nitpick
mod:raised;
error:Unmapped;
func:raise_it = NIL(Error:e) never fails { !!! e; };
func:main = int32(cstring[]:_~argv) {
    drop raise_it(Unmapped);
    exit 0i32;
};
```

On 2027-01-01 on an x86-64 Xeon Gold 6146,
`.tools/npk/npkc build/raised.npk --reach build/list -o build/raised.ll`
accepted this program and left `Unmapped` out of the list. Building the IR as
in [host-test.sh](../scripts/host-test.sh) gave exit 71 at both levels.
Replacing the parameter with `Error:_~e` and using `!!! Unmapped;` instead
gave `NITPICK-REACH-002` and listed the missing identity.

The [number mapper](../src/linux/errno.npk) raises an unmapped error unchanged.
The [test kernel](../tests/kernel/errno_test.npk) names `Restart` and `FrameBadGive`
explicitly. Removing both from the arm still compiled, but the two panic
boots returned 70 through the wildcard instead of 1 at both levels.
Keep these arms until the compiler includes possible values of a dynamic
raise in its required set.

### Generating the other arms

On 2027-01-01, `scripts/test-failsafe.py` with the same compiler produced
both `first.Bad` and `second.Bad` for a root that imported neither module
directly. The qualified spellings compiled. Removing both qualifiers in
a disposable generator produced `NITPICK-RESOLVE-002` for `Bad`. The
report still lists both identities when missing arms cause
`NITPICK-REACH-002`. A stale name can instead stop name resolution
before the compiler writes the report. The [generator](../scripts/failsafe.py)
reads it from a temporary copy with only the generated arm removed.

## N36 A fixed slice at the door

The pinned compiler deliberately requires an explicit cast when passing a
read-only slice to `sys`. The operation number alone gives the compiler
no way to tell which register points to output.

To reproduce on x86-64 with `.tools/npk/npkc tests/accept/program_copy.npk --extra-picky=no-wildx -o build/program_copy.ll`,
change the source argument in [copy_out_now](../src/nucleus/program_memory.npk).
Using `@source[0]` gives `NITPICK-TYPE-071`. Using `source.ptr` gives
`NITPICK-TYPE-106`. The accepted form is `source.ptr =>! uint8->`.
The IR extracts the pointer and count from the same slice. The [assembly](../src/floor/x86_64/copy.asm)
uses this pointer only as the source and retains nothing after return.
Keep the cast at this one call until the door can express a read-only
pointer. The public argument remains `fixed uint8[]`.

## N37 Reusing a generic layout

With compiler `2ab8d2c4`, [a concrete layout](../tests/accept/program_copy.npk)
can serve both calls. This generic version gets `NITPICK-BORROW-009`
and `NITPICK-BORROW-015` at the output call. Save it in
`build/records/keep.npk` and run
`.tools/npk/npkc build/records/keep.npk --extra-picky=no-wildx -o build/records/keep.ll`.

```nitpick
mod:keep;

use "../../src/linux/records.npk".{Layout, copy_in_as, copy_out_as};

func:repeat<T: Copy> = NIL(uint64:a, uint64:b, Layout<T>:form) {
    T:v = relay copy_in_as(a, form);
    relay copy_out_as(b, form, v);
    pass NIL;
};
```

The checker treats `v` as a possible view of `form` and the second
call as a possible write through that layout. The generated records
contain only numbers and arrays of numbers. The [copy probe](../src/nucleus/copy_probe.npk)
takes `func Layout<T>() never fails:form` and calls `raw form()` for
each transfer. At the call site it gives the type explicitly, as in
`raw cuts::<Stat>(stat_layout, 144i64, true)`.

## N38 A provider that receives a borrowed name

The pinned compiler `2ab8d2c4` reports `NITPICK-BORROW-009` at the
indirect call below. Save this as `build/interpreters/lookup.npk` and run
`.tools/npk/npkc build/interpreters/lookup.npk --extra-picky=no-wildx -o build/interpreters/lookup.ll`.

```nitpick
mod:lookup;

pub struct:Script = { fixed uint8[]:name; };
pub struct:FileHead = { fixed uint8[]:bytes; };
pub func:follow<C> = FileHead(Script:s, C:context, func FileHead(C, fixed uint8[]):lookup) {
    pass relay lookup(context, s.name);
};
```

The callback could store a view through the context. Changing both
occurrences of the context type to `C->` gives `NITPICK-BORROW-002`
and `NITPICK-BORROW-015`. The [reader](../src/kernel/interpreter.npk)
returns the name. The [caller](../tests/host/script_test.npk) can then
call a concrete provider and pass its reply to the next step.

## N39 Frame records after jump tables

On 2027-01-01 I used LLVM 20.1.8 on Linux 7.0.0-56-generic, a 16-vCPU
x86-64 KVM guest on an Intel Xeon Gold 6146 at 3.20 GHz. With the kernel
sources at `dd016114bf` and the [frame check](../scripts/stack-sizes.py)
in the build, these commands show the problem.

```sh
scripts/build.sh -O2 src/npkos.npk
bin=${LLVM_BIN:-/usr/lib/llvm-20/bin}
"$bin/llvm-mc" -triple=x86_64-unknown-linux-gnu -filetype=obj \
    build/O2/npkos.linux.s -o build/O2/unadjusted.o
"$bin/llvm-readobj" --stack-sizes build/O2/unadjusted.o
"$bin/llvm-readobj" --stack-sizes build/O2/npkos.stack.o
```

After the jump table for `main`, `llc` associates the next `.stack_sizes`
record with `.rodata`. Its address still points to the start of the
function in `.text`. The first read warns that the relocation symbol
is in the wrong section. [The build](../scripts/build.sh) corrects that
one association. Remove the substitution when the unadjusted assembly
gives every function a record without warnings across both builds.

### A local array after inlining

I ran `scripts/test.sh` and repeated the frame check with a local
`int64[512]` at the start of both `main` in [npkos](../src/npkos.npk)
and `binary_text` in the [text probe](../src/nucleus/text_probe.npk).
I filled slot `i` with `i + 1i64` and checked one slot selected at run
time, using the command line length or the live heap count modulo 512.
After rebuilding both images with `scripts/build.sh` at both levels,
`NPKOS_STACK_BASE=dd016114bf scripts/stack-sizes.py` rejected all four.

| Image | Frame at `-O0` | Frame at `-O2` |
| :--- | :--- | :--- |
| npkos | `main` 4,904 bytes | `main` 6,120 bytes |
| text_test | `npk.text_probe.binary_text` 4,408 bytes | `text_test::main` 4,696 bytes |

The optimized text probe had no separate frame. Ignoring test entry
points missed the array, so the check includes every compiled function
and gives each image its own entry point limits.

## N40 A separate entry for firmware

On the [OVMF test machine](2027-01-01-firmware.md) on 2027-01-01 I ran
`.tools/npk/npkc tests/kernel/boot_test.npk -o build/boot.ll` with
`2ab8d2c4`. Its target triple is `x86_64-unknown-linux-gnu` and functions
have `split-stack`. The [kernel build](../scripts/build.sh) expects the
processor block to be live. The [x64 firmware entry](https://uefi.org/specs/UEFI/2.11/02_Overview.html)
has its own calling convention and supplies no such block.

`.tools/bin/npkld --help` at `899f075a` lists only `elf64-x86-64`.
`npkasm` at `8f6366eb` can already produce the Win64 object for a small
entry and its absolute relocation. For all three boots, [the host checker](efi.py)
assembles the same entry using both the pinned assembler and NASM 3.01,
links each object with LLVM 20.1.8's `lld-link` and requires identical
EFI images before starting QEMU. All three pairs matched.

Keep the kernel ELF and its two-linker check. Use a separate EFI entry
until a compiled entry has passed the relocation and calling convention
checks with a working stack limit and failure path. The [probe](efi.py)
also checks the relocated pointer against the live address in OVMF.

## N41 The high bit of an EFI GUID

On 2027-01-02 I tried the last eight bytes of the ACPI 2.0 GUID as a little-endian word in the [table reader](../src/formats/efi_tables.npk). To reproduce the refusal, replace the expression below with `81883CC7800022BChexu64` in the comparison with `hi`. With the pinned compiler, `scripts/failsafe.py --check tests/host/efi_tables_test.npk` reports `NITPICK-LEX-004`.

```nitpick
fixed uint64:HI = (1u64 << 63u64) | 1883CC7800022BChexu64;
```

This form compiles. Both host builds chose the same pointer as the independent byte comparison. The [literal rule](https://github.com/alternative-intelligence-cp/nitpick/blob/2ab8d2c4b258d516400371dc8211d513b915d3cf/meta/specs/LEXICAL_REFERENCE.md#L395) applies before the suffix selects the type. This is intentional. Keep the bit operation while D-148 and D-311 apply.

## N42 Prefix order in a 16-bit scan

On the [setup test machine](2027-01-02-setup.md#real-mode-under-seabios) on 2027-01-02 I assembled this two-line input with npkasm `8f6366eb` and two versions of NASM.

```sh
printf 'bits 16\nrepne scasd\n' > build/scan.asm
.tools/bin/npkasm -fbin build/scan.asm -o build/scan.npkasm
nasm -fbin build/scan.asm -o build/scan.nasm
od -An -tx1 build/scan.npkasm
od -An -tx1 build/scan.nasm
```

npkasm and NASM 3.01 emitted `66 f2 af`. NASM 2.16.01 emitted `f2 66 af`. Both have the operand-size override and repeat prefix. `ndisasm -b16` decoded both as `repne scasd`.

The [image builder](../scripts/setup_image.py) requires identical bytes. The [E820 reader](../src/floor/x86_64/setup/real.asm) compares each continuation with a loop. The scan can replace it once all supported assemblers agree on the order.

## N43 Forwarding a mutable slice to a reader

On 2027-01-02 with `npkc` at `2ab8d2c4`, these two calls gave different diagnostics. The difference also occurs without USB descriptors, scratch storage or an optional return.

```sh
mkdir -p build
cat > build/forward.npk <<'NPK'
mod:forward;

struct:View = { fixed uint8[]:bytes; };
func:view = View(fixed uint8[]:b) never fails {
    pass View{ bytes: b };
};
func:change = uint8(uint8[]:data) never fails {
    if (data.len == 0i64) { pass 0u8; }
    View:v = raw view(data);
    data[0] = 3u8;
    pass v.bytes[0];
};
NPK
sed -e 's/mod:forward;/mod:slice;/' -e 's/view(data)/view(data[0i64...data.len])/' \
    build/forward.npk > build/slice.npk
.tools/npk/npkc build/forward.npk --extra-picky=no-wildx -o build/forward.ll
.tools/npk/npkc build/slice.npk --extra-picky=no-wildx -o build/slice.ll
```

The compiler accepts `forward.npk`. For `slice.npk` it reports `NITPICK-BORROW-015` on the write to `data[0]`. Writing through `v.bytes` itself is forbidden in either form.

The [USB example](../tests/accept/usb_views.npk) takes the full slice explicitly. That way the compiler [rejects a write](../tests/refuse/reslice_usb.npk) through the input parameter while the configuration view is live. Keep the backing copy unchanged through the last use of any derived setting. Only copied fields can outlive the storage.
