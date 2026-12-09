$ErrorActionPreference = 'Stop'
$paths = @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*'
)
$items = @(
    foreach ($path in $paths) {
        # A missing WOW6432Node branch on a 32-bit OS is normal; access errors are not.
        $parent = Split-Path $path
        if (Test-Path $parent) {
            Get-ItemProperty $path -ErrorAction Stop | Where-Object { $_.DisplayName } |
                ForEach-Object {
                    $productCode = ''
                    if ($_.PSChildName -match '^\{[0-9A-Fa-f-]{36}\}$') { $productCode = $_.PSChildName }
                    [PSCustomObject]@{
                        DisplayName = $_.DisplayName
                        DisplayVersion = $_.DisplayVersion
                        Publisher = $_.Publisher
                        InstallDate = $_.InstallDate
                        InstallLocation = $_.InstallLocation
                        UninstallString = $_.UninstallString
                        QuietUninstallString = $_.QuietUninstallString
                        WindowsInstaller = $_.WindowsInstaller
                        ProductCode = $productCode
                    }
                }
        }
    }
)
'LSC_JSON_BEGIN'
ConvertTo-Json -InputObject @($items) -Depth 4 -Compress
'LSC_JSON_END'

$operatingSystem = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$pendingReboot = (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') -or
    (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired')
$sessionManager = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager'
if ($sessionManager.PendingFileRenameOperations) { $pendingReboot = $true }
'LSC_SYSTEM_BEGIN'
[PSCustomObject]@{
    os = $operatingSystem.ProductName + ' (build ' + $operatingSystem.CurrentBuild + ')'
    hostname = $env:COMPUTERNAME
    reboot = [bool]$pendingReboot
} | ConvertTo-Json -Compress
'LSC_SYSTEM_END'
