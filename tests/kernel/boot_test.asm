; Leave the high kernel mapping intact and discard the loader's low
; alias before the first read in main. The bootstrap has no global leaves.
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6
test_sys6:
        mov     rdx, cr3
        xor     eax, eax
        test    qword [rdx], 1
        jz      .done
        mov     qword [rdx], 0
        mov     cr3, rdx
        mov     eax, 1
.done:
        ret
