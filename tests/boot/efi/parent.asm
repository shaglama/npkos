; Test-only boot manager. Firmware loads the child from a buffer and gives
; it exactly the options we install before StartImage (UEFI 2.11, 7.4).
bits 64
default rel
global manager

section .text
manager:
        sub     rsp, 88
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
%if PROVIDER
        ; Install both interfaces on one new handle. This manager stays
        ; live until the child stops QEMU, including its protocol slot.
        lea     rcx, [rsp + 56]
        mov     qword [rcx], 0
        lea     rdx, [device_path]
        lea     r8, [initrd_path]
        lea     r9, [file2]
        lea     rax, [provide]
        mov     [rsp + 64], rax
        lea     rax, [rsp + 64]
        mov     [rsp + 32], rax
        mov     qword [rsp + 40], 0
        call    [r13 + 328]             ; InstallMultipleProtocolInterfaces
        test    rax, rax
        jnz     .failed
%endif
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

%if PROVIDER
provide:
        cmp     dword [rdx], 0004ff7fh  ; end node
        jne     manager.failed
        test    r8b, r8b                ; BootPolicy must be false
        jnz     manager.failed
        mov     rax, [rsp + 40]
        test    rax, rax
        jnz     .transfer
        cmp     qword [r9], 0
        jne     manager.failed
%if PROVIDER = 5
        mov     qword [r9], 67108865
%else
        mov     qword [r9], archive_end - archive
%endif
        mov     rax, 8000000000000005h
        ret
.transfer:
        cmp     qword [r9], archive_end - archive
        jne     manager.failed
        push    rsi
        push    rdi
        mov     rdi, rax
        lea     rsi, [archive]
        mov     ecx, archive_end - archive
        cld
        rep movsb
        ; Reuse the provider's buffer before the child sees the reply.
        lea     rdi, [archive]
        mov     ecx, archive_end - archive
        mov     al, 0a5h
        rep stosb
        lea     rdi, [archive]
        mov     ecx, archive_end - archive
        repe scasb
        jne     manager.failed
        pop     rdi
        pop     rsi
        xor     eax, eax
%if PROVIDER = 2
        mov     qword [r9], 8193        ; report growth without writing past capacity
%elif PROVIDER = 3
        dec     qword [r9]
%elif PROVIDER = 4
        mov     rax, 800000000000000eh  ; provider failure after a match
%endif
        ret

align 4
device_path:
        dd 09576e91h
        dw 6d3fh, 11d2h
        db 08eh, 39h, 0, 0a0h, 0c9h, 69h, 72h, 3bh
file2:
        dd 4006c0c1h
        dw 0fcb3h, 403eh
        db 99h, 6dh, 4ah, 6ch, 87h, 24h, 0e0h, 6dh
initrd_path:
        db 4, 3, 20, 0
        dd 5568e427h
        dw 68fch, 4f3dh
        db 0ach, 74h, 0cah, 55h, 52h, 31h, 0cch, 68h
        db 7fh, 0ffh, 4, 0
%endif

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
%if PROVIDER
archive:
        incbin "initrd.bin"
archive_end:
%endif

section .child rdata
child:
        incbin "child.efi"
child_end:
