; Only linked into the return tests. Exercise the real entry for refusal,
; and preparation and cleanup for cases that would otherwise enter the kernel.
bits 64
default rel
global probe
extern efi_main, entry_pointer, image_fits, end_payload
extern loaded_image, save_options, option_address, option_count, option_bytes
extern tables, save_tables, graphics_output
extern efi_prepare, efi_finish

section .text
probe:
        mov     [rsp + 8], rcx
        mov     [rsp + 16], rdx
        sub     rsp, 40
        test    rsp, 15
        jnz     .failed
        mov     [rsp + 32], rsp
        mov     ebx, 1
        mov     ebp, 2
        mov     esi, 3
        mov     edi, 4
        mov     r12d, 5
        mov     r13d, 6
        mov     r14d, 7
        mov     r15d, 8
%if PROVIDER = 2
        call    efi_main
%else
        ; Observe the live owner between the same two calls as efi_main.
        ; The fallback boot exercises the application entry directly.
        sub     rsp, 96
        lea     r8, [rsp + 48]
        call    efi_prepare
        mov     [rsp + 32], rax
%if PROVIDER
        mov     [rsp + 80], rsi
        lea     rsi, [rsp + 48]
        mov     ecx, 32
        mov     dx, 0e9h
        cld
        rep outsb
        cmp     qword [rsp + 56], 2
        jne     .failed
        mov     rsi, [rsp + 48]
        mov     [rsp + 40], rsi
        mov     rcx, [rsp + 72]
        cmp     rcx, 8192               ; never read beyond the two pages
        ja      .release
        rep outsb
.release:
        mov     rsi, [rsp + 80]
%endif
        lea     rcx, [rsp + 48]
        mov     rdx, [rsp + 152]
        mov     r8, [rsp + 32]
        call    efi_finish
        cmp     rax, [rsp + 32]
        jne     .failed
        mov     rax, [rsp + 48]
        or      rax, [rsp + 56]
        or      rax, [rsp + 64]
        or      rax, [rsp + 72]
        jnz     .failed
%if PROVIDER
        ; Reclaim this exact range on both successful and rejected loads.
        mov     rax, [rsp + 152]
        mov     rax, [rax + 96]
        mov     ecx, 2                  ; AllocateAddress
        mov     edx, 2
        mov     r8d, 2
        lea     r9, [rsp + 40]
        call    [rax + 40]
        test    rax, rax
        jnz     .failed
        mov     rax, [rsp + 152]
        mov     rax, [rax + 96]
        mov     rcx, [rsp + 40]
        mov     edx, 2
        call    [rax + 48]
        test    rax, rax
        jnz     .failed
%endif
        mov     rax, [rsp + 32]
        add     rsp, 96
%endif
        cmp     [rsp + 32], rsp
        jne     .failed
        cmp     rbx, 1
        jne     .failed
        cmp     rbp, 2
        jne     .failed
        cmp     rsi, 3
        jne     .failed
        cmp     rdi, 4
        jne     .failed
        cmp     r12, 5
        jne     .failed
        cmp     r13, 6
        jne     .failed
        cmp     r14, 7
        jne     .failed
        cmp     r15, 8
        jne     .failed
        mov     [rsp + 32], rax
        ; Check both ends of the comparison without changing firmware's
        ; loaded image protocol. Each call may overwrite its home space.
        lea     rcx, [efi_main]
        sub     rcx, 4096
        lea     rdx, [end_payload]
        sub     rdx, rcx
        call    image_fits
        test    eax, eax
        jz      .failed
        lea     rcx, [efi_main]
        sub     rcx, 4096
        lea     rdx, [end_payload]
        sub     rdx, rcx
        dec     rdx
        call    image_fits
        test    eax, eax
        jnz     .failed
        ; Invalid option spans must leave the saved command untouched.
        xor     ecx, ecx
        mov     edx, 2
        call    save_options
        test    eax, eax
        jnz     .failed
        mov     rcx, -1
        mov     edx, 2
        call    save_options
        test    eax, eax
        jnz     .failed
        lea     rcx, [option_address - 1]
        mov     edx, 2
        call    save_options
        test    eax, eax
        jnz     .failed
        mov     rax, [rsp + 32]
        mov     [rsp], rax
        lea     rax, [efi_main]
        mov     [rsp + 8], rax
        mov     rax, [entry_pointer]
        mov     [rsp + 16], rax
        mov     rsi, rsp
        mov     ecx, 24
        mov     dx, 0e9h
        cld
        rep outsb
        lea     rsi, [option_address]
        mov     ecx, 12
        rep outsb
        cmp     dword [option_count], 0
        je      .success

        ; Only the test manager supplies a command. Check that the source
        ; belongs to its writable .data before reusing that buffer.
        mov     r12, [rsp + 48]
        mov     r13, [rsp + 56]
        mov     r13, [r13 + 96]
        mov     rcx, r12
        call    .image
        mov     edi, [rax + 48]
        cmp     edi, [option_count]
        jne     .failed
        cmp     edi, 4098
        ja      .failed
        mov     r14, [rax + 56]
        mov     rcx, [rax + 8]          ; ParentHandle
        call    .image
        mov     rdx, [rax + 64]
        add     rdx, 2008h
        cmp     r14, rdx
        jne     .failed
        lea     edx, [rdi + 2008h]
        cmp     [rax + 72], rdx
        jb      .failed
        ; The manager provides all these bytes in its options.bin.
        mov     ecx, edi
        mov     rdi, r14
        mov     al, 0a5h
        rep stosb
        mov     rdi, r14
        mov     ecx, [option_count]
        repe scasb
        jne     .failed
        mov     rsi, [option_address]
        lea     rax, [option_bytes]
        cmp     rsi, rax
        je      .report
        cmp     rsi, r14                ; planted loan of the original
        jne     .failed
