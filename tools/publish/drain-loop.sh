#!/usr/bin/env bash
# Runs ~/ut4-publish/tick.sh every 10 min. Stop: touch ~/ut4-publish/STOP
while [ ! -e ~/ut4-publish/STOP ]; do bash ~/ut4-publish/tick.sh; sleep 600; done; echo "=== stopped $(date '+%F %T')"
