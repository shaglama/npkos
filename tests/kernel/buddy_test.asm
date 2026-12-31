; The host replays allocations from reserved storage after the guest stops.
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6
test_sys6:
        cmp     rsi, 1
        je      .event
        cmp     rsi, 2
        jne     .bad
        cmp     rdx, 22
        jae     .bad
        lea     rax, [rel free_heads]
        mov     [rax + rdx * 4], ecx
        mov     rax, cr3
        mov     [rel live_root], rax
        jmp     .ok
.event: mov     rax, [rel event_count]
        cmp     rax, 100512
        jae     .bad
        lea     r8, [rel events]
        mov     [r8 + rax * 8], edx
        mov     [r8 + rax * 8 + 4], ecx
        inc     qword [rel event_count]
.ok:    mov     eax, 1
        ret
.bad:   xor     eax, eax
        ret

        section .bss nobits alloc noexec write align=8
        global  live_root, free_heads, event_count, events
live_root:     resq    1
free_heads:    resd    22
event_count:   resq    1
events:        resq    100512
