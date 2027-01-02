; Both entries start at the fixed physical load. Use no loader stack.
; The compact file ends with a CRC inside the first 16 bytes of BSS.
; Clear through the final byte covered by init_size, including page padding.
        extern  bss_start, setup_source
        global  setup32, setup64
%macro check_segments 0
        mov     ax, cs
        cmp     ax, 0x10
        jne     .stop
        mov     ax, ds
        cmp     ax, 0x18
        jne     .stop
        mov     ax, es
        cmp     ax, 0x18
        jne     .stop
        mov     ax, ss
        cmp     ax, 0x18
        jne     .stop
%endmacro

%macro save_page 0
        mov     edi, phys(bss_start)
        mov     ecx, phys(image_end) + 4095
        and     ecx, -4096
        sub     ecx, edi
        xor     eax, eax
        rep stosb
        mov     edi, phys(setup_page)
        mov     ecx, 1024
        rep movsd
%endmacro

; The note and alignment occupy the first 32 bytes of the boot load.
; This offset is relative to the protected payload, never the file.
        times   0x200 - 32 - ($ - $$) db 0xcc
        bits    64
setup64:
        cli
        cld
        check_segments
        mov     rax, cr4
        test    eax, 1 << 23            ; no supervisor shadow stack
        jnz     .stop
        test    rsi, rsi
        jz      .stop
        mov     rax, 0x7ffffffff000
        cmp     rsi, rax
        ja      .stop
        mov     r8, rsi
        save_page
        mov     [rel setup_source], r8
        mov     byte [rel setup_bits], 64
        ; The page may be above 4 GiB. Its copy is now in the image.
        ; Drop PCID before leaving long mode via our flat 32-bit CS.
        mov     rax, cr4
        and     rax, ~(1 << 17)
        mov     cr4, rax
        lgdt    [rel .pointer]
        mov     esp, phys(boot_stack_top) - STACK_HEADER
        push    qword 8
        mov     eax, phys(compat)
        push    rax
        db      0x48, 0xcb
.stop:  hlt
        jmp     .stop
.pointer:
        dw      GDT_BYTES - 1
        dq      phys(gdt)

        bits    32
compat:
        mov     eax, cr0
        and     eax, ~CR0_PG
        mov     cr0, eax
        mov     eax, CR4_PAE            ; discard loader globals and LA57
        mov     cr4, eax
        jmp     setup_command

setup32:
        cli
        cld
        check_segments
        test    esi, esi
        jz      .stop
        cmp     esi, 0xfffff000
        ja      .stop
        mov     ebx, esi
        save_page
        mov     [phys(setup_source)], ebx
        mov     byte [phys(setup_bits)], 32
        jmp     setup_command
.stop:  hlt
        jmp     .stop

; Both paths have paging off and flat data segments. Copy the low
; command while it is still reachable. Never read past its terminator.
setup_command:
        mov     ebx, phys(setup_page)
        cmp     dword [ebx + 0xc8], 0   ; never truncate a high pointer
        jne     .ready
        mov     esi, [ebx + 0x228]
        test    esi, esi
        jz      .ready
        lea     edi, [ebx + 4096]
        mov     ecx, 2049
.next:  lodsb
        stosb
        test    al, al
        jz      .ready
        test    esi, esi
        jz      .ready                  ; a wrapped command will fail decoding
        dec     ecx
        jnz     .next
.ready: jmp     pvh_start

        section .bss nobits alloc noexec write align=4096
setup_page:     resb 4096 + 4096 + 65536    ; keep the following root page aligned
        section .boot.text progbits alloc exec nowrite align=16
        bits    64
