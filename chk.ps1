$ErrorActionPreference='Stop'
$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile("$PWD\app\install.ps1",[ref]$null,[ref]$e); "PARSE errors: $($e.Count)"
pip install -q uv; $uv='uv'
& $uv venv --python 3.13 venv
$t=Get-Content app\install.ps1; $i=($t | Select-String "only-binary libzim").LineNumber-1
Invoke-Expression ($t[$i..($i+1)] -join "`n")
& venv\Scripts\python.exe -c "import libzim.reader; print('READER ok')"
