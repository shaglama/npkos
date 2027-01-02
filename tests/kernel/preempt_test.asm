%include "layout.inc"
        section .bss nobits alloc noexec write align=8
turns:      resq 1
completed:  resq 1
ticks:      resq 1
hooks:      resq 1
nested:     resq 1
started:    resq 1
mode:       resq 1
flush_step: resq 1
sleep_key:  resq 1
previous:   resq 1
remaining:  resq 1
shares:     resq 3
        section .text progbits alloc exec nowrite align=16
        bits    64
        global  test_sys6, test_trap, test_return
        extern  npk.preempt_test.inside, npk.preempt_probe.awaken
        global  test_flush

; Keep the real return stack in RBX. Interrupt the busy loop with
; no checked space left below RSP.
test_sys6:
        cmp     esi, 6
        jae     probe
        cmp     esi, 5
        jne     .worker
        int     240
        mov     eax, 1
        ret
.worker:
        test    esi, esi
        jz      totals
        cli
        push    rbx
        push    rbp
        push    r12
        push    r13
        push    r14
        push    r15
        mov     rbx, rsp
        mov     rbp, rsi
        mov     r12, [gs:CPU_CURRENT_THREAD]
        cmp     [r12 + SWITCH_NUMBER], ebp
        jne     broken
        mov     r13, [r12 + SWITCH_MINIMUM]
        mov     r14, [r12 + SWITCH_TOP]
        lea     r15, [rbp - 1]
        mov     rsp, r13
.again: cmp     [rel turns], r15
        jne     broken
        cmp     qword [gs:CPU_RESCHEDULE], 0
        jne     broken
        ; A partial trail includes meaningful data beyond the current count.
        xor     ecx, ecx
.seed:  lea     eax, [r12 + rcx + 1]
        mov     [gs:rcx * 4 + CPU_TRAIL_SITES], eax
        inc     ecx
        cmp     ecx, CPU_TRAIL_SITES_COUNT
        jb      .seed
        mov     [gs:CPU_TRAIL_COUNT], ebp
        mov     rdi, r12
        lea     rsi, [rbp + 31]
        mov     rdx, r15
        xor     r8d, r8d
        xor     r9d, r9d
        mov     r10, rbp
        mov     r11, r13
        mov     al, 0xfe
        out     0x21, al
        sti
.busy:  add     r8, r10
        inc     r9
        cmp     [rel turns], r15
        je      .busy
        cli
        imul    r9, rbp
        cmp     r8, r9
        jne     broken
        cmp     r10, rbp
        jne     broken
        cmp     r11, r13
        jne     broken
        cmp     rdi, r12
        jne     broken
        sub     rsi, 31
        cmp     rsi, rbp
        jne     broken
        cmp     rdx, r15
        jne     broken
        cmp     rsp, r13
        jne     broken
        cmp     r13, [gs:CPU_STACK_LIMIT]
        jne     broken
        cmp     r14, [gs:CPU_KERNEL_TOP]
        jne     broken
        cmp     r12, [gs:CPU_CURRENT_THREAD]
        jne     broken
        cmp     [gs:CPU_TRAIL_COUNT], ebp
        jne     wrong_trail
        xor     ecx, ecx
.check: lea     eax, [r12 + rcx + 1]
        cmp     [gs:rcx * 4 + CPU_TRAIL_SITES], eax
        jne     wrong_trail
        inc     ecx
        cmp     ecx, CPU_TRAIL_SITES_COUNT
        jb      .check
        add     r15, 4
        cmp     r15, 4000
        jb      .again
        ; The last timer switch must also have reached the first worker.
        inc     qword [rel completed]
        cmp     [rel completed], rbp
        jne     broken
        mov     dword [gs:CPU_TRAIL_COUNT], 0
        mov     rsp, rbx
        pop     r15
        pop     r14
        pop     r13
        pop     r12
        pop     rbp
        pop     rbx
        mov     eax, 1
        sti
        ret

totals: xor     eax, eax
        cmp     qword [rel turns], 4000
        jne     .out
        cmp     qword [rel completed], 4
        jne     .out
        cmp     qword [rel hooks], 4000
        jne     .out
        cmp     qword [rel nested], 1
        jne     .out
        cmp     qword [gs:CPU_RESCHEDULE], 0
        jne     .out
        inc     eax
