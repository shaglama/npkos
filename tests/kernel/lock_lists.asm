%include "layout.inc"
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6, test_trap
        extern  npk.list_probe.inspect

; Keep both expected addresses in the saved RDX and RCX. The
; Nitpick handler writes its verdict into the saved RAX.
test_sys6:
        xor     eax, eax
        cmp     esi, 3
        je      .outer
        cmp     esi, 4
        je      .nested
        cmp     esi, 5
        je      .nmi
        cmp     esi, 6
        je      .exception
        cmp     esi, 7
        jne     .heads
        int     242
        ret
.outer: int     240
        ret
.nested:
        int     241
        ret
.nmi:   int     2
        ret
.exception:
        int3
        ret
.heads:
%include "tests/kernel/free_heads.inc"

        section .text progbits alloc exec nowrite align=16
test_trap:
        cmp     esi, 2
        je      .probe
        cmp     esi, 3
        je      .probe
        cmp     esi, 240
        jb      .bad
        cmp     esi, 242
        ja      .bad
.probe: push    rbp
        call    npk.list_probe.inspect
        pop     rbp
        mov     eax, 1
        ret
.bad:   xor     eax, eax
        ret

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
