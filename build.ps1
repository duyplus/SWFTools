param(
    [ValidateSet("nuitka", "pyinstaller")]
    [string]$Bundler = "nuitka"
)

$ErrorActionPreference = "Stop"

function Remove-BuildArtifacts {
    $targets = @(
        (Join-Path $PSScriptRoot "build")
    )
    $patterns = @(
        (Join-Path $PSScriptRoot "*.spec"),
        (Join-Path $PSScriptRoot "*.build"),
        (Join-Path $PSScriptRoot "*.dist"),
        (Join-Path $PSScriptRoot "*.onefile-build"),
        (Join-Path $PSScriptRoot "dist\*.build"),
        (Join-Path $PSScriptRoot "dist\*.dist"),
        (Join-Path $PSScriptRoot "dist\*.onefile-build")
    )

    foreach ($t in $targets) {
        if (Test-Path $t) {
            Remove-Item -LiteralPath $t -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    foreach ($p in $patterns) {
        Get-Item -Path $p -ErrorAction SilentlyContinue | ForEach-Object {
            Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

try {
    $icon = Join-Path $PSScriptRoot "icon.ico"
    if (-not (Test-Path $icon)) {
        Write-Error "Icon file not found: $icon"
        exit 1
    }

    Write-Host "Running unit tests..."
    python -c "import PIL"
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Pillow is required. Run: python -m pip install -r requirements.txt"
        exit 1
    }
    python -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    if ($Bundler -eq "nuitka") {
        python -m nuitka --version | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Write-Error "Nuitka is not installed. Run: python -m pip install --upgrade nuitka zstandard"
            exit 1
        }

        Write-Host "Building SWFTools.exe with Nuitka..."
        python -m nuitka `
            --standalone `
            --onefile `
            --enable-plugin=tk-inter `
            --windows-console-mode=disable `
            --windows-icon-from-ico="$icon" `
            --include-data-files="$icon=icon.ico" `
            --include-package=core `
            --include-package=ui `
            --assume-yes-for-downloads `
            --remove-output `
            --output-dir=dist `
            --output-filename=SWFTools.exe `
            main.py
        if ($LASTEXITCODE -ne 0) {
            exit $LASTEXITCODE
        }
    } else {
        Write-Host "Building SWFTools.exe with PyInstaller..."
        pyinstaller --noconfirm --clean --onefile --windowed --icon "$icon" --add-data "$icon;." --name "SWFTools" main.py
        if ($LASTEXITCODE -ne 0) {
            exit $LASTEXITCODE
        }
    }
} finally {
    Write-Host "Cleaning temporary build files..."
    Remove-BuildArtifacts
}

$exe = Join-Path $PSScriptRoot "dist\SWFTools.exe"
if (-not (Test-Path $exe)) {
    Write-Error "Build failed: $exe not found."
    exit 1
}

$sizeMb = [math]::Round((Get-Item $exe).Length / 1MB, 2)
Write-Host "Build succeeded ($Bundler): $exe ($sizeMb MB)"
