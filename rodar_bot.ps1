# Sobe o robo numa janela propria do Windows, que sobrevive a fechar o Claude.
#
# Uso:  clique com o botao direito -> "Executar com o PowerShell"
#   ou: powershell -ExecutionPolicy Bypass -File rodar_bot.ps1
#
# Para PARAR: Ctrl-C nesta janela (espera as ordens abertas, ate 6 min),
#             ou crie um arquivo STOP na pasta do projeto, que pausa sem encerrar.

Set-Location -LiteralPath $PSScriptRoot

$python = Join-Path $PSScriptRoot 'venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    Write-Host "venv nao encontrado em $python" -ForegroundColor Red
    Write-Host "Crie com: python -m venv venv ; venv\Scripts\pip install -r requirements.txt"
    Read-Host "Enter para fechar"
    exit 1
}

# o kill switch tem prioridade: avisa antes de subir, para ninguem achar que travou
if (Test-Path (Join-Path $PSScriptRoot 'STOP')) {
    Write-Host "AVISO: existe um arquivo STOP na pasta. O robo vai subir PAUSADO." -ForegroundColor Yellow
    Write-Host "Apague-o para ele operar." -ForegroundColor Yellow
}

Write-Host "Iniciando o robo... (Ctrl-C para parar)" -ForegroundColor Cyan
& $python main.py --sem-painel

Write-Host ""
Write-Host "O robo encerrou. A janela fica aberta para voce ler o que aconteceu." -ForegroundColor Cyan
Read-Host "Enter para fechar"
