; TCG versions disagree on the resume flag and on CR2 after a non-canonical
; access. Sample the CPU frame and CR2 independently of the reporter, before
; switching stacks. QEMU's debug port is separate from the serial console.
        global  test_trap
test_trap:
        mov     rax, [rdi + 144]                ; hardware RFLAGS slot
        call    debug_word
        mov     rax, cr2
        call    debug_word
        xor     eax, eax                        ; leave the exception unhandled
        ret

debug_word:
        mov     ecx, 8
.byte:  out     0xe9, al
        shr     rax, 8
        dec     ecx
        jnz     .byte
        ret
