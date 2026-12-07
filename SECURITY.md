# Security Policy

## Supported versions

Security fixes are applied to the current main branch. Old snapshots and forks
are not guaranteed to receive updates.

## Reporting a vulnerability

Do not publish exploitable details in a public issue. Use GitHub private
vulnerability reporting for this repository when available. Otherwise contact
the repository maintainer privately through the contact information on GitHub.

Include the affected commit, environment, impact, reproducible steps, and
suggested mitigation. Do not include credentials, personal data, or production
database dumps. Please allow reasonable time to investigate before disclosure.

## Deployment hardening

- Keep dependencies updated and review security advisories.
- Never commit secrets, personal data, or production databases.
- Restrict CORS to known origins if cross-origin access is enabled.
- Put administrative operations behind authentication; never expose crawler controls anonymously.
- Keep the crawler domain allowlist enabled and block private/reserved IP ranges.
- Use HTTPS and persistent, access-controlled storage.
- Apply request limits and monitor logs for abuse.
