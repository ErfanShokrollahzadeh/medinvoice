#!/bin/sh
# Earlier synchronous verification cannot exercise committed worker jobs.
exec bash "$(dirname "$0")/verify-phase6.sh"
