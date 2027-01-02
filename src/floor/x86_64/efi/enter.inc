; RCX image, RDX services, R8 prepared module on the caller's stack.
; The original record owns the pages on any return. On success only
; its copy in the workspace survives.
efi_launch:
        push    rbx
        push    r12
        push    r13
        push    r14
        sub     rsp, 40
        mov     r12, rcx
        mov     r13, rdx
        mov     r14, r8
        ; The temporary root needs four levels, NX, and the ordinary
        ; x64 register state. Do not change firmware controls on return.
        mov     rax, cr4
        test    eax, 801000h           ; CET or LA57
        jnz     .unsupported
        mov     eax, 80000001h
        cpuid
        and     edx, 100800h           ; NX and SYSCALL
        cmp     edx, 100800h
        jne     .unsupported
        mov     eax, 1
        cpuid
        and     edx, 3002000h          ; FXSR, SSE, PGE
        cmp     edx, 3002000h
        jne     .unsupported
        mov     rcx, r13
        call    efi_workspace
        test    rax, rax
        jz      .no_room
        mov     rbx, rax
        xor     ecx, ecx
.copy:  mov     rax, [r14 + rcx]
        mov     [rbx + ExitInitrd + rcx], rax
        add     ecx, 8
        cmp     ecx, 32
        jb      .copy
        mov     rcx, r13
        mov     rdx, rbx
        call    efi_stage
        test    rax, rax
        jnz     .free
        mov     rcx, r12
        mov     rdx, r13
        mov     r8, rbx
        lea     r9, [efi_enter]
        call    efi_exit
        mov     r14, rax
        mov     rcx, r13
        mov     rdx, rbx
        call    efi_unstage
        test    rax, rax
        jnz     .free
        mov     rax, r14
.free:  mov     r14, rax
        mov     rcx, rbx
        mov     edx, ExitTop / 4096
        call    [r13 + FreePages]
        test    rax, rax
        jnz     .return
        mov     rax, r14
        jmp     .return
.unsupported:
        mov     rax, 8000000000000003h
        jmp     .return
.no_room:
        mov     rax, 8000000000000009h
.return:
        add     rsp, 40
        pop     r14
        pop     r13
        pop     r12
        pop     rbx
        ret

; The checked headers follow the image size and stack offset in plan.bin.
EntryOffset equ 8 + 344
SitesOffset equ EntryOffset + 4
SitesEnd    equ SitesOffset + 4

; No firmware call or return from here, even on a partial shutdown.
; Install the kernel's aligned SMAP words before the first executable
; mapping. The patch list and addresses belong to the checked ELF.
global efi_enter
efi_enter:
        test    rdx, rdx
        jnz     .halt
        mov     rsi, rcx
        mov     r8, [rsi + ExitKernel]
        mov     r9, 0ffffffff80100000h
        xor     eax, eax
        cpuid
        cmp     eax, 7
        jb      .switch
        mov     eax, 7
        xor     ecx, ecx
        cpuid
        test    ebx, 1 << 20
        jz      .switch
        mov     edi, [plan + SitesOffset]
        mov     r10d, [plan + SitesEnd]
.patch: mov     rax, [r8 + rdi]
        test    al, 7
        jnz     .halt
        cmp     rax, [Loads + 56 + 16]
        jb      .halt
        cmp     rax, [Loads + 112 + 16]
        jae     .halt
        sub     rax, r9
        mov     rdx, [r8 + rdi + 8]
        mov     [r8 + rax], rdx
        add     edi, 16
        cmp     edi, r10d
        jb      .patch
.switch:
        mov     ecx, 0c0000080h
        rdmsr
        or      eax, 801h              ; NXE and SCE
        wrmsr
        mov     rax, cr0
        and     rax, -13               ; EM and TS clear
        or      rax, 50032h            ; AM, WP, NE, ET and MP
        mov     cr0, rax
        mov     eax, 620h              ; PAE and SSE, flush any globals
        mov     cr4, rax
        mov     eax, [plan + EntryOffset]
        add     rax, r9
        mov     rdx, [rsi + ExitRoot]
        mov     cr3, rdx
        mov     edx, 6a0h              ; restore PGE in the private root
        mov     cr4, rdx
        jmp     rax
.halt:  cli
        hlt
        jmp     .halt
