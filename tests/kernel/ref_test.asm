%include "layout.inc"
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6, test_trap
        extern  npk.ref_probe.inspect

test_sys6:
        xor     eax, eax
        cmp     esi, 3
        je      .outer
        cmp     esi, 4
        jne     .heads
        int     241
        ret
.outer: int     240
        ret
.heads:
%include "tests/kernel/free_heads.inc"

        section .text progbits alloc exec nowrite align=16
test_trap:
        xor     eax, eax
        cmp     esi, 240
        jb      .out
        cmp     esi, 241
        ja      .out
        push    rbp
        call    npk.ref_probe.inspect
        pop     rbp
        mov     eax, 1
.out:   ret

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
