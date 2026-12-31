; Check the offsets promised to other entry code independently of layout.inc.
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6
test_sys6:
        cmp     esi, 3
        je      at_depth
        test    esi, esi
        jnz     interrupt
        mov     ecx, 0xc0000101                 ; MSR_GS_BASE
        rdmsr
        shl     rdx, 32
        or      rax, rdx
        cmp     [gs:0], rax
        jne     bad
        mov     rax, [gs:0x08]
        cmp     rax, [gs:0x404]                 ; TSS.RSP0
        jne     bad
        cmp     rax, rsp
        jbe     bad
        mov     rax, [gs:0x10]
        or      rax, [gs:0x18]
        or      rax, [gs:0x20]
        or      rax, [gs:0x28]
        or      rax, [gs:0x30]
        or      rax, [gs:0x38]
        or      rax, [gs:0x68]
        jnz     bad
        mov     eax, 1
        ret
bad:    xor     eax, eax
        ret

at_depth:
        mov     rax, [gs:0x78]
        sub     rax, rsp
        cmp     rax, 20 * 1024
        jb      bad
        cmp     rax, 24 * 1024
        jae     bad
        mov     eax, 2559
        ret

; Leave only 16 KiB above the boot limit. The processor saves the marker
; and both pointers in the frame. Only the test handler changes RAX.
interrupt:
        mov     r8, rsp
        mov     r9, [gs:0x70]
        lea     r10, [r9 + 16 * 1024]
        cmp     r10, rsp
        jae     bad
        mov     rsp, r10
        mov     qword [gs:0x68], 37
        mov     qword [gs:0x30], -9
        xor     eax, eax
        cmp     esi, 2
        je      .large
        int     32
.return:
        cmp     rsp, r10
        mov     rsp, r8
        mov     qword [gs:0x68], 0
        mov     qword [gs:0x30], 0
        jne     bad
        cmp     r9, [gs:0x70]
        mov     [gs:0x70], r9                   ; let the test report a mismatch
        jne     bad
        cmp     qword [gs:0x18], 0
        jne     bad
        ret
.large: int     33
        jmp     .return

        extern  npk.interrupt_stack.inspect
        global  test_trap
test_trap:
        mov     rax, [gs:0x78]                   ; interrupt stack top
        cmp     rsp, rax
        jae     bad
        sub     rax, 24 * 1024                  ; 32 KiB less the floor's reserve
        cmp     rax, [gs:0x70]
        jne     bad
        cmp     rsp, rax
        jb      bad
        cmp     esi, 255
        je      .nested
        cmp     qword [gs:0x18], 1
        jne     bad
        cmp     esi, 3
        je      .exception
        cmp     esi, 33
        je      .inspect
        cmp     esi, 32
        jne     bad
        xor     eax, eax
        int     255
.inner: cmp     rax, 1
        jne     bad
        xor     eax, eax
        int3
.trap:  cmp     rax, 1
        jne     bad
        cmp     qword [gs:0x18], 1
        jne     bad
        jmp     .inspect
.nested:
        cmp     qword [gs:0x18], 2
        jne     bad
        lea     rax, [rel .inner]
        jmp     .same
.exception:
        lea     rax, [rel .trap]
.same:  cmp     rax, [rdi + 128]                ; saved RIP
        jne     bad
        cmp     rsp, rdi                        ; below the nested frame
        jae     bad
.inspect:
        push    rdi
        mov     rdi, rsi
        call    npk.interrupt_stack.inspect
        pop     rdi
        mov     qword [rdi + 80], 1             ; saved RAX
        mov     eax, 1
        ret

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
