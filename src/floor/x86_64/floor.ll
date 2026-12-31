; The floor of npkos: what the Nitpick compiler expects under a program, for a program
; that has no system under it. Together with boot.asm it takes the place of the
; compiler's own runtime/npkrt.ll. Everything here is trusted by all code above it.
;
; The per-CPU block of the processor at work is at %gs:0 (address space 256):
;
;   0x40  i32       1 once this processor has begun to panic
;   0x44  i32       how many sites the error on its way has passed
;   0x48  8 x i32   the first eight of them, oldest first
;   0x70  i64       the stack limit; the offset is LLVM's, for split stacks
;
; The compiler's output addresses the limit as %fs:0x70, where a Linux program keeps
; it. scripts/build.sh turns that into %gs:0x70, so that %fs stays the user's.

target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

declare i32 @main({ ptr, i64 })
declare i32 @npk_failsafe(i32)
declare void @floor_panic_stack(i32) noreturn
declare void @floor_enter_user(ptr) noreturn
declare { i32 } @"npk.trap.trap_handle"(ptr, i64)
declare { i32 } @"npk.trap.syscall_handle"(ptr)
@kernel_state = external global [65536 x i8]
@pml4 = external global [512 x i64]

@start_info = internal global i64 0

; ---- start and stop ---------------------------------------------------------------

; boot.asm calls this once, on the boot stack, with the loader's start info address.
define void @floor_start(i32 %info) noreturn {
  %address = zext i32 %info to i64
  store i64 %address, ptr @start_info
  %status = call i32 @main({ ptr, i64 } zeroinitializer)
  call void @floor_stop(i32 %status)
  unreachable
}

; QEMU's isa-debug-exit device at port 0x501 ends the emulator with (status << 1) | 1.
; A machine without the device stops here for good.
define internal void @floor_stop(i32 %status) noreturn {
  call void asm sideeffect "outl $0, $1", "{ax},{dx}"(i32 %status, i16 1281)
  br label %halt
halt:
  call void asm sideeffect "cli; hlt", ""()
  br label %halt
}

; ---- traps ------------------------------------------------------------------------

; Every check the compiler emits ends here with its error's negative code. The
; program's failsafe then runs on the panic stack and never returns to the fault.
define void @npk_trap(i32 %code) noreturn {
  call void @floor_panic_stack(i32 %code)
  unreachable
}

; `!!!` and `?!` come here.
define void @npk_raise(i32 %code) noreturn {
  call void @npk_trap(i32 %code)
  unreachable
}

; Called by floor_panic_stack. A trap inside failsafe has no one left to report to:
; status 70, as in the compiler's floor, which also stands for a failsafe that returns
; a status that would mean success.
define void @floor_panic(i32 %code) noreturn {
  %flag = inttoptr i64 64 to ptr addrspace(256)
  %before = load i32, ptr addrspace(256) %flag
  %again = icmp ne i32 %before, 0
  br i1 %again, label %failed, label %first
first:
  store i32 1, ptr addrspace(256) %flag
  %status = call i32 @npk_failsafe(i32 %code)
  %bad = icmp sle i32 %status, 0
  br i1 %bad, label %failed, label %stop
stop:
  call void @floor_stop(i32 %status)
  unreachable
failed:
  call void @floor_stop(i32 70)
  unreachable
}

; Called by __morestack: error StackExhausted, at a site the compiler does not know.
define void @floor_stack_exhausted() noreturn {
  call void @npk_chain_reset(i32 0)
  call void @npk_trap(i32 -4118)
  unreachable
}

; ---- traps and system calls -------------------------------------------------------

; The interrupted code may be in the middle of reporting an error, so its trail is kept.
define void @floor_trap(ptr %frame, i64 %vector) {
  %keep = alloca [36 x i8]
  call void @llvm.memcpy.p0.p256.i64(ptr %keep, ptr addrspace(256) inttoptr (i64 68 to ptr addrspace(256)), i64 36, i1 false)
  %r = call { i32 } @"npk.trap.trap_handle"(ptr %frame, i64 %vector)
  call void @llvm.memcpy.p256.p0.i64(ptr addrspace(256) inttoptr (i64 68 to ptr addrspace(256)), ptr %keep, i64 36, i1 false)
  ret void
}
declare void @llvm.memcpy.p0.p256.i64(ptr, ptr addrspace(256), i64, i1)
declare void @llvm.memcpy.p256.p0.i64(ptr addrspace(256), ptr, i64, i1)

