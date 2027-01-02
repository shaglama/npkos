; From the PVH entry point to floor_start, and the first processor's tables and stacks.
; NASM syntax, assembled by npkasm.
;
; QEMU and other PVH loaders start at pvh_start in 32-bit protected mode with paging
; off, flat segments, and the physical address of the start info block in ebx.

KBASE           equ     0xffffffff80000000      ; fixed PVH entry only
%define phys(x) ((x) - KBASE)

BOOT_STACK      equ     64 * 1024
%include "stacks.inc"
%include "layout.inc"

MSR_EFER        equ     0xc0000080
MSR_GS_BASE     equ     0xc0000101
EFER_SCE        equ     1 << 0
EFER_LME        equ     1 << 8
EFER_NXE        equ     1 << 11
CPUID_PGE       equ     1 << 13                 ; leaf 1, edx
CPUID_FXSR      equ     1 << 24
CPUID_SSE       equ     1 << 25
CPUID_SYSCALL   equ     1 << 11                 ; leaf 0x80000001, edx
CPUID_NX        equ     1 << 20
CR4_PAE         equ     1 << 5
CR4_PGE         equ     1 << 7
CR4_OSFXSR      equ     1 << 9
CR4_OSXMMEXCPT  equ     1 << 10
CR0_PE          equ     1 << 0
CR0_MP          equ     1 << 1
CR0_EM          equ     1 << 2
CR0_TS          equ     1 << 3
CR0_ET          equ     1 << 4
CR0_NE          equ     1 << 5
CR0_WP          equ     1 << 16
CR0_AM          equ     1 << 18
CR0_PG          equ     1 << 31

; Intel SDM volume 3A, 64-bit TSS. A limit is the last byte, inclusive.
TSS_IST1        equ     0x24
TSS_IOMAP       equ     0x66
TSS_SIZE        equ     CPU_TASK_STATE_COUNT * CPU_TASK_STATE_WIDTH
TSS_AVAILABLE   equ     0x89
FAULT_STACKS    equ     4

PRESENT_WRITE   equ     3
LARGE_PAGE      equ     1 << 7

        extern  floor_start, trap_stubs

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
        mov     esp, phys(boot_stack_top) - STACK_HEADER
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

        ; PAE and long mode are prerequisites. Check optional bits before setting them
        ; so a missing feature cannot cause a fault before the kernel can report it.
        ; Keep both leaves for the boot processor's table in Nitpick.
        mov     eax, 1
        cpuid
        mov     [phys(boot_cpuid)], eax
        mov     [phys(boot_cpuid) + 4], ebx
        mov     [phys(boot_cpuid) + 8], ecx
        mov     [phys(boot_cpuid) + 12], edx
        mov     eax, CR4_PAE
        test    edx, CPUID_PGE
        jz      .no_pge
        or      eax, CR4_PGE
.no_pge:
        test    edx, CPUID_FXSR
        jz      .no_fxsr
        or      eax, CR4_OSFXSR
        test    edx, CPUID_SSE
        jz      .no_fxsr
        or      eax, CR4_OSXMMEXCPT
.no_fxsr:
        mov     cr4, eax
        mov     eax, phys(pml4)
        mov     cr3, eax

        mov     eax, 0x80000001
        cpuid
        mov     [phys(boot_cpuid) + 16], eax
        mov     [phys(boot_cpuid) + 20], ebx
        mov     [phys(boot_cpuid) + 24], ecx
        mov     [phys(boot_cpuid) + 28], edx
        mov     ebx, EFER_LME
        test    edx, CPUID_SYSCALL
        jz      .no_syscall
        or      ebx, EFER_SCE
.no_syscall:
        test    edx, CPUID_NX
        jz      .no_nx
        or      ebx, EFER_NXE
