package loader_test

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/cilium/ebpf"
)

// TestLoadCollectionSpecIfBuilt verifies the compiled BPF object parses when present (Linux CI builds `make bpf`).
func TestLoadCollectionSpecIfBuilt(t *testing.T) {
	root := filepath.Join("..", "..", "bin", "trace_agent.bpf.o")
	abs, err := filepath.Abs(root)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(abs); err != nil {
		t.Skip("BPF object not built; run `make bpf` in ebpf/: ", abs)
	}
	if _, err := ebpf.LoadCollectionSpec(abs); err != nil {
		t.Fatal(err)
	}
}
