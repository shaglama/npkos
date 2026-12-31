; Two hardware breakpoints enter IST4 on opposite sides of the switch.
; Exercise the NMI gate from each breakpoint, including its stack header.
        section .bss nobits alloc noexec write align=8
original: resq 1
visits:   resq 1
        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  floor_install_stacks, floor_resume, npk.stack_probe.bounds
        global  test_sys6, test_trap
test_sys6:
        cmp     esi, 1
        je      inspect
        cmp     esi, 2
        je      retired
        mov     [rel original], rsp
        lea     rax, [rel floor_install_stacks]
        mov     dr0, rax
        lea     rax, [rel floor_resume]
        mov     dr1, rax
        mov     eax, 0x405
        mov     dr7, rax
good:   mov     eax, 1
        ret
bad:    xor     eax, eax
        ret

retired:
        cmp     qword [rel visits], 2
        jne     bad
        mov     rdi, [rel original]
        mov     esi, 3
        jmp     npk.stack_probe.bounds

; Check the independently specified TSS offsets and the two header
; words, excluding the device stack which starts at its exclusive end.
inspect:
        cmp     edx, 5
        je      .device
        mov     rax, [gs:0]
        cmp     [rcx], rax
        jne     bad
        test    edx, edx
        jz      .normal
        cmp     [gs:rdx * 8 + 0x41c], rcx
        jne     bad
        lea     rax, [rcx - 8192 + 16]
        jmp     .header
.normal:
        cmp     [gs:8], rcx
        jne     bad
        cmp     [gs:0x404], rcx
        jne     bad
        lea     rax, [rcx - 56 * 1024 + 16]
        cmp     [gs:0x70], rax
        jne     bad
        cmp     rsp, rax
        jb      bad
        cmp     rsp, rcx
        jae     bad
.header:
        cmp     [rcx + 8], rax
        jne     bad
        jmp     good
.device:
        cmp     [gs:0x78], rcx
        jne     bad
        jmp     good

test_trap:
        lea     rax, [rdi + 168]
        cmp     esi, 2
        je      .nmi
        cmp     esi, 1
        jne     bad
        cmp     rax, [gs:0x43c]
        jne     bad
        mov     rcx, [rel visits]
        test    rcx, rcx
        jnz     .after
        lea     rcx, [rel floor_install_stacks]
        mov     eax, 0x404
        jmp     .visit
.after: lea     rcx, [rel floor_resume]
        mov     eax, 0x400
.visit: mov     dr7, rax
        cmp     rcx, [rdi + 128]
        jne     bad
        inc     qword [rel visits]
        xor     eax, eax
        int     2
        cmp     eax, 1
        jne     bad
        mov     rdi, [rel original]
        mov     esi, 2
        jmp     npk.stack_probe.bounds
.nmi:   cmp     rax, [gs:0x424]
        jne     bad
        sub     rax, 8192 - 16
        cmp     rax, [gs:0x70]
        jne     bad
        mov     qword [rdi + 80], 1
        jmp     good

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