declare { i32 } @"npk.threads.preempt"()
define void @floor_preempt() {
  %keep = alloca [36 x i8]
  call void @llvm.memcpy.p0.p256.i64(ptr %keep, ptr addrspace(256) inttoptr (i64 68 to ptr addrspace(256)), i64 36, i1 false)
  %r = call { i32 } @"npk.threads.preempt"()
  call void @llvm.memcpy.p256.p0.i64(ptr addrspace(256) inttoptr (i64 68 to ptr addrspace(256)), ptr %keep, i64 36, i1 false)
  ret void
}
declare void @floor_switch(ptr, i64, i64)
declare void @floor_thread_start()
; A start block is { function, argument }.
define void @floor_thread(ptr %block) noreturn {
  %entry = load ptr, ptr %block
  %place = getelementptr i64, ptr %block, i64 1
  %argument = load i64, ptr %place
  %r = call { i32 } %entry(i64 %argument)
  call void @npk_trap(i32 -4102)
  unreachable
}

define void @floor_syscall(ptr %frame) {
  %r = call { i32 } @"npk.trap.syscall_handle"(ptr %frame)
  ret void
}

; ---- strings and the heap ---------------------------------------------------------

; A string that only looks at bytes which belong to someone else: its capacity is 0.


; There is no heap yet, so no block can be given back.

; ---- where an error came from -----------------------------------------------------

define void @npk_chain_reset(i32 %site) {
  store i32 1, ptr addrspace(256) inttoptr (i64 68 to ptr addrspace(256))
  store i32 %site, ptr addrspace(256) inttoptr (i64 72 to ptr addrspace(256))
  ret void
}

define void @npk_chain_push(i32 %site) {
  %depth = load i32, ptr addrspace(256) inttoptr (i64 68 to ptr addrspace(256))
  %room = icmp ult i32 %depth, 8
  br i1 %room, label %keep, label %count
keep:
  %slot = getelementptr i32, ptr addrspace(256) inttoptr (i64 72 to ptr addrspace(256)), i32 %depth
  store i32 %site, ptr addrspace(256) %slot
  br label %count
count:
  %deeper = add i32 %depth, 1
  store i32 %deeper, ptr addrspace(256) inttoptr (i64 68 to ptr addrspace(256))
  ret void
}

define i32 @npk_chain_depth() {
  %depth = load i32, ptr addrspace(256) inttoptr (i64 68 to ptr addrspace(256))
  ret i32 %depth
}

; Site number i, oldest first, or 0 when it was not kept.
define i32 @npk_chain_site(i32 %i) {
  %depth = load i32, ptr addrspace(256) inttoptr (i64 68 to ptr addrspace(256))
  %few = icmp ult i32 %depth, 8
  %kept = select i1 %few, i32 %depth, i32 8
  %known = icmp ult i32 %i, %kept
  br i1 %known, label %read, label %none
read:
  %slot = getelementptr i32, ptr addrspace(256) inttoptr (i64 72 to ptr addrspace(256)), i32 %i
  %site = load i32, ptr addrspace(256) %slot
  ret i32 %site
none:
  ret i32 0
}

; ---- the door ---------------------------------------------------------------------

