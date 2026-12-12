param(
    [ValidateSet('Check', 'Fit', 'Train', 'Test', 'Chandigarh', 'Footpath', 'FootpathChandigarh', 'Diagnose')]
    [string]$Phase = 'Train',
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$')]
    [string]$RunName = 'rdd2022-local-v2',
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$')]
    [string]$FitRunName = '',
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$')]
    [string]$WarmStartRun = '',
    [ValidateSet('Tiny', 'Small')]
    [string]$Variant = 'Tiny',
    [ValidateRange(1, 300)]
    [int]$Epochs = 10,
    [ValidateRange(2, 32)]
    [int]$BatchSize = 4,
    [ValidateRange(0.00001, 0.01)]
    [double]$LearningRate = 0.0005,
    [ValidateSet(512, 640, 768)]
    [int]$DiagnosticSize = 0,
    [switch]$DiagnosticTiles,
    [ValidateSet(512, 640, 768)]
    [int]$TrainingSize = 0,
    [ValidateRange(0, 0.99)]
    [double]$PositiveFraction = 0,
    [string]$DatasetDirectory = 'data/ml/rdd2022-potholes-v1',
    [string]$FitDatasetDirectory = 'data/ml/pothole-fit-diagnostic-v1',
    [string]$HoldoutDirectory = 'data/ml/chandigarh-pothole-holdout-v1'
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$dockerCommand = Get-Command docker.exe -ErrorAction SilentlyContinue
if ($dockerCommand) {
    $docker = $dockerCommand.Source
} else {
    $docker = @(
        (Join-Path $env:LOCALAPPDATA 'Programs/DockerDesktop/resources/bin/docker.exe'),
        (Join-Path $env:ProgramFiles 'Docker/Docker/resources/bin/docker.exe')
    ) | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
}
if (-not $docker) { throw 'Docker Desktop CLI was not found.' }

$image = 'urbanmind-rdd-training:2.10-cu128'
$dataset = (Resolve-Path -LiteralPath (Join-Path $root $DatasetDirectory)).Path
$config = Get-Content -Raw -LiteralPath (Join-Path $dataset 'dataset.json') | ConvertFrom-Json
$requiredScope = switch ($Phase) {
    'Fit' { 'rdd2022_training_fit_diagnostic' }
    { $_ -in @('Footpath','FootpathChandigarh') } { 'footpath_external_development' }
    'Diagnose' { if ($config.dataset_scope -in @('rdd2022_country_benchmark','footpath_external_development')) { $config.dataset_scope } }
    default { 'rdd2022_country_benchmark' }
}
$requiredClass = if ($requiredScope -eq 'footpath_external_development') { 'footpath_surface_defect' } else { 'pothole' }
if ($config.dataset_scope -ne $requiredScope -or ($config.classes -join ',') -ne $requiredClass) {
    throw "Choose the prepared $requiredScope dataset for $requiredClass."
}
$ml = Join-Path $root 'ml'
$yolox = Join-Path $root 'data/ml/YOLOX'
$weights = Join-Path $root 'data/ml/checkpoints'
$runs = Join-Path $root 'data/ml/runs'
foreach ($file in @(
    (Join-Path $ml 'yolox_exp.py'),
    (Join-Path $yolox 'tools/train.py'),
    (Join-Path $weights 'yolox_tiny.pth')
)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Required file is missing: $file" }
}

& $docker image inspect --format '{{.Id}}' $image
if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop and ensure the training image is available.' }

function Read-Evaluation($Log, $Scope, $Split, $Region) {
    $content = Get-Content -LiteralPath $Log -Raw -Encoding UTF8
    $reports = [regex]::Matches($content, 'Evaluation results:\r?\n\s*(\{[\s\S]*?\r?\n\})')
    if ($reports.Count -eq 0) { throw "No evaluation report found in $Log." }
    $result = $reports[$reports.Count - 1].Groups[1].Value | ConvertFrom-Json
    if ($result.dataset_scope -ne $Scope -or $result.split -ne $Split -or $result.region -ne $Region) {
        throw "Unexpected dataset split or region in $Log."
    }
    return $result
}

$flags = @('--pull','never','--rm','--gpus','all','--network','none','--shm-size','1g',
    '--mount',"type=bind,src=$ml,dst=/workspace/ml,readonly",
    '--mount',"type=bind,src=$yolox,dst=/opt/yolox,readonly",
    '--mount',"type=bind,src=$weights,dst=/checkpoints,readonly",
    '--mount',"type=bind,src=$runs,dst=/workspace/data/ml/runs",
    '--env','URBANMIND_DEFECT_DATASET=/dataset')
function New-DatasetMount($Directory, $Folds) {
    $paths = @('dataset.json')
    foreach ($fold in $Folds) { $paths += @($fold, "annotations/instances_$fold.json") }
    foreach ($relative in $paths) {
        '--mount'
        "type=bind,src=$(Join-Path $Directory $relative),dst=/dataset/$relative,readonly"
    }
}

if ($Phase -eq 'Check') {
    # Windows PowerShell 5.1 can strip embedded quotes in native arguments.
    & $docker run --pull never --rm --gpus all --network none $image python -c 'import torch; assert torch.cuda.is_available(); value = torch.ones(1).cuda().item(); assert value == 1; print(torch.__version__, torch.cuda.get_device_name(0))'
    if ($LASTEXITCODE -ne 0) { throw 'CUDA preflight failed.' }
    return
}

$run = Join-Path $runs $RunName
$summaryName = if ($requiredScope -eq 'footpath_external_development') { 'development-validation.json' } else { 'japan-validation.json' }
$isLocalHoldout = $Phase -in @('Chandigarh','FootpathChandigarh')
$summaryFile = Join-Path $run $summaryName
if ($Phase -in @('Fit', 'Train', 'Footpath')) {
    $trainMount = @(New-DatasetMount $dataset @('train2017','val2017'))
    if (Test-Path -LiteralPath $run) { throw "Run $RunName already exists. Choose a new run name." }
    if ($Phase -eq 'Train') {
        if (-not $FitRunName) { throw 'Supply the passing learning check using -FitRunName.' }
        $fit = Get-Content -Raw -LiteralPath (Join-Path $runs "$FitRunName/japan-validation.json") | ConvertFrom-Json
        $fitDataset = Join-Path $root "$FitDatasetDirectory/dataset.json"
        $fitMetadata = Get-Content -Raw -LiteralPath $fitDataset | ConvertFrom-Json
        $stats = $fit.evaluation.classes.pothole
        if ($fit.checkpoint -notin @('best_ckpt.pth','last_epoch_ckpt.pth') -or
            $fit.evaluation.dataset_scope -ne 'rdd2022_training_fit_diagnostic' -or $fit.evaluation.split -ne 'val' -or
            $fit.evaluation.confidence -ne 0.25 -or $fit.evaluation.iou -ne 0.5 -or
            $stats.precision -lt 0.75 -or $stats.recall -lt 0.75 -or $fit.evaluation.coco_ap50 -lt 0.75 -or
            (Get-FileHash -LiteralPath $fitDataset -Algorithm SHA256).Hash -ne $fit.dataset_sha256 -or
            $fitMetadata.source_dataset_sha256 -notin @((Get-FileHash -LiteralPath (Join-Path $dataset 'dataset.json') -Algorithm SHA256).Hash, $config.base_dataset_sha256) -or
            (Get-FileHash -LiteralPath (Join-Path $runs "$FitRunName/$($fit.checkpoint)") -Algorithm SHA256).Hash -ne $fit.checkpoint_sha256) {
            throw 'The isolated learning check is below the required precision, recall, or AP50, or its artifacts differ.'
        }
    }
    New-Item -ItemType Directory -Force -Path $runs | Out-Null
    $warmup = if ($Epochs -ge 4 -and -not $WarmStartRun) { 1 } else { 0 }
    $noAug = if ($Epochs -ge 5) { 2 } else { 0 }
    $pretrained = if ($Variant -eq 'Small') { 'yolox_s.pth' } else { 'yolox_tiny.pth' }
    $expectedHash = if ($Variant -eq 'Small') { 'F55DED7181E1B0C13285C56E7790B8F0E8F8DB590FE4EDB37F0B7F345C913A30' } else { 'CC9AA3FA13339DF8417CBCE77432960ED44225ED040C7FCB6068F023792551FD' }
    $width = if ($Variant -eq 'Small') { '0.5' } else { '0.375' }
    if ((Get-FileHash -LiteralPath (Join-Path $weights $pretrained) -Algorithm SHA256).Hash -ne $expectedHash) {
        throw 'The pretrained checkpoint checksum differs from the approved source.'
    }
    $initialCheckpoint = "/checkpoints/$pretrained"
    $testSize = '(512,512)'
    $grid = '(16,16)'
    if ($WarmStartRun) {
        if ($Phase -eq 'Fit') { throw 'The learning check must start from pretrained weights.' }
        $prior = Get-Content -Raw -LiteralPath (Join-Path $runs "$WarmStartRun/$summaryName") | ConvertFrom-Json
        $currentHash = (Get-FileHash -LiteralPath (Join-Path $dataset 'dataset.json') -Algorithm SHA256).Hash
        if ($prior.checkpoint -notin @('best_ckpt.pth','last_epoch_ckpt.pth') -or
            $prior.evaluation.split -ne 'val' -or $prior.evaluation.dataset_scope -ne $requiredScope -or
            $(if ($prior.variant) { $prior.variant } else { 'Tiny' }) -ne $Variant -or
            $prior.dataset_sha256 -notin @($currentHash, $config.base_dataset_sha256) -or
            (Get-FileHash -LiteralPath (Join-Path $runs "$WarmStartRun/$($prior.checkpoint)") -Algorithm SHA256).Hash -ne $prior.checkpoint_sha256) {
            throw 'The warm-start checkpoint or development data differs from the saved validation report.'
        }
        $initialCheckpoint = "data/ml/runs/$WarmStartRun/$($prior.checkpoint)"
        $testSize = '(640,640)'
        $grid = '(20,20)'
    }
    if ($Variant -eq 'Small') {
        if ($Phase -eq 'Fit') { throw 'The existing fit gate verifies the Tiny training recipe.' }
        $testSize = '(640,640)'
        $grid = '(20,20)'
    }
    if ($TrainingSize -and $Phase -ne 'Fit') {
        $testSize = "($TrainingSize,$TrainingSize)"
        $blocks = $TrainingSize / 32
        $grid = "($blocks,$blocks)"
    }
    if ($Phase -eq 'Fit') {
        $testSize = '(416,416)'
        $precisionFlags = @()
        $printEvery = [int][Math]::Max(1, [Math]::Floor(($config.positive_images + $config.negative_images) / $BatchSize))
        $options = @('warmup_epochs','0','no_aug_epochs','0','mosaic_prob','0','flip_prob','0','hsv_prob','0',
            'ema','False','use_adamw','True','basic_lr_per_img','0.000125','scheduler','cos','random_size','(13,13)','eval_interval','10')
    } else {
        $precisionFlags = @('--fp16')
        $printEvery = [int][Math]::Min(50, [Math]::Max(1, [Math]::Floor($config.splits.train.images / $BatchSize)))
        $rate = ($LearningRate / $BatchSize).ToString([System.Globalization.CultureInfo]::InvariantCulture)
        $options = @('use_adamw','True','basic_lr_per_img',$rate,'data_num_workers','2',
            'warmup_epochs',"$warmup",'no_aug_epochs',"$noAug",'mosaic_prob','0.35','mosaic_scale','(0.8,1.25)',
            'random_size',$grid,'input_size',$testSize,'test_size',$testSize,'eval_interval','2')
        if ($WarmStartRun -or $Variant -eq 'Small') {
            $mosaic = if ($Phase -eq 'Footpath') { '0' } else { '0.12' }
            $fraction = if ($Phase -eq 'Footpath' -and -not $config.training_background_images) { '0' } elseif ($Phase -eq 'Footpath') { '0.8' } else { '0.4' }
            if ($PositiveFraction) { $fraction = $PositiveFraction.ToString([System.Globalization.CultureInfo]::InvariantCulture) }
            $options += @('positive_fraction',$fraction,'mosaic_prob',$mosaic,'degrees','3','translate','0.05','shear','0',
                'select_ap50','True','eval_interval',"$([math]::Min(2,$Epochs))")
            if ($Phase -eq 'Footpath' -and $fraction -ne '0') { $options += @('detail_fraction','0.18') }
        }
    }
    & $docker run @flags @trainMount $image python /opt/yolox/tools/train.py -f /workspace/ml/yolox_exp.py -expn $RunName -d 1 -b $BatchSize @precisionFlags -c $initialCheckpoint max_epoch $Epochs print_interval $printEvery width $width @options
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path (Join-Path $run 'last_epoch_ckpt.pth'))) {
        throw 'Training stopped before writing an evaluated checkpoint.'
    }
    $trainingReport = Get-Content -LiteralPath (Join-Path $run 'train_log.txt') -Raw
    if ($trainingReport -notmatch "epoch: $Epochs/$Epochs, iter:" -or $trainingReport -match '\|\s+ERROR\s+\|') {
        throw 'Training did not report successful progress through the requested epochs. Check train_log.txt.'
    }
    $checkpoint = if (Test-Path (Join-Path $run 'best_ckpt.pth')) { 'best_ckpt.pth' } else { 'last_epoch_ckpt.pth' }
    $valMount = @(New-DatasetMount $dataset @('val2017'))
    & $docker run @flags @valMount $image python /opt/yolox/tools/eval.py -f /workspace/ml/yolox_exp.py -expn $RunName -d 1 -b $BatchSize -c "data/ml/runs/$RunName/$checkpoint" eval_split val test_size $testSize width $width data_num_workers 2 report_errors True
    if ($LASTEXITCODE -ne 0) { throw 'Validation failed.' }
    $result = Read-Evaluation (Join-Path $run 'val_log.txt') $config.dataset_scope 'val' $config.split_countries.val
    @{
        checkpoint = $checkpoint
        test_size = $testSize
        variant = $Variant
        warm_start_run = $WarmStartRun
        base_learning_rate = $(if ($Phase -eq 'Fit') { 0.000125 * $BatchSize } else { $LearningRate })
        base_dataset_sha256 = $config.base_dataset_sha256
        checkpoint_sha256 = (Get-FileHash -LiteralPath (Join-Path $run $checkpoint) -Algorithm SHA256).Hash
        dataset_sha256 = (Get-FileHash -LiteralPath (Join-Path $dataset 'dataset.json') -Algorithm SHA256).Hash
        evaluation = $result
    } | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $summaryFile -Encoding UTF8
    Write-Output "$($config.split_countries.val) validation saved to $summaryFile"
} else {
    if (-not (Test-Path -LiteralPath $summaryFile -PathType Leaf)) {
        throw "Wait for the training runner to write $summaryName."
    }
    $summary = Get-Content -LiteralPath $summaryFile -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($summary.checkpoint -notin @('best_ckpt.pth','last_epoch_ckpt.pth') -or
        (Get-FileHash -LiteralPath (Join-Path $run $summary.checkpoint) -Algorithm SHA256).Hash -ne $summary.checkpoint_sha256 -or
        (Get-FileHash -LiteralPath (Join-Path $dataset 'dataset.json') -Algorithm SHA256).Hash -notin @($summary.dataset_sha256, $summary.base_dataset_sha256)) {
        throw 'The checkpoint or dataset differs from the saved development validation.'
    }
    $width = if ($summary.variant -eq 'Small') { '0.5' } else { '0.375' }
    $scope = $config.dataset_scope
    $evaluationDataset = $dataset
    $region = 'Czech'
    $testName = "$RunName-czech"
    if ($isLocalHoldout) {
        if ($summary.evaluation.dataset_scope -ne $config.dataset_scope -or $summary.evaluation.split -ne 'val' -or
            $summary.evaluation.region -ne $config.split_countries.val -or $summary.evaluation.classes.$requiredClass.true_positives -lt 1) {
            throw 'The saved validation report must show at least one true positive before using the Chandigarh holdout.'
        }
        $holdout = (Resolve-Path -LiteralPath (Join-Path $root $HoldoutDirectory)).Path
        $holdoutManifest = Join-Path $holdout 'dataset.json'
        $holdoutLabels = Join-Path $holdout 'annotations/instances_test2017.json'
        $holdoutConfig = Get-Content -LiteralPath $holdoutManifest -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($holdoutConfig.dataset_scope -ne 'chandigarh_holdout' -or ($holdoutConfig.classes -join ',') -ne $requiredClass -or
            ($holdoutConfig.splits.PSObject.Properties.Name -join ',') -ne 'test') {
            throw "Use a Chandigarh dataset for $requiredClass prepared with --holdout-only."
        }
        $evaluationDataset = $holdout
        $scope = $holdoutConfig.dataset_scope
        $region = 'Chandigarh'
        $testName = "$RunName-chandigarh"
        $holdoutHash = (Get-FileHash -LiteralPath $holdoutManifest -Algorithm SHA256).Hash
        $labelsHash = (Get-FileHash -LiteralPath $holdoutLabels -Algorithm SHA256).Hash
    }
    $split = 'test'
    if ($Phase -eq 'Diagnose') {
        $split = 'val'
        $region = $config.split_countries.val
        $testName = "$RunName-errors"
        if ($DiagnosticSize) { $testName += "-$DiagnosticSize" }
        if ($DiagnosticTiles) { $testName += '-tiles' }
    }
    $testRun = Join-Path $runs $testName
    $datasetMount = @(New-DatasetMount $evaluationDataset @("${split}2017"))
    if (Test-Path -LiteralPath $testRun) { throw "$region evaluation output already exists at $testRun." }
    $cutoff = ([double]$summary.evaluation.confidence).ToString([System.Globalization.CultureInfo]::InvariantCulture)
    $testSize = if ($summary.test_size) { $summary.test_size } else { '(416,416)' }
    if ($Phase -eq 'Diagnose' -and $DiagnosticSize) { $testSize = "($DiagnosticSize,$DiagnosticSize)" }
    $extraArgs = if ($Phase -eq 'Diagnose' -and $DiagnosticTiles) { @('tile_inference','True') } else { @() }
    & $docker run @flags @datasetMount $image python /opt/yolox/tools/eval.py -f /workspace/ml/yolox_exp.py -expn $testName -d 1 -b $BatchSize -c "data/ml/runs/$RunName/$($summary.checkpoint)" eval_split $split report_confidence $cutoff test_size $testSize width $width data_num_workers 2 report_errors True @extraArgs
    if ($LASTEXITCODE -ne 0) { throw "$region evaluation failed." }
    $result = Read-Evaluation (Join-Path $testRun 'val_log.txt') $scope $split $region
    if (-not ($Phase -eq 'Diagnose' -and ($DiagnosticSize -or $DiagnosticTiles)) -and [double]$result.confidence -ne [double]$summary.evaluation.confidence) {
        throw "Unexpected $region confidence cutoff."
    }
    if ($Phase -eq 'Diagnose') {
        $result | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $testRun 'validation-errors.json') -Encoding UTF8
    } elseif ($isLocalHoldout) {
        @{
            checkpoint = $summary.checkpoint
            checkpoint_sha256 = $summary.checkpoint_sha256
            validation_dataset_sha256 = $summary.dataset_sha256
            holdout_manifest_sha256 = $holdoutHash
            holdout_annotations_sha256 = $labelsHash
            evaluation = $result
        } | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $testRun 'chandigarh-test.json') -Encoding UTF8
    } else {
        $result | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $testRun 'czech-test.json') -Encoding UTF8
    }
    Write-Output "$region evaluation saved to $testRun"
}
