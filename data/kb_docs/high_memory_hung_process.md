
# File Name
high_memory_hung_process.md

# Issue Title
High Memory Utilization – Hung Process or Unresponsive Application

# Detection Signatures (Logs & Error Popups)
Common symptoms include:
- "Your computer is low on memory."
- "Application is not responding."
- Applications freeze or become extremely slow.
- Browser tabs repeatedly crash.
- High memory utilization in Task Manager or Activity Monitor.
- Windows reports application memory-related resource errors.

Windows Event Viewer may record Resource-Exhaustion-Detector events, including Event ID 2004. macOS users may observe memory pressure warnings or application crash reports in Console.

# Severity & Impact
**Severity: Medium to High**

Excessive memory consumption can reduce system responsiveness, interrupt application workflows, and cause applications to crash. Critical systems experiencing sustained memory pressure may become unavailable and require immediate investigation.

# Step-by-Step Troubleshooting Guide

1. Identify the symptoms, affected applications, approximate start time, and whether the issue occurs repeatedly.

2. Windows: Open Task Manager using `Ctrl + Shift + Esc`. Select Processes and sort by Memory to identify high-memory applications.

3. macOS: Open Activity Monitor and select the Memory tab. Sort processes by Memory and review the Memory Pressure graph.

4. Check whether a particular application or browser has unusually high memory consumption. Compare its usage with normal workload expectations.

5. Save important work before closing an application. Close unnecessary browser tabs and applications using normal application controls.

6. Windows PowerShell: Run:
   `Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 10 ProcessName, Id, WorkingSet64`

7. macOS Terminal: Run:
   `top -o mem`

8. Check whether memory consumption increases continuously over time. Repeated growth may indicate a memory leak.

9. Review available application updates and install approved patches. Check whether browser extensions or recently installed applications coincide with the issue.

10. Restart the affected application after saving work. Restart the computer only when necessary and after ensuring that important work is saved.

11. Check Windows virtual memory configuration or macOS available storage if memory pressure remains high. Do not disable paging or modify managed memory settings without authorization.

# Verification Step
Reopen the affected application and repeat the original workload. Confirm that memory utilization stabilizes, the application responds normally, and system performance returns to an acceptable level.

# When to Escalate to Tech Team
Escalate if memory usage continues increasing, the system repeatedly freezes, Resource-Exhaustion-Detector events appear, or critical applications remain unresponsive. Provide process names, memory consumption, timestamps, operating system details, and relevant diagnostic logs.