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
declare { i32 } @"npk.pic.initialize"()
declare { i8, i32 } @"npk.startup.boot_ready"()
declare extern_weak dso_local { i8, i32 } @npk.efi_start.boot_efi()
declare extern_weak dso_local { i8, i32 } @npk.setup_start.boot_setup_page(i64)
declare { i64, i32 } @npk.trap.interrupt_return(i64, i64, i64)
declare { i8, i32 } @"npk.trap.trap_handle"(ptr, i64)
declare { i32 } @"npk.exceptions.report"(ptr, i64, i64)
declare void @floor_panic_stack(i32, ptr, i64, i64) noreturn

declare ptr addrspace(256) @cpu_number()
declare ptr addrspace(256) @cpu_interrupt_depth()
declare ptr addrspace(256) @cpu_preempt_count()
declare ptr addrspace(256) @cpu_reschedule()
declare ptr addrspace(256) @cpu_cleanup()
declare ptr addrspace(256) @cpu_program_root()
declare void @floor_poll()
declare ptr addrspace(256) @cpu_current_thread()
declare ptr addrspace(256) @cpu_held_locks()
declare ptr addrspace(256) @cpu_interrupt_locks()
declare ptr addrspace(256) @cpu_heap_slot()
declare ptr addrspace(256) @cpu_panic_flag()
declare ptr addrspace(256) @cpu_panic_rsp()
declare ptr addrspace(256) @cpu_trail_count()
declare ptr addrspace(256) @cpu_trail_sites()
declare i32 @cpu_trail_sites_count()

; Only test kernels supply these. Bind locally to avoid an orphan .got in the image.
declare extern_weak dso_local i64 @test_trap(ptr, i64)
declare extern_weak dso_local void @test_return()
declare extern_weak dso_local void @test_handoff(i32)
declare extern_weak dso_local void @test_flush(i64)
declare extern_weak dso_local void @test_msr(i64, i64)
declare void @floor_seed(ptr, ptr)
declare void @floor_switch(ptr, ptr)
declare extern_weak dso_local void @test_switch(ptr, ptr)
declare void @floor_install_pat(i64)
declare void @floor_prepare_smap()
declare i64 @floor_copy_in(i64, i64, i64)
declare i64 @floor_copy_out(i64, i64, i64)
declare i64 @floor_outside_peek(i64)
declare i64 @floor_outside_exchange(i64, i64, i64)
declare i64 @floor_copy_fault(ptr, i64)
declare void @floor_install_stacks(ptr, ptr, ptr) noreturn
declare extern_weak dso_local i64 @test_sys6(i64, i64, i64, i64, i64, i64, i64)

@start_info = internal global i64 0
declare i64 @boot_root(i64)
@boot_cpuid = external dso_local global [8 x i32]
@stack_ranges = external dso_local constant i8
@stack_ranges_end = external dso_local constant i8
@kernel_symbols = external dso_local constant i8
@kernel_symbols_end = external dso_local constant i8
@image_start = external dso_local constant i8
; Only images with a 64-bit handoff export these words to assembly.
; PVH-only kernels can fold these zeros into the fixed boot path.
@image_delta = dso_local global i64 0
@moved_root = dso_local global i64 0
@setup_source = dso_local global i64 0
@image_end = external dso_local constant i8
@text_start = external dso_local constant i8
@constants_start = external dso_local constant i8
@data_start = external dso_local constant i8
; Keep the log first for log_test's watchpoint. The boot stage, snapshot,
; map entries, module descriptors and command lines follow in zeroed storage.
%KernelState = type { [5 x i64], [1024 x [256 x i8]], i64, [248 x i8],
                      [1024 x [24 x i8]], [32 x [40 x i8]], [33 x [2048 x i8]],
                      i64, [80 x i8], [73 x [16 x i8]], [2194 x [16 x i8]],
                      [2194 x [24 x i8]], [512 x [16 x i8]],
                      i64, i64, [2048 x [24 x i8]], i64, i64, i64, i64,
                      i64, [1024 x i64], i64, i64, [22 x i32],
                      i64, [16 x { [7 x i64], [256 x i32], [64 x i64] }], i64,
                      i64, [6 x [48 x i8]], i64, [56 x { i32, i32, i64 }], i64, { i64, i64, ptr, i64, i8, i8, i8, ptr },
                      i64, i64, i64, { i64, i64, i8 }, { i64, i64, i64, i8 },
                      i64, [2 x { i64, i64, i64, [32 x i8] }],
                      { i64, i64, ptr, ptr, ptr, ptr, i64, i64, i64, ptr, ptr, i64,
                        i64, i64, i64, ptr }, ; scheduler and live turn clock
                      i64, [7 x i64], i64, ; clock stage, basis and atomic maximum
                      [48 x i8], [5 x i64], ; local APIC page owner, state and counters
                      [8 x i64], ptr, ; one-shot timer and expiry callback
                      i64, [3 x i64] } ; civil clock claim and optional UTC offset
