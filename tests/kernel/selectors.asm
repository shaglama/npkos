; Read the live registers. The checks below use the hardware formats directly so
; mistakes in the constants that built the tables are visible here.
        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  boot_efer
        global  test_sys6
test_sys6:
        cmp     rsi, 1
        je      .controls
        cmp     rsi, 2
        je      .tables
        xor     eax, eax
        str     ax
        shl     rax, 16
        mov     ax, ss
        shl     rax, 16
        mov     ax, cs
        ret

.controls:
        mov     rax, cr0
        and     eax, 0x8005003f                 ; PE, MP, EM, TS, ET, NE, WP, AM, PG
        cmp     eax, 0x80050033                 ; all but EM and TS
        jne     .bad
        mov     rax, cr4
        and     eax, 0x6a0                      ; PAE, PGE, OSFXSR and OSXMMEXCPT
        cmp     eax, 0x6a0
        jne     .bad

        push    rbx
        mov     eax, 0x80000001
        cpuid
        pop     rbx
        mov     r8d, 0x500                      ; LME and LMA
        test    edx, 1 << 11                    ; SYSCALL
        jz      .no_syscall
        or      r8d, 1
.no_syscall:
        test    edx, 1 << 20                    ; NX
        jz      .no_nx
        or      r8d, 1 << 11
.no_nx:
        ; Check the request as well as what survived WRMSR. LMA only
        ; becomes set after paging is enabled.
        mov     eax, [rel boot_efer]
        and     eax, 0x901
        or      eax, 0x400
        cmp     eax, r8d
        jne     .bad
        mov     ecx, 0xc0000080                 ; EFER
        rdmsr
        and     eax, 0xd01
        cmp     eax, r8d
        jne     .bad
        mov     eax, 1
        ret

.tables:
        sub     rsp, 16
        sgdt    [rsp]
        movzx   ecx, word [rsp]
        mov     rdi, [rsp + 2]
        add     rsp, 16
        cmp     ecx, 79
        jne     .bad
        mov     ecx, 0xc0000101                 ; GS base of this processor
        rdmsr
        shl     rdx, 32
        or      rdx, rax
        lea     rax, [rdx + 0x480]
        cmp     rdi, rax
        jne     .bad
        mov     rax, 0x00cf9b000000ffff
        cmp     [rdi + 0x08], rax
        jne     .bad
        mov     rax, 0x00af9b000000ffff
        cmp     [rdi + 0x10], rax
        jne     .bad
        mov     rax, 0x00cf93000000ffff
        cmp     [rdi + 0x18], rax
        jne     .bad
        mov     rax, 0x00cf7b000000ffff         ; 32-bit user code stays absent
        cmp     [rdi + 0x20], rax
        jne     .bad
        mov     rax, 0x00cff3000000ffff
        cmp     [rdi + 0x28], rax
        jne     .bad
        mov     rax, 0x00affb000000ffff
        cmp     [rdi + 0x30], rax
        jne     .bad

        add     rdi, 0x40
        cmp     word [rdi], 103
        jne     .bad
        cmp     word [rdi + 5], 0x008b          ; ltr must have set the busy bit
        jne     .bad
        cmp     dword [rdi + 12], 0
        jne     .bad
        mov     eax, [rdi + 8]                  ; base 63:32
        shl     rax, 8
        mov     al, [rdi + 7]                   ; base 31:24
        shl     rax, 8
        mov     al, [rdi + 4]                   ; base 23:16
        shl     rax, 16
        mov     ax, [rdi + 2]
        lea     rdi, [rdx + 0x400]
        cmp     rax, rdi
        jne     .bad
        cmp     word [rdi + 0x66], 104          ; I/O map outside the segment
        jne     .bad
        lea     rax, [rdx + 4096 + 65536 - 16]  ; RSP0 below the boot stack header
        cmp     [rdi + 4], rax
        jne     .bad
        cmp     [rax], rdx
        jne     .bad
        lea     r8, [rdx + 4096 + 8192]
        cmp     [rax + 8], r8
        jne     .bad
        cmp     rsp, rax
        ja      .bad
        cmp     rsp, r8
        jb      .bad

        add     rdi, 0x24
        mov     ecx, 4
.ist:   add     rax, 16384                      ; four adjacent, separate stacks
        cmp     [rdi], rax
        jne     .bad
        cmp     [rax], rdx                      ; processor and limit above the entry frame
        jne     .bad
        lea     r8, [rax - 8192 + 16]
        cmp     [rax + 8], r8
        jne     .bad
        add     rdi, 8
        dec     ecx
        jnz     .ist
        ; The interrupt stack starts after the last 16-byte IST header.
        add     rax, 16 + 32768
        cmp     [rdx + 0x78], rax
        jne     .bad
        mov     eax, 1
        ret
.bad:   xor     eax, eax
        ret

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
