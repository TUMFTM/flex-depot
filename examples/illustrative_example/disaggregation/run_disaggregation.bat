@echo off
REM ================================
REM Individual-vehicle disaggregation check for the illustrative example.
REM Decomposes the aggregate depot schedule of the 4-day detail window
REM (scenario S3 setup, results\illustrative_example\detail_4day) back into
REM feasible per-vehicle charge/discharge profiles and verifies that their sum
REM reproduces the aggregate net-power schedule step for step.
REM
REM Steps: (1) ensure the detail run exists, (2) disaggregate,
REM (3) band diagnostics (window + month if present), (4) figure.
REM Fail fast: abort on the first failing step.
REM ================================

setlocal

REM Go to the repository root (data paths in the TOMLs are repo-relative).
cd /d "%~dp0..\..\.."

REM Pin the interpreter to THIS repo's venv (see run_all.bat for the rationale).
REM A bare `python` fallback could silently run a different flex_dep_opt install,
REM so fail fast if the venv is missing instead of guessing.
set "PY=%CD%\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo ERROR: flex-depot venv interpreter not found at "%PY%". 1>&2
    echo Create it: run  python -m venv .venv  then  .venv\Scripts\pip install -e .  -- or fix the path. 1>&2
    exit /b 1
)

set "DISAGG_DIR=examples\illustrative_example\disaggregation"
set "QUICKSTART_TOML=src\flex_dep_opt\config\settings_quickstart.toml"
set "DETAIL_DIR=results\illustrative_example\detail_4day"
set "S3_DIR=results\illustrative_example\s3"

REM 1) Ensure the 4-day detail run exists (the S3 setup over the detail window).
if not exist "%DETAIL_DIR%\dispatch.csv" (
    echo [1/4] detail run not found; generating %DETAIL_DIR% ...
    "%PY%" -m flex_dep_opt run-sim  --config "%QUICKSTART_TOML%" --run-dir "%DETAIL_DIR%" || exit /b 1
    "%PY%" -m flex_dep_opt run-post --config "%QUICKSTART_TOML%" --run-dir "%DETAIL_DIR%" || exit /b 1
) else (
    echo [1/4] using existing detail run at %DETAIL_DIR%
)

REM 2) Disaggregate the aggregate schedule into per-vehicle profiles.
echo [2/4] disaggregating ...
"%PY%" "%DISAGG_DIR%\disaggregate.py" --run-dir "%DETAIL_DIR%" || exit /b 1

REM 3) Band-containment diagnostics over the window, and over the month if S3 exists.
echo [3/4] band diagnostics ...
"%PY%" "%DISAGG_DIR%\band_diagnostics.py" --run-dir "%DETAIL_DIR%" || exit /b 1
if exist "%S3_DIR%\dispatch.csv" (
    "%PY%" "%DISAGG_DIR%\band_diagnostics.py" --run-dir "%S3_DIR%" || exit /b 1
) else (
    echo     ^(full-month S3 run not found; skipping the month-wide statistic^)
)

REM 4) Figure.
echo [4/4] plotting ...
"%PY%" "%DISAGG_DIR%\plot_disaggregation.py" || exit /b 1

echo done.