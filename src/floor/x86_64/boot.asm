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
KERNEL_RSP      equ     0x08                    ; top of the running thread's kernel stack
USER_RSP        equ     0x10                    ; where syscall_entry keeps the user's stack pointer
IRQ_DEPTH       equ     0x18
IRQ_STACK       equ     32 * 1024

; Offsets in the frame that every entry builds: the order of Linux's user_regs_struct.
FRAME_RAX       equ     10 * 8
FRAME_ORIG      equ     15 * 8
FRAME_CS        equ     17 * 8
FRAME_SIZE      equ     21 * 8

MSR_EFER        equ     0xc0000080
MSR_GS_BASE     equ     0xc0000101
EFER_LME        equ     1 << 8
CR4_PAE         equ     1 << 5
CR0_PE          equ     1 << 0
CR0_WP          equ     1 << 16
CR0_PG          equ     1 << 31

PRESENT_WRITE   equ     3
LARGE_PAGE      equ     1 << 7

        extern  floor_start, floor_panic, floor_stack_exhausted, floor_trap, floor_syscall, floor_preempt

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
        dq      0x00cf9b000000ffff              ; 0x08: ring 0, 32-bit code
CODE    equ     $ - gdt
        dq      0x00af9b000000ffff              ; 0x10: ring 0, 64-bit code
DATA    equ     $ - gdt
        dq      0x00cf93000000ffff              ; 0x18: ring 0, data
        dq      0x00cffb000000ffff              ; 0x20: ring 3, 32-bit code
        dq      0x00cff3000000ffff              ; 0x28: ring 3, data
        dq      0x00affb000000ffff              ; 0x30: ring 3, 64-bit code
        dq      0                               ; 0x38
TSS     equ     $ - gdt
        dq      0, 0                            ; 0x40: filled in by high_start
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
        mov     [rel start_info_low], esi

        ; The TSS: the stack for traps from ring 3 and three stacks for the worst faults.
        mov     rax, percpu + 1024
        mov     rcx, thread_stack_top
        mov     [rax + 4], rcx
        mov     [gs:KERNEL_RSP], rcx
        mov     rcx, fault_stacks + 4096
        mov     [rax + 0x24], rcx
        add     rcx, 4096
        mov     [rax + 0x2c], rcx
        add     rcx, 4096
        mov     [rax + 0x34], rcx
        mov     word [rax + 0x66], 104
        mov     rbx, gdt + TSS
        mov     word [rbx], 103
        mov     [rbx + 2], ax
        mov     rdx, rax
        shr     rdx, 16
        mov     [rbx + 4], dl
        mov     byte [rbx + 5], 0x89
        mov     [rbx + 7], dh
        shr     rdx, 16
        mov     [rbx + 8], edx
        lgdt    [rel high_gdt_register]
        mov     ax, TSS
        ltr     ax

        ; The IDT: one gate for each stub, all 16 bytes apart from the one before.
        mov     rdi, idt
        mov     rax, stub_0
        xor     ecx, ecx
.gate:  mov     [rdi], ax
        mov     word [rdi + 2], CODE
        mov     byte [rdi + 4], 0
        mov     byte [rdi + 5], 0x8e
        mov     rdx, rax
        shr     rdx, 16
        mov     [rdi + 6], dx
        shr     rdx, 16
        mov     [rdi + 8], edx
        add     rdi, 16
        add     rax, 16
        inc     ecx
        cmp     ecx, 256
        jne     .gate
        mov     byte [rel idt + 2 * 16 + 4], 1      ; NMI
        mov     byte [rel idt + 8 * 16 + 4], 2      ; double fault
        mov     byte [rel idt + 18 * 16 + 4], 3     ; machine check
        lidt    [rel idt_register]

        ; SYSCALL: the selectors that Linux has, which programs can see.
        mov     ecx, MSR_EFER
        rdmsr
        or      eax, 1 | (1 << 11)              ; SCE, NXE
        wrmsr
        mov     ecx, 0xc0000081                 ; STAR
        xor     eax, eax
        mov     edx, (0x23 << 16) | CODE
        wrmsr
        mov     ecx, 0xc0000082                 ; LSTAR
        mov     rax, syscall_entry
        mov     rdx, rax
        shr     rdx, 32
        wrmsr
        mov     ecx, 0xc0000084                 ; FMASK: IF, DF, TF, AC, NT
        mov     eax, 0x44700
        xor     edx, edx
        wrmsr

        ; SSE and AVX for user programs.
        mov     rax, cr0
        and     eax, ~(1 << 2)
        or      eax, 1 << 1
        mov     cr0, rax
        mov     rax, cr4
        or      eax, (1 << 9) | (1 << 10)
        mov     rbx, rax
        mov     eax, 1
        push    rbx
        cpuid
        pop     rbx
        test    ecx, 1 << 26
        jz      .noxsave
        or      ebx, 1 << 18
        mov     cr4, rbx
        xor     ecx, ecx
        xgetbv
        or      eax, 7
        xsetbv
        jmp     .fpu
