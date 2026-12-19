# Export the deck to PDF + per-slide PNG previews using local PowerPoint.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$pptx = Join-Path $here "CodeFlight_Pitch_Deck_v3.pptx"
$pdf = Join-Path $here "CodeFlight_Pitch_Deck_v3.pdf"
$png = Join-Path $here "preview"
New-Item -ItemType Directory -Force -Path $png | Out-Null

$app = New-Object -ComObject PowerPoint.Application
try {
    $pres = $app.Presentations.Open($pptx, $true, $false, $false)
    $pres.SaveAs($pdf, 32)  # ppSaveAsPDF
    $i = 1
    foreach ($slide in $pres.Slides) {
        $slide.Export((Join-Path $png ("slide_{0}.png" -f $i)), "PNG", 1920, 1080)
        $i++
    }
    $pres.Close()
} finally {
    $app.Quit()
}
Write-Output "Exported $pdf and PNG previews to $png"
