/* SPDX-License-Identifier: GPL-2.0 OR BSD-3-Clause
 * BPF: minimal execve tracepoint → perf event (CO-RE friendly skeleton).
 */
#include <linux/bpf.h>
#include <linux/types.h>
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_tracing.h>

#include "trace_agent.h"

char LICENSE[] SEC("license") = "Dual BSD/GPL";

struct {
    __uint(type, BPF_MAP_TYPE_PERF_EVENT_ARRAY);
    __uint(key_size, sizeof(__u32));
    __uint(value_size, sizeof(__u32));
} events SEC(".maps");

SEC("tracepoint/syscalls/sys_enter_execve")
int trace_execve(void *ctx)
{
    struct event e = {};

    e.event_type = 1;
    e.pid = (__u32)(bpf_get_current_pid_tgid() >> 32);
    e.uid = (__u32)bpf_get_current_uid_gid();
    e.timestamp_ns = bpf_ktime_get_ns();
    bpf_perf_event_output(ctx, &events, BPF_F_CURRENT_CPU, &e, sizeof(e));
    return 0;
}
