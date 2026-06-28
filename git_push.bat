@echo off
setlocal

set /p REMOTE="https://github.com/unknown07ps/cerberus.git"

git init
git add .
git commit -m "init: cerberus code review agent"
git branch -M main
git remote add origin %REMOTE%
git push -u origin main

echo Done. Repo pushed to %REMOTE%
endlocal
