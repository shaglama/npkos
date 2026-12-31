; From the PVH entry point to floor_start, and the two stacks of the first processor.
; NASM syntax, assembled by npkasm.
;
; QEMU and other PVH loaders start at pvh_start in 32-bit protected mode with paging
; off, flat segments, and the physical address of the start info block in ebx.

KBASE           equ     0xffffffff80000000      ; a kernel address is a physical one plus this
%define phys(x) ((x) - KBASE)

BOOT_STACK      equ     64 * 1024
PANIC_STACK     equ     16 * 1024
RESERVE         equ     8 * 1024                ; below the limit word, for code without a stack check

STACK_LIMIT     equ     0x70                    ; in the per-CPU block; LLVM fixes the offset

MSR_EFER        equ     0xc0000080
MSR_GS_BASE     equ     0xc0000101
EFER_LME        equ     1 << 8
CR4_PAE         equ     1 << 5
CR0_PE          equ     1 << 0
CR0_WP          equ     1 << 16
CR0_PG          equ     1 << 31

PRESENT_WRITE   equ     3
LARGE_PAGE      equ     1 << 7

        extern  floor_start, floor_panic, floor_stack_exhausted

; The ELF note that tells a PVH loader the 32-bit physical entry point.
        section .note.Xen note alloc noexec nowrite align=4
        dd      4, 4, 18
        db      "Xen", 0
        dd      phys(pvh_start)

        section .boot.text progbits alloc exec nowrite align=16
        bits    32
        global  pvh_start
pvh_start:
        cli
        cld
        mov     esp, phys(boot_stack_top)
        mov     esi, ebx

; Map the first 1 GiB twice, at 0 and at KBASE, with 2 MiB pages.
        mov     eax, phys(pdpt) + PRESENT_WRITE
        mov     [phys(pml4)], eax
        mov     [phys(pml4) + 511 * 8], eax
        mov     eax, phys(pd) + PRESENT_WRITE
        mov     [phys(pdpt)], eax
        mov     [phys(pdpt) + 510 * 8], eax
        mov     edi, phys(pd)
        mov     eax, PRESENT_WRITE + LARGE_PAGE
        mov     ecx, 512
.map:   mov     [edi], eax
        add     eax, 2 * 1024 * 1024
        add     edi, 8
        dec     ecx
        jnz     .map

        mov     eax, cr4
        or      eax, CR4_PAE
        mov     cr4, eax
        mov     eax, phys(pml4)
        mov     cr3, eax
        mov     ecx, MSR_EFER
        rdmsr
        or      eax, EFER_LME
        wrmsr
        mov     eax, cr0
        or      eax, CR0_PG + CR0_WP + CR0_PE
        mov     cr0, eax
        lgdt    [phys(gdt_register)]
        jmp     CODE:phys(long_start)

        bits    64
long_start:
        mov     rax, high_start
        jmp     rax

        align   8
gdt:    dq      0
CODE    equ     $ - gdt
        dq      0x00af9b000000ffff              ; ring 0, 64-bit code
DATA    equ     $ - gdt
        dq      0x00cf93000000ffff              ; ring 0, data
gdt_register:
        dw      gdt_register - gdt - 1
        dd      phys(gdt)

        section .text progbits alloc exec nowrite align=16
high_start:
        mov     eax, DATA
        mov     ds, ax
        mov     es, ax
        mov     ss, ax
        xor     eax, eax
        mov     fs, ax
        mov     gs, ax
        mov     rsp, boot_stack_top

        mov     rax, percpu
        mov     rdx, rax
        shr     rdx, 32
        mov     ecx, MSR_GS_BASE
        wrmsr
        mov     rax, boot_stack + RESERVE
        mov     [gs:STACK_LIMIT], rax

        xor     ebp, ebp
        mov     edi, esi
        call    floor_start
        ud2

; Every Nitpick function starts by comparing its stack need with the limit word, and
; comes here when the frame would not fit. The reserve still has room for these calls.
        global  __morestack
__morestack:
        and     rsp, -16
        call    floor_stack_exhausted
        ud2

; The linker wants this name for calls between code with and without stack checks.
; There are none: the floor's own code runs within the reserve.
        global  __morestack_non_split
__morestack_non_split:
        ud2

; floor_panic_stack(code): leave the stack that failed and run floor_panic on a fresh one.
        global  floor_panic_stack
floor_panic_stack:
        mov     rsp, panic_stack_top
        mov     rax, panic_stack + RESERVE
        mov     [gs:STACK_LIMIT], rax
        xor     ebp, ebp
        call    floor_panic
        ud2

        section .bss nobits alloc noexec write align=4096
pml4:           resb    4096
pdpt:           resb    4096
pd:             resb    4096
percpu:         resb    4096
boot_stack:     resb    BOOT_STACK
boot_stack_top:
panic_stack:    resb    PANIC_STACK
panic_stack_top:

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
