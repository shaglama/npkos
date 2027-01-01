%include "tests/kernel/flush.inc"
        global  test_flush, test_sys6, test_trap
        extern  npk.hold_probe.interrupted

; Part 9 fires now. Part 10 arms one interruption of the next
; invalidation, while the area registry still owns the table guard.
test_sys6:
        cmp     esi, 9
        je      .fire
        cmp     esi, 10
        je      .arm
        cmp     esi, 11
        jne     flush_sys6
        xor     eax, eax
        cmp     qword [rel context], 0
        jne     .out
        cmp     qword [rel calls], 2
        jne     .out
        cmp     [rel first], rdx
        jne     .out
        cmp     qword [rel last], -1
        jne     .out
        mov     eax, 1
.out:   ret
.arm:   mov     byte [rel armed], 1
        mov     [rel context], rdx
        mov     eax, 1
        ret
.fire:  mov     [rel context], rdx
        int     240
        mov     qword [rel context], 0
        mov     eax, 1
        ret

test_flush:
        cmp     byte [rel armed], 0
        je      observe_flush
        push    rdi
        call    observe_flush
        pop     rdi
        mov     byte [rel armed], 0
        int     240
        mov     qword [rel context], 0
        ret

test_trap:
        cmp     esi, 240
        je      .outer
        cmp     esi, 241
        jne     flush_trap
        cmp     qword [gs:CPU_INTERRUPT_DEPTH], 2
        jne     .bad
        jmp     .inspect
.outer: int     241
        cmp     qword [gs:CPU_INTERRUPT_DEPTH], 1
        jne     .bad
.inspect:
        mov     rdi, [rel context]
        test    rdi, rdi
        jz      .bad
        mov     rsi, [gs:CPU_INTERRUPT_DEPTH]
        push    rbp
        call    npk.hold_probe.interrupted
        pop     rbp
        mov     eax, 1
        ret
.bad:   xor     eax, eax
        ret

        section .bss nobits alloc noexec write align=8
context: resq   1
armed:   resb   1
