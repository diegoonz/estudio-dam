# Estudio DAM (escritorio) - instalación
# Arranque con Windows (oculta), accesos en el Escritorio y en el menú Inicio, y entrada en Programas instalados.
# No necesita permisos de administrador. Se ejecuta con doble clic en instalar.cmd (desde Claude no sirve:
# la app de Claude es MSIX y redirige el registro y AppData).

$ErrorActionPreference = 'Stop'
$app = $PSScriptRoot
$guion = Join-Path $app 'estudio_escritorio.pyw'
$icono = Join-Path $app 'icono.ico'
# Usa un recurso nuevo para evitar la caché del icono del libro anterior.
if (Test-Path -LiteralPath $icono) {
    $huellaIcono = (Get-FileHash -LiteralPath $icono -Algorithm SHA256).Hash.Substring(0, 12)
    $iconoVersionado = Join-Path $app ("icono-birrete-$huellaIcono.ico")
    Copy-Item -LiteralPath $icono -Destination $iconoVersionado -Force
    $icono = $iconoVersionado
}

# --- Programa: EstudioDAM.exe (con su icono en la barra de tareas) o, si falta, pythonw + guion ---
$exeApp = Join-Path $app 'EstudioDAM.exe'
if (Test-Path $exeApp) {
    $programa = $exeApp; $argumentos = ''
} else {
    $pythonw = $null
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py) {
        $exe = (& $py.Source -3 -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1)
        if ($exe) {
            $candidato = Join-Path (Split-Path $exe) 'pythonw.exe'
            if (Test-Path $candidato) { $pythonw = $candidato }
        }
    }
    if (-not $pythonw) { $pythonw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source }
    if (-not $pythonw) {
        Write-Host "No encuentro EstudioDAM.exe ni pythonw.exe." -ForegroundColor Red
        exit 1
    }
    $programa = $pythonw; $argumentos = "`"$guion`""
}
Write-Host "Instalando Estudio DAM desde: $app"
Write-Host "Programa: $programa"

# --- Parar una copia anterior en marcha (de pythonw o del .exe) ---
Get-CimInstance Win32_Process |
    Where-Object { $_.Name -eq 'EstudioDAM.exe' -or ($_.CommandLine -like "*estudio_escritorio.pyw*") } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 500

# --- Arranque con Windows (HKCU\...\Run, oculta: --inicio no abre ventana) ---
$orden = ("`"$programa`" $argumentos --inicio").Replace("  ", " ")
Set-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'EstudioDAM' -Value $orden

# --- Accesos con el icono ---
$shell = New-Object -ComObject WScript.Shell
function Nuevo-Acceso($ruta) {
    $lnk = $shell.CreateShortcut($ruta)
    $lnk.TargetPath = $programa
    $lnk.Arguments = $argumentos
    $lnk.WorkingDirectory = $app
    $lnk.IconLocation = "$icono,0"
    $lnk.Description = 'Estudio DAM: apuntes, entregas y avisos'
    $lnk.Save()
}
$escritorio = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Estudio DAM.lnk'
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Estudio DAM.lnk'
Nuevo-Acceso $escritorio
Nuevo-Acceso $menu

# Actualiza también el acceso ya anclado: las instalaciones antiguas apuntaban
# a pythonw y no tenían AppUserModelID. No se crean nuevos anclajes.
$anclado = Join-Path $env:APPDATA 'Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\Estudio DAM.lnk'
$rutasIdentidad = @($escritorio, $menu)
if (Test-Path -LiteralPath $anclado) {
    $anterior = $shell.CreateShortcut($anclado)
    $destinoAnterior = $anterior.TargetPath
    $guionAnterior = $anterior.Arguments
    if (($destinoAnterior -eq $exeApp) -or
        (($destinoAnterior -match '\\pythonw?\.exe$') -and ($guionAnterior -like "*`"$guion`"*"))) {
        $respaldoAnclado = Join-Path $app 'Estudio-DAM-anclado-anterior.lnk'
        if (-not (Test-Path -LiteralPath $respaldoAnclado)) {
            Copy-Item -LiteralPath $anclado -Destination $respaldoAnclado
        }
        Nuevo-Acceso $anclado
        $rutasIdentidad += $anclado
    }
}

# El acceso anclado y la ventana de Edge deben llevar el mismo AppUserModelID.
$argsIdentidad = @()
if ($argumentos) { $argsIdentidad += "`"$guion`"" }
$argsIdentidad += '--identificar-accesos'
$argsIdentidad += $rutasIdentidad | ForEach-Object { "`"$_`"" }
$registroAccesos = Start-Process -FilePath $programa -ArgumentList $argsIdentidad -WindowStyle Hidden -Wait -PassThru
if ($registroAccesos.ExitCode -ne 0) {
    throw 'No se ha podido asignar la identidad de Estudio DAM a los accesos directos.'
}

# --- Programas instalados (Configuración > Aplicaciones) ---
$u = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\EstudioDAM'
New-Item -Path $u -Force | Out-Null
Set-ItemProperty $u DisplayName 'Estudio DAM'
Set-ItemProperty $u DisplayVersion '1.0.0'
Set-ItemProperty $u Publisher 'Diego'
Set-ItemProperty $u InstallLocation $app
Set-ItemProperty $u DisplayIcon $icono
Set-ItemProperty $u UninstallString "`"$(Join-Path $app 'desinstalar.cmd')`""
Set-ItemProperty $u NoModify 1 -Type DWord
Set-ItemProperty $u NoRepair 1 -Type DWord

Write-Host ''
Write-Host "Arranque con Windows: HKCU\...\Run\EstudioDAM" -ForegroundColor Green
Write-Host "Escritorio: $escritorio" -ForegroundColor Green
Write-Host "Menú Inicio: $menu" -ForegroundColor Green

# --- Arrancar ahora (el servidor local no pide contraseña) ---
if ($argumentos) { Start-Process -FilePath $programa -ArgumentList $argumentos -WorkingDirectory $app -WindowStyle Hidden }
else { Start-Process -FilePath $programa -WorkingDirectory $app -WindowStyle Hidden }
Write-Host ''
Write-Host 'Si tenías Estudio DAM fijado con el icono de Python: botón derecho > Desanclar, y vuelve a anclar la ventana nueva.' -ForegroundColor Yellow
Write-Host 'Estudio DAM está en marcha. Para quitarlo: desinstalar.cmd o Programas instalados.' -ForegroundColor Cyan
