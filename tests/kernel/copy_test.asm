; At each real REP, make the *kernel* operand fault. Only a trip
; through normal trap dispatch can supply a working replacement.
%include "layout.inc"
        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  floor_copy_in, floor_copy_out
        global  test_sys6, test_trap
        extern  smap_in, smap_out, smap_entry, smap_sites, smap_end
AC      equ     1 << 18
SMAP    equ     1 << 21
test_sys6:
        cmp     esi, 2
        je      selection
        cmp     esi, 3
        je      direct
        cmp     esi, 4
        je      check_ac
        sub     rsp, 8
        mov     edx, 1
        test    esi, esi
        jnz     .write
        mov     rdi, -4096
        xor     esi, esi
        call    floor_copy_in
.read_back:
        jmp     .check
.write: xor     edi, edi
        mov     rsi, -4096
        call    floor_copy_out
.write_back:
.check: add     rsp, 8
        test    rax, rax
        sete    al
        movzx   eax, al
        ret

; Check all three patch records and the running instructions. Each
; copy word contains both flag sites with REP MOVSB between them.
selection:
        lea     rcx, [rel smap_sites]
        lea     rdx, [rel smap_in]
        cmp     [rcx], rdx
        jne     bad
        lea     rsi, [rel smap_out]
        cmp     [rcx + 16], rsi
        jne     bad
        lea     rdi, [rel smap_entry]
        cmp     [rcx + 32], rdi
        jne     bad
        mov     rax, rdi
        or      rax, rdx
        or      rax, rsi
        test    eax, 7                          ; every patch is a single aligned word
        jnz     bad
        add     rcx, 48
        lea     rax, [rel smap_end]
        cmp     rcx, rax
        jne     bad
        mov     rax, cr4
        test    eax, SMAP
        jz      .without
        cmp     dword [rdi], 0x0fca010f
        jne     bad
        mov     rax, 0xca010fa4f3cb010f
        jmp     .both
.without:
        cmp     dword [rdi], 0xe9001f0f
        jne     bad
        mov     rax, 0x001f0fa4f3001f0f
.both:  cmp     [rdx], rax
        jne     bad
        cmp     [rsi], rax
        jne     bad

        ; Even without hardware SMAP a caller can enter with AC set.
        pushfq
        or      dword [rsp], AC
        popfq
        int3
.return:
        pushfq
        pop     rax
        pushfq
        and     dword [rsp], ~AC
        popfq
        test    eax, AC
        jz      bad
        jmp     good

; A copy must return with AC clear even for an inaccessible first
; byte. Clear it after sampling to isolate a failure from later cases.
check_ac:
        pushfq
        pop     rax
        test    eax, AC
        jz      good
        pushfq
        and     dword [rsp], ~AC
        popfq
bad:    xor     eax, eax
        ret
good:   mov     eax, 1
        ret

; The page is present and writable. Count the precise protection
; faults, or require both accesses to succeed when SMAP is off.
direct: xor     r8d, r8d
.read:  mov     rax, [rdx]
.write: mov     [rdx], rcx
.done:  mov     rax, cr4
        test    eax, SMAP
        jz      .without
        cmp     r8d, 2
        jne     bad
        jmp     good
.without:
        test    r8d, r8d
        jnz     bad
        jmp     good

test_trap:
        pushfq
        pop     rcx
        xor     eax, eax
        test    ecx, AC
        jnz     .out
        cmp     esi, 3
        jne     .page
        lea     rdx, [rel selection.return]
        cmp     [rdi + FRAME_RIP], rdx
        jne     .out
        test    dword [rdi + FRAME_FLAGS], AC
        jnz     .ok
        ret
.page:  cmp     esi, 14
        jne     .out
        mov     rdx, cr2
        test    rdx, rdx
        jz      .direct
        cmp     rdx, -4096
        jne     .out
        cmp     qword [rdi + FRAME_RCX], 1
        jne     .out
        mov     rcx, [rdi + FRAME_RSP]
        lea     rdx, [rel test_sys6.read_back]
        cmp     [rcx], rdx
        jne     .write
        cmp     qword [rdi + FRAME_NUMBER], 2
        jne     .out
        cmp     qword [rdi + FRAME_RDI], -4096
        jne     .out
        lea     rdx, [rel replacement]
        mov     [rdi + FRAME_RDI], rdx
        jmp     .ok
.write: lea     rdx, [rel test_sys6.write_back]
        cmp     [rcx], rdx
        jne     .out
        cmp     qword [rdi + FRAME_NUMBER], 0
        jne     .out
        cmp     qword [rdi + FRAME_RSI], -4096
        jne     .out
        lea     rdx, [rel replacement]
        mov     [rdi + FRAME_RSI], rdx
        jmp     .ok
.direct:
        lea     rdx, [rel direct.read]
        lea     rcx, [rel direct.write]
        cmp     qword [rdi + FRAME_NUMBER], 1
        je      .site
        cmp     qword [rdi + FRAME_NUMBER], 3
        jne     .out
        mov     rdx, rcx
        lea     rcx, [rel direct.done]
.site:  cmp     [rdi + FRAME_RIP], rdx
        jne     .out
        mov     [rdi + FRAME_RIP], rcx
        inc     qword [rdi + FRAME_R8]
.ok:    mov     eax, 1
.out:   ret

        section .bss nobits alloc noexec write align=8
replacement:    resb    1