.report:
        mov     ecx, [option_count]
        mov     dx, 0e9h
        rep outsb
.success:
        cmp     qword [rsp + 32], 0
        jne     .exit
        ; Compare the exact bytes with the live table and configuration
        ; array before sending the saved copy to the host decoder.
        mov     r12, [rsp + 56]
        cmp     [tables + 8], r12
        jne     .failed
        mov     rsi, r12
        lea     rdi, [tables + 92]
        mov     ecx, [r12 + 12]
        cmp     ecx, 120
        jb      .failed
        cmp     ecx, 4096
        ja      .failed
        repe cmpsb
        jne     .failed
        mov     rcx, [r12 + 104]
        cmp     rcx, 256
        ja      .failed
        mov     rsi, [r12 + 112]
        imul    rcx, rcx, 24
        test    rcx, rcx
        repe cmpsb
        jne     .failed
        lea     rax, [tables]
        sub     rdi, rax
        cmp     edi, [tables]
        jne     .failed

        ; Look up the live GOP again, independent of the saved pointers.
        mov     rax, [r12 + 96]
        lea     rcx, [graphics_output]
        xor     edx, edx
        lea     r8, [rsp + 32]
        call    [rax + 320]
        test    rax, rax
        jz      .graphics
        mov     rdx, 800000000000000eh
        cmp     rax, rdx
        jne     .failed
        cmp     dword [tables + 4], 0
        jne     .failed
        jmp     .capture
.graphics:
        cmp     dword [tables + 4], 1
        jne     .failed
        mov     rax, [rsp + 32]
        mov     rax, [rax + 24]
        mov     rsi, rax
        lea     rdi, [tables + 16]
        mov     ecx, 40
        repe cmpsb
        jne     .failed
        mov     rsi, [rax + 8]
        mov     ecx, 36
        repe cmpsb
        jne     .failed
.capture:
        lea     rsi, [tables]
        mov     ecx, [tables]
        mov     dx, 0e9h
        rep outsb

        ; Repeat on a private system table after reporting the good copy.
        ; Never edit firmware's table. A refusal must clear the old length.
        sub     rsp, 160
        lea     rdi, [rsp + 32]
        mov     rsi, r12
        mov     ecx, 120
        rep movsb
        mov     dword [rsp + 32 + 12], 120
        mov     qword [rsp + 32 + 104], 257
        lea     rax, [end_payload - 6168] ; 257 readable rows in the test kernel
        mov     [rsp + 32 + 112], rax
        lea     rcx, [rsp + 32]
        call    save_tables
        test    eax, eax
        jnz     .failed
        cmp     dword [tables], 0
        jne     .failed
        mov     qword [rsp + 32 + 104], 1
        mov     qword [rsp + 32 + 112], -8
        lea     rcx, [rsp + 32]
        call    save_tables
        test    eax, eax
        jnz     .failed
        mov     qword [rsp + 32 + 104], 0
        mov     dword [rsp + 32 + 12], 119
        lea     rcx, [rsp + 32]
        call    save_tables
        test    eax, eax
        jnz     .failed
        add     rsp, 160
.exit:
        xor     eax, eax
        jmp     .stop
.failed:
        mov     eax, 1
.stop:
        mov     dx, 501h
        out     dx, eax
        cli
        hlt

.image:
        sub     rsp, 56
        lea     rdx, [loaded_image]
        lea     r8, [rsp + 48]
        mov     r9, r12
        mov     qword [rsp + 32], 0
        mov     qword [rsp + 40], 2
        call    [r13 + 280]
        test    rax, rax
        jnz     .failed
        mov     rax, [rsp + 48]
        add     rsp, 56
        ret
