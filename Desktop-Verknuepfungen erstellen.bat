@echo off
rem Doppelklick: legt "Bot-Farm" und "Bot stoppen (Not-Aus)" auf den Desktop.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$d=[Environment]::GetFolderPath('Desktop'); $w=New-Object -ComObject WScript.Shell;" ^
  "$s=$w.CreateShortcut(\"$d\Bot-Farm.lnk\"); $s.TargetPath=\"%~dp0Bot-Farm öffnen.bat\"; $s.WorkingDirectory=\"%~dp0\"; $s.Save();" ^
  "$s=$w.CreateShortcut(\"$d\Bot stoppen (Not-Aus).lnk\"); $s.TargetPath=\"%~dp0Bot stoppen (Not-Aus).bat\"; $s.WorkingDirectory=\"%~dp0\"; $s.Save()"
echo Fertig. Auf dem Desktop liegen jetzt "Bot-Farm" und "Bot stoppen (Not-Aus)".
pause
