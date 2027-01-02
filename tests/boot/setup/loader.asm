; Standalone Q35 test ROM. QEMU supplies the complete file at File,
; command at Line, and initramfs at Module. No firmware or PVH handoff.
bits 16
org 0xf0000
File    equ 0x1000000
Line    equ 0x800ff8
Module  equ 0x901fff
Node    equ 0x700ff8
Base    equ 0x100000
Root    equ 0x10000

reset:
        cli
        cld
        in      al, 0x92
        or      al, 2
        out     0x92, al
        mov     ax, cs
        mov     ds, ax
        lgdt    [descriptor - $$]
        mov     eax, cr0
        or      eax, 1
        mov     cr0, eax
        jmp     dword 0x10:protected

align 8
gdt:    dq      0, 0
        dq      0x00cf9b000000ffff, 0x00cf93000000ffff
        dq      0x00af9b000000ffff
descriptor:
        dw      descriptor - gdt - 1
        dd      gdt

bits 32
protected:
        mov     ax, 0x18
        mov     ds, ax
        mov     es, ax
        mov     ss, ax
        mov     esp, 0x7000
%ifdef REPLAY_PAGE
        ; QEMU placed the GRUB inputs and flat payload at their captured
        ; addresses. Pass the page as supplied, including its boot_flag.
Page    equ REPLAY_PAGE
%else
Page    equ 0x8000
        xor     eax, eax
        mov     edi, Page
        mov     ecx, 1024
        rep stosd
        mov     esi, File + 0x1f1
        mov     edi, Page + 0x1f1
        movzx   ecx, byte [File + 0x201]
        add     ecx, 0x202 - 0x1f1
        rep movsb
        mov     byte [Page + 0x210], 0xff
        mov     dword [Page + 0x228], Line
        mov     dword [Page + 0x218], Module
        mov     dword [Page + 0x21c], MODULE_BYTES
        ; An E820 extension both crosses a page and carves a hole in RAM.
        mov     dword [Page + 0x250], Node
        mov     edi, Node
        xor     eax, eax
        mov     ecx, 9
        rep stosd
%if CYCLE
        mov     dword [Node], Node
%endif
        mov     dword [Node + 8], 1
        mov     dword [Node + 12], 20
        mov     dword [Node + 16], 0x600000
        mov     dword [Node + 24], 4096
        mov     dword [Node + 32], 2
        mov     byte [Page + 0x1e8], 2
        mov     dword [Page + 0x2d8], 64 << 20
        mov     dword [Page + 0x2e0], 1
        ; Leave a guard page outside init_size. The host checks it after boot.
        mov     edx, [Page + 0x260]
        add     edx, Base
        mov     [Page + 0x2e4], edx
        mov     dword [Page + 0x2ec], 4096
        mov     dword [Page + 0x2f4], 2
        mov     edi, Base
        mov     ecx, [Page + 0x260]
        add     ecx, 4096
        mov     al, 0xa5
        rep stosb
        movzx   esi, byte [Page + 0x1f1]
        inc     esi
        shl     esi, 9
        add     esi, File
        mov     ecx, [Page + 0x1f4]
        shl     ecx, 4
        mov     edi, [Page + 0x214]
        rep movsb
%endif

%if MODE = 32
        xor     ebx, ebx
        xor     edi, edi
        xor     ebp, ebp
        mov     esi, Page
        pushfd
        pop     eax
        mov     [0x7010], eax
        jmp     [Page + 0x214]
%else
        ; Four-level identity mappings. Leave the first page after
        ; init_size absent, and put the zero page in real RAM above 4 GiB.
        mov     edi, Root
        mov     ecx, 8 * 1024
        xor     eax, eax
        rep stosd
        mov     dword [Root], 0x11003
        mov     dword [0x11000], 0x12003
        mov     dword [0x11000 + 4 * 8], 0x13003
        mov     dword [0x13000], 0x14003
        mov     dword [0x14000], 3
        mov     dword [0x14004], 1
        mov     dword [0x12000], 0x15003
        mov     dword [0x12008], 0x16003
        mov     dword [0x12010], 0x17003
        mov     dword [0x12020], 0x800083
        mov     edi, 0x15000
        mov     eax, 3
.map:   stosd
        add     edi, 4
        add     eax, 4096
        cmp     eax, edx
        jb      .map
        mov     eax, 0xa0
        mov     cr4, eax
        mov     eax, Root
        mov     cr3, eax
        mov     ecx, 0xc0000080
        rdmsr
        or      eax, 0x100
        wrmsr
        mov     eax, cr0
        or      eax, 0x80000000
        mov     cr0, eax
        jmp     0x20:long_entry

bits 64
default abs
long_entry:
        mov     rdi, 0x100000000
        mov     esi, Page
        mov     ecx, 512
        rep movsq
        lea     rsi, [rdi - 4096]
        lgdt    [rel long_gdt]
        push    qword 0x10
        pushfq
        pop     rax
        mov     [0x7010], eax
        mov     eax, [rsi + 0x214]
        add     eax, 0x200
        mov     [0x7000], rax
        cmp     word [rax], 0xfcfa
        jne     .bad
        push    rax
        db      0x48, 0xcb
.bad:   mov     dx, 0x501
        mov     eax, 3
        out     dx, eax
        hlt
long_gdt: dw    39
        dq      long_table
long_table:
        dq      0, 0, 0x00af9b000000ffff, 0x00cf93000000ffff, 0x00af9b000000ffff
%endif

bits 16
times 0xfff0 - ($ - $$) db 0xff
        jmp     0xf000:0
times 65536 - ($ - $$) db 0xff
