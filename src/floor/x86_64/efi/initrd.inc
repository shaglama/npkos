; UEFI 2.11 sections 7.2, 7.3.8, 10.3.5.3 and 13.2.
; RCX image, RDX boot services, R8 private record of four UINT64s:
; page base, page count, size requested and published module length.
; Only absence at lookup is optional. A matched provider must succeed.
AllocatePages    equ 40
FreePages        equ 48
LocateDevicePath equ 184

load_initrd:
        push    rbx
        push    rsi
        push    rdi
        sub     rsp, 80
        mov     rbx, rdx
        mov     rdi, r8
        mov     [rsp + 72], rcx
        lea     rax, [media_path]
        mov     [rsp + 48], rax
        lea     rcx, [load_file2]
        lea     rdx, [rsp + 48]
        lea     r8, [rsp + 56]
        call    [rbx + LocateDevicePath]
        mov     rdx, 800000000000000eh  ; EFI_NOT_FOUND
        cmp     rax, rdx
        je      .ok
        test    rax, rax
        jnz     .bad
        lea     rax, [media_end]
        cmp     [rsp + 48], rax         ; no partial path matches
        jne     .bad
        mov     rcx, [rsp + 56]
        lea     rdx, [load_file2]
        lea     r8, [rsp + 64]
        mov     r9, [rsp + 72]
        mov     qword [rsp + 32], 0
        mov     qword [rsp + 40], 2     ; GET_PROTOCOL
        call    [rbx + OpenProtocol]
        test    rax, rax
        jnz     .bad
        mov     rsi, [rsp + 64]
        test    rsi, rsi
        jz      .bad
        cmp     qword [rsi], 0
        je      .bad

        ; LoadFile(This, remaining path, FALSE, &size, NULL).
        mov     rcx, rsi
        lea     rdx, [media_end]
        xor     r8d, r8d
        lea     r9, [rsp + 48]
        mov     qword [r9], 0
        mov     qword [rsp + 32], 0
        call    [rsi]
        mov     rdx, 8000000000000005h  ; EFI_BUFFER_TOO_SMALL
        cmp     rax, rdx
        jne     .bad
        mov     rax, [rsp + 48]
        test    rax, rax
        jz      .bad
        cmp     rax, 67108864           ; INITRD_LIMIT in efi_initrd.npk
        ja      .bad
        mov     [rdi + 16], rax
        add     rax, 4095
        shr     rax, 12
        mov     [rsp + 56], rax
        mov     ecx, 1                  ; AllocateMaxAddress below MAPPED
        mov     edx, 2                  ; EfiLoaderData
        mov     r8, rax
        lea     r9, [rsp + 64]
        mov     qword [r9], 3fffffffh
        call    [rbx + AllocatePages]
        test    rax, rax
        jnz     .bad

        ; Record the allocation before any check that can reject it.
        mov     rcx, [rsp + 64]
        mov     rdx, [rsp + 56]
        mov     [rdi], rcx
        mov     [rdi + 8], rdx
        test    rcx, rcx
        jz      .bad
        test    rcx, 4095
        jnz     .bad
        shl     rdx, 12
        mov     eax, 40000000h
        sub     rax, rdx
        cmp     rcx, rax
        ja      .bad
        mov     [rsp + 32], rcx
        mov     rcx, rsi
        lea     rdx, [media_end]
        xor     r8d, r8d
        lea     r9, [rsp + 48]          ; capacity excludes page padding
        call    [rsi]
        test    rax, rax
        jnz     .bad
        mov     rax, [rsp + 48]
        cmp     rax, [rdi + 16]
        jne     .bad                    ; reject a resized reply
        mov     [rdi + 24], rax
.ok:
        mov     eax, 1
        jmp     .done
.bad:
        xor     eax, eax
.done:
        add     rsp, 80
        pop     rdi
        pop     rsi
        pop     rbx
        ret

; Return path only. Never derive the size to free from a provider reply.
; RCX is the record, RDX the system table and R8 the preparation status.
efi_finish:
        sub     rsp, 56
        mov     [rsp + 32], rcx
        mov     [rsp + 40], r8
        cmp     qword [rcx + 8], 0
        je      .clear
        mov     rax, [rdx + BootServices]
        mov     rdx, [rcx + 8]
        mov     rcx, [rcx]
        call    [rax + FreePages]
        test    rax, rax
        jnz     .done
.clear:
        mov     rcx, [rsp + 32]
        xor     eax, eax
        mov     [rcx], rax
        mov     [rcx + 8], rax
        mov     [rcx + 16], rax
        mov     [rcx + 24], rax
        mov     rax, [rsp + 40]
.done:
        add     rsp, 56
        ret

align 4
load_file2:
        dd 4006c0c1h
        dw 0fcb3h, 403eh
        db 99h, 6dh, 4ah, 6ch, 87h, 24h, 0e0h, 6dh
media_path:
        db 4, 3, 20, 0
        dd 5568e427h
        dw 68fch, 4f3dh
        db 0ach, 74h, 0cah, 55h, 52h, 31h, 0cch, 68h
media_end:
        db 7fh, 0ffh, 4, 0
