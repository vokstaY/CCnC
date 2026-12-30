# Создаёт постоянный ключ подписи Android-приложения CCnC. Запускать ОДИН раз:
#   powershell -ExecutionPolicy Bypass -File tools\make-signing-key.ps1
# Ничего ставить не нужно. Ключ никуда не отправляется.
param([string]$OutDir = (Join-Path ([Environment]::GetFolderPath("MyDocuments")) "CCnC-key"))
$ErrorActionPreference = "Stop"

$pfx = Join-Path $OutDir "ccnc.pfx"
if (Test-Path $pfx) { throw "Ключ уже есть: $pfx. Второй создавать нельзя: обновления перестанут ставиться." }
New-Item -ItemType Directory -Force $OutDir | Out-Null

$bytes = New-Object byte[] 24
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$password = ([BitConverter]::ToString($bytes) -replace "-", "").ToLower()

$cert = New-SelfSignedCertificate -Type Custom -Subject "CN=CCnC" -KeyAlgorithm RSA -KeyLength 4096 `
    -HashAlgorithm SHA256 -KeyExportPolicy Exportable -NotAfter (Get-Date).AddYears(40) `
    -CertStoreLocation "Cert:\CurrentUser\My"
try {
    Export-PfxCertificate -Cert $cert -FilePath $pfx `
        -Password (ConvertTo-SecureString $password -AsPlainText -Force) | Out-Null
} finally {
    Remove-Item "Cert:\CurrentUser\My\$($cert.Thumbprint)" -DeleteKey
}
[IO.File]::WriteAllText((Join-Path $OutDir "CCNC_KEYSTORE_PASSWORD.txt"), $password)
[IO.File]::WriteAllText((Join-Path $OutDir "CCNC_KEYSTORE_BASE64.txt"),
    [Convert]::ToBase64String([IO.File]::ReadAllBytes($pfx)))

Write-Host "Готово: $OutDir"
Write-Host "Содержимое двух файлов .txt вставьте в секреты GitHub с такими же именами."
Write-Host "Папку сохраните в двух местах. Потеряете ключ - не сможете обновлять APK с GitHub."