.no_nx:
        mov     ecx, MSR_EFER
        rdmsr
        or      eax, ebx
        mov     [phys(boot_efer)], eax          ; an emulator may ignore unsupported bits
        wrmsr
        mov     eax, cr0
        and     eax, ~(CR0_EM | CR0_TS)
        or      eax, CR0_PE | CR0_MP | CR0_ET | CR0_NE | CR0_WP | CR0_AM | CR0_PG
        mov     cr0, eax
        lgdt    [phys(gdt_register)]
        jmp     CODE:phys(long_start)

        bits    64
long_start:
        mov     rax, high_start
        jmp     rax

        align   8
gdt:    dq      0
        dq      0x00cf9b000000ffff              ; 0x08, 32-bit boot code
CODE    equ     $ - gdt
        dq      0x00af9b000000ffff              ; ring 0, 64-bit code
DATA    equ     $ - gdt
        dq      0x00cf93000000ffff              ; ring 0, data
        dq      0x00cf7b000000ffff              ; 0x23, absent until 32-bit entry works
        dq      0x00cff3000000ffff              ; 0x2b, user data
        dq      0x00affb000000ffff              ; 0x33, 64-bit user code
        dq      0
TSS             equ     $ - gdt
        dq      0, 0                            ; filled in the processor's writable copy
GDT_BYTES       equ     $ - gdt
gdt_register:
        dw      GDT_BYTES - 1
        dd      phys(gdt)
idt_register:
        dw      256 * 16 - 1
        dq      idt
high_gdt_register:
        dw      GDT_BYTES - 1
        dq      percpu + CPU_GDT

%ifdef EFI_ENTRY
; EFI enters directly in long mode under the checked temporary root.
; Derive the slide from the live CR3 and linked end, independently of
; the retained allocation record. ESI carries the workspace address.
        extern  image_delta, moved_root, image_end
%include "setup/entry.inc"
        global  efi_start
efi_start:
        mov     rsp, boot_stack_top - STACK_HEADER
        mov     r8, cr3
        mov     [rel moved_root], r8
        mov     eax, phys(image_end) + 4095
        and     eax, -4096
        sub     r8, rax
        jc      .halt
        mov     [rel image_delta], r8
        mov     eax, 1
        cpuid
        mov     [rel boot_cpuid], eax
        mov     [rel boot_cpuid + 4], ebx
        mov     [rel boot_cpuid + 8], ecx
        mov     [rel boot_cpuid + 12], edx
        mov     eax, 0x80000001
        cpuid
        mov     [rel boot_cpuid + 16], eax
        mov     [rel boot_cpuid + 20], ebx
        mov     [rel boot_cpuid + 24], ecx
        mov     [rel boot_cpuid + 28], edx
        mov     ecx, MSR_EFER
        rdmsr
        mov     [rel boot_efer], eax
        lgdt    [rel .descriptor]
        push    qword CODE
        mov     rax, high_start
        push    rax
        db      0x48, 0xcb                      ; 64-bit far return, reload CS
.halt:  hlt
        jmp     .halt
.descriptor:
        dw      GDT_BYTES - 1
        dq      gdt
%endif

        section .text progbits alloc exec nowrite align=16
