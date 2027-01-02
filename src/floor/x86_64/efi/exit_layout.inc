; First page of the allocation, followed by a map buffer and stack.
; Publish the first four words only on successful ExitBootServices.
ExitSize        equ 0
ExitStride      equ 8
ExitVersion     equ 16
ExitKey         equ 24
ExitFirst       equ 32
ExitReads       equ 40
ExitAttempts    equ 48
ExitInitrd      equ 56
ExitKernel      equ 88
ExitPages       equ 96
ExitRoot        equ 104
ExitStack       equ 112
ExitAppEnd      equ 120
ExitApp         equ 128
ExitSubmitted   equ 136
ExitExtra       equ 144                 ; optional live loader page
ExitMap         equ 4096
ExitLimit       equ 131072
ExitTop         equ ExitMap + ExitLimit + 65536

GetMemoryMap     equ 56
ExitBootServices equ 232
