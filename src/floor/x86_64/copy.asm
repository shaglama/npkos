; RDI destination, RSI source, RDX length. The nucleus has checked
; the program interval and borrowed the kernel slice for this call.
; All kernel entries establish forward direction. On a fault, REP
; leaves RCX counting the bytes still to transfer (Intel SDM 2, REP).
%include "layout.inc"
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  floor_copy_in, floor_copy_out, floor_copy_fault

floor_copy_in:
        mov     rcx, rdx
        cmp     qword [gs:CPU_PROGRAM_ROOT], 1
        jne     .done
.read:  rep movsb
.done:  mov     rax, rcx
        ret

floor_copy_out:
        mov     rcx, rdx
        cmp     qword [gs:CPU_PROGRAM_ROOT], 1
        jne     .done
.write: rep movsb
.done:  mov     rax, rcx
        ret

; RDI Frame, RSI captured CR2. A fault on the kernel operand must
; follow normal trap dispatch even at one of these instruction sites.
; Permit only supervisor data faults in the expected direction. The
; Present bit distinguishes a missing page from a protection failure.
floor_copy_fault:
        xor     eax, eax
        cmp     qword [rdi + FRAME_CS], 0x10
        jne     .out
        cmp     qword [rdi + FRAME_RCX], 0
        je      .out
        mov     rdx, 0x7ffffffff000
        cmp     rsi, rdx
        jae     .out
        mov     rcx, [rdi + FRAME_NUMBER]
        and     rcx, -2
        lea     rdx, [rel floor_copy_in.read]
        cmp     [rdi + FRAME_RIP], rdx
        jne     .write
        test    rcx, rcx
        jnz     .out
        cmp     [rdi + FRAME_RSI], rsi
        jne     .out
        lea     rdx, [rel floor_copy_in.done]
        jmp     .resume
.write: lea     rdx, [rel floor_copy_out.write]
        cmp     [rdi + FRAME_RIP], rdx
        jne     .out
        cmp     rcx, 2
        jne     .out
        cmp     [rdi + FRAME_RDI], rsi
        jne     .out
        lea     rdx, [rel floor_copy_out.done]
.resume:
        mov     [rdi + FRAME_RIP], rdx
        mov     eax, 1
.out:   ret
