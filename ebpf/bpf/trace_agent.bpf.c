/* SPDX-License-Identifier: GPL-2.0 OR BSD-3-Clause
 * BPF: execve, openat, connect, close tracepoints -> perf buffer.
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

static __always_inline void emit_event(void *ctx, __u32 ev_type, __u32 fd, __u16 port,
				       __u32 addr, const char *filename_user)
{
    struct event e = {};

    e.event_type = ev_type;
    e.pid = (__u32)(bpf_get_current_pid_tgid() >> 32);
    e.uid = (__u32)bpf_get_current_uid_gid();
    e.timestamp_ns = bpf_ktime_get_ns();
    e.fd = fd;
    e.port = port;
    e.addr = addr;
    if (filename_user)
        bpf_probe_read_user_str(e.filename, sizeof(e.filename), filename_user);
    bpf_perf_event_output(ctx, &events, BPF_F_CURRENT_CPU, &e, sizeof(e));
}

SEC("tracepoint/syscalls/sys_enter_execve")
int trace_execve(struct trace_event_raw_sys_enter *ctx)
{
    const char *filename = (const char *)ctx->args[0];
    emit_event(ctx, 1, 0, 0, 0, filename);
    return 0;
}

SEC("tracepoint/syscalls/sys_enter_openat")
int trace_openat(struct trace_event_raw_sys_enter *ctx)
{
    const char *filename = (const char *)ctx->args[1];
    emit_event(ctx, 2, 0, 0, 0, filename);
    return 0;
}

SEC("tracepoint/syscalls/sys_enter_connect")
int trace_connect(struct trace_event_raw_sys_enter *ctx)
{
    __u32 fd = (__u32)ctx->args[0];
    void *addr_user = (void *)ctx->args[1];
    __u16 port = 0;
    __u32 ipv4 = 0;

    /* struct sockaddr_in minimal read */
    __u16 family = 0;
    bpf_probe_read_user(&family, sizeof(family), addr_user);
    if (family == AF_INET) {
        /* port at offset 2 BE, addr at offset 4 BE */
        __be16 port_be = 0;
        bpf_probe_read_user(&port_be, sizeof(port_be), (char *)addr_user + 2);
        port = __builtin_bswap16(port_be);
        __be32 addr_be = 0;
        bpf_probe_read_user(&addr_be, sizeof(addr_be), (char *)addr_user + 4);
        ipv4 = __builtin_bswap32(addr_be);
    }
    emit_event(ctx, 3, fd, port, ipv4, NULL);
    return 0;
}

SEC("tracepoint/syscalls/sys_enter_close")
int trace_close(struct trace_event_raw_sys_enter *ctx)
{
    __u32 fd = (__u32)ctx->args[0];
    emit_event(ctx, 4, fd, 0, 0, NULL);
    return 0;
}
