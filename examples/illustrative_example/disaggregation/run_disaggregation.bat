@echo off
REM ================================
REM Individual-vehicle disaggregation check for the illustrative example.
REM Decomposes the aggregate depot schedule over a 4-day excerpt of the monthly
REM S3 run (results\illustrative_example\s3, window 2026-02-12 to 2026-02-16,
REM end-exclusive) back into feasible per-vehicle charge/discharge profiles and
REM verifies that their sum reproduces the aggregate net-power schedule step for
REM step. The window is a genuine cut-out of the month, not a separate short run.
REM
REM Steps: (1) require the monthly S3 run, (2) disaggregate the window,
REM (3) band diagnostics (full month), (4) figure.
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
set "S3_SETTINGS=examples\illustrative_example\settings_s3.toml"
set "S3_DIR=results\illustrative_example\s3"
set "WIN_START=2026-02-12"
set "WIN_END=2026-02-16"

REM 1) Require the monthly S3 run; the detail window is an excerpt of it.
if not exist "%S3_DIR%\dispatch.csv" (
    echo ERROR: monthly S3 run not found at %S3_DIR% -- run run_all.bat ^(or the S3 scenario^) first. 1>&2
    exit /b 1
)
echo [1/4] using S3 run at %S3_DIR% (window %WIN_START%..%WIN_END%, end-exclusive)

REM 2) Disaggregate the window of the S3 schedule into per-vehicle profiles.
echo [2/4] disaggregating ...
"%PY%" "%DISAGG_DIR%\disaggregate.py" --run-dir "%S3_DIR%" --settings "%S3_SETTINGS%" --start "%WIN_START%" --end "%WIN_END%" || exit /b 1

REM 3) Band-containment diagnostics over the full month.
echo [3/4] band diagnostics ...
"%PY%" "%DISAGG_DIR%\band_diagnostics.py" --run-dir "%S3_DIR%" || exit /b 1

REM 4) Figure.
echo [4/4] plotting ...
"%PY%" "%DISAGG_DIR%\plot_disaggregation.py" || exit /b 1

echo done.
