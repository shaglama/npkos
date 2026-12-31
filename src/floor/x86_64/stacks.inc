RESERVE         equ     8 * 1024                ; below the limit word, for code without a stack check
FAULT_STACK     equ     16 * 1024
STACK_HEADER    equ     16                      ; processor address, then stack limit