; `sys(OP, ...)` in Nitpick calls this. In a Linux program the numbers are system
; calls; here they are operations of the machine, named in src/nucleus/door.npk. It is
; always inlined, and a constant OP leaves just the instruction. A negative result is
; an error; -38 (ENOSYS) says that there is no such operation.
define i64 @npk_sys6(i64 %op, i64 %a, i64 %b, i64 %c, i64 %d, i64 %e, i64 %f) alwaysinline {
  switch i64 %op, label %unknown [
    i64 1, label %port_in8
    i64 2, label %port_out8
    i64 3, label %start_info
    i64 4, label %read_msr
    i64 5, label %write_msr
    i64 6, label %interrupts_on
    i64 7, label %interrupts_off
    i64 8, label %wait_for_interrupt
    i64 9, label %read_cr2
    i64 10, label %flush_page
    i64 11, label %cycles
    i64 12, label %state
    i64 13, label %root_table
    i64 14, label %enter_user
    i64 15, label %stop
    i64 16, label %address_of
    i64 17, label %switch_to
    i64 18, label %thread_entry
  ]
switch_to:
  %sw = inttoptr i64 %a to ptr
  call void @floor_switch(ptr %sw, i64 %b, i64 %c)
  ret i64 0
thread_entry:
  %te = ptrtoint ptr @floor_thread_start to i64
  %tel = and i64 %te, 9223372036854775807
  ret i64 %tel
address_of:
  %ao = and i64 %a, 9223372036854775807
  ret i64 %ao
read_msr:
  %rm = trunc i64 %a to i32
  %rmr = call { i32, i32 } asm sideeffect "rdmsr", "={ax},={dx},{cx}"(i32 %rm)
  %rml = extractvalue { i32, i32 } %rmr, 0
  %rmh = extractvalue { i32, i32 } %rmr, 1
  %rmlw = zext i32 %rml to i64
  %rmhw = zext i32 %rmh to i64
  %rmhs = shl i64 %rmhw, 32
  %rmv = or i64 %rmlw, %rmhs
  %rmo = inttoptr i64 %b to ptr
  store i64 %rmv, ptr %rmo
  ret i64 0
write_msr:
  %wm = trunc i64 %a to i32
  %wml = trunc i64 %b to i32
  %wmhs = lshr i64 %b, 32
  %wmh = trunc i64 %wmhs to i32
  call void asm sideeffect "wrmsr", "{cx},{ax},{dx}"(i32 %wm, i32 %wml, i32 %wmh)
  ret i64 0
interrupts_on:
  call void asm sideeffect "sti", "~{memory}"()
  ret i64 0
interrupts_off:
  call void asm sideeffect "cli", "~{memory}"()
  ret i64 0
wait_for_interrupt:
  call void asm sideeffect "sti; hlt", "~{memory}"()
  ret i64 0
read_cr2:
  %cr2 = call i64 asm sideeffect "mov %cr2, $0", "=r"()
  %cr2o = inttoptr i64 %a to ptr
  store i64 %cr2, ptr %cr2o
  ret i64 0
flush_page:
  %fp = inttoptr i64 %a to ptr
  call void asm sideeffect "invlpg ($0)", "r,~{memory}"(ptr %fp)
  ret i64 0
cycles:
  %tsc = call { i32, i32 } asm sideeffect "rdtsc", "={ax},={dx}"()
  %tl = extractvalue { i32, i32 } %tsc, 0
  %th = extractvalue { i32, i32 } %tsc, 1
  %tlw = zext i32 %tl to i64
  %thw = zext i32 %th to i64
  %ths = shl i64 %thw, 32
  %tv = or i64 %tlw, %ths
  ret i64 %tv
state:
  %st = ptrtoint ptr @kernel_state to i64
  %sto = inttoptr i64 %a to ptr
  store i64 %st, ptr %sto
  ret i64 0
root_table:
  %rt = ptrtoint ptr @pml4 to i64
  %rto = inttoptr i64 %a to ptr
  store i64 %rt, ptr %rto
  ret i64 0
enter_user:
  %uf = inttoptr i64 %a to ptr
  call void @floor_enter_user(ptr %uf)
  unreachable
stop:
  %code = trunc i64 %a to i32
  call void @floor_stop(i32 %code)
  unreachable
port_in8:
  %in_port = trunc i64 %a to i16
  %in = call i8 asm sideeffect "inb $1, $0", "={al},{dx}"(i16 %in_port)
  %in_wide = zext i8 %in to i64
  ret i64 %in_wide
port_out8:
  %out_port = trunc i64 %a to i16
  %out = trunc i64 %b to i8
  call void asm sideeffect "outb $0, $1", "{al},{dx}"(i8 %out, i16 %out_port)
  ret i64 0
start_info:
  %address = load i64, ptr @start_info
  ret i64 %address
unknown:
  ret i64 -38
}

; ---- memory -----------------------------------------------------------------------

; LLVM may call these four by name, also where the source has only a loop.

define ptr @memcpy(ptr %to, ptr %from, i64 %n) {
  %r = call { ptr, ptr, i64 } asm sideeffect "rep movsb", "={di},={si},={cx},0,1,2,~{memory},~{dirflag},~{fpsr},~{flags}"(ptr %to, ptr %from, i64 %n)
  ret ptr %to
}

