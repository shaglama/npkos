# Patterns

Forms of Nitpick that work in a kernel today, found by trying. All of them ran at `-O0` and `-O2`, together in [`tests/kernel/patterns.npk`](https://github.com/shaglama/npkos/blob/prototype-2/tests/kernel/patterns.npk) of the tag `prototype-2` unless another file is named. The tag has the code that they need, too: `git show prototype-2:src/nucleus/ref.npk`.

When real code in `src/` shows a pattern better, replace the excerpt with a link to it.

## A shared object

A shared type needs a declaration, a marker and a typed accessor. Keep the accessor and any definitions it needs for private field access inside `src/nucleus/`. [M2.23](steps/02-memory.md#m223-rules-for-owners-and-shared-types) checks this form.

```nitpick
struct:FileState = { int64:position; List<int64>:marks; };
struct:OpenFile = { fixed string:name; fixed Kept<Ops>:ops; Lock<FileState>:state; };
impl:OpenFile:Shared = { };
func:open_file = OpenFile->(Ref<OpenFile>->:r) never fails { if (r.place == 0i64) { pass raw none(r); } pass #wild_ptr<OpenFile>(r.place) =>! OpenFile->; };
```

- Everything that changes is in one structure behind the lock. The other fields are `fixed`.
- Write one private accessor in the type's module. Use the same type for the result, the reference argument, the raw pointer and the final conversion. The [checker](../scripts/sharing.py) accepts line breaks, comments and different names for the function and its argument. The first branch never runs. It tells the compiler that the pointer lives as long as the reference ([why](../research/2026-12-31-a-kernel-in-nitpick.md#three-rules-that-follow-from-the-compiler)).

```nitpick
Ref<OpenFile>:f = raw ref_new(OpenFile{
    name: "zeros", ops: raw keep(@zeros),
    state: raw lock_new(LEVEL_FILE, FileState{ position: 0i64, marks: raw list_init::<int64>(1i64) })
});
```

## A trait object

Different kinds of files, devices and jobs share a trait. The object sits alone in a small shared type, never beside a lock or a list. Type, accessor and trait are in a module of their own, which has one function for each method.

```nitpick
pub trait:NodeOps = {
    func:read = int64(Self->:self, int64:position, uint8[]:into);
    func:size = int64(Self->:self) never fails;
};
pub struct:Ops = { hidden dyn NodeOps:node; };
impl:Ops:Shared = { };
func:ops = Ops->(Ref<Ops>->:r) never fails { if (r.place == 0i64) { pass raw none(r); } pass #wild_ptr<Ops>(r.place) =>! Ops->; };

pub func:node_new = Ref<Ops>(move dyn NodeOps:node) never fails { pass raw ref_new(Ops{ node: move(node) }); };

pub func:node_read = int64(Ref<Ops>->:r, int64:position, uint8[]:into) {
    Ops->:o = raw ops(r);
    int64:n = relay o.node.read(position, into);
    if (n < 0i64 || n > into.len) { !!! NodeLied; }
    pass n;
};
```

In another module:

```nitpick
struct:Zeros = { fixed int64:length; };
impl:Zeros:NodeOps = {
    func:read = int64(Zeros->:self, int64:position, uint8[]:into) { … };
    func:size = int64(Zeros->:self) never fails { pass self.length; };
};

Ref<Ops>:zeros = raw node_new(Zeros{ length: 100i64 } => dyn NodeOps);
int64:n = relay node_read(@zeros, 0i64, into);
```

- **Why `hidden` and not `fixed`.** Whoever could put another object into the field would do that while others use the old one. `fixed` would be the right word, but the compiler refuses to call a method with a pointer as `self` through such a field (`NITPICK-TYPE-071`). With `sealed`, only the module itself can call it (`TYPE-079`). With `hidden`, nobody outside reaches the field at all, and `check-repo.py` sees to it that the module never assigns it.
- The functions around the methods are more than a detour. Here every caller gets the same promises, such as a length that is never larger than what was asked for, whichever file system answers.
- Several threads call the same object at once. So the fields of `Zeros` are `fixed`, atomic, or behind a lock, like those of any shared type.
- A trait whose functions have no `self` can't be used this way (`NITPICK-TYPE-015`).

Use named imports for the trait. The checker follows them through re-exports. In the module that owns a hidden trait field, reserve its name for calls such as `o.node.read(...)`. Keep all shared object pointers local to checked code. A [whole store](../research/findings.md#n24-replacing-a-reference-or-a-whole-shared-object) can replace even a value with only fixed fields.

This form is newer than the tag, where the field is still open to everybody. It was built and run in the same way on 2026-12-31.

## Look up, let go, then work

A table's lock is held only while something is looked up. The reference that comes out keeps the object alive. [The lookup test](../src/nucleus/shared/ref_probe.npk) uses the same lock level for the table and the file. Always name the borrowed pointer before taking a field address ([N25](../research/findings.md#n25-an-inline-dereference-can-lose-the-borrow)).

```nitpick
struct:Table = { List<Kept<OpenFile>>:files; };
func:find = Ref<OpenFile>(Lock<Table>->:table, int64:number) {
    Held<Table>:h = raw lock_take(table);
    Table->:t = raw data(@h);
    if (number < 0i64 || number >= t.files.count) { fail EBADF; }
    pass raw ref_from(t.files[number]);
};
```

The caller then takes the object's own lock. `Held` ends with its block, also after `fail` and `relay`. To let go earlier, open a block inside the function.

```nitpick
func:read_next = int64(Lock<Table>->:table, int64:number, uint8[]:into) {
    Ref<OpenFile>:r = relay find(table, number);
    OpenFile->:f = raw open_file(@r);
    Ref<Ops>:o = raw ref_from(f.ops);
    Held<FileState>:h = raw lock_take(@f.state);
    FileState->:s = raw data(@h);
    discard(relay behind(s.position, into.len));
    int64:n = relay node_read(@o, s.position, into);
    drop advance(s, n);
    pass n;
};
```

For two distinct locks at one level, see [the exchange example](../tests/accept/paired.npk). The first argument supplies `left_data(@h)` and the second supplies `right_data(@h)`. Both pointers must end before the paired guard can move. When both requests name one lock, take it once with `lock_take`.

## A function for the state

Changes to a list or to several fields go into a function that takes a pointer to the state. The compiler follows a pointer only a few steps deep, and refuses when it loses track (`NITPICK-BORROW-015`). A parameter starts the count again.

```nitpick
func:advance = NIL(FileState->:s, int64:n) never fails {
    s.position += n;
    drop list_push(@s.marks, s.position);
    pass NIL;
};
```

## A list that can refuse growth

[An append](../tests/accept/fallible.npk) first obtains the new owner, asks for one extra slot with `relay list_grow_try(items, 1i64);` and only then moves the owner into the list. The old elements survive either refusal. The caller can [borrow a slice](../src/nucleus/storage.npk) from a `Bytes` element until the end of its block. End the borrow before clearing or growing the list.

## Growing a container

[Bits](../src/structures/bits.npk) and [Ids](../src/structures/ids.npk) start empty. Give `bits_room` or `ids_room` the desired exclusive upper bound. `NIL` means the request is invalid or too large. Zero means all required storage is present. For each positive byte count the kernel must reserve that block before calling the matching `grow`, then check `spent` and drop the reservation before asking again. The [host test](../tests/host/ids_test.npk) uses the host allocator directly.

For a standalone bit set call `bits_extend` when `bits_room` gives zero, even if the extension fits the last word. The ID table does that itself after it has storage for the new slots. To amortize repeated growth, choose a larger bound in advance.

[Pass both pointers down](../tests/accept/ids.npk) when inserting from a helper. The optional input stays with the caller on `Full`. Check the returned ID before using it as an index. Retrieve a copy with `ids_get` or take the whole owner with `ids_remove`.

## A fixed-capacity queue

Choose the capacity with [`ring_new::<T>(size)`](../src/structures/ring.npk). `ring_room(@q)` returns `NIL` for an invalid size. For a positive byte count, [reserve the block and call `ring_grow(@q)`](../src/nucleus/container_probe.npk) once. Capacity zero needs no allocation and always rejects a value with `Full`. A queue still waiting for its block behaves the same way.

[`ring_push(@q, @item)`](../tests/accept/queued.npk) empties the optional input on success. `ring_pop(@q)` returns the oldest owner or `NIL`. For a copyable type, use `ring_get(@q, offset)` for offsets in `0i64...q.count`. Each offset is relative to the current front of the queue.

## An ordered map

A [tree](../src/structures/tree.npk) grows in nodes. Use [`tree_required(t, key)`](../tests/accept/ordered.npk) as the minimum total size for `tree_room`. For repeated insertions choose a larger pool to avoid copying all nodes at each split. Keep exclusive access from planning through insertion or repeat the check after a change.

- `tree_insert(t, key, item)` takes a pointer to an optional value. On success the input is empty and the result holds the previous value, if any. On `Full` or `MissingValue` the input is unchanged.
- `tree_get` copies a value, `tree_remove` moves it out. `at_or_before` and `after` return keys, including for owners that cannot be copied.
- `tree_range(t, low, high, into)` writes keys in order, including both bounds, and returns the number written. If the slice filled, use `after` on the last key to continue without overflowing at the largest key.
- [`tree_valid`](../tests/host/tree_depth.npk) needs a scratch byte per node in the pool, including free nodes.

## A table with colliding keys

[Table](../src/structures/table.npk) takes a 64-bit key. For a name, pass its bytes to `siphash24` with the same [`SipKey`](../src/structures/siphash.npk) throughout the table's life. Use a random key from [M5.11](steps/05-first-programs.md#m511-random-numbers) in the kernel. The host uses fixed keys for repeatable tests.

- `table_room(t, size)` takes the desired total number of slots. `table_grow` needs one reserved block. Leave space for short searches. A miss in a full table visits every slot.
- `table_insert(t, key, item)` returns a `Hit` for the new entry. Equal keys can coexist. For unique names, first [compare each candidate](../tests/host/table_test.npk) with the requested bytes.
- Enumerate with `first(t, key)` and `next(t, hit)`. A hit belongs to one table until its next successful mutation. The revision check detects stale positions within that table. It cannot distinguish two tables with the same revision and matching slot.
- `table_get` copies a copyable value. For an owner, `table_view` lends a read-only slice of one optional value, empty for a rejected position. [End the borrow](../tests/accept/collisions.npk) before `table_remove` transfers the owner or before any other mutation.

## A thread key

[Initialize the table](../tests/accept/thread_key.npk) once over a slice of `ThreadSlot?` with first generation `1u64`. Keep the table and its storage together. Keys only distinguish generations within one table. A second table could issue the same key. Keep the live table in the nucleus and serialize all access.

For a [live switch](../src/nucleus/switching.npk), keep the table, its slice and the saved records in one stable allocation. Use `thread_init` once on fresh zeroed storage there. A whole-table assignment through a pointer would copy the atomic marker (`NITPICK-BORROW-016`). The private raw slice points only at the slots in that allocation and expires with it.

- `thread_reserve` returns `NIL` at capacity. Use `Boot` for the initial running thread. For other threads use `Publish` after initialization or `Abort` on failure.
- Check `thread_view` under exclusion before using `thread_index` to look up resources. A copied view describes only that instant. A successful `Wake` makes the thread ready even if its stack is busy. `Repeated` leaves the ready queue alone.
- Give `thread_change` a destination only for `Yield`, `Park` or `Exit`. Only `Exit` accepts a nonzero status. Call `Leave` with the outgoing key on the incoming stack, after the last use of the old one.
- `Reap` requires an ended thread with its stack idle. Read the saved status before `Collect` makes the key stale. After the maximum generation the slot retires permanently.

## A ready queue

After `prepare_locks`, [reserve the group](../src/nucleus/switching.npk) on the boot CPU with IF clear. `begin_group(workers)` takes 1 through 100. A failed reservation leaves the scheduler inactive and can be retried. Slot zero belongs to boot. Give [the queue](../src/kernel/turns.npk) one place per worker, including workers that will block. Only a successful `Publish` or `Wake` adds a new runnable key.

- Keep the queue slice alive until `end_group()` succeeds. Each `Place` has two independent fields. Read the key at its FIFO offset. For worker slot `i` read the position at `i - 1`. Zero means absent and every other value is one plus the FIFO offset.
- Keep IF clear from `pick_next` through [validation](../src/nucleus/schedule.npk) and the switch. Use the validated key to find the record. Commit the queue only after `thread_change` succeeds.
- `yield_turn()` returns whether a switch took place. When a worker runs alone, a yield renews the budget and returns false. `charge(ns)` is for synthetic time. Expiry stays pending until a turn starts.
- `run_next()` lets boot run the queue until it empties. Workers can still be parked. `end_group()` refuses to free their storage.

## An interrupted thread

The [PIC](../src/nucleus/pic.npk) charges the current turn after EOI. With IF clear, read `requested()` after the [return hook](../src/nucleus/trap.npk) has checked the departing list and finished pending work. A nested interrupt or a fresh one on the device stack can post a request. Only the outer return to a worker can act on it. Leave it set if the context cannot switch.

- The [switcher](../src/nucleus/switching.npk) checks the thread's original limit and frame address. Preserve `g.changing` until `arrive` finishes. The device stack must be empty when the assembly saves the outgoing continuation.
- The [floor](../src/floor/x86_64/entry.asm) aligns the frame address down to 16 and saves 56 bytes below that. Only a matching timer continuation can resume below the checked limit. Never call Nitpick there.
- On resumption, `R12` still names the interrupted frame and `R13` the old limit. Use a fresh device stack with the thread's list for `arrive`. Leave IF clear through restoration of the frame. Both the return hook and `arrive` need private copies of the error trail, including sites beyond the count.

## Deferred switches and idle

A pending turn can run a peer before the final `unpin_cpu`, `walk_done` or `interrupts_restore(true)` returns. Finish protected updates first. Keep the original IF when leaving a nested exclusion. The last [spin release](../src/nucleus/spin.npk) lets the drain finish before restoring IF.

- The [floor](../src/floor/x86_64/floor.ll) saves the previous cleanup flag and sets it across `npk.runtime.give_back`. A guard can release its pin there. Nested drops and interrupted returns must leave the request pending until the outer call finishes.
- With a request pending and IF set, [`floor_poll`](../src/floor/x86_64/entry.asm) can enter the outer return path once through `int 0xfb`. Exclude this vector from device, timer and interprocessor assignments. It needs no controller acknowledgement. A real interrupt can consume the request first. Check IF in the saved frame too. A software interrupt can enter with IF clear.
- On boot with IF clear, call `run_next()` to run ready workers. Call `idle_once()` only if an interrupt can wake the processor. It returns false if sleeping would be unsafe or there is work to do. On wake IF is clear again. Recheck the queue even if the interrupt did no work.

## A sleeping guard

Use a [sleeping lock](../src/nucleus/sleep_lock.npk) on the boot CPU after `prepare_locks`. The [compiler example](../tests/accept/sleeping.npk) expects a free lock. When a peer can own it, handle the busy case.

```nitpick
SleepHeld<int64>?:attempt = raw sleep_try(item);
if (attempt == NIL) { pass false; }
SleepHeld<int64>:h = move(attempt) ??! Unreachable;
int64->:p = raw sleep_data(@h);
<-p = <-p + 1i64;
pass true;
```

- Keep levels strictly increasing from 1 through 999. Take sleeping locks before spin locks. Leave two list entries for the wait and ready queue guards. A busy attempt consumes no entry. Retrying on the same processor in a tight loop can keep the owner from running.
- Use `sleep_take(item)` for the same optional guard when a worker can block. On contention it parks in arrival order. Boot, a worker with a pending stop or registration, or a worker that cannot switch gets `NIL` on contention. Only the kernel root permits parking. A free lock can still be taken.
- A stop before handoff wakes the worker with `NIL`. Once chosen, the worker owns the grant even if a stop arrives before it runs. The next interruptible wait observes that stop. Allow the guard to drop on all return paths.
- A [worker](../src/nucleus/sleep_probe.npk) can yield or park while it holds the guard. Keep both the guard and its borrowed data in the original thread. The producer that wakes it must be able to run without taking that lock.
- Compiler cleanup releases the guard on return, including an error. End the guard before thread exit. Boot must drop its own guards before ending the group.

## Initializing once

Use [`Once<T>`](../src/nucleus/once.npk) inside the nucleus for a value that stays in place until its owner drops. The [compiler example](../tests/accept/once.npk) uses two fixed fields. The [boot test](../src/nucleus/once_probe.npk) keeps the cell in a shared object.

```nitpick
Once<Pair>:item = raw once_new::<Pair>();
Error?:problem = raw once_init(@item, 7i64, make_pair);
if (problem != NIL) { pass 0i64; }
fixed Pair?[]:view = raw once_view(@item);
Pair:p = view[0i64] ??! Unreachable;
pass p.left + p.right;
```

- Implement `OnceValue` for the payload. Follow the [shared field rules](#a-shared-object). The payload owns its data. Check aliases and nested types for borrowed pointers or slices. Only a separately counted object needs a `Ref` accessor.
- Make the cell on the boot processor after scheduler setup. A worker able to park can call `once_init` with a context and a fallible maker. Pass a fresh `raw keep(@r)` for a counted context. The maker can sleep. Keep its dependencies free of cycles. Recursive entry on the same cell gives `RecursiveOnce`. A caller that cannot start or wait gets `CannotInitialize`.
- A returned error goes to that maker's caller. Its partial work must be safe to retry. Every waiter wakes and competes again. One success ends all attempts. A ready `once_init` returns `NIL` without calling the maker, even on boot.
- To read without waiting use `once_view`. Before publication its length is zero. Afterwards it has one occupied slot. Keep the view within the lifetime of the original cell. Never replace the cell or a containing object.

## A registered wait

Create a [wait list](../src/nucleus/wait.npk) with `wait_list()` once per condition. A copy names the same list. The group reserves four links per context. In a worker, register first, check the condition under its own synchronization, then release all spin guards before sleeping. Here the [one-slot channel](../src/nucleus/wait_probe.npk) has a single reader and a single writer.

```nitpick
// A notification can arrive with the slot still full.
while (true) unbounded {
    Registration:t = raw wait_begin(p.writable);
    if (p.value.load() == 0i64) {
        p.value.store(n);
        discard(raw wake_one(p.readable));
        pass NIL;
    }
    if (!(raw wait_sleep(move(t)))) { !!! Unreachable; }
}
```

- Keep the registration in its original context. Returning on success or error unlinks it. `wait_sleep` consumes it even on failure. A true return means to register and check again.
- Publish the change before calling `wake_one` or `wake_all`. The first selects the oldest unnotified registration. The second returns the number newly notified. Both work in a device interrupt without allocation. An empty list keeps no credit for a future registration.
- Append each link separately to the [registry](../src/nucleus/wait.npk). Its number is one plus four times the context index plus the link index. Zero ends the chain. Keep the registry guard until the broadcast finishes. Winners can only unlink after the traversal.
- A pending wake skips the park. With IF clear on the boot processor the [switcher](../src/nucleus/switching.npk) can commit a park, release both guards and still receive a wake before saving RSP. Leave the stack claimed until `arrive`. A spin guard at registration or sleep causes `SleepWithLock`.

## Several wait lists

Add one distinct list at a time. [`wait_add`](../src/nucleus/switching.npk) consumes its input. A duplicate or a fifth link returns `NIL` after releasing all earlier owners. The [two-list test](../src/nucleus/wait_probe.npk) uses a bounded loop to check that both predicates are read again after a spurious wake.

```nitpick
Registration:x = raw wait_interruptible(a);
WakeId:id = raw wait_id(@x);
Registration?:both = raw wait_add(move(x), b);
if (both == NIL) { pass NIL; }
Registration:t = move(both) ??! Unreachable;
```

- After adding the last link, check **every** condition under its own synchronization. An event can have arrived before its list was linked. Return directly if ready. Otherwise call `raw wait_event(move(t), pending)` after releasing the guards. `NIL` means the wait could not complete. A `Reason` gives the first event.
- Send a copy of `id` to a timer or another delayed source. `wake_attempt(id, why)` returns false if this attempt has ended or already has a winner. A list wake uses `Reason.Notified`. A timeout uses `TimedOut`, a directed cancellation uses `Cancelled` and an interruption uses `Interrupted`. The [race test](../src/nucleus/wait_race.npk) uses all four.
- The signal hook `pending` runs with IF clear before the park decision. It must be a short, nonblocking check. A true result competes with earlier events. A later signal can call `wake_attempt`. `request_stop(j)` records a stop until the worker exits. It affects interruptible registrations only.
- Keep the condition or event count in the producer's state until a consumer observes it. A second notification can lose the election. After `Notified`, register again and recheck the state. A new attempt has a fresh ID, even on the same thread and the same lists.

## A join handle

[Start a job](../src/nucleus/switching.npk) only from boot for now. The call consumes the box even on failure. The [job probe](../src/nucleus/job_probe.npk) tests each reservation and the dropped handle.

```nitpick
Join?:ticket = raw thread_start("worker", move(task));
if (ticket == NIL) { pass NIL; }
Join:worker = move(ticket) ??! Unreachable;
pass raw thread_join(@worker);
```

A successful join returns one `Outcome`, including when the worker returned an error. A worker can wait for a parked peer. Boot runs the ready queue and returns `NIL` if the result still needs an outside event. It can retry with the same handle. A repeated join, a cycle (including a self-join) or a caller that cannot switch also gives `NIL`. To detach, let the handle go out of scope. Never hold a guard across a join. For a `fixed` handle in a shared object, keep the reference alive and call `join_shared` by value ([N29](../research/findings.md#n29-returning-a-popped-owner-through-a-guard)).

## A clock deadline

Use [clock_scale](../src/formats/scale.npk) for a frequency in rational Hz. It rejects zero in either operand and a whole nanosecond count per tick too large for 64 bits. Start a [clock](../src/formats/clock.npk) once at the boot sample. With the same clock, a fresh sample and a delay in nanoseconds, a caller returning `uint64?` can write

```nitpick
Reading:r = raw clock_read(c, tick);
if (r.status != Sample.Ready) { pass NIL; }
Instant?:target = raw after_ns(r.time, delay);
if (target == NIL) { pass NIL; }
pass raw clock_deadline(c, target ??! Unreachable);
```

The result is an absolute counter value. A deadline already reached can give a tick in the past. Treat it as due. Handle `NIL` as a range or sample failure. Keep an outstanding deadline as an `Instant` and convert again if the counter changes.

Give `clock_rebase(c, tick, origin, rate)` the old and new counter values for the same moment. The returned clock keeps the fractional nanosecond exactly at the same divisor. Changing to a different numerator `p` loses less than `1/p` ns each time. A backwards or saturated reading refuses the change.

## Reading monotonic time

On the boot CPU call [`monotonic()`](../src/nucleus/timekeeper.npk). A function returning `Instant?` can set a deadline with

```nitpick
Moment:m = raw monotonic();
if (m.status != Health.Ready) { pass NIL; }
pass raw after_ns(m.time, delay);
```

Keep the resulting instant. `deadline_tick(target)` checks the source again and gives an optional absolute tick. Handle a failed conversion or a target already due. `Offline`, `Stalled` and `Saturated` cannot establish elapsed time. Bound every wait independently of the source. The [boot test](../tests/kernel/clock_test.npk) also reads the clock from IRQ0.

## Calibrating the local countdown

During `timer_start`, keep IF clear and the timer masked. Leave the countdown running from the first counter read to the last. Only [the driver](../src/nucleus/apic_timer.npk) reads the register. It returns one `CountRead` with both clock samples and the count by value. The [host test](../tests/host/one_shot_test.npk) supplies the same data from a sequence.

Call [count_point](../src/formats/one_shot.npk) with zero for the first endpoint. For the final endpoint pass the polling time that reached the 10 ms minimum. Only a valid read taking more than 50 µs permits another sample. The next pair must start at or after the previous pair ended. Failure after eight reads, a bad clock or a zero count ends this attempt. Check `count_interval` before subtracting the counts or publishing the measured rate.

## Reading wall time

Call `wall_time()` through [kernel time](../src/kernel/time.npk) on the boot processor outside interrupts. A missing reading gives `NIL`. The [compiler example](../tests/accept/clock.npk) converts a successful reading with `from_unix`. Keep the nanosecond fraction with its second. Half a second before the epoch is second −1 plus 500,000,000 nanoseconds.

Normal boot calls `start_wall()` after clock installation, with IF clear and the scheduler timer idle. It can fail without stopping boot. The [clock test](../tests/kernel/clock_test.npk) can also call `set_wall`. An invalid adjustment preserves the old offset. Use [monotonic time](#reading-monotonic-time) for elapsed intervals and deadlines.

## Numbers from outside

`+` stops the kernel when a sum doesn't fit. In `tbb64` it becomes the marker `ERR` instead, and stays that through all further steps. Compiled, this is an addition and a few comparisons.

```nitpick
func:behind = int64(int64:offset, int64:count) {
    if (offset < 0i64 || count < 0i64) { fail EINVAL; }
    tbb64:sum = (offset =>! tbb64) + (count =>! tbb64);
    if (is_err(sum)) { fail EOVERFLOW; }
    pass sum => int64;
};
```

- Convert with `=>!`: it turns the one value that `tbb64` can't hold into `ERR`. With `=>` it would stop the kernel.
- Test with `is_err` before anything else. Comparing an `ERR` stops the kernel, too.

## Bytes from outside

A parser has one function that reads a number and fails at the end of the bytes. Everything else is built on it. This one is in `src/kernel/elf.npk` of the prototype.

```nitpick
func:get = int64(uint8[]:bytes, int64:at, int64:size) {
    if (at < 0i64 || at > bytes.len - size) { fail NotAProgram; }
    uint64:value = 0u64;
    for (int64:i in 0i64...size) {
        value = value | ((bytes[at + i] => uint64) << ((i * 8i64) =>! uint64));
    }
    if (value > 7FFFFFFFFFFFFFFFhexu64) { fail NotAProgram; }
    pass value =>! int64;
};
```

Here `bytes.len - size` can't overflow, and `at + i` is below `bytes.len`. Write the comparison this way round, not `at + size > bytes.len`.

When the caller owns the input, a parser can return a `fixed uint8[]` view of part of it. [The command line parser](../src/formats/words.npk) returns two such views in a `Word`. Bind the source before taking a view so its lifetime covers the result. `string_slice` copies nonempty text and needs a heap.

## Reading a USB configuration

Give the [reader](../src/formats/usb.npk) an unchanged private copy of the bytes received. Use `raw usb_device(b)` for a complete device descriptor. The result copies its fields. A short first read of the device or configuration header is insufficient.

1. For a complete configuration, supply four `uint64` scratch words per advertised interface. Check that the header fits before reading the count at byte 4, or provide 1,020 words for any count. Use caller storage outside the kernel stack for the maximum. The reader clears the words it needs.
2. Use `raw usb_configuration(data[0i64...data.len], work)` as in the [compile test](../tests/accept/usb_views.npk). The explicit slice matters for [mutable parameters](../research/findings.md#n43-forwarding-a-mutable-slice-to-a-reader). Keep both arguments live and the bytes unchanged. A short workspace or a malformed descriptor anywhere gives `NIL`.
3. For a valid configuration `c`, call `raw usb_setting(@c, number, alternate)`. The default alternate is zero. A missing pair gives `NIL`. The setting's bytes start with its interface descriptor and stop immediately before the next interface descriptor or at the end of the configuration. They include intervening opaque descriptors.
4. Use `raw usb_endpoint(@s, i)` with a zero-based index into that setting. A missing index gives `NIL`. The result copies the fields and gives a byte offset relative to `s.bytes`.

The reader checks structure. Keep class data, packet sizes, intervals, power, companion descriptors and string indices untrusted until their own checks pass. Selecting a view sends no request to the device.

## Checking USB pipes

Use the [device and configuration](#reading-a-usb-configuration) from the same enumeration. The device's `bcdUSB` identifies a specification revision. Take the actual link speed from the port.

1. Call `raw usb_pipes(d, c, speed)` with `Speed.Low`, `Full`, `High`, `Super` (5 Gbit/s), `Plus10` or `Plus20`. Both 10 Gbit/s links use `Plus10`. Even a malformed companion in an unselected alternate gives `NIL`.
2. Keep the [configuration copy alive](../tests/refuse/return_usb_pipes.npk) and unchanged. The view `p` keeps the [speed](../tests/refuse/replace_usb_speed.npk) and the packet size in bytes for endpoint zero in `p.control`. Read a fresh copy and start again after a speed change.
3. Use `raw usb_pipe(@p, number, alternate, index)` for a zero-based endpoint position within that setting. Check for `NIL` before using the [copied fields](../tests/accept/usb_views.npk).

`packet` counts bytes per packet, `burst` counts packets per transaction and `transactions` counts transactions per service interval. The last two counts start at one. For periodic transfers use `period_us` for the requested interval and `bytes` for the payload budget. A companion can request less than the product of the three limits. A zero budget offers no payload. For bulk and control both periodic fields are zero. A bulk endpoint's `streams` is the decoded count, zero if unsupported.

The [checks](../scripts/check-usb-pipes.py) cover the limits of individual pipes. Use the [binding check](#binding-a-usb-configuration) to verify power, interface associations, feedback pairs and string references before binding a driver.

## Binding a USB configuration

Use `raw usb_bind(d, c, speed, budget_ma)` on a validated [device and configuration](#reading-a-usb-configuration) once the port's link speed and available current in milliamps are known.

1. Keep the [configuration copy alive](../tests/refuse/return_usb_binding.npk) and unchanged while the `Binding` or any [borrowed setting](../tests/refuse/return_usb_bound_setting.npk) lives. Checked fields such as `power_ma` are [sealed](../tests/refuse/replace_usb_power.npk).
2. `usb_bind` runs `usb_pipes`, checks configuration `bmAttributes` (bit 7 set, bits 4..0 zero), scales `bMaxPower` by 2 mA at USB 2.0 speeds and 8 mA at Enhanced SuperSpeed against `budget_ma`, validates Interface Association Descriptors (type 11), rejects nonzero reserved bits in endpoint `bmAttributes` and validates explicit and implicit isochronous feedback endpoints across all settings.
3. Use `raw usb_bound_setting(@b, number, alternate)` and `raw usb_bound_pipe(@b, number, alternate, index)` to inspect settings and pipes, `raw usb_association(@b, number)` and `raw usb_association_at(@b, i)` for IADs, and `raw usb_feedback(@b, number, alternate, index)` to resolve explicit or implicit feedback for an asynchronous OUT or adaptive IN isochronous data endpoint.
4. Use `raw usb_string_indices(d, @b, out)` to collect every distinct nonzero string index across the device, configuration, IADs and interface settings in deterministic order without modifying `out` on insufficient space. Use `raw usb_choose_language(lang_bytes, preferred)` on descriptor zero before fetching text with `usb_string`.

The [checks](../scripts/check-usb-bind.py) verify power, associations, feedback and string references on the host. No bus transfers or driver binding happen here.

## Reading USB strings

The [USB reader](../src/formats/usb.npk) takes an exact, stable copy of one complete reply. The device returns the same descriptor type for language IDs and for text. Keep the index from the request. A zero name index in a device, configuration or interface means that name is absent.

- For a request at index zero, use `raw usb_language(b, i)` starting at position zero. Each value is a raw little-endian language ID, in device order. A malformed header or a position outside the list gives `NIL`. Treat a missing first ID as an unusable list. The reader leaves language choice to the caller.
- For an ordinary Unicode string requested at a nonzero index, use `raw usb_string(index, b, out)`. A bad header, invalid UTF-16LE, zero index or short destination gives `NIL` without changing the destination. A count of zero is a successful empty string. Read only the returned number of bytes. The text may contain U+0000 anywhere and the reader appends nothing.
- Keep the [input and output separate](../tests/accept/usb_views.npk) for both passes. When forwarding mutable parameters give [explicit slices](../tests/refuse/overlap_usb_string.npk). The longest even descriptor has 254 bytes including the two-byte header. `USB_STRING_BYTES` leaves 378 UTF-8 bytes for up to 126 code units.

The [converter](../src/formats/utf16.npk) checks all lengths and pairs before writing. USB uses `Zeros.Counted`. [EFI commands](#keeping-the-efi-command) use `Zeros.Final` and cap the destination at `LINE_BYTES`.

## Reading a HID report descriptor

Give [hid_parse](../src/formats/hid.npk) a stable copy of the complete HID report descriptor and three caller-owned slices for `Report`, `Field` and `UsageRange` storage.

1. Call `raw hid_parse(desc, reports[0i64...reports.len], fields[0i64...fields.len], usages[0i64...usages.len])` as in the [compile test](../tests/accept/hid_layout.npk). Use explicit slices for mutable parameters ([N43](../research/findings.md#n43-forwarding-a-mutable-slice-to-a-reader)).
2. Keep all three caller buffers alive and unchanged while the returned `Layout` lives. Returning a `Layout` backed by local [reports](../tests/refuse/return_hid_reports.npk), [fields](../tests/refuse/return_hid_fields.npk) or [usages](../tests/refuse/return_hid_usages.npk) is refused, as is mutating [`layout.numbered`](../tests/refuse/replace_hid_numbered.npk).
3. Use `raw hid_report_find(@layout, dir, id)` and `raw hid_report_bytes(@layout, r)` for the total report byte length including the leading Report ID byte when `layout.numbered` is true. Constant padding advances `bit_offset` and `r.bits` without emitting a `Field`.
4. Use `raw hid_field_usage(@layout, field_index, usage_index)` to resolve usages. For Variable fields (`flags & 2 != 0`), indices up to `count - 1` past the last declared usage repeat that final usage. For Array fields, indices past the declared usage sequence return `NIL`.

The [host checks](../scripts/check-hid.py) validate descriptor syntax, bounds, offsets and usage lookups. Use the [report helpers](#reading-and-writing-hid-reports) to decode received packets and encode Output or Feature reports.

## Reading and writing HID reports

Pass the expected `Direction` alongside the parsed [Layout](#reading-a-hid-report-descriptor) so Input, Output and Feature fields can never be confused across reports sharing an ID.

1. Call `raw hid_report_match(@layout, dir, packet)` on a received report. When `layout.numbered` is true, byte zero must hold a valid Report ID; extra trailing transport bytes are allowed, while truncated packets return `NIL`.
2. Call `raw hid_read_value(@layout, dir, packet, field_index, elem_index)` for any 1- to 32-bit field. Values are sign-extended when `logical_min < 0` and returned as `int64` alongside `in_range` and `null_state`.
3. For Array fields, call `raw hid_read_array_usage(@layout, dir, packet, field_index, elem_index)` to map in-range values relative to `logical_min` to their 32-bit HID usage (returning `NIL` for Variable fields, out-of-range values and Null State).
4. To build an Output or Feature report, call `raw hid_init_report(@layout, dir, report_id, out[0i64...out.len])` to zero the exact report length and write any leading Report ID without modifying `out` when short, then call `raw hid_write_value(@layout, dir, out[0i64...n], field_index, elem_index, value)` for each element.

The [report tests](../scripts/check-hid-reports.py) check all 32 bit widths at every alignment 0..7, recorded keyboard, tablet and composite reports, and round-trip encoding.

## Following an interpreter

Read the first `SCRIPT_WINDOW` bytes or through EOF. Give just the bytes read to `Program:p = relay program_head(prefix);`. See the [test provider](../tests/host/script_test.npk) for both replies.

- `Program.Redirect(s, depth)` borrows the current prefix. Keep that storage until the name and argument are saved. An empty argument slice means the argument is absent. Open the exact bytes of `s.name`, even when they are not UTF-8. Relay any lookup error. Pass the next prefix and the file's permissions in a `FileHead` to `relay follow_script(depth, f)`. Use the new depth on each redirect.
- `Program.Binary(h)` gives the header for step 2 below. If `elf_path` returns a nonempty name, relay its lookup and give the file's first 64 bytes to `relay follow_loader(f)`. A short read gives `EIO` even for a valid script. The returned header locates the loader's table.

Keep the [lookup outside a generic callback](../research/findings.md#n38-a-provider-that-receives-a-borrowed-name). A directory or a file without execute permission gives `EACCES` before either reader checks its contents.

## Reading an ELF image

The [ELF reader](../src/formats/elf.npk) asks for at most three pieces of a file. Keep the table and name in separate storage. The header itself is copied. The [host test](../tests/host/elf_test.npk) shows how to supply short reads at EOF.

1. Read `ELF_HEADER_SIZE` bytes from zero. `relay elf_header(first)` gives a `Header` with `offset` and `table_size` for the next read.
2. Give exactly those bytes to `Image:m = relay elf_image(h, rows);`. Keep them unchanged for the whole life of `m`. Iterate over `0i64...h.count` with `raw elf_segment(@m, i)`. It returns `NIL` for an invalid index. Process `PT_LOAD` entries in order.
3. For a nonzero `m.path_size` read that many bytes at `m.path_offset`. Use `fixed uint8[]:name = relay elf_path(@m, path);` and keep the source live. A short read gives `EIO`. A complete field must end in zero even when an earlier zero ends the name.

An image with `map_fault` still needs interpreter lookup. Handle errors there while the old program is intact. At mapping time fail the new program if `map_fault` is set. Otherwise check the chosen load bias, final page ranges and permissions before mapping anything.

## A boot record

The [shared record](../src/formats/handoff.npk) separates counts in the kernel copy from the physical spans occupied by the loader. Use `boot_entries()` and `boot_modules()` for the copied rows. Use the spans in `boot_info()` for reservations. Two 48-byte descriptors can occupy a 96-byte map. A 24-byte entry in the kernel copy says nothing about that count.

Before copying, check `room` with the proposed counts and the actual array capacities. Slot zero holds the kernel command and slot `i + 1` holds module `i`'s name. A missing line has no source span. A supplied empty line occupies its terminator. Only the copied text length belongs in the slice.

Validate the source format in its producer, then check `fits` before publishing. [PVH](../src/formats/pvh.npk) checks every module and name address even before the first write. The [boot CPU](../src/nucleus/boot.npk) takes the capture once, then publishes stage 2. Keep the arrays and reservation scratch in kernel state. For the common readers take a field pointer to the snapshot. Return a scalar count from the helper and slice permanent storage at the caller.

## Replaying a firmware memory map

The [collector](../scripts/firmware_map.py) keeps the original sysfs strings. Use the [capture and replay instructions](../tests/data/memmap/README.md) for a new computer. Only `System RAM` supplies memory. Keep `ACPI Tables` as reclaimable and `ACPI Non-volatile Storage` as NVS. Other labels remain in the capture and resolve as reserved.

The [Nitpick test](../tests/host/firmware_map_test.npk) receives the two addresses unchanged. Reject reversed endpoints and a single range from zero through the maximum address. Then `(last - first) + 1u64` fits, even if the exclusive end would be 2⁶⁴. Only pass a successful map to the comparison.

The [Python model](../scripts/check-firmware-map.py) finds all inputs covering each interval using unbounded integers. Join touching regions only if the kind and claim agree. Round usable regions inward to pages before keeping the longest 512 runs. Compare the byte map even for a range that yields no free pages.

Replay `scripts/plant.py inclusive-end` to drop the last byte of a reservation. It covers addresses 1 through 4,096 in three pages of RAM. The missing byte gives the second page to the allocator.

## Reading an x86 zero page

Pass [read_params](../src/formats/boot_params.npk) a 4,096-byte copy and its physical address. For other inputs, list disjoint physical spans in `Copies.ranges` and concatenate their bytes in the same order in `Copies.bytes`. Keep the page separate. A command or record must fit in one span. A high initramfs only needs a descriptor.

The decoder accepts the [setup header](https://docs.kernel.org/arch/x86/boot.html) from version 2.02. It uses the [zero page layout](https://docs.kernel.org/arch/x86/zero-page.html) and the x86 user-space declarations in `asm/bootparam.h`, `asm/setup_data.h` and `linux/screen_info.h`. A command must include a zero within the advertised character limit plus one byte. A linear VESA or EFI mode needs 16, 24 or 32 bits per pixel, enough space for every row and disjoint colour masks.

Use the outputs only on `Status.Ready`. A failed decode may have written scratch rows. Keep the first `setup_count` spans in `taken` unchanged and pass that same array to [reserve](../src/formats/reservations.npk). They cover direct records and indirect payloads, including unknown types. The decoder allows 24 nodes and 64 KiB in total. The [test fixtures](../tests/data/boot/loader.npk) use little-endian fields and deliberately unaligned records.

## Using the protected entries

Build with `scripts/build.sh --setup -O2 src/npkos.npk`. The [header](../src/floor/x86_64/setup/header.asm) ends at `0x202 + file[0x201]`. Load `syssize * 16` bytes from `(setup_sects + 1) * 512` at 1 MiB. Keep the whole `init_size` clear of every other live object. Supply flat code and data selectors 0x10 and 0x18 with IF clear. The [test ROM](../tests/boot/setup/loader.asm) shows both initial states.

Use ESI for the 32-bit entry at the start of the payload. For the 64-bit entry at payload + 0x200 use RSI. Identity map the payload through the last byte of `init_size`, the zero page and the command. The [entry](../src/floor/x86_64/setup/entry.inc) copies even a high page into the low image. Only the page may be high. Use the original address for reservations. The saved command includes its terminator. The [reader](../src/nucleus/setup_start.npk) appends up to 64 KiB of direct records to that copy before decoding.

Run `scripts/make-image.py -O2 --setup --boot` with and without `--kvm`. Repeat the build and boots at `-O0`. Replay the file-relative offset with `scripts/plant.py setup-offset`.

## Entering in real mode

Use the [same file](#using-the-protected-entries) for all three entries. The [disk test](../tests/boot/setup/disk.asm) loads the four-sector prefix into segment 0x5000. QEMU supplies the protected bytes at 1 MiB and the initramfs separately. Another test uses QEMU's own `-kernel` loader.

- Choose a setup segment from 0x1000 through 0x9000 with 16 KiB free below both the conventional memory limit and the extended BIOS data area. Set the `CAN_USE_HEAP` bit and give `heap_end_ptr` a value of at least 0x3e00. Put any command after the heap within conventional RAM. Include its terminator. Put any initramfs after the entire kernel extent through at most 0x37ffffff.
- Enter with IF clear, DS, ES and SS at the setup base, a valid stack and CS at the setup segment plus 0x20 with IP zero. The [entry](../src/floor/x86_64/setup/real.asm) uses a separate page at offset 0x1000. Its stack grows down from 0x4000. Keep offsets relative to DS when building the far pointer.
- Request 24 bytes with a fresh SMAP signature. Only accept complete 20-byte replies or 24-byte replies with attributes equal to one. Keep all 32 bits of each continuation. Count the current row before testing for zero. A carry at any point discards the map. See [the firmware tests](../research/2027-01-02-setup.md#real-mode-under-seabios) and replay with `scripts/plant.py e820-last`.

## Checking the GRUB BIOS entry

The [menu](../tests/boot/loaders/grub-bios.cfg) loads the checked `bzImage` and the same archive as the other setup tests. The [runner](../scripts/setup_grub.py) builds temporary El Torito media with [verified GRUB packages](../scripts/loader-tools.sh). Run the [setup commands](#using-the-protected-entries) and `scripts/plant.py grub-entry`.

- Use `setup_bits` for the protected entry and `setup_source` for the original page. The real-mode route also used setup32. Look one page below the source for the setup instructions, the final BIOS reply and the completed count. GRUB itself can execute code at 1 MiB before the transfer.
- Compare the full supplied page with the saved copy. Read the line and module addresses from that page. On success compare the copied rows, the command and module spans, the archive bytes and every free run. Only the fixed 128 MiB Q35 test assumes a single usable interval above 1 MiB.
- Keep the `linux` rejection separate from the two [ROM replays](../research/2027-01-02-setup.md#checking-both-grub-commands). Reuse the physical addresses from GRUB. Change only the two bytes at 0x1fe in the control copy. A change in loader behaviour needs a new comparison of the file, supplied page and saved page.

## Placing the kernel

The [placement model](../src/formats/placement.npk) takes the four `PT_LOAD` headers in [link order](../src/floor/x86_64/kernel.ld). Pass the physical span of the complete readable ELF file. Offsets in the headers are relative to that file. The caller supplies the headers and ensures they belong to it.

First build a complete [memory map](../src/formats/memory_map.npk) with all active tables, stacks, loader records, modules and firmware claims. Use only a successful map. Pass the same [address ceiling](../src/formats/reservations.npk) to `place`. An interval above the first GiB is out of reach during bootstrap. The first MiB stays reserved.

```nitpick
Transfer[4]:steps = [];
Placement?:found = raw place(@m, loads, source, cap, steps[0i64...4i64]);
if (found == NIL) { pass false; }
Placement:k = found ??! Unreachable;
```

On refusal all four slots keep their old contents. On success reserve `k.footprint` before allocating anything else. Each transfer copies `input.length` bytes from `input.start` to `output.start`. Zero the remaining bytes of the output. An empty input can still have a large output. The plan performs no writes to physical memory.

Use `loaded_address(@k, address)` to convert a linked address to its physical address. Use `linked_address(@k, physical)` for the inverse. Both stop at the exact image end, before any final page padding. A translation says nothing about access permissions or the presence of a mapping. The boot load loses its high alias at the switch to the kernel root.

The [host checks](../scripts/check-placement.py) use a byte map for generated cases. After a build try `scripts/check-placement.py build/host/placement_test.O2 --images build/O2/{npkos,tables_test}.elf` for a normal image and one with a 2 MiB segment alignment.

## Copying a kernel

Pass [kernel_plan](../src/formats/kernel_image.npk) a complete, stable ELF file and its exact physical span. It reads the program table, checks the Xen note against the entry in the boot load and calls `place`. The kernel uses the same program header layout as a Linux program. Its linked addresses are in the upper half and its four loads have fixed roles. The user program mapper applies different rules.

Use [reserve_loader](../src/formats/reservations.npk) when extra loader storage must stay occupied. Keep the first `h.setup_count` entries of `taken` intact and append any other live claims. Pass the **total** prefix count. The survey uses the remaining slots as scratch. Once placement succeeds, append the footprint to the prefix and repeat the survey before the first destination write. Keep the allocator closed through the last write. A failed survey leaves the scratch outputs unusable.

The [loader probe](../src/nucleus/loader_probe.npk) uses a single PVH module below 1 GiB, with the original boot stack and identity mapping active. Only its test kernel has this path. [The runner](../scripts/loader.py) fills the destination and its neighbours with nonzero bytes before starting QEMU. It reads the module back at the address in the original PVH descriptor. Run `scripts/plant.py kernel-tail` to leave one byte of the last load uncleared.

## Running the copy

Only [loader_test](../tests/kernel/loader_test.npk) may ask `stage_kernel` to run the copy. The [build](../scripts/build.sh) exports `image_delta` and `moved_root` to its assembly. The ordinary kernel also exports both for EFI. The other test images can treat both as zero. Pass `false` to stop after copying. With `true`, it checks the fixed PVH root, places the image at 9 MiB plus one page and fills [nine temporary tables](../src/nucleus/handoff_tables.npk). Their storage belongs to the writable load. The linked end must fit below or at KBASE + 6 MiB. The low identity mapping starts **after** the complete footprint. Only early grants need it.

[The assembly](../tests/kernel/loader_test.asm) compares the copied text and constants with the running image, checks the data word and the zero fill, then installs any SMAP patches in the copy. The executable pages are read-only as soon as they are mapped by the new root. Keep IF clear on the boot CPU. No call, push or stack write can intervene between copying the live stack and loading CR3. The stack, processor tables and captured handoff keep their virtual addresses. Both physical images stay reserved.

Use `image_bounds` and `image_sections` for physical addresses. Add `image_offset()` to a physical image address to get its linked address. The RAM window always adds `WINDOW`. Use the linked addresses directly for callers and panic bounds. Run `scripts/boot-test.py 'kernel handoff' 'kernel copy' 'live root' 'frame table'` and repeat with `--kvm`. The [host](../scripts/loader.py) checks the tables and [frame records](../scripts/frames.py) after exit.

## Reading an ACPI table

After `prepare_blocks` on the boot CPU with the kernel root active, pass `raw boot_rsdp()` and caller storage to [read_directory](../src/kernel/firmware.npk). Only `NIL` selects the BIOS search. A supplied but unusable address, including zero, fails. Zero as the returned length means there is no usable copy. Only pass the exact successful prefix to `find_table`, together with a four-byte signature and a separate destination. That call returns the byte count of the first matching table it can copy, or zero. On failure either destination may contain partial data.

The [guest test](../tests/kernel/areas_test.npk) uses small arrays for known Q35 tables. For larger requests use fallible storage. Check the whole header again after copying. The [host tests](../tests/host/acpi_test.npk) exercise the same decoder on truncated inputs.

After directory discovery, call [read_madt](../src/kernel/firmware.npk) with the directory prefix, separate scratch bytes and an `Item[]`. The [listing](../tests/kernel/areas_test.npk) handles `NIL` before using `Topology.count`. Only the first `count` items are valid. Scratch bytes can be reused immediately. The [decoder](../src/formats/madt.npk) limits pairwise identity checks to 1,024 output items. Use a smaller caller limit when possible.

Match `Item.Cpu` by ACPI UID or APIC ID only after checking availability. Only `Enabled` is ready to run. A disabled slot can reuse both numbers. For a local NMI check `all` before using its UID. Treat a GSI from `Item.Nmi` as reserved when assigning device interrupts.

Call [read_platform](../src/kernel/firmware.npk) with the directory prefix, scratch bytes, `cpu.physical_bits` and an `Ecam?[]`. Only the first `windows` slots are usable, at most 1,024. An address already includes the first bus offset. For bus `b` in that interval add `(b - first) * 1048576` bytes. Check the optional timer and console separately. The console's `stride` and `width` are in bytes. No description authorizes I/O.

For [locality](../src/formats/locality.npk), pass the exact MADT item prefix to [read_locality](../src/kernel/firmware.npk) with the directory, scratch space, physical width and an `Affinity[]`. The view borrows both output arrays. Keep them unchanged until the last lookup. Empty entries select domain zero. With entries but no usable matrix, `side` is zero and `distance` gives `NIL`. A returned 255 means unreachable. Check `cpu_domain` only for processors from that MADT and `memory_domain` only for known RAM.

## Building the EFI application

Use `scripts/build.sh --efi -O2 src/npkos.npk` for a fresh kernel and its host checkers. The [packager](../scripts/make-image.py) snapshots the ELF, runs the kernel planner on those bytes and assembles the [entry](../src/floor/x86_64/efi/start.asm) twice as Win64 COFF. It compares the complete PE files after linking. Keep the firmware objects out of the kernel's ELF link.

Pass [check_application](../src/formats/pe.npk) the original ELF bytes, their CRC32 and the code length from the input object. Keep the first instruction at RVA 4096. The reader reconstructs the two sets of section offsets using 512-byte file sectors and 4 KiB memory pages. Every absolute address needs a specific expected `DIR64` location and value. The zero entry after the current fixup is padding.

Use `scripts/make-image.py -O2 --boot` after building. The [runner](../scripts/efi.py) boots the unmodified application first. For the return checks it appends a [test caller](../tests/boot/efi/return.asm) and compares the original bytes at each virtual address. Only test callers use the binary report port. A kernel boot must reach the normal serial messages and status at the QEMU exit port. The [firmware convention](https://uefi.org/specs/UEFI/2.11/02_Overview.html) requires 32 bytes of home space and a 16-byte aligned stack before a call. Keep live locals clear of the outgoing arguments.

## Keeping the EFI command

Supply [efi_command](../src/formats/efi_options.npk) with the physical span of the application's private copy, the matching stable byte slice and a separate writable command slot. The span covers the UTF-16LE input including any trailing zero. An absent command has a zero address and count. An empty command can occupy two bytes. The returned `Line.length` counts UTF-8 bytes without a terminator.

An embedded zero, an unpaired surrogate or a command longer than `LINE_BYTES` returns `NIL` without writing anything. The first pass checks the whole input and capacity. The second reads the same copy to encode it. Reserve the loaded image throughout both passes. The [test manager](../tests/boot/efi/parent.asm) uses `LoadImage` and `StartImage` so the source can be reused while the copy is still live.

## Reading EFI tables and graphics

Call [efi_tables](../src/formats/efi_tables.npk) on the exact published prefix from [save_tables](../src/floor/x86_64/efi/start.asm). A zero length means there is no complete capture. The first 92 bytes hold the length, graphics presence, original system table address and the active mode and information prefix. The system table occupies its reported `HeaderSize` bytes, followed by exactly `NumberOfTableEntries` records of 24 bytes. Read those counts only after checking the slice bounds. Keep all copies until decoding succeeds.

On success copy `system_table`, `rsdp` and `framebuffer` into the [boot record](../src/formats/handoff.npk). ACPI 2.0 takes precedence in either order. A second entry of the same ACPI kind or a supplied zero address invalidates the capture. Leave the root pointer checks to [read_directory](../src/kernel/firmware.npk). For a GUID with bit 63 set in a word, [build the high bit](../research/findings.md#n41-the-high-bit-of-an-efi-guid).

Only an absent graphics protocol or a blit-only mode leaves `framebuffer` empty on success. The [mode](https://uefi.org/specs/UEFI/2.11/12_Protocols_Console_Support.html) gives scan line length in pixels. Use the returned `pitch` in bytes and reserve the whole reported span. A linear buffer can contain padding after the last visible pixel of every row, including the final row.

## Loading an EFI initramfs

Give [efi_prepare](../src/floor/x86_64/efi/start.asm) the image handle, system table and a private 32-byte record. Only `EFI_NOT_FOUND` from [LocateDevicePath](https://uefi.org/specs/UEFI/2.11/07_Services_Boot_Services.html) means no provider. A match must consume the whole vendor node. Pass the remaining end node, false boot policy and a zero size to [LoadFile2](https://uefi.org/specs/UEFI/2.11/13_Protocols_Media_Access.html). Keep the requested byte count as the second call's capacity. Never offer the padding at the end of the last page.

After successful preparation pass the four unsigned words to [efi_initrd](../src/formats/efi_initrd.npk) in order. They hold the base, number of pages, requested size and published length. A `NIL` result refuses the record. Four zero words mean no module and require no reservation. When `item` is present, keep `allocation` in the reservation prefix and use only `item.payload` for the archive. Allow one command slot for the unnamed module.

On a return to firmware, pass the record, system table and preparation status to [efi_finish](../src/floor/x86_64/efi/initrd.inc). Even a failed preparation can own pages. Check the returned status. If leaving boot services, transfer the entire record off the old stack before the switch and keep the pages owned through the final map.

## Reading an EFI memory map

Give [decode_efi_map](../src/formats/efi_map.npk) the exact bytes returned by `GetMemoryMap`, the reported descriptor size and version, and a writable `Entry[]`. Leave out any spare buffer capacity. A refusal returns `NIL` with the output unchanged. Keep both arrays alive and unchanged while using the view. Its `entries` slice covers only the translated rows. For row `i`, use `efi_attributes(@m, i)` for the full attribute word and `m.stride` to find the original record in `m.bytes`.

Use only the map whose key succeeded at `ExitBootServices`. Pass its entries and every live reservation to [normalize](../src/formats/memory_map.npk). They share a limit of 2,048 inputs. Count entries from the slice and reserve the physical storage by its actual size. Only the resulting free runs can supply frames. A withheld page grants no device access. The [host test](../tests/host/efi_map_test.npk) demonstrates the reservation for a live loader page.

## Leaving boot services

The [application](../src/floor/x86_64/efi/enter.inc) and [exit probe](../tests/boot/efi/exit.asm) both use [efi_exit](../src/floor/x86_64/efi/exit.inc). Pass the boot services pointer to `efi_workspace`. Zero means failure. A successful allocation has [49 pages](../src/floor/x86_64/efi/exit_layout.inc) below the first GiB. Give `efi_prepare` the record at `base + ExitInitrd`. On a return to firmware, call `efi_finish` before releasing the entire workspace.

Finish all allocations and protocol calls. Call `efi_exit` at application priority with the image handle, boot services, workspace base and address of a continuation. The loader offers one page first. On a larger size request it offers the requested bytes plus up to a page of slack from the preallocated 128 KiB. A stale key requires another full map read. The limits are eight map calls and four exit attempts in total.

A return to the caller can only report failure before the first attempt. Otherwise the continuation starts with IF and DF clear on the workspace's 64 KiB stack. RCX holds the workspace base and RDX the status. A nonzero status means stop. Never call firmware or return from the continuation. On success pass the first `ExitSize` bytes at `base + ExitMap` to the decoder with `ExitStride` and `ExitVersion`. Keep the whole allocation reserved. This stack switch alone does not set up the kernel environment for Nitpick.

## Staging the EFI kernel

Only call [efi_stage](../src/floor/x86_64/efi/kernel.inc) between successful preparation and the first map read. Pass boot services in RCX and the workspace in RDX. The [packager](../scripts/make-image.py) checks the complete file with [kernel_plan](../src/formats/kernel_image.npk) and binds its headers, rounded extent and stack offset into the application's second code page. The entry remains at RVA `0x1000`. The only relocated pointer now starts at `0x3000`. Keep the code within two pages including any appended test caller.

On success reserve `ExitPages` pages from `ExitKernel`, including the tables at `ExitRoot`. The image must fit in 5 MiB from the linked 1 MiB offset. The last six table pages cover splits in the identity map, up to four for the kernel and two for EFI code. The loader compares the finished tables with a temporary copy at `ExitMap`. The next map read can overwrite that copy. Preserve the application from one page before `efi_main` through the exclusive `ExitAppEnd`, the entire workspace and the initramfs pages.

On rejection the loader tries to release the original allocation. Check the status. A failed release can still leave a claim. On a return after successful staging, call `efi_unstage` with the same arguments before `efi_finish` and workspace release. No release is allowed after the first exit attempt.

The [probe](../tests/boot/efi/exit.asm) can stop on the workspace stack to inspect the staged bytes. `ExitStack` is a physical address. Use `0xffffffff80100000 + (ExitStack - ExitKernel)` for the kernel's stack top in the new root. Keep the continuation in EFI code until the high branch is active. The old PVH entry expects 32-bit state.

## An accepted EFI record

Check the exit status before reading the [workspace](../src/floor/x86_64/efi/exit_layout.inc). Only the successful continuation has a complete record. Keep the workspace, application and all claimed pages stable. The [Nitpick reader](../src/formats/efi_boot.npk) takes ordinary slices, with the following steps.

1. Establish access to the workspace below 1 GiB, outside the kernel image. Pass the first `RECORD_BYTES` bytes, its physical base, the actual image span, the active temporary root and the **physical** boot stack top to `efi_record`. The image length ends at the last load's memory extent, before rounding. Get these bounds independently of the record. Stop on `NIL`.
2. Use the returned `application.start + DATA_OFFSET` for the start of `.data`. Lend exactly `INPUT_BYTES` from there, including the eight bytes before the embedded ELF. The second slice is `map.length` bytes at `map.start`. Keep the header, both inputs and the writable scratch arrays separate. The reader can check offsets and lengths, but the caller must establish that the bytes belong to those physical spans.
3. Give `efi_capture` the checked record, both slices, a snapshot pointer and the entries, modules, lines and reservation arrays in kernel state. Only `Ready` publishes a snapshot. Discard the scratch arrays on failure. A module uses the second command slot even though it has no name.
4. Keep the first `setup_count` spans of `taken` through every survey. For EFI these are the whole application, exit workspace, combined kernel and table allocation, optional module allocation and optional extra loader page. [reserve](../src/formats/reservations.npk) passes that count to `reserve_loader` and adds the firmware spans. Consumers read only `payload.length` bytes of a module. Using that length for its reservation can lose part of the last page even when every free frame looks correct.

The [host test](../tests/host/efi_boot_test.npk) performs these steps with the accepted bytes from OVMF. Its simulated addresses describe guest memory only. The early probe uses the firmware root. The entry test continues under the temporary root.

## Entering from EFI

[efi_main](../src/floor/x86_64/efi/start.asm) keeps the original module record on the firmware stack for cleanup. [efi_launch](../src/floor/x86_64/efi/enter.inc) copies it into the workspace before staging. On return release each live allocation exactly once. After the first exit attempt only the continuation may run. It halts on failure. Keep the successful path free of firmware calls, including output.

The file checked by `kernel_plan` supplies the entry offset and the bounds of the SMAP patch list through [plan](../scripts/efi_kernel.py). Check the processor before leaving firmware. While the destination is writable, install the SMAP instructions if supported. Clear global translations before loading CR3. Stay in the identity-mapped EFI text until jumping to `efi_start`. The 32-bit PVH entry is separate.

[efi_start](../src/floor/x86_64/boot.asm) selects the linked stack, derives `image_delta` from CR3 and the rounded linked end, and reloads CS before `high_start`. Keep the stack header out of the usable stack. [boot_efi](../src/nucleus/efi_start.npk) adds the header back when checking the physical top. Only this kernel links the EFI capture. Keep the table pages immediately after the image so the [live verifier](../src/nucleus/efi_root.npk) can compare every slot without following any guest entry.

Use `scripts/make-image.py -O2 --boot-entry` for the two instrumented boots. The [test caller](../tests/boot/efi/exit.asm) replaces every service in its proxy with a trap on success. The full `--boot` run also uses the unmodified application from the fallback path and from a boot manager with a provider. Repeat at `-O0`. Replay the previous-key fault with `scripts/plant.py efi-stale`.

## Testing EFI boot managers

After the [EFI build](#building-the-efi-application), run `scripts/make-image.py -O2 --boot-managers`. Repeat at `-O0`. The [runner](../scripts/efi_managers.py) uses [pinned tools](../scripts/loader-tools.sh) and a private OVMF variable store per boot. The other EFI probes still use the configured firmware.

- Put the manager at `/EFI/BOOT/BOOTX64.EFI` and the application at `/npkos.efi`. Read back the fallback file. [GRUB](../tests/boot/loaders/grub-efi.cfg) announces the chainload on the serial port. Give systemd-boot exactly one entry. Check the saved PE sections and the EFI origin in the running kernel.
- Put the archive on every volume. The [Linux entry](../tests/boot/loaders/linux.conf) gives systemd-boot an `initrd` directive. The [EFI entry](../tests/boot/loaders/efi.conf) supplies the equivalent option as text. Only the first should yield module bytes. Run `scripts/plant.py efi-option` to test a missing provider with the expected command still present.
- Locate the running image from its slide and saved CR3 before reading the published workspace address. Use the checked ELF to derive the physical stack top. Compare the [accepted record](#an-accepted-efi-record) with the live claims, every copied descriptor and the complete runs printed by this boot. Firmware allocations may move between guests.

## Comparing loader handoffs

After `scripts/build.sh --efi -O2 src/npkos.npk`, run `scripts/make-image.py -O2 --boot-compare`. Repeat with `--kvm` and build and test at `-O0`. The [comparison](../research/2027-01-02-handoffs.md) runs as part of `--boot`. It makes its own setup file in the temporary directory.

1. Use the checked ELF snapshot for PVH, the flat loads and the EFI application. Match the command against the exact bytes the loader supplies. Keep GRUB's additions visible. Check module presence, length and contents separately from command text.
2. Derive [the inputs](../scripts/boot_compare.py) from the original records. In the high setup test the zero page at 4 GiB starts at 128 MiB in the RAM file. Keep the physical address in the reservation. Compare the full reservation list before resolving overlaps and rounding to pages.
3. Check the [first allocations](../scripts/boot_allocations.py) against those free runs. The small guests each have one populated frame table chunk. Check the permanent upper children before walking the window and kernel directories. The 2 MiB frame table allocation precedes the directory that maps it. The sorted grant list can merge adjacent pages and cannot establish allocation order by itself.

Run `scripts/test-loader.py` to check the model with competing gaps and damaged records. Replay `scripts/plant.py first-root` for a kernel that skips the first eligible page.

## A Linux structure

Describe each structure above the generated constants in its [ABI file](../abi). Use `member:type`, an optional array count as in `c_cc:u8[19]`, and a third part for a Nitpick spelling such as `stack:u64:stack_address`. Mark reserved fields with `:gap`. The generator also names any padding needed for alignment. Handler and restorer addresses are plain numbers.

```sh
scripts/abi.py add linux/fcntl.h 'O_*'
scripts/abi.py
scripts/abi.py --check
```

For a new header give `add` the area, for example `--area files`. It updates just the matched macros and preserves values missing from this host. Keep the part below the constants marker for the script. Use the original spelling in TOML and `LINUX_O_CREAT` in Nitpick. Only `add` runs a compiled C program.

```nitpick
use "../linux/abi/files.npk".{Stat, stat_bytes};

Stat[1]:records = [];
records[0].st_size = length;
uint8[144]:bytes = raw stat_bytes(records[0]);
```

The [encoder](../src/linux/abi/files.npk) makes a fresh array without reading either gap. Use the matching [layout](#records-and-names) for a program copy. Keep arbitrary Nitpick records out of that interface.

## An error becomes a number

Import the names you can raise from [errors.npk](../src/kernel/errors.npk). Use [errno_of](../src/linux/errno.npk) only after handling internal errors such as `Restart`. It returns a positive `int64`. The [test kernel](../tests/kernel/errno_test.npk) uses this form for both `EACCES` and `NoMemory`.

```nitpick
func:answer = int64(Lock<Table>->:table, int64:number, uint8[]:into) never fails {
    Result<int64>:r = read_next(table, number, into);
    if (r.is_error) { pass -(raw errno_of(r.err)); }
    pass r.value;
};
```

Keep the `Result` in a local, and read `.err` and `.value` only in the branches of `if (r.is_error)`. Everywhere else the compiler refuses it (`NITPICK-TAINT-001`).

Run `scripts/abi.py add errno.h 'E*'` to refresh [the numbers](../abi/errnos.toml), then `scripts/abi.py` and `scripts/abi.py --check`. Extend the kernel test separately when adding a name. Keep the translation of nucleus errors in the generator.

## Copying program bytes

Use [outside](../src/nucleus/program_memory.npk) to check the entire interval, including its exclusive end. Use a slice of at most that size. The result counts **bytes left** in the slice. On a short transfer only the prefix is usable. A successful check does not pin the pages or guarantee a coherent snapshot.

```npk
func:read_bytes = int64(uint64:at, uint8[]:into) {
    Outside:o = relay outside(at, into.len =>! uint64);
    pass raw copy_in_now(@o, into);
};
```

[The reverse direction](../tests/accept/program_copy.npk) takes a `fixed uint8[]`. Both calls refuse a nonempty transfer in interrupt context, under a spin lock or outside a program root by returning the whole count. Neither waits. Only the [copy probe](../src/nucleus/copy_probe.npk) can create a program root today. It uses the boot CPU with interrupts masked. The editor finishes each invalidation before another copy can begin.

## Records and names

Use a [generated layout](../src/linux/records.npk) with the corresponding record. Keep the [concrete layout](../tests/accept/program_copy.npk) for both calls. In a generic function pass its constructor instead ([N37](../research/findings.md#n37-reusing-a-generic-layout)).

```nitpick
Layout<Stat>:form = raw stat_layout();
Stat:v = relay copy_in_as(from, form);
relay copy_out_as(to, form, v);
```

Check the error even for output. A prefix may already be visible on `EFAULT`. A successful input gives a complete value whose fields still need validation. Another thread can write during the copy.

For [a name](../src/nucleus/program_memory.npk), choose the bound in the caller and include room for the zero. Keep the owner alive until the last use of the slice.

```nitpick
ProgramText:v = relay copy_in_text(at, bound);
fixed uint8[]:name = raw text_bytes(@v);
```

The slice can be empty and requires no UTF-8 conversion. Only check the next page if the copied bytes contain no zero and room remains. A short bound gives `ENAMETOOLONG`. An inaccessible required byte gives `EFAULT`. Reserving the full bound can fail with `NoMemory`.

## An atomic program word

Use the first four bytes of an [Outside](../src/nucleus/program_memory.npk). The address must be a multiple of four. The [compiler test](../tests/accept/program_copy.npk) shows the two accesses. When the caller knows the expected value, a single exchange suffices.

```nitpick
func:replace_word = bool(uint64:at, uint32:expected, uint32:replacement) {
    Outside:o = relay outside(at, 4u64);
    uint32:seen = relay outside_exchange(@o, expected, replacement);
    pass seen == expected;
};
```

Both operations return the observed word. Compare it with the expected word to tell whether the store took place. All 32-bit values are valid. An unaligned address gives `EINVAL`. An interval shorter than four bytes or a fault gives `EFAULT`.

Neither access waits. On a missing page, leave the lock before resolving a read for `outside_peek` or a write for `outside_exchange`. Recheck the key and condition under the lock before retrying. The [probe](../src/nucleus/copy_probe.npk) edits the test mapping between attempts until the pager can do this work.

## The access flag

The [boot table switch](../src/nucleus/tables.npk) selects the [SMAP instructions](../src/floor/x86_64/copy.asm) with IF clear before the final root takes effect. The relocated test image uses the same patch table before the temporary root takes effect. Final activation skips stores to sites that already match. Keep each replacement aligned and exactly eight bytes long. The initial instructions must work on a processor without SMAP. Check both the actual bytes and the control bit in [the test kernel](../tests/kernel/copy_test.asm).

- Keep AC set only for the access. Put both the normal exit and the short-copy return through the same clear.
- Clear live AC on every trap before calling any handler. Leave the interrupted flags on the thread stack for IRET. The [timer test](../tests/kernel/copy_turn.inc) checks the handler, the peer and the first instruction on return. Its buffers are in the kernel because the current scheduler requires the kernel root.
- A test that expects write protection on a user page must permit the instruction to reach that page. See [the live table probe](../tests/kernel/flush.inc). With AC clear, SMAP alone can cause the expected fault even if the translation is still writable.

## An operation of the machine

See `read_msr` in [door.npk](../src/nucleus/door.npk) and [floor.ll](../src/floor/x86_64/floor.ll). The operation number, the switch label and the Nitpick wrapper belong together. `scripts/check-repo.py` compares the numbers and names. The value travels through a pointer because it can be negative ([N11](../research/findings.md#n11-a-machine-operation-cannot-return-a-number-below-zero)).

Keep these operations in the nucleus. [ports.npk](../src/nucleus/ports.npk) checks the device and offset before calling them. [uart.npk](../src/drivers/uart.npk) accepts only a range that the nucleus has granted.

## A kernel for a test

```nitpick
func:main = int32(cstring[]:_~argv) {
    …
    if (a != 64i64) { !!! Wrong; }
    drop uart_write(@console, "patterns fine\n");
    exit 0i32;
};

func:failsafe = int32(Error:e) {
    drop panic(e);
    pick (e) {
        // failsafe.py exit 1
        // until here
        (*) { exit 1i32; }
    }
    exit 1i32;
};
```

Run `scripts/failsafe.py FILE` to fill the gap and `scripts/failsafe.py --check FILE` to check it. Each mark is indented eight spaces. The number on the first line gives the generated arm's exit status. The wildcard follows the second mark immediately.

Every kernel and host program needs both marks. The ordinary build calls `scripts/failsafe.py --build OUTPUT.ll FILE`. One compiler invocation writes the reachability report and IR into a private directory. Only a matching arm lets the IR reach `OUTPUT.ll`. If the compiler stops at an obsolete error name, regenerate the arm. The generator can repair it using a copy of the program without the old arm.

The pinned compiler lists the required names in `npkc FILE --reach OUT`. The [generator](../scripts/failsafe.py) uses qualified names even for indirectly imported errors. Keep imports with other duties, including the [runtime](../src/nucleus/runtime.npk) for compiler heap calls.

Put any special arm before the first mark. Write its labels on one line with eight spaces of indentation. Separate names with a comma and space. Use bare names for builtins such as [StackExhausted](../tests/kernel/interrupt_stack.npk) and the declaring module for the others. The [errno test](../tests/kernel/errno_test.npk) handles two [dynamic raises](../research/findings.md#n35-raising-an-error-through-a-parameter) this way. The generator subtracts these labels from the report.

## What is refused, and what to write

| Refused | Write |
| :--- | :--- |
| `t.files[n]` as a value | `ref_from(t.files[n])` for a `Kept`; `move`, or a copy, for others |
| A pointer to a `List` element, kept while the list may grow | the index, or a `Kept` |
| `at<T>(…)` in generic code for a `T` with a `List` in it (`TYPE-107`) | the type's own accessor line |
| Holding `data(@h)` in a variable outside of the guard's block (`BORROW-002`) | do the work inside, and return a value |
| `Mutex`, `Channel`, `spawn` | the nucleus's locks and threads: the language's need `async` |
| A function named `read`, `write`, `open`, `close`, `barrier` or like another builtin | another name; methods in a trait may have them |
| `pick` on an enum with a payload, through a pointer to a local (`BORROW-009`) | a function that takes the enum as its parameter |
