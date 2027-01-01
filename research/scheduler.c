// Read back Linux scheduling choices in a fresh process per request.
// Only the child changes its own attributes. Run as an ordinary user.
#define _GNU_SOURCE
#include <errno.h>
#include <linux/sched.h>
#include <linux/sched/types.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

static int request(unsigned policy, unsigned long long runtime) {
    struct sched_attr attr = { .size = sizeof attr, .sched_policy = policy,
                               .sched_runtime = runtime };
    struct sched_attr seen = {0};
    if (syscall(SYS_sched_getattr, 0, &seen, sizeof seen, 0) < 0) {
        perror("sched_getattr");
        return 1;
    }
    attr.sched_nice = seen.sched_nice;
    printf("policy %u, request %llu ns", policy, runtime);
    if (syscall(SYS_sched_setattr, 0, &attr, 0) < 0) {
        printf(" -> errno %d\n", errno);
        return 0;
    }
    if (syscall(SYS_sched_getattr, 0, &seen, sizeof seen, 0) < 0) {
        perror("sched_getattr");
        return 1;
    }
    printf(" -> policy %u, runtime %llu ns\n", seen.sched_policy, seen.sched_runtime);
    return 0;
}

static int trial(unsigned policy, unsigned long long runtime) {
    pid_t child = fork();
    if (child < 0) {
        perror("fork");
        return 1;
    }
    if (child == 0) exit(request(policy, runtime));
    int status;
    if (waitpid(child, &status, 0) != child || !WIFEXITED(status)) return 1;
    return WEXITSTATUS(status);
}

int main(void) {
    unsigned long long samples[] = {0, 1, 100000, 2000000, 1000000000};
    for (size_t i = 0; i < sizeof samples / sizeof *samples; ++i) {
        if (trial(SCHED_NORMAL, samples[i])) return 1;
    }
    if (trial(SCHED_BATCH, 2000000)) return 1;
    return trial(SCHED_EXT, 0);
}
