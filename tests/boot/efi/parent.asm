; Test-only boot manager. Firmware loads the child from a buffer and gives
; it exactly the options we install before StartImage (UEFI 2.11, 7.4).
bits 64
default rel
global manager

section .text
manager:
        sub     rsp, 56
        mov     r12, rcx
        mov     r13, [rdx + 96]         ; BootServices
        xor     ecx, ecx
        mov     rdx, r12
        xor     r8d, r8d
        lea     r9, [child]
        mov     qword [rsp + 32], child_end - child
        lea     rax, [rsp + 48]
        mov     [rsp + 40], rax
        call    [r13 + 200]             ; LoadImage
        test    rax, rax
        jnz     .failed
        mov     r14, [rsp + 48]
        mov     rcx, r14
        lea     rdx, [loaded_image]
        lea     r8, [rsp + 48]
        mov     r9, r12
        mov     qword [rsp + 32], 0
        mov     qword [rsp + 40], 2
        call    [r13 + 280]             ; OpenProtocol, GET_PROTOCOL
        test    rax, rax
        jnz     .failed
        mov     rax, [rsp + 48]
        mov     dword [rax + 48], options_end - options
        lea     rdx, [options]
        mov     [rax + 56], rdx
        mov     rcx, r14
        xor     edx, edx
        xor     r8d, r8d
        call    [r13 + 208]             ; StartImage, child must report and exit QEMU
.failed:
        mov     eax, 2
        mov     dx, 501h
        out     dx, eax
        cli
        hlt

align 4
loaded_image:
        dd 05b1b31a1h
        dw 09562h, 011d2h
        db 08eh, 03fh, 0, 0a0h, 0c9h, 069h, 072h, 03bh

section .data
        dq manager
options:
        incbin "options.bin"
options_end:

section .child rdata
child:
        incbin "child.efi"
child_end:
