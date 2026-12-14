[Setup]
AppId={{8D6E4A7B-3C91-4B8E-9A2F-5C7D2B1F9012}
AppName=Support Copilot
AppVersion=1.0.0
AppPublisher=Support Copilot IT
DefaultDirName={localappdata}\Programs\SupportCopilot
DefaultGroupName=Support Copilot
AllowNoIcons=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=SupportCopilot-Setup
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

#ifndef SourceDir
  #define SourceDir "dist\SupportCopilot"
#endif

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Support Copilot"; Filename: "{app}\SupportCopilot.exe"
Name: "{group}\Uninstall Support Copilot"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Support Copilot"; Filename: "{app}\SupportCopilot.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\SupportCopilot.exe"; Description: "{cm:LaunchProgram,Support Copilot}"; Flags: nowait postinstall skipifsilent
