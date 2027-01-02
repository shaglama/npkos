; UEFI 2.11 sections 7.2.3 and 7.4.6. The OS must own the map and
; continuation stack before the first attempt to leave boot services.
%include "exit_layout.inc"
global efi_workspace, efi_exit

; RCX boot services. Return zero or a page base below MAPPED. On any
; return to firmware the caller must release ExitTop / 4096 pages.
efi_workspace:
        sub     rsp, 56
        mov     [rsp + 40], rcx
        mov     rax, rcx
        mov     ecx, 1                  ; AllocateMaxAddress
        mov     edx, 2                  ; EfiLoaderData
        mov     r8d, ExitTop / 4096
        lea     r9, [rsp + 32]
        mov     qword [r9], 3fffffffh
        call    [rax + AllocatePages]
        test    rax, rax
        jnz     .bad
        mov     rax, [rsp + 32]
        test    rax, rax
        jz      .release
        test    rax, 4095
        jnz     .release
        cmp     rax, 40000000h - ExitTop
        jbe     .done
.release:
        mov     rcx, rax
        mov     edx, ExitTop / 4096
        mov     rax, [rsp + 40]
        call    [rax + FreePages]
.bad:
        xor     eax, eax
.done:
        add     rsp, 56
        ret

; RCX image, RDX boot services, R8 workspace including the live initrd
; record, R9 nonreturning continuation. Only errors before the first
; ExitBootServices call may return to the caller for cleanup.
efi_exit:
        push    rbx
        push    r12
        push    r13
        push    r14
        push    r15
        sub     rsp, 80
        mov     r12, rcx
        mov     r13, rdx
        mov     rbx, r8
        mov     r14, r9
        xor     eax, eax
        mov     [rbx + ExitSize], rax
        mov     [rbx + ExitStride], rax
        mov     [rbx + ExitVersion], rax
        mov     [rbx + ExitKey], rax
        mov     [rbx + ExitFirst], rax
        mov     [rbx + ExitReads], rax
        mov     [rbx + ExitAttempts], rax
        mov     r15d, 4096
.read:
        cmp     qword [rbx + ExitReads], 8
        jae     .limit
        inc     qword [rbx + ExitReads]
        mov     [rsp + 40], r15
        mov     qword [rsp + 48], 0
        mov     qword [rsp + 56], 0
        mov     qword [rsp + 64], 0
        lea     rcx, [rsp + 40]
        lea     rdx, [rbx + ExitMap]
        lea     r8, [rsp + 64]
        lea     r9, [rsp + 48]
        lea     rax, [rsp + 56]         ; version is a UINT32
        mov     [rsp + 32], rax
        call    [r13 + GetMemoryMap]
        mov     rdx, 8000000000000005h  ; EFI_BUFFER_TOO_SMALL
        cmp     rax, rdx
        je      .grow
        test    rax, rax
        jnz     .failure

        ; Only the envelope can be checked here. Decode the accepted rows
        ; on the kernel stack before publishing any RAM to the allocator.
        mov     rax, [rsp + 40]
        test    rax, rax
        jz      .bad
        cmp     rax, r15
        ja      .bad
        cmp     qword [rsp + 56], 1
        jne     .bad
        cmp     qword [rsp + 48], 40
        jb      .bad
        xor     edx, edx
        div     qword [rsp + 48]
        test    rdx, rdx
        jnz     .bad
        cmp     rax, 1024               ; MAX_ENTRIES in handoff.npk
        ja      .bad
        cmp     qword [rbx + ExitAttempts], 0
        jne     .submit
        mov     rcx, [rsp + 64]
        mov     [rbx + ExitFirst], rcx
.submit:
        inc     qword [rbx + ExitAttempts]
        mov     rdx, [rsp + 64]         ; latest map key
        mov     [rbx + ExitSubmitted], rdx
        mov     rcx, r12
        call    [r13 + ExitBootServices]
        test    rax, rax
        jz      .accepted
        mov     rdx, 8000000000000002h  ; EFI_INVALID_PARAMETER
        cmp     rax, rdx
        jne     .failure
        cmp     qword [rbx + ExitAttempts], 4
        jb      .read
        jmp     .failure

.grow:
        mov     rdx, [rsp + 40]
        cmp     rdx, r15                ; a larger size must be supplied
        jbe     .failure
        cmp     rdx, ExitLimit
        ja      .failure
        lea     r15, [rdx + 4096]       ; leave room for more descriptors
        cmp     r15, ExitLimit
        jbe     .read
        mov     r15d, ExitLimit
        jmp     .read
.limit:
        mov     rax, 8000000000000005h
        jmp     .failure
.bad:
        mov     rax, 8000000000000004h  ; EFI_BAD_BUFFER_SIZE
.failure:
        cmp     qword [rbx + ExitAttempts], 0
        jne     .handoff
        add     rsp, 80
        pop     r15
        pop     r14
        pop     r13
        pop     r12
        pop     rbx
        ret

.accepted:
        cli
        mov     rcx, [rsp + 64]
        mov     [rbx + ExitKey], rcx
        mov     rcx, [rsp + 56]
        mov     [rbx + ExitVersion], rcx
        mov     rcx, [rsp + 48]
        mov     [rbx + ExitStride], rcx
        mov     rcx, [rsp + 40]
        mov     [rbx + ExitSize], rcx
.handoff:
        ; A nonzero status here means partial shutdown. Only a terminal
        ; failure path is safe. Never return to the old stack or firmware.
        cli
        cld
        lea     rsp, [rbx + ExitTop - 32]
        mov     rcx, rbx
        mov     rdx, rax
        call    r14
        cli
.halt:
        hlt
        jmp     .halt
