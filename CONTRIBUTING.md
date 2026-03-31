# Contributing to PulseTrace

Welcome! This guide covers the development setup and contribution workflow for PulseTrace.

## Prerequisites

- **Python** 3.11 or later
- **Go** 1.22 or later
- **Node.js** 20 or later
- **Docker Desktop** (24+)
- **Git**

## Development Setup

### 1. Clone the repository

```bash
git clone https://github.com/<org>/pulsetrace
cd pulsetrace
```

### 2. Install pre-commit hooks

```bash
pip install pre-commit
pre-commit install
```

This ensures code quality checks run automatically before each commit.

### 3. Python Environment

Each SDK and service has its own development requirements. To set up a Python virtual environment:

```bash
# Create a virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies (once structure is in place)
pip install -e sdks/pulsetrace-core
pip install -e sdks/pulsetrace-langgraph
# ... etc
```

### 4. Go Environment

Ensure Go is installed and your GOPATH is configured:

```bash
go version  # Should be 1.22+
```

The collector service lives in `collector/go/`.

### 5. Node.js Environment

For dashboard development:

```bash
node --version  # Should be v20+
cd dashboard
npm install
npm run dev
```

## Code Quality

### Linting and Formatting

- **Python**: Ruff (linting + formatting), mypy (type checking)
- **Go**: golangci-lint
- **Dashboard (TypeScript)**: ESLint and TypeScript type checking will be configured as part of Task 1.12 (React Dashboard). Until then, dashboard linting is not included in pre-commit hooks.

These run automatically via pre-commit. To run manually:

```bash
# Python
pre-commit run ruff --all-files
pre-commit run mypy --all-files

# Go
cd collector/go
golangci-lint run ./...
```

## Commit Message Conventions

We follow conventional commits:

```
<type>(<scope>): <subject>

<body>

<footer>
```

### Types

- `feat`: A new feature
- `fix`: A bug fix
- `docs`: Documentation updates
- `refactor`: Code refactoring without feature changes
- `test`: Adding or updating tests
- `chore`: Build, CI, or dependency updates

### Examples

```bash
git commit -m "feat(sdk-core): implement SpanEmitter protocol"
git commit -m "fix(collector): handle malformed OTLP messages"
git commit -m "chore: upgrade ruff to 0.4.0"
```

## Testing

### Python

```bash
pytest sdks/pulsetrace-core/tests/
pytest analyzer/tests/
```

### Go

```bash
cd collector/go
go test ./...
go test -v ./...  # Verbose output
```

## Docker

To build and test services in isolation:

```bash
docker build -t pulsetrace-collector collector/
docker build -t pulsetrace-api api/
```

The full stack can be brought up via docker-compose (once ready):

```bash
docker compose up
```

## Branch Naming

Use descriptive branch names:

```
feature/sdk-autogen
bugfix/collector-memory-leak
docs/architecture-overview
spike/tier4-llm-integration
```

## Pull Requests

1. Create a feature branch
2. Make your changes
3. Ensure all tests pass locally
4. Push and open a PR with a clear description
5. Address feedback from reviewers

## Architecture Overview

See [ARCHITECTURE.md](../ARCHITECTURE.md) for the system design, service boundaries, and data flow.

## Questions?

Open an issue or start a discussion in the repository. We're happy to help!
