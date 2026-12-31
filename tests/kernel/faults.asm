; The report must show the registers of the fault, including the high bits.
; Select the instruction first. Only RIP, RSP and the trace's RBP vary by build.
%include "layout.inc"
        section .rodata progbits alloc noexec nowrite align=8
probes: dq      fault_read, fault_write, non_canonical, undefined, breakpoint, bad_stack
        dq      during_report, bad_selector, fetch_nothing
PROBE_COUNT equ ($ - probes) / 8
        section .bss nobits alloc noexec write align=8
chosen: resq    1
bottom: resq    1
live_data: resb 1
        section .data progbits alloc noexec write align=8
operand: dq     -1

        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  npk.exceptions.registers, npk.faults.outer
        extern  text_start, constants_start
; End the chain here so that the test has a known caller of the outer frame.
trace_start:
        xor     ebp, ebp
        sub     rsp, 8
        lea     rdi, [rsi + 3]
        call    npk.faults.outer
        ud2
trace_leaf:
        ud2

        global  test_sys6
test_sys6:
        cmp     rsi, 15
        jae     .live
        cmp     esi, 9
        jb      .ordinary
        cmp     esi, 11
        jbe     trace_start
        ; Give the leaf a frame. The independent RSP sample checks RBP too.
        push    rbp
        mov     rbp, rsp
        cmp     esi, 13
        jb      .leaf
        ja      .across
        mov     [rbp], rbp                      ; a frame that points to itself
        jmp     .leaf
.across:
        ; A plausible caller above us, but on a different stack. IF is clear.
        mov     rax, [gs:CPU_INTERRUPT_TOP]
        sub     rax, 16
        mov     [rbp], rax
        mov     qword [rax], 0
        lea     rcx, [rel trace_leaf + 1]
        mov     [rax + 8], rcx
.leaf:  lea     rax, [rel trace_leaf]
        jmp     .selected
.ordinary:
        cmp     rsi, PROBE_COUNT
        jae     missed
        lea     rax, [rel probes]
        mov     rax, [rax + rsi * 8]
        jmp     .selected
; Skip the compiler's check. The first push below the stack must fault.
; With no room even for the page fault frame, IST2 receives a double fault.
.live:
        cmp     esi, 21
        je      .normal
        cmp     esi, 22
        jne     .memory
        ; Point a plausible, aligned frame at the upper guard. Following
        ; it would cause a second fault during the symbolic trace.
        mov     rax, [gs:CPU_INTERRUPT_TOP]
        mov     rbp, rax
        sub     rax, 32 * 1024
        jmp     .guard
.normal:
        mov     rax, [gs:CPU_KERNEL_TOP]
        lea     rbp, [rax + 16]
        sub     rax, 64 * 1024 - 16
.guard: mov     [rel bottom], rax
        lea     rax, [rel guard_push]
        mov     [rel chosen], rax
        xor     ecx, ecx
        mov     cr2, rcx
        jmp     .sample
.memory:
        xor     edx, edx
        lea     rax, [rel live_read]
        cmp     esi, 15
        je      .ready
        mov     rcx, 0xffff800000000000
        cmp     rsi, 20
        jae     .execute
        lea     rax, [rel live_write]
        lea     rdx, [rel text_start]
        test    esi, 1
        jz      .alias
        lea     rdx, [rel constants_start]
.alias: cmp     esi, 18
        jb      .ready
        and     edx, 0x7fffffff
        add     rdx, rcx
        jmp     .ready
.execute:
        lea     rdx, [rel live_data]
        je      .fetch
        lea     rdx, [rcx + rsi]
.fetch: mov     byte [rdx], 0xc3                ; RET must reach missed if NX is broken
        lea     rax, [rel missed]
        push    rax
        mov     rax, rdx
.ready: mov     [rel operand], rdx
        xor     esi, esi                        ; ordinary register sample below
.selected:
        mov     [rel chosen], rax
        cmp     esi, 12
        jae     .keep_frame
        mov     rbp, -7
.keep_frame:
        xor     eax, eax
        mov     cr2, rax
        mov     rax, rsp                        ; before the fault, independent of the frame
.sample:
        call    debug_word
        mov     rax, [rel operand]
        mov     rbx, -2
        mov     rcx, -3
        mov     rdx, -4
        mov     rsi, -5
        mov     rdi, -6
%assign n 8
%rep 8
        mov     r %+ n, -n
%assign n n + 1
%endrep
        push    2
        popfq
        jmp     [rel chosen]

; Break on execution of the register dump. The first exception is #UD, the
; second is #DB. No extra code needs to run in the panic path to make it fault.
during_report:
        lea     rax, [rel npk.exceptions.registers]
        mov     dr0, rax
        mov     eax, 0x401                      ; DR7 fixed bit and local enable 0
        mov     dr7, rax
        ud2

live_read:
        mov     rax, [rax]
        jmp     missed
live_write:
        mov     [rax], al
        jmp     missed
fault_read:
        mov     rax, [abs 0x60000000]
        jmp     missed
fault_write:
        mov     [abs 0x60000000], rax
        jmp     missed
non_canonical:
        mov     rax, 0x0100000000000000
fault_address:
        mov     rax, [rax]
        jmp     missed
undefined:
        ud2
        jmp     missed
breakpoint:
        int3
after_breakpoint:
        jmp     missed
bad_selector:
        mov     eax, 0x50                       ; first entry beyond the GDT
fault_selector:
        mov     ds, ax
        jmp     missed
fetch_nothing:
        mov     eax, 0x60000000
        jmp     rax
guard_push:
        mov     rsp, [rel bottom]
guard_store:
        push    rax
        jmp     missed
bad_stack:
        mov     rsp, 0x60000000
fault_push:
        push    rax
missed: mov     eax, 2
        mov     dx, 0x501
        out     dx, eax
        hlt

; TCG versions disagree on the resume flag and on CR2 after a non-canonical
; access. Sample the CPU frame and CR2 independently of the reporter, before
; switching stacks. QEMU's debug port is separate from the serial console.
        global  test_trap
test_trap:
        mov     rax, [rdi + 144]                ; hardware RFLAGS slot
        call    debug_word
        mov     rax, cr2
        call    debug_word
        xor     eax, eax                        ; leave the exception unhandled
        ret

debug_word:
        mov     ecx, 8
.byte:  out     0xe9, al
        shr     rax, 8
        dec     ecx
        jnz     .byte
        ret

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
