; Runtime entries from compiled code, after boot.asm has set up %gs.
%include "stacks.inc"
%include "layout.inc"

PANIC_STACK     equ     16 * 1024

        extern  floor_panic, floor_stack_exhausted
        section .text progbits alloc exec nowrite align=16
        bits    64

; Intel SDM 3A, section 7.14. The CPU saves SS, RSP, RFLAGS, CS and RIP. The stubs
; supply an error word if the CPU didn't, then the vector. The exchange leaves
; RDI in its own slot. Nothing touches %gs until the base is known.
        extern  floor_trap, floor_after_interrupt
MSR_GS_BASE     equ     0xc0000101
; All IDT gates converge here, including the dedicated stacks. Clear
; live AC before even looking at the vector. IRET restores the saved
; flags on the interrupted stack, also after a timer handover.
        global  smap_entry
        align   8
trap_entry:
smap_entry:
        db      0x0f, 0x1f, 0x00                ; three-byte nop until SMAP selection
        jmp     near .clear_ac
.ready: cld
        xchg    rdi, [rsp]
        push    rsi
        push    rdx
        push    rcx
        push    rax
        push    r8
        push    r9
        push    r10
        push    r11
        push    rbx
        push    rbp
        push    r12
        push    r13
        push    r14
        push    r15
        mov     rsi, rdi                        ; vector
        mov     rdi, rsp                        ; Frame
        mov     r12, rsp
        and     rsp, -16
        xor     ebp, ebp
        xor     r15d, r15d                      ; how to restore the GS base

        cmp     esi, 1
        je      .separate
        cmp     esi, 2
        je      .separate
        cmp     esi, 8
        je      .separate
        cmp     esi, 18
        je      .separate
        test    byte [rdi + FRAME_CS], 3
        jz      .ordinary
        swapgs
        inc     r15d
.ordinary:
        lfence
        cmp     esi, 32
        jb      .exception

        ; The frame stays on the interrupted stack. Only the outermost device
        ; interrupt starts at the top of the processor's stack. Another entry
        ; must leave the first handler's frames intact.
        mov     r13, [gs:CPU_STACK_LIMIT]
        inc     qword [gs:CPU_INTERRUPT_DEPTH]
        cmp     qword [gs:CPU_INTERRUPT_DEPTH], 1
        jne     .device
        ; RBX survives the handler and nested traps. Switch lists even
        ; on a fresh interrupt while the return hook still uses this stack.
        mov     rbx, [gs:CPU_HELD_LOCKS]
        test    rbx, rbx                        ; early boot or a dedicated entry
        jz      .stack
        mov     rax, [gs:CPU_INTERRUPT_LOCKS]
        mov     [gs:CPU_HELD_LOCKS], rax
.stack:
        mov     rax, [gs:CPU_INTERRUPT_TOP]
        sub     rax, INTERRUPT_STACK - RESERVE
        cmp     r13, rax                        ; software INT during the return hook
        je      .device
        mov     rsp, [gs:CPU_INTERRUPT_TOP]
        mov     [gs:CPU_STACK_LIMIT], rax
.device:
        call    floor_trap
        cli
        dec     qword [gs:CPU_INTERRUPT_DEPTH]
        jnz     .back
        ; Check the departing list and finish pending work in the restored
        ; context. The interrupted stack can have only the floor's reserve left.
        mov     rdi, [gs:CPU_HELD_LOCKS]
        mov     [gs:CPU_HELD_LOCKS], rbx
        mov     rsi, r13
        cmp     r13, [gs:CPU_STACK_LIMIT]       ; fresh entry from this stack
        je      .defer
        test    qword [r12 + FRAME_FLAGS], 512  ; software INT inside a CLI region
        jz      .defer
        cmp     qword [gs:CPU_CLEANUP], 0       ; let the outermost drop return
        je      .outer
.defer: xor     esi, esi
.outer: mov     rdx, r12
        call    floor_after_interrupt
        test    rax, rax
        jz      .back

        ; No live device frames past this point. Only the small assembly
        ; continuation fits below an interrupt that hit the checked limit.
        mov     rsi, rax
        mov     rdi, [gs:CPU_CURRENT_THREAD]
        mov     rsp, r12
        and     rsp, -16
        mov     [gs:CPU_STACK_LIMIT], r13
        call    floor_switch

        ; Resumed here by either kind of switch. Borrow a fresh device
        ; stack for Leave with IF clear and the incoming thread's own list.
        mov     rsp, [gs:CPU_INTERRUPT_TOP]
        lea     rax, [rsp - (INTERRUPT_STACK - RESERVE)]
        mov     [gs:CPU_STACK_LIMIT], rax
        xor     edi, edi
        xor     esi, esi
        xor     edx, edx                        ; no departing interrupt
        call    floor_after_interrupt
.back:  mov     rsp, r12
        mov     [gs:CPU_STACK_LIMIT], r13
        jmp     .finish
.exception:
        call    floor_trap
        jmp     .finish

; The hardware starts these frames immediately below the two-word stack header.
; An NMI can hit kernel code on either side of SWAPGS. Even a kernel CS cannot
; establish which GS base was active there. Save and restore the exact value.
.separate:
        test    byte [rdi + FRAME_CS], 3
        jz      .kernel
        swapgs
        inc     r15d
        jmp     .limit
.kernel:
        mov     ecx, MSR_GS_BASE
        rdmsr
        shl     rdx, 32
        or      rax, rdx
        cmp     rax, [rdi + FRAME_SIZE]
        je      .limit
        mov     r14, rax
        mov     r15d, 2
        mov     rax, [rdi + FRAME_SIZE]
        mov     rdx, rax
        shr     rdx, 32
        wrmsr
