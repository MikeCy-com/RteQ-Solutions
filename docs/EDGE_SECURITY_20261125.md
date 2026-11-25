# Edge security and public payment verification — 25 November 2026

## Proposed protections

Both deployment profiles have the same TLS API middleware policy. Traefik rate limiting uses its default direct peer address, never an arbitrary caller-provided header. Normal API traffic has an average budget of 30 requests/second per peer, burst 100, and 64 in-flight requests per host. Exact POST paths for Stripe and Revolut signed webhooks have a separate router (priority 120, above the API router's 100), with 60 requests/second per peer, burst 120, and 32 in-flight requests per host. Signature verification and replay/idempotency controls in the backend are unchanged. These limits are deliberately configurable by changing the deployment labels after capacity testing. They are per proxy instance, not distributed limits or a guarantee against DDoS.

The API startup launcher accepts one to eight exact proxy peer IP addresses. Wildcards, CIDR ranges, hostnames, unspecified/multicast addresses and invalid input are rejected. The previous broad private-network forwarded-header allowance is removed. Compose requires RTEQ_TRUSTED_PROXY_IPS to be set explicitly; standalone development defaults to loopback. Never fill this value with a guessed IP, public client IP, entire network or wildcard. Uvicorn 0.25 uses exact peer address matching.

The public payment status endpoint now limits reads to 60/minute per client address (IPv6 /64), rejects malformed/oversized identifiers, and reserves a 30-second atomic refresh cooldown against the canonical stored payment record. The provider budget is 120 requests/minute per provider from this endpoint. Exhausted provider budgets and normal cooldowns return the last recorded state, not fabricated success. Signed webhooks remain authoritative and independent of these polling budgets. Existing redirect identifiers are supported. All limits are fixed-window or token-bucket ceilings, not precise rolling-window quotas.

## Required pre-deployment acceptance

- Identify the actual Traefik instance and its stable direct peer IP on rteq_proxy using a read-only inspection on the VPS. Configure RTEQ_TRUSTED_PROXY_IPS in the private deployment environment. A stale address can cause client-IP attribution to collapse to the proxy address and legitimate users to share application rate limits. An empty or malformed setting prevents the new deployment from starting. Keep current configuration until the replacement is verified.
- Verify Traefik's entrypoint forwardedHeaders.insecure is false. If an upstream CDN/load balancer exists, explicitly verify its trusted address ranges, sanitization behavior, origin firewall and peer attribution. This patch intentionally does not guess CDN topology, trust arbitrary X-Forwarded-For values or change Hostinger's external proxy project.
- Validate both Compose profiles with docker compose config, confirm middleware availability on the installed Traefik version, inspect effective routers, confirm apex/www TLS and health, and verify that normal API and webhook routing still work. Use authorized disposable staging traffic, test false forwarded headers, unrelated containers, shared NAT clients, IPv6 peers, legitimate concurrent users, overload and recovery. Verify no public API/database/scanner port bypasses the proxy. Do not load-test live customer services.
- Use sandbox Stripe/Revolut sessions and signed test notifications. Confirm polling the same record via either identifier cannot repeatedly trigger provider retrieval, multiple concurrent callers share the cooldown, payment confirmation arrives through signed webhooks, and provider failures/budget exhaustion preserve pending state. Review indexes and load on rate-limit collections. Do not use live payment credentials for testing.
- Configure external WAF/DDoS protection, origin-only ingress and alerting with the actual VPS/network provider. Do not expose the Traefik dashboard or Docker socket. No public routes other than the existing payment POST paths are introduced by the new router.
- Confirm exact IP trust is still correct after recreating Traefik. Integrate overlapping Compose/API changes in #42, #44, #45 and #46 before the full staging run. CI issue #38 remains unresolved.

## Verification

27 isolated Python regression cases passed locally. The local proxy policy, payment status policy and test module Git blob SHA-1 values exactly match the committed files. Two Compose tests were deselected locally; equivalent static assertions were checked against both committed Compose files. The complete application, actual MongoDB concurrency, real proxy behavior and signed sandbox payment flow are not verified. No server, firewall, DNS, payment credentials, or production database was changed.

References:
- https://doc.traefik.io/traefik/reference/routing-configuration/http/middlewares/ratelimit/
- https://doc.traefik.io/traefik/reference/routing-configuration/http/middlewares/inflightreq/
