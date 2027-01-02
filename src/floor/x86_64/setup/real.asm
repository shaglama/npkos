; Included at the end of the 2.12 header. Offsets are relative to DS,
; the start of the real-mode image. CS starts 0x20 paragraphs later.
Buffer  equ 0x800
Count   equ 0x818
Tokens  equ 0x820
Params  equ 0x1000
Top     equ 0x4000
Smap    equ 0x534d4150

real_start:
        cli
        cld
        mov     ax, cs
        sub     ax, 0x20
        mov     ds, ax
        mov     es, ax
        cmp     ax, 0x1000
        jb      space_error
        cmp     ax, 0x9000
        ja      space_error
        test    byte [0x211], 0x80      ; loader granted the setup heap
        jz      space_error
        cmp     word [0x224], Top - 0x200
        jb      space_error
        movzx   edx, ax
        shl     edx, 4
        add     edx, Top
        xor     ax, ax
        mov     fs, ax
        movzx   ecx, word [fs:0x413]    ; top of conventional RAM, KiB
        shl     ecx, 10
        cmp     ecx, 0xa0000
        ja      space_error
        movzx   eax, word [fs:0x40e]    ; also respect an earlier EBDA
        shl     eax, 4
        jz      .limit
        cmp     eax, ecx
        jae     .limit
        mov     ecx, eax
.limit:
        cmp     edx, ecx
        ja      space_error
        mov     eax, [0x218]
        or      eax, [0x21c]
        jz      .line
        mov     eax, [0x218]
        cmp     eax, 0x100000 + INIT_BYTES
        jb      space_error
        cmp     dword [0x21c], 0
        je      space_error
        add     eax, [0x21c]
        jc      space_error
        cmp     eax, 0x38000000
        ja      space_error
.line:
        mov     eax, [0x228]
        test    eax, eax
        jz      .stack
        cmp     eax, edx
        jb      space_error
        cmp     eax, ecx
        jae     space_error
        sub     ecx, eax
        cmp     ecx, 2049
        jbe     .scan
        mov     cx, 2049
.scan:  mov     di, ax
        and     di, 15
        shr     eax, 4
        mov     es, ax
        xor     ax, ax
        repne scasb
        jne     space_error

.stack: mov     ax, ds
        mov     ss, ax
        mov     sp, Top
        mov     es, ax
        ; Never use the live sector as a zero page. The E820 array
        ; there would overwrite the instructions that fill it.
        xor     ax, ax
        mov     di, Params
        mov     cx, 2048
        rep stosw
        mov     si, 0x1f1
        mov     di, Params + 0x1f1
        mov     cx, real_start - 0x1f1
        rep movsb
        mov     word [Count], 0
        xor     ebx, ebx
.query:
        mov     di, Buffer
        mov     dword [di + 20], 1
        mov     eax, 0xe820
        mov     edx, Smap
        mov     ecx, 24
        push    ds
        push    es
        stc
        int     0x15
        mov     dx, es
        pop     es
        pop     ds
        cli
        cld
        jc      map_error
        cmp     eax, Smap
        jne     map_error
        mov     ax, ds
        cmp     dx, ax
        jne     map_error
        cmp     di, Buffer
        jne     map_error
        cmp     ecx, 20
        je      .range
        cmp     ecx, 24
        jne     map_error
        cmp     dword [di + 20], 1      ; refuse disabled or special ranges
        jne     map_error
.range:
        mov     eax, [di + 8]
        mov     edx, [di + 12]
        sub     eax, 1
        sbb     edx, 0
        jc      map_error
        add     eax, [di]
        adc     edx, [di + 4]
        jc      map_error
        imul    di, word [Count], 20
        add     di, Params + 0x2d0
        mov     si, Buffer
        mov     cx, 10
        rep movsw
        inc     word [Count]
        ; A zero token belongs to the last complete descriptor.
        test    ebx, ebx
        jz      .complete
        mov     cx, [Count]
        cmp     cx, 128
        jae     map_error
        dec     cx
        mov     di, Tokens
        jcxz    .new
.seen:  cmp     ebx, [di]
        je      map_error
        add     di, 4
        loop    .seen
.new:   mov     [di], ebx
        jmp     .query

.complete:
        ; Compare low memory with the loaded entry without writing either.
        in      al, 0x92
        and     al, 0xfe
        or      al, 2
        out     0x92, al
        xor     ax, ax
        mov     fs, ax
        dec     ax
        mov     es, ax
        mov     eax, [es:0x10]
        cmp     eax, [fs:0]
        je      gate_error
        cmp     al, 0xe9
        jne     gate_error
        mov     al, [Count]
        mov     [Params + 0x1e8], al
        xor     esi, esi
        mov     si, ds
        shl     esi, 4
        mov     eax, esi
        add     eax, gdt
        mov     [descriptor + 2], eax
        mov     eax, esi
        add     eax, protected
        mov     [target], eax
        add     esi, Params
        mov     al, 0xff
        out     0x21, al
        out     0xa1, al
        lgdt    [descriptor]
        mov     eax, cr0
        or      eax, 1
        mov     cr0, eax
        jmp     dword far [target]

map_error:
        mov     si, memory
        jmp     show
space_error:
        mov     si, space
        jmp     show
gate_error:
        mov     si, gate
show:   lodsb
        test    al, al
        jz      .halt
        mov     ah, 0x0e
        mov     bx, 7
        int     0x10
        jmp     show
.halt:  cli
        hlt
        jmp     short .halt

memory: db      'npkos: unsupported BIOS memory map', 13, 10, 0
space:  db      'npkos: invalid setup space', 13, 10, 0
gate:   db      'npkos: A20 or payload unavailable', 13, 10, 0
align 8
gdt:    dq      0, 0, 0x00cf9b000000ffff, 0x00cf93000000ffff
descriptor:
        dw      descriptor - gdt - 1
        dd      0
target: dd      0
        dw      0x10

bits 32
protected:
        mov     ax, 0x18
        mov     ds, ax
        mov     es, ax
        mov     ss, ax
        mov     fs, ax
        mov     gs, ax
        xor     ebx, ebx
        xor     edi, edi
        xor     ebp, ebp
        mov     eax, 0x100000
        jmp     eax
times 2048 - ($ - $$) db 0
