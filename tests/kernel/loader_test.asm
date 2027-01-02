; Give the last load both file bytes and zero fill. The second test
; removes these file bytes from the module's last program header.
        section .data progbits alloc noexec write align=8
        dq      0x73551ecab123908a

        section .bss nobits alloc noexec write align=4096
        global  handoff_tables, live_root
handoff_tables: resb 9 * 4096
live_root:      resq 1
; Put a full 2 MiB leaf inside data at both physical placements.
; Only the fixed address can use one at the corresponding linked address.
        global  zero_sample
zero_sample:    resb 3 * 1024 * 1024
zero_end:

        section .text progbits alloc exec nowrite align=16
        bits    64
        extern  image_delta, moved_root, image_end, text_start, data_start
        extern  smap_sites, smap_end
        global  test_sys6
DELTA   equ     0x801000
test_sys6:
        cmp     rsi, 1
        je      .tables
        cmp     rsi, 2
        je      .enter
        cmp     rsi, 3
        je      moved_trace
        cmp     rsi, 4
        je      .global
        test    rsi, rsi
        jnz     .proposed
        mov     rax, cr3
        mov     [rel live_root], rax
        ret
.proposed:
        mov     [rel live_root], rsi
        mov     eax, 1
        ret
.global:
        ; No access to this final identity leaf during either check.
        mov     rax, cr3
        cmp     rax, [rel moved_root]
        jne     .bad
        xor     qword [rel handoff_tables + 2 * 4096 + 511 * 8], 0x100
        mov     eax, 1
        ret
.tables:
        lea     rax, [rel handoff_tables]
        and     eax, 0x7fffffff
        ret

; Called only by loader_probe after reserving and filling this exact copy.
; Keep the PVH boot segment unmapped. Check all instruction and constant
; bytes against the running image and the entire zero fill before use.
.enter:
        cmp     rdx, 0x901000
        jne     .bad
        mov     r9d, 0x80000000 + DELTA        ; linked address to destination
        lea     rax, [rel handoff_tables]
        add     rax, r9
        cmp     rax, r8
        jne     .bad
        mov     r10, rcx
        lea     rsi, [rel text_start]
        lea     rdi, [rsi + r9]
        lea     rcx, [rel data_start + 8]
        sub     rcx, rsi
        shr     rcx, 3
        repe cmpsq
        jne     .bad
        lea     rcx, [rel image_end]
        sub     rcx, rsi
        xor     eax, eax
        repe scasb
        jne     .bad

; Install the same patches as final activation while only the old code
; can execute. The new text will be read-only from its first instruction.
        test    r10, r10
        jz      .state
        lea     rsi, [rel smap_sites]
        lea     rdi, [rel smap_end]
.patch: mov     rax, [rsi]
        mov     rdx, [rsi + 8]
        mov     [rax + r9], rdx
        add     rsi, 16
        cmp     rsi, rdi
        jb      .patch

; Single boot CPU, IF clear. No stack writes from the start of the copy
; through MOV CR3. The return address, stack, GDT, IDT, TSS, IST headers
; and captured boot records all keep their linked virtual addresses.
.state: lea     rsi, [rel data_start]
        lea     rdi, [rsi + r9]
        lea     rcx, [rel zero_sample]
        sub     rcx, rsi
        rep movsb
        ; Leave these 3 MiB exactly as the loader cleared them.
        lea     rsi, [rel zero_end]
        lea     rdi, [rsi + r9]
        lea     rcx, [rel image_end]
        sub     rcx, rsi
        rep movsb
        lea     rax, [rel image_delta]
        mov     qword [rax + r9], DELTA
        lea     rax, [rel moved_root]
        mov     [rax + r9], r8
        mov     cr3, r8
        mov     eax, 1
        ret
.bad:   xor     eax, eax
        ret

; Bound the trace at a known call site. Sample RSP before the fault.
moved_trace:
        xor     ebp, ebp
        sub     rsp, 8
        call    alias_frame
        ud2
alias_frame:
        push    rbp
        mov     rbp, rsp
        mov     rax, rsp
        call    debug_word
        lea     rax, [rel text_start]
        and     eax, 0x7fffffff
        mov     rdx, 0xffff800000000000 + DELTA
        add     rax, rdx
        mov     rbx, -2
        mov     rcx, -3
        mov     rdx, -4
        mov     rsi, -5
        mov     rdi, -6
%assign n 8
%rep 8
        mov     r %+ n, -n
%assign n n + 1
%endrep
        push    2
        popfq
write_alias:
        mov     [rax], al
        ud2

%include "tests/kernel/fault_sample.inc"
