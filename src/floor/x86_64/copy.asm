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

; RDI points to one aligned 32-bit program word. Successful results
; fit in EAX. Keep the fault value outside that range and positive
; since a negative door result would signal an unknown operation.
WORD_FAULT equ  0x100000000
        global  floor_outside_peek, floor_outside_exchange
        global  smap_peek, smap_exchange
floor_outside_peek:
        cmp     qword [gs:CPU_PROGRAM_ROOT], 1
        jne     word_refused
        align   8
smap_peek:
        db      0x0f, 0x1f, 0x00
.read:  mov     eax, [rdi]
.done:  db      0x0f, 0x1f, 0x00
        ret

; CMPXCHG leaves the observed word in EAX on both outcomes. Load
; the expected word through EAX to clear its upper half on a match.
floor_outside_exchange:
        cmp     qword [gs:CPU_PROGRAM_ROOT], 1
        jne     word_refused
        mov     eax, esi
        align   8
smap_exchange:
        nop                                     ; align .done for its own patch
        db      0x0f, 0x1f, 0x00
.swap:  lock cmpxchg [rdi], edx
.done:  db      0x0f, 0x1f, 0x00
        ret
        dd      0                               ; rest of the patch word

word_refused:
        mov     rax, WORD_FAULT
        ret

; RDI Frame, RSI captured CR2. A fault on the kernel operand must
; follow normal trap dispatch even at one of these instruction sites.
; Permit only supervisor data faults in the expected direction. The
; Present bit distinguishes a missing page from a protection failure.
floor_copy_fault:
        xor     eax, eax
        cmp     qword [rdi + FRAME_CS], 0x10
        jne     .out
        mov     rdx, 0x7ffffffff000
        cmp     rsi, rdx
        jae     .out
        mov     rcx, [rdi + FRAME_NUMBER]
        and     rcx, -2
        lea     rdx, [rel smap_in.read]
        cmp     [rdi + FRAME_RIP], rdx
        jne     .write
        cmp     qword [rdi + FRAME_RCX], 0
        je      .out
        test    rcx, rcx
        jnz     .out
        cmp     [rdi + FRAME_RSI], rsi
        jne     .out
        lea     rdx, [rel smap_in.done]
        jmp     .resume
.write: lea     rdx, [rel smap_out.write]
        cmp     [rdi + FRAME_RIP], rdx
        jne     .word
        cmp     qword [rdi + FRAME_RCX], 0
        je      .out
        cmp     rcx, 2
        jne     .out
        cmp     [rdi + FRAME_RDI], rsi
        jne     .out
        lea     rdx, [rel smap_out.done]
        jmp     .resume

; These accesses never straddle a page and have no repeat count.
; A fault must overwrite the saved accumulator, which could still
; contain the expected value. IRET resumes at the matching AC clear.
.word:  cmp     [rdi + FRAME_RDI], rsi
        jne     .out
        test    esi, 3
        jnz     .out
        cmp     qword [gs:CPU_PROGRAM_ROOT], 1
        jne     .out
        lea     rdx, [rel smap_peek.read]
        cmp     [rdi + FRAME_RIP], rdx
        jne     .swap
        test    rcx, rcx
        jnz     .out
        lea     rdx, [rel smap_peek.done]
        jmp     .refused
.swap:  lea     rdx, [rel smap_exchange.swap]
        cmp     [rdi + FRAME_RIP], rdx
        jne     .out
        ; QEMU TCG can fault on the read half of a missing word
        ; (code 0). Protection failures still require a write fault.
        cmp     qword [rdi + FRAME_NUMBER], 0
        je      .exchange_fault
        cmp     rcx, 2
        jne     .out
.exchange_fault:
        lea     rdx, [rel smap_exchange.done]
.refused:
        mov     rcx, WORD_FAULT
        mov     [rdi + FRAME_RAX], rcx
.resume:
        mov     [rdi + FRAME_RIP], rdx
        mov     eax, 1
.out:   ret

; IF is clear. PVH still has writable bootstrap mappings. A moved
; image already has the replacements in its read-only code pages.
; Each aligned store replaces a whole instruction sequence in one
; word, including the entry an NMI could reach. Serialize before
; enabling the protection or executing the new instructions.
        global  floor_prepare_smap
floor_prepare_smap:
        lea     rdi, [rel smap_sites]
        lea     rsi, [rel smap_end]
.next:  mov     rax, [rdi]
        mov     rdx, [rdi + 8]
        cmp     [rax], rdx
        je      .installed
        mov     [rax], rdx
.installed:
        add     rdi, 16
        cmp     rdi, rsi
        jb      .next
        push    rbx
        xor     eax, eax
        cpuid
        pop     rbx
        ret

; Each record holds a site address followed by all eight new bytes.
; Bracket each program access with STAC and CLAC. The four-byte
; locked operation needs two words, installed before program roots
; can run. Trap entry replaces its portable clear with CLAC and a nop.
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
        dq      smap_peek
        db      0x0f, 0x01, 0xcb, 0x8b, 0x07, 0x0f, 0x01, 0xca
        dq      smap_exchange
        db      0x90, 0x0f, 0x01, 0xcb, 0xf0, 0x0f, 0xb1, 0x17
        dq      smap_exchange.done
        db      0x0f, 0x01, 0xca, 0xc3, 0, 0, 0, 0
smap_end:
