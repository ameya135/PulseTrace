package main

import (
	"log"
	"net/http"
	"net/url"
	"os"
	"strconv"
	"strings"
	"time"

	"github.com/prometheus/client_golang/prometheus/promhttp"
	"github.com/pulsetrace/collector/internal/config"
	"github.com/pulsetrace/collector/internal/processor"
	"github.com/pulsetrace/collector/internal/publisher"
	"github.com/pulsetrace/collector/internal/receiver"
)

func main() {
	redisAddr := resolveRedisAddr()
	httpPort := getenv("PULSETRACE_HTTP_PORT", "4318")
	grpcPort := getenvInt("PULSETRACE_GRPC_PORT", 4317)

	pub := publisher.NewRedisPublisher(redisAddr)
	asyncPub := processor.NewAsyncPublisher(pub)
	batchWindow := time.Duration(getenvBatchWindowMs("PULSETRACE_BATCH_WINDOW_MS", 100)) * time.Millisecond
	sharded := processor.NewShardedBatchers(asyncPub, batchWindow)
	procs := config.LoadSpanProcessors()
	sink := processor.NewProcessorChain(sharded, procs)
	httpRecv := receiver.NewHTTPReceiverWithBatcher(sink)

	// Start gRPC server (same sink as HTTP — shared processor + batch pipeline)
	_, err := receiver.ServeGRPCWithBatcher(sink, grpcPort)
	if err != nil {
		log.Fatalf("failed to start gRPC server: %v", err)
	}
	log.Printf("gRPC receiver listening on :%d", grpcPort)

	// HTTP routes
	mux := http.NewServeMux()
	mux.HandleFunc("/v1/traces", httpRecv.HandleHTTP)
	mux.HandleFunc("/health", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"status":"ok","service":"collector-go"}`))
	})
	mux.Handle("/metrics", promhttp.Handler())

	addr := ":" + httpPort
	log.Printf("HTTP collector listening on %s", addr)
	if err := http.ListenAndServe(addr, mux); err != nil {
		log.Fatalf("HTTP server error: %v", err)
	}
}

// resolveRedisAddr prefers PULSETRACE_REDIS_URL (e.g. redis://redis:6379/0) then PULSETRACE_REDIS_ADDR.
func resolveRedisAddr() string {
	if raw := strings.TrimSpace(os.Getenv("PULSETRACE_REDIS_URL")); raw != "" {
		u, err := url.Parse(raw)
		if err == nil && u.Host != "" {
			return u.Host
		}
	}
	return getenv("PULSETRACE_REDIS_ADDR", "redis:6379")
}

func getenv(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

func getenvInt(key string, fallback int) int {
	if v := os.Getenv(key); v != "" {
		if n, err := strconv.Atoi(v); err == nil {
			return n
		}
	}
	return fallback
}

func getenvBatchWindowMs(key string, fallback int) int {
	if v := os.Getenv(key); v != "" {
		if n, err := strconv.Atoi(v); err == nil && n > 0 {
			return n
		}
	}
	return fallback
}
