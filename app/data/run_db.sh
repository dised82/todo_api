#!/usr/bin/sh

sudo -u postgres psql -v ON_ERROR_STOP=1 -f "$1"
