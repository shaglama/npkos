; RDI destination, RSI source, RDX length. The nucleus has checked
; the program interval and borrowed the kernel slice for this call.
; All kernel entries establish forward direction. On a fault, REP
; leaves RCX counting the bytes still to transfer (Intel SDM 2, REP).
%include "layout.inc"
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  floor_copy_in, floor_copy_out, floor_copy_fault

        global  smap_in, smap_out
floor_copy_in:
        mov     rcx, rdx
        cmp     qword [gs:CPU_PROGRAM_ROOT], 1
        jne     smap_in.done
        align   8
smap_in:
        db      0x0f, 0x1f, 0x00
.read:  rep movsb
.done:  db      0x0f, 0x1f, 0x00
        mov     rax, rcx
        ret

floor_copy_out:
        mov     rcx, rdx
        cmp     qword [gs:CPU_PROGRAM_ROOT], 1
        jne     smap_out.done
        align   8
smap_out:
        db      0x0f, 0x1f, 0x00
.write: rep movsb
.done:  db      0x0f, 0x1f, 0x00
        mov     rax, rcx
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
        lea     rdx, [rel smap_in.read]
        cmp     [rdi + FRAME_RIP], rdx
        jne     .write
        test    rcx, rcx
        jnz     .out
        cmp     [rdi + FRAME_RSI], rsi
        jne     .out
        lea     rdx, [rel smap_in.done]
        jmp     .resume
.write: lea     rdx, [rel smap_out.write]
        cmp     [rdi + FRAME_RIP], rdx
        jne     .out
        cmp     rcx, 2
        jne     .out
        cmp     [rdi + FRAME_RDI], rsi
        jne     .out
        lea     rdx, [rel smap_out.done]
.resume:
        mov     [rdi + FRAME_RIP], rdx
        mov     eax, 1
.out:   ret

; The boot CPU still has writable bootstrap mappings and IF clear.
; Each aligned store replaces a whole instruction sequence in one
; word, including the entry an NMI could reach. Serialize before
; enabling the protection or executing the new instructions.
        global  floor_prepare_smap
floor_prepare_smap:
        lea     rdi, [rel smap_sites]
        lea     rsi, [rel smap_end]
.next:  mov     rax, [rdi]
        mov     rdx, [rdi + 8]
        mov     [rax], rdx
        add     rdi, 16
        cmp     rdi, rsi
        jb      .next
        push    rbx
        xor     eax, eax
        cpuid
        pop     rbx
        ret

; Each record holds a site address followed by all eight new bytes.
; STAC, REP MOVSB, CLAC for a copy. CLAC and a five-byte nop replace
; the trap entry's nop and branch to the portable flag clear.
        section .rodata progbits alloc noexec nowrite align=8
        extern  smap_entry
        global  smap_sites, smap_end
smap_sites:
        dq      smap_in
        db      0x0f, 0x01, 0xcb, 0xf3, 0xa4, 0x0f, 0x01, 0xca
        dq      smap_out
        db      0x0f, 0x01, 0xcb, 0xf3, 0xa4, 0x0f, 0x01, 0xca
        dq      smap_entry
        db      0x0f, 0x01, 0xca, 0x0f, 0x1f, 0x44, 0x00, 0x00
smap_end:
