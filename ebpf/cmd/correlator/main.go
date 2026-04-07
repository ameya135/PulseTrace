// Binary pulsetrace-ebpf-correlator reads BPF perf events and enriches them with trace context.
package main

import (
	"context"
	"log"
	"os"
	"os/signal"
	"syscall"
)

func main() {
	log.SetPrefix("pulsetrace-ebpf-correlator ")
	if os.Getenv("PULSETRACE_EBPF_ENABLED") != "true" {
		log.Println("PULSETRACE_EBPF_ENABLED is not true; exiting.")
		return
	}
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	redisURL := os.Getenv("PULSETRACE_REDIS_URL")
	if redisURL == "" {
		log.Println("PULSETRACE_REDIS_URL not set; correlator idle (BPF attach not implemented in stub).")
	}
	<-ctx.Done()
	log.Println("shutdown")
}
