package receiver

import (
	"github.com/prometheus/client_golang/prometheus"
)

var (
	spansDroppedTotal = prometheus.NewCounterVec(
		prometheus.CounterOpts{
			Name: "pt_spans_dropped_total",
			Help: "Spans dropped during OTLP HTTP ingest, by reason",
		},
		[]string{"reason"},
	)
	ingestDurationSeconds = prometheus.NewHistogramVec(
		prometheus.HistogramOpts{
			Name:    "pt_collector_ingest_duration_seconds",
			Help:    "Time to accept OTLP HTTP /v1/traces requests (parse + enqueue)",
			Buckets: prometheus.ExponentialBuckets(0.00005, 2, 18),
		},
		[]string{"codec"},
	)
)

func init() {
	prometheus.MustRegister(spansDroppedTotal)
	prometheus.MustRegister(ingestDurationSeconds)
}

func incSpanDropped(reason string) {
	spansDroppedTotal.WithLabelValues(reason).Inc()
}

func observeIngest(codec string, seconds float64) {
	ingestDurationSeconds.WithLabelValues(codec).Observe(seconds)
}
