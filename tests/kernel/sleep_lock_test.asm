        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6, test_trap
        extern  npk.sleep_probe.interrupted

test_sys6:
        xor     eax, eax
        cmp     esi, 1
        jne     .done
        int     244
        mov     eax, 1
.done:  ret

test_trap:
        xor     eax, eax
        cmp     esi, 244
        jne     .done
        push    rbp
        call    npk.sleep_probe.interrupted
        pop     rbp
        mov     eax, 1
.done:  ret

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
