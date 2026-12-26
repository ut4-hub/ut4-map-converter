#!/usr/bin/env bash
# fp_drift.sh -- sourced by push_job_fp.sh: what to do with the result of the script comparison (req_sums.py check, run on the laptop) at a hand-over.
#   drift_verdict <rc of the check or 3 when required.sums could not be read> <seen file>
#     0  same                                    -> prints go, creates <seen file> (required.sums exists and was read once)
#     1  different                               -> prints back (no hand-over, the row goes back without a try)
#     2/3 not checkable                          -> prints go only while <seen file> does not exist (required.sums never written); after that back
drift_verdict() {
  case "$1" in
    0) : > "$2" 2>/dev/null; echo go;;
    1) : > "$2" 2>/dev/null; echo back;;
    *) if [ -e "$2" ]; then echo back; else echo go; fi;;
  esac
}
