; ModuleID = '/home/randy/Workspace/REPOS/nitpick/runtime/npkrt.ll'
source_filename = "/home/randy/Workspace/REPOS/nitpick/runtime/npkrt.ll"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

@npk_quarantine = global i64 0

define { { ptr, i64, i64 }, i32 } @npk_to_cstring({ ptr, i64, i64 } %s) {
entry:
  %p = extractvalue { ptr, i64, i64 } %s, 0
  %n = extractvalue { ptr, i64, i64 } %s, 1
  br label %scan

scan:                                             ; preds = %step, %entry
  %i = phi i64 [ 0, %entry ], [ %i1, %step ]
  %done = icmp uge i64 %i, %n
  br i1 %done, label %copy, label %check

check:                                            ; preds = %scan
  %cp = getelementptr i8, ptr %p, i64 %i
  %ch = load i8, ptr %cp, align 1
  %isnul = icmp eq i8 %ch, 0
  br i1 %isnul, label %interior, label %step

step:                                             ; preds = %check
  %i1 = add i64 %i, 1
  br label %scan

copy:                                             ; preds = %scan
  %sz = add i64 %n, 1
  %buf = call ptr @npk_alloc_internal(i64 %sz)
  %0 = call ptr @memcpy(ptr %buf, ptr %p, i64 %n)
  %end = getelementptr i8, ptr %buf, i64 %n
  store i8 0, ptr %end, align 1
  %c0 = insertvalue { ptr, i64, i64 } zeroinitializer, ptr %buf, 0
  %c1 = insertvalue { ptr, i64, i64 } %c0, i64 %n, 1
  %c2 = insertvalue { ptr, i64, i64 } %c1, i64 %sz, 2
  %r0 = insertvalue { { ptr, i64, i64 }, i32 } zeroinitializer, { ptr, i64, i64 } %c2, 0
  %r1 = insertvalue { { ptr, i64, i64 }, i32 } %r0, i32 0, 1
  ret { { ptr, i64, i64 }, i32 } %r1

interior:                                         ; preds = %check
  %q1 = insertvalue { { ptr, i64, i64 }, i32 } zeroinitializer, i32 -22, 1
  ret { { ptr, i64, i64 }, i32 } %q1
}

define i8 @npk_string_equals({ ptr, i64, i64 } %a, { ptr, i64, i64 } %b) {
entry:
  %al = extractvalue { ptr, i64, i64 } %a, 1
  %bl = extractvalue { ptr, i64, i64 } %b, 1
  %same = icmp eq i64 %al, %bl
  br i1 %same, label %scan, label %no

scan:                                             ; preds = %entry
  %ap = extractvalue { ptr, i64, i64 } %a, 0
  %bp = extractvalue { ptr, i64, i64 } %b, 0
  br label %loop

loop:                                             ; preds = %next, %scan
  %i = phi i64 [ 0, %scan ], [ %i2, %next ]
  %done = icmp eq i64 %i, %al
  br i1 %done, label %yes, label %cmp

cmp:                                              ; preds = %loop
  %pa = getelementptr i8, ptr %ap, i64 %i
  %pb = getelementptr i8, ptr %bp, i64 %i
  %ca = load i8, ptr %pa, align 1
  %cb = load i8, ptr %pb, align 1
  %eq = icmp eq i8 %ca, %cb
  br i1 %eq, label %next, label %no

next:                                             ; preds = %cmp
  %i2 = add i64 %i, 1
  br label %loop

yes:                                              ; preds = %loop
  ret i8 1

no:                                               ; preds = %cmp, %entry
  ret i8 0
}

; Function Attrs: noreturn
declare hidden void @npk_heap_bad() #0

declare hidden ptr @npk_alloc_internal(i64)

declare ptr @memcpy(ptr, ptr, i64)

; Function Attrs: nocallback nofree nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memcpy.p0.p0.i64(ptr noalias nocapture writeonly, ptr noalias nocapture readonly, i64, i1 immarg) #1

