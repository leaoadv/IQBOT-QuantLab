"""Buracos nos dados baixados: o relatório não pode chamar de '2 anos' o que tem meses faltando."""
import pandas as pd

import dukascopy


def _mes(ano: int, mes: int) -> pd.DataFrame:
    """Um mês de velas de 1 min, só nos dias úteis (como a Dukascopy entrega)."""
    ini = pd.Timestamp(f"{ano}-{mes:02d}-01", tz="UTC")
    fim = (ini + pd.Timedelta(days=32)).replace(day=1)
    idx = pd.date_range(ini, fim - pd.Timedelta(minutes=1), freq="1min", tz="UTC")
    idx = idx[idx.day_of_week < 5]
    return pd.DataFrame({"open": 1.1, "high": 1.1, "low": 1.1, "close": 1.1,
                         "volume": 1.0}, index=idx)


def test_buracos_ignora_fim_de_semana():
    df = pd.concat([_mes(2025, 2), _mes(2025, 3)])
    assert dukascopy.buracos(df) == []


def test_buracos_encontra_mes_faltando():
    df = pd.concat([_mes(2025, 2), _mes(2025, 4)])      # falta março
    b = dukascopy.buracos(df)
    assert len(b) == 1
    ini, fim, horas = b[0]
    assert ini.month == 2 and fim.month == 4 and horas > 24 * 25


def test_mes_incompleto_e_rebaixado_na_proxima_vez(tmp_path):
    """Um mês gravado com dias faltando precisa ser tentado de novo; se ele contasse como
    pronto, o buraco viraria permanente e silencioso."""
    arq = tmp_path / "2025-05.csv.gz"
    arq.write_bytes(b"x")
    assert dukascopy.ja_completo(arq, mes_passado=True)
    dukascopy.marcar_incompleto(arq, dias_faltando=3)
    assert not dukascopy.ja_completo(arq, mes_passado=True)
    assert "3" in dukascopy.marca_de(arq).read_text(encoding="utf-8")
