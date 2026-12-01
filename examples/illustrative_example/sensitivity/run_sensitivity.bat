@echo off
REM ================================
REM Flex-Depot illustrative example: sensitivity analysis.
REM Takes scenario S3 (DA+ID+FCR, bidirectional, perfect foresight) as the baseline
REM and varies one parameter at a time (efficiency eta, battery-cycling cost, DA and
REM ID forecast-error level), then reports the relative change of the gross-profit
REM advantage over the static-price reference S0.
REM
REM   1. (re)generate the override TOMLs from make_configs.py
REM   2. run-batch over configs\ (default.toml = S3 is the deep-merge base)
REM   3. aggregate the KPI manifest into relative-sensitivity series
REM   4. plot the four-panel sensitivity figure
REM
REM ~45 runs x ~30-45 min with HiGHS; run-batch parallelizes over all CPU cores.
REM All outputs land in results\illustrative_example\sensitivity\.
REM ================================

setlocal

REM Go to the repository root (data paths in the TOMLs are repo-relative)
cd /d "%~dp0..\..\.."

REM Pin the interpreter to THIS repo's venv (see run_all.bat for the rationale).
set "PY=%CD%\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo ERROR: flex-depot venv interpreter not found at "%PY%". 1>&2
    exit /b 1
)

set "CONFIGS=examples\illustrative_example\sensitivity\configs"
set "OUT=results\illustrative_example\sensitivity"
set "MANIFEST=%OUT%\manifest.csv"
if not exist "%OUT%" mkdir "%OUT%"

echo === [1/4] Generating sensitivity configs ===
"%PY%" examples\illustrative_example\sensitivity\make_configs.py
if errorlevel 1 exit /b 1

echo === [2/4] Running batch (expect several hours with HiGHS) ===
"%PY%" -m flex_dep_opt run-batch "%CONFIGS%" --manifest "%MANIFEST%"
if errorlevel 1 exit /b 1

echo === [3/4] Aggregating relative sensitivities ===
"%PY%" examples\illustrative_example\sensitivity\aggregate_sensitivity.py "%MANIFEST%"
if errorlevel 1 exit /b 1

echo === [4/4] Plotting sensitivity figure ===
"%PY%" examples\illustrative_example\sensitivity\plot_sensitivity.py "%OUT%\sensitivity.csv"
if errorlevel 1 exit /b 1

echo === Done -^> %OUT% ===
