; The generic MSR operations and the cache transition all report here.
; A hidden PAT must see no accesses, even on a permissive emulator.
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_msr, test_sys6
test_msr:
        cmp     edi, 0x277
        jne     .out
        inc     dword [rel count]
        shl     dword [rel trace], 4
        or      [rel trace], esi
        pushfq
        pop     rax
        test    eax, 0x200
        jnz     .bad
        mov     rax, cr3
        cmp     rax, [rel root]
        jne     .bad
        mov     rax, cr4
        cmp     rax, [rel control]
        jne     .bad
        mov     rax, cr0
        cmp     rax, [rel mode]
        je      .out
.bad:   mov     byte [rel mismatch], 1
.out:   ret

test_sys6:
        cmp     esi, 1
        jne     .after
        mov     rax, cr0
        mov     [rel mode], rax
        mov     rax, cr3
        mov     [rel root], rax
        mov     rax, cr4
        mov     [rel control], rax
        test    rdx, rdx
        jz      .ok
        mov     ecx, 0x277
        rdmsr
        mov     [rel high], edx
        jmp     .ok

.after: cmp     esi, 2
        jne     .bad
        cmp     byte [rel mismatch], 0
        jne     .bad
        mov     rax, cr0
        cmp     rax, [rel mode]
        jne     .bad
        test    rdx, rdx
        jnz     .active
        cmp     dword [rel count], 0
        jne     .bad
        jmp     .ok
.active:
        cmp     dword [rel count], 3
        jne     .bad
        cmp     dword [rel trace], 0x131        ; read, synchronized update, read
        jne     .bad
        mov     ecx, 0x277
        rdmsr
        cmp     edx, [rel high]
        jne     .bad
        cmp     eax, 0x106
        jne     .bad
.ok:    mov     eax, 1
        ret
.bad:   xor     eax, eax
        ret

        section .bss nobits alloc noexec write align=8
mode:   resq    1
root:   resq    1
control: resq   1
high:   resd    1
count:  resd    1
trace:  resd    1
mismatch: resb  1