@kernel_state = dso_local global %KernelState zeroinitializer, align 8

; ---- start and stop ---------------------------------------------------------------

; boot.asm calls this once, on the boot stack, with the loader's start info address.
define void @floor_start(i32 %info) noreturn {
  %address = zext i32 %info to i64
  store i64 %address, ptr @start_info
  ; All kernels enter main with the PICs remapped and masked, before any STI.
  call { i32 } @"npk.pic.initialize"()
  %fixture = icmp ne ptr @test_handoff, null
  br i1 %fixture, label %prepare, label %capture
prepare:
  call void @test_handoff(i32 %info)
  br label %capture
capture:
  ; Only EFI starts with a relocated root. The PVH loader test can
  ; install its own temporary root only later, after capture and main.
  %root = load i64, ptr @moved_root
  %moved = icmp ne i64 %root, 0
  br i1 %moved, label %relocated, label %fixed
fixed:
  %source = load i64, ptr @setup_source
  %setup = icmp ne i64 %source, 0
  br i1 %setup, label %page, label %pvh
page:
  %decoder = icmp ne ptr @npk.setup_start.boot_setup_page, null
  br i1 %decoder, label %decode, label %reject
decode:
  %params = call { i8, i32 } @npk.setup_start.boot_setup_page(i64 %source)
  br label %checked
relocated:
  %reader = icmp ne ptr @npk.efi_start.boot_efi, null
  br i1 %reader, label %efi, label %reject
efi:
  %record = call { i8, i32 } @npk.efi_start.boot_efi()
  br label %checked
pvh:
  %original = call { i8, i32 } @"npk.startup.boot_ready"()
  br label %checked
checked:
  %handoff = phi { i8, i32 } [ %record, %efi ], [ %original, %pvh ], [ %params, %decode ]
  store i64 0, ptr @start_info
  %ready = extractvalue { i8, i32 } %handoff, 0
  %valid = icmp ne i8 %ready, 0
  br i1 %valid, label %run, label %reject
reject:
  call void @floor_stop(i32 2)
  unreachable
run:
  %status = call i32 @main({ ptr, i64 } zeroinitializer)
  call void @floor_stop(i32 %status)
  unreachable
}