define ptr @memmove(ptr %to, ptr %from, i64 %n) {
  %t = ptrtoint ptr %to to i64
  %f = ptrtoint ptr %from to i64
  %distance = sub i64 %t, %f
  %forward = icmp uge i64 %distance, %n
  br i1 %forward, label %up, label %down
up:
  %u = call ptr @memcpy(ptr %to, ptr %from, i64 %n)
  ret ptr %to
down:
  %last = sub i64 %n, 1
  %to_last = getelementptr i8, ptr %to, i64 %last
  %from_last = getelementptr i8, ptr %from, i64 %last
  %r = call { ptr, ptr, i64 } asm sideeffect "std; rep movsb; cld", "={di},={si},={cx},0,1,2,~{memory},~{dirflag},~{fpsr},~{flags}"(ptr %to_last, ptr %from_last, i64 %n)
  ret ptr %to
}

define ptr @memset(ptr %to, i32 %value, i64 %n) {
  %byte = trunc i32 %value to i8
  %r = call { ptr, i64 } asm sideeffect "rep stosb", "={di},={cx},0,1,{al},~{memory},~{dirflag},~{fpsr},~{flags}"(ptr %to, i64 %n, i8 %byte)
  ret ptr %to
}

define i32 @memcmp(ptr %a, ptr %b, i64 %n) {
entry:
  br label %next
next:
  %i = phi i64 [ 0, %entry ], [ %after, %same ]
  %done = icmp eq i64 %i, %n
  br i1 %done, label %equal, label %look
look:
  %pa = getelementptr i8, ptr %a, i64 %i
  %pb = getelementptr i8, ptr %b, i64 %i
  %va = load i8, ptr %pa
  %vb = load i8, ptr %pb
  %after = add i64 %i, 1
  %match = icmp eq i8 %va, %vb
  br i1 %match, label %same, label %differ
same:
  br label %next
differ:
  %wa = zext i8 %va to i32
  %wb = zext i8 %vb to i32
  %order = sub i32 %wa, %wb
  ret i32 %order
equal:
  ret i32 0
}

; ---- the heap ---------------------------------------------------------------------
declare { ptr, i32 } @"npk.heap.heap_alloc"(i64)
declare { i32 } @"npk.heap.heap_free"(i64)
declare { i64, i32 } @"npk.heap.heap_size"(i64)
declare { i32 } @"npk.lock.let_go"(i64)

define ptr @npk_alloc_internal(i64 %n) {
  %r = call { ptr, i32 } @"npk.heap.heap_alloc"(i64 %n)
  %p = extractvalue { ptr, i32 } %r, 0
  ret ptr %p
}
define ptr @npk_alloc(i64 %n) { 
  %p = call ptr @npk_alloc_internal(i64 %n)
  ret ptr %p
}
define ptr @npk_alloc_managed(i64 %n) { 
  %p = call ptr @npk_alloc_internal(i64 %n)
  ret ptr %p
}
define ptr @npk_calloc(i64 %count, i64 %size) {
  %n = mul i64 %count, %size
  %p = call ptr @npk_alloc_internal(i64 %n)
  %q = call ptr @memset(ptr %p, i32 0, i64 %n)
  ret ptr %p
}
define ptr @npk_ralloc(ptr %old, i64 %n) {
  %p = call ptr @npk_alloc_internal(i64 %n)
  %none = icmp eq ptr %old, null
  br i1 %none, label %done, label %move
move:
  %a = ptrtoint ptr %old to i64
  %r = call { i64, i32 } @"npk.heap.heap_size"(i64 %a)
  %had = extractvalue { i64, i32 } %r, 0
  %small = icmp ult i64 %had, %n
  %copy = select i1 %small, i64 %had, i64 %n
  %q = call ptr @memcpy(ptr %p, ptr %old, i64 %copy)
  call void @npk_dalloc(ptr %old)
  br label %done
done:
  ret ptr %p
}
define void @npk_dalloc(ptr %block) {
  %none = icmp eq ptr %block, null
  br i1 %none, label %done, label %free
free:
  %a = ptrtoint ptr %block to i64
  %r = call { i32 } @"npk.heap.heap_free"(i64 %a)
  br label %done
done:
  ret void
}
define void @npk_heap_bad() { 
  call void @npk_trap(i32 -4102)
  unreachable
}
define void @npk_heap_badreq() { 
  call void @npk_trap(i32 -4104)
  unreachable
}
; The destructor hook: the drop of every OwnedFd ends here.
define void @npk_ofd_close(i32 %token) {
  %wide = zext i32 %token to i64
  %r = call { i32 } @"npk.lock.let_go"(i64 %wide)
  ret void
}
