<#
  Podešavanje potpisivanja koda za build (jednom, kad dobiješ sertifikat).
    .\podesi_potpis.ps1                 -> traži sertifikat u Windows store-u (Certum SimplySign, USB token...)
    .\podesi_potpis.ps1 -Pfx C:\x.pfx   -> koristi .pfx fajl
  Upiše signing.json, pa probno potpiše jedan fajl i kaže da li mu Windows veruje.
#>
param([string]$Pfx)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$py = Join-Path $root 'backend\.venv\Scripts\python.exe'
$cfgPath = Join-Path $root 'signing.json'

function Write-Cfg($obj) {
    $json = $obj | ConvertTo-Json
    [IO.File]::WriteAllText($cfgPath, $json, (New-Object Text.UTF8Encoding $false))
    Write-Host "Upisano: $cfgPath" -ForegroundColor Green
}

if ($Pfx) {
    if (-not (Test-Path $Pfx)) { throw "PFX ne postoji: $Pfx" }
    Write-Cfg ([ordered]@{ mode = 'pfx'; pfx = (Resolve-Path $Pfx).Path; pfx_password_env = 'SIGN_PFX_PASSWORD';
                          timestamp_url = 'http://timestamp.digicert.com'; description = 'Premijerski Transkrajber' })
    if (-not $env:SIGN_PFX_PASSWORD) {
        $sec = Read-Host 'Lozinka za PFX (ne čuva se nigde)' -AsSecureString
        $env:SIGN_PFX_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
    }
} else {
    $now = Get-Date
    $all = @(Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert |
             Where-Object { $_.HasPrivateKey -and $_.NotAfter -gt $now } | Sort-Object NotAfter -Descending)
    # samopotpisani (Subject == Issuer) ne prolaze Smart App Control ni SmartScreen
    $certs = @($all | Where-Object { $_.Subject -ne $_.Issuer })
    $self = @($all | Where-Object { $_.Subject -eq $_.Issuer })
    if ($certs.Count -eq 0) {
        Write-Host ''
        if ($self.Count) {
            Write-Host ("Preskačem {0} samopotpisan(ih) sertifikat(a) ({1}): Smart App Control ih ne prihvata." -f $self.Count, (($self | ForEach-Object Subject) -join ', ')) -ForegroundColor Yellow
        }
        Write-Host 'Nema sertifikata od priznatog izdavača u Windows store-u.' -ForegroundColor Yellow
        Write-Host '  - Certum: pokreni SimplySign Desktop i prijavi se (sertifikat se tada pojavi u store-u), pa pokreni ovo ponovo.'
        Write-Host '  - USB token: ubaci token i instaliraj drajver/softver proizvođača.'
        Write-Host '  - Imaš .pfx fajl: .\podesi_potpis.ps1 -Pfx C:\putanja\sertifikat.pfx'
        exit 1
    }
    $i = 0
    if ($certs.Count -gt 1) {
        for ($k = 0; $k -lt $certs.Count; $k++) {
            Write-Host ("[{0}] {1}  (važi do {2:yyyy-MM-dd}, izdao {3})" -f ($k + 1), $certs[$k].Subject, $certs[$k].NotAfter, $certs[$k].Issuer)
        }
        $i = [int](Read-Host 'Koji sertifikat (broj)') - 1
    }
    $c = $certs[$i]
    Write-Host "Sertifikat: $($c.Subject)  (izdao: $($c.Issuer))"
    $ts = if ($c.Issuer -match 'Certum|Asseco') { 'http://time.certum.pl' } else { 'http://timestamp.digicert.com' }
    Write-Cfg ([ordered]@{ mode = 'store'; thumbprint = $c.Thumbprint; timestamp_url = $ts; description = 'Premijerski Transkrajber' })
}

# Probni potpis na kopiji malog exe-a
Write-Host ''
Write-Host 'Probno potpisivanje...'
$tmp = Join-Path $env:TEMP ("transkrajber_sigtest_" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory $tmp | Out-Null
try {
    $probe = Join-Path $tmp 'probe.exe'
    $src = Join-Path $root 'build\dist\Transkrajber\Transkrajber.exe'
    if (-not (Test-Path $src)) { $src = Join-Path $root 'backend\.venv\Scripts\python.exe' }
    Copy-Item $src $probe
    $env:PYTHONIOENCODING = 'utf-8'
    & $py -c "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[2]); import signing; signing.sign_files(signing.load_config(), [Path(sys.argv[1])])" $probe $root
    if ($LASTEXITCODE -ne 0) { throw 'Probno potpisivanje nije uspelo (vidi poruku iznad).' }
    $sig = Get-AuthenticodeSignature $probe
    if ($sig.Status -eq 'Valid') {
        Write-Host ''
        Write-Host 'SVE RADI: potpis je važeći i Windows veruje sertifikatu.' -ForegroundColor Green
        Write-Host 'Sad pokreni build.bat - installer i svi fajlovi u njemu biće potpisani.'
    } else {
        Write-Host ''
        Write-Host "Potpis je napravljen, ali Windows kaže: $($sig.Status) - $($sig.StatusMessage)" -ForegroundColor Yellow
        Write-Host 'Smart App Control prihvata samo sertifikate od priznatih izdavača (Certum, Sectigo, DigiCert, Azure...).'
    }
} finally {
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
