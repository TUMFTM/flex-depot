@echo off
REM ===========================================================================
REM Reliability analysis -- launch the prepared runs.
REM
REM Default = the four NEW month runs (S3/S4 x March/April 2026, HiGHS). Each run
REM writes results\illustrative_example\feasibility\<run_id>\ with a run.log; an already-completed run
REM (kpis.csv present) is skipped. Sequential (for bounded parallelism use the
REM .sh with --jobs, or start several of these in separate terminals).
REM
REM Usage:  run_feasibility.bat                 (all four)
REM         run_feasibility.bat s3_mar s4_apr   (only the named run[s])
REM         run_feasibility.bat --force s3_mar  (re-run even if completed)
REM run_id tokens: s3_mar s4_mar s3_apr s4_apr
REM ===========================================================================
setlocal enabledelayedexpansion
cd /d "%~dp0..\..\.."

set "PY=%CD%\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo ERROR: flex-depot venv interpreter not found at "%PY%". 1>&2
    exit /b 1
)

set "FEAS=examples\illustrative_example\feasibility"
set "RESFEAS=results\illustrative_example\feasibility"
set FORCE=0
set "SEL="
for %%A in (%*) do (
    if "%%A"=="--force" ( set FORCE=1 ) else ( set "SEL=!SEL! %%A" )
)
if "!SEL!"=="" set "SEL=s3_mar s4_mar s3_apr s4_apr"

for %%T in (!SEL!) do call :run_one %%T

echo.
echo All selected runs processed. Building the reliability table (runs from other
echo runners that are not present yet are reported as pending/not available) ...
"%PY%" "%FEAS%\extract_diagnostics.py"
if errorlevel 1 exit /b 1
"%PY%" "%FEAS%\build_reliability_table.py"
if errorlevel 1 exit /b 1
exit /b 0

:run_one
set "TOK=%~1"
set "RID=feasibility_%TOK%"
set "CFG=%FEAS%\configs\settings_%TOK%.toml"
set "DIR=%RESFEAS%\%RID%"
if not exist "%CFG%" ( echo SKIP %RID%: config %CFG% missing & exit /b 1 )
if "%FORCE%"=="0" if exist "%DIR%\kpis.csv" ( echo === [%RID%] already completed -- skipping === & exit /b 0 )
if not exist "%DIR%" mkdir "%DIR%"
echo === [%RID%] starting -^> %DIR% (log: %DIR%\run.log) ===
"%PY%" -m flex_dep_opt run-sim  --config "%CFG%" --run-dir "%DIR%"  > "%DIR%\run.log" 2>&1
if errorlevel 1 ( echo === [%RID%] run-sim FAILED -- see %DIR%\run.log === & exit /b 1 )
"%PY%" -m flex_dep_opt run-post --config "%CFG%" --run-dir "%DIR%" >> "%DIR%\run.log" 2>&1
if errorlevel 1 ( echo === [%RID%] run-post FAILED -- see %DIR%\run.log === & exit /b 1 )
echo === [%RID%] done -^> %DIR% ===
exit /b 0
