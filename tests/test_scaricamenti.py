# Orologic, prove degli scaricamenti: il ciclo a blocchi e' scarica di
# GBUtils (rilievo R94 della revisione 2, issue 80, 30 novembre 2026).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Stockfish, pgn-extract e gli archivi PGN, nella finestra e nel terminale,
scaricavano ciascuno col suo ciclo di lettura a blocchi, con avanzamento,
fermata e controlli diversi. Ora il ciclo e' scarica di GBUtils, e Orologic
tiene soltanto le sue parole."""

import email.message
import inspect
import io
import re

import conftest

from orologic_modules import (
    archivio_pgn,
    pgn_extract,
    pgn_search,
    stockfish_installer,
    strato,
)

ARCHIVIO = b'[Event "A"]\n[Result "*"]\n\n1. e4 *\n\n[Event "B"]\n[Result "*"]\n\n1. d4 *\n'


class Risposta(io.BytesIO):
    """Una risposta di rete finta: i byte, e la lunghezza dichiarata, in
    intestazioni che non badano alle maiuscole, come quelle vere."""

    def __init__(self, dati, dichiarati=None):
        super().__init__(dati)
        self.headers = email.message.Message()
        if dichiarati is not None:
            self.headers["Content-Length"] = str(dichiarati)

    def __enter__(self):
        return self

    def __exit__(self, *_errore):
        return False


def test_nessun_ciclo_di_lettura_resta_in_orologic():
    """R94: le quattro copie del ciclo sono sparite, e al loro posto c'e'
    scarica di GBUtils."""
    lettura = re.compile(r"\.read\((?:65536|chunk_size|BLOCCO|pgn_search\.BLOCCO)\)")
    for funzione in (stockfish_installer._scarica_file, pgn_extract._scarica_un_file, archivio_pgn._scarica, pgn_search._carica_archivio):
        sorgente = inspect.getsource(funzione)
        assert "scarica(" in sorgente, funzione.__name__
        assert not lettura.search(sorgente), funzione.__name__


def test_stockfish_troncato_si_dice(monkeypatch, tmp_path):
    """R94: lo scaricamento di Stockfish non controllava la lunghezza
    dichiarata, e un archivio arrivato a meta' lo scopriva l'estrazione."""
    destinazione = tmp_path / "stockfish.zip"
    monkeypatch.setattr(stockfish_installer.rete, "apri", lambda *_a, **_k: (Risposta(b"abc", 100), None))
    assert stockfish_installer._scarica_file("https://example.invalid/stockfish.zip", str(destinazione)) == "Scaricamento troncato: arrivati 3 byte su 100."
    monkeypatch.setattr(stockfish_installer.rete, "apri", lambda *_a, **_k: (Risposta(b"x" * 100, 100), None))
    assert stockfish_installer._scarica_file("https://example.invalid/stockfish.zip", str(destinazione)) is None
    assert destinazione.read_bytes() == b"x" * 100


def test_stockfish_dice_l_avanzamento_a_quarti(monkeypatch, tmp_path, capsys):
    """L'avanzamento di Stockfish resta quello di prima: una riga ogni
    quarto, e niente altro."""
    monkeypatch.setattr(stockfish_installer.rete, "apri", lambda *_a, **_k: (Risposta(b"x" * 400_000, 400_000), None))
    assert stockfish_installer._scarica_file("https://example.invalid/stockfish.zip", str(tmp_path / "stockfish.zip")) is None
    righe = [riga for riga in capsys.readouterr().out.splitlines() if riga.startswith("Scaricato il")]
    assert righe == ["Scaricato il 25%.", "Scaricato il 50%.", "Scaricato il 75%.", "Scaricato il 100%."]


def test_pgn_extract_fermato(monkeypatch, tmp_path):
    """La fermata di pgn-extract resta la sua frase."""
    monkeypatch.setattr(pgn_extract, "_apri", lambda _indirizzo, _attesa: (Risposta(b"x" * 10, 10), None))
    assert pgn_extract._scarica_un_file("https://example.invalid/pe.exe", str(tmp_path / "pe.exe"), lambda: True) == "Scaricamento fermato."


def test_l_archivio_troncato_tiene_quello_che_e_arrivato(monkeypatch):
    """R94: un archivio PGN arrivato con meno byte di quanti il sito ne
    dichiara passava per intero; ora lo si dice, e le partite arrivate
    restano, come dopo un errore di rete a meta' (R64)."""
    monkeypatch.setattr(pgn_search, "_apri_indirizzo", lambda _indirizzo: Risposta(ARCHIVIO, 1000))
    righe = []
    dati = archivio_pgn._scarica("https://lichess.org/x.pgn", righe)
    assert dati == ARCHIVIO
    assert righe == [f"Scaricamento troncato: arrivati {len(ARCHIVIO)} byte su 1000."]


def test_il_terminale_scarica_dagli_appunti(monkeypatch, capsys):
    """Nel terminale l'indirizzo negli appunti si scarica e le partite si
    leggono; Esc ferma, e senza niente arrivato non c'e' niente da leggere."""
    monkeypatch.setitem(conftest.APPUNTI, "testo", "https://lichess.org/x.pgn")
    monkeypatch.setattr(pgn_search, "_apri_indirizzo", lambda _indirizzo: Risposta(ARCHIVIO))
    monkeypatch.setattr(strato, "kbhit", lambda: False)
    partite = pgn_search._carica_archivio()
    assert partite is not None and len(partite) == 2
    assert "Rilevato URL: https://lichess.org/x.pgn" in capsys.readouterr().out
    monkeypatch.setattr(strato, "kbhit", lambda: True)
    monkeypatch.setattr(strato, "getwch", lambda: "\x1b")
    assert pgn_search._carica_archivio() is None
    uscita = capsys.readouterr().out
    assert "Scaricamento interrotto dall'utente. Elaborazione delle partite caricate finora..." in uscita
    assert "Nessun contenuto PGN trovato." in uscita
