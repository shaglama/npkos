; Q35 supplies ordinary RAM at 4 GiB. Mark a single byte in its second
; 2 MiB chunk as firmware before the PVH decoder sees the map. Copy the
; original rows into the test image so there is always room for one more.
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_handoff, test_sys6
test_handoff:
        mov     rax, cr3
        mov     [rel old_root], rax
        mov     r8d, edi
        cmp     r8d, 0x3fffffc8
        ja      .done
        cmp     dword [r8 + 4], 1
        jb      .done
        mov     ecx, [r8 + 48]
        test    ecx, ecx
        jz      .done
        cmp     ecx, 31
        ja      .done
        mov     rsi, [r8 + 40]
        cmp     rsi, 0x3ffffd00
        ja      .done
        lea     ecx, [rcx + rcx * 2]
        lea     rdi, [rel rows]
        mov     rdx, rdi
        and     edx, 0x7fffffff
        rep movsq
        mov     rax, 0x100201123
        mov     [rdi], rax
        mov     qword [rdi + 8], 1
        mov     dword [rdi + 16], 2
        mov     [r8 + 40], rdx
        inc     dword [r8 + 48]
.done:  ret

; Supply addresses from the linker and publish the proposed physical
; root for the independent host walker.
        extern  text_start, constants_start, data_start
test_sys6:
        lea     rax, [rel text_start]
        cmp     rsi, 1
        je      .physical
        lea     rax, [rel constants_start]
        cmp     rsi, 2
        je      .physical
        lea     rax, [rel data_start]
        cmp     rsi, 3
        je      .physical
        mov     [rel tested_root], rsi
        mov     rdx, cr3
        xor     eax, eax
        cmp     rdx, [rel old_root]
        jne     .done
        cmp     rsi, rdx
        je      .done
        mov     eax, 1
.done:  ret
.physical:
        and     eax, 0x7fffffff
        ret

        section .bss nobits alloc noexec write align=8
        global  tested_root
tested_root:    resq    1
old_root:       resq    1
rows:           resb    32 * 24
        ; Keep the rest of the 2 MiB range occupied by writable data.
        resb    2097152
        ; The last read-only page starts exactly on a large page boundary.
        section .boundary progbits alloc noexec nowrite align=2097152
        dq      0x5a
