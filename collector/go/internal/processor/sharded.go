package processor

import (
	"fmt"
	"hash/fnv"
	"os"
	"runtime"
	"strconv"
	"strings"
	"time"
)

// ShardedBatchers routes spans to N batchers by traceId hash so each trace stays ordered per shard.
type ShardedBatchers struct {
	shards []*Batcher
	n      int
}

func batchShardCount() int {
	s := strings.TrimSpace(os.Getenv("PULSETRACE_BATCH_SHARDS"))
	if s == "" {
		n := runtime.NumCPU()
		if n < 1 {
			return 1
		}
		return n
	}
	n, err := strconv.Atoi(s)
	if err != nil || n < 1 {
		return 1
	}
	return n
}

func maxPerShard() int {
	s := strings.TrimSpace(os.Getenv("PULSETRACE_BATCH_MAX_PER_SHARD"))
	if s == "" {
		return 500
	}
	n, err := strconv.Atoi(s)
	if err != nil || n < 1 {
		return 500
	}
	return n
}

func NewShardedBatchers(pub Publisher, window time.Duration) *ShardedBatchers {
	n := batchShardCount()
	max := maxPerShard()
	shards := make([]*Batcher, n)
	for i := 0; i < n; i++ {
		shards[i] = NewBatcher(pub, window, max)
	}
	return &ShardedBatchers{shards: shards, n: n}
}

func hashTraceID(v interface{}) uint32 {
	s := fmt.Sprint(v)
	h := fnv.New32a()
	_, _ = h.Write([]byte(s))
	return h.Sum32()
}

func (s *ShardedBatchers) Add(span map[string]interface{}) {
	tid := span["traceId"]
	idx := int(hashTraceID(tid) % uint32(s.n))
	s.shards[idx].Add(span)
}
