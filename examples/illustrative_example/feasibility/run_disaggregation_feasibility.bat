@echo off
REM ===========================================================================
REM Apply the individual-vehicle disaggregation / feasibility check
REM to the new month runs (S3/S4 x Mar/Apr), AFTER they have been simulated.
REM   band_diagnostics.py  -- solver-free month-wide band containment (always).
REM   disaggregate.py      -- explicit per-vehicle LP (solver); pass --explicit (slow).
REM Outputs -> feasibility\disaggregation\<run_id>\ ; then summarize.
REM Usage:  run_disaggregation_feasibility.bat            (band containment only)
REM         run_disaggregation_feasibility.bat --explicit (+ per-vehicle LP, slow)
REM ===========================================================================
setlocal
cd /d "%~dp0..\..\.."

set "PY=%CD%\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo ERROR: flex-depot venv interpreter not found at "%PY%". 1>&2
    exit /b 1
)

set EXPLICIT=0
if "%~1"=="--explicit" set EXPLICIT=1

set "FEAS=examples\illustrative_example\feasibility"
set "DIS=examples\illustrative_example\disaggregation"

for %%R in (feasibility_s3_mar feasibility_s4_mar feasibility_s3_apr feasibility_s4_apr) do (
    set "RID=%%R"
    call :one %%R
)

echo === collecting summary ===
"%PY%" "%FEAS%\summarize_disaggregation.py" || exit /b 1
echo done.
exit /b 0

:one
set "RID=%~1"
set "RUN_DIR=results\illustrative_example\feasibility\%RID%"
set "OUT_DIR=results\illustrative_example\feasibility\disaggregation\%RID%"
set "SUFFIX=%RID:feasibility_=%"
set "CFG=%FEAS%\configs\settings_%SUFFIX%.toml"
if not exist "%RUN_DIR%\dispatch.csv" (
    echo === [%RID%] run not found at %RUN_DIR% -- skipping ===
    exit /b 0
)
if not exist "%OUT_DIR%" mkdir "%OUT_DIR%"
echo === [%RID%] month-wide band containment (solver-free) ===
"%PY%" "%DIS%\band_diagnostics.py" --run-dir "%RUN_DIR%" --output-dir "%OUT_DIR%" || exit /b 1
if "%EXPLICIT%"=="1" (
    echo === [%RID%] explicit per-vehicle disaggregation LP (slow) ===
    "%PY%" "%DIS%\disaggregate.py" --run-dir "%RUN_DIR%" --settings "%CFG%" --output-dir "%OUT_DIR%" --case bidi || exit /b 1
)
exit /b 0