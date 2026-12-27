; Per-user installer. It also does the updates, started by the app with /UPDATE.
; The new version is unpacked beside the old one and only then takes its place.
Unicode true
Target amd64-unicode
!include MUI2.nsh
!include FileFunc.nsh
!include LogicLib.nsh
!define NAME "M&M Companion"
!define FOLDER "MnM Companion"
!define EXE "MnM Companion.exe"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\MnMCompanion"

Name "${NAME}" "M&&M Companion"
OutFile "${OUTPUT}"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "M&&M Companion ${VERSION}"
VIProductVersion "${VERSION4}"
VIAddVersionKey "ProductName" "${NAME}"
VIAddVersionKey "FileDescription" "Instalador de ${NAME}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" ""

Var Update
Var New
Var Old

!define MUI_ICON "${STAGE}\app\icone.ico"
!define MUI_UNICON "${STAGE}\app\icone.ico"
!insertmacro MUI_PAGE_INSTFILES
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipOnUpdate
!define MUI_FINISHPAGE_TITLE "Instalação concluída"
!define MUI_FINISHPAGE_TEXT "Abre a app pelo ícone no ambiente de trabalho ou no menu Iniciar."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Abrir agora"
!define MUI_FINISHPAGE_RUN_FUNCTION OpenApp
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Portuguese"

Function OpenApp
  SetOutPath "$INSTDIR"
  Exec '"$INSTDIR\${EXE}"'
FunctionEnd

Function SkipOnUpdate
  ${If} $Update == 1
    Abort
  ${EndIf}
FunctionEnd

Function .onInit
  ; Always here: the folder is replaced whole, so it must hold nothing else.
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\${FOLDER}"
  StrCpy $New "$LOCALAPPDATA\Programs\${FOLDER}.nova"
  StrCpy $Old "$LOCALAPPDATA\Programs\${FOLDER}.anterior"
  StrCpy $Update 0
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/UPDATE" $R1
  ${IfNot} ${Errors}
    StrCpy $Update 1
    SetAutoClose true
  ${EndIf}
FunctionEnd

!macro IsOpen result
  System::Call 'kernel32::OpenMutexW(i 0x100000, i 0, w "MnMCompanionAberta") p .r0'
  ${If} $0 P<> 0
    System::Call 'kernel32::CloseHandle(p r0)'
    StrCpy ${result} 1
  ${Else}
    StrCpy ${result} 0
  ${EndIf}
!macroend

Section
  DetailPrint "A preparar..."
  SetOutPath "$TEMP"
  ; A previous attempt may have stopped halfway.
  ${IfNot} ${FileExists} "$INSTDIR\${EXE}"
  ${AndIf} ${FileExists} "$Old\${EXE}"
    Rename "$Old" "$INSTDIR"
  ${EndIf}
  RMDir /r "$New"
  RMDir /r "$Old"
  ClearErrors
  SetOutPath "$New"
  File /r "${STAGE}\*"
  WriteUninstaller "$New\Desinstalar.exe"
  SetOutPath "$TEMP"
  ${If} ${Errors}
    RMDir /r "$New"
    MessageBox MB_ICONSTOP "Não foi possível copiar os ficheiros. Confirma o espaço em disco.$\r$\nNada foi alterado." /SD IDOK
    Goto failed
  ${EndIf}

  ; The app is closing; antivirus may also hold a file for a moment.
  StrCpy $1 0
  swap:
  !insertmacro IsOpen $2
  ${If} $2 == 0
    ClearErrors
    ${IfNot} ${FileExists} "$INSTDIR\*.*"
      Rename "$New" "$INSTDIR"
      IfErrors 0 swapped
    ${Else}
      Rename "$INSTDIR" "$Old"
      ${IfNot} ${Errors}
        Rename "$New" "$INSTDIR"
        IfErrors 0 swapped
        Rename "$Old" "$INSTDIR"
      ${EndIf}
    ${EndIf}
  ${EndIf}
  IntOp $1 $1 + 1
  ${If} $1 < 60
    Sleep 500
    Goto swap
  ${EndIf}
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Fecha a ${NAME} para continuar a instalação." /SD IDCANCEL IDCANCEL giveup
  StrCpy $1 0
  Goto swap
  giveup:
  RMDir /r "$New"
  Goto failed

  swapped:
  RMDir /r "$Old"
  ${If} $Update == 0
    CreateShortcut "$DESKTOP\${FOLDER}.lnk" "$INSTDIR\${EXE}"
  ${EndIf}
  CreateShortcut "$SMPROGRAMS\${FOLDER}.lnk" "$INSTDIR\${EXE}"
  WriteRegStr HKCU "${KEY}" "DisplayName" "${NAME}"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\${EXE}"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
  WriteRegStr HKCU "${KEY}" "QuietUninstallString" '"$INSTDIR\Desinstalar.exe" /S'
  WriteRegDWORD HKCU "${KEY}" "EstimatedSize" ${SIZE_KB}
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
  ${If} $Update == 1
    Call OpenApp
  ${EndIf}
  Goto done

  failed:
  SetErrorLevel 1
  ${If} $Update == 1
  ${AndIf} ${FileExists} "$INSTDIR\${EXE}"
    Call OpenApp  ; the version that was there, which explains what happened
    Quit
  ${EndIf}
  Abort "A instalação não ficou concluída."
  done:
SectionEnd

Function un.onInit
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\${FOLDER}"
FunctionEnd

Section "Uninstall"
  !insertmacro IsOpen $2
  ${If} $2 == 1
    MessageBox MB_ICONEXCLAMATION "Fecha primeiro a ${NAME}." /SD IDOK
    Abort "A app está aberta."
  ${EndIf}
  SetOutPath "$TEMP"
  RMDir /r "$INSTDIR"
  Delete "$DESKTOP\${FOLDER}.lnk"
  Delete "$SMPROGRAMS\${FOLDER}.lnk"
  DeleteRegKey HKCU "${KEY}"
  RMDir /r "$LOCALAPPDATA\${FOLDER}\updates"
  MessageBox MB_ICONINFORMATION "App removida. O histórico e as definições ficaram em:$\r$\n$LOCALAPPDATA\${FOLDER}\data" /SD IDOK
SectionEnd
