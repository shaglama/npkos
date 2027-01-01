%include "tests/kernel/flush.inc"
        global  test_flush, test_sys6, test_trap
test_flush:     jmp     observe_flush
test_sys6:      jmp     flush_sys6
test_trap:      jmp     flush_trap
