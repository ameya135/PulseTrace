// Package api exposes HTTP registration for PID → trace/span mapping.
package api

import (
	"encoding/json"
	"log"
	"net/http"
	"strconv"
	"strings"

	"github.com/pulsetrace/pulsetrace/ebpf/correlator"
)

// RegisterRequest is the JSON body for POST /register.
type RegisterRequest struct {
	PID     int    `json:"pid"`
	TraceID string `json:"trace_id"`
	SpanID  string `json:"span_id"`
}

// RegisterServer serves PID registration for the eBPF correlator.
type RegisterServer struct {
	corr *correlator.Correlator
	mux  *http.ServeMux
}

// NewRegisterServer returns an HTTP handler for registration endpoints.
func NewRegisterServer(c *correlator.Correlator) http.Handler {
	s := &RegisterServer{corr: c, mux: http.NewServeMux()}
	s.mux.HandleFunc("POST /register", s.handlePost)
	s.mux.HandleFunc("DELETE /register/{pid}", s.handleDelete)
	return s.mux
}

func (s *RegisterServer) handlePost(w http.ResponseWriter, r *http.Request) {
	var req RegisterRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		http.Error(w, err.Error(), http.StatusBadRequest)
		return
	}
	if req.PID <= 0 || req.TraceID == "" || req.SpanID == "" {
		http.Error(w, "pid, trace_id, span_id required", http.StatusBadRequest)
		return
	}
	s.corr.RegisterTraceContext(req.PID, req.TraceID, req.SpanID)
	w.WriteHeader(http.StatusNoContent)
}

func (s *RegisterServer) handleDelete(w http.ResponseWriter, r *http.Request) {
	pidStr := strings.TrimSpace(r.PathValue("pid"))
	pid, err := strconv.Atoi(pidStr)
	if err != nil || pid <= 0 {
		http.Error(w, "invalid pid", http.StatusBadRequest)
		return
	}
	s.corr.DeregisterTraceContext(pid)
	w.WriteHeader(http.StatusNoContent)
}

// ListenAndServe starts the registration HTTP server on addr (e.g. ":8080").
func ListenAndServe(addr string, h http.Handler) error {
	log.Printf("eBPF registration API listening on %s", addr)
	return http.ListenAndServe(addr, h)
}
