; Intel SDM 3A 13.12.4 and 13.11.8. Only the boot CPU is running.
; Interrupts are off, PGE is set and PCIDE is clear. Stay in registers
; from entering no-fill mode until normal caching is restored.
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  floor_install_pat
floor_install_pat:
        mov     rax, rdi
        mov     rdx, rdi
        shr     rdx, 32
        mov     ecx, 0x277
        mov     r8, cr0
        mov     r9, cr4
        mov     r10, cr3
        mov     r11, r8
        bts     r11, 30                         ; CD
        btr     r11, 29                         ; NW
        mov     cr0, r11
        wbinvd
        mov     r11, r9
        btr     r11, 7                          ; PGE, including global translations
        mov     cr4, r11
        mov     cr3, r10
        wrmsr
        wbinvd
        mov     cr3, r10
        mov     cr0, r8
        mov     cr4, r9
        ret

        section .note.GNU-stack progbits noalloc noexec nowrite
