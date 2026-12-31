; Independent of the free list. Both Q35 test guests have RAM through
; 13 MiB plus a guard page, no modules and the bootstrap identity mapping.
        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  image_end
        global  test_sys6
test_sys6:
        lea     r8, [rel image_end]
        and     r8d, 0x7fffffff
        add     r8, 4095
        and     r8, -4096
        cmp     r8, 0xd00000
        jae     .bad
        test    rsi, rsi
        jnz     .inspect
        ; Dirty every available page plus a guard just beyond the ceiling.
        mov     rdi, r8
        mov     ecx, 0xd01000
        sub     rcx, rdi
        shr     rcx, 3
        mov     rax, 0xa5a5a5a5a5a5a5a5
        rep stosq
        mov     rax, r8
        ret
.inspect:
        cmp     rsi, r8
        jb      .bad
        cmp     rsi, 0xd00000
        ja      .bad
        test    esi, 4095
        jnz     .bad
        mov     rdi, rsi
        mov     ecx, 512
        xor     eax, eax
        repe scasq
        jne     .dirty
        mov     eax, 1
        ret
.dirty: mov     rdi, rsi
        mov     ecx, 512
        mov     rax, 0xa5a5a5a5a5a5a5a5
        repe scasq
        jne     .bad
        mov     eax, 2
        ret
.bad:   xor     eax, eax
        ret
