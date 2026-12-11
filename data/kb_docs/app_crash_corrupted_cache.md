
# File Name
app_crash_corrupted_cache.md

# Issue Title
Application Crash or Unexpected Termination Due to Suspected Corrupted Cache

# Detection Signatures (Logs & Error Popups)
Common symptoms include:
- "Application has stopped working."
- "Unexpected error occurred."
- "The application is not responding."
- Application closes immediately after launch.
- Repeated crashes during login or loading.
- UI elements fail to load or display outdated information.

Windows Event Viewer may record Application Error events with faulting application or module names. macOS Console may contain crash reports under Crash Reports.

# Severity & Impact
**Severity: Medium**

The affected application may become unavailable, preventing users from completing business tasks. Severity becomes High if the application supports critical operations or multiple employees experience identical failures.

# Step-by-Step Troubleshooting Guide

1. Record the application name, version, operating system version, error message, and approximate crash time.

2. Restart the application and check whether the issue occurs consistently.

3. Restart the computer if the application remains unresponsive. Save other work before restarting.

4. Check available disk space and confirm that the user account has sufficient permissions to access the application data directory.

5. Windows: Open Event Viewer using `eventvwr.msc`. Navigate to Windows Logs > Application and inspect recent Application Error entries.

6. macOS: Open Console.app, select Crash Reports, and inspect the latest report associated with the affected application.

7. Check for application updates through the approved software distribution channel. Install available updates according to company policy.

8. If the application provides an official cache-clearing option, use that option after closing the application. Avoid manually deleting application databases, profiles, or configuration files.

9. If supported, sign out and sign back in. Check whether the application works with another authorized user account.

10. Run the application's built-in repair function or use the approved repair installation process if the issue persists.

# Verification Step
Launch the application again, authenticate, and repeat the operation that previously caused the crash. Confirm that the application remains responsive and that existing user data is intact.

# When to Escalate to Tech Team
Escalate if crashes continue after updates and approved repair procedures, crash reports identify recurring application faults, user data appears inaccessible, or multiple users experience the same issue. Attach crash logs, application version, timestamps, and reproduction steps.