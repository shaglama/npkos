; Publish the live root for the host's independent inventory.
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6
test_sys6:
        mov     rax, cr3
        mov     [rel live_root], rax
        ret

        section .bss nobits alloc noexec write align=8
        global  live_root
live_root: resq 1
