; SeaBIOS boots this sector. Read the setup, command and test inputs
; from disk after POST. QEMU loads the high payload and module.
bits 16
org 0x7c00
Setup   equ 0x5000
Replies equ 0x6000
        cli
        cld
        jmp     0:start
start:
        xor     ax, ax
        mov     ds, ax
        mov     ss, ax
        mov     sp, 0x7c00
        mov     si, inputs
        push    dx
        mov     ah, 0x42
        int     0x13
        pop     dx
        jc      bad
        mov     si, script
        mov     ah, 0x42
        int     0x13
        jc      bad
        cli
        xor     ax, ax
        mov     word [0x10 * 4], screen
        mov     word [0x10 * 4 + 2], ax
        mov     ax, Replies
        mov     es, ax
        mov     bl, [es:1]
        cmp     byte [es:0], 0
        je      .ready
        mov     word [0x15 * 4], memory
        mov     word [0x15 * 4 + 2], 0
.ready:
        mov     ax, Setup
        mov     ds, ax
        mov     es, ax
        mov     ss, ax
        mov     sp, 0x8000
        mov     fs, ax
        mov     gs, ax
        cmp     dword [0x202], 0x53726448
        jne     bad
        mov     byte [0x210], 0xff
        or      byte [0x211], 0x80
        mov     word [0x224], 0x7e00
        mov     dword [0x228], 0x58000
        mov     dword [0x218], 0x901fff
        mov     dword [0x21c], MODULE_BYTES
        cmp     bl, 1
        jne     .line
        mov     word [0x224], 0x3dff
.line:  cmp     bl, 2
        jne     .module
        mov     dword [0x228], 0x53fff
.module:
        cmp     bl, 3
        jne     .gate
        mov     dword [0x218], 0x51000
.gate:
        ; A20 has to work even if the loader leaves it off.
        in      al, 0x92
        and     al, 0xfc
        out     0x92, al
        jmp     Setup + 0x20:0

; Check the complete continuation and reply buffer. Each 40-byte script
; row gives the expected EBX, next EBX, signature, length and descriptor.
memory:
        cmp     eax, 0xe820
        jne     bad
        cmp     edx, 0x534d4150
        jne     bad
        cmp     ecx, 24
        jne     bad
        push    ds
        push    si
        push    di
        mov     ax, Replies
        mov     ds, ax
        mov     si, [2]
        cmp     si, [4]
        jae     bad
        add     word [2], 40
        cmp     ebx, [si]
        jne     bad
        mov     ebx, [si + 4]
        mov     eax, [si + 8]
        add     si, 16
        mov     cx, 12
        cld
        rep movsw
        mov     ecx, [si - 28]
        pop     di
        pop     si
        pop     ds
        test    eax, eax
        jz      .carry
        clc
        retf    2
.carry: stc
        retf    2

; Observe the teletype before the firmware failure halt.
screen:
        cmp     ah, 0x0e
        jne     bad
        out     0xe9, al
        cmp     al, 10
        je      .end
        iret
.end:   mov     al, 4
        jmp     done
bad:    mov     al, 5
done:   mov     dx, 0x501
        out     dx, al
        hlt
align 4
inputs: dw      16, 65, 0, Setup
        dq      1
script: dw      16, 11, 0, Replies
        dq      66
times 510 - ($ - $$) db 0
        dw      0xaa55
