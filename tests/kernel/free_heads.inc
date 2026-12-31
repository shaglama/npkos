; Part 2 records one list head and the active root for the host inventory.
        cmp     rsi, 2
        jne     .bad
        cmp     rdx, 22
        jae     .bad
        lea     rax, [rel free_heads]
        mov     [rax + rdx * 4], ecx
        mov     rax, cr3
        mov     [rel live_root], rax
.ok:    mov     eax, 1
        ret
.bad:   xor     eax, eax
        ret

        section .bss nobits alloc noexec write align=8
        global  live_root, free_heads
live_root:     resq    1
free_heads:    resd    22
