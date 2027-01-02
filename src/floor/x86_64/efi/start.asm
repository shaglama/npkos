; EFI application, UEFI 2.11 sections 2.3.4, 4, 7.3, 7.5.7, 9.1, 12.4 and 12.9.
; The firmware stack cannot host a Nitpick caller yet (N40).
bits 64
default rel
global efi_main, entry_pointer, image_fits, end_payload
global loaded_image, save_options, option_address, option_count, option_bytes
global tables, save_tables, graphics_output
global efi_prepare, efi_finish

ConOut          equ 64
BootServices    equ 96
OpenProtocol    equ 280
LoadOptionsSize equ 48
LoadOptions     equ 56
ImageBase       equ 64
ImageSize       equ 72
CalculateCrc32  equ 344
LocateProtocol  equ 320
OutputString    equ 8

section .text
efi_main:
        ; Only preparation errors and failures before the first exit
        ; attempt can return to the caller on this stack.
        sub     rsp, 88
        mov     [rsp + 32], rdx
        mov     [rsp + 72], rcx
        lea     r8, [rsp + 40]
        call    efi_prepare
        test    rax, rax
        jnz     .finish
        mov     rcx, [rsp + 72]
        mov     rdx, [rsp + 32]
        mov     rdx, [rdx + BootServices]
        lea     r8, [rsp + 40]
        call    efi_launch
.finish:
        mov     r8, rax
        mov     rdx, [rsp + 32]
        lea     rcx, [rsp + 40]
        call    efi_finish
        add     rsp, 88
        ret

efi_prepare:
        ; RCX holds the handle, RDX the system table and R8 the empty
        ; record. Leave 32 home bytes below arguments five and six.
        sub     rsp, 88
        mov     [rsp + 64], rcx
        mov     [rsp + 72], r8
        xor     eax, eax
        mov     [r8], rax
        mov     [r8 + 8], rax
        mov     [r8 + 16], rax
        mov     [r8 + 24], rax
        mov     [rsp + 56], rdx
        mov     rax, 5453595320494249h
        cmp     [rdx], rax
        jne     .reject
        cmp     dword [rdx + 12], 120
        jb      .reject
        cmp     dword [rdx + 12], 4096
        ja      .reject
        mov     rax, [rdx + BootServices]
        test    rax, rax
        jz      .reject
        cmp     dword [rax + 12], CalculateCrc32 + 8
        jb      .reject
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
        mov     rcx, [rsp + 64]
        mov     rdx, [rsp + 56]
        mov     rdx, [rdx + BootServices]
        mov     r8, [rsp + 72]
        call    load_initrd
        test    eax, eax
        jz      .reject
        mov     rcx, [rsp + 56]
        call    save_tables
        test    eax, eax
        jz      .reject
        mov     rcx, [rsp + 56]
        mov     rcx, [rcx + ConOut]
        lea     rdx, [ready]
        call    [rcx + OutputString]
.return:
        add     rsp, 88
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

; Capture the current mode without setting it or allocating a buffer.
; Only EFI_NOT_FOUND permits the serial-only path. No firmware pointer
; from the capture is needed to decode it on the kernel stack.
save_tables:
        push    rsi
        push    rdi
        sub     rsp, 56
        mov     [rsp + 40], rcx
        mov     dword [tables], 0       ; only a complete capture has a length
        mov     rax, [rcx + BootServices]
        lea     rcx, [graphics_output]
        xor     edx, edx
        lea     r8, [rsp + 32]
        call    [rax + LocateProtocol]
        cld
        lea     rdi, [tables + 16]
        test    rax, rax
        jz      .mode
        mov     rdx, 800000000000000eh
        cmp     rax, rdx
        jne     .bad
        xor     eax, eax
        mov     [tables + 4], eax
        mov     ecx, 76
        rep stosb
        jmp     .system
.mode:
        mov     rsi, [rsp + 32]
        mov     ecx, 32
        call    .source
        jc      .bad
        mov     rsi, [rsi + 24]         ; EFI_GRAPHICS_OUTPUT_PROTOCOL.Mode
        mov     ecx, 40
        call    .source
        jc      .bad
        rep movsb
        cmp     qword [tables + 32], 36 ; SizeOfInfo
        jb      .bad
        mov     rsi, [tables + 24]
        mov     ecx, 36
        call    .source
        jc      .bad
        rep movsb
        mov     dword [tables + 4], 1
.system:
        mov     rsi, [rsp + 40]
        mov     ecx, [rsi + 12]
        cmp     ecx, 120
        jb      .bad
        cmp     ecx, 4096
        ja      .bad
        call    .source
        jc      .bad
        mov     [tables + 8], rsi
        rep movsb
        mov     rcx, [tables + 92 + 104]
        cmp     rcx, 256
        ja      .bad
        test    rcx, rcx
        jz      .publish
        imul    rcx, rcx, 24
        mov     rsi, [tables + 92 + 112]
        call    .source
        jc      .bad
        rep movsb
.publish:
        lea     rax, [tables]
        sub     rdi, rax
        mov     [tables], edi
        mov     eax, 1
        jmp     .done
.bad:
        xor     eax, eax
.done:
        add     rsp, 56
        pop     rdi
        pop     rsi
        ret

; EFI supplies readable objects. Reject a null, wrapping or noncanonical
; range or one that overlaps the destination. RCX is a positive byte count.
.source:
        test    rsi, rsi
        jz      .invalid
        mov     rax, rsi
        add     rax, rcx
        jc      .invalid
        mov     rdx, 800000000000h
        cmp     rax, rdx
        ja      .invalid
        lea     rdx, [tables_end]
        cmp     rsi, rdx
        jae     .valid
        lea     rdx, [tables]
        cmp     rax, rdx
        ja      .invalid
.valid:
        clc
        ret
.invalid:
        stc
        ret

%include "initrd.inc"
%include "exit.inc"
%include "enter.inc"

align 4
graphics_output:
        dd 09042a9deh
        dw 023dch, 04a38h
        db 096h, 0fbh, 07ah, 0deh, 0d0h, 080h, 051h, 06ah
loaded_image:
        dd 05b1b31a1h
        dw 09562h, 011d2h
        db 08eh, 03fh, 0, 0a0h, 0c9h, 069h, 072h, 03bh
ready:  dw 'n','p','k','o','s',' ','E','F','I',' ','r','e','a','d','y',13,10,0

times 4096 - ($ - $$) db 0cch
%include "kernel.inc"

section .data
entry_pointer: dq efi_main
option_address: dq 0
option_count:   dd 0
option_bytes:   times 4098 db 0         ; 2048 UTF-16 units plus a possible zero
option_end:
        dw 0
tables: times 92 + 4096 + 256 * 24 db 0
tables_end:

section .npkos rdata align=8
length:   dd end_payload - payload
checksum: dd PAYLOAD_CRC
payload:
        incbin "payload.elf"
end_payload:

section .sbat rdata
        db "sbat,1,SBAT Version,sbat,1,https://github.com/rhboot/shim/blob/main/SBAT.md",10
        db "npkos,1,npkos,npkos,0.0.1-dev,https://github.com/shaglama/npkos",10
