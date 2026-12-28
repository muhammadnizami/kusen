#!/bin/bash
runuser -u user -- env HOME=/home/user DISPLAY=:0 WINEDEBUG=-all wine /run/job/files/look.exe | tr -d '\r'; true
