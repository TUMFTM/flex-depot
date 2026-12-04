@echo off
REM ================================
REM Flex-Depot illustrative example: wholesale-reference (S0*) supplementary analysis.
REM Re-expresses the uncontrolled-charging reference S0 against wholesale day-ahead
REM prices (S0*) to separate the retail-vs-wholesale spread from the flexibility /
REM multi-market value, and reproduces Figure 2 against that baseline for the appendix.
REM
REM   1. compute the wholesale reference and write comparison_s0star.csv
REM   2. plot the appendix figure (identical layout to Figure 2, baseline relabeled S0*)
REM
REM Pure post-processing: reuses the existing S1-S4 run outputs, no MILP solve.
REM Requires results\illustrative_example\ to be populated (run run_all first).
REM All outputs land in results\illustrative_example\wholesale_reference\.
REM ================================

setlocal

REM Go to the repository root (data paths are repo-relative)
cd /d "%~dp0..\..\.."

REM Pin the interpreter to THIS repo's venv (see run_all.bat for the rationale).
set "PY=%CD%\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo ERROR: flex-depot venv interpreter not found at "%PY%". 1>&2
    exit /b 1
)

set "BASE=examples\illustrative_example\wholesale_reference"

echo === [1/2] Computing wholesale reference (S0*) ===
"%PY%" "%BASE%\compute_wholesale_reference.py"
if errorlevel 1 exit /b 1

echo === [2/2] Plotting appendix figure ===
"%PY%" "%BASE%\plot_wholesale.py"
if errorlevel 1 exit /b 1

echo === Done -^> results\illustrative_example\wholesale_reference\ ===