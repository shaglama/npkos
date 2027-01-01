%include "layout.inc"
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6, test_trap
        extern  npk.lock_probe.inside, npk.lock_probe.tick, npk_dalloc

; Check IF and the processor word without going through the operations
; that the guard uses. The slot from part 7 survives in the saved RDX.
test_sys6:
        cmp     esi, 10
        je      .publish
        cmp     esi, 3
        je      .sample
        cmp     esi, 4
        je      .high
        cmp     esi, 5
        je      .low
        cmp     esi, 6
        je      .dedicated
        cmp     esi, 7
        jne     .pair
        int     242
        ret
; Inspect Lock<int64>'s atomic word independently of the list and
; guard accessors. Part 8 expects both held, part 9 both released.
.pair:  mov     eax, 1
        cmp     esi, 8
        je      .words
        cmp     esi, 9
        jne     .heads
        xor     eax, eax
.words: cmp     [rdx + 8], rax
        jne     .wrong
        cmp     [rcx + 8], rax
        jne     .wrong
        mov     eax, 1
        ret
.high:  int     240
        mov     eax, 1
        ret
.low:   int     241
        ret
.dedicated:
        int     2
        ret
; Only the boot CPU publishes the address of its local lock. Clear it
; again with interrupts disabled before the lock goes out of scope.
.publish:
        pushfq
        pop     rax
        test    eax, 512
        jnz     .wrong
        mov     [rel timer_lock], rdx
        mov     eax, 1
        ret
.sample:
        pushfq
        pop     rax
        and     eax, 512
        cmp     rax, rdx
        jne     .wrong
        cmp     rcx, [gs:CPU_PREEMPT_COUNT]
        jne     .wrong
        mov     eax, 1
        ret
.wrong: xor     eax, eax
        ret
.heads:
%include "tests/kernel/free_heads.inc"

        section .text progbits alloc exec nowrite align=16
test_trap:
        cmp     esi, 32
        je      .timer
        cmp     esi, 242
        je      .foreign
        cmp     esi, 2
        je      .probe
        cmp     esi, 240
        je      .probe
        cmp     esi, 241
        jne     .bad
.probe: mov     rdi, rsi
        push    rbp
        call    npk.lock_probe.inside
        pop     rbp
        mov     eax, 1
        ret
.foreign:
        mov     rdi, [rdi + FRAME_RDX]
        push    rbp
        call    npk_dalloc
        pop     rbp
.bad:   xor     eax, eax
        ret
.timer: mov     rdi, [rel timer_lock]
        test    rdi, rdi
        jz      .bad
        push    rbp
        call    npk.lock_probe.tick
        pop     rbp
        xor     eax, eax                ; pic_handle counts and acknowledges IRQ0
        ret

        section .bss nobits alloc noexec write align=8
timer_lock: resq 1

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
