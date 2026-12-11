
# File Name
disk_space_critically_low.md

# Issue Title
Critically Low Disk Space – System Drive Approaching Full Capacity

# Detection Signatures (Logs & Error Popups)
Common symptoms include:
- "Low Disk Space."
- "Your startup disk is almost full."
- "Not enough disk space to complete this operation."
- Applications fail to install or update.
- Windows updates report insufficient storage.
- Temporary files cannot be created.

Windows Storage settings may display a nearly full system drive. macOS may show a storage warning under System Settings > General > Storage.

# Severity & Impact
**Severity: High**

Insufficient disk space can prevent operating system updates, application launches, file creation, and normal system operations. Critical system partitions approaching full capacity may cause instability and interrupted business activities.

# Step-by-Step Troubleshooting Guide

1. Check available storage before making changes.

   Windows PowerShell:
   `Get-Volume | Select-Object DriveLetter, SizeRemaining, Size`

   macOS Terminal:
   `df -h`

2. Identify large storage consumers. Windows users can open Settings > System > Storage. macOS users can open System Settings > General > Storage.

3. Check the Downloads folder, Recycle Bin or Trash, and user-owned temporary files. Identify unnecessary files before removal.

4. Move personal documents, photographs, and approved archives to an authorized corporate storage location if permitted.

5. Windows: Use the built-in Disk Cleanup utility:
   `cleanmgr`

   Review the selected categories before confirming cleanup. Do not remove system files or previous installations without authorization.

6. Windows: Review temporary storage through Settings > System > Storage > Temporary Files.

7. macOS: Review large files through Finder using File Size search criteria. Empty Trash only after confirming its contents are no longer needed.

8. Identify oversized application logs, downloaded installers, and temporary exports. Preserve diagnostic logs required for investigations.

9. Avoid deleting system folders, application databases, operating system files, or unknown files to recover space.

10. Recheck available storage and confirm that the system has sufficient free space for normal operations and pending updates.

# Verification Step
Run `df -h` on macOS or `Get-Volume` on Windows. Confirm that available storage has increased and that previously failing applications or updates now work.

# When to Escalate to Tech Team
Escalate if disk space remains critically low, system folders consume unexpected storage, cleanup tools fail, storage usage increases rapidly, or disk health warnings appear. Provide drive capacity, available space, large-directory findings, and relevant error messages.
