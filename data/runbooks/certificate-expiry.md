# TLS certificate expired or expiring

Runbook ID: certificate-expiry | Area: security / networking | Default severity: SEV1 if expired, SEV3 if expiring in < 14 days

## Symptoms
- Clients fail with `x509: certificate has expired or is not yet valid`, `SSL_ERROR_EXPIRED_CERT_ALERT`, `CERT_HAS_EXPIRED`, or `certificate verify failed`.
- Browsers show "Your connection is not private" (NET::ERR_CERT_DATE_INVALID).
- Service-to-service calls over mTLS fail suddenly at a specific time, with no deploy.
- Alert: `CertificateExpiringSoon` from blackbox exporter or cert-manager.

## Likely causes
- Automatic renewal failed (cert-manager / ACME challenge failing, DNS or HTTP-01 blocked).
- Certificate was renewed but the service did not reload it (old cert still in memory).
- Internal CA or intermediate certificate expired.
- Clock skew on the client makes a valid certificate look expired.

## Diagnosis
1. `openssl s_client -connect host:443 -servername host </dev/null | openssl x509 -noout -dates`
2. `kubectl get certificate -A` and `kubectl describe certificate <name>` for cert-manager status.
3. Check the cert-manager logs and the `CertificateRequest` / `Order` / `Challenge` objects.
4. Compare the expiry of the served cert with the one in the Kubernetes secret (reload problem?).
5. Check `date` on failing clients for clock skew.

## Mitigation
- Trigger renewal: `cmctl renew <certificate>` and fix the failing ACME challenge.
- If the new cert exists in the secret: restart or reload the pods / ingress controller.
- Emergency: upload a manually issued certificate to the secret.

## Remediation proposal
- Action: force certificate renewal, then rolling restart of the ingress controller.
- Risk: low to medium. Restart may drop in-flight connections briefly.
- Rollback: restore the previous secret version (only useful if the new cert is wrong).

## Escalation
Expired production certificate is SEV1: page the platform/security on-call.
