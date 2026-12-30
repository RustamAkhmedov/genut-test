@rem genUt - Deinstallation fuer Windows: einfach doppelklicken.
@rem Kopiert deinstallieren.ps1 in einen neuen Ordner in %TEMP% und startet die Kopie (Windows loescht keinen Ordner, in dem
@rem ein laufendes Skript liegt); gibt es den Ordner schon oder scheitert die Kopie, startet nichts. Alles steht in EINER Zeile: cmd liest danach nichts mehr aus dieser Datei, die
@rem dann schon geloescht ist. (goto) 2>nul beendet die Batchdatei mitten in der Zeile, der Rest laeuft ohne sie weiter;
@rem die Exit-Codes (0 fertig, 1 Reste, 2 verweigert, 3 abgebrochen) reicht die if-errorlevel-Kette durch. Schalter werden weitergereicht: deinstallieren.bat -Ja -KeinZip -Projekte behalten
@rem (auch --ja --kein-zip). Alle Schalter: deinstallieren.bat -Hilfe
@set "GENUT_KOPIE=%TEMP%\genut-deinstallieren-%RANDOM%%RANDOM%%RANDOM%"
@cd /d "%USERPROFILE%" & md "%GENUT_KOPIE%" && copy /y "%~dp0deinstallieren.ps1" "%GENUT_KOPIE%\deinstallieren.ps1" >nul && powershell -NoProfile -ExecutionPolicy Bypass -File "%GENUT_KOPIE%\deinstallieren.ps1" -Wurzel "%~dp0." %* & if errorlevel 3 ((goto) 2>nul & cmd /c exit 3) else if errorlevel 2 ((goto) 2>nul & cmd /c exit 2) else if errorlevel 1 ((goto) 2>nul & cmd /c exit 1) else ((goto) 2>nul & cmd /c exit 0)
