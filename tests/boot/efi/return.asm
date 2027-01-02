; Only linked into the return tests. Pass the firmware arguments straight
; through to the real entry, then report status and addresses to QEMU.
bits 64
default rel
global probe
extern efi_main, entry_pointer, image_fits, end_payload
extern loaded_image, save_options, option_address, option_count, option_bytes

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
        call    efi_main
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
