.PHONY: bpf correlator clean test

BPF_CLANG ?= clang
BPF_CFLAGS ?= -O2 -g -target bpf -D__BPF__ -Wall -Werror

bpf:
	@mkdir -p bin
	$(BPF_CLANG) $(BPF_CFLAGS) -c bpf/trace_agent.bpf.c -o bin/trace_agent.bpf.o

correlator:
	@mkdir -p bin
	go build -o bin/pulsetrace-ebpf-correlator ./cmd/correlator/

test:
	go test ./... -v

clean:
	rm -rf bin/
