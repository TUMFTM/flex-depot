@echo off
REM ===========================================================================
REM Flex-Depot illustrative example: capability ablation.
REM
REM Runs the reference scenarios (ref_s1 DA, ref_s2 DA+ID, ref_s3 DA+ID+FCR) and the
REM ablation variants that each remove one capability on identical inputs:
REM   s2_no_gate_closure  trading.mode="none"     (gate-closure binding removed)
REM   s3_no_fallback      imbalance.enabled=false (PASS2 imbalance fallback removed)
REM plus the gate-closure comparison under imperfect price foresight (3 seed pairs):
REM   s2_fc_ref_<seed>              DA+ID forecast errors, mode="realistic"
REM   s2_fc_no_gate_closure_<seed>  DA+ID forecast errors, mode="none"
REM   s2_fc_ref_1_reveal_off        as s2_fc_ref_1 but DA auction reveal off (verification)
REM Each run does run-sim + run-post into results\illustrative_example\ablation\<run_id>\
REM with stdout/stderr in run.log, then aggregate_ablation.py + fallback_dependence.py.
REM run_index.csv is MERGED (rows keyed by run_id), never truncated, so running a subset of
REM scenarios never drops earlier runs; aggregate_ablation.py also discovers all run dirs.
REM
REM Fail fast on every run EXCEPT s3_no_fallback: that run is expected to stop at the
REM first step where the market-balanced PASS1 is infeasible (a non-zero exit code is a
REM valid result, not an error); it is logged and the batch continues, running run-post
REM on the partial outputs. All other non-zero exits abort the batch.
REM
REM Usage:  run_ablation.bat                      (all runs, full Feb window)
REM         run_ablation.bat ref_s3 s3_no_fallback  (only the named run[s])
REM         run_ablation.bat --force ref_s3       (re-run even if kpis.csv present)
REM         run_ablation.bat --smoke              (all runs on the 4-day smoke window)
REM run_id tokens: ref_s1 ref_s2 ref_s3 s2_no_gate_closure s3_no_fallback
REM                s2_fc_ref_{1,2,3} s2_fc_no_gate_closure_{1,2,3} s2_fc_ref_1_reveal_off
REM Expect ~30-45 min per full-window run with HiGHS; smoke runs a few minutes each.
REM ===========================================================================
setlocal enabledelayedexpansion

REM Go to the repository root (data paths in the TOMLs are repo-relative)
cd /d "%~dp0..\..\.."

REM Pin the interpreter to THIS repo's venv (see run_all.bat for the rationale).
set "PY=%CD%\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo ERROR: flex-depot venv interpreter not found at "%PY%". 1>&2
    exit /b 1
)

set "ABL=examples\illustrative_example\ablation"
set SMOKE=0
set FORCE=0
set "SEL="
for %%A in (%*) do (
    if "%%A"=="--smoke" (
        set SMOKE=1
    ) else if "%%A"=="--force" (
        set FORCE=1
    ) else (
        set "SEL=!SEL! %%A"
    )
)
if "!SEL!"=="" set "SEL=ref_s1 ref_s2 ref_s3 s2_no_gate_closure s2_fc_ref_1 s2_fc_no_gate_closure_1 s2_fc_ref_2 s2_fc_no_gate_closure_2 s2_fc_ref_3 s2_fc_no_gate_closure_3 s2_fc_ref_1_reveal_off s3_no_fallback"

if "!SMOKE!"=="1" (
    set "CFGDIR=%ABL%\configs\smoke"
    set "OUT=results\illustrative_example\ablation\smoke"
) else (
    set "CFGDIR=%ABL%\configs"
    set "OUT=results\illustrative_example\ablation"
)
if not exist "%OUT%" mkdir "%OUT%"
set "INDEX=%OUT%\run_index.csv"
REM Merge, never truncate: write the header only if the index does not exist yet, so a subset
REM re-run preserves the earlier runs' rows. The redirect is inside the parenthesized block so
REM it never truncates an existing index. :index_put below replaces each run_id row in place.
if not exist "%INDEX%" (
    > "%INDEX%" echo run_id,run_dir,runtime_s,exit_code
)