.out:   ret

; The copy test uses 18 for setup and 19 and 20 for its two workers.
COPY_MODE  equ  18
LOCAL_MODE equ  21
probe:  cmp     esi, 6
        je      .set
        cmp     esi, 7
        je      .locks
        cmp     esi, 8
        je      .interrupt
        cmp     esi, 9
        je      .arm
        cmp     esi, 10
        je      .drained
        cmp     esi, 11
        je      .set
        cmp     esi, 13
        je      .measure
        cmp     esi, COPY_MODE
        je      .set
        cmp     esi, 19
        je      copy_worker
        cmp     esi, 20
        je      copy_peer
        cmp     esi, LOCAL_MODE
        je      .local
        cmp     esi, 17
        je      .cleanup
        ja      broken
        cmp     esi, 12
        ja      .sample
        mov     [rel sleep_key], rdx
        jmp     .ok
.sample:
        sub     esi, 14
        lea     rax, [rel shares]
        mov     rax, [rax + rsi * 8]
        ret
.local: mov     [rel started], rcx              ; require a deferred first switch
.measure:
        mov     [rel remaining], rdx
.set:   mov     [rel mode], esi
.ok:    mov     eax, 1
        ret

; Each Lock<int64> has its word immediately after the level.
.locks: cmp     qword [rdx + 8], 0
        jne     .bad
        cmp     qword [rcx + 8], 0
        jne     .bad
        cmp     qword [gs:CPU_CLEANUP], 0
        je      .ok
.bad:   xor     eax, eax
        ret
.interrupt:
        int     243
        jmp     .ok
.cleanup:
        mov     qword [rel flush_step], 3
        jmp     .ok
.arm:   mov     qword [rel flush_step], 1
        jmp     .ok
.drained:
        cmp     qword [rel flush_step], 2
        jne     .bad
        jmp     .ok

test_flush:
        cmp     qword [rel flush_step], 3
        jne     .walk
        cmp     qword [gs:CPU_CLEANUP], 1
        jne     broken
        jmp     .post
.walk:  cmp     qword [rel flush_step], 1
        jne     .done
        cmp     qword [gs:CPU_CLEANUP], 0
        jne     broken
.post:  mov     qword [rel flush_step], 2
        mov     qword [gs:CPU_RESCHEDULE], 1
        int     243
        cmp     qword [gs:CPU_RESCHEDULE], 1
        jne     broken
.done:  ret

test_trap:
        cmp     dword [rel mode], COPY_MODE
        je      copy_irq
        cmp     dword [rel mode], 6
        je      .defer
        cmp     dword [rel mode], 11
        je      idle_irq
        cmp     dword [rel mode], 13
        je      account
        cmp     dword [rel mode], LOCAL_MODE
        je      local_tick
        cmp     esi, 240
        jne     .other
        cmp     qword [gs:CPU_PREEMPT_COUNT], 1
        jne     broken
        mov     eax, 1
        ret
.defer: xor     eax, eax
        cmp     esi, 243
        sete    al
        ret
.other: cmp     esi, 241
        je      fresh
        cmp     esi, 242
        je      deeper
        cmp     esi, 32
        je      .timer
        xor     eax, eax                        ; report an unexpected fault
        ret
.timer: mov     al, 0x0b
        out     0x20, al
        in      al, 0x20
        cmp     al, 1
        jne     broken
        cmp     qword [rel started], 0
        jne     .worker
        inc     qword [rel started]
        jmp     .mask
.worker:
        mov     rax, [gs:CPU_CURRENT_THREAD]
        mov     rcx, [rax + SWITCH_MINIMUM]
        cmp     [rdi + FRAME_RSP], rcx
        jne     broken
        mov     ecx, [rel turns]
        and     ecx, 3
        inc     ecx
        cmp     [rax + SWITCH_NUMBER], ecx
        jne     broken
        cmp     qword [rel ticks], 0
        jne     .tick
        ; Overwrite the rest of the shared stack on the next worker's
        ; first interrupt, well before the previous worker can resume.
        mov     rcx, [gs:CPU_INTERRUPT_TOP]
        sub     rcx, rsp
        cmp     rcx, 2048
        ja      broken
        mov     rdi, [gs:CPU_STACK_LIMIT]
        mov     rcx, rsp
        sub     rcx, rdi
        cmp     rcx, 22 * 1024
        jb      broken
        cmp     rcx, 24 * 1024
        ja      broken
        shr     rcx, 3
        rep stosq
