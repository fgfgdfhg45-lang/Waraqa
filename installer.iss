; Waraqa PDF installer (Inno Setup)
#define AppName "Waraqa PDF"
#define AppExe "WaraqaPDF.exe"
#define ProgId "WaraqaPDF.Pdf"

[Setup]
AppId={{B7C1F0B2-6C3E-4E57-9A53-2F6C7E0D9A41}
AppName={#AppName}
AppVersion=1.1.0
AppPublisher=Waraqa
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; tells Windows to refresh file icons
ChangesAssociations=yes
CloseApplications=yes
SetupIconFile=app.ico
UninstallDisplayIcon={app}\app.ico
OutputDir=installer-output
OutputBaseFilename=WaraqaPDF-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "dist\WaraqaPDF\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "app.ico"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
; shortcuts left by the old install.bat
Type: files; Name: "{userdesktop}\{#AppName}.lnk"
Type: files; Name: "{userprograms}\{#AppName}.lnk"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "Waraqa.PDF"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "Waraqa.PDF"

[Registry]
; file type: icon and open command
Root: HKA; Subkey: "Software\Classes\{#ProgId}"; ValueType: string; ValueData: "PDF Document"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\{#ProgId}\DefaultIcon"; ValueType: string; ValueData: "{app}\app.ico"
Root: HKA; Subkey: "Software\Classes\{#ProgId}\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\{#ProgId}\Application"; ValueType: string; ValueName: "ApplicationName"; ValueData: "{#AppName}"
Root: HKA; Subkey: "Software\Classes\{#ProgId}\Application"; ValueType: string; ValueName: "ApplicationIcon"; ValueData: "{app}\app.ico"
; "Open with" menu
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "{#ProgId}"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "{#AppName}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""
; Settings > Default apps
Root: HKA; Subkey: "Software\WaraqaPDF"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\WaraqaPDF\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "{#AppName}"
Root: HKA; Subkey: "Software\WaraqaPDF\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "PDF reader and editor"
Root: HKA; Subkey: "Software\WaraqaPDF\Capabilities"; ValueType: string; ValueName: "ApplicationIcon"; ValueData: "{app}\app.ico"
Root: HKA; Subkey: "Software\WaraqaPDF\Capabilities\FileAssociations"; ValueType: string; ValueName: ".pdf"; ValueData: "{#ProgId}"
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "{#AppName}"; ValueData: "Software\WaraqaPDF\Capabilities"; Flags: uninsdeletevalue
; entries left by the old install.bat
Root: HKCU; Subkey: "Software\Classes\WaraqaPDF.Document"; ValueType: none; Flags: deletekey dontcreatekey
Root: HKCU; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: none; ValueName: "WaraqaPDF.Document"; Flags: deletevalue dontcreatekey

[Run]
; Windows does not let an installer change the default app: the user picks it once
Filename: "ms-settings:defaultapps"; Description: "Choose Waraqa PDF as the default PDF app"; Flags: shellexec postinstall skipifsilent nowait
Filename: "{app}\{#AppExe}"; Description: "Open Waraqa PDF"; Flags: postinstall skipifsilent nowait unchecked
