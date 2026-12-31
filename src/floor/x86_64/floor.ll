; The floor of npkos: what the Nitpick compiler expects under a program, for a program
; that has no system under it. Together with the assembly it takes the place of the
; compiler's own runtime/npkrt.ll. Everything here is trusted by all code above it.
;
; layout.ll supplies the %gs addresses (address space 256) from layout.toml.
; scripts/build.sh switches LLVM's stack checks to %gs so %fs stays the user's.

target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

declare i32 @main({ ptr, i64 })
declare i32 @npk_failsafe(i32)
declare void @floor_panic_stack(i32) noreturn

declare ptr addrspace(256) @cpu_panic_flag()
declare ptr addrspace(256) @cpu_trail_count()
declare ptr addrspace(256) @cpu_trail_sites()
declare i32 @cpu_trail_sites_count()

; Only a test kernel may supply this. Bind locally to avoid an orphan .got in the image.
declare extern_weak dso_local i64 @test_sys6(i64, i64, i64, i64, i64, i64, i64)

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
  %flag = call ptr addrspace(256) @cpu_panic_flag()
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

; ---- strings and the heap ---------------------------------------------------------

; A string that only looks at bytes which belong to someone else: its capacity is 0.
define { ptr, i64, i64 } @npk_string_from_bytes(ptr %bytes, i64 %n) alwaysinline {
  %with_bytes = insertvalue { ptr, i64, i64 } zeroinitializer, ptr %bytes, 0
  %with_length = insertvalue { ptr, i64, i64 } %with_bytes, i64 %n, 1
  ret { ptr, i64, i64 } %with_length
}

define i8 @npk_string_equals({ ptr, i64, i64 } %a, { ptr, i64, i64 } %b) {
  %length_a = extractvalue { ptr, i64, i64 } %a, 1
  %length_b = extractvalue { ptr, i64, i64 } %b, 1
  %fits = icmp eq i64 %length_a, %length_b
  br i1 %fits, label %compare, label %no
compare:
  %bytes_a = extractvalue { ptr, i64, i64 } %a, 0
  %bytes_b = extractvalue { ptr, i64, i64 } %b, 0
  %order = call i32 @memcmp(ptr %bytes_a, ptr %bytes_b, i64 %length_a)
  %same = icmp eq i32 %order, 0
  %yes = zext i1 %same to i8
  ret i8 %yes
no:
  ret i8 0
}

; There is no heap yet, so no block can be given back.
define void @npk_dalloc(ptr %block) {
  call void @npk_chain_reset(i32 0)
  call void @npk_trap(i32 -4102)
  unreachable
}

; ---- where an error came from -----------------------------------------------------

define void @npk_chain_reset(i32 %site) {
  %count = call ptr addrspace(256) @cpu_trail_count()
  %sites = call ptr addrspace(256) @cpu_trail_sites()
  store i32 1, ptr addrspace(256) %count
  store i32 %site, ptr addrspace(256) %sites
  ret void
}

define void @npk_chain_push(i32 %site) {
  %count = call ptr addrspace(256) @cpu_trail_count()
  %sites = call ptr addrspace(256) @cpu_trail_sites()
  %capacity = call i32 @cpu_trail_sites_count()
  %depth = load i32, ptr addrspace(256) %count
  %room = icmp ult i32 %depth, %capacity
  br i1 %room, label %keep, label %advance
keep:
  %slot = getelementptr i32, ptr addrspace(256) %sites, i32 %depth
  store i32 %site, ptr addrspace(256) %slot
  br label %advance
advance:
  %deeper = add i32 %depth, 1
  store i32 %deeper, ptr addrspace(256) %count
  ret void
}

define i32 @npk_chain_depth() {
  %count = call ptr addrspace(256) @cpu_trail_count()
  %depth = load i32, ptr addrspace(256) %count
  ret i32 %depth
}

; Site number i, oldest first, or 0 when it was not kept.
define i32 @npk_chain_site(i32 %i) {
  %count = call ptr addrspace(256) @cpu_trail_count()
  %sites = call ptr addrspace(256) @cpu_trail_sites()
  %capacity = call i32 @cpu_trail_sites_count()
  %depth = load i32, ptr addrspace(256) %count
  %few = icmp ult i32 %depth, %capacity
  %kept = select i1 %few, i32 %depth, i32 %capacity
  %known = icmp ult i32 %i, %kept
  br i1 %known, label %read, label %none
read:
  %slot = getelementptr i32, ptr addrspace(256) %sites, i32 %i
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
    i64 1000, label %test
  ]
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
test:
  %present = icmp ne ptr @test_sys6, null
  br i1 %present, label %run_test, label %unknown
run_test:
  %answer = call i64 @test_sys6(i64 %op, i64 %a, i64 %b, i64 %c, i64 %d, i64 %e, i64 %f)
  ret i64 %answer
unknown:
  ret i64 -38
}

; ---- memory -----------------------------------------------------------------------

; LLVM may call these by name, also where the source has only a loop.
; For a comparison that tests only equality it can turn memcmp into bcmp.
@bcmp = alias i32 (ptr, ptr, i64), ptr @memcmp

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
