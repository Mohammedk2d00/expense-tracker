# Security

Please report vulnerabilities privately through GitHub's **"Report a vulnerability"** button on the
Security tab of this repository, not in a public issue.

## How the app protects accounts and data

- **No public sign-up.** The first account is the admin; the admin creates every other account.
- **Passwords** are hashed with scrypt (N=2^17, r=8, p=1, random salt), at least 12 characters, compared in constant
  time; unknown usernames take as long as wrong passwords. At most two hashes run at once (memory-exhaustion guard).
- **Two-factor sign-in** (TOTP, RFC 6238) is required for the admin and optional for others; codes can't be reused.
- **Sessions**: 256-bit random tokens, stored only as SHA-256 hashes, in an `HttpOnly`, `Secure`, `SameSite=Strict`,
  `__Secure-` cookie scoped to the app's path; idle timeout 24 h, absolute 7 days; sign out everywhere.
- **Lockout** per username after repeated failures (waits grow to 15 minutes). Error messages never say which part
  was wrong.
- **Authorization**: every `/api` route requires a session by default; every query is scoped to the signed-in person,
  and other people's ids answer 404. Tests try every route without a session and cross-account access.
- **Browser hardening**: strict Content-Security-Policy (`script-src 'self'`, `frame-ancestors 'none'`), Origin check on
  state-changing requests, `nosniff`, `no-referrer`, `no-store` on API responses; API docs disabled in production.
- **SQL**: user input only through `?` placeholders.
- **Server**: systemd sandbox (read-only system, write access only to the data folder, no privileges, memory cap),
  listening only where the reverse proxy can reach it.