define { { ptr, i64, i64 }, i32 } @npk_string_concat({ ptr, i64, i64 } %a, { ptr, i64, i64 } %b) {
entry:
  %ap = extractvalue { ptr, i64, i64 } %a, 0
  %al = extractvalue { ptr, i64, i64 } %a, 1
  %bp = extractvalue { ptr, i64, i64 } %b, 0
  %bl = extractvalue { ptr, i64, i64 } %b, 1
  %qtw = load i64, ptr @npk_quarantine, align 8
  %qtwon = icmp ne i64 %qtw, 0
  br i1 %qtwon, label %qchk_a, label %qok

qchk_a:                                           ; preds = %entry
  %qa2 = icmp sgt i64 %al, 1
  br i1 %qa2, label %qld_a, label %qchk_b

qld_a:                                            ; preds = %qchk_a
  %qa0 = load i8, ptr %ap, align 1
  %qa1p = getelementptr i8, ptr %ap, i64 1
  %qa1 = load i8, ptr %qa1p, align 1
  %qab = icmp eq i8 %qa0, -86
  %qab1 = icmp eq i8 %qa1, -86
  %qhit_a = and i1 %qab, %qab1
  br i1 %qhit_a, label %qtrap, label %qchk_b

qchk_b:                                           ; preds = %qld_a, %qchk_a
  %qb2 = icmp sgt i64 %bl, 1
  br i1 %qb2, label %qld_b, label %qok

qld_b:                                            ; preds = %qchk_b
  %qb0 = load i8, ptr %bp, align 1
  %qb1p = getelementptr i8, ptr %bp, i64 1
  %qb1 = load i8, ptr %qb1p, align 1
  %qbb = icmp eq i8 %qb0, -86
  %qbb1 = icmp eq i8 %qb1, -86
  %qhit_b = and i1 %qbb, %qbb1
  br i1 %qhit_b, label %qtrap, label %qok

qtrap:                                            ; preds = %qld_b, %qld_a
  call void @npk_heap_bad()
  unreachable

qok:                                              ; preds = %qld_b, %qchk_b, %entry
  %n = add i64 %al, %bl
  %none = icmp eq i64 %n, 0
  br i1 %none, label %cempty, label %ccopy

cempty:                                           ; preds = %qok
  %cz0 = insertvalue { ptr, i64, i64 } zeroinitializer, ptr %ap, 0
  %cz1 = insertvalue { ptr, i64, i64 } %cz0, i64 0, 1
  %cz2 = insertvalue { ptr, i64, i64 } %cz1, i64 0, 2
  %czr0 = insertvalue { { ptr, i64, i64 }, i32 } zeroinitializer, { ptr, i64, i64 } %cz2, 0
  %czr1 = insertvalue { { ptr, i64, i64 }, i32 } %czr0, i32 0, 1
  ret { { ptr, i64, i64 }, i32 } %czr1

ccopy:                                            ; preds = %qok
  %p = call ptr @npk_alloc_internal(i64 %n)
  %0 = call ptr @memcpy(ptr %p, ptr %ap, i64 %al)
  %tail = getelementptr i8, ptr %p, i64 %al
  %1 = call ptr @memcpy(ptr %tail, ptr %bp, i64 %bl)
  %s0 = insertvalue { ptr, i64, i64 } zeroinitializer, ptr %p, 0
  %s1 = insertvalue { ptr, i64, i64 } %s0, i64 %n, 1
  %s2 = insertvalue { ptr, i64, i64 } %s1, i64 %n, 2
  %r0 = insertvalue { { ptr, i64, i64 }, i32 } zeroinitializer, { ptr, i64, i64 } %s2, 0
  %r1 = insertvalue { { ptr, i64, i64 }, i32 } %r0, i32 0, 1
  ret { { ptr, i64, i64 }, i32 } %r1
}

