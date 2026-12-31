; In the test image only, watch byte 8 of a message. The five words of
; KernelState precede the ring. A record has four words before its text.
        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  kernel_state
        extern  npk.log_test.replace, npk.log_test.crash, npk.log_test.tick
        global  test_sys6
test_sys6:
        cmp     esi, 4
        jb      .journal
        ; Only IRQ0 is active. Pause before EOI and resume from main once
        ; both streams have been checked through the same batch.
        mov     al, 0xff
        je      .mask
        mov     al, 0xfe
.mask:  out     0x21, al
        xor     eax, eax
        ret
.journal:
        cmp     esi, 3
        jne     .arm
        mov     rax, 0x7ffffffffffffffe         ; one number left, with interrupts off
        mov     [rel kernel_state + 32], rax
        xor     eax, eax
        ret
.arm:
        lea     rax, [rel kernel_state + 5 * 8 + 4 * 8 + 8]
        cmp     esi, 1
        je      .watch
        add     rax, 256                         ; panic during the second write
.watch: mov     dr0, rax
        mov     eax, 0x30401                     ; DR0, one byte, read or write
        mov     dr7, rax
        xor     eax, eax
        ret

        global  test_trap
test_trap:
        cmp     esi, 32
        je      .tick
        cmp     esi, 1
        jne     .other
        mov     rax, dr6
        test    al, 1
        jz      .other
        mov     eax, 0x400
        mov     dr7, rax
        sub     rsp, 8
        cmp     qword [rel kernel_state + 24], 0 ; writer lock
        jne     .panic
        call    npk.log_test.replace
        add     rsp, 8
        mov     eax, 1
        ret
.panic: call    npk.log_test.crash
        ud2
.tick:  sub     rsp, 8
        call    npk.log_test.tick
        add     rsp, 8
.other: xor     eax, eax                         ; leave IRQ0 for the real handler
        ret

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
