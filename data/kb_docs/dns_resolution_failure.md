
# File Name
dns_resolution_failure.md

# Issue Title
DNS Resolution Failure – Internal or External Hostnames Cannot Be Resolved

# Detection Signatures (Logs & Error Popups)
Common symptoms include:
- "DNS_PROBE_FINISHED_NXDOMAIN"
- "DNS server not responding."
- "Server IP address could not be found."
- "Temporary failure in name resolution."
- Applications cannot locate internal servers.
- Browser reports that a hostname does not exist.

Windows Event Viewer may show DNS Client Events under Applications and Services Logs > Microsoft > Windows > DNS-Client.

# Severity & Impact
**Severity: Medium to High**

DNS failures can prevent access to websites, corporate applications, file servers, email services, and internal infrastructure. If multiple users or locations are affected, a DNS infrastructure issue may exist.

# Step-by-Step Troubleshooting Guide

1. Confirm physical or wireless network connectivity. Check whether other websites and network resources are accessible.

2. Identify the failing hostname and determine whether the problem affects internal domains, external domains, or both.

3. Windows: Run:
   `ipconfig /all`
   `nslookup example.com`
   `ipconfig /flushdns`

   macOS: Run:
   `scutil --dns`
   `nslookup example.com`
   `sudo dscacheutil -flushcache`
   `sudo killall -HUP mDNSResponder`

4. Check the configured DNS server addresses. Confirm that the device receives the expected DNS configuration from DHCP or the approved corporate network.

5. Test the configured DNS server using:
   `nslookup example.com <DNS_SERVER_IP>`

6. If internal hostnames fail, verify VPN connectivity and corporate DNS availability. Internal domains may require corporate DNS servers.

7. Windows: Restart the DNS Client service only if permitted by organizational policy:
   `Restart-Service Dnscache`

8. macOS: Renew the DHCP lease through System Settings > Network > Details > TCP/IP > Renew DHCP Lease, if using DHCP.

9. Compare results with another device on the same network to determine whether the issue is device-specific or network-wide.

Do not modify corporate DNS settings without authorization.

# Verification Step
Run `nslookup` against the affected hostname and confirm that it returns the expected IP address. Open the affected application or website and verify successful connectivity.

# When to Escalate to Tech Team
Escalate when corporate DNS servers are unreachable, multiple devices experience resolution failures, internal records return incorrect addresses, or DNS queries consistently time out. Provide hostname, DNS server IP, command output, affected network, and timestamps.