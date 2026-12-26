# Baja a este PC las copias de la base de cuentas que todavía no tiene y las comprueba.
#   descargar-copias.ps1              baja las que falten
#   descargar-copias.ps1 -Programar   además lo deja puesto cada día para el usuario actual
# No borra nada: un año entero ocupa unos 50 MB.
param(
  [string]$Destino = "$env:USERPROFILE\xstream-copias",
  [string]$Servidor = 'xstream',
  [string]$Hora = '22:15',
  [double]$AvisarTrasDias = 3,
  [switch]$Programar
)
$ErrorActionPreference = 'Stop'
$abrir = "$env:SystemRoot\System32\OpenSSH"
$opciones = '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=20'
$registro = Join-Path $Destino 'registro.txt'

function Anotar($texto) {
  Add-Content -LiteralPath $registro -Encoding UTF8 -Value ('{0:yyyy-MM-dd HH:mm:ss}  {1}' -f (Get-Date), $texto)
}

# La descarga puede llegar entera y no ser una base. Se abre el comprimido y se mira la cabecera.
function Test-Base($ruta) {
  $archivo = [IO.File]::OpenRead($ruta)
  try {
    $gzip = New-Object IO.Compression.GZipStream($archivo, [IO.Compression.CompressionMode]::Decompress)
    $datos = New-Object IO.MemoryStream
    $gzip.CopyTo($datos)
    return [Text.Encoding]::ASCII.GetString($datos.ToArray(), 0, 15) -eq 'SQLite format 3'
  } catch { return $false } finally { $archivo.Dispose() }
}

function Show-Aviso($texto) {
  $null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
  $xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent('ToastText02')
  $lineas = $xml.GetElementsByTagName('text')
  $null = $lineas.Item(0).AppendChild($xml.CreateTextNode('Copias de Xstream'))
  $null = $lineas.Item(1).AppendChild($xml.CreateTextNode($texto))
  $app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
  [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show(
    [Windows.UI.Notifications.ToastNotification]::new($xml))
}

if (-not (Test-Path -LiteralPath $Destino)) {
  $null = New-Item -ItemType Directory -Path $Destino
  # Contienen usuarios y claves con hash: solo este usuario, el sistema y los administradores.
  & icacls.exe $Destino /inheritance:r /grant:r "${env:USERNAME}:(OI)(CI)F" '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' /q | Out-Null
  if ($LASTEXITCODE) { throw 'No se pudieron limitar los permisos de la carpeta.' }
}

if ($Programar) {
  $propio = Join-Path $Destino 'descargar-copias.ps1'
  if ($PSCommandPath -ne $propio) { Copy-Item -LiteralPath $PSCommandPath -Destination $propio -Force }
  $accion = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\conhost.exe" -Argument (
    '--headless powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "{0}" -Destino "{1}" -Servidor {2}' -f $propio, $Destino, $Servidor)
  $ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -MultipleInstances IgnoreNew
  $null = Register-ScheduledTask -TaskName 'Xstream - descargar copias' -Force -Action $accion -Settings $ajustes `
    -Trigger (New-ScheduledTaskTrigger -Daily -At $Hora) `
    -Description 'Baja cada día las copias de la base de cuentas de Xstream y avisa si llevan días sin renovarse.'
}

$salida = 0
try {
  $lista = & "$abrir\ssh.exe" @opciones $Servidor 'cd /var/backups/xstream && sha256sum state-*.sqlite.gz'
  if ($LASTEXITCODE) { throw "el servidor no contesta (ssh $LASTEXITCODE)" }
  $nuevas = 0
  foreach ($linea in $lista) {
    if ($linea -notmatch '^([0-9a-f]{64})  (state-\d{8}T\d{6}Z\.sqlite\.gz)$') { continue }
    $suma, $nombre = $Matches[1], $Matches[2]
    $final = Join-Path $Destino $nombre
    if ((Test-Path -LiteralPath $final) -and (Get-FileHash -LiteralPath $final).Hash -eq $suma) { continue }
    & "$abrir\scp.exe" -q @opciones "${Servidor}:/var/backups/xstream/$nombre" "$final.parte"
    if ($LASTEXITCODE) { throw "no se pudo bajar $nombre (scp $LASTEXITCODE)" }
    if ((Get-FileHash -LiteralPath "$final.parte").Hash -ne $suma -or -not (Test-Base "$final.parte")) {
      Remove-Item -LiteralPath "$final.parte"
      throw "$nombre llegó dañada"
    }
    Move-Item -LiteralPath "$final.parte" -Destination $final -Force
    $nuevas++
  }
  Anotar "bien: $nuevas nuevas, $(@(Get-ChildItem -LiteralPath $Destino -Filter 'state-*.sqlite.gz').Count) en total"
} catch {
  $salida = 1
  Anotar "fallo: $($_.Exception.Message)"
}

# También avisa si el servidor deja de hacer copias aunque la descarga vaya bien.
$ultima = Get-ChildItem -LiteralPath $Destino -Filter 'state-*.sqlite.gz' | Sort-Object Name | Select-Object -Last 1
$fecha = [datetime]::MinValue
if ($ultima) {
  $fecha = [datetime]::ParseExact($ultima.Name.Substring(6, 15), "yyyyMMdd'T'HHmmss", [cultureinfo]::InvariantCulture)
}
if (([datetime]::UtcNow - $fecha).TotalDays -gt $AvisarTrasDias) {
  Anotar 'aviso: no hay copias recientes'
  Show-Aviso "No hay ninguna copia de los últimos días. Mira $registro"
}
exit $salida