define { { ptr, i64, i64 }, i32 } @npk_int_to_string(i64 %v) {
entry:
  %buf = call ptr @npk_alloc_internal(i64 24)
  %isneg = icmp slt i64 %v, 0
  %neg = sub i64 0, %v
  %u0 = select i1 %isneg, i64 %neg, i64 %v
  %zero = icmp eq i64 %u0, 0
  br i1 %zero, label %just_zero, label %digits

just_zero:                                        ; preds = %entry
  %z = getelementptr i8, ptr %buf, i64 23
  store i8 48, ptr %z, align 1
  br label %sign

digits:                                           ; preds = %digits, %entry
  %i = phi i64 [ 24, %entry ], [ %i2, %digits ]
  %u = phi i64 [ %u0, %entry ], [ %u2, %digits ]
  %i2 = sub i64 %i, 1
  %q = udiv i64 %u, 10
  %m = urem i64 %u, 10
  %d = trunc i64 %m to i8
  %ch = add i8 %d, 48
  %dp = getelementptr i8, ptr %buf, i64 %i2
  store i8 %ch, ptr %dp, align 1
  %u2 = udiv i64 %u, 10
  %more = icmp ugt i64 %q, 0
  br i1 %more, label %digits, label %after

after:                                            ; preds = %digits
  br label %sign

sign:                                             ; preds = %after, %just_zero
  %start0 = phi i64 [ 23, %just_zero ], [ %i2, %after ]
  br i1 %isneg, label %put_sign, label %build

put_sign:                                         ; preds = %sign
  %sp = sub i64 %start0, 1
  %spp = getelementptr i8, ptr %buf, i64 %sp
  store i8 45, ptr %spp, align 1
  br label %build

build:                                            ; preds = %put_sign, %sign
  %start = phi i64 [ %start0, %sign ], [ %sp, %put_sign ]
  %len = sub i64 24, %start
  br label %rehome

rehome:                                           ; preds = %rehome_step, %build
  %ri = phi i64 [ 0, %build ], [ %rin, %rehome_step ]
  %rdone = icmp uge i64 %ri, %len
  br i1 %rdone, label %homed, label %rehome_step

rehome_step:                                      ; preds = %rehome
  %rsi = add i64 %start, %ri
  %rsp2 = getelementptr i8, ptr %buf, i64 %rsi
  %rb = load i8, ptr %rsp2, align 1
  %rdp = getelementptr i8, ptr %buf, i64 %ri
  store i8 %rb, ptr %rdp, align 1
  %rin = add i64 %ri, 1
  br label %rehome

homed:                                            ; preds = %rehome
  %s0 = insertvalue { ptr, i64, i64 } zeroinitializer, ptr %buf, 0
  %s1 = insertvalue { ptr, i64, i64 } %s0, i64 %len, 1
  %s2 = insertvalue { ptr, i64, i64 } %s1, i64 24, 2
  %r0 = insertvalue { { ptr, i64, i64 }, i32 } zeroinitializer, { ptr, i64, i64 } %s2, 0
  %r1 = insertvalue { { ptr, i64, i64 }, i32 } %r0, i32 0, 1
  ret { { ptr, i64, i64 }, i32 } %r1
}

define { { ptr, i64, i64 }, i32 } @npk_string_slice({ ptr, i64, i64 } %s, i64 %start, i64 %end) {
entry:
  %p = extractvalue { ptr, i64, i64 } %s, 0
  %l = extractvalue { ptr, i64, i64 } %s, 1
  %b1 = icmp ult i64 %end, %start
  %b2 = icmp ugt i64 %end, %l
  %bad = or i1 %b1, %b2
  br i1 %bad, label %err, label %ok

err:                                              ; preds = %entry
  %e0 = insertvalue { { ptr, i64, i64 }, i32 } zeroinitializer, { ptr, i64, i64 } zeroinitializer, 0
  %e1 = insertvalue { { ptr, i64, i64 }, i32 } %e0, i32 -34, 1
  ret { { ptr, i64, i64 }, i32 } %e1

ok:                                               ; preds = %entry
  %np = getelementptr i8, ptr %p, i64 %start
  %n = sub i64 %end, %start
  %none = icmp eq i64 %n, 0
  br i1 %none, label %empty, label %copy

empty:                                            ; preds = %ok
  %ez0 = insertvalue { ptr, i64, i64 } zeroinitializer, ptr %np, 0
  %ez1 = insertvalue { ptr, i64, i64 } %ez0, i64 0, 1
  %ez2 = insertvalue { ptr, i64, i64 } %ez1, i64 0, 2
  %ezr0 = insertvalue { { ptr, i64, i64 }, i32 } zeroinitializer, { ptr, i64, i64 } %ez2, 0
  %ezr1 = insertvalue { { ptr, i64, i64 }, i32 } %ezr0, i32 0, 1
  ret { { ptr, i64, i64 }, i32 } %ezr1

copy:                                             ; preds = %ok
  %body = call ptr @npk_alloc_internal(i64 %n)
  call void @llvm.memcpy.p0.p0.i64(ptr %body, ptr %np, i64 %n, i1 false)
  %s0 = insertvalue { ptr, i64, i64 } zeroinitializer, ptr %body, 0
  %s1 = insertvalue { ptr, i64, i64 } %s0, i64 %n, 1
  %s2 = insertvalue { ptr, i64, i64 } %s1, i64 %n, 2
  %r0 = insertvalue { { ptr, i64, i64 }, i32 } zeroinitializer, { ptr, i64, i64 } %s2, 0
  %r1 = insertvalue { { ptr, i64, i64 }, i32 } %r0, i32 0, 1
  ret { { ptr, i64, i64 }, i32 } %r1
}

define { ptr, i64, i64 } @npk_string_from_bytes(ptr %p, i64 %n) {
  %s0 = insertvalue { ptr, i64, i64 } zeroinitializer, ptr %p, 0
  %s1 = insertvalue { ptr, i64, i64 } %s0, i64 %n, 1
  %s2 = insertvalue { ptr, i64, i64 } %s1, i64 0, 2
  ret { ptr, i64, i64 } %s2
}

attributes #0 = { noreturn }
attributes #1 = { nocallback nofree nounwind willreturn memory(argmem: readwrite) }
