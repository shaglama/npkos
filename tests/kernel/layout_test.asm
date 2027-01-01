; The first three arguments after the operation are the object address, the field
; address and the index into this table. No access through either pointer is needed.
%include "layout.inc"

        section .rodata progbits alloc noexec nowrite align=8
offsets:
        dq      CPU_OWN_ADDRESS, CPU_KERNEL_TOP, CPU_USER_RSP, CPU_INTERRUPT_DEPTH
        dq      CPU_PREEMPT_COUNT, CPU_RESCHEDULE, CPU_CURRENT_THREAD, CPU_HELD_LOCKS
        dq      CPU_PANIC_FLAG, CPU_TRAIL_COUNT, CPU_TRAIL_SITES
        dq      CPU_TRAIL_SITES + (CPU_TRAIL_SITES_COUNT - 1) * CPU_TRAIL_SITES_WIDTH
        dq      CPU_NUMBER, CPU_STACK_LIMIT, CPU_INTERRUPT_TOP, CPU_BEFORE_TASK_STATE, CPU_TASK_STATE
        dq      CPU_BEFORE_GDT, CPU_GDT, CPU_TAIL, CPU_SIZE, CPU_INTERRUPT_LOCKS, CPU_HEAP_SLOT
        dq      CPU_PANIC_RSP, CPU_CLEANUP
FIELDS  equ     ($ - offsets) / 8

        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6
test_sys6:
        mov     rax, -38
        cmp     rdi, 1000
        jne     .done
        cmp     rcx, FIELDS
        jae     .done
        sub     rdx, rsi
        lea     rax, [rel offsets]
        cmp     rdx, [rax + rcx * 8]
        sete    al
        movzx   eax, al
.done:  ret

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
