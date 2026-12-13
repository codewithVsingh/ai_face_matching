# Shallow-clones the reference repositories used for design/logic lookups.
# They live OUTSIDE this git repo: ..\reference_repos
# Re-runnable: existing clones are skipped. Pinned SHAs are written to REFERENCE_PINS.txt.
#
# License rule: MIT/Apache repos may be copied from (log in docs/THIRD_PARTY_NOTICES.md).
#               AGPL repos are read-only inspiration; reimplement, never paste code.

$ErrorActionPreference = "Stop"
# opencv_zoo stores model weights in git LFS (hundreds of MB). We only need source/READMEs;
# the two models we use (YuNet, SFace) are fetched individually by scripts/download_models.py.
$env:GIT_LFS_SKIP_SMUDGE = "1"
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..") | Select-Object -ExpandProperty Path
$dest = Join-Path $root "reference_repos"
New-Item -ItemType Directory -Force $dest | Out-Null

$repos = @(
    @{ name = "immich";       url = "https://github.com/immich-app/immich.git";        license = "AGPL-3.0 (read only)" },
    @{ name = "librephotos";  url = "https://github.com/LibrePhotos/librephotos.git";   license = "MIT" },
    @{ name = "photoprism";   url = "https://github.com/photoprism/photoprism.git";     license = "AGPL-3.0 (read only)" },
    @{ name = "opencv_zoo";   url = "https://github.com/opencv/opencv_zoo.git";        license = "Apache-2.0; YuNet MIT; SFace Apache-2.0" },
    @{ name = "deepface";     url = "https://github.com/serengil/deepface.git";        license = "MIT (model weights separate)" },
    @{ name = "CompreFace";   url = "https://github.com/exadel-inc/CompreFace.git";    license = "Apache-2.0 (bundled weights not cleared)" },
    @{ name = "tusd";         url = "https://github.com/tus/tusd.git";                 license = "MIT" },
    @{ name = "pgvector";     url = "https://github.com/pgvector/pgvector.git";        license = "PostgreSQL License" },
    @{ name = "photoview";    url = "https://github.com/photoview/photoview.git";      license = "AGPL-3.0 (read only)" },
    @{ name = "ente";         url = "https://github.com/ente-io/ente.git";             license = "AGPL-3.0 (read only)" },
    @{ name = "insightface";  url = "https://github.com/deepinsight/insightface.git";  license = "MIT code; weights NON-COMMERCIAL (benchmark/study only)" }
)

$pins = @()
foreach ($r in $repos) {
    $path = Join-Path $dest $r.name
    if (Test-Path (Join-Path $path ".git")) {
        Write-Host "[skip] $($r.name) already cloned"
    } else {
        Write-Host "[clone] $($r.name)"
        git clone --depth 1 --single-branch $r.url $path
        if ($LASTEXITCODE -ne 0) { Write-Warning "clone failed: $($r.name)"; continue }
    }
    $sha  = (git -C $path rev-parse HEAD).Trim()
    $date = (git -C $path log -1 --format=%cs).Trim()
    $pins += "{0,-12} {1}  {2}  {3}" -f $r.name, $sha, $date, $r.license
}

$pins | Set-Content -Encoding utf8 (Join-Path $dest "REFERENCE_PINS.txt")
Write-Host "`nPinned commits:"; $pins
