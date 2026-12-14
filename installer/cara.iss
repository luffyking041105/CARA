; CARA Windows installer (Inno Setup 6). Built by installer\build_installer.ps1, which passes AppVersion and SourceDir.
; Installs for the current user only (no administrator rights), into %LOCALAPPDATA%\Programs\CARA.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "build\app"
#endif

[Setup]
AppId={{6C1E3A52-8B7D-4C55-9E0A-CA7A0D1E2026}
AppName=CARA
AppVersion={#AppVersion}
AppVerName=CARA {#AppVersion}
AppPublisher=CARA final-year project
DefaultDirName={localappdata}\Programs\CARA
DefaultGroupName=CARA
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputBaseFilename=CARA-Setup-{#AppVersion}
SetupIconFile=..\desktop\cara.ico
UninstallDisplayIcon={app}\desktop\cara.ico
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=4
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DiskSpanning=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "ollama"; Description: "Install Ollama and download Llama 3 for voice chat (about 4.7 GB, needs internet)"; GroupDescription: "Voice chat:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\CARA"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\desktop\cara_app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\desktop\cara.ico"
Name: "{group}\Uninstall CARA"; Filename: "{uninstallexe}"
Name: "{autodesktop}\CARA"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\desktop\cara_app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\desktop\cara.ico"; Tasks: desktopicon

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\install_ollama.ps1"""; StatusMsg: "Installing Ollama and Llama 3 (this can take a while)..."; Flags: waituntilterminated; Tasks: ollama
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\desktop\cara_app.py"""; WorkingDir: "{app}"; Description: "Start CARA now"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
