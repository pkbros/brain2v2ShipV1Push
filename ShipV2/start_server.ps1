$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'D:\projects\brain2v2\ShipV2'
& 'D:\projects\brain2v2\.venv\Scripts\python.exe' -B 'D:\projects\brain2v2\ShipV2\main.py' serve --host 0.0.0.0 --port 8770
