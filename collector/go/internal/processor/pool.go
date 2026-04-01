package processor

import "sync"

// SpanPool recycles span map allocations to reduce GC pressure.
type SpanPool struct {
	pool sync.Pool
}

func NewSpanPool() *SpanPool {
	return &SpanPool{
		pool: sync.Pool{
			New: func() interface{} {
				return make(map[string]interface{}, 16)
			},
		},
	}
}

func (p *SpanPool) Get() map[string]interface{} {
	return p.pool.Get().(map[string]interface{})
}

func (p *SpanPool) Put(m map[string]interface{}) {
	for k := range m {
		delete(m, k)
	}
	p.pool.Put(m)
}
