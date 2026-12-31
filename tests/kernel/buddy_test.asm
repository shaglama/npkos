; The host replays allocations from reserved storage after the guest stops.
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6
test_sys6:
        cmp     rsi, 1
        jne     .heads
        mov     rax, [rel event_count]
        cmp     rax, 100512
        jae     .bad
        lea     r8, [rel events]
        mov     [r8 + rax * 8], edx
        mov     [r8 + rax * 8 + 4], ecx
        inc     qword [rel event_count]
        jmp     .ok
.heads:
%include "tests/kernel/free_heads.inc"
        global  event_count, events
event_count:   resq    1
events:        resq    100512
