# Creates the permanent signing key of the CCnC Android app. Run it ONCE:
#   powershell -ExecutionPolicy Bypass -File tools\make-signing-key.ps1
# Nothing has to be installed. The key is not sent anywhere.
param([string]$OutDir = (Join-Path ([Environment]::GetFolderPath("MyDocuments")) "CCnC-key"))
$ErrorActionPreference = "Stop"

$pfx = Join-Path $OutDir "ccnc.pfx"
if (Test-Path $pfx) { throw "The key already exists: $pfx. Do not create a second one: updates would stop installing." }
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

Write-Host "Done: $OutDir"
Write-Host "Paste the contents of the two .txt files into GitHub secrets with the same names."
Write-Host "Keep the folder in two places. If you lose the key, you cannot update the APK from GitHub any more."
