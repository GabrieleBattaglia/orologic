# Orologic, prove dei bip di fine tempo.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""I bip degli ultimi secondi, chiesti da Gabriele il 1 dicembre 2026 sul
modello degli orologi DGT: il preset dei dieci secondi, uno corto per
ciascuno degli ultimi tre, uno lungo alla bandierina; al cambio di fase
niente, ha il suo suono. Li accende e li spegne la casella dell'orologio,
accesa di serie. I suoni non si sentono: si registrano."""

import time
import types

import pytest

from orologic_modules import board_utils, clock, controlli, orologio, storage


def _partita(secondi, codice="dopo", valori=None, mosse=0, bip=None, fasi=1):
    config = {"name": "prova", "phases": []}
    if bip is not None:
        config["beeps"] = bip
    for _numero in range(fasi):
        fase = {"white_time": secondi, "black_time": secondi, "moves": mosse, "tipo": codice}
        for chiave, numero in (valori or {}).items():
            fase[f"white_{chiave}"] = fase[f"black_{chiave}"] = numero
        config["phases"].append(controlli.completa(fase))
    stato = board_utils.GameState(config)
    controlli.inizio_partita(stato)
    return stato


@pytest.fixture
def suonati(monkeypatch):
    registro = []
    monkeypatch.setattr(orologio, "suona_bip", lambda lungo=False, pan=0.0, sync=False: registro.append(("lungo" if lungo else "corto", pan)))
    monkeypatch.setattr(orologio, "suona_dieci", lambda pan=0.0: registro.append(("dieci", pan)))
    monkeypatch.setattr(orologio, "_suona_bandierina", lambda: registro.append(("bandierina", 0)))
    monkeypatch.setattr(controlli, "suona", lambda _evento: None)
    monkeypatch.setattr(board_utils, "Acusticator", lambda *_a, **_o: None)
    return registro


@pytest.fixture
def veloce(monkeypatch):
    """Il tempo dell'orologio corre cento volte piu' in fretta, col passo
    corto: undici secondi in poco piu' di un decimo. Si cambia solo il
    tempo che legge orologio.py, non quello di tutti."""
    vero = time.monotonic
    partenza = vero()
    finto = types.SimpleNamespace(monotonic=lambda: partenza + (vero() - partenza) * 100, sleep=time.sleep, time=time.time)
    monkeypatch.setattr(orologio, "time", finto)
    monkeypatch.setattr(orologio, "PASSO", 0.0005)


def _gira(stato, secondi):
    """Fa girare il filo vero, con un passo corto e il tempo accelerato."""
    orologio.avvia(stato)
    time.sleep(secondi)
    stato.game_over = True
    time.sleep(0.1)


def test_le_soglie_si_passano_una_volta():
    assert orologio._soglia_passata(10.05, 9.95) == 10
    assert orologio._soglia_passata(3.0001, 3.0) == 3
    assert orologio._soglia_passata(9.9, 9.8) is None
    assert orologio._soglia_passata(7, 6) is None
    # Il quinto e il quarto secondo non suonano piu'.
    assert orologio._soglia_passata(5.0001, 5.0) is None
    assert orologio._soglia_passata(4.0001, 4.0) is None
    assert orologio._soglia_passata(1.02, 0.98) == 1
    # Due soglie in un passo: suona la piu' bassa.
    assert orologio._soglia_passata(3.5, 1.5) == 2
    # Il residuo che sale non passa niente.
    assert orologio._soglia_passata(0.05, 30) is None


def test_la_sequenza_fino_alla_bandierina(suonati, veloce):
    stato = _partita(11)
    _gira(stato, 0.4)
    assert stato.flag_fallen
    nomi = [nome for nome, _lato in suonati]
    assert nomi == ["dieci"] + ["corto"] * 3 +["lungo", "bandierina"]
    # Dal lato del Bianco, come gli allarmi.
    assert {lato for nome, lato in suonati if nome != "bandierina"} == {-0.75}


def test_spenti_dalla_casella(suonati, veloce):
    stato = _partita(11, bip=False)
    _gira(stato, 0.4)
    assert stato.flag_fallen
    assert [nome for nome, _lato in suonati] == ["bandierina"]


def test_il_conta_in_su_non_bippa_oltre_il_tempo(suonati, veloce):
    stato = _partita(3.5, "contasu")
    _gira(stato, 0.3)
    assert not stato.flag_fallen
    # I tre secondi finali prima del conta in su, poi niente.
    assert [nome for nome, _lato in suonati] == ["corto"] * 3


def test_il_cambio_di_fase_non_bippa(suonati):
    stato = _partita(60, mosse=1, fasi=2)
    stato.switch_turn()
    stato.switch_turn()
    assert stato.white_phase == stato.black_phase == 1
    assert suonati == []


def test_il_campo_dell_orologio():
    # Acceso se l'orologio non ne dice niente, e il database lo completa.
    assert orologio.bip_accesi(_partita(60))
    assert not orologio.bip_accesi(_partita(60, bip=False))
    assert clock.ClockConfig("a", True, [], [], "").to_dict()["beeps"] is True
    vecchio = {"name": "a", "phases": [{"white_time": 60, "black_time": 60, "moves": 0}]}
    assert storage._normalizza_orologio(vecchio)["beeps"] is True
    assert storage._normalizza_orologio(dict(vecchio, beeps=False))["beeps"] is False


def test_la_scheda_e_il_sommario():
    from orologic_modules import finestra_orologi

    orologio_salvato = {"name": "a", "same_time": True, "phases": [controlli.completa({"white_time": 60, "black_time": 60, "moves": 0, "tipo": "dopo"})], "alarms": []}
    assert "bip" not in finestra_orologi.sommario(orologio_salvato)
    righe = clock.descrivi_orologio(1, orologio_salvato)
    assert any(riga.strip().startswith("bip negli ultimi secondi") for riga in righe)
    orologio_salvato["beeps"] = False
    assert finestra_orologi.sommario(orologio_salvato).endswith("; senza bip")
    righe = clock.descrivi_orologio(1, orologio_salvato)
    assert any(riga.strip().startswith("senza bip") for riga in righe)
