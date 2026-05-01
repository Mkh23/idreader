param(
    [Parameter(Mandatory = $true)]
    [string]$ImagePath,
    [string]$OutDir = "",
    [int]$ExpectedLength = 4,
    [double]$MinDetConf = 0.15,
    [string]$Device = "cpu"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $OutDir) {
    $OutDir = Join-Path $Root "outputs"
}

python (Join-Path $Root "src/read_tag_image.py") `
  --image $ImagePath `
  --weights (Join-Path $Root "models/ear_tag_detector.pt") `
  --ocr_model_dir (Join-Path $Root "models/PP-OCRv5_server_rec") `
  --out_dir $OutDir `
  --expected_length $ExpectedLength `
  --min_det_conf $MinDetConf `
  --device $Device
