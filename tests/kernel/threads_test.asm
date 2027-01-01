%include "layout.inc"
        section .bss nobits alloc noexec write align=8
visits: resq    1
        global  stack_pools
stack_pools: resq 3
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6, test_switch, test_trap
        extern  floor_switch, floor_loading, floor_swap, floor_loaded
        extern  npk.switch_probe.interrupted

; Bracket the actual assembly call. Every thread has a distinct set
; of live registers and a partial trail with nonzero unused slots.
test_switch:
        push    rbx
        push    rbp
        push    r12
        push    r13
        push    r14
        push    r15
        push    rdi
        lea     rax, [rel floor_loading]
        mov     dr0, rax
        lea     rax, [rel floor_swap]
        mov     dr1, rax
        lea     rax, [rel floor_loaded]
        mov     dr2, rax
        mov     eax, 0x401
        mov     dr7, rax
        mov     rbx, rdi
        lea     rbp, [rdi + 1]
        lea     r12, [rdi + 2]
        lea     r13, [rdi + 3]
        lea     r14, [rdi + 4]
        lea     r15, [rdi + 5]
        mov     eax, [rdi + SWITCH_NUMBER]
        add     eax, 2
        mov     [gs:0x44], eax
        xor     ecx, ecx
.seed:  lea     eax, [rdi + rcx + 1]
        mov     [gs:rcx * 4 + 0x48], eax
        inc     ecx
        cmp     ecx, 8
        jb      .seed
        call    floor_switch
        pop     rdi
        ; No call or compiler-generated code before the ninth comparison.
        mov     eax, [rdi + SWITCH_NUMBER]
        add     eax, 2
        cmp     [gs:0x44], eax
        jne     broken
        xor     ecx, ecx
.check: lea     eax, [rdi + rcx + 1]
        cmp     [gs:rcx * 4 + 0x48], eax
        jne     broken
        inc     ecx
        cmp     ecx, 8
        jb      .check
        cmp     rbx, rdi
        jne     broken
        inc     rdi
        cmp     rbp, rdi
        jne     broken
        inc     rdi
        cmp     r12, rdi
        jne     broken
        inc     rdi
        cmp     r13, rdi
        jne     broken
        inc     rdi
        cmp     r14, rdi
        jne     broken
        inc     rdi
        cmp     r15, rdi
        jne     broken
        mov     dword [gs:0x44], 0
        pop     r15
        pop     r14
        pop     r13
        pop     r12
        pop     rbp
        pop     rbx
        ret
broken: ud2

test_sys6:
        cmp     esi, 5
        je      descriptor
        cmp     esi, 2
        je      inventory
        cmp     esi, 4
        je      guard
        cmp     esi, 1
        je      count_visits
        cmp     [gs:8], rdx
        jne     bad
        cmp     [gs:0x404], rdx
        jne     bad
        cmp     [gs:0x70], rcx
        jne     bad
        cmp     rsp, rcx
        jb      bad
        cmp     rsp, rdx
        jae     bad
        cmp     esi, 3
        jne     good
        xor     ecx, ecx
.fresh: cmp     dword [gs:rcx * 4 + 0x44], 0
        jne     bad
        inc     ecx
        cmp     ecx, 9
        jb      .fresh
good:   mov     eax, 1
        ret
bad:    xor     eax, eax
        ret
count_visits:
        mov     rax, [rel visits]
        ret

test_trap:
        cmp     esi, 8
        je      .fault
        cmp     esi, 1
        jne     bad
        cmp     qword [gs:0x38], 0
        jne     bad
        lea     rax, [rdi + FRAME_SIZE]
        cmp     rax, [gs:0x43c]
        jne     bad
        ; Retire this execution breakpoint before returning to its RIP.
        mov     rax, dr7
        mov     rdx, dr0
        test    eax, 1
        jnz     .verify
        mov     rdx, dr1
        test    eax, 4
        jnz     .verify
        mov     rdx, dr2
.verify:
        cmp     [rdi + FRAME_RIP], rdx
        jne     bad
        mov     rsi, [rdi + FRAME_RDI]
        test    eax, 16
        jz      .outgoing
        mov     rsi, [rdi + FRAME_RSI]
.outgoing:
        shl     eax, 2
        and     eax, 0x14
        or      eax, 0x400
        mov     dr7, rax
        inc     qword [rel visits]
        jmp     npk.switch_probe.interrupted
.fault: mov     rax, [rdi + FRAME_RSP]
        call    debug_word
        mov     rax, [rdi + FRAME_FLAGS]
        call    debug_word
        mov     rax, cr2
        call    debug_word
        jmp     bad
debug_word:
        mov     ecx, 8
.byte:  out     0xe9, al
        shr     rax, 8
        dec     ecx
        jnz     .byte
        ret

; Skip the checked limit entirely and push into the lower guard.
guard:  cli
        xor     eax, eax
        xor     ebx, ebx
        xor     ecx, ecx
        xor     edx, edx
        xor     edi, edi
        xor     esi, esi
        xor     ebp, ebp
        xor     r8d, r8d
        xor     r9d, r9d
        xor     r10d, r10d
        xor     r11d, r11d
        xor     r12d, r12d
        xor     r13d, r13d
        xor     r14d, r14d
        xor     r15d, r15d
        mov     eax, 2
        push    rax
        popfq
        mov     eax, 0
        mov     rsp, [gs:0x70]
        lea     rsp, [rsp - 8192]
thread_push:
        push    rax
        ud2

; One descriptor frame in each class holding permanent stacks.
descriptor:
        dec     rdx
        cmp     rdx, 3
        jae     bad
        lea     rax, [rel stack_pools]
        mov     [rax + rdx * 8], rcx
        jmp     good
inventory:
%include "tests/kernel/free_heads.inc"

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
