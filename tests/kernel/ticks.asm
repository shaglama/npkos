; Check the hardware independently of pic.npk. Only the test kernel links this.
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6
test_sys6:
        test    esi, esi
        jz      .idle
        mov     rax, [rel deliveries]
        ret
.idle:  pushfq
        pop     rax
        test    eax, 0x200                      ; IF
        jnz     bad
        in      al, 0x21
        cmp     al, 0xff
        jne     bad
        in      al, 0xa1
        cmp     al, 0xff
        jne     bad
        mov     al, 0x0b                        ; read the in-service registers
        out     0x20, al
        out     0xa0, al
        in      al, 0x20
        test    al, al
        jnz     bad
        in      al, 0xa0
        test    al, al
        jnz     bad
        mov     eax, 1
        ret
bad:    xor     eax, eax
        ret

        extern  npk.ticks.inside
        global  test_trap
test_trap:
        cmp     esi, 32
        jne     bad
        cmp     qword [rel deliveries], 0
        jne     .count
        ; Neither controller has IR7 in service. Both spurious paths must
        ; return without clearing the real timer request on the first chip.
        int     39
        int     47
.count: mov     al, 0x0b
        out     0x20, al
        in      al, 0x20
        cmp     al, 1
        jne     bad
        inc     qword [rel deliveries]
        sub     rsp, 8
        call    npk.ticks.inside
        add     rsp, 8
        xor     eax, eax                        ; the real handler must still run
        ret

        section .bss nobits alloc noexec write align=8
deliveries:     resq    1

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
