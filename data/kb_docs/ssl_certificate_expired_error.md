
# File Name
ssl_certificate_expired_error.md

# Issue Title
SSL/TLS Certificate Expired – Secure Website or Application Connection Failure

# Detection Signatures (Logs & Error Popups)
Common symptoms include:
- "NET::ERR_CERT_DATE_INVALID"
- "Your connection is not private."
- "The certificate has expired."
- "SSL certificate problem: certificate has expired."
- "Secure connection failed."
- Applications reject HTTPS connections because certificate validation fails.

Windows users may find Schannel errors in Event Viewer under Windows Logs > System. macOS users can inspect related application and security events using Console.app.

# Severity & Impact
**Severity: High**

Expired certificates can prevent secure access to corporate websites, APIs, authentication services, and internal applications. Production services may become unavailable, and automated integrations may fail. Certificate errors must be treated as security-related incidents.

# Step-by-Step Troubleshooting Guide

1. Record the affected URL, application, exact error message, and time of occurrence.

2. Verify the system clock, date, timezone, and automatic time synchronization.

3. Check whether the issue affects one website or multiple HTTPS services.

4. Windows: Open PowerShell and execute:
   `Test-NetConnection example.com -Port 443`

5. macOS: Open Terminal and execute:
   `curl -Iv https://example.com`

   Review certificate validity information and connection errors. Do not use options that bypass certificate verification.

6. Inspect the certificate using the browser's certificate details interface. Check its expiration date, issuer, hostname, and certificate chain.

7. Check whether the certificate is expired only on the affected device or whether other authorized devices report the same issue.

8. If the certificate belongs to a corporate service, contact the application or infrastructure team to verify renewal status and certificate deployment.

9. Check whether the application uses a separate certificate store or managed trust configuration.

10. Do not bypass certificate warnings, disable TLS verification, or install untrusted certificates to restore access.

# Verification Step
Reconnect to the affected HTTPS service after the authorized certificate renewal or deployment. Confirm that the certificate is valid, matches the hostname, and establishes a trusted connection without browser security warnings.

# When to Escalate to Tech Team
Escalate immediately if a corporate certificate has expired, the certificate chain is invalid, multiple users are affected, or certificate renewal requires administrative access. Provide the URL, certificate details, error output, timestamps, and affected applications.
