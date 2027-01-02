; Run after efi_prepare, before the first map read. The checked application
; carries the 64-byte ELF header and five program headers in .text. Compare
; them with the live payload before using the fixed offsets from kernel_plan.
global efi_stage, efi_unstage, payload
Page      equ 4096
First     equ 100000h
Limit     equ 40000000h
Large     equ 200000h
Tables    equ 14
Header    equ 64 + 5 * 56
Loads     equ plan + 8 + 120

; RCX services, RDX fresh workspace. Return EFI_SUCCESS only with a live
; allocation. The stack is already part of the fourth load's zero fill.
efi_stage:
        push    rbx
        push    rsi
        push    rdi
        push    r12
        push    r13
        push    r14
        push    r15
        sub     rsp, 48
        mov     rbx, rdx
        mov     r12, rcx
        mov     qword [rbx + ExitKernel], 0
        mov     r13d, [plan]           ; rounded image bytes
        test    r13d, r13d
        jz      .bad
        cmp     r13d, 3 * Large - First
        ja      .bad
        cmp     dword [length], Header
        jb      .bad
        lea     rsi, [payload]
        lea     rdi, [plan + 8]
        mov     ecx, Header
        cld
        repe cmpsb
        jne     .bad
        ; The checked PE ends with one page each for .sbat and .reloc.
        lea     rax, [end_payload + 3 * Page - 1]
        and     rax, -Page
        mov     [rbx + ExitAppEnd], rax
        cmp     rax, Limit
        ja      .bad
        lea     rax, [efi_main]
        test    rax, Page - 1
        jnz     .bad
        mov     ecx, 1                 ; AllocateMaxAddress
        mov     edx, 2                 ; EfiLoaderData
        lea     r8, [r13 + Tables * Page]
        shr     r8, 12
        mov     [rbx + ExitPages], r8
        lea     r9, [rsp + 32]
        mov     qword [r9], Limit - 1
        call    [r12 + AllocatePages]
        test    rax, rax
        jnz     .return
        mov     r14, [rsp + 32]
        mov     [rbx + ExitKernel], r14
        cmp     r14, First
        jb      .reject
        test    r14, Page - 1
        jnz     .reject
        mov     eax, Limit - Tables * Page
        sub     rax, r13
        cmp     r14, rax
        ja      .reject
        lea     r15, [r14 + r13]       ; first page after the rounded image

        ; Check the entire returned run against every live loader object.
        lea     rdx, [r15 + Tables * Page]
        lea     rax, [efi_main - Page]
        cmp     rdx, rax
        jbe     .workspace
        cmp     r14, [rbx + ExitAppEnd]
        jb      .reject
.workspace:
        cmp     rdx, rbx
        jbe     .module
        lea     rax, [rbx + ExitTop]
        cmp     r14, rax
        jb      .reject
.module:
        cmp     rdx, [rbx + ExitInitrd]
        jbe     .clear
        mov     rax, [rbx + ExitInitrd + 8]
        shl     rax, 12
        add     rax, [rbx + ExitInitrd]
        cmp     r14, rax
        jb      .reject
.clear:
        mov     rdi, r14
        mov     rcx, r13
        xor     eax, eax
        cld
        rep stosb
        lea     r10, [Loads]
        mov     r11d, 4
.copy:
        mov     rsi, [r10 + 8]
        lea     rax, [payload]
        add     rsi, rax
        mov     rdi, [r10 + 24]
        lea     rdi, [r14 + rdi - First]
        mov     rcx, [r10 + 32]
        mov     r8, rsi
        mov     r9, rdi
        rep movsb
        mov     rsi, r8
        mov     rdi, r9
        mov     rcx, [r10 + 32]
        test    rcx, rcx               ; zero file bytes also match
        repe cmpsb
        jne     .reject
        mov     rcx, [r10 + 40]
        lea     rcx, [r9 + rcx + Page - 1]
        and     rcx, -Page
        sub     rcx, rdi
        xor     eax, eax
        repe scasb                     ; BSS, stack and page padding
        jne     .reject
        add     r10, 56
        dec     r11d
        jnz     .copy

        ; The unused map buffer is scratch until efi_exit. Build a template
        ; with final physical pointers, then check every word of the copy.
        lea     r13, [rbx + ExitMap]
        mov     rdi, r13
        mov     ecx, Tables * Page / 8
        rep stosq
        lea     rax, [r15 + Page + 3]
        mov     [r13 + 511 * 8], rax
        add     rax, Page
        mov     [r13 + Page + 510 * 8], rax
        lea     rdi, [r13 + 2 * Page]
        mov     ecx, 3
