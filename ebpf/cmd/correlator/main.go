// Binary pulsetrace-ebpf-correlator loads BPF, serves PID registration, publishes to Redis.
package main

import (
	"context"
	"log"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"

	"github.com/pulsetrace/pulsetrace/ebpf/correlator"
	"github.com/pulsetrace/pulsetrace/ebpf/internal/api"
	"github.com/pulsetrace/pulsetrace/ebpf/internal/loader"
	"github.com/pulsetrace/pulsetrace/ebpf/internal/publisher"
)

func main() {
	log.SetPrefix("pulsetrace-ebpf-correlator ")
	if os.Getenv("PULSETRACE_EBPF_ENABLED") != "true" {
		log.Println("PULSETRACE_EBPF_ENABLED is not true; exiting.")
		return
	}

	c := correlator.New()
	pub, err := publisher.NewKernelPublisherFromEnv()
	if err != nil {
		log.Fatalf("redis client: %v", err)
	}

	regAddr := os.Getenv("PULSETRACE_EBPF_REGISTER_ADDR")
	if regAddr == "" {
		regAddr = ":8080"
	}
	go func() {
		h := api.NewRegisterServer(c)
		if err := api.ListenAndServe(regAddr, h); err != nil {
			log.Fatalf("registration API: %v", err)
		}
	}()

	bpfPath := loader.BPFObjectPath()
	if p, err := filepath.Abs(bpfPath); err == nil {
		bpfPath = p
	}
	log.Printf("loading BPF object from %s", bpfPath)
	ldr, err := loader.Attach(bpfPath)
	if err != nil {
		log.Fatalf("BPF attach: %v", err)
	}
	defer ldr.Close()

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	log.Println("eBPF correlator running; publishing to " + publisher.StreamKernelEvents)
	err = ldr.ReadLoop(ctx, func(ke *correlator.KernelEvent) error {
		en := c.Correlate(ke)
		return pub.PublishEnriched(ctx, en)
	})
	if err != nil && ctx.Err() == nil {
		log.Printf("read loop ended: %v", err)
	}
	log.Println("shutdown")
}
