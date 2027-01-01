; At each real REP, make the *kernel* operand fault. Only a trip
; through normal trap dispatch can supply a working replacement.
%include "layout.inc"
        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  floor_copy_in, floor_copy_out, floor_copy_fault
        global  test_sys6, test_trap
        extern  smap_in, smap_out, smap_entry, smap_sites, smap_end
        extern  smap_peek, smap_exchange
AC      equ     1 << 18
SMAP    equ     1 << 21
test_sys6:
        cmp     esi, 2
        je      selection
        cmp     esi, 3
        je      direct
        cmp     esi, 4
        je      check_ac
        cmp     esi, 5
        je      .peek
        cmp     esi, 6
        je      .exchange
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

; Build the synthetic frame here. All three test arguments are
; numbers (error code, operand, CR2), none is a pointer to storage.
.peek:  lea     rax, [rel smap_peek + 3]
        lea     rdi, [rel smap_peek + 5]
        jmp     .fault
.exchange:
        lea     rax, [rel smap_exchange + 4]
        lea     rdi, [rel smap_exchange + 8]
.fault: sub     rsp, FRAME_SIZE + 16
        mov     [rsp + FRAME_SIZE], rax         ; original instruction
        mov     [rsp + FRAME_SIZE + 8], rdi     ; matching access flag clear
        mov     [rsp + FRAME_RIP], rax
        mov     [rsp + FRAME_NUMBER], rdx
        mov     [rsp + FRAME_RDI], rcx
        mov     qword [rsp + FRAME_CS], 0x10
        mov     qword [rsp + FRAME_RCX], 0
        mov     qword [rsp + FRAME_RAX], 73
        mov     rdi, rsp
        mov     rsi, r8
        call    floor_copy_fault
        ; Only a recovered fault may change the saved RIP and RAX.
        cmp     rax, 1
        ja      .wrong
        mov     rdx, [rsp + FRAME_SIZE + rax*8]
        cmp     [rsp + FRAME_RIP], rdx
        jne     .wrong
        mov     edx, 73
        test    eax, eax
        jz      .saved
        mov     rdx, 0x100000000
.saved: cmp     [rsp + FRAME_RAX], rdx
        je      .return
.wrong: mov     eax, 2                          ; neither refusal nor recovery
.return:
        add     rsp, FRAME_SIZE + 16
        ret

; Check all six patch records and the running instructions, including
; the LOCK prefix. The exchange spans two adjacent patch words.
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
        lea     r8, [rel smap_peek]
        cmp     [rcx + 48], r8
        jne     bad
        lea     r9, [rel smap_exchange]
        cmp     [rcx + 64], r9
        jne     bad
        lea     rax, [r9 + 8]
        cmp     [rcx + 80], rax
        jne     bad
        or      rax, r8
        or      rax, rdi
        or      rax, rdx
        or      rax, rsi
        test    eax, 7                          ; every patch is a single aligned word
        jnz     bad
        add     rcx, 96
        lea     rax, [rel smap_end]
        cmp     rcx, rax
        jne     bad
        mov     rax, cr4
        test    eax, SMAP
        jz      .without
        cmp     dword [rdi], 0x0fca010f
        jne     bad
        mov     rax, 0xca010f078bcb010f       ; STAC, MOV EAX,[RDI], CLAC
        cmp     [r8], rax
        jne     bad
        mov     rax, 0x17b10ff0cb010f90       ; NOP, STAC, LOCK CMPXCHG [RDI],EDX
        cmp     [r9], rax
        jne     bad
        cmp     dword [r9 + 8], 0xc3ca010f   ; CLAC, RET
        jne     bad
        mov     rax, 0xca010fa4f3cb010f
        jmp     .both
.without:
        cmp     dword [rdi], 0xe9001f0f
        jne     bad
        mov     rax, 0x001f0f078b001f0f
        cmp     [r8], rax
        jne     bad
        mov     rax, 0x17b10ff0001f0f90
        cmp     [r9], rax
        jne     bad
        cmp     dword [r9 + 8], 0xc3001f0f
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
direct: cmp     qword [gs:CPU_PROGRAM_ROOT], 1
        jne     bad
        xor     r8d, r8d
        xor     edx, edx                        ; only program address zero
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
