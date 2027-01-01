        section .bss nobits alloc noexec write align=8
event:  resq 1
race:   resq 4

        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6, test_trap
        extern  npk.wait_probe.interrupted, npk.wait_race.contend

; Copy the list identity or the four words of Delivery before parking.
; The interrupt never reads from the outgoing stack.
test_sys6:
        cmp     esi, 1
        jne     .interrupt
        mov     rax, [rdx]
        mov     [rel event], rax
        mov     eax, 1
        ret
.interrupt:
        cmp     esi, 4
        jne     .contend
        lea     rdi, [rel race]
        mov     rsi, rdx
        mov     ecx, 4
        rep movsq
        mov     eax, 1
        ret
.contend:
        cmp     esi, 5
        jne     .single
        int     246
        mov     eax, 1
        ret
.single:
        cmp     esi, 3
        je      .broadcast
        cmp     esi, 2
        jne     .other
        int     244
        mov     eax, 1
        ret
.broadcast:
        int     245
        mov     eax, 1
        ret
.other: xor     eax, eax
        ret

test_trap:
        xor     eax, eax
        cmp     esi, 244
        je      .wake
        cmp     esi, 245
        je      .wake
        cmp     esi, 246
        jne     .done
        push    rbp
        lea     rdi, [rel race]
        call    npk.wait_race.contend
        jmp     .resume
.wake:  push    rbp
        lea     rdi, [rel event]
        call    npk.wait_probe.interrupted
.resume:
        pop     rbp
        mov     eax, 1
.done:  ret

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
