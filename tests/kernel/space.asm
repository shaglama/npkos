; The space kernel is the sole owner of free memory on its 6 GiB Q35 guest.
        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  image_end
        global  test_sys6
test_sys6:
        mov     rax, cr3
        test    rsi, rsi
        jz      .done
        cmp     rsi, 2
        ja      .controls
        ; Plant and remove G on the last bootstrap leaf. No access to
        ; this page is needed while testing the refusal to switch.
        xor     qword [rax + 8192 + 511 * 8], 0x100
        ret
.controls:
        cmp     rsi, 3
        jne     .bounds
        mov     rax, cr0
        test    eax, 1 << 16
        jz      .bad
        mov     ecx, 0xc0000080
        rdmsr
        test    eax, 1 << 11
        jz      .bad
        mov     rax, cr4
        and     eax, 0x300880                   ; SMAP, SMEP, UMIP, PGE
        ret
.bounds:
        lea     rax, [rel image_end]
        and     eax, 0x7fffffff
        add     rax, 4095
        and     rax, -4096
        cmp     rsi, 4
        je      .done
        cmp     rsi, 9
        jne     .range
        ; The test has confirmed the first free frame holds the new root.
        xor     qword [rax + 511 * 8], 1       ; hide or restore the entire high image
        ret
.range:
        cmp     rdx, rax
        jbe     .bad                            ; image and root
        cmp     rdx, rcx
        jae     .bad
        mov     rax, rdx
        or      rax, rcx
        test    eax, 4095
        jnz     .bad
        cmp     rcx, 0x7ffd4000
        jbe     .window
        cmp     rdx, 0x7ffd8000
        jb      .bad                            ; module
        cmp     rcx, 0x7ffe0000
        jbe     .window
        mov     rax, 0x100000000
        cmp     rdx, rax
        jb      .bad
        add     rax, rax
        cmp     rcx, rax
        ja      .bad
.window:
        mov     rdi, 0xffff800000000000
        lea     r8, [rdi + rcx]
        add     rdi, rdx
        ; Give every frame a different pattern. Verify in a separate
        ; pass so a mapping that aliases an earlier frame is caught.
.page:  mov     rax, rdi
        mov     ecx, 512
        cmp     rsi, 5
        je      .write
        cmp     rsi, 6
        je      .read
        mov     rax, 0xa5a5a5a5a5a5a5a5
        cmp     rsi, 7
        je      .write
        xor     eax, eax
.read:  repe scasq
        jne     .bad
        jmp     .next
.write: rep stosq
.next:  cmp     rdi, r8
        jb      .page
        mov     eax, 1
.done:  ret
.bad:   xor     eax, eax
        ret
