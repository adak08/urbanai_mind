# UrbanMind AI security

## Account boundary

Public sign-up creates a citizen account. The recipient sets a password after verifying the address. Passwords use Argon2id with 64 MiB, three passes and one lane. Verification and reset credentials are hashed in PostgreSQL, expire and are consumed once. Password reset and change revoke device sessions. Privileged password recovery retains the existing authenticator requirement. [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) · [OWASP account recovery](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html)

Browser access credentials last ten minutes. Refresh families have a fixed 14-day database expiry and rotate on use. Replaying a rotated credential revokes its family. Browser cookies are HttpOnly and become Secure with reserved prefixes in staging/production. Next.js checks the configured origin before cookie-authenticated mutations. Current browsers use Web Locks to coordinate refreshes across tabs. FastAPI independently checks current role, suspension, session expiry and MFA on protected requests. Legacy JWT verification is development-only, and browser token-entry forms have been removed. Keep FastAPI on the private network behind Next.js in deployment. [OWASP session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) · [OWASP CSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)

Administrator and official password sign-in requires TOTP. Staff invitations are deliberate administrator actions. Web role changes are limited to citizen/official and revoke sessions. Administrator onboarding is an operator command. Existing account IDs remain valid through explicit attachment of the verified recipient to the corresponding reporting account. Never assign an old account ID on the basis of a public email registration. Google OIDC uses Authlib, PKCE, state, nonce and verified Google token claims. It creates or signs in citizens only. Matching an existing email does not link identities automatically. [Authlib client documentation](https://docs.authlib.org/en/stable/oauth2/client/index.html)

## Deployment configuration

| Setting | Owner and use |
| --- | --- |
| `APP_ENV`, `APP_PUBLIC_ORIGIN` | Set on Next.js, FastAPI and the worker. Use distinct public HTTPS origins for staging and production. Configure trusted ingress and cap body sizes and authentication request rates. |
| `ACCOUNT_CRYPTO_KEY` | Server-only Fernet key for pending mail links, MFA and OAuth state. Generate separately in every environment and back it up in the secret store alongside the encrypted database backup. Do not replace it without planning re-enrollment and handling outstanding mail. |
| `ACCOUNT_MAIL_TRANSPORT` | Optional transport selector. Development defaults to private file capture. Setting `brevo` opts into live development email and keeps account verification mandatory. Staging and production require Brevo. |
| `BREVO_API_KEY`, `ACCOUNT_MAIL_FROM` | Live account mail through Brevo’s HTTPS transactional API. Store the API key in the API and worker secret store and set the sender to the address verified in Brevo. Authorize the worker's outbound address if Brevo IP security is enabled. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Optional server-only OAuth client. Register the exact redirect `<APP_PUBLIC_ORIGIN>/api/account/google/callback`. Use a separate OAuth client per environment. |

The database worker retries due mail with bounded backoff and retains terminal failures. App request logging records request ID, method and status. Role changes, suspension, password events, sign-in and refresh replays have an administrator-only audit trail. Use `/health/live` for process health and `/health/ready` for migration and database readiness. Account administrators can inspect recovery email queue health. Keep logs, capture directories, database archives and signing secrets in restricted storage.

## Operational acceptance

Run the documented backup tooling against an encrypted destination. Restore drills must use a new target database. A database archive does not include any externally stored photos or the encryption key. Back up those independently. Verify restore, role ownership, allowed origins, production cookies, nonce CSP, browser OAuth and Brevo delivery on staging before opening public registration.

Disable click tracking for account emails in Brevo so verification and reset links go directly to UrbanMind. Provider acceptance is recorded as sent by the local queue. Verify inbox delivery in the Brevo dashboard. [Brevo transactional email API](https://developers.brevo.com/reference/send-transac-email)

Remaining work includes formal penetration and load testing, trusted-ingress per-client throttling, a reviewed privileged MFA recovery process, external alerting and retention settings, and process isolation for untrusted document parsing. The built-in parser gates reject oversized content, cap OCR concurrency and disallow macro or embedded-file workbook payloads. They run in the API process.

Send security issues privately to the deployment operator. Include a redacted request ID and minimal reproduction details. Keep passwords, cookies, verification links, citizen photos and precise report coordinates out of issue trackers.
