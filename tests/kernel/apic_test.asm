; A spurious vector has no ISR bit. Any EOI here removes the pending
; proof of service before the real handler can acknowledge its own IRQ.
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_trap
test_trap:
        cmp     esi, 0xfa
        jne     .normal
        int     0xff
.normal:
        xor     eax, eax
        ret

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
