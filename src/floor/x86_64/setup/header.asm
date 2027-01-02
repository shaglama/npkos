; x86 boot protocol 2.12. A loader enters at the start of sector two.
bits 16
        cli
        hlt
        jmp     short $ - 1
times 0x1f1 - ($ - $$) db 0
        db      3                       ; setup sectors after the boot sector
        dw      0
        dd      PARAGRAPHS
        dw      0, 0xffff, 0, 0xaa55
        jmp     short real_start
        db      'HdrS'
        dw      0x20c
        dd      0
        dw      0, 0
        db      0, 1                    ; load high
        dw      0
        dd      0x100000
times 0x22c - ($ - $$) db 0
        dd      0x37ffffff, 4096        ; last initrd byte, alignment
        db      0, 0                    ; fixed physical address
        dw      1                       ; only XLF_KERNEL_64
        dd      2048                    ; excluding the terminator
times 0x258 - ($ - $$) db 0
        dq      0x100000
        dd      INIT_BYTES, 0
%include "real.asm"
