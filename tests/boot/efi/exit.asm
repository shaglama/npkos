; Only the probe substitutes services. Its handle is the workspace base.
; Keep the real handle in scratch storage on the workspace's first page.
bits 64
default rel
global probe
extern efi_prepare, efi_workspace, efi_exit
%include "exit_layout.inc"

Status    equ 128
Base      equ 136
Injected  equ 144
Submitted equ 152
Returned  equ 160
Maps      equ 168
Exits     equ 176
Mode      equ 184
Image     equ 192
Services  equ 200
Proxy     equ 208

section .text
probe:
        sub     rsp, 40
        mov     r12, rcx
        mov     r13, rdx
        mov     rcx, [rdx + 96]
        call    efi_workspace
        test    rax, rax
        jz      failed
        mov     rbx, rax
        mov     [rbx + Image], r12
        mov     rax, [r13 + 96]
        mov     [rbx + Services], rax
        mov     rcx, r12
        mov     rdx, r13
        lea     r8, [rbx + ExitInitrd]
        call    efi_prepare
        test    rax, rax
        jnz     failed
        mov     qword [rbx + Mode], EXIT_MODE
        lea     rdi, [rbx + Proxy]
        lea     rax, [failed]          ; any other service fails the test
        mov     ecx, 48
        cld
        rep stosq
again:
        lea     rax, [read_map]
        mov     [rbx + Proxy + GetMemoryMap], rax
        lea     rax, [submit]
        mov     [rbx + Proxy + ExitBootServices], rax
        mov     [rbx + Base], rbx
        xor     eax, eax
        mov     [rbx + Injected], rax
        mov     [rbx + Submitted], rax
        mov     [rbx + Returned], rax
        mov     [rbx + Maps], rax
        mov     [rbx + Exits], rax
        mov     rcx, rbx
        lea     rdx, [rbx + Proxy]
        mov     r8, rbx
        lea     r9, [after]
        call    efi_exit
        mov     qword [rbx + Returned], 1
        mov     rdx, rax
        jmp     report

after:
        pushfq
        pop     rax
        test    eax, 600h               ; IF and DF clear
        jnz     failed
        mov     rbx, rcx
        lea     rax, [rbx + ExitTop - 40]
        cmp     rax, rsp
        jne     failed
report:
        mov     [rbx + Status], rdx
        mov     dx, 0e9h
        cld
        lea     rsi, [rbx + Status]
        mov     ecx, 56
        rep outsb
        mov     rsi, rbx
        mov     ecx, 56
        rep outsb
%if EXIT_MODE = 2
        ; No real exit in this group. Discard the previous test stack.
        inc     qword [rbx + Mode]
        cmp     qword [rbx + Mode], 15
        ja      passed
        lea     rsp, [rbx + ExitTop - 32]
        jmp     again
%else
        cmp     qword [rbx + Status], 0
        jne     failed
        mov     ecx, 32                ; RSI points to the initramfs record
        rep outsb
        mov     rsi, [rbx + ExitInitrd]
        mov     rcx, [rbx + ExitInitrd + 24]
        cmp     rcx, 8192
        ja      failed
        rep outsb
        lea     rsi, [rbx + ExitMap]
        mov     rcx, [rbx + ExitSize]
        cmp     rcx, ExitLimit
        ja      failed
        rep outsb
%endif
passed:
        xor     eax, eax
        jmp     stop
failed:
        mov     eax, 1
stop:
        mov     dx, 501h
        out     dx, eax
        cli
        hlt
        jmp     stop

; Record actual calls independently of the counters in the loader.
read_map:
        lea     r11, [rdx - ExitMap]
        inc     qword [r11 + Maps]
%if EXIT_MODE = 2
        mov     r10, [r11 + Mode]
        cmp     r10d, 14
        jae     .ceiling
        cmp     r10d, 8
        je      .grow
        cmp     qword [r11 + Maps], 1
        je      .row
        cmp     r10d, 4
        je      .refresh
        cmp     r10d, 5
        je      .over
        cmp     r10d, 6
        je      .small
        cmp     r10d, 7
        je      device_error
