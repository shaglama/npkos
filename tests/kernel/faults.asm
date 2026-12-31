; The report must show the registers of the fault, including the high bits.
; Select the instruction first so that only RIP and RSP depend on the build.
        section .rodata progbits alloc noexec nowrite align=8
probes: dq      fault_read, fault_write, non_canonical, undefined, breakpoint, bad_stack
        dq      during_report, bad_selector, fetch_nothing
PROBE_COUNT equ ($ - probes) / 8
        section .bss nobits alloc noexec write align=8
chosen: resq    1

        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  npk.exceptions.registers
        global  test_sys6
test_sys6:
        cmp     rsi, PROBE_COUNT
        jae     missed
        lea     rax, [rel probes]
        mov     rax, [rax + rsi * 8]
        mov     [rel chosen], rax
        xor     eax, eax
        mov     cr2, rax
        mov     rax, rsp                        ; before the fault, independent of the frame
        call    debug_word
        mov     rax, -1
        mov     rbx, -2
        mov     rcx, -3
        mov     rdx, -4
        mov     rsi, -5
        mov     rdi, -6
        mov     rbp, -7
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
