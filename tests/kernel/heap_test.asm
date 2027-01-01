%include "layout.inc"
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6, test_trap
        extern  npk_dalloc

; The guarded allocation in RDX must stay readable through the
; inner return. The boot CPU has no free frames during this probe.
test_sys6:
        cmp     esi, 9
        jne     .heads
        int     240
        mov     eax, 1
        ret
.heads:
%include "tests/kernel/free_heads.inc"

        section .text progbits alloc exec nowrite align=16
test_trap:
        cmp     esi, 240
        je      .outer
        xor     eax, eax
        cmp     esi, 241
        jne     .out
        push    rdi
        mov     rdi, [rdi + FRAME_RDX]
        call    npk_dalloc
        pop     rdi
        mov     eax, 1
.out:   ret
.outer: mov     rdx, [rdi + FRAME_RDX]
        int     241
        xor     eax, eax
        cmp     qword [rdx], 73
        jne     .out
        mov     eax, 1
        ret