.noxsave: mov   cr4, rbx
.fpu:

        xor     ebp, ebp
        mov     edi, [rel start_info_low]
        call    floor_start
        ud2

; Every vector comes here with its number and an error code, real or 0, on the stack.
; What it builds is the frame of src/nucleus/trap.npk.
%macro save_registers 0
        push    rsi
        push    rdx
        push    rcx
        push    rax
        push    r8
        push    r9
        push    r10
        push    r11
        push    rbx
        push    rbp
        push    r12
        push    r13
        push    r14
        push    r15
%endmacro

%macro load_registers 0
        pop     r15
        pop     r14
        pop     r13
        pop     r12
        pop     rbp
        pop     rbx
        pop     r11
        pop     r10
        pop     r9
        pop     r8
        pop     rax
        pop     rcx
        pop     rdx
        pop     rsi
        pop     rdi
%endmacro

trap_entry:
        cld
        xchg    rdi, [rsp]
        save_registers
        mov     rsi, rdi                        ; the vector
        mov     rdi, rsp                        ; the frame
        xor     ebp, ebp
        sub     rsp, 8                          ; a multiple of 16 before each call
        test    byte [rdi + FRAME_CS], 3
        jz      .kernel
        swapgs
        call    floor_trap
        swapgs
        jmp     .leave
.kernel:
        cmp     esi, 32
        jb      .same_stack
        ; A device interrupts the kernel: work on the interrupt stack, with its own limit.
        mov     rbx, rsp
        mov     r12, [gs:STACK_LIMIT]
        inc     dword [gs:IRQ_DEPTH]
        cmp     dword [gs:IRQ_DEPTH], 1
        jne     .nested
        mov     rsp, irq_stack_top
        mov     rax, irq_stack + RESERVE
        mov     [gs:STACK_LIMIT], rax
.nested:
        call    floor_trap
        dec     dword [gs:IRQ_DEPTH]
        mov     [gs:STACK_LIMIT], r12
        mov     rsp, rbx
        jnz     .leave_now
        call    floor_preempt
.leave_now:
        jmp     .leave
.same_stack:
        call    floor_trap
.leave:
        add     rsp, 8
        load_registers
        add     rsp, 8
        iretq

syscall_entry:
        swapgs
        mov     [gs:USER_RSP], rsp
        mov     rsp, [gs:KERNEL_RSP]
        push    0x2b
        push    qword [gs:USER_RSP]
        push    r11
        push    0x33
        push    rcx
        push    rax
        push    rdi
        save_registers
        mov     rdi, rsp
        xor     ebp, ebp
        sub     rsp, 8
        call    floor_syscall
        add     rsp, 8
        load_registers
        mov     rcx, [rsp + 8]                  ; rip
        mov     r11, [rsp + 24]                 ; rflags
        mov     rsp, [rsp + 32]
        swapgs
        o64 sysret

; floor_switch(save, to, limit): keep this thread's registers on its stack and its stack
; pointer in [save], then go on where the thread with the stack pointer `to` stopped.
        global  floor_switch
floor_switch:
        push    rbx
        push    rbp
        push    r12
        push    r13
        push    r14
        push    r15
        mov     [rdi], rsp
        mov     rsp, rsi
        mov     [gs:STACK_LIMIT], rdx
        pop     r15
        pop     r14
        pop     r13
        pop     r12
        pop     rbp
        pop     rbx
        ret

; Where a new thread begins: floor_switch leaves its start block in rbx.
        global  floor_thread_start
        extern  floor_thread
floor_thread_start:
        mov     rdi, rbx
        xor     ebp, ebp
        sti
        call    floor_thread
        ud2

; floor_enter_user(frame): leave the boot stack for good and start a program.
        global  floor_enter_user
floor_enter_user:
        mov     rsp, rdi
        mov     rax, thread_stack + RESERVE
        mov     [gs:STACK_LIMIT], rax
        cli
        load_registers
        add     rsp, 8
        swapgs
        iretq

%assign vector 0
%rep 256
        align   16
stub_ %+ vector:
%if !(vector = 8 || (vector >= 10 && vector <= 14) || vector = 17 || vector = 21 || vector = 29 || vector = 30)
        push    0
%endif
        push    vector
        jmp     near trap_entry
%assign vector vector + 1
%endrep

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

        section .data progbits alloc noexec write align=8
high_gdt_register:
        dw      gdt_register - gdt - 1
        dq      gdt
idt_register:
        dw      256 * 16 - 1
        dq      idt
start_info_low: dd 0

        section .bss nobits alloc noexec write align=4096
        global  pml4
pml4:           resb    4096
pdpt:           resb    4096
pd:             resb    4096
percpu:         resb    4096
boot_stack:     resb    BOOT_STACK
boot_stack_top:
panic_stack:    resb    PANIC_STACK
panic_stack_top:
irq_stack:      resb    IRQ_STACK
irq_stack_top:
thread_stack:   resb    64 * 1024
thread_stack_top:
fault_stacks:   resb    3 * 4096
idt:            resb    256 * 16
        global  kernel_state
kernel_state:   resb    64 * 1024

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
