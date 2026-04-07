// Package loader loads BPF programs, attaches tracepoints, and reads perf events.
package loader

import (
	"bytes"
	"context"
	"encoding/binary"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"github.com/cilium/ebpf"
	"github.com/cilium/ebpf/link"
	"github.com/cilium/ebpf/perf"

	"github.com/pulsetrace/pulsetrace/ebpf/correlator"
)

// sizeof(struct event) in bpf/trace_agent.h — packed layout.
const rawKernelEventSize = 352

// Loader manages BPF attachment and perf ring consumption.
type Loader struct {
	coll   *ebpf.Collection
	links  []link.Link
	reader *perf.Reader
}

// Close detaches programs and closes the perf reader.
func (l *Loader) Close() error {
	var errs []error
	if l.reader != nil {
		errs = append(errs, l.reader.Close())
	}
	for _, lk := range l.links {
		errs = append(errs, lk.Close())
	}
	if l.coll != nil {
		l.coll.Close()
	}
	return errors.Join(errs...)
}

// BPFObjectPath returns path to trace_agent.bpf.o (env PULSETRACE_BPF_OBJECT or ./bin relative to cwd).
func BPFObjectPath() string {
	if p := os.Getenv("PULSETRACE_BPF_OBJECT"); p != "" {
		return p
	}
	return filepath.Join("bin", "trace_agent.bpf.o")
}

// Attach loads BPF from objectPath, attaches tracepoints, opens perf reader.
func Attach(objectPath string) (*Loader, error) {
	spec, err := ebpf.LoadCollectionSpec(objectPath)
	if err != nil {
		return nil, fmt.Errorf("load BPF spec %s: %w", objectPath, err)
	}
	coll, err := ebpf.NewCollection(spec)
	if err != nil {
		return nil, fmt.Errorf("load BPF collection: %w", err)
	}

	attach := []struct {
		group string
		name  string
		prog  string
	}{
		{"syscalls", "sys_enter_execve", "trace_execve"},
		{"syscalls", "sys_enter_openat", "trace_openat"},
		{"syscalls", "sys_enter_connect", "trace_connect"},
		{"syscalls", "sys_enter_close", "trace_close"},
	}

	var links []link.Link
	for _, a := range attach {
		p := coll.Programs[a.prog]
		if p == nil {
			coll.Close()
			return nil, fmt.Errorf("missing BPF program %q", a.prog)
		}
		lk, err := link.Tracepoint(a.group, a.name, p, nil)
		if err != nil {
			for _, x := range links {
				_ = x.Close()
			}
			coll.Close()
			return nil, fmt.Errorf("attach tracepoint %s/%s: %w", a.group, a.name, err)
		}
		links = append(links, lk)
	}

	events := coll.Maps["events"]
	if events == nil {
		for _, x := range links {
			_ = x.Close()
		}
		coll.Close()
		return nil, errors.New("BPF map 'events' not found")
	}

	rd, err := perf.NewReader(events, 64*1024)
	if err != nil {
		for _, x := range links {
			_ = x.Close()
		}
		coll.Close()
		return nil, fmt.Errorf("perf reader: %w", err)
	}

	return &Loader{coll: coll, links: links, reader: rd}, nil
}

// ReadLoop calls fn for each decoded kernel event until ctx is cancelled or reader closes.
func (l *Loader) ReadLoop(ctx context.Context, fn func(*correlator.KernelEvent) error) error {
	done := make(chan struct{})
	defer close(done)
	go func() {
		select {
		case <-ctx.Done():
			_ = l.reader.Close()
		case <-done:
		}
	}()
	for {
		record, err := l.reader.Read()
		if err != nil {
			if errors.Is(err, perf.ErrClosed) {
				return nil
			}
			if ctx.Err() != nil {
				return ctx.Err()
			}
			return err
		}
		if record.LostSamples > 0 {
			continue
		}
		buf := record.RawSample
		if len(buf) < rawKernelEventSize {
			continue
		}
		ke := decodeRawEvent(buf[:rawKernelEventSize])
		if err := fn(ke); err != nil {
			return err
		}
		runtime.KeepAlive(record)
	}
}

func decodeRawEvent(buf []byte) *correlator.KernelEvent {
	var fn [256]byte
	copy(fn[:], buf[32:32+256])
	return &correlator.KernelEvent{
		PID:       int(binary.LittleEndian.Uint32(buf[0:4])),
		EventType: int(binary.LittleEndian.Uint32(buf[16:20])),
		Filename:  cstr(fn[:]),
		Timestamp: time.Unix(0, int64(binary.LittleEndian.Uint64(buf[8:16]))),
		FD:        binary.LittleEndian.Uint32(buf[20:24]),
		Port:      binary.LittleEndian.Uint16(buf[24:26]),
		Addr:      binary.LittleEndian.Uint32(buf[28:32]),
	}
}

func cstr(b []byte) string {
	i := bytes.IndexByte(b, 0)
	if i < 0 {
		return strings.TrimSpace(string(bytes.TrimRight(b, "\x00")))
	}
	return string(b[:i])
}