.tick:  inc     qword [rel ticks]
        cmp     qword [rel ticks], 17
        jb      .inside
        mov     qword [rel ticks], 0
        inc     qword [rel turns]
.mask:  mov     al, 0xff
        out     0x21, al
.inside:
        push    rbp
        call    npk.preempt_test.inside
        pop     rbp
        xor     eax, eax                        ; PIC must still acknowledge
        ret

; In the pinned test worker two must already own the CPU when
; the first local tick arrives. Legacy timer entries never count here.
local_tick:
        cmp     esi, 0xf1
        jne     .other
        cmp     qword [rel started], 0
        je      account.interval
        mov     rax, [gs:CPU_CURRENT_THREAD]
        cmp     dword [rax + SWITCH_NUMBER], 2
        jne     broken
        mov     qword [rel started], 0
        jmp     account.interval
.other: xor     eax, eax
        ret

; Manual KVM sample. Charge each interval between timer entries to
; the worker interrupted at its end, clipping the final interval.
account:
        cmp     esi, 32
        jne     .pic
.interval:
        cmp     qword [rel remaining], 0
        je      .pic
        lfence
        rdtsc
        shl     rdx, 32
        or      rax, rdx
        mov     rcx, [rel previous]
        mov     [rel previous], rax
        test    rcx, rcx
        jz      .pic
        sub     rax, rcx
        jc      broken
        cmp     rax, [rel remaining]
        jbe     .charge
        mov     rax, [rel remaining]
.charge:
        sub     [rel remaining], rax
        mov     rcx, [gs:CPU_CURRENT_THREAD]
        mov     ecx, [rcx + SWITCH_NUMBER]
        dec     ecx
        cmp     ecx, 3
        jae     broken
        lea     rdx, [rel shares]
        add     [rdx + rcx * 8], rax
.pic:   xor     eax, eax
        ret

idle_irq:
        cmp     esi, 32
        jne     .pic
        mov     al, 0xff
        out     0x21, al
        mov     rcx, [rdi + FRAME_RIP]
        xor     edi, edi
        xchg    rdi, [rel sleep_key]
        test    rdi, rdi
        jz      .pic
        cmp     word [rcx - 2], 0xf4fb          ; STI then HLT
        jne     broken
        push    rbp
        call    npk.preempt_probe.awaken
        pop     rbp
.pic:   xor     eax, eax
        ret

; A fresh device entry from the outer return hook has depth one and
; a pending request. Neither it nor its nested interrupt may switch.
test_return:
        cmp     dword [rel mode], 0
        jne     .none
        cmp     qword [gs:CPU_RESCHEDULE], 0
        je      .none
        cmp     qword [gs:CPU_PREEMPT_COUNT], 0
        jne     .none
        cmp     qword [gs:CPU_RESCHEDULE], 1
        jne     broken
        inc     qword [rel hooks]
        cmp     qword [rel hooks], 1
        jne     .leave
        int     241
        cmp     qword [gs:CPU_RESCHEDULE], 1
        jne     broken
.leave: jmp     npk.preempt_test.inside
.none:  ret
fresh:  cmp     qword [gs:CPU_INTERRUPT_DEPTH], 1
        jne     broken
        int     242
        mov     eax, 1
        ret
deeper: cmp     qword [gs:CPU_INTERRUPT_DEPTH], 2
        jne     broken
        inc     qword [rel nested]
        mov     eax, 1
        ret

%include "tests/kernel/copy_turn.inc"

wrong_trail:
        cli
        mov     rsp, [gs:CPU_KERNEL_TOP]
        ud2
broken: cli
        mov     rsp, [gs:CPU_KERNEL_TOP]
        ud2

        section .note.GNU-split-stack progbits noalloc noexec nowrite
        section .note.GNU-no-split-stack progbits noalloc noexec nowrite
        section .note.GNU-stack progbits noalloc noexec nowrite
