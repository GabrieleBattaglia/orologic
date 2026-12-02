# Orologic, prove del report del PGN.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Il report del PGN della 9.11.0, PGNIndex portato in Orologic: le
correzioni rispetto a PGNIndex 3.0, le migliorie scelte da Gabriele il 2
dicembre 2026, il JSON del confronto e i file in una cartella di prova."""

import json
import os

from orologic_modules import archivio_pgn, rapporto_pgn

PARTITE = """[Event "Open d'Aurec"]
[White "Rossi, Mario"]
[Black "Verdi, Luca"]
[Result "1-0"]
[Date "1985.??.??"]
[WhiteElo "2200"]
[BlackElo "1900"]
[ECO "C20"]

1. e4 {Una buona mossa centrale} e5 {La risposta classica} 2. Nf3 {Si sviluppa il cavallo} Nc6 3. Bb5 1-0

[Event "open d'aurec"]
[White "rossi, mario"]
[Black "Neri & Figli <Club>"]
[Result "0-1"]
[Date "1999.03.12"]
[WhiteElo "2000"]
[BlackElo "2000"]
[ECO "A00"]

1. f3 {[%clk 0:03:00]} e5 {[%clk 0:03:00] [%eval 0.3]} 2. g4 {[%clk 0:02:59]} Qh4# 0-1

[Event "?"]
[White "Bianco"]
[Black "Nero"]
[Result "1/2-1/2"]
[Date "????.??.??"]

1. e3 a5 2. Qh5 Ra6 3. Qxa5 h5 4. h4 Rah6 5. Qxc7 f6 6. Qxd7+ Kf7 7. Qxb7 Qd3
8. Qxb8 Qh7 9. Qxc8 Kg6 10. Qe6 1/2-1/2

[Event "Torneo"]
[White "Rossi, Mario"]
[Black "?"]
[Result "*"]
[Date "2001.05.??"]
[WhiteElo "2300"]
[BlackElo "1950"]
[ECO "zz9"]

1. d4 (1. c4 c5) d5 *
"""


def archivio(testo=PARTITE):
    letto, _righe = archivio_pgn.carica("testo", testo)
    return letto


def test_le_statistiche_e_le_correzioni_di_pgnindex():
    s = rapporto_pgn.calcola(archivio())
    assert s["totale"] == 4
    # La data col solo anno conta: per PGNIndex era senza data.
    assert s["senza_data"] == 1 and s["anni"] == {1985: 1, 1999: 1, 2001: 1}
    assert s["piu_vecchia"] == (1985, None, None) and s["piu_recente"] == (2001, 5, None)
    # I comandi degli orologi non sono commenti: solo la prima e' commentata.
    assert s["commentate"] == 1 and s["con_varianti"] == 1 and s["annotate"] == 2
    # Maiuscole diverse, un giocatore solo, con la grafia piu' frequente;
    # Bianco, Nero e ? sono ignoti.
    assert len(s["giocatori"]) == 3
    assert s["nome"]["rossi, mario"] == "Rossi, Mario" and s["giocatori"]["rossi, mario"].partite() == 3
    assert s["con_ignoti"] == 2 and s["senza_evento"] == 1
    assert s["eventi"] == [("Open d'Aurec", 2), ("Torneo", 1)] or sorted(s["eventi"]) == [("Open d'Aurec", 2), ("Torneo", 1)]
    # Matto del barbiere al contrario, e lo stallo di Loyd.
    assert (s["matto"], s["stallo"], s["promozione"]) == (1, 1, 0)
    # Cinque semimosse sono tre mosse, non due.
    assert s["piu_lunga"] == (19, 2) and rapporto_pgn.mosse_di(5) == 3
    assert s["senza_eco"] == [2, 3] and sorted(s["eco"]) == ["A00", "C20"]
    # Elo: la partita in corso non entra nella differenza, quella pari va a
    # parte.
    assert s["con_elo"] == 3 and s["elo_uguali"] == 1
    assert s["differenze"] == {400: {"forte": 1}}


def test_l_html_e_protetto_e_dice_singolare_e_plurale():
    s = rapporto_pgn.calcola(archivio())
    pagina = rapporto_pgn.html_del_report(s, "prova")
    assert "Neri &amp; Figli &lt;Club&gt;" in pagina and "<Club>" not in pagina
    assert "1985: 1 partita (25.00%)" in pagina
    assert "Partita piu' lunga: 10 mosse, 3. ?-?, ?, ????.??.??, 1/2-1/2" in pagina
    assert "<hr" not in pagina and '<th scope="col">' in pagina
    assert "Vince il piu' forte" in pagina


def test_scrive_i_file_e_confronta_col_report_di_prima(tmp_path):
    percorso, motivo = rapporto_pgn.scrivi(archivio(), "prova", str(tmp_path))
    assert motivo is None and os.path.dirname(percorso) == str(tmp_path)
    assert os.path.basename(percorso).startswith("PROVA Indice e statistiche - ")
    numeri = json.loads((tmp_path / "PROVA PGNIndex.json").read_text(encoding="utf-8"))
    assert numeri == {"partite": 4, "commentate": 1, "con_varianti": 1, "annotate": 2, "giocatori": 3, "eventi": 2}
    numeri["partite"] = 2
    numeri["eventi"] = 0
    (tmp_path / "PROVA PGNIndex.json").write_text(json.dumps(numeri), encoding="utf-8")
    os.remove(percorso)
    percorso, _motivo = rapporto_pgn.scrivi(archivio(), "prova", str(tmp_path))
    with open(percorso, encoding="utf-8") as file:
        pagina = file.read()
    assert "Totale partite: 4 (+2, +100.00%)" in pagina and "Totale eventi: 2 (+2)" in pagina
    assert "Totale giocatori: 3<" in pagina


def test_fermato_non_scrive_niente(tmp_path):
    assert rapporto_pgn.scrivi(archivio(), "prova", str(tmp_path), fermato=lambda: True) is None
    assert os.listdir(tmp_path) == []


def test_il_nome_della_sorgente():
    assert rapporto_pgn.nome_della_sorgente("file", r"C:\scacchi\GBChessDB.pgn") == "GBChessDB"
    assert rapporto_pgn.nome_della_sorgente("url", "https://lichess.org/api/games/user/prova?max=10") == "prova"
    assert rapporto_pgn.nome_della_sorgente("url", "https://example.com/") == "example.com"
    assert rapporto_pgn.nome_della_sorgente("testo", "1. e4") == "appunti"


def test_i_commenti_nel_testo():
    testo = '[Event "{non e\' un commento}"]\n\n1. e4 {primo} ; secondo\ne5 {[%clk 0:01:00]} 2. Nf3 {terzo [%eval 0.2]} *'
    assert rapporto_pgn.commenti(testo) == ["primo", "secondo", "terzo"]
