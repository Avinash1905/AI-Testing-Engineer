# Security

## Controls Implemented

- **Security headers**: Every FastAPI response receives `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Cache-Control: no-store`.
- **Rate limiting**: Thread-safe sliding-window limiter (`InMemoryRateLimiter`) returns HTTP `429` when a client exceeds the configured per-minute budget.
- **Request correlation**: Every request propagates or generates an `X-Request-ID` header for audit trails.
- **Non-root containers**: Both `infra/Dockerfile` and `infra/k8s/deployment.yaml` run the service as an unprivileged user (`UID 1000`).
- **Static analysis**: `.github/workflows/security-scan.yml` runs `bandit` on pushes and weekly schedules.
- **Dependency updates**: `.github/dependabot.yml` tracks `pip`, `npm`, and `github-actions` updates.

## Reporting Vulnerabilities

Do not open public issues for suspected vulnerabilities. Contact repository maintainers directly with reproduction details and affected version information.
