; Sample from the interrupt stack before the PIC handler acknowledges IRQ0.
        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  npk.clock_test.inside
        global  test_trap
test_trap:
        cmp     esi, 32
        jne     .other
        sub     rsp, 8
        call    npk.clock_test.inside
        add     rsp, 8
.other: xor     eax, eax
        ret

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
