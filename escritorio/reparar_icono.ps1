# Repara accesos y ventana de Estudio DAM; no reinicia Explorer ni borra cachés.
$ErrorActionPreference = 'Stop'
$app = $PSScriptRoot
$exe = Join-Path $app 'EstudioDAM.exe'
$guion = Join-Path $app 'estudio_escritorio.pyw'
$icono = Join-Path $app 'icono.ico'
if (-not (Test-Path -LiteralPath $exe)) { throw 'No se encuentra EstudioDAM.exe.' }
# Un nombre distinto evita reutilizar el icono del libro guardado por Windows.
$huella = (Get-FileHash -LiteralPath $icono -Algorithm SHA256).Hash.Substring(0, 12)
$iconoNuevo = Join-Path $app ("icono-birrete-$huella.ico")
Copy-Item -LiteralPath $icono -Destination $iconoNuevo -Force
$shell = New-Object -ComObject WScript.Shell
$rutas = @(
    (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Estudio DAM.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Programs')) 'Estudio DAM.lnk'),
    (Join-Path $env:APPDATA 'Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\Estudio DAM.lnk')
)
$corregidos = @()
$copiaDir = Join-Path $app ('copias-accesos\' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
foreach ($ruta in $rutas) {
    if (-not (Test-Path -LiteralPath $ruta)) { continue }
    $acceso = $shell.CreateShortcut($ruta)
    if (($acceso.TargetPath -ne $exe) -and
        -not (($acceso.TargetPath -match '\\pythonw?\.exe$') -and
              ($acceso.Arguments -like "*`"$guion`"*"))) { continue }
    New-Item -ItemType Directory -Path $copiaDir -Force | Out-Null
    Copy-Item -LiteralPath $ruta -Destination (Join-Path $copiaDir ("acceso-$($corregidos.Count).lnk"))
    $acceso.TargetPath = $exe
    $acceso.Arguments = ''
    $acceso.WorkingDirectory = $app
    $acceso.IconLocation = "$iconoNuevo,0"
    $acceso.Description = 'Estudio DAM: apuntes, entregas y avisos'
    $acceso.Save()
    $corregidos += $ruta
}
if (-not $corregidos.Count) { throw 'No se encuentran accesos de Estudio DAM que se puedan reparar.' }
Write-Host "Reparados $($corregidos.Count) accesos con el birrete y la identidad de Estudio DAM." -ForegroundColor Green
Write-Host "Copia de los accesos anteriores: $copiaDir"
# Sustituye también el servicio anterior: --abrir por sí solo no lo actualiza.
# Solo detiene ejecutables de esta instalación; conserva las ventanas de Edge.
Get-CimInstance Win32_Process |
    Where-Object { $_.Name -eq 'EstudioDAM.exe' -and $_.ExecutablePath -eq $exe } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
$compilado = Join-Path $app 'compilado\EstudioDAM.exe'
if ((Test-Path -LiteralPath $compilado) -and
    ((Get-FileHash -LiteralPath $compilado).Hash -ne (Get-FileHash -LiteralPath $exe).Hash)) {
    New-Item -ItemType Directory -Path $copiaDir -Force | Out-Null
    Copy-Item -LiteralPath $exe -Destination (Join-Path $copiaDir 'EstudioDAM.exe')
    $sustituido = $false
    for ($intento = 0; $intento -lt 20; $intento++) {
        try {
            Copy-Item -LiteralPath $compilado -Destination $exe -Force
            $sustituido = $true
            break
        } catch {
            Start-Sleep -Milliseconds 250
        }
    }
    if (-not $sustituido) { throw 'Windows mantiene bloqueado el ejecutable. Cierra Estudio DAM y vuelve a ejecutar la reparación.' }
}
$argsIdentidad = @('--identificar-accesos') + @($corregidos | ForEach-Object { "`"$_`"" })
$proceso = Start-Process -FilePath $exe -ArgumentList $argsIdentidad -WindowStyle Hidden -Wait -PassThru
if ($proceso.ExitCode -ne 0) { throw 'No se ha podido asignar la identidad a los accesos.' }
Start-Process -FilePath $exe -ArgumentList '--inicio' -WorkingDirectory $app -WindowStyle Hidden
Start-Process -FilePath $exe -ArgumentList '--abrir' -WorkingDirectory $app -WindowStyle Hidden
Write-Host 'Servicio actualizado y ventana abierta: ambos usan el birrete.'
