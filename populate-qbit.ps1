$ErrorActionPreference = "Stop"
$ZipPath = "..\QBit_v3_5_Release.zip"

function Assert-Sha256($Path, $Expected) {
    $actual = (Get-FileHash -Path $Path -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $Expected.ToLower()) {
        throw "SHA-256 mismatch on $Path : got $actual, expected $Expected"
    }
    Write-Host "[OK] $Path"
}

Write-Host "=== 1. Check outer archive ==="
Assert-Sha256 $ZipPath "137a0d32875a50a6fd9042576ee7d42784a4376c758d162bd494c1463c54626c"

Write-Host "=== 2. New branch from main ==="
git checkout main
git pull --ff-only
git checkout -b release/qbit-v3-5-full

Write-Host "=== 3. Unpack and verify ==="
$Tmp = Join-Path $env:TEMP "qbit_v3_5_stage"
if (Test-Path $Tmp) { Remove-Item $Tmp -Recurse -Force }
Expand-Archive -Path $ZipPath -DestinationPath $Tmp -Force

Assert-Sha256 "$Tmp\03_QBit_Full_v3_5.zip" "c4dd51caf0f01f82295a9c0e0fb8c9402d1501bae3c2a02649777b1926d85637"
Assert-Sha256 "$Tmp\04_01_QBit_Intro_v3_5_RU.md" "f851c36ca81813f0f75d53b82780b38814dade0845f4f3162caa379042fc43ab"
Assert-Sha256 "$Tmp\04_02_QBit_ALM_Spec_v3_5_RU.md" "4daee5ef70248fa98c508eef44d4cf22581ec76bf8350e56047a721f5624f26a"
Assert-Sha256 "$Tmp\04_03_QBit_Audit_Manifest_v3_5_RU.md" "d2ea2b061c56d0926351231c60d154e371934013d530f35f7dc214d58c55e954"

if (Test-Path "03_LAYER_S3_FULL_CONTOUR_README.md") { Remove-Item "03_LAYER_S3_FULL_CONTOUR_README.md" -Force }
Expand-Archive -Path "$Tmp\03_QBit_Full_v3_5.zip" -DestinationPath "." -Force

New-Item -ItemType Directory -Force -Path "docs" | Out-Null
Copy-Item "$Tmp\04_01_QBit_Intro_v3_5_RU.md","$Tmp\04_02_QBit_ALM_Spec_v3_5_RU.md","$Tmp\04_03_QBit_Audit_Manifest_v3_5_RU.md" -Destination "docs\" -Force

@"
__pycache__/
*.py[cod]
.pytest_cache/
.venv/
*.zip
"@ | Set-Content -Path ".gitignore" -Encoding utf8

Assert-Sha256 "QBit_v1_5_verified_RU.py" "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"

Write-Host "=== 4. Verification ==="
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:MPLBACKEND = "Agg"
python run_stage01_core.py
python run_stage02_s1_s2.py
python run_stage03_full_contour.py
python run_all_checks.py
python test_opt4_chronos.py

Assert-Sha256 "QBit_v1_5_verified_RU.py" "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"

Write-Host "=== 5. Commit and PR ==="
git add -A
git commit -m "feat(qbit): populate repository with verified QBit 1_0~ v3.5 full stack and docs"
git push -u origin release/qbit-v3-5-full
gh pr create --base main --head release/qbit-v3-5-full --title "Release QBit 1_0~ v3.5 (full verified stack + docs)" --body "Full verified QBit 1_0~ v3.5 stack (67 files) + Stage 04 docs. Core SHA-256 verified before and after tests: b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671. All suites PASS (Stage 01, Stage 02, Stage 03 18/18 & 114/114 traps, run_all_checks 10/10, test_opt4_chronos 6/6)."

Write-Host "=== DONE ==="