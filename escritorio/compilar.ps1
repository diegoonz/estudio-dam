# Reconstruye el ejecutable sin incluir datos ni credenciales.
# -SoloCompilar: deja el .exe en compilado\ y no toca EstudioDAM.exe (útil si la app está abierta: el
# ejecutable en uso está bloqueado y la copia fallaría al final).
param([string]$Python = 'py', [switch]$SoloCompilar)
$ErrorActionPreference = 'Stop'
$app = $PSScriptRoot
$temporal = Join-Path ([IO.Path]::GetTempPath()) ('EstudioDAM-build-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $temporal | Out-Null
$salida = Join-Path $app 'compilado'
$argumentosPython = @()
if ([IO.Path]::GetFileNameWithoutExtension($Python) -eq 'py') { $argumentosPython += '-3' }
& $Python @argumentosPython -m PyInstaller --noconfirm --clean --onefile --windowed --name EstudioDAM --icon (Join-Path $app 'icono.ico') --distpath $salida --workpath (Join-Path $temporal 'build') --specpath $temporal (Join-Path $app 'estudio_escritorio.pyw')
if ($LASTEXITCODE -ne 0) { throw 'Ha fallado la compilación de EstudioDAM.exe.' }
Remove-Item -LiteralPath $temporal -Recurse -Force -ErrorAction SilentlyContinue
if ($SoloCompilar) { Write-Host "Compilado en $salida\EstudioDAM.exe (sin sustituir el de uso)."; return }
if (Get-Process -Name EstudioDAM -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq (Join-Path $app 'EstudioDAM.exe') }) {
    throw "Cierra Estudio DAM antes de sustituir EstudioDAM.exe (el compilado nuevo está en $salida)."
}
Copy-Item -LiteralPath (Join-Path $salida 'EstudioDAM.exe') -Destination (Join-Path $app 'EstudioDAM.exe') -Force
Write-Host 'EstudioDAM.exe reconstruido. Ejecuta instalar.cmd para actualizar los accesos.'