set "FAIL="
for %%R in (!SEL!) do (
    if not defined FAIL call :run_one %%R
)
if defined FAIL (
    echo Batch aborted before aggregation. 1>&2
    exit /b 1
)

echo === Aggregating ablation table ===
"%PY%" %ABL%\aggregate_ablation.py "%INDEX%"
if errorlevel 1 exit /b 1
"%PY%" %ABL%\fallback_dependence.py
if errorlevel 1 exit /b 1
del "%TEMP%\_abl_epoch.txt" 2>nul
exit /b 0

REM --- run_one: flat control flow via goto (no nested if-blocks / block-local redirects) ---
:run_one
set "RID=%~1"
set "CFG=%CFGDIR%\%RID%.toml"
set "DIR=%OUT%\%RID%"
if not exist "%CFG%" goto :run_missing_cfg
if "%FORCE%"=="0" if exist "%DIR%\kpis.csv" goto :run_skip

if not exist "%DIR%" mkdir "%DIR%"
echo === [%RID%] starting -^> %DIR% (log: %DIR%\run.log) ===
"%PY%" -c "import time;print(int(time.time()))" > "%TEMP%\_abl_epoch.txt"
set /p T0=<"%TEMP%\_abl_epoch.txt"

"%PY%" -m flex_dep_opt run-sim --config "%CFG%" --run-dir "%DIR%" > "%DIR%\run.log" 2>&1
set "RC=!errorlevel!"
if "%RID%"=="s3_no_fallback" goto :run_s3

REM Normal run: fail the batch on any non-zero exit.
if not "!RC!"=="0" goto :run_fail_sim
"%PY%" -m flex_dep_opt run-post --config "%CFG%" --run-dir "%DIR%" >> "%DIR%\run.log" 2>&1
if errorlevel 1 goto :run_fail_post
goto :run_record

:run_s3
REM s3_no_fallback: a non-zero exit is the expected early stop; never abort the batch.
if not "!RC!"=="0" echo === [%RID%] run-sim stopped early ^(exit !RC!^) -- expected: PASS1 infeasible with the fallback off; continuing ===
"%PY%" -m flex_dep_opt run-post --config "%CFG%" --run-dir "%DIR%" >> "%DIR%\run.log" 2>&1
if errorlevel 1 echo === [%RID%] run-post on partial outputs failed -- continuing ===
goto :run_record

:run_record
"%PY%" -c "import time;print(int(time.time()))" > "%TEMP%\_abl_epoch.txt"
set /p T1=<"%TEMP%\_abl_epoch.txt"
set /a RUNTIME=!T1!-!T0!
call :index_put "%RID%" "%DIR%" "!RUNTIME!" "!RC!"
echo === [%RID%] done ^(exit !RC!^) -^> %DIR% in !RUNTIME! s ===
exit /b 0

:run_skip
echo === [%RID%] already completed -- skipping (use --force to re-run) ===
call :index_put "%RID%" "%DIR%" "" "0"
exit /b 0

REM --- index_put RID DIR RUNTIME RC: drop any existing row for RID, then append the new one ---
:index_put
> "%INDEX%.tmp" (
    for /f "usebackq delims=" %%L in ("%INDEX%") do (
        echo %%L| findstr /b /c:"%~1," >nul || echo %%L
    )
)
move /y "%INDEX%.tmp" "%INDEX%" >nul
>> "%INDEX%" echo %~1,%~2,%~3,%~4
exit /b 0

:run_missing_cfg
echo ERROR: config %CFG% missing. 1>&2
set "FAIL=1"
exit /b 1

:run_fail_sim
echo ERROR: [%RID%] run-sim failed ^(exit !RC!^) -- aborting. 1>&2
set "FAIL=1"
exit /b 1

:run_fail_post
echo ERROR: [%RID%] run-post failed -- aborting. 1>&2
set "FAIL=1"
exit /b 1