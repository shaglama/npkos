TSS_RSP0        equ     4                       ; Intel SDM 3A, 64-bit TSS
RESERVE         equ     8 * 1024                ; below the limit word, for code without a stack check
INTERRUPT_STACK equ     32 * 1024               ; includes the reserve
FAULT_STACK     equ     16 * 1024
STACK_HEADER    equ     16                      ; processor address, then stack limit
