@echo off
rem Doppelklick: Not-Aus. Jeder laufende Bot verkauft alles und handelt nicht mehr.
for %%d in (botfarm_state botfarm_state_demo) do (
  if exist "%~dp0%%d" type nul > "%~dp0%%d\STOP"
)
echo Not-Aus ausgeloest. Der laufende Bot verkauft beim naechsten Durchlauf alles und haelt an.
echo Das kann bis zu einer Minute dauern.
pause
