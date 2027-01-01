param([Parameter(Mandatory=$true)][string]$Root)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$state = [ordered]@{clicks=0; overlayClicks=0; text=''; mainHandle=0; overlayHandle=0; overlayShown=$false}
function Save-State {
  $tmp=Join-Path $Root 'state.tmp'
  $dst=Join-Path $Root 'state.json'
  [IO.File]::WriteAllText($tmp, ($state | ConvertTo-Json -Compress), [Text.UTF8Encoding]::new($false))
  [IO.File]::Move($tmp,$dst,$true)
}
$f=[Windows.Forms.Form]::new()
$f.Text='HCU Synthetic Fixture 20270101'
$f.StartPosition='Manual'
$f.Location=[Drawing.Point]::new(70,80)
$f.Size=[Drawing.Size]::new(410,300)
$f.TopMost=$true
$label=[Windows.Forms.Label]::new(); $label.Text='Synthetic text input'; $label.Location=[Drawing.Point]::new(20,20); $label.AutoSize=$true
$edit=[Windows.Forms.TextBox]::new(); $edit.AccessibleName='HCU Unique Text Field'; $edit.Location=[Drawing.Point]::new(20,55); $edit.Width=320
$button=[Windows.Forms.Button]::new(); $button.Text='HCU Unique Button'; $button.Location=[Drawing.Point]::new(20,105); $button.Size=[Drawing.Size]::new(160,35)
$panel=[Windows.Forms.Panel]::new(); $panel.Location=[Drawing.Point]::new(200,100); $panel.Size=[Drawing.Size]::new(120,80); $panel.BackColor=[Drawing.Color]::FromArgb(241,19,167)
$edit.add_TextChanged({$state.text=$edit.Text; Save-State})
$button.add_Click({$state.clicks++; Save-State})
$panel.add_Click({$state.clicks++; Save-State})
$f.Controls.AddRange(@($label,$edit,$button,$panel))
$o=[Windows.Forms.Form]::new()
$o.Text='HCU Synthetic Cover 20270101'
$o.StartPosition='Manual'; $o.Location=$f.Location; $o.Size=$f.Size; $o.TopMost=$true
$o.BackColor=[Drawing.Color]::FromArgb(30,90,180)
$o.add_Click({$state.overlayClicks++; Save-State})
$timer=[Windows.Forms.Timer]::new(); $timer.Interval=150
$timer.add_Tick({
  if((Test-Path (Join-Path $Root 'cover')) -and -not $state.overlayShown) {
    $o.Show(); $o.Activate(); $state.overlayShown=$true; $state.overlayHandle=$o.Handle.ToInt64(); Save-State
  }
  if(Test-Path (Join-Path $Root 'stop')) {$timer.Stop(); $o.Close(); $f.Close()}
})
$f.add_Shown({$f.Activate(); $state.mainHandle=$f.Handle.ToInt64(); Save-State; $timer.Start()})
[Windows.Forms.Application]::Run($f)
