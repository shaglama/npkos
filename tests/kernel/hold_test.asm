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
        mov     [rel returning], rcx
        int     240
        mov     qword [rel context], 0
        xor     eax, eax
        cmp     qword [rel returning], 0
        sete    al
        ret

test_flush:
        mov     rax, [rel returning]
        test    rax, rax
        jnz     .during_return
        cmp     byte [rel armed], 0
        je      observe_flush
        push    rdi
        call    observe_flush
        pop     rdi
        mov     byte [rel armed], 0
        int     240
        mov     qword [rel context], 0
        ret
.during_return:
        ; The drain has the interrupted list back but still runs on the
        ; device stack. This INT must switch lists without resetting RSP.
        cmp     qword [gs:CPU_INTERRUPT_DEPTH], 0
        jne     observe_flush
        cmp     rax, [gs:CPU_HELD_LOCKS]
        jne     observe_flush
        int     242
        cmp     rax, [gs:CPU_HELD_LOCKS]
        jne     observe_flush
        mov     qword [rel returning], 0
        jmp     observe_flush

test_trap:
        cmp     esi, 242
        je      .fresh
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
.fresh: cmp     qword [gs:CPU_INTERRUPT_DEPTH], 1
        jne     .bad
        mov     rax, [gs:CPU_HELD_LOCKS]
        test    rax, rax
        jz      .bad
        cmp     rax, [gs:CPU_INTERRUPT_LOCKS]
        jne     .bad
        cmp     rax, [rel returning]
        je      .bad
        mov     eax, 1
        ret
.bad:   xor     eax, eax
        ret

        section .bss nobits alloc noexec write align=8
context: resq   1
returning: resq 1
armed:   resb   1
