#!/usr/bin/env bash
# fp_drift.sh -- sourced by push_job_fp.sh: what to do with the result of the script comparison (req_sums.py check, run on the laptop) at a hand-over.
#   drift_verdict <rc of the check (3 = required.sums could not be read)> <armed 1|0>       prints go or back
#     0  same                              -> go
#     1  different (a missing file counts) -> back (no hand-over, the row goes back without a try)
#     2/3 not checkable                    -> back when required.sums was ever written ("#armed" first line of bq req-sums), else go (hand over, one event)
drift_verdict() {
  case "$1" in
    0) echo go;;
    1) echo back;;
    *) if [ "${2:-0}" = 1 ]; then echo back; else echo go; fi;;
  esac
}
