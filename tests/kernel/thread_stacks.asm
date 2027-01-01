%include "layout.inc"
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6, test_trap
        extern  npk.thread_stack_probe.inspect

; Sample both expected stack tops from IST1, with the writer suspended.
test_sys6:
        cmp     esi, 3
        jne     .heads
        xor     eax, eax
        int     2
        ret
.heads:
%include "tests/kernel/free_heads.inc"

        section .text progbits alloc exec nowrite align=16
test_trap:
        xor     eax, eax
        cmp     esi, 2
        jne     .out
        push    rbp
        call    npk.thread_stack_probe.inspect
        pop     rbp
        mov     eax, 1
.out:   ret

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
