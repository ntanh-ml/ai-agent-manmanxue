# 用 Vulkan 啟動一個獨立的 Ollama（連接埠 11500），不影響原本的 Ollama。
# 為什麼要這樣：Ollama 0.40.25 的 CUDA 版在 GTX 1080 Ti 會出現 "too many resources requested for launch"。
# 用法：powershell -ExecutionPolicy Bypass -File chay_ollama_vulkan.ps1        （停止：加 -Stop）
param([switch]$Stop, [int]$Port = 11500)
$pidFile = Join-Path $env:TEMP "ollama_vulkan_$Port.pid"
if ($Stop) {
    if ($Port -eq 11434) { "11434 是原本的 Ollama，不處理"; return }
    # 先看是誰在聽這個連接埠（不靠 pid 檔，換了 TEMP 也找得到）；沒有人在聽才用 pid 檔。只停 ollama.exe。
    $id = (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1).OwningProcess
    if (-not $id -and (Test-Path $pidFile)) { $id = [int](Get-Content $pidFile) }
    if ($id -and (Get-Process -Id $id -ErrorAction SilentlyContinue).ProcessName -ne 'ollama') { $id = $null }
    if (-not $id) { "nothing to stop on $Port" } else {
        Get-CimInstance Win32_Process -Filter "ParentProcessId=$id" | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
        "stopped $id"
    }
    return
}
$env:OLLAMA_HOST = "127.0.0.1:$Port"; $env:OLLAMA_NOPRUNE = '1'; $env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_VULKAN = '1'; $env:OLLAMA_LLM_LIBRARY = 'vulkan'; $env:CUDA_VISIBLE_DEVICES = '-1'
$exe = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
$p = Start-Process $exe -ArgumentList 'serve' -WindowStyle Hidden -PassThru -RedirectStandardError "$env:TEMP\ollama_vulkan_$Port.log" -RedirectStandardOutput "$env:TEMP\ollama_vulkan_$Port.out"
Set-Content $pidFile $p.Id
"started $($p.Id) on 127.0.0.1:$Port"
