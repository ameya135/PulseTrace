#ifndef TRACE_AGENT_H
#define TRACE_AGENT_H

#if defined(__BPF__)
#include <linux/types.h>
#else
#include <stdint.h>
typedef uint32_t __u32;
typedef uint64_t __u64;
typedef uint16_t __u16;
#endif

#define MAX_FILENAME_LEN 256
#define MAX_TRACE_ID_LEN 64

/* Must match Go rawEvent layout in internal/loader/loader.go */
struct event {
    __u32 pid;
    __u32 uid;
    __u64 timestamp_ns;
    __u32 event_type;
    __u32 fd; /* close fd, or connect fd */
    __u16 port;
    __u16 _pad0;
    __u32 addr; /* IPv4 host-order after bpf parse, or 0 */
    char filename[MAX_FILENAME_LEN];
    char trace_id[MAX_TRACE_ID_LEN];
} __attribute__((packed));

/* Linux trace_event_raw_sys_enter layout (kernel 5.4+) */
struct trace_event_raw_sys_enter {
    unsigned short common_type;
    unsigned char common_flags;
    unsigned char common_preempt_count;
    int common_pid;
    long int id;
    unsigned long args[6];
};

#ifndef AF_INET
#define AF_INET 2
#endif

#endif
