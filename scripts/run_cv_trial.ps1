param(
    [Parameter(Mandatory)] [ValidateSet('ssd','segment','segment-measure','rf-compare')] [string]$Trial,
    [Parameter(Mandatory)] [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$')] [string]$RunName
)

$ErrorActionPreference='Stop'
$root=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$docker=@((Get-Command docker.exe -ErrorAction SilentlyContinue).Source,
    (Join-Path $env:LOCALAPPDATA 'Programs/DockerDesktop/resources/bin/docker.exe'),
    (Join-Path $env:ProgramFiles 'Docker/Docker/resources/bin/docker.exe')) |
    Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if (-not $docker) { throw 'Docker Desktop CLI was not found.' }
$dataset = switch ($Trial) {
    'ssd' { 'rdd2022-potholes-v1' }
    'segment' { 'footpath-mask-trial-v1' }
    'segment-measure' { 'footpath-mask-trial-v1' }
    'rf-compare' { 'rdd2022-motorbike-training-v1' }
}
$source=Join-Path $root "data/ml/$dataset"
$mounts=@('--mount',"type=bind,src=$root/ml,dst=/workspace/ml,readonly",
    '--mount',"type=bind,src=$root/data/ml/YOLOX,dst=/opt/yolox,readonly",
    '--mount',"type=bind,src=$root/data/ml/runs,dst=/workspace/data/ml/runs")
if ($Trial -eq 'segment') {
    $weights='lraspp_mobilenet_v3_large-d234d4ea.pth'
    $expected='D234D4EAE9D55D5F76DE18B77CF0DC62C66FE5C5482758209D00F950C92BB280'
    $parts=@('train2017','val2017','train2017-masks','val2017-masks','annotations/instances_train2017.json','annotations/instances_val2017.json')
} elseif ($Trial -eq 'segment-measure') {
    $parts=@('val2017','val2017-masks','annotations/instances_val2017.json')
} elseif ($Trial -eq 'ssd') {
    $weights='ssdlite320_mobilenet_v3_large_coco-a79551df.pth'
    $expected='A79551DF90C79834BCD3BB3845EF9D966B5449A3A9B2833AE8404778CA5D65D2'
    $parts=@('train2017','val2017','annotations/instances_train2017.json','annotations/instances_val2017.json')
} else {
    $parts=@('train2017','annotations/instances_train2017.json')
}
foreach ($part in $parts) {
    $mounts+=@('--mount',"type=bind,src=$(Join-Path $source $part),dst=/dataset/$part,readonly")
}
$arguments=@()
if ($Trial -eq 'rf-compare') {
    $inputFile='/workspace/data/ml/runs/rf-motorbike-predictions-v1/predictions.json'
} elseif ($Trial -eq 'segment-measure') {
    $inputFile='/workspace/data/ml/runs/lraspp-bounded-v1/lraspp-best.pth'
} else {
    $weightPath=Join-Path $root "data/ml/checkpoints/$weights"
    if ((Get-FileHash -LiteralPath $weightPath -Algorithm SHA256).Hash -ne $expected) { throw 'Pretrained checkpoint hash differs.' }
    $mounts+=@('--mount',"type=bind,src=$weightPath,dst=/trial-pretrained.pth,readonly")
    $inputFile='/trial-pretrained.pth'
}
if ($Trial -in @('ssd','rf-compare')) {
    $baseline=Join-Path $root 'data/ml/runs/rdd2022-adamw-512-v1/best_ckpt.pth'
    if ((Get-FileHash -LiteralPath $baseline -Algorithm SHA256).Hash -ne '8AED6C721C6463CB17AF47CB1BD0F4CD3320F090BA5015C5EDB42B8ED73EFE64') { throw 'YOLOX baseline hash differs.' }
    $arguments+=@('--baseline','/workspace/data/ml/runs/rdd2022-adamw-512-v1/best_ckpt.pth')
}
& $docker run --pull never --rm --gpus all --network none --shm-size 1g @mounts urbanmind-rdd-training:2.10-cu128 python -m ml.cv_trials $Trial /dataset $inputFile "/workspace/data/ml/runs/$RunName" @arguments
if ($LASTEXITCODE -ne 0) { throw "$Trial did not complete." }
