        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6
test_sys6:
%include "tests/kernel/free_heads.inc"
