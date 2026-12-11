
# File Name
vpn_connection_timeout.md

# Issue Title
Corporate VPN Connection Failure – TLS Handshake Timeout

# Detection Signatures (Logs & Error Popups)
Common symptoms include:
- "Connection timed out while establishing VPN connection."
- "TLS handshake failed."
- "Unable to establish secure connection to VPN server."
- VPN client remains stuck at Connecting.
- Error codes indicating gateway unreachable or authentication timeout.

Check VPN client logs for TLS negotiation failures, DNS lookup failures, authentication errors, and network timeouts.

# Severity & Impact
**Severity: High**

Users cannot access internal corporate applications, file shares, remote desktops, or protected resources. Multiple affected employees may indicate a VPN gateway, ISP, or corporate network issue. A single-user incident may indicate a local connectivity or configuration problem.

# Step-by-Step Troubleshooting Guide

1. Confirm internet connectivity by opening an approved external website. If unavailable, troubleshoot the local network first.

2. Verify system date, time, and timezone. Incorrect clocks can cause TLS authentication failures.

3. Restart the VPN application and reconnect using the approved corporate VPN profile.

4. Windows: Open Command Prompt and execute:
   `ipconfig /all`
   `ipconfig /flushdns`
   `ping <VPN_SERVER_HOSTNAME>`

   macOS: Open Terminal and execute:
   `scutil --dns`
   `sudo dscacheutil -flushcache`
   `sudo killall -HUP mDNSResponder`

5. Check whether the VPN hostname resolves correctly. Use `nslookup <VPN_SERVER_HOSTNAME>` on Windows or macOS.

6. Temporarily switch between approved networks, such as corporate Wi-Fi and an authorized mobile hotspot, to identify network-specific issues.

7. Check whether the VPN client is updated and whether the device has the required corporate configuration.

8. Review VPN logs for TLS handshake, certificate, authentication, and gateway connectivity errors. Do not disable certificate validation or endpoint protection.

# Verification Step
Reconnect to the VPN and confirm that the client reports Connected. Access an approved internal resource and verify that internal DNS resolution and connectivity work correctly.

# When to Escalate to Tech Team
Escalate if multiple users experience failures, the VPN gateway is unreachable, TLS negotiation repeatedly fails, authentication is rejected despite valid credentials, or approved network troubleshooting does not restore connectivity. Attach VPN logs, timestamps, affected usernames, and network details.
