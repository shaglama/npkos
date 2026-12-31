; No test_trap in this kernel. An unhandled exception must reach failsafe.
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6
test_sys6:
        test    esi, esi
        jz      .fault
        mov     rsp, 0x60000000                 ; beyond the first GiB, even for the frame
.fault: ud2

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
