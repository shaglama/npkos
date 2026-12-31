; The 128 MiB Q35 guest has RAM through 0x7fdffff. Check both ends
; independently before filling a run through the identity mapping.
        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  image_end
        global  test_sys6
test_sys6:
        cmp     rcx, 128
        jne     .bad
        lea     r8, [rel image_end]
        and     r8d, 0x7fffffff
        cmp     rsi, r8
        jb      .bad
        test    rdx, rdx
        jz      .bad
        mov     rax, rsi
        or      rax, rdx
        test    eax, 4095
        jnz     .bad
        mov     rax, rsi
        add     rax, rdx
        jc      .bad
        cmp     rax, 0x7fe0000
        ja      .bad
        mov     rdi, rsi
        mov     rcx, rdx
        shr     rcx, 3
        mov     rax, 0xa5a5a5a5a5a5a5a5
        rep stosq
        mov     rdi, rsi
        mov     rcx, rdx
        shr     rcx, 3
        repe scasq
        jne     .bad
        mov     eax, 1
        ret
.bad:   xor     eax, eax
        ret
