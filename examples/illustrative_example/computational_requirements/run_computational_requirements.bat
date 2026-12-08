@echo off
REM ================================
REM Flex-Depot illustrative example: computational requirements and scalability.
REM Runs the horizon sweep (S2/S3) and the flexibility-scaling sweep (S3) on the
REM quick-start window, then plots the two-panel figure.
REM
REM Timings are hardware-dependent; run on an otherwise idle machine and keep the
REM runs sequential (the sweep scripts default to --parallel 1). Gurobi runs are
REM skipped automatically when no license is available. All outputs land in
REM results\illustrative_example\computational_requirements\.
REM ================================

REM Go to the repository root (data paths in the TOMLs are repo-relative)
cd /d "%~dp0\..\..\.."

REM Pin the interpreter to THIS repo's venv.
set "PY=%CD%\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo ERROR: flex-depot venv interpreter not found at "%PY%". 1>&2
    exit /b 1
)

set CR=examples\illustrative_example\computational_requirements

echo === [1/3] Horizon sweep (S2, S3) ===
"%PY%" "%CR%\run_horizon_sweep.py"
if errorlevel 1 exit /b 1

echo === [2/3] Flexibility scaling (S3) ===
"%PY%" "%CR%\run_flexibility_scaling.py"
if errorlevel 1 exit /b 1

echo === [3/3] Plotting computational-requirements figure ===
"%PY%" "%CR%\plot_computational_requirements.py"
if errorlevel 1 exit /b 1

echo === Done -^> results\illustrative_example\computational_requirements\ ===