; Only linked into the return tests. Pass the firmware arguments straight
; through to the real entry, then report status and addresses to QEMU.
bits 64
default rel
global probe
extern efi_main, entry_pointer, image_fits, end_payload

section .text
probe:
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
        xor     eax, eax
        jmp     .stop
.failed:
        mov     eax, 1
.stop:
        mov     dx, 501h
        out     dx, eax
        cli
        hlt
