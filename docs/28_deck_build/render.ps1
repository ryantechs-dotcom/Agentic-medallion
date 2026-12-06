# Export every slide of a .pptx to PNG with PowerPoint (true fonts), for visual QA.
#   powershell -File render.ps1 <deck.pptx> <outDir> [slide numbers, comma-separated]
param([string]$Deck, [string]$OutDir, [string]$Only = "")
$OutDir = (New-Item -ItemType Directory -Force $OutDir).FullName
$want = @()
if ($Only) { $want = $Only.Split(",") | ForEach-Object { [int]$_ } }
$pp = New-Object -ComObject PowerPoint.Application
$p = $pp.Presentations.Open((Resolve-Path $Deck).Path, -1, 0, 0)
foreach ($s in $p.Slides) {
    if ($want.Count -eq 0 -or $want -contains $s.SlideIndex) {
        $s.Export("$OutDir\slide-$($s.SlideIndex).png", "PNG", 1600, 900)
    }
}
$p.Close()
$pp.Quit()
Write-Output "rendered to $OutDir"
