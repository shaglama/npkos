; The probes use the hardware format directly so the test is independent of layout.inc.
        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  trap_stubs
        global  test_sys6
test_sys6:
        cmp     esi, 1
        je      registers
        cmp     esi, 2
        je      stacks
        cmp     esi, 3
        je      error_code
        sub     rsp, 16
        sidt    [rsp]
        movzx   eax, word [rsp]
        mov     rdi, [rsp + 2]
        add     rsp, 16
        cmp     eax, 4095
        jne     bad
        test    rdi, rdi
        jns     bad
        xor     ecx, ecx
        lea     rdx, [rel trap_stubs]
.gate:  cmp     word [rdi + 2], 0x10
        jne     bad
        cmp     byte [rdi + 5], 0x8e
        jne     bad
        cmp     dword [rdi + 12], 0
        jne     bad
        xor     eax, eax
        cmp     ecx, 2
        jne     .next
        mov     al, 1
.next:  cmp     ecx, 8
        jne     .machine
        mov     al, 2
.machine:
        cmp     ecx, 18
        jne     .debug
        mov     al, 3
.debug: cmp     ecx, 1
        jne     .index
        mov     al, 4
.index: cmp     byte [rdi + 4], al
        jne     bad
        mov     eax, [rdi + 8]
        shl     rax, 16
        mov     ax, [rdi + 6]
        shl     rax, 16
        mov     ax, [rdi]
        cmp     rax, rdx
        jne     bad
        ; Check both pushes for every vector. The processor supplies the error word
        ; for 8, 10-14, 17, 21, 29 and 30. All others need a synthetic zero.
        cmp     ecx, 32
        jae     .zero
        mov     r8d, 0x60227d00
        bt      r8d, ecx
        jc      .vector
.zero:  cmp     word [rax], 0x006a
        jne     bad
        add     rax, 2
.vector:
        cmp     ecx, 128
        jae     .wide
        cmp     byte [rax], 0x6a
        jne     bad
        cmp     [rax + 1], cl
        jne     bad
        jmp     .next_gate
.wide:  cmp     byte [rax], 0x68
        jne     bad
        cmp     [rax + 1], ecx
        jne     bad
.next_gate:
        add     rdx, 16
        add     rdi, 16
        inc     ecx
        cmp     ecx, 256
        jne     .gate
good:   mov     eax, 1
        ret
bad:    xor     eax, eax
        ret

; Leave the stack 8 bytes off a 16-byte boundary and set DF before the breakpoint.
; Save the callee's registers for the return to the test kernel.
registers:
        mov     byte [rel saw_breakpoint], 0
        push    rbx
        push    rbp
        push    r12
        push    r13
        push    r14
        push    r15
        sub     rsp, 16
        mov     [rsp], rsp
        mov     rax, [gs:0x70]
        mov     [rsp + 8], rax
        ; Negative sentinels make a truncated save visible in the upper half.
        mov     rax, -11
        mov     rbx, -12
        mov     rcx, -13
        mov     rdx, -14
        mov     rsi, -15
        mov     rdi, -16
        mov     rbp, -17
        mov     r8, -18
        mov     r9, -19
        mov     r10, -20
        mov     r11, -21
        mov     r12, -22
        mov     r13, -23
        mov     r14, -24
        mov     r15, -25
        std
        int3
.resumed:
        pushfq
        cld
        test    qword [rsp], 0x400
        lea     rsp, [rsp + 8]
        jz      .bad
        cmp     rsp, [rsp]
        jne     .bad
        cmp     byte [rel saw_breakpoint], 1
        jne     .bad
        cmp     rax, -11
        jne     .bad
        cmp     rbx, -12
        jne     .bad
        cmp     rcx, -13
        jne     .bad
        cmp     rdx, -14
        jne     .bad
        cmp     rsi, -15
        jne     .bad
        cmp     rdi, -16
        jne     .bad
        cmp     rbp, -17
        jne     .bad
%assign n 8
%rep 8
        cmp     r %+ n, -(n + 10)
        jne     .bad
%assign n n + 1
%endrep
        mov     rax, [gs:0x70]
        cmp     rax, [rsp + 8]
        jne     .bad
        mov     eax, 1
        jmp     .out
.bad:   xor     eax, eax
.out:   add     rsp, 16
        pop     r15
        pop     r14
        pop     r13
        pop     r12
        pop     rbp
        pop     rbx
        ret

stacks:
        push    qword [gs:0x70]
        int     1
        ; Simulate the window before SWAPGS. No Nitpick may run with this base.
        mov     ecx, 0xc0000101
        rdmsr
        push    rax
        push    rdx
        xor     eax, eax
        xor     edx, edx
        wrmsr
        int     2
        rdmsr
        or      eax, edx
        mov     r8d, eax
        pop     rdx
        pop     rax
        wrmsr
        test    r8d, r8d
        jnz     .bad
        int     18
        int     255
        pop     rax
        cmp     rax, [gs:0x70]
        jne     bad
        jmp     good
.bad:   pop     rax
        jmp     bad

; Selector 0x50 is just beyond the GDT. A real #GP pushes that selector.
error_code:
        mov     eax, 0x50
.fault: mov     ds, ax
        jmp     bad
.resume:
        jmp     good

; Called only in this image by the trap handler. Check the machine state before
; calling the Nitpick half of the test. Never resume at an unknown fault site.
        extern  npk.interrupts.inspect
        global  test_trap
test_trap:
        pushfq
        pop     rax
        test    eax, 0x600                      ; DF clear, interrupts off
        jnz     bad
        lea     rax, [rsp + 8]
        test    al, 15
        jnz     bad
        cmp     esi, 3
        je      .breakpoint
        cmp     esi, 13
        je      .protection
        cmp     esi, 255
        je      .inspect
        mov     r8d, 0x424                      ; IST1, NMI
        cmp     esi, 2
        je      .stack
        mov     r8d, 0x434                      ; IST3, machine check
        cmp     esi, 18
        je      .stack
        mov     r8d, 0x43c                      ; IST4, debug
        cmp     esi, 1
        jne     bad
.stack: mov     rax, [gs:r8]
        lea     rdx, [rdi + 168]
        cmp     rax, rdx
        jne     bad
        sub     rax, 8192 - 16                  ; 8 KiB reserve and two-word header
        cmp     rax, [gs:0x70]
        jne     bad
        cmp     rsp, rax
        jb      bad
        cmp     rsp, rdi
        jae     bad
        jmp     .inspect
.breakpoint:
        lea     rax, [rel registers.resumed]
        cmp     [rdi + 128], rax
        jne     bad
        mov     byte [rel saw_breakpoint], 1
        jmp     .inspect
.protection:
        lea     rax, [rel error_code.fault]
        cmp     [rdi + 128], rax
        jne     bad
        lea     rax, [rel error_code.resume]
        mov     [rdi + 128], rax
.inspect:
        sub     rsp, 8
        call    npk.interrupts.inspect
        add     rsp, 8
        mov     eax, 1
        ret

        section .bss nobits alloc noexec write align=8
saw_breakpoint: resb    1

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
