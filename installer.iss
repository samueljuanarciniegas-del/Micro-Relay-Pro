[Setup]
AppName=Micrófono Relay Pro
AppVersion=0.1
DefaultDirName={autopf}\MicroRelayPro
DefaultGroupName=Micrófono Relay Pro
OutputBaseFilename=MicroRelayPro-Setup
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Files]
Source: "dist\MicroRelayPro.exe"; DestDir: "{app}"

[Icons]
Name: "{group}\Micrófono Relay Pro"; Filename: "{app}\MicroRelayPro.exe"
Name: "{autodesktop}\Micrófono Relay Pro"; Filename: "{app}\MicroRelayPro.exe"

[Run]
Filename: "netsh"; Parameters: "advfirewall firewall add rule name=""MicroRelayPro"" dir=in action=allow protocol=UDP localport=50555 program=""{app}\MicroRelayPro.exe"""; Flags: runhidden
Filename: "https://vb-audio.com/Cable/"; Description: "Abrir la descarga de VB-CABLE (micrófono virtual)"; Flags: postinstall shellexec skipifsilent unchecked

[UninstallRun]
Filename: "netsh"; Parameters: "advfirewall firewall delete rule name=""MicroRelayPro"""; Flags: runhidden; RunOnceId: "fw"
