# Orologic, prove dei tornei di Lichess (seconda verifica della revisione 2,
# 29 novembre 2026).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""La scheda di un torneo e la sua giocabilita', e l'attesa del torneo,
con Lichess finto: la rete non si tocca."""

from orologic_modules import lichess_tornei


def _arena(variante="standard", nome="Standard", limite=600):
    return {
        "id": "t1",
        "fullName": "Arena di prova",
        "clock": {"limit": limite, "increment": 0},
        "variant": {"key": variante, "name": nome},
        "minutes": 60,
        "nbPlayers": 3,
        "secondsToStart": 300,
    }


def test_un_torneo_in_una_variante_non_offre_l_iscrizione():
    """R154: la giocabilita' di un torneo guardava solo la cadenza, e
    un'arena rapid in una variante offriva l'iscrizione: a ogni abbinamento
    Orologic diceva che la partita si segue sul sito e rimetteva in attesa,
    con partite perse a tempo in un torneo classificato. Ora conta anche la
    variante, e la scheda dice perche'."""
    variante = _arena("crazyhouse", "Crazyhouse")
    assert not lichess_tornei.giocabile(variante)
    assert "iscriviti" not in lichess_tornei.voci_scheda(variante, connesso=True)
    assert "Crazyhouse" in lichess_tornei.perche_non_si_gioca(variante)
    standard = _arena()
    assert lichess_tornei.giocabile(standard)
    assert "iscriviti" in lichess_tornei.voci_scheda(standard, connesso=True)
    assert lichess_tornei.perche_non_si_gioca(standard) is None
    assert lichess_tornei.giocabile(_arena("chess960", "Chess960"))
    # La cadenza vale come prima.
    assert "blitz" in lichess_tornei.perche_non_si_gioca(_arena(limite=180))
