"""Synthetic NetSecurity commands for the full PowerShell snapshot script."""

FAKE_NETSECURITY = r"""
function Get-NetIPAddress { param($IPAddress) [pscustomobject]@{AddressState='Preferred';InterfaceIndex=7;PrefixLength=24} }
function Get-NetAdapter { param($InterfaceIndex) [pscustomobject]@{HardwareInterface=$true;Status='Up'} }
function Get-NetConnectionProfile { param($InterfaceIndex) [pscustomobject]@{NetworkCategory='Private'} }
function Get-NetFirewallProfile {
    param($PolicyStore,$Name)
    [pscustomobject]@{DisabledInterfaceAliases=@();Enabled=$true;AllowInboundRules=$true;DefaultInboundAction='Block'}
}
function Get-NetFirewallRule {
    param($PolicyStore,$Direction,$Enabled,$Action)
    foreach($id in @('allow','other','udp','unknown')) {
        [pscustomobject]@{InstanceID=$id;Profile='Private';EdgeTraversalPolicy='Block'}
    }
}
function Get-NetFirewallPortFilter {
    [CmdletBinding()] param([Parameter(ValueFromPipeline=$true)]$Rule)
    process {
        if ($env:PC_SYNTHETIC_MISSING -eq '1' -and $Rule.InstanceID -eq 'other') { return }
        $protocol=if ($Rule.InstanceID -eq 'udp') {'UDP'} else {'TCP'}
        $local=if ($Rule.InstanceID -eq 'other') {'443'} elseif ($Rule.InstanceID -eq 'unknown') {'RPC'} else {'18443'}
        $result=[pscustomobject]@{InstanceID=$Rule.InstanceID;Protocol=$protocol;LocalPort=$local;RemotePort='Any'}
        $result
        if ($env:PC_SYNTHETIC_DUPLICATE -eq '1' -and $Rule.InstanceID -eq 'other') { $result }
    }
}
function Get-NetFirewallAddressFilter {
    [CmdletBinding()] param([Parameter(ValueFromPipeline=$true)]$Rule)
    process {
        $remote=if ($Rule.InstanceID -eq 'unknown') {'Any'} else {'192.168.7.0/24'}
        [pscustomobject]@{InstanceID=$Rule.InstanceID;LocalAddress='Any';RemoteAddress=$remote}
    }
}
function Get-NetFirewallApplicationFilter {
    [CmdletBinding()] param([Parameter(ValueFromPipeline=$true)]$Rule)
    process { [pscustomobject]@{InstanceID=$Rule.InstanceID;Program='C:\Synthetic\PersonalContext.exe';Package='Any'} }
}
function Get-NetFirewallServiceFilter {
    [CmdletBinding()] param([Parameter(ValueFromPipeline=$true)]$Rule)
    process { [pscustomobject]@{InstanceID=$Rule.InstanceID;Service='Any'} }
}
function Get-NetFirewallInterfaceFilter {
    [CmdletBinding()] param([Parameter(ValueFromPipeline=$true)]$Rule)
    process { [pscustomobject]@{InstanceID=$Rule.InstanceID;InterfaceAlias='Any'} }
}
function Get-NetFirewallInterfaceTypeFilter {
    [CmdletBinding()] param([Parameter(ValueFromPipeline=$true)]$Rule)
    process { [pscustomobject]@{InstanceID=$Rule.InstanceID;InterfaceType='Any'} }
}
function Get-NetFirewallSecurityFilter {
    [CmdletBinding()] param([Parameter(ValueFromPipeline=$true)]$Rule)
    process { [pscustomobject]@{InstanceID=$Rule.InstanceID;Authentication='NotRequired';Encryption='NotRequired';
        LocalUser='Any';RemoteUser='Any';RemoteMachine='Any';OverrideBlockRules=$false} }
}
"""
