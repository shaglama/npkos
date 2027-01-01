; At each real REP, make the *kernel* operand fault. Only a trip
; through normal trap dispatch can supply a working replacement.
%include "layout.inc"
        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  floor_copy_in, floor_copy_out
        global  test_sys6, test_trap
test_sys6:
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

test_trap:
        xor     eax, eax
        cmp     esi, 14
        jne     .out
        mov     rdx, cr2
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
.ok:    mov     eax, 1
.out:   ret

        section .bss nobits alloc noexec write align=8
replacement:    resb    1
