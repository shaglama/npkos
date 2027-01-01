; The floor reports each completed hardware operation. A page fault alone
; cannot prove that an invalidation was requested.
%include "layout.inc"
        section .text progbits alloc exec nowrite align=16
        bits    64
observe_flush:
        ; Sample the two armed words before the editor can release
        ; frames or publish the children of a split mapping.
        lea     rdx, [rel watched]
        mov     ecx, 2
.check: mov     rax, [rdx]
        test    rax, rax
        jz      .next
        mov     rax, [rax]
        cmp     rax, [rdx + 8]
        je      .next
        mov     byte [rel mismatch], 1
.next:  add     rdx, 16
        dec     ecx
        jnz     .check
        cmp     qword [rel calls], 0
        jne     .more
        mov     [rel first], rdi
.more:  mov     [rel last], rdi
        inc     qword [rel calls]
        ret

flush_sys6:
        cmp     esi, 9
        je      .store
        cmp     esi, 10
        je      .compare
        cmp     esi, 7
        je      .watch
        cmp     esi, 8
        je      .watch
        cmp     esi, 3
        je      .trace
        cmp     esi, 4
        je      .read
        cmp     esi, 5
        je      .protected
        cmp     esi, 6
        jne     .heads
        mov     byte [rel mismatch], 0
        mov     qword [rel watched], 0
        mov     qword [rel watched + 16], 0
        mov     qword [rel calls], 0
        jmp     .ok
.watch: sub     esi, 7
        shl     esi, 4
        lea     rax, [rel watched]
        mov     [rax + rsi], rdx
        mov     [rax + rsi + 8], rcx
        jmp     .ok
.trace: mov     rax, [rel calls]
        mov     qword [rel calls], 0
        mov     qword [rel watched], 0
        mov     qword [rel watched + 16], 0
        cmp     byte [rel mismatch], 0
        jne     .bad
        cmp     rax, rcx
        jne     .bad
        test    rax, rax
        jz      .ok
        cmp     [rel first], rdx
        jne     .bad
        cmp     rax, 2
        jne     .ok
        add     rdx, 4096
        cmp     [rel last], rdx
        jne     .bad
        jmp     .ok
.read:  mov     rax, [rdx]
        jmp     .bad
; The fixture deliberately maps both supervisor and user pages. Keep
; the original single qword accesses and the A/D and TLB observations.
; Set AC even on the expected protection fault so SMAP cannot hide a
; stale writable translation. Restore the original flags on both paths.
.store:
        pushfq
        pushfq
        or      dword [rsp], 1 << 18
        popfq
        mov     [rdx], rcx
        popfq
        jmp     .ok
.compare:
        pushfq
        pushfq
        or      dword [rsp], 1 << 18
        popfq
        mov     rax, [rdx]
        popfq
        cmp     rax, rcx
        je      .ok
        jmp     .bad
.protected:
        pushfq
        pushfq
        or      dword [rsp], 1 << 18
        popfq
.write: mov     [rdx], rcx
        popfq
        jmp     .bad
.denied:
        popfq
        jmp     .ok
.heads:
%include "tests/kernel/free_heads.inc"
calls:  resq    1
first:  resq    1
last:   resq    1
watched: resq   4
mismatch: resb  1

; Resume only the exact probe, fault address and supervisor error code.
        section .text progbits alloc exec nowrite align=16
flush_trap:
        xor     eax, eax
        cmp     esi, 14
        jne     .out
        mov     rcx, cr2
        cmp     rcx, [rdi + FRAME_RDX]
        jne     .out
        lea     rsi, [rel flush_sys6.ok]
        lea     rdx, [rel flush_sys6.read]
        cmp     qword [rdi + FRAME_NUMBER], 0
        je      .site
        cmp     qword [rdi + FRAME_NUMBER], 3
        jne     .out
        test    dword [rdi + FRAME_FLAGS], 1 << 18
        jz      .out
        lea     rsi, [rel flush_sys6.denied]
        lea     rdx, [rel flush_sys6.write]
.site:  cmp     rdx, [rdi + FRAME_RIP]
        jne     .out
        mov     [rdi + FRAME_RIP], rsi
        mov     eax, 1
.out:   ret