; No old frame remains in the call chain. The six new ranges alone
; now suffice for an interrupted unwinder. resume is int32() never fails.
define void @floor_resume(ptr %resume, ptr %stage) noreturn {
  store atomic i64 3, ptr %stage seq_cst, align 8
  %answer = call { i32, i32 } %resume()
  %status = extractvalue { i32, i32 } %answer, 0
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

; floor_trap has already restored the interrupted trail. Both cleanup and
; acknowledgement can run destructors, including ones that handle errors.
define i64 @floor_after_interrupt(i64 %departing, i64 %minimum, i64 %frame) {
  %count = call ptr addrspace(256) @cpu_trail_count()
  %sites = call ptr addrspace(256) @cpu_trail_sites()
  %depth = load i32, ptr addrspace(256) %count
  %saved = load [8 x i32], ptr addrspace(256) %sites
  store i32 0, ptr addrspace(256) %count
  store [8 x i32] zeroinitializer, ptr addrspace(256) %sites
  %outer = icmp ne i64 %minimum, 0
  %probe = icmp ne ptr @test_return, null
  %test = and i1 %outer, %probe
  br i1 %test, label %inspect, label %finish
inspect:
  call void @test_return()
  br label %finish
finish:
  %result = call { i64, i32 } @npk.trap.interrupt_return(
      i64 %departing, i64 %minimum, i64 %frame)
  store [8 x i32] %saved, ptr addrspace(256) %sites
  store i32 %depth, ptr addrspace(256) %count
  %next = extractvalue { i64, i32 } %result, 0
  ret i64 %next
}

; An interrupt can arrive between any two updates of the error trail, including
; another handler's. Save all of it locally, even the slots past the count.
define void @floor_trap(ptr %frame, i64 %vector) {
  ; Capture CR2 before calling anything that could take another page fault.
  %cr2 = call i64 asm sideeffect "mov %cr2, $0", "=r,~{memory}"()
  %flag = call ptr addrspace(256) @cpu_panic_flag()
  %stage = load volatile i32, ptr addrspace(256) %flag
  %active = icmp ne i32 %stage, 0
  br i1 %active, label %failed, label %check_page
check_page:
  %page = icmp eq i64 %vector, 14
  br i1 %page, label %copy_fault, label %dispatch
copy_fault:
  ; Only the immediate copy and word sites can return here. No Nitpick
  ; code ran, so the interrupted error trail is still in place.
  %fixed = call i64 @floor_copy_fault(ptr %frame, i64 %cr2)
  %recovered = icmp eq i64 %fixed, 1
  br i1 %recovered, label %done, label %dispatch
failed:
  call void @floor_stop(i32 70)
  unreachable
dispatch:
  %count = call ptr addrspace(256) @cpu_trail_count()
  %sites = call ptr addrspace(256) @cpu_trail_sites()
  %depth = load i32, ptr addrspace(256) %count
  %saved = load [8 x i32], ptr addrspace(256) %sites
  store i32 0, ptr addrspace(256) %count
  store [8 x i32] zeroinitializer, ptr addrspace(256) %sites
  %answer = call { i8, i32 } @"npk.trap.trap_handle"(ptr %frame, i64 %vector)
  store [8 x i32] %saved, ptr addrspace(256) %sites
  store i32 %depth, ptr addrspace(256) %count
  %handled = extractvalue { i8, i32 } %answer, 0
  %resume = icmp ne i8 %handled, 0
  br i1 %resume, label %done, label %fault
fault:
  ; MachineFault in the pinned prelude. Avoid raising at a synthetic source site.
  call void @floor_panic_stack(i32 -4120, ptr %frame, i64 %vector, i64 %cr2)
  unreachable
done:
  ret void
}

; Every check the compiler emits ends here with its error's negative code. The
; program's failsafe then runs on the panic stack and never returns to the fault.
define void @npk_trap(i32 %code) noreturn {
  call void @floor_panic_stack(i32 %code, ptr null, i64 0, i64 0)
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
define void @floor_panic(i32 %code, ptr %frame, i64 %vector, i64 %cr2) noreturn {
  %flag = call ptr addrspace(256) @cpu_panic_flag()
  %before = load volatile i32, ptr addrspace(256) %flag
  %again = icmp ne i32 %before, 0
  br i1 %again, label %failed, label %first
first:
  store volatile i32 1, ptr addrspace(256) %flag
  %hardware = icmp ne ptr %frame, null
  br i1 %hardware, label %report, label %failsafe
report:
  %written = call { i32 } @"npk.exceptions.report"(ptr %frame, i64 %vector, i64 %cr2)
  ; failsafe still sees MachineFault. Do not reopen COM1 and print a second panic.
  store volatile i32 2, ptr addrspace(256) %flag
  br label %failsafe
failsafe:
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

; The extracted concatenation checks for the host runtime's quarantine
; pattern only when enabled. The kernel has its own poisoning policy.
@npk_quarantine = hidden constant i64 0

define hidden void @npk_heap_bad() noreturn {
  call void @npk_chain_reset(i32 0)
  call void @npk_trap(i32 -4102) ; Unreachable, as in the pinned runtime
  unreachable
}

define hidden ptr @npk_alloc_internal(i64 %bytes) {
  %p = call ptr @npk_alloc(i64 %bytes)
  ret ptr %p
}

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

; The nucleus validates requests and owners. These never-failing Nitpick
; functions either return a value in field zero or enter the panic path.
declare { i64, i32 } @npk.runtime.allocate(i64)
declare { i64, i32 } @npk.runtime.zeroed(i64, i64)
declare { i64, i32 } @npk.runtime.resize(i64, i64)
declare extern_weak dso_local { i32 } @npk.runtime.give_back(i64)

; The panic stack cannot wait for a lock held by the interrupted code.
define internal void @require_normal_stack() {
  %flag = call ptr addrspace(256) @cpu_panic_flag()
  %stage = load volatile i32, ptr addrspace(256) %flag
  %normal = icmp eq i32 %stage, 0
  br i1 %normal, label %ok, label %failed
failed:
  call void @floor_stop(i32 70)
  unreachable
ok:
  ret void
}

define ptr @npk_alloc(i64 %bytes) {
  call void @require_normal_stack()
  %r = call { i64, i32 } @npk.runtime.allocate(i64 %bytes)
  %v = extractvalue { i64, i32 } %r, 0
  %p = inttoptr i64 %v to ptr
  ret ptr %p
}

define ptr @npk_alloc_managed(i64 %bytes) {
  %p = call ptr @npk_alloc(i64 %bytes)
  ret ptr %p
}

define ptr @npk_calloc(i64 %count, i64 %size) {
  call void @require_normal_stack()
  %r = call { i64, i32 } @npk.runtime.zeroed(i64 %count, i64 %size)
  %v = extractvalue { i64, i32 } %r, 0
  %p = inttoptr i64 %v to ptr
  ret ptr %p
}

define ptr @npk_ralloc(ptr %old, i64 %bytes) {
  call void @require_normal_stack()
  %prior = ptrtoint ptr %old to i64
  %r = call { i64, i32 } @npk.runtime.resize(i64 %prior, i64 %bytes)
  %v = extractvalue { i64, i32 } %r, 0
  %p = inttoptr i64 %v to ptr
  ret ptr %p
}

define void @npk_dalloc(ptr %block) {
  %flag = call ptr addrspace(256) @cpu_panic_flag()
  %stage = load volatile i32, ptr addrspace(256) %flag
  %normal = icmp eq i32 %stage, 0
  br i1 %normal, label %check, label %done
check:
  ; Even a test image without a heap emits string cleanup at -O0.
  ; An actual release there is an error. Allocating calls always need
  ; the strong definitions above to link.
  %present = icmp ne ptr @npk.runtime.give_back, null
  br i1 %present, label %release, label %missing
missing:
  call void @npk_chain_reset(i32 0)
  call void @npk_trap(i32 -4102)
  unreachable
release:
  %v = ptrtoint ptr %block to i64
  ; A drop can release the last guard or recursively destroy more
  ; owners. Keep every interrupted return pinned through the outer call.
  %cleanup = call ptr addrspace(256) @cpu_cleanup()
  %prior = load volatile i64, ptr addrspace(256) %cleanup
  store volatile i64 1, ptr addrspace(256) %cleanup
  call { i32 } @npk.runtime.give_back(i64 %v)
  store volatile i64 %prior, ptr addrspace(256) %cleanup
  call void @poll_if_due()
  br label %done
done:
  ret void
}

define internal void @poll_if_due() alwaysinline {
  %request = call ptr addrspace(256) @cpu_reschedule()
  %due = load volatile i64, ptr addrspace(256) %request
  %pending = icmp ne i64 %due, 0
  br i1 %pending, label %retry, label %done
retry:
  call void @floor_poll()
  br label %done
done:
  ret void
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

; The PAT test counts even an access that leaves the register unchanged.
define internal void @observe_msr(i64 %number, i64 %step) alwaysinline {
  %watch = icmp ne ptr @test_msr, null
  br i1 %watch, label %report, label %done
report:
  call void @test_msr(i64 %number, i64 %step)
  br label %done
done:
  ret void
}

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
    i64 6, label %cpuid
    i64 7, label %read_cr2
    i64 8, label %read_cr3
    i64 9, label %read_cr4
    i64 10, label %interrupts_save
    i64 11, label %interrupts_restore
    i64 12, label %wait_for_interrupt
    i64 13, label %relax
    i64 14, label %cycles
    i64 15, label %address_of
    i64 16, label %state_address
    i64 17, label %stop
    i64 18, label %panic_stage
    i64 19, label %port_in16
    i64 20, label %port_out16
    i64 21, label %port_in32
    i64 22, label %port_out32
    i64 23, label %load8
    i64 24, label %store8
    i64 25, label %load16
    i64 26, label %store16
    i64 27, label %load32
    i64 28, label %store32
    i64 29, label %load64
    i64 30, label %store64
    i64 31, label %cpu_number
    i64 32, label %interrupt_depth
    i64 33, label %current_thread
    i64 34, label %boot_leaves
    i64 35, label %symbols
    i64 36, label %stack_ranges
    i64 37, label %image_bounds
    i64 38, label %image_sections
    i64 39, label %bootstrap_root
    i64 40, label %install_root
    i64 41, label %invalidate_page
    i64 42, label %invalidate_all
    i64 43, label %install_pat
    i64 44, label %install_stacks
    i64 45, label %spin_unlock
    i64 46, label %held_locks
    i64 47, label %install_locks
    i64 48, label %preempt
    i64 49, label %heap_slot
    i64 50, label %panic_rsp
    i64 51, label %seed_stack
    i64 52, label %switch_stack
    i64 53, label %set_thread
    i64 54, label %reschedule
    i64 55, label %poll
    i64 56, label %memory_fence
    i64 57, label %copy_in_now
    i64 58, label %copy_out_now
    i64 59, label %prepare_smap
    i64 60, label %outside_peek
    i64 61, label %outside_exchange
    i64 1000, label %test
    i64 1001, label %test_trap
  ]
port_in8:
  %in_port = trunc i64 %a to i16
  %in = call i8 asm sideeffect "inb $1, $0", "={al},{dx},~{memory}"(i16 %in_port)
  %in_wide = zext i8 %in to i64
  ret i64 %in_wide
port_out8:
  %out_port = trunc i64 %a to i16
  %out = trunc i64 %b to i8
  call void asm sideeffect "outb $0, $1", "{al},{dx},~{memory}"(i8 %out, i16 %out_port)
  ret i64 0
start_info:
  %address = load i64, ptr @start_info
  ret i64 %address
read_msr:
  call void @observe_msr(i64 %a, i64 1)
  %number = trunc i64 %a to i32
  %parts = call { i32, i32 } asm sideeffect "rdmsr", "={ax},={dx},{cx},~{memory}"(i32 %number)
  br label %combine
cycles:
  %ticks = call { i32, i32 } asm sideeffect "lfence; rdtsc; lfence", "={ax},={dx},~{memory}"()
  br label %combine
combine:
  %pair = phi { i32, i32 } [ %parts, %read_msr ], [ %ticks, %cycles ]
  %where = phi i64 [ %b, %read_msr ], [ %a, %cycles ]
  %low = extractvalue { i32, i32 } %pair, 0
  %high = extractvalue { i32, i32 } %pair, 1
  %low64 = zext i32 %low to i64
  %high64 = zext i32 %high to i64
  %shifted = shl i64 %high64, 32
  %whole = or i64 %shifted, %low64
  %place = inttoptr i64 %where to ptr
  store i64 %whole, ptr %place
  ret i64 0
write_msr:
  call void @observe_msr(i64 %a, i64 2)
  %msr = trunc i64 %a to i32
  %bottom = trunc i64 %b to i32
  %upper = lshr i64 %b, 32
  %top = trunc i64 %upper to i32
  call void asm sideeffect "wrmsr", "{cx},{ax},{dx},~{memory}"(i32 %msr, i32 %bottom, i32 %top)
  ret i64 0
bootstrap_root:
  %handoff_root = load i64, ptr @moved_root
  %initial = call i64 @boot_root(i64 %handoff_root)
  ret i64 %initial
prepare_smap:
  call void @floor_prepare_smap()
  ret i64 0
install_root:
  %program = call ptr addrspace(256) @cpu_program_root()
  store volatile i64 0, ptr addrspace(256) %program
  call void asm sideeffect "mov $0, %cr3", "r,~{memory}"(i64 %a)
  call void asm sideeffect "mov $0, %cr4", "r,~{memory}"(i64 %b)
  store volatile i64 %c, ptr addrspace(256) %program
  ret i64 0
copy_in_now:
  %in_left = call i64 @floor_copy_in(i64 %b, i64 %a, i64 %c)
  ret i64 %in_left
copy_out_now:
  %out_left = call i64 @floor_copy_out(i64 %a, i64 %b, i64 %c)
  ret i64 %out_left
outside_peek:
  %peeked = call i64 @floor_outside_peek(i64 %a)
  ret i64 %peeked
outside_exchange:
  %exchanged = call i64 @floor_outside_exchange(i64 %a, i64 %b, i64 %c)
  ret i64 %exchanged
poll:
  call void @poll_if_due()
  ret i64 0
reschedule:
  %request = call ptr addrspace(256) @cpu_reschedule()
  %read_request = icmp eq i64 %a, 2
  br i1 %read_request, label %read_due, label %write_due
read_due:
  %due = load volatile i64, ptr addrspace(256) %request
  ret i64 %due
write_due:
  store volatile i64 %a, ptr addrspace(256) %request
  ret i64 0
set_thread:
  %identity = call ptr addrspace(256) @cpu_current_thread()
  store volatile i64 %a, ptr addrspace(256) %identity
  ret i64 0
seed_stack:
  %fresh = inttoptr i64 %a to ptr
  %start_slot = inttoptr i64 %b to ptr
  %start_function = load ptr, ptr %start_slot
  call void @floor_seed(ptr %fresh, ptr %start_function)
  ret i64 0
switch_stack:
  %outgoing = inttoptr i64 %a to ptr
  %incoming = inttoptr i64 %b to ptr
  %checking = icmp ne ptr @test_switch, null
  br i1 %checking, label %switch_probe, label %switch_normal
switch_probe:
  call void @test_switch(ptr %outgoing, ptr %incoming)
  ret i64 0
switch_normal:
  call void @floor_switch(ptr %outgoing, ptr %incoming)
  ret i64 0
install_stacks:
  %bases = inttoptr i64 %a to ptr
  %target_slot = inttoptr i64 %b to ptr
  %continuation = load ptr, ptr %target_slot
  %stack_stage = inttoptr i64 %c to ptr
  call void @floor_install_stacks(ptr %bases, ptr %continuation, ptr %stack_stage)
  unreachable
install_pat:
  call void @observe_msr(i64 631, i64 3)
  call void @floor_install_pat(i64 %a)
  ret i64 0
invalidate_page:
  call void asm sideeffect "invlpg ($0)", "r,~{memory}"(i64 %a)
  br label %flushed
invalidate_all:
  ; Toggle PGE and restore every other control bit. Reloading CR3 alone
  ; can leave global translations cached. The caller has disabled interrupts.
  %control = call i64 asm sideeffect "mov %cr4, $0", "=r,~{memory}"()
  %toggled = xor i64 %control, 128
  call void asm sideeffect "mov $0, %cr4", "r,~{memory}"(i64 %toggled)
  call void asm sideeffect "mov $0, %cr4", "r,~{memory}"(i64 %control)
  br label %flushed
flushed:
  %scope = phi i64 [ %a, %invalidate_page ], [ -1, %invalidate_all ]
  %observed = icmp ne ptr @test_flush, null
  br i1 %observed, label %report_flush, label %flush_done
report_flush:
  call void @test_flush(i64 %scope)
  br label %flush_done
flush_done:
  ret i64 0
image_bounds:
  ; The physical move preserves every offset within the linked image.
  %delta = load i64, ptr @image_delta
  %first = add i64 %delta, 1048576
  %first_out = inttoptr i64 %a to ptr
  store i64 %first, ptr %first_out
  %span = sub i64 ptrtoint (ptr @image_end to i64), ptrtoint (ptr @image_start to i64)
  ret i64 %span
image_sections:
  %text_out = inttoptr i64 %a to ptr
  %constants_out = inttoptr i64 %b to ptr
  %slide = load i64, ptr @image_delta
  %offset = add i64 %slide, 2147483648
  %text_phys = add i64 ptrtoint (ptr @text_start to i64), %offset
  %constants_phys = add i64 ptrtoint (ptr @constants_start to i64), %offset
  %data_phys = add i64 ptrtoint (ptr @data_start to i64), %offset
  store i64 %text_phys, ptr %text_out
  store i64 %constants_phys, ptr %constants_out
  ret i64 %data_phys
symbols:
  %symbols_out = inttoptr i64 %a to ptr
  store ptr @kernel_symbols, ptr %symbols_out
  %symbols_bytes = sub i64 ptrtoint (ptr @kernel_symbols_end to i64),
                           ptrtoint (ptr @kernel_symbols to i64)
  ret i64 %symbols_bytes
stack_ranges:
  %ranges_out = inttoptr i64 %a to ptr
  store ptr @stack_ranges, ptr %ranges_out
  %ranges_bytes = sub i64 ptrtoint (ptr @stack_ranges_end to i64),
                          ptrtoint (ptr @stack_ranges to i64)
  ret i64 %ranges_bytes
boot_leaves:
  %saved = load [8 x i32], ptr @boot_cpuid, align 4
  %leaves = inttoptr i64 %a to ptr
  store [8 x i32] %saved, ptr %leaves, align 4
  ret i64 0
cpuid:
  %leaf = trunc i64 %a to i32
  %subleaf = trunc i64 %b to i32
  %words = call { i32, i32, i32, i32 } asm sideeffect "cpuid",
      "={ax},={bx},={cx},={dx},0,2,~{memory}"(i32 %leaf, i32 %subleaf)
  %id = inttoptr i64 %c to ptr
  store { i32, i32, i32, i32 } %words, ptr %id
  ret i64 0
read_cr2:
  %fault = call i64 asm sideeffect "mov %cr2, $0", "=r,~{memory}"()
  %cr2_out = inttoptr i64 %a to ptr
  store i64 %fault, ptr %cr2_out
  ret i64 0
read_cr3:
  %root = call i64 asm sideeffect "mov %cr3, $0", "=r,~{memory}"()
  %cr3_out = inttoptr i64 %a to ptr
  store i64 %root, ptr %cr3_out
  ret i64 0
read_cr4:
  %features = call i64 asm sideeffect "mov %cr4, $0", "=r,~{memory}"()
  %cr4_out = inttoptr i64 %a to ptr
  store i64 %features, ptr %cr4_out
  ret i64 0
spin_unlock:
  ; The next successful compare_exchange acquires the protected writes.
  %lock_word = inttoptr i64 %a to ptr
  store atomic i64 0, ptr %lock_word release, align 8
  ret i64 0
interrupts_save:
  %flags = call i64 asm sideeffect "pushfq; cli; popq $0", "=r,~{memory},~{flags}"()
  %if = and i64 %flags, 512
  ret i64 %if
interrupts_restore:
  %enable = icmp ne i64 %a, 0
  br i1 %enable, label %sti, label %cli
sti:
  call void asm sideeffect "sti", "~{memory},~{flags}"()
  call void @poll_if_due()
  ret i64 0
cli:
  call void asm sideeffect "cli", "~{memory},~{flags}"()
  ret i64 0
wait_for_interrupt:
  call void asm sideeffect "sti; hlt; cli", "~{memory},~{flags}"()
  ret i64 0
memory_fence:
  call void asm sideeffect "mfence", "~{memory}"()
  ret i64 0
relax:
  call void asm sideeffect "pause", "~{memory}"()
  ret i64 0
address_of:
  %kernel = icmp slt i64 %a, 0
  %lower = and i64 %a, 9223372036854775807
  %encoded = select i1 %kernel, i64 %lower, i64 -38
  ret i64 %encoded
state_address:
  %fits = icmp eq i64 %b, ptrtoint (ptr getelementptr (%KernelState, ptr null, i64 1) to i64)
  br i1 %fits, label %state_ready, label %unknown
state_ready:
  %state = ptrtoint ptr @kernel_state to i64
  %state_out = inttoptr i64 %a to ptr
  store i64 %state, ptr %state_out
  ret i64 0
stop:
  %status = trunc i64 %a to i32
  call void @floor_stop(i32 %status)
  unreachable
panic_rsp:
  %before_panic = call ptr addrspace(256) @cpu_panic_rsp()
  %panic_pointer = load volatile i64, ptr addrspace(256) %before_panic
  %panic_out = inttoptr i64 %a to ptr
  store i64 %panic_pointer, ptr %panic_out
  ret i64 0
panic_stage:
  %flag = call ptr addrspace(256) @cpu_panic_flag()
  %active = load volatile i32, ptr addrspace(256) %flag
  %active64 = zext i32 %active to i64
  ret i64 %active64
port_in16:
  %in_port16 = trunc i64 %a to i16
  %in16 = call i16 asm sideeffect "inw $1, $0", "={ax},{dx},~{memory}"(i16 %in_port16)
  %in_wide16 = zext i16 %in16 to i64
  ret i64 %in_wide16
port_out16:
  %out_port16 = trunc i64 %a to i16
  %out16 = trunc i64 %b to i16
  call void asm sideeffect "outw $0, $1", "{ax},{dx},~{memory}"(i16 %out16, i16 %out_port16)
  ret i64 0
port_in32:
  %in_port32 = trunc i64 %a to i16
  %in32 = call i32 asm sideeffect "inl $1, $0", "={ax},{dx},~{memory}"(i16 %in_port32)
  %in_wide32 = zext i32 %in32 to i64
  ret i64 %in_wide32
port_out32:
  %out_port32 = trunc i64 %a to i16
  %out32 = trunc i64 %b to i32
  call void asm sideeffect "outl $0, $1", "{ax},{dx},~{memory}"(i32 %out32, i16 %out_port32)
  ret i64 0
load8:
  %from8 = inttoptr i64 %a to ptr
  %got8 = load volatile i8, ptr %from8
  %wide8 = zext i8 %got8 to i64
  ret i64 %wide8
store8:
  %to8 = inttoptr i64 %a to ptr
  %value8 = trunc i64 %b to i8
  store volatile i8 %value8, ptr %to8
  ret i64 0
load16:
  %from16 = inttoptr i64 %a to ptr
  %got16 = load volatile i16, ptr %from16
  %wide16 = zext i16 %got16 to i64
  ret i64 %wide16
store16:
  %to16 = inttoptr i64 %a to ptr
  %value16 = trunc i64 %b to i16
  store volatile i16 %value16, ptr %to16
  ret i64 0
load32:
  %from32 = inttoptr i64 %a to ptr
  %got32 = load volatile i32, ptr %from32
  %wide32 = zext i32 %got32 to i64
  ret i64 %wide32
store32:
  %to32 = inttoptr i64 %a to ptr
  %value32 = trunc i64 %b to i32
  store volatile i32 %value32, ptr %to32
  ret i64 0
load64:
  %from64 = inttoptr i64 %a to ptr
  %got64 = load volatile i64, ptr %from64
  %result64 = inttoptr i64 %b to ptr
  store i64 %got64, ptr %result64
  ret i64 0
store64:
  %to64 = inttoptr i64 %a to ptr
  store volatile i64 %b, ptr %to64
  ret i64 0
; Read through GS on each call. These words can change across a thread switch.
cpu_number:
  %number_slot = call ptr addrspace(256) @cpu_number()
  %processor = load volatile i64, ptr addrspace(256) %number_slot
  ret i64 %processor
interrupt_depth:
  %depth_slot = call ptr addrspace(256) @cpu_interrupt_depth()
  %nesting = load volatile i64, ptr addrspace(256) %depth_slot
  ret i64 %nesting
current_thread:
  %thread_slot = call ptr addrspace(256) @cpu_current_thread()
  %running = load volatile i64, ptr addrspace(256) %thread_slot
  %thread_out = inttoptr i64 %a to ptr
  store i64 %running, ptr %thread_out
  ret i64 0
held_locks:
  %active_slot = call ptr addrspace(256) @cpu_held_locks()
  %device_slot = call ptr addrspace(256) @cpu_interrupt_locks()
  %device_list = icmp ne i64 %b, 0
  %which_slot = select i1 %device_list, ptr addrspace(256) %device_slot, ptr addrspace(256) %active_slot
  %list = load volatile i64, ptr addrspace(256) %which_slot
  %list_out = inttoptr i64 %a to ptr
  store i64 %list, ptr %list_out
  ret i64 0
install_locks:
  ; Only the boot CPU, with IF clear. Dedicated entries hide the active list.
  %device_target = call ptr addrspace(256) @cpu_interrupt_locks()
  %active_target = call ptr addrspace(256) @cpu_held_locks()
  %reservation_target = call ptr addrspace(256) @cpu_heap_slot()
  store volatile i64 %c, ptr addrspace(256) %reservation_target
  store volatile i64 %b, ptr addrspace(256) %device_target
  store volatile i64 %a, ptr addrspace(256) %active_target
  ret i64 0
heap_slot:
  %reservation_pointer = call ptr addrspace(256) @cpu_heap_slot()
  %reservation = load volatile i64, ptr addrspace(256) %reservation_pointer
  %reservation_out = inttoptr i64 %a to ptr
  store i64 %reservation, ptr %reservation_out
  ret i64 0
preempt:
  ; Local to this CPU. An interrupt balances its own guards before
  ; returning. Keep the protected accesses inside the pinned interval.
  call void asm sideeffect "", "~{memory}"()
  %pin_slot = call ptr addrspace(256) @cpu_preempt_count()
  %pins = load volatile i64, ptr addrspace(256) %pin_slot
  %reading = icmp eq i64 %a, 0
  br i1 %reading, label %pin_read, label %pin_change
pin_read:
  ret i64 %pins
pin_change:
  %next_pins = add i64 %pins, %a
  %bad_count = icmp slt i64 %next_pins, 0
  br i1 %bad_count, label %unknown, label %pin_store
pin_store:
  store volatile i64 %next_pins, ptr addrspace(256) %pin_slot
  call void asm sideeffect "", "~{memory}"()
  ret i64 %next_pins
test_trap:
  %has_trap = icmp ne ptr @test_trap, null
  br i1 %has_trap, label %run_trap, label %unknown
run_trap:
  %frame = inttoptr i64 %a to ptr
  %seen = call i64 @test_trap(ptr %frame, i64 %b)
  ret i64 %seen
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