.high:
        add     rax, Page
        stosq
        dec     ecx
        jnz     .high
        lea     rdi, [r13 + 3 * Page + First / 512]
        mov     edx, First
        mov     rcx, r14
.leaf:
        lea     rax, [rcx + 1]         ; boot and instructions RX
        cmp     edx, [Loads + 2 * 56 + 24]
        jb      .emit
        bts     rax, 63                ; constants R, NX
        cmp     edx, [Loads + 3 * 56 + 24]
        jb      .emit
        or      rax, 2
.emit:
        stosq
        add     edx, Page
        add     rcx, Page
        cmp     rcx, r15
        jb      .leaf

        ; Split only leaves intersecting the image (at most four) or
        ; the EFI code (at most two). No low alias of the kernel.
        lea     rax, [r15 + 6 * Page + 3]
        mov     [r13], rax
        add     rax, Page
        mov     [r13 + 6 * Page], rax
        mov     r8d, 8 * Page
        lea     r9, [efi_main]
        lea     r10, [entry_pointer]   ; first byte of .data
        xor     edx, edx
        lea     r11, [r13 + 7 * Page]
.low:
        lea     ecx, [rdx + Large]
        cmp     rdx, r15
        jae     .app
        cmp     rcx, r14
        ja      .split
.app:
        cmp     rdx, r10
        jae     .whole
        cmp     rcx, r9
        ja      .split
.whole:
        lea     eax, [rdx + 83h]
        bts     rax, 63
        mov     [r11], rax
        mov     edx, ecx
        jmp     .next
.split:
        cmp     r8d, Tables * Page
        jae     .reject
        lea     rax, [r15 + r8 + 3]
        mov     [r11], rax
        lea     rdi, [r13 + r8]
        add     r8d, Page
.small:
        xor     eax, eax
        cmp     rdx, r14
        jb      .identity
        cmp     rdx, r15
        jb      .save
.identity:
        lea     eax, [rdx + 1]
        cmp     rdx, r9
        jb      .rw
        cmp     rdx, r10
        jb      .save
.rw:
        or      rax, 2
        bts     rax, 63
.save:
        stosq
        add     edx, Page
        cmp     edx, ecx
        jb      .small
.next:
        add     r11, 8
        cmp     edx, Limit
        jb      .low
        mov     rsi, r13
        mov     rdi, r15
        mov     ecx, Tables * Page / 8
        rep movsq
        mov     rsi, r13
        mov     rdi, r15
        mov     ecx, Tables * Page / 8
        repe cmpsq
        jne     .reject
        ; Independently check that the live high leaves cover the entire
        ; claim up to (but excluding) the first table page, in order.
        lea     rsi, [r15 + 3 * Page + First / 512]
        mov     rcx, r14
.frame:
        lodsq
        btr     rax, 63
        and     rax, -Page
        cmp     rax, rcx
        jne     .wrong_frame
        add     rcx, Page
        cmp     rcx, r15
        jb      .frame
        lea     rax, [efi_main - Page]
        mov     [rbx + ExitApp], rax
        mov     qword [rbx + ExitExtra], 0
        mov     [rbx + ExitRoot], r15
        mov     eax, [plan + 4]
        add     rax, r14
        mov     [rbx + ExitStack], rax
        xor     eax, eax
        jmp     .return
.wrong_frame:
        mov     r13, 8000000000000011h ; EFI_NO_MAPPING
        jmp     .release
.reject:
        mov     r13, 8000000000000001h ; EFI_LOAD_ERROR
.release:
        mov     rcx, r12
        mov     rdx, rbx
        call    efi_unstage
        test    rax, rax
        jnz     .return
        mov     rax, r13
        jmp     .return
.bad:
        mov     rax, 8000000000000001h
.return:
        add     rsp, 48
        pop     r15
        pop     r14
        pop     r13
        pop     r12
        pop     rdi
        pop     rsi
        pop     rbx
        ret

; Only before an exit attempt. Keep the original count even on a refusal.
efi_unstage:
        push    rbx
        sub     rsp, 32
        mov     rbx, rdx
        mov     rax, rcx
        mov     rcx, [rbx + ExitKernel]
        mov     rdx, [rbx + ExitPages]
        call    [rax + FreePages]
        test    rax, rax
        jnz     .return
        mov     [rbx + ExitKernel], rax
.return:
        add     rsp, 32
        pop     rbx
        ret

align 8
plan:   incbin "plan.bin"
