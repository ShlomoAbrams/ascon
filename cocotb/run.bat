@echo off
REM ==============================================================================
REM Run Cocotb Verification Suite for Ascon-128
REM ==============================================================================

set "PATH=C:\msys64\ucrt64\bin;%PATH%"
set "SIM=icarus"

echo ====================================================================
echo Starting Ascon-128 Cocotb Verification Suite (Icarus Verilog)...
echo ====================================================================

if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" ascon_run_sim.py %*
) else (
    py -3.12 ascon_run_sim.py %* 2>nul || python ascon_run_sim.py %*
)

