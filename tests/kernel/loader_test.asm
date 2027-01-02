; Give the last load both file bytes and zero fill. The second test
; removes these file bytes from the module's last program header.
        section .data progbits alloc noexec write align=8
        dq      0x73551ecab123908a
