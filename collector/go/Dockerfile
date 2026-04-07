FROM golang:1.22 AS builder
WORKDIR /build
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -o collector ./main.go

FROM gcr.io/distroless/static:nonroot
COPY --from=builder /build/collector /collector
EXPOSE 4317 4318
ENTRYPOINT ["/collector"]
