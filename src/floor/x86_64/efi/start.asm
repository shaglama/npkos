; EFI application, UEFI 2.11 sections 2.3.4, 4, 7.3.9, 7.5.7, 9.1 and 12.4.
; The firmware stack cannot host a Nitpick caller yet (N40).
bits 64
default rel
global efi_main, entry_pointer, image_fits, end_payload

ConOut          equ 64
BootServices    equ 96
OpenProtocol    equ 280
ImageBase       equ 64
ImageSize       equ 72
CalculateCrc32  equ 344
OutputString    equ 8

section .text
efi_main:
        ; RCX holds the handle and RDX the system table. Only volatile
        ; registers change. Leave 32 home bytes below arguments five and six.
        sub     rsp, 72
        mov     [rsp + 56], rdx
        mov     rax, [rdx + BootServices]
        lea     rdx, [loaded_image]
        lea     r8, [rsp + 48]
        mov     r9, rcx
        mov     qword [rsp + 32], 0
        mov     qword [rsp + 40], 2     ; EFI_OPEN_PROTOCOL_GET_PROTOCOL
        call    [rax + OpenProtocol]
        test    rax, rax
        jnz     .return
        ; Check the live extent before touching .data or .npkos. Both lie
        ; between this entry and the end of the kernel in the checked image.
        mov     rax, [rsp + 48]
        mov     rcx, [rax + ImageBase]
        mov     rdx, [rax + ImageSize]
        call    image_fits
        test    eax, eax
        jz      .reject
        lea     rax, [efi_main]
        cmp     [entry_pointer], rax
        jne     .reject
        mov     rdx, [rsp + 56]
        mov     rax, [rdx + BootServices]
        lea     rcx, [payload]
        mov     edx, end_payload - payload
        cmp     edx, 64
        jb      .reject
        cmp     edx, 8388608
        ja      .reject
        cmp     edx, [length]
        jne     .reject
        cmp     dword [rcx], 464c457fh
        jne     .reject
        lea     r8, [rsp + 32]
        call    [rax + CalculateCrc32]
        test    rax, rax
        jnz     .return
        mov     eax, [rsp + 32]
        cmp     eax, [checksum]
        jne     .reject
        mov     rcx, [rsp + 56]
        mov     rcx, [rcx + ConOut]
        lea     rdx, [ready]
        call    [rcx + OutputString]
.return:
        add     rsp, 72
        ret
.reject:
        mov     rax, 8000000000000001h  ; EFI_LOAD_ERROR, boot services still active
        jmp     .return

; Compare offsets without ever adding a firmware length to a pointer.
image_fits:
        xor     eax, eax
        lea     r8, [efi_main]
        sub     r8, 4096
        cmp     rcx, r8
        jne     .done
        lea     r8, [end_payload]
        sub     r8, rcx
        cmp     rdx, r8
        setae   al
.done:
        ret

align 4
loaded_image:
        dd 05b1b31a1h
        dw 09562h, 011d2h
        db 08eh, 03fh, 0, 0a0h, 0c9h, 069h, 072h, 03bh
ready:  dw 'n','p','k','o','s',' ','E','F','I',' ','r','e','a','d','y',13,10,0

section .data
entry_pointer: dq efi_main

section .npkos rdata align=8
length:   dd end_payload - payload
checksum: dd PAYLOAD_CRC
payload:
        incbin "payload.elf"
end_payload:

section .sbat rdata
        db "sbat,1,SBAT Version,sbat,1,https://github.com/rhboot/shim/blob/main/SBAT.md",10
        db "npkos,1,npkos,npkos,0.0.1-dev,https://github.com/shaglama/npkos",10
