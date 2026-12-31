; Runtime entries from compiled code, after boot.asm has set up %gs.
%include "stacks.inc"
%include "layout.inc"

PANIC_STACK     equ     16 * 1024

        extern  floor_panic, floor_stack_exhausted
        section .text progbits alloc exec nowrite align=16
        bits    64

; Every Nitpick function starts by comparing its stack need with the limit word, and
; comes here when the frame would not fit. The reserve still has room for these calls.
        global  __morestack
__morestack:
        and     rsp, -16
        call    floor_stack_exhausted
        ud2

; The linker wants this name for calls between code with and without stack checks.
; There are none: the floor's own code runs within the reserve.
        global  __morestack_non_split
__morestack_non_split:
        ud2

; floor_panic_stack(code): leave the stack that failed and run floor_panic on a fresh one.
        global  floor_panic_stack
floor_panic_stack:
        mov     rsp, panic_stack_top
        mov     rax, panic_stack + RESERVE
        mov     [gs:CPU_STACK_LIMIT], rax
        xor     ebp, ebp
        call    floor_panic
        ud2

        section .bss nobits alloc noexec write align=16
panic_stack:    resb    PANIC_STACK
panic_stack_top:

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