high_start:
        mov     eax, DATA
        mov     ds, ax
        mov     es, ax
        mov     ss, ax
        xor     eax, eax
        mov     fs, ax
        mov     gs, ax
        mov     rsp, boot_stack_top - STACK_HEADER
        pushfq
        and     dword [rsp], ~(1 << 18)         ; start with AC clear even before CPUID selection
        popfq

        mov     rax, percpu
        mov     rdx, rax
        shr     rdx, 32
        mov     ecx, MSR_GS_BASE
        wrmsr
        ; The boot processor is number zero. No thread or interrupt is active.
        ; These and the other counters start at zero in .bss.
        mov     [gs:CPU_OWN_ADDRESS], rax
        mov     [gs:CPU_KERNEL_TOP], rsp
        mov     [rsp], rax
        mov     rax, boot_stack + RESERVE
        mov     [rsp + 8], rax
        mov     [gs:CPU_STACK_LIMIT], rax
        lea     rax, [rel interrupt_stack + INTERRUPT_STACK]
        mov     [gs:CPU_INTERRUPT_TOP], rax

        ; ltr changes the descriptor to busy. Leave the boot template untouched.
        mov     r8d, esi                        ; save the loader record over rep movsq
        lea     rsi, [rel gdt]
        lea     rdi, [rel percpu + CPU_GDT]
        mov     ecx, GDT_BYTES / 8
        rep movsq

        lea     rax, [rel percpu + CPU_TASK_STATE]
        mov     [rax + TSS_RSP0], rsp
        mov     word [rax + TSS_IOMAP], TSS_SIZE
        ; IST1 through IST4 serve NMI, double fault, machine check and debug.
        ; An entry can find its processor even if %gs still belongs to a program.
        lea     rdi, [rax + TSS_IST1]
        lea     rdx, [rel fault_stacks + FAULT_STACK - STACK_HEADER]
        lea     rbx, [rel percpu]
        mov     ecx, FAULT_STACKS
.ist:   mov     [rdi], rdx
        mov     [rdx], rbx
        lea     rsi, [rdx + STACK_HEADER - FAULT_STACK + RESERVE]
        mov     [rdx + 8], rsi
        add     rdx, FAULT_STACK
        add     rdi, 8
        dec     ecx
        jnz     .ist

        ; The base is in four pieces, separated by limit, type and flag bits.
        lea     rdi, [rel percpu + CPU_GDT + TSS]
        mov     word [rdi], TSS_SIZE - 1
        mov     [rdi + 2], ax
        shr     rax, 16
        mov     [rdi + 4], al
        mov     byte [rdi + 5], TSS_AVAILABLE
        mov     [rdi + 7], ah
        shr     rax, 16
        mov     [rdi + 8], eax
        lgdt    [rel high_gdt_register]
        mov     ax, TSS
        ltr     ax

        ; Install every gate before loading IDTR. All use the kernel code selector,
        ; DPL 0 and interrupt gates. The reserved bits start at zero in .bss.
        lea     rdi, [rel idt]
        lea     rax, [rel trap_stubs]
        mov     ecx, 256
.gate:  mov     [rdi], ax
        mov     word [rdi + 2], CODE
        mov     byte [rdi + 5], 0x8e
        mov     rdx, rax
        shr     rdx, 16
        mov     [rdi + 6], dx
        shr     rdx, 16
        mov     [rdi + 8], edx
        add     rdi, 16
        add     rax, 16
        dec     ecx
        jnz     .gate
        mov     byte [rel idt + 2 * 16 + 4], 1      ; NMI
        mov     byte [rel idt + 8 * 16 + 4], 2      ; double fault
        mov     byte [rel idt + 18 * 16 + 4], 3     ; machine check
        mov     byte [rel idt + 1 * 16 + 4], 4      ; debug
        lidt    [rel idt_register]

        xor     ebp, ebp
        mov     edi, r8d
        call    floor_start
        ud2

; RDI is zero for PVH or the physical root from the 64-bit handoff.
; Verify the live registers still name the objects installed by high_start.
; The nucleus checks every mapping before switching.
        global  boot_root
