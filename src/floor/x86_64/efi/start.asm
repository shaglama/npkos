; EFI application, UEFI 2.11 sections 2.3.4, 4, 7.3.9, 7.5.7, 9.1 and 12.4.
; The firmware stack cannot host a Nitpick caller yet (N40).
bits 64
default rel
global efi_main, entry_pointer, image_fits, end_payload
global loaded_image, save_options, option_address, option_count, option_bytes

ConOut          equ 64
BootServices    equ 96
OpenProtocol    equ 280
LoadOptionsSize equ 48
LoadOptions     equ 56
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
        mov     rax, [rsp + 48]
        mov     edx, [rax + LoadOptionsSize]
        mov     rcx, [rax + LoadOptions]
        call    save_options
        test    eax, eax
        jz      .reject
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

; Loaded Image supplies a byte count and a firmware-owned pointer. Keep
; the raw bytes for efi_command on a Nitpick stack. Publish only the copy.
save_options:
        xor     eax, eax
        test    edx, edx
        jz      .absent
        cmp     edx, option_end - option_bytes
        ja      .done
        test    edx, 1
        jnz     .done
        test    rcx, rcx
        jz      .done
        mov     r9, rcx
        add     r9, rdx
        jc      .done
        mov     r10, 800000000000h     ; low canonical identity mapping
        cmp     r9, r10
        ja      .done
        lea     r8, [option_bytes]
        lea     r10, [option_end]
        cmp     rcx, r10
        jae     .copy
        lea     r10, [option_address]
        cmp     r9, r10
        ja      .done
.copy:
        xor     r10d, r10d
.next:
        mov     r11b, [rcx + r10]
        mov     [r8 + r10], r11b
        inc     r10
        cmp     r10, rdx
        jb      .next
        mov     [option_address], r8
        mov     [option_count], edx
        jmp     .ok
.absent:
        mov     [option_address], rax
        mov     [option_count], eax
.ok:
        mov     eax, 1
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
option_address: dq 0
option_count:   dd 0
option_bytes:   times 4098 db 0         ; 2048 UTF-16 units plus a possible zero
option_end:

section .npkos rdata align=8
length:   dd end_payload - payload
checksum: dd PAYLOAD_CRC
payload:
        incbin "payload.elf"
end_payload:

section .sbat rdata
        db "sbat,1,SBAT Version,sbat,1,https://github.com/rhboot/shim/blob/main/SBAT.md",10
        db "npkos,1,npkos,npkos,0.0.1-dev,https://github.com/shaglama/npkos",10