.row:
        mov     qword [r8], 37
        mov     qword [rcx], 48
        mov     qword [r9], 48
        mov     rax, [rsp + 40]
        mov     dword [rax], 1
        cmp     r10d, 9
        jne     .length
        mov     qword [r9], 24
.length:
        cmp     r10d, 10
        jne     .version
        dec     qword [rcx]
.version:
        cmp     r10d, 11
        jne     .large
        mov     dword [rax], 2
.large:
        cmp     r10d, 12
        jne     .empty
        mov     qword [rcx], 4320      ; larger than the initial offer
.empty:
        cmp     r10d, 13
        jne     .ok
        mov     qword [rcx], 0
.ok:
        xor     eax, eax
        ret
.ceiling:
        cmp     qword [r11 + Maps], 1
        jne     .full
        mov     qword [rcx], ExitLimit
        jmp     .small
.full:
        cmp     qword [rcx], ExitLimit
        jne     failed
        mov     qword [r8], -1
        mov     rax, [rsp + 40]
        mov     dword [rax], 1
        mov     qword [r9], 128
        cmp     r10d, 15
        je      .ok                    ; 1024 rows at the byte limit
        mov     qword [r9], 64
        mov     qword [rcx], 1025 * 64
        jmp     .ok
.refresh:
        cmp     qword [r11 + Maps], 2
        je      .need
        cmp     qword [rcx], 12288     ; room beyond the minimum
        jne     failed
        mov     qword [rcx], 8192
        mov     qword [r9], 64
        mov     qword [r8], 0          ; opaque key, including zero
        mov     rax, [rsp + 40]
        mov     dword [rax], 1
        jmp     .ok
.need:
        mov     qword [rcx], 8192
        jmp     .small
.over:
        mov     qword [rcx], ExitLimit + 1
        jmp     .small
.grow:
        inc     qword [rcx]
.small:
        mov     rax, 8000000000000005h
        ret
%else
        mov     rax, [r11 + Services]
        jmp     [rax + GetMemoryMap]
%endif

submit:
        mov     rax, [rcx + ExitSize]
        or      rax, [rcx + ExitStride]
        or      rax, [rcx + ExitVersion]
        or      rax, [rcx + ExitKey]
        jnz     failed                 ; no publication before success
        inc     qword [rcx + Exits]
        mov     [rcx + Submitted], rdx
%if EXIT_MODE = 2
        cmp     qword [rcx + Mode], 3
        je      device_error
        cmp     qword [rcx + Mode], 15
        je      accepted
        cmp     qword [rcx + Mode], 4
        jne     .reject
        cmp     qword [rcx + Maps], 3
        jne     .reject
        jmp     accepted
.reject:
        mov     rax, 8000000000000002h
        ret
device_error:
        mov     rax, 8000000000000007h
        ret
%else
%if EXIT_MODE = 1
        cmp     qword [rcx + Exits], 1
        jne     .retry
        ; Change the real map exactly once between its capture and exit.
        sub     rsp, 40
        mov     [rsp + 32], rcx
        mov     rax, [rcx + Services]
        lea     r9, [rcx + Injected]
        xor     ecx, ecx
        mov     edx, 2
        mov     r8d, 1
        call    [rax + 40]
        test    rax, rax
        jnz     failed
        mov     rcx, [rsp + 32]
        add     rsp, 40
        mov     rdx, [rcx + Submitted]
        jmp     .exit
.retry:
        cmp     rdx, [rcx + ExitFirst]
        jne     .exit
        lea     rsi, [stale]
        mov     ecx, 5
        mov     dx, 0e9h
        rep outsb
        mov     eax, 4
        jmp     stop
%endif
.exit:
        sub     rsp, 40
        mov     [rsp + 32], rcx
        mov     rax, [rcx + Services]
        mov     rcx, [rcx + Image]
        call    [rax + ExitBootServices]
        mov     rcx, [rsp + 32]
        add     rsp, 40
        test    rax, rax
        jz      accepted
        ret
stale:  db "stale"
%endif

accepted:
        ; Trap either service if the loader calls it after a successful exit.
        lea     rax, [failed]
        mov     [rcx + Proxy + GetMemoryMap], rax
        mov     [rcx + Proxy + ExitBootServices], rax
        xor     eax, eax
        ret
