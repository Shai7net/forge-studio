<#
Forge Studio installer (Windows 10/11, NVIDIA GPU).

  install.bat                                   interactive
  install.bat -Yes -Models recommended          no questions (for scripts and AI agents)
  install.bat -Yes -Models all -HfToken hf_...  everything, FLUX 3 included (gated on Hugging Face)
  install.bat -ModelsOnly                       only the model menu (same as download-models.bat)
  install.bat -ChooseParts                      choose again which parts (tabs) are installed

Options:
  -Yes               accept every default, never ask
  -Models <x>        minimal | recommended | video | all | none | group,group,...  (see installer\models.json)
  -Parts <x>         default | all | core | part,part,...  which tabs are installed (see installer\parts.json);
                     the choice is kept in forge\webui\forge-studio-parts.json and used again by updates
  -ChooseParts       show the parts menu again (to add or switch off tabs later)
  -HfToken <t>       Hugging Face token for FLUX 3, the one gated model (or set HF_TOKEN). Without it the installer
                     opens the pages, checks the pasted token and saves it in _cache\hf	oken for later runs
  -NoShortcut        no desktop shortcut
  -NoDeforumationQT  skip DeforumationQT (Deforum's live control panel)
  -NoPromptWriter    skip llama.cpp (the prompt writer's engine)
  -ModelsOnly        skip everything but the model download
  -AllowNoGpu        go on without an NVIDIA card (for testing the setup itself; nothing will render)
Everything goes into this folder (Python, git, caches included); nothing is installed system-wide.
A log is written to installer\install.log.
#>
param(
    [switch]$Yes,
    [string]$Models = "",
    [string]$Parts = "",
    [switch]$ChooseParts,
    [string]$HfToken = $env:HF_TOKEN,
    [switch]$NoShortcut,
    [switch]$NoDeforumationQT,
    [switch]$NoPromptWriter,
    [switch]$ModelsOnly,
    [switch]$AllowNoGpu
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
# a repository that is gone must fail at once, not wait for a GitHub username nobody will type
$env:GIT_TERMINAL_PROMPT = "0"
$env:GCM_INTERACTIVE = "never"

$Root = Split-Path -Parent $PSScriptRoot
$Installer = $PSScriptRoot
$Webui = Join-Path $Root "forge\webui"
$System = Join-Path $Root "system"
$Venv = Join-Path $Webui "venv"
$VenvPy = Join-Path $Venv "Scripts\python.exe"
$PythonVersion = "3.10.11"
$LlamaRelease = "b9553"
# RTX 50 (Blackwell) cards: this PyTorch in place of the lock's 2.6.0+cu126, and no xformers (see "Checking this PC").
# No onnxruntime-gpu for Python 3.10 has kernels for these cards (checked up to 1.23.2, the last for 3.10; the first
# with sm_120 kernels are the CUDA 13 builds), so Forge's environment gets the CPU onnxruntime (face detection, pose,
# background cut run on the processor there) and FaceFusion its own Python 3.12 with a CUDA 13 onnxruntime.
$NewGpu = $false
$NewGpuTorch = @{ torch = "2.9.1"; pins = @("torch==2.9.1+cu128", "torchvision==0.24.1+cu128", "torchaudio==2.9.1+cu128"); index = "https://download.pytorch.org/whl/cu128" }
$NewGpuOnnx = "onnxruntime==1.22.0"
$NewGpuFaceFusion = @{ python = "3.12"; onnxruntime = "onnxruntime-gpu[cuda,cudnn]==1.32.0" }
$MinGitUrl = "https://github.com/git-for-windows/git/releases/download/v2.50.1.windows.1/MinGit-2.50.1-64-bit.zip"
$UvUrl = "https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip"
$DeforumationQT = @{ url = "https://github.com/Rakile/DeforumationQT.git"; commit = "ad69b619d2" }
# FaceFusion (optional part): the lips of the Dialogue tab, Video Studio's face swap, Simulation 360's talking faces
$FaceFusion = @{ url = "https://github.com/facefusion/facefusion.git"; tag = "3.3.2"; onnxruntime = "onnxruntime-gpu==1.22.0" }
# ffmpeg + ffprobe (gyan.dev essentials build, the one Forge Studio is made with); LivePortrait, Infinite Zoom and
# Forge Studio need ffprobe, which the ffmpeg bundled in the Python packages does not have
$FfmpegUrl = "https://github.com/GyanD/codexffmpeg/releases/download/7.1.1/ffmpeg-7.1.1-essentials_build.zip"
$FfmpegSha256 = "04861d3339c5ebe38b56c19a15cf2c0cc97f5de4fa8910e4d47e5e6404e4a2d4"
# aria2c: big model files come in 8 connections at once and resume where they stopped (a single long stream breaks
# on many home lines). The official release; the same file Chocolatey installs.
$Aria2Url = "https://github.com/aria2/aria2/releases/download/release-1.37.0/aria2-1.37.0-win-64bit-build1.zip"
$Aria2Sha256 = "67d015301eef0b612191212d564c5bb0a14b5b9c4796b76454276a4d28d9b288"

New-Item -ItemType Directory -Force -Path $System | Out-Null
try { Start-Transcript -Path (Join-Path $Installer "install.log") -Append | Out-Null } catch {}

# everything this installer runs finds our own tools first, and keeps its caches on this drive
$env:UV_CACHE_DIR = Join-Path $System "uv-cache"
$env:UV_PYTHON_INSTALL_DIR = Join-Path $System "python"
$env:UV_LINK_MODE = "hardlink"
# a slow or shaky line: wait up to 5 minutes for a download that stands still (uv gives up after 30 s), try more often,
# and fetch fewer files at once
if (-not $env:UV_HTTP_TIMEOUT) { $env:UV_HTTP_TIMEOUT = "300" }
if (-not $env:UV_HTTP_RETRIES) { $env:UV_HTTP_RETRIES = "5" }
if (-not $env:UV_CONCURRENT_DOWNLOADS) { $env:UV_CONCURRENT_DOWNLOADS = "8" }
$env:PIP_CACHE_DIR = Join-Path $System "pip-cache"
# Hugging Face's cache and the saved token stay in this folder too (as installer\env.bat sets it for Forge)
if (-not $env:HF_HOME) { $env:HF_HOME = Join-Path $Root "_cache\hf" }
$env:PATH = "$System\uv;$System\git\cmd;$System\llama.cpp;$System\ffmpeg;$System\aria2;$env:PATH"

function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Info($text) { Write-Host "   $text" }
function Warn($text) { Write-Host "   ! $text" -ForegroundColor Yellow }
function Fail($text) { Write-Host ""; Write-Host "ERROR: $text" -ForegroundColor Red; try { Stop-Transcript | Out-Null } catch {}; exit 1 }

function Ask($question, $default) {
    if ($Yes) { return $default }
    $hint = "y/N"; if ($default) { $hint = "Y/n" }
    $answer = Read-Host "   $question [$hint]"
    if ([string]::IsNullOrWhiteSpace($answer)) { return $default }
    return $answer.Trim().ToLower().StartsWith("y")
}

# Which parts (tabs) are installed: the core is always there; each part is chosen in a menu of checkboxes (the tabs
# Forge Studio is built around are checked by default). The choice is kept for updates. Own extensions of a part not
# chosen stay on disk switched off (config.json disabled_extensions); third-party ones are not fetched.
function Select-Parts {
    $catalog = Get-Content -Raw -Encoding UTF8 (Join-Path $Installer "parts.json") | ConvertFrom-Json
    $saved = Join-Path $Webui "forge-studio-parts.json"
    $on = @{}
    foreach ($p in $catalog.parts) { $on[$p.id] = [bool]$p.default }
    $known = $false
    if (Test-Path $saved) {
        try {
            $s = Get-Content -Raw -Encoding UTF8 $saved | ConvertFrom-Json
            foreach ($p in $catalog.parts) { $on[$p.id] = (@($s.chosen) -contains $p.id) }
            # a part added in a newer Forge Studio: its default, until it is chosen
            foreach ($p in $catalog.parts) { if (-not (@($s.offered) -contains $p.id)) { $on[$p.id] = [bool]$p.default } }
            $known = $true
        } catch { Warn "forge-studio-parts.json could not be read; showing the choice again" }
    }
    if ($Parts) {
        $w = $Parts.Trim().ToLower()
        if ($w -eq "all") { foreach ($p in $catalog.parts) { $on[$p.id] = $true } }
        elseif ($w -eq "default") { foreach ($p in $catalog.parts) { $on[$p.id] = [bool]$p.default } }
        elseif ($w -eq "core" -or $w -eq "none") { foreach ($p in $catalog.parts) { $on[$p.id] = $false } }
        else {
            foreach ($p in $catalog.parts) { $on[$p.id] = $false }
            foreach ($id in ($w -split "[,;\s]+")) {
                $id = $id.Trim()
                if ($on.ContainsKey($id)) { $on[$id] = $true } elseif ($id) { Warn "unknown part '$id' (see installer\parts.json)" }
            }
        }
    }
    elseif (-not $Yes -and ((-not $known) -or $ChooseParts)) {
        Step "What to install"
        Info "Always: $($catalog.always.title)"
        while ($true) {
            $i = 0
            Info "[x] = installed. The tabs Forge Studio is built around come checked; the others are optional:"
            foreach ($p in $catalog.parts) {
                $i++
                if ($i -gt 1 -and -not $p.default -and @($catalog.parts)[$i - 2].default) { Write-Host "   ---- optional ----" }
                $mark = " "; if ($on[$p.id]) { $mark = "x" }
                Write-Host ("   {0,2}) [{1}] {2}" -f $i, $mark, $p.title)
            }
            $answer = Read-Host "   Numbers to switch on or off (e.g. 11 14), A = all, Enter = go on"
            if ([string]::IsNullOrWhiteSpace($answer)) { break }
            if ($answer.Trim().ToLower() -eq "a") { foreach ($p in $catalog.parts) { $on[$p.id] = $true }; continue }
            foreach ($tok in ($answer -split "[\s,]+")) {
                $n = 0
                if ([int]::TryParse($tok, [ref]$n) -and $n -ge 1 -and $n -le @($catalog.parts).Count) {
                    $id = @($catalog.parts)[$n - 1].id; $on[$id] = -not $on[$id]
                }
            }
            Write-Host ""
        }
    }
    $chosen = @(); $offered = @(); $offNames = @(); $onNames = @() + $catalog.always.own + $catalog.always.third
    foreach ($p in $catalog.parts) {
        $offered += $p.id
        $names = @(); if ($p.own) { $names += $p.own }; if ($p.third) { $names += $p.third }
        if ($on[$p.id]) { $chosen += $p.id; $onNames += $names } else { $offNames += $names }
    }
    New-Item -ItemType Directory -Force -Path $Webui | Out-Null
    Set-Content -Encoding UTF8 -LiteralPath $saved -Value (@{ chosen = $chosen; offered = $offered } | ConvertTo-Json)
    $titles = @($catalog.parts | Where-Object { $on[$_.id] } | ForEach-Object { ($_.title -split " \(")[0] })
    Info ("Installing: " + ($titles -join ", "))
    return @{ chosen = $chosen; off = $offNames; on = $onNames; deforum = [bool]$on["deforum"]; facefusion = [bool]$on["facefusion"] }
}

# ---- the Hugging Face token (only FLUX 3 is gated): asked once, checked at once, saved for later downloads ----
function Read-Secret($prompt) {
    $sec = Read-Host $prompt -AsSecureString
    $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try { return ([Runtime.InteropServices.Marshal]::PtrToStringAuto($b)).Trim() } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b) }
}

# 0 the token may fetch FLUX 3, 2 Hugging Face refuses it, 3 good but the license is not accepted, 4 not reachable.
# The token goes to the check through the environment, not the command line (where other programs could read it).
function Test-HfToken($token) {
    $py = $VenvPy; if (-not (Test-Path $py)) { $py = "python" }
    $prev = $env:HF_TOKEN; $env:HF_TOKEN = $token
    $out = & $py (Join-Path $Installer "download_models.py") --check-token 2>$null
    $code = $LASTEXITCODE
    $env:HF_TOKEN = $prev
    $script:HfUser = (@($out) | Select-Object -Last 1)
    return $code
}

function Save-HfToken($token) {
    New-Item -ItemType Directory -Force -Path $env:HF_HOME | Out-Null
    Set-Content -Encoding ASCII -NoNewline -LiteralPath (Join-Path $env:HF_HOME "token") -Value $token
}

function Get-HfToken($gatedRepo) {
    $license = "https://huggingface.co/$gatedRepo"
    $newToken = "https://huggingface.co/settings/tokens/new?tokenType=read"
    # a token given on the command line, the one saved last time, or the user's own Hugging Face login
    $candidates = @()
    if ($HfToken) { $candidates += $HfToken }
    foreach ($f in @((Join-Path $env:HF_HOME "token"), (Join-Path $env:USERPROFILE ".cache\huggingface\token"))) {
        if (Test-Path -LiteralPath $f) { $t = (Get-Content -Raw -LiteralPath $f).Trim(); if ($t) { $candidates += $t } }
    }
    $noLicense = $null
    foreach ($t in ($candidates | Select-Object -Unique)) {
        $code = Test-HfToken $t
        if ($code -eq 0) {
            if ($t -eq $HfToken) { Save-HfToken $t }
            Info "Hugging Face: $script:HfUser, FLUX 3 allowed"
            return $t
        }
        if ($code -eq 3 -and -not $noLicense) { $noLicense = $t }
        if ($code -eq 4) { Warn "Hugging Face could not be reached; FLUX 3 is tried with the saved token"; return $t }
    }
    if ($Yes) {
        if ($noLicense) { Warn "FLUX 3's license is not accepted yet: $license" }
        Warn "No Hugging Face token that may fetch FLUX 3: it is skipped (download-models.bat -Models flux3 brings it later)"
        return ""
    }
    Write-Host ""
    Write-Host "   FLUX 3 Klein (it draws the characters and their sheets) is free, but its maker asks every user to accept"
    Write-Host "   its license once on Hugging Face. About a minute, and only this time:"
    Write-Host "     1. In the page that opens: sign in (or make a free account) and press 'Agree and access repository'."
    Write-Host "     2. In the second page: name the token anything, press 'Create token', then 'Copy'."
    Write-Host "     3. Paste it here (it is not shown). It is kept in this folder, _cache\hf\token, for later downloads."
    $token = $noLicense
    if ($noLicense) { Info "Your Hugging Face login ($script:HfUser) works; only the license is missing."; Start-Process $license }
    else { Start-Process $license; Start-Sleep -Seconds 1; Start-Process $newToken }
    for ($try = 1; $try -le 5; $try++) {
        if (-not $token) {
            $token = Read-Secret "   Paste the token (Enter = skip FLUX 3)"
            if (-not $token) { Info "FLUX 3 skipped (download-models.bat -Models flux3 brings it later)"; return "" }
        }
        $code = Test-HfToken $token
        if ($code -eq 0) {
            if ($token -ne $noLicense) { Save-HfToken $token }
            Info "Hugging Face: $script:HfUser, FLUX 3 allowed. Saved: it will not be asked again."
            return $token
        }
        elseif ($code -eq 2) { Warn "Hugging Face did not accept this token. Copy it again (it starts with hf_)."; $token = $null }
        elseif ($code -eq 3) {
            Warn "The token works ($script:HfUser), but the license is not accepted yet. In the page that opens, press 'Agree and access repository'."
            Start-Process $license
            [void](Read-Host "   Press Enter when it is accepted")
        }
        else { Warn "Hugging Face could not be reached; the download is tried with this token."; Save-HfToken $token; return $token }
    }
    Warn "FLUX 3 skipped for now: download-models.bat -Models flux3 tries again."
    return ""
}

function Get-File($url, $out) {
    for ($i = 1; $i -le 4; $i++) {
        try { Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $out -Headers @{ "User-Agent" = "ForgeStudio-installer" }; return }
        catch { Warn "download failed ($($_.Exception.Message)), try $i of 4"; Start-Sleep -Seconds (3 * $i) }
    }
    Fail "could not download $url"
}

function Expand-Into($zip, $dest) {
    if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
    Expand-Archive -Path $zip -DestinationPath $dest -Force
    Remove-Item -Force $zip
}

function Run($exe, [string[]]$arguments, $what) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { Fail "$what failed (exit code $LASTEXITCODE). See installer\install.log" }
}

