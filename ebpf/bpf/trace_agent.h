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

struct event {
    __u32 pid;
    __u32 uid;
    __u64 timestamp_ns;
    __u32 event_type;
    char filename[MAX_FILENAME_LEN];
    char trace_id[MAX_TRACE_ID_LEN];
    __u32 fd;
    __u16 port;
    __u32 addr;
};

#endif
