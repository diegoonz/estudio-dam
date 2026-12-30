# Estudio DAM (escritorio) - desinstalación
# Para la app y quita arranque, accesos y registro. La carpeta datos\ (con acceso.bin) NO se borra.
#
#   desinstalar.cmd              -> quita todo menos los datos
#   desinstalar.ps1 -SoloParar   -> solo para la app

param([switch]$SoloParar)

$app = $PSScriptRoot
Get-CimInstance Win32_Process -Filter "Name like 'python%' or Name like 'pyw%'" |
    Where-Object { $_.CommandLine -like "*estudio_escritorio.pyw*" } |
    ForEach-Object {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        Write-Host "Parado el proceso $($_.ProcessId)"
    }
if ($SoloParar) { return }

# Arranque con Windows
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
if (Get-ItemProperty -Path $run -Name 'EstudioDAM' -ErrorAction SilentlyContinue) {
    Remove-ItemProperty -Path $run -Name 'EstudioDAM'
    Write-Host 'Quitado el arranque con Windows'
}
# Accesos
foreach ($carpeta in 'Desktop', 'Programs') {
    $lnk = Join-Path ([Environment]::GetFolderPath($carpeta)) 'Estudio DAM.lnk'
    if (Test-Path $lnk) { Remove-Item $lnk; Write-Host "Eliminado $lnk" }
}
# Registro: Programas instalados, protocolo estudiodam:// e identidad de las notificaciones
foreach ($clave in 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\EstudioDAM',
                   'HKCU:\Software\Classes\estudiodam',
                   'HKCU:\Software\Classes\AppUserModelId\Diego.EstudioDAM') {
    if (Test-Path $clave) { Remove-Item $clave -Recurse; Write-Host "Eliminado $clave" }
}
Write-Host ''
Write-Host "Estudio DAM ya no arrancará solo. Tus datos y el acceso siguen en $app\datos" -ForegroundColor Green
