"""PowerShell prefilter that never discards an unknown inbound allow rule."""

PREFILTER = r"""
function Test-PcPossiblePort($pcFilter, [int]$pcTargetPort) {
    if ($null -eq $pcFilter -or $null -eq $pcFilter.Protocol) { return $true }
    if ($pcFilter.Protocol.ToString().ToUpperInvariant() -in @('UDP','17','ICMPV4','ICMPV6','1','58')) { return $false }
    $pcValues = @($pcFilter.LocalPort)
    if ($pcValues.Count -eq 0 -or $pcValues.Count -gt 64) { return $true }
    foreach ($pcValue in $pcValues) {
        if ($pcValue -isnot [string]) { return $true }
        if ($pcValue -in @('Any','*')) { return $true }
        if ($pcValue -cnotmatch '^([0-9]{1,5})(?:-([0-9]{1,5}))?$') { return $true }
        $pcFirst = [int]$Matches[1]
        $pcLast = if ($Matches[2]) { [int]$Matches[2] } else { $pcFirst }
        if ($pcFirst -gt $pcLast -or $pcLast -gt 65535) { return $true }
        if ($pcFirst -le $pcTargetPort -and $pcTargetPort -le $pcLast) { return $true }
    }
    return $false
}
"""
