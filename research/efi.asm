; OVMF experiment only. No OS, disks to keep or return to firmware.
; UEFI 2.11 sections 2.3.4, 4.3, 4.4, 7.2 and 7.4.6.
bits 64
default rel
global probe

BootServices      equ 96
AllocatePages     equ 40
GetMemoryMap      equ 56
ExitBootServices  equ 232
capacity          equ 65536

section .text
probe:
        sub     rsp, 40                 ; x64 home space and fifth argument
        mov     r12, rcx
        mov     r13, [rdx + BootServices]
        lea     rax, [probe]
        cmp     [report], rax           ; one absolute DIR64 fixup
        jne     .failed
.map:
        mov     qword [length], capacity
        lea     rcx, [length]
        lea     rdx, [descriptors]
        lea     r8, [key]
        lea     r9, [stride]
        lea     rax, [version]
        mov     [rsp + 32], rax
        call    [r13 + GetMemoryMap]
        test    rax, rax
        jnz     .failed
        cmp     qword [length], capacity
        ja      .failed
        cmp     qword [attempts], 0
        jne     .exit
        mov     rax, [key]
        mov     [first], rax
%ifdef CHANGE_MAP
        xor     ecx, ecx                ; AllocateAnyPages
        mov     edx, 2                  ; EfiLoaderData
        mov     r8d, 1
        lea     r9, [page]
        call    [r13 + AllocatePages]
        test    rax, rax
        jnz     .failed
%endif
.exit:
        inc     qword [attempts]
        mov     rcx, r12
%ifdef REUSE_KEY
        mov     rdx, [first]            ; fault: never submit the replacement key
%else
        mov     rdx, [key]
%endif
        call    [r13 + ExitBootServices]
        test    rax, rax
        jz      .send
        mov     rdx, 8000000000000002h ; EFI_INVALID_PARAMETER
        cmp     rax, rdx
        jne     .failed
        cmp     qword [attempts], 4
        jb      .map                    ; only memory services after the first exit
        mov     eax, 2                  ; distinct from an unrelated firmware error
        jmp     .stop
.failed:
        mov     eax, 1
        jmp     .stop
.send:
        cli
        cld
        lea     rsi, [report]
        mov     rcx, [length]
        add     rcx, descriptors - report
        mov     dx, 0e9h
        rep outsb
        xor     eax, eax
.stop:
        mov     dx, 501h
        out     dx, eax
        cli
.halt:
        hlt
        jmp     .halt

section .data
report:         dq probe
attempts:       dq 0
first:          dq 0
key:            dq 0
page:           dq 0
length:         dq 0
stride:         dq 0
version:        dq 0
descriptors:    times capacity db 0
