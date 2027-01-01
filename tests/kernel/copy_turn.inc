; Use the actual flag sites and REP on two kernel buffers. The switcher
; refuses private roots until it knows how to change address spaces.
        extern  smap_in
COPY_SIZE equ   65536
AC      equ     1 << 18
        section .bss nobits alloc noexec write align=8
phase:          resd 1
misses:         resd 1
saved_ac:       resd 1
copy_from:      resb COPY_SIZE
copy_into:      resb COPY_SIZE

        section .text progbits alloc exec nowrite align=16
        bits    64
copy_worker:
        sub     rsp, 8
        lea     rdi, [rel copy_from]
        mov     ecx, COPY_SIZE
        mov     al, 0x5a
        rep stosb
.again: lea     rdi, [rel copy_into]
        lea     rsi, [rel copy_from]
        mov     ecx, COPY_SIZE
        call    smap_in
        test    rax, rax
        jnz     broken
        pushfq
        pop     rax
        test    eax, AC
        jnz     broken
        cmp     dword [rel phase], 0
        je      .again
        cmp     dword [rel phase], 3
        jne     broken
        cmp     byte [rel copy_into + COPY_SIZE - 1], 0xa5
        jne     broken
        lea     rdi, [rel copy_into]
        lea     rsi, [rel copy_from]
        mov     ecx, COPY_SIZE
        repe cmpsb
        jne     broken
        mov     eax, 1
        add     rsp, 8
        ret

copy_irq:
        xor     eax, eax
        cmp     esi, 32
        jne     .out
        pushfq
        pop     rdx
        test    edx, AC
        jnz     broken
        lea     rdx, [rel smap_in + 3]
        cmp     [rdi + FRAME_RIP], rdx
        jne     .miss
        cmp     qword [rdi + FRAME_RCX], 0
        je      .miss
        cmp     qword [rdi + FRAME_RCX], COPY_SIZE
        jae     .miss
        mov     rdx, cr4
        shr     edx, 3                          ; CR4.SMAP to RFLAGS.AC
        and     edx, AC
        mov     ecx, [rdi + FRAME_FLAGS]
        and     ecx, AC
        cmp     ecx, edx
        jne     broken
        mov     [rel saved_ac], ecx
        mov     dword [rel phase], 1
        lea     rdx, [rel copy_resumed]
        mov     [rdi + FRAME_RIP], rdx
.out:   ret                                     ; PIC charges a full turn

; Ignore early ticks and those between copies. Only a real interrupt
; partway through REP can advance the test. Bound the retries.
.miss:  inc     dword [rel misses]
        cmp     dword [rel misses], 128
        ja      broken
        mov     al, 0x20
        out     0x20, al
        mov     eax, 1
        ret

copy_peer:
        pushfq
        pop     rax
        test    eax, AC
        jnz     broken
        cmp     dword [rel phase], 1
        jne     broken
        mov     byte [rel copy_from + COPY_SIZE - 1], 0xa5
        mov     dword [rel phase], 2
        mov     eax, 1
        ret

; First instruction after IRET. Leave the addresses and count intact.
copy_resumed:
        pushfq
        pop     rax
        and     eax, AC
        cmp     eax, [rel saved_ac]
        jne     broken
        cmp     dword [rel phase], 2
        jne     broken
        mov     dword [rel phase], 3
        jmp     smap_in + 3