Write-Host ""
Write-Host "  Forge Studio - setup" -ForegroundColor Green
Write-Host "  folder: $Root"
Write-Host "  (first version: works, still experimental)"

# ------------------------------------------------------------------------------------------------ checks
if (-not $ModelsOnly) {
    Step "Checking this PC"
    if (-not [Environment]::Is64BitOperatingSystem) { Fail "Forge Studio needs 64-bit Windows 10 or 11." }
    $os = [Environment]::OSVersion.Version
    Info "Windows $($os.Major).$($os.Minor) build $($os.Build)"
    if ($os.Major -lt 10) { Fail "Forge Studio needs Windows 10 or 11." }

    $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if (-not $smi) {
        Warn "No NVIDIA GPU / driver found (nvidia-smi). Forge Studio needs an NVIDIA card with 8 GB or more and a recent driver."
        if (-not $AllowNoGpu -and -not (Ask "Continue anyway?" $false)) { exit 1 }
    } else {
        $gpu = (& nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits | Select-Object -First 1).Split(",")
        $name = $gpu[0].Trim(); $vram = [int]$gpu[1].Trim(); $driver = $gpu[2].Trim()
        Info "GPU: $name, $([math]::Round($vram / 1024, 1)) GB, driver $driver"
        # RTX 50 (Blackwell, compute capability 10+/12.0): the locked PyTorch 2.6 + CUDA 12.6 has no kernels for it
        # ("no kernel image is available for execution on the device"), nor do the xformers wheels. Such cards get
        # PyTorch 2.9.1 + CUDA 12.8 and PyTorch's own attention (Forge picks it when xformers is absent).
        $cap = 0
        try { $c = (& nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>$null | Select-Object -First 1); $cap = [double]::Parse($c.Trim(), [Globalization.CultureInfo]::InvariantCulture) } catch {}
        if ($cap -ge 10 -or $name -match "RTX\s*50\d\d|RTX PRO \d+ Blackwell") {
            $script:NewGpu = $true
            Info "This card needs a newer PyTorch: PyTorch $($NewGpuTorch.torch) + CUDA 12.8 will be installed (PyTorch attention instead of xformers)"
            Info "ONNX helpers in Forge (face detection, pose, background cut) run on the processor on this card; FaceFusion gets its own CUDA 13 build"
            if ([double]($driver.Split(".")[0]) -lt 580) { Warn "RTX 50 cards need driver 580 or newer (570 for Forge itself, 580 for FaceFusion's CUDA 13). Update it from nvidia.com (Game Ready or Studio)." }
        }
        if ($vram -lt 7500) { Warn "Less than 8 GB of video memory: SD 1.5 works; video, FLUX 3 and FIBO may not." }
        if ([double]($driver.Split(".")[0]) -lt 560) {
            Warn "The driver is older than 560: PyTorch with CUDA 12.6 needs 560 or newer. Update it from nvidia.com (Game Ready or Studio)."
            if (-not (Ask "Continue anyway?" $false)) { exit 1 }
        }
    }
    # an RTX 50 card the check above did not recognise (or a test of this path): FORGE_STUDIO_RTX50=1
    if ($env:FORGE_STUDIO_RTX50 -eq "1" -and -not $NewGpu) {
        $script:NewGpu = $true
        Info "FORGE_STUDIO_RTX50=1: setting up for an RTX 50 card (PyTorch $($NewGpuTorch.torch) + CUDA 12.8)"
    }

    $drive = (Get-Item $Root).PSDrive
    $freeGb = [math]::Round((Get-PSDrive $drive.Name).Free / 1GB, 1)
    Info "Free on drive $($drive.Name): $freeGb GB (Forge Studio itself takes ~15 GB; models come on top)"
    # an update (the environment is already there) adds little: a few GB is enough
    $needGb = 20; if (Test-Path $VenvPy) { $needGb = 3 }
    if ($freeGb -lt $needGb) {
        Warn "Less than $needGb GB free on this drive."
        if (-not (Ask "Continue anyway?" $false)) { exit 1 }
    }
    if ($Root -match "[^\x00-\x7F]") { Warn "The folder path has non-English letters; some tools break on such paths. A path like C:\AI\ForgeStudio is safest." }
    try {
        $long = (Get-ItemProperty "HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem" -Name LongPathsEnabled -ErrorAction Stop).LongPathsEnabled
        if ($long -ne 1 -and $Root.Length -gt 40) { Warn "Windows long paths are off and this folder path is long; if a step fails with 'path too long', move the folder closer to the drive root (e.g. C:\AI\ForgeStudio)." }
    } catch {}

    # -------------------------------------------------------------------------------------------- tools
    Step "Tools (kept inside this folder)"
    if (-not (Test-Path "$System\uv\uv.exe")) {
        Info "uv (Python and package manager)"
        $zip = Join-Path $System "uv.zip"; Get-File $UvUrl $zip; Expand-Into $zip "$System\uv"
    }
    Info ("uv " + (& "$System\uv\uv.exe" --version))

    $git = Get-Command git -ErrorAction SilentlyContinue
    if (-not $git) {
        Info "git (MinGit)"
        $zip = Join-Path $System "git.zip"; Get-File $MinGitUrl $zip; Expand-Into $zip "$System\git"
    }
    Info ("git " + ((& git --version) -replace "git version ", ""))

    Step "Python $PythonVersion"
    # --no-bin / --no-registry: no python.exe in the user's PATH folder and no registry entry; it stays in system\python
    Run "$System\uv\uv.exe" @("python", "install", $PythonVersion, "--no-bin", "--no-registry") "Installing Python"

    # -------------------------------------------------------------------------------------- environment
    if ($NewGpu) { Step "Forge's Python environment (PyTorch $($NewGpuTorch.torch) + CUDA 12.8 for this RTX 50 card, and ~240 packages at the exact versions Forge Studio was built with)" }
    else { Step "Forge's Python environment (PyTorch 2.6 + CUDA 12.6 and ~240 packages, the exact versions Forge Studio was built with)" }
    if (-not (Test-Path $VenvPy)) {
        Run "$System\uv\uv.exe" @("venv", $Venv, "--python", $PythonVersion, "--seed") "Creating the environment"
    }
    $lock = Join-Path $Installer "requirements-lock.txt"
    $buildPins = Join-Path $Installer "build-constraints.txt"
    $torchLine = "^(torch|torchvision|torchaudio|xformers|sympy)=="
    if ($NewGpu) {
        # the lock without its PyTorch, xformers and sympy (PyTorch 2.9 needs a newer sympy), so an update does not
        # put PyTorch 2.6 back; the rest of the lock pins everything PyTorch 2.9 pulls in, so nothing else moves.
        # onnxruntime-gpu becomes the CPU onnxruntime of the same version (see $NewGpuOnnx)
        $newLock = Join-Path $System "requirements-lock-rtx50.txt"
        $pins = Join-Path $System "constraints-rtx50.txt"
        $all = Get-Content -LiteralPath $lock | ForEach-Object { if ($_ -match "^onnxruntime-gpu==") { $NewGpuOnnx } else { $_ } }
        Set-Content -Encoding ASCII -LiteralPath $newLock -Value ($all | Where-Object { $_ -notmatch $torchLine })
        Set-Content -Encoding ASCII -LiteralPath $pins -Value ($all | Where-Object { $_ -match "^[A-Za-z0-9_.\-]+==" -and $_ -notmatch $torchLine })
        $lock = $newLock
        # both packages are the same 'onnxruntime' folder: the GPU one goes first, or removing it later would take
        # the CPU one's files with it
        # (a check that prints nothing: Windows PowerShell stops on a program's error output)
        $has = "import importlib.metadata as m, sys; sys.exit(0 if any((d.metadata['Name'] or '').lower() == sys.argv[1] for d in m.distributions()) else 1)"
        & $VenvPy -c $has "onnxruntime-gpu"
        if ($LASTEXITCODE -eq 0) {
            Run "$System\uv\uv.exe" @("pip", "uninstall", "--python", $VenvPy, "onnxruntime-gpu") "Removing onnxruntime-gpu (no kernels for RTX 50 in Python 3.10)"
            & $VenvPy -c $has "onnxruntime"
            if ($LASTEXITCODE -eq 0) { Run "$System\uv\uv.exe" @("pip", "install", "--python", $VenvPy, "--reinstall", "--no-deps", $NewGpuOnnx) "Restoring onnxruntime" }
        }
    }
    # --no-deps: the lock is the complete, working environment, installed exactly as it is. Re-resolving refuses it:
    # A1111/Forge pin protobuf 3.20.3, pillow 9.5 and opencv 4.8, which some packages declare too old although they
    # run with them (pip check lists 7 such declarations).
    # nvidia-vfx (RTX Video Super Resolution, 435 MB) comes alone from NVIDIA's own server: when pypi.nvidia.com cannot
    # be reached from a PC everything else still installs, and the next update.bat tries it again. Forge Studio works
    # without it (the RTX upscaler is not offered then).
    $vfx = @(Get-Content -LiteralPath $lock | Where-Object { $_ -match "^nvidia-vfx==" })
    $mainLock = Join-Path $System "requirements-lock-main.txt"
    Set-Content -Encoding ASCII -LiteralPath $mainLock -Value (Get-Content -LiteralPath $lock | Where-Object { $_ -notmatch "^nvidia-vfx==" })
    Run "$System\uv\uv.exe" @("pip", "install", "--python", $VenvPy, "-r", $mainLock, "--no-deps", "--index-strategy", "unsafe-best-match", "--build-constraints", $buildPins) "Installing packages"
    if ($vfx.Count -gt 0) {
        & "$System\uv\uv.exe" pip install --python $VenvPy --no-deps --extra-index-url https://pypi.nvidia.com --index-strategy unsafe-best-match $vfx[0]
        if ($LASTEXITCODE -ne 0) { Warn "NVIDIA's RTX video upscaler (nvidia-vfx, from pypi.nvidia.com) did not download. Everything else is installed; run update.bat later to add it." }
    }
    if ($NewGpu) {
        Run "$System\uv\uv.exe" (@("pip", "install", "--python", $VenvPy) + $NewGpuTorch.pins + @("-c", $pins, "--index-url", $NewGpuTorch.index, "--extra-index-url", "https://pypi.org/simple", "--index-strategy", "unsafe-best-match")) "Installing PyTorch $($NewGpuTorch.torch) + CUDA 12.8"
        # xformers has no kernels for these cards; Forge uses PyTorch's attention when it is not there
        & $VenvPy -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('xformers') else 1)"
        if ($LASTEXITCODE -eq 0) { Run "$System\uv\uv.exe" @("pip", "uninstall", "--python", $VenvPy, "xformers") "Removing xformers (no kernels for RTX 50)" }
    }
    if (-not ((Test-Path "$System\ffmpeg\ffmpeg.exe") -and (Test-Path "$System\ffmpeg\ffprobe.exe"))) {
        $zip = Join-Path $System "ffmpeg.zip"
        Get-File $FfmpegUrl $zip
        if ((Get-FileHash -Algorithm SHA256 $zip).Hash.ToLower() -ne $FfmpegSha256) { Remove-Item -Force $zip; Fail "the ffmpeg download is damaged (sha256 differs); run install.bat again" }
        $tmp = Join-Path $System "ffmpeg.tmp"
        Expand-Into $zip $tmp
        New-Item -ItemType Directory -Force -Path "$System\ffmpeg" | Out-Null
        $bin = Get-ChildItem -Path $tmp -Recurse -Directory -Filter bin | Select-Object -First 1
        foreach ($f in @("ffmpeg.exe", "ffprobe.exe")) { Copy-Item -Force (Join-Path $bin.FullName $f) "$System\ffmpeg\$f" }
        $lic = Get-ChildItem -Path $tmp -Recurse -File -Filter LICENSE | Select-Object -First 1
        if ($lic) { Copy-Item -Force $lic.FullName "$System\ffmpeg\LICENSE.txt" }
        Remove-Item -Recurse -Force $tmp
    }
    Info "ffmpeg + ffprobe: $System\ffmpeg"
    if (-not (Test-Path "$System\aria2\aria2c.exe")) {
        $zip = Join-Path $System "aria2.zip"
        Get-File $Aria2Url $zip
        if ((Get-FileHash -Algorithm SHA256 $zip).Hash.ToLower() -ne $Aria2Sha256) { Remove-Item -Force $zip; Fail "the aria2 download is damaged (sha256 differs); run install.bat again" }
        $tmp = Join-Path $System "aria2.tmp"
        Expand-Into $zip $tmp
        New-Item -ItemType Directory -Force -Path "$System\aria2" | Out-Null
        $exe = Get-ChildItem -Path $tmp -Recurse -File -Filter aria2c.exe | Select-Object -First 1
        Copy-Item -Force $exe.FullName "$System\aria2\aria2c.exe"
        $lic = Get-ChildItem -Path $tmp -Recurse -File -Filter COPYING | Select-Object -First 1
        if ($lic) { Copy-Item -Force $lic.FullName "$System\aria2\COPYING.txt" }
        Remove-Item -Recurse -Force $tmp
    }
    Info "aria2c (fast model downloads): $System\aria2"

    $Chosen = Select-Parts

    # --------------------------------------------------------------------------------------- extensions
    Step "Extensions by other authors (fetched at the exact versions Forge Studio uses)"
    $manifest = Get-Content -Raw -Encoding UTF8 (Join-Path $Installer "extensions.json") | ConvertFrom-Json
    # Each extension Forge Studio put in place carries two files of ours: .forge-studio (the version it is at) and
    # .forge-studio.patch (our changes, kept so an update can take them out again before moving to a new version).
    # A fetch is made in "<name>.part" and renamed only when complete, so a half-done fetch never looks finished.
    foreach ($ext in $manifest.extensions) {
        $dir = Join-Path $Webui ("extensions\" + $ext.name)
        if ($Chosen.off -contains $ext.name) {
            if (Test-Path $dir) { Info "off  $($ext.name) (not chosen: switched off, left on disk)" } else { Info "skip $($ext.name) (not chosen)" }
            continue
        }
        $part = "$dir.part"
        $marker = Join-Path $dir ".forge-studio"
        $applied = Join-Path $dir ".forge-studio.patch"
        $patch = $null; $want = $ext.commit
        if ($ext.patch) { $patch = Join-Path $Installer $ext.patch; $want += " " + (Get-FileHash -Algorithm SHA256 $patch).Hash.ToLower() }
        if (Test-Path $part) { Remove-Item -Recurse -Force $part }

        if (Test-Path $marker) {
            if ((Get-Content -Raw -LiteralPath $marker).Trim() -eq $want) { Info "ok   $($ext.name)"; continue }
            # put in place by an older Forge Studio: take our old changes out, then move to the new version
            if (Test-Path $applied) {
                $clean = $true
                try { $null = & git -C $dir apply -R --check $applied 2>&1; $clean = ($LASTEXITCODE -eq 0) } catch { $clean = $false }
                if (-not $clean) { Warn "$($ext.name) was changed by hand; left as it is"; continue }
                Run "git" @("-C", $dir, "apply", "-R", $applied) "Taking the old changes out of $($ext.name)"
                Remove-Item -Force $applied
            }
            Info "new  $($ext.name)"
            Run "git" @("-C", $dir, "fetch", "--quiet", "origin") "Fetching $($ext.name)"
            Run "git" @("-C", $dir, "checkout", "--quiet", "-B", "forge-studio", $ext.commit) "Checking out $($ext.name)"
        }
        elseif (Test-Path $dir) {
            Warn "$($ext.name) is already there (not put there by this installer); left as it is"
            continue
        }
        else {
            Info "get  $($ext.name)"
            # files exactly as the author stored them (no line-ending conversion), so Forge Studio's patch fits
            Run "git" @("-c", "core.autocrlf=false", "clone", "--quiet", $ext.url, $part) "Fetching $($ext.name)"
            Run "git" @("-C", $part, "config", "core.autocrlf", "false") "Configuring $($ext.name)"
            Run "git" @("-C", $part, "checkout", "--quiet", "-B", "forge-studio", $ext.commit) "Checking out $($ext.name)"
            Add-Content -Encoding ASCII -LiteralPath (Join-Path $part ".git\info\exclude") -Value "/.forge-studio`n/.forge-studio.patch"
            $dir = $part
        }
        if ($patch) {
            Run "git" @("-C", $dir, "apply", "--whitespace=nowarn", $patch) "Applying Forge Studio's changes to $($ext.name)"
            Copy-Item -Force -LiteralPath $patch -Destination (Join-Path $dir ".forge-studio.patch")
        }
        # -LiteralPath/-Value spelled out: Windows PowerShell 5.1 silently writes nothing for a positional path whose
        # name starts with a dot
        Set-Content -Encoding ASCII -NoNewline -LiteralPath (Join-Path $dir ".forge-studio") -Value $want
        if ($dir -eq $part) { Rename-Item $part $ext.name }
    }

    # ----------------------------------------------------------------------------------- first settings
    Step "Settings"
    foreach ($f in @("config.json", "styles.csv", "forge-navigation-bookmarks.json")) {
        $dest = Join-Path $Webui $f
        if (-not (Test-Path $dest)) { Copy-Item (Join-Path $Installer "defaults\$f") $dest; Info "default $f" }
        else { Info "kept your $f" }
    }
    & $VenvPy -c "import json,sys; p=sys.argv[1]; d=json.load(open(p,encoding='utf-8-sig')); d['deforum_ffmpeg_location']=sys.argv[2]; json.dump(d,open(p,'w',encoding='utf8'),ensure_ascii=False,indent=4)" (Join-Path $Webui "config.json") "$System\ffmpeg\ffmpeg.exe"
    # the parts not chosen are switched off in Forge (Extensions tab); the chosen ones on. "|" keeps an empty list an
    # argument (Windows PowerShell drops empty arguments to programs)
    & $VenvPy -c "import json,sys; p=sys.argv[1]; off=[x for x in sys.argv[2].split('|') if x]; on=set(x for x in sys.argv[3].split('|') if x); d=json.load(open(p,encoding='utf-8-sig')); cur=[x for x in d.get('disabled_extensions',[]) if x not in on]; d['disabled_extensions']=cur+[x for x in off if x not in cur]; json.dump(d,open(p,'w',encoding='utf8'),ensure_ascii=False,indent=4)" (Join-Path $Webui "config.json") ("|" + ($Chosen.off -join "|")) ("|" + ($Chosen.on -join "|"))
    if ($Chosen.off.Count) { Info ("switched off in Forge: " + ($Chosen.off -join ", ")) }

    # ------------------------------------------------------------------------------------- DeforumationQT
    if (-not $NoDeforumationQT -and $Chosen.deforum) {
        Step "DeforumationQT (live control panel for Deforum: camera, prompts, audio, joystick)"
        $dqt = Join-Path $Root "DeforumationQT"
        if (-not (Test-Path (Join-Path $dqt "mediator.py"))) {
            Run "git" @("clone", "--quiet", $DeforumationQT.url, $dqt) "Fetching DeforumationQT"
            Run "git" @("-C", $dqt, "-c", "advice.detachedHead=false", "checkout", "--quiet", $DeforumationQT.commit) "Checking out DeforumationQT"
        }
        if (-not (Test-Path (Join-Path $dqt "venv\Scripts\python.exe"))) {
            Run "$System\uv\uv.exe" @("venv", (Join-Path $dqt "venv"), "--python", $PythonVersion, "--seed") "DeforumationQT environment"
        }
        Run "$System\uv\uv.exe" @("pip", "install", "--python", (Join-Path $dqt "venv\Scripts\python.exe"), "-r", (Join-Path $dqt "requirements_win.txt")) "DeforumationQT packages"
        Info "ready: Deforum tab > 'Open DeforumationQT'"
    }

    # ------------------------------------------------------------------------------------------ FaceFusion
    if ($Chosen.facefusion) {
        Step "FaceFusion $($FaceFusion.tag) (sharp lips in Dialogue, face swap in Video Studio; its own Python environment)"
        $ffHome = Join-Path $Root "facefusion"
        $ff = Join-Path $ffHome "facefusion"
        $ffMarker = Join-Path $ff ".forge-studio"
        if ((Test-Path (Join-Path $ff "facefusion.py")) -and -not (Test-Path $ffMarker)) {
            Info "a FaceFusion of your own is already there; left as it is"
        } else {
            if (-not (Test-Path (Join-Path $ff "facefusion.py"))) {
                $part = "$ff.part"
                if (Test-Path $part) { Remove-Item -Recurse -Force $part }
                New-Item -ItemType Directory -Force -Path $ffHome | Out-Null
                Run "git" @("clone", "--quiet", $FaceFusion.url, $part) "Fetching FaceFusion"
                Run "git" @("-C", $part, "-c", "advice.detachedHead=false", "checkout", "--quiet", "-B", "forge-studio", $FaceFusion.tag) "Checking out FaceFusion"
                Add-Content -Encoding ASCII -LiteralPath (Join-Path $part ".git\info\exclude") -Value "/.forge-studio`n/venv/"
                Rename-Item $part "facefusion"
            }
            $ffPy = Join-Path $ff "venv\Scripts\python.exe"
            $ffPython = $PythonVersion; $ffOnnx = $FaceFusion.onnxruntime
            if ($NewGpu) {
                # RTX 50: onnxruntime with kernels for these cards needs Python 3.11+; an environment made for an
                # older card (3.10) is made again
                $ffPython = $NewGpuFaceFusion.python; $ffOnnx = $NewGpuFaceFusion.onnxruntime
                $cfg = Join-Path $ff "venv\pyvenv.cfg"
                if ((Test-Path $cfg) -and -not (Select-String -LiteralPath $cfg -Pattern "^version(_info)?\s*=\s*$([regex]::Escape($ffPython))\." -Quiet)) {
                    Info "FaceFusion's environment is made again with Python $ffPython (for this RTX 50 card)"
                    Remove-Item -Recurse -Force (Join-Path $ff "venv")
                }
                Run "$System\uv\uv.exe" @("python", "install", $ffPython, "--no-bin", "--no-registry") "Installing Python $ffPython"
            }
            if (-not (Test-Path $ffPy)) {
                Run "$System\uv\uv.exe" @("venv", (Join-Path $ff "venv"), "--python", $ffPython, "--seed") "FaceFusion environment"
            }
            # its requirements, with onnxruntime for NVIDIA cards in place of the CPU one (as FaceFusion's own
            # installer does for "cuda")
            $req = Join-Path $System "facefusion-requirements.txt"
            $lines = @(Get-Content -LiteralPath (Join-Path $ff "requirements.txt") | Where-Object { $_ -notmatch "^onnxruntime" }) + $ffOnnx
            Set-Content -Encoding ASCII -LiteralPath $req -Value $lines
            Run "$System\uv\uv.exe" @("pip", "install", "--python", $ffPy, "-r", $req) "FaceFusion packages"
            # CUDA and cuDNN come from Forge's PyTorch (the same CUDA 12 / cuDNN 9 that onnxruntime-gpu 1.22 needs):
            # without them onnxruntime quietly runs on the CPU. FaceFusion also needs ffmpeg. A .pth line puts
            # PyTorch's folder and systemfmpeg first in PATH whenever this Python starts (once each); both are
            # found from FaceFusion's own place, so the Forge Studio folder can be moved.
            $site = Join-Path $ff "venv\Lib\site-packages"
            if ($NewGpu) {
                # RTX 50: its CUDA 13 + cuDNN come as packages of its own ([cuda,cudnn]); onnxruntime loads them
                # first thing (preload_dlls), before anything on PATH, and Forge's CUDA 12 stays out of PATH
                Set-Content -Encoding ASCII -LiteralPath (Join-Path $site "forge-studio-cuda.pth") -Value "import os; r = os.path.normpath(os.path.join(sitedir, '..', '..', '..', '..', '..')); p = os.path.join(r, 'system', 'ffmpeg'); os.path.isdir(p) and p.lower() not in os.environ.get('PATH', '').lower().split(os.pathsep) and os.environ.__setitem__('PATH', p + os.pathsep + os.environ.get('PATH', '')); exec(`"try:\n import onnxruntime\n onnxruntime.preload_dlls()\nexcept Exception:\n pass`") if os.environ.get('FORGE_STUDIO_NO_PRELOAD') is None else None"
            } else {
                Set-Content -Encoding ASCII -LiteralPath (Join-Path $site "forge-studio-cuda.pth") -Value "import os; r = os.path.normpath(os.path.join(sitedir, '..', '..', '..', '..', '..')); [os.environ.__setitem__('PATH', p + os.pathsep + os.environ.get('PATH', '')) for p in (os.path.join(r, 'system', 'ffmpeg'), os.path.join(r, 'forge', 'webui', 'venv', 'Lib', 'site-packages', 'torch', 'lib')) if os.path.isdir(p) and p.lower() not in os.environ.get('PATH', '').lower().split(os.pathsep)]"
            }
            Set-Content -Encoding ASCII -NoNewline -LiteralPath $ffMarker -Value $FaceFusion.tag
            Info "ready: $ff (its models come the first time they are used)"
        }
    }

    # --------------------------------------------------------------------------------- prompt writer engine
    if (-not $NoPromptWriter -and -not (Test-Path "$System\llama.cpp\llama-server.exe")) {
        Step "llama.cpp $LlamaRelease (runs the prompt writer's language model on the GPU through Vulkan)"
        $zip = Join-Path $System "llama.zip"
        Get-File "https://github.com/ggml-org/llama.cpp/releases/download/$LlamaRelease/llama-$LlamaRelease-bin-win-vulkan-x64.zip" $zip
        Expand-Into $zip "$System\llama.cpp"
    }

    # ------------------------------------------------------------------------- first start of Forge (offline part)
    Step "Preparing Forge (its own repositories and the extensions' first-run setup)"
    Push-Location $Webui
    $env:SD_WEBUI_RESTARTING = "1"
    & $VenvPy launch.py --exit --skip-torch-cuda-test
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) { Fail "Forge's first-run preparation failed (exit code $code)." }
}

# ------------------------------------------------------------------------------------------------- models
$catalog = Get-Content -Raw -Encoding UTF8 (Join-Path $Installer "models.json") | ConvertFrom-Json
$groupMb = @{}
foreach ($f in $catalog.files) { $groupMb[$f.group] = [double]$groupMb[$f.group] + [double]$f.mb }
function PresetGb($name) { $sum = 0; foreach ($g in $catalog.presets.$name) { $sum += $groupMb[$g] }; return [math]::Round($sum / 1024, 1) }

if (-not $Models) {
    if ($Yes) { $Models = "recommended" }
    else {
        Step "Models"
        Write-Host "   Which models should be downloaded now? (download-models.bat brings more later)"
        Write-Host "     1) Minimal      ~$(PresetGb 'minimal') GB   only the LCM + panorama LoRAs (bring your own checkpoints)"
        Write-Host "     2) Recommended  ~$(PresetGb 'recommended') GB   SD 1.5 + AnimateDiff + ControlNet + upscalers + prompt writer"
        Write-Host "     3) Video        ~$(PresetGb 'video') GB   Recommended + Wan 2.2 video + character replacement"
        Write-Host "     4) Everything   ~$(PresetGb 'all') GB  + SDXL + FIBO 2.0 + FLUX 3 (FLUX 3 needs a Hugging Face token)"
        Write-Host "     5) Choose group by group"
        Write-Host "     0) None now"
        $choice = Read-Host "   Your choice [2]"
        switch ($choice.Trim()) {
            "1" { $Models = "minimal" } "3" { $Models = "video" } "4" { $Models = "all" } "0" { $Models = "none" }
            "5" {
                $picked = @()
                foreach ($g in $catalog.groups) {
                    if ($g.always) { continue }
                    $gb = [math]::Round($groupMb[$g.id] / 1024, 1)
                    if (Ask "$($g.title) (~$gb GB)?" $false) { $picked += $g.id }
                }
                $Models = ($picked -join ",")
                if (-not $Models) { $Models = "minimal" }
            }
            default { $Models = "recommended" }
        }
    }
}

if ($Models -ne "none") {
    $wantFlux = ($Models -eq "all") -or ($Models -match "flux3")
    if ($wantFlux) {
        Step "Hugging Face (FLUX 3's license)"
        $gated = @($catalog.files | Where-Object { $_.gated })[0]
        $HfToken = Get-HfToken ((($gated.url -split "/")[0..1]) -join "/")
    }
    Step "Downloading models ($Models)"
    $dlArgs = @((Join-Path $Installer "download_models.py"))
    if ($catalog.presets.PSObject.Properties.Name -contains $Models) { $dlArgs += @("--preset", $Models) } else { $dlArgs += @("--groups", $Models) }
    if ($HfToken) { $env:HF_TOKEN = $HfToken }
    $py = $VenvPy; if (-not (Test-Path $py)) { $py = "python" }
    & $py @dlArgs
    if ($LASTEXITCODE -ne 0) { Warn "Some models did not finish. Run download-models.bat to resume them." }

    $wantFibo = ($Models -eq "all") -or ($Models -match "fibo")
    if ($wantFibo -and -not $ModelsOnly) {
        Step "FIBO 2.0 runtime (its own ComfyUI-based environment, Python 3.11 + PyTorch 2.9; ~4 GB)"
        Run "$System\uv\uv.exe" @("python", "install", "3.11", "--no-bin", "--no-registry") "Installing Python 3.11"
        $py311 = (& "$System\uv\uv.exe" python find 3.11).Trim()
        & $py311 (Join-Path $Webui "extensions\sd-forge-fibo2\fibo2\setup_runtime.py") install
        if ($LASTEXITCODE -ne 0) { Warn "The FIBO runtime did not install; the FIBO panel's 'Install/verify' button retries it." }
    }
}

# ---------------------------------------------------------------------------------------------- the checkpoint
$cfgPath = Join-Path $Webui "config.json"
if ((Test-Path $cfgPath) -and (Test-Path $VenvPy)) {
    & $VenvPy -c @"
import json, os, sys
p, models = sys.argv[1], sys.argv[2]
d = json.load(open(p, encoding='utf-8-sig'))
if not d.get('sd_model_checkpoint'):
    for name in ('CyberRealistic_FINAL_FP16.safetensors', 'Juggernaut-XL_v9_RunDiffusionPhoto_v2.safetensors', 'flux3-image-klein-int8-convrot.safetensors'):
        if os.path.isfile(os.path.join(models, name)):
            d['sd_model_checkpoint'] = name
            break
json.dump(d, open(p, 'w', encoding='utf8'), ensure_ascii=False, indent=4)
"@ $cfgPath (Join-Path $Webui "models\Stable-diffusion")
}

# ----------------------------------------------------------------------------------------------- shortcut
if (-not $ModelsOnly -and -not $NoShortcut) {
    Step "Desktop shortcut"
    $shell = New-Object -ComObject WScript.Shell
    $desktop = [Environment]::GetFolderPath("Desktop")
    $link = $shell.CreateShortcut((Join-Path $desktop "Forge Studio.lnk"))
    $link.TargetPath = Join-Path $Root "Forge Studio.bat"
    $link.WorkingDirectory = $Root
    $link.IconLocation = Join-Path $Root "forge studio.ico"
    $link.Description = "Forge Studio"
    $link.WindowStyle = 7
    $link.Save()
    Info "Forge Studio.lnk on the desktop"
}

Write-Host ""
Write-Host "  Forge Studio is installed." -ForegroundColor Green
if ($NoShortcut) { Write-Host "  Start it with 'Forge Studio.bat' (it opens in its own window)." }
else { Write-Host "  Start it from the desktop shortcut or 'Forge Studio.bat' (it opens in its own window)." }
Write-Host "  More models any time: download-models.bat"
try { Stop-Transcript | Out-Null } catch {}
if (-not $Yes -and -not $ModelsOnly) {
    if (Ask "Start Forge Studio now?" $true) { Start-Process -FilePath (Join-Path $Root "Forge Studio.bat") -WorkingDirectory $Root }
}
exit 0