boot_root:
        lea     rcx, [rel boot_stack + RESERVE]
        cmp     rsp, rcx
        jb      .bad
        lea     rcx, [rel boot_stack_top - STACK_HEADER]
        cmp     rsp, rcx
        jae     .bad
        pushfq
        pop     rax
        test    eax, 1 << 9                     ; IF must still be clear
        jnz     .bad
        mov     rax, cr0
        test    eax, CR0_WP
        jz      .bad
        mov     ecx, MSR_EFER
        rdmsr
        test    eax, EFER_NXE
        jz      .bad
        mov     ecx, MSR_GS_BASE
        rdmsr
        shl     rdx, 32
        or      rdx, rax
        lea     rcx, [rel percpu]
        cmp     rdx, rcx
        jne     .bad
        str     ax
        cmp     ax, TSS
        jne     .bad
        sub     rsp, 16
        sgdt    [rsp]
        lea     rcx, [rel percpu + CPU_GDT]
        cmp     [rsp + 2], rcx
        jne     .wrong
        cmp     word [rsp], GDT_BYTES - 1
        jne     .wrong
        sidt    [rsp]
        lea     rcx, [rel idt]
        cmp     [rsp + 2], rcx
        jne     .wrong
        cmp     word [rsp], 256 * 16 - 1
        jne     .wrong
        add     rsp, 16
        mov     rax, cr3
        mov     rcx, rdi
        test    rcx, rcx
        jnz     .compare
        lea     rcx, [rel pml4]
        and     ecx, 0x7fffffff
.compare:
        cmp     rax, rcx
        jne     .bad
        ret
.wrong: add     rsp, 16
.bad:   xor     eax, eax
        ret

; RDI points to six page-aligned bases on the old stack. RSI and RDX
; carry the continuation and the persistent stage word. IF is clear,
; but an NMI can still use either IST1. Finish each header before
; publishing its top with a single store to this CPU's TSS.
        global  floor_install_stacks
        extern  floor_resume
floor_install_stacks:
        mov     r8, [gs:CPU_OWN_ADDRESS]
        xor     ecx, ecx
.ist:   mov     rax, [rdi + rcx * 8 + 8]
        lea     r9, [rax + RESERVE]
        add     rax, FAULT_STACK - STACK_HEADER
        mov     [rax], r8
        mov     [rax + 8], r9
        mov     [r8 + rcx * 8 + CPU_TASK_STATE + TSS_IST1], rax
        inc     ecx
        cmp     ecx, FAULT_STACKS
        jb      .ist
        mov     rax, [rdi + 40]
        add     rax, INTERRUPT_STACK
        mov     [gs:CPU_INTERRUPT_TOP], rax

        mov     rax, [rdi]
        lea     r9, [rax + RESERVE]
        add     rax, BOOT_STACK - STACK_HEADER
        mov     [rax], r8
        mov     [rax + 8], r9
        mov     [gs:CPU_KERNEL_TOP], rax
        mov     [gs:CPU_TASK_STATE + TSS_RSP0], rax
        mov     rdi, rsi
        mov     rsi, rdx
        xor     ebp, ebp
        mov     [gs:CPU_STACK_LIMIT], r9
        mov     rsp, rax
        call    floor_resume
        ud2

; Half-open ranges for the panic unwinder. Exclude the headers, and keep
; separate bounds even for adjacent stacks in the same allocation.
        section .rodata progbits alloc noexec nowrite align=8
        global  stack_ranges, stack_ranges_end
stack_ranges:
        dq      boot_stack, boot_stack_top - STACK_HEADER
%assign offset 0
%rep FAULT_STACKS
        dq      fault_stacks + offset, fault_stacks + offset + FAULT_STACK - STACK_HEADER
%assign offset offset + FAULT_STACK
%endrep
        dq      interrupt_stack, interrupt_stack + INTERRUPT_STACK
stack_ranges_end:

        section .bss nobits alloc noexec write align=4096
pml4:           resb    4096
pdpt:           resb    4096
pd:             resb    4096
percpu:         resb    CPU_SIZE
boot_stack:     resb    BOOT_STACK
boot_stack_top:
fault_stacks:   resb    FAULT_STACKS * FAULT_STACK
interrupt_stack: resb   INTERRUPT_STACK
idt:            resb    256 * 16
        global  boot_cpuid
boot_cpuid:     resd    8
        global  boot_efer
boot_efer:      resd    1
%ifdef EFI_ENTRY
setup_bits:     resb    1               ; observed entry, never used to accept a record
%endif

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