.limit: lfence
        ; Dedicated handlers cannot borrow either lock context. An NMI
        ; can land on either side of a device handler's list switch.
        mov     rbx, [gs:CPU_HELD_LOCKS]
        mov     qword [gs:CPU_HELD_LOCKS], 0
        mov     r13, [gs:CPU_STACK_LIMIT]
        mov     rax, [rdi + FRAME_SIZE + 8]
        mov     [gs:CPU_STACK_LIMIT], rax
        call    floor_trap
        mov     [gs:CPU_STACK_LIMIT], r13
        mov     [gs:CPU_HELD_LOCKS], rbx
.finish:
        test    r15d, r15d
        jz      .restore
        cmp     r15d, 1
        je      .swap
        mov     ecx, MSR_GS_BASE
        mov     rax, r14
        mov     rdx, rax
        shr     rdx, 32
        wrmsr
        jmp     .restore
.swap:  swapgs
.restore:
        mov     rsp, r12
        pop     r15
        pop     r14
        pop     r13
        pop     r12
        pop     rbp
        pop     rbx
        pop     r11
        pop     r10
        pop     r9
        pop     r8
        pop     rax
        pop     rcx
        pop     rdx
        pop     rsi
        pop     rdi
        add     rsp, 8                          ; error code
        iretq

; Valid before processor identification and on CPUs without CLAC.
; Change a fresh flags word, never the interrupted one.
.clear_ac:
        pushfq
        and     dword [rsp], ~(1 << 18)
        popfq
        jmp     .ready

; One bounded retry through the ordinary outer return path. Leave an
; explicit CLI region intact. A hardware interrupt can serve the request
; before INT runs, in which case the hook simply finds no work.
        global  floor_poll
floor_poll:
        cmp     qword [gs:CPU_CLEANUP], 0
        jne     .back
        cmp     qword [gs:CPU_PREEMPT_COUNT], 0
        jne     .back
        cmp     qword [gs:CPU_INTERRUPT_DEPTH], 0
        jne     .back
        cmp     qword [gs:CPU_HELD_LOCKS], 0
        je      .back
        pushfq
        pop     rax
        test    eax, 512
        jz      .back
        int     0xfb
.back:  ret

; The IDT builder uses the fixed stride. For vectors 128 and up the immediate
; must not be sign-extended from a byte.
        align   16
        global  trap_stubs
trap_stubs:
%assign vector 0
%rep 256
%if !(vector = 8 || (vector >= 10 && vector <= 14) || vector = 17 || vector = 21 || vector = 29 || vector = 30)
        push    0
%endif
        push    vector
        jmp     near trap_entry
        align   16
%assign vector vector + 1
%endrep

; A suspended SysV call has six callee-saved words below its return
; address. The first RET reaches .first with RSP aligned for a CALL.
        global  floor_seed
floor_seed:
        mov     rax, [rdi + SWITCH_TOP]
        sub     rax, 56
        mov     [rdi + SWITCH_RSP], rax
        xor     ecx, ecx
        mov     [rax], rcx
        mov     [rax + 8], rcx
        mov     [rax + 16], rcx
        mov     [rax + 24], rsi                 ; R12 holds the entry
        mov     [rax + 32], rcx                 ; terminate the frame chain
        mov     [rax + 40], rcx
        lea     rcx, [rel .first]
        mov     [rax + 48], rcx
        ret
.first: call    r12
        ud2

; IF is clear. Both records are claimed, both ranges published. An IST
; entry saves and restores the exact limit, lock list and partial trail
; at any instruction. Hide the count until every incoming site is ready.
        global  floor_switch, floor_loading, floor_swap, floor_loaded
floor_switch:
        push    rbx
        push    rbp
        push    r12
        push    r13
        push    r14
        push    r15
        mov     [rdi + SWITCH_RSP], rsp
        xor     ecx, ecx
.save:  mov     eax, [gs:rcx * 4 + CPU_TRAIL_COUNT]
        mov     [rdi + rcx * 4 + SWITCH_TRAIL], eax
        inc     ecx
        cmp     ecx, SWITCH_TRAIL_COUNT
        jb      .save
floor_loading:
        mov     dword [gs:CPU_TRAIL_COUNT], 0
        mov     [gs:CPU_CURRENT_THREAD], rsi
        mov     rax, [rsi + SWITCH_LOCKS]
        mov     [gs:CPU_HELD_LOCKS], rax
        mov     rax, [rsi + SWITCH_SLOT]
        mov     [gs:CPU_HEAP_SLOT], rax
        mov     rax, [rsi + SWITCH_TOP]
        mov     [gs:CPU_KERNEL_TOP], rax
        mov     [gs:CPU_TASK_STATE + TSS_RSP0], rax
        mov     rax, [rsi + SWITCH_MINIMUM]
        mov     [gs:CPU_STACK_LIMIT], rax
floor_swap:
        mov     rsp, [rsi + SWITCH_RSP]
floor_loaded:
        mov     ecx, SWITCH_TRAIL_COUNT
.restore:
        dec     ecx
        mov     eax, [rsi + rcx * 4 + SWITCH_TRAIL]
        mov     [gs:rcx * 4 + CPU_TRAIL_COUNT], eax
        test    ecx, ecx
        jnz     .restore
        pop     r15
        pop     r14
        pop     r13
        pop     r12
        pop     rbp
        pop     rbx
        ret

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

; Leave the stack that failed. Keep the code, optional frame, vector and CR2
; in RDI, RSI, RDX and RCX for floor_panic.
        global  floor_panic_stack
floor_panic_stack:
        cli
        mov     [gs:CPU_PANIC_RSP], rsp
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
