; Aura Windows Installer (NSIS)
; Modified version of OpenUltron (Apache License 2.0)
; Bundles NO API keys or personal data.

!include "MUI2.nsh"

Name "Aura"
OutFile "..\dist\Aura-Setup-1.0.1-x64.exe"
InstallDir "$LOCALAPPDATA\Aura"
RequestExecutionLevel user
SetCompressor /SOLID lzma

!define MUI_ICON "..\frontend\src-tauri\icons\icon.ico"
!define MUI_UNICON "..\frontend\src-tauri\icons\icon.ico"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "..\LICENSE"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

Section "Aura" SecMain
  SetOutPath "$INSTDIR"
  File /oname=Aura.exe "A:\Dev\AuraBuild\target\release\openjarvis-desktop.exe"
  File "..\LICENSE"
  File "..\NOTICE"

  CreateDirectory "$SMPROGRAMS\Aura"
  CreateShortcut "$SMPROGRAMS\Aura\Aura.lnk" "$INSTDIR\Aura.exe"
  CreateShortcut "$DESKTOP\Aura.lnk" "$INSTDIR\Aura.exe"

  WriteUninstaller "$INSTDIR\Uninstall Aura.exe"

  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Aura" "DisplayName" "Aura"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Aura" "DisplayVersion" "1.0.1"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Aura" "Publisher" "Aura (modified OpenUltron)"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Aura" "UninstallString" "$\"$INSTDIR\Uninstall Aura.exe$\""
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Aura" "DisplayIcon" "$INSTDIR\Aura.exe"
SectionEnd

Section "Uninstall"
  Delete "$INSTDIR\Aura.exe"
  Delete "$INSTDIR\LICENSE"
  Delete "$INSTDIR\NOTICE"
  Delete "$INSTDIR\Uninstall Aura.exe"
  Delete "$SMPROGRAMS\Aura\Aura.lnk"
  RMDir "$SMPROGRAMS\Aura"
  Delete "$DESKTOP\Aura.lnk"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Aura"
SectionEnd
