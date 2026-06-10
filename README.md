# Generator Protokołów Recepturowych

Program automatycznie tworzy protokoły recepturowe z pliku CSV wyeksportowanego z systemu aptecznego. Zamiast wypełniać każdy protokół ręcznie — wystarczy kilka kliknięć.

---

## Co jest potrzebne przed startem

W jednym folderze muszą znajdować się **trzy rzeczy**:

| Plik | Skąd go wziąć |
|---|---|
| `apteka_generator.exe` | gotowy program (plik EXE) |
| `SZABLON.odt` | szablon protokołu (już dołączony) |
| plik CSV z systemu | eksport z programu aptecznego |

> Jeśli nie masz pliku EXE — napisz do osoby, która Ci go przygotowała.

---

## Jak używać — krok po kroku

**1. Uruchom program**
Kliknij dwukrotnie na `apteka_generator.exe`.

**2. Wskaż plik CSV**
Kliknij przycisk **Przeglądaj…** i wybierz plik CSV wyeksportowany z systemu aptecznego.

**3. Kliknij „Generuj protokoły"**
Program przetworzy plik i wyświetli postęp na dole okna.

**4. Odbierz wyniki**
Po zakończeniu otworzy się folder **Wygenerowane\_Protokoly** z gotowymi dokumentami `.odt` — każdy protokół w osobnym pliku.

---

## Co jeśli coś nie działa?

| Komunikat / problem | Co zrobić |
|---|---|
| *„Nie znaleziono pliku SZABLON.odt"* | Upewnij się, że plik `SZABLON.odt` jest w tym samym folderze co CSV |
| *„Brakujące kolumny w CSV"* | Sprawdź, czy eksportujesz właściwy raport z systemu aptecznego |
| Program nie otwiera się | Kliknij prawym przyciskiem → „Uruchom jako administrator" |

---

## Słowniczek odmian (opcjonalnie)

Jeśli nazwy odmian w protokołach są skrócone lub błędne, można je poprawić raz na zawsze:

1. Kliknij **Słowniczek odmian…**
2. Wpisz skrót (np. `BigB`) i pełną nazwę (np. `Big Bud`)
3. Kliknij **Dodaj**, a potem **Zapisz i zamknij**

Od tej chwili program będzie automatycznie podstawiał pełną nazwę.

---

## Format pliku CSV

Plik CSV musi być eksportem z systemu aptecznego z separatorem `;` i kodowaniem **UTF-8** lub **Windows-1250**.

### Wymagane kolumny

| Kolumna | Opis | Przykład |
|---|---|---|
| `NRSRC` | Numer protokołu recepturowego | `2597` |
| `NAZWA` | Pełna nazwa produktu | `Cannabis Flos S-Lab THC 22% CBD<=1% Master` |
| `SERIA` | Numer serii / partii | `25GS03MK030102` |
| `DATWZ` | Data ważności (`YYYY.MM.DD`) | `2026.09.19` |
| `ILOSP` | Ilość (część recepty, np. `0.33333`) | `0.33333` |
| `MNZLR` | Mnożnik jednostki (np. `15` dla 15 g) | `15` |
| `JDNLR` | Jednostka miary | `g` |
| `DATSP` | Data sporządzenia (`YYYY.MM.DD`) | `2026.06.05` |
| `GDZSP` | Godzina sporządzenia (`HH:MM`) | `17:30` |
| `NAZWU` | Imię i nazwisko aptekarza | `KOWALSKA ANNA` |

### Zasady

- Jeden wiersz = jeden składnik jednej receptury.
- Wiele wierszy z tym samym `NRSRC` = wiele składników tego samego protokołu (maks. 5).
- Wiersze stornoweane (ujemne `ILOSP`) są automatycznie wykrywane i eliminowane.
- Kodowanie: program wykrywa automatycznie UTF-8 lub Windows-1250.

### Przykładowy fragment CSV

```
"NRSRC";"NAZWA";"SERIA";"DATWZ";"ILOSP";"MNZLR";"JDNLR";"DATSP";"GDZSP";"NAZWU"
"2597";"Cannabis Flos S-Lab THC 22% CBD<=1% Beach";"25GS01BCH030102";"2026.08.02";"0.33333";"15";"g";"2026.06.03";"17:30";"KOWALSKA ANNA"
"2597";"Cannabis Flos S-Lab THC 22% CBD<=1% Lilac";"25GS03LD030203";"2026.10.08";"0.33334";"15";"g";"2026.06.03";"17:30";"KOWALSKA ANNA"
"2598";"Cannabis Flos Tilray THC 22% CBD<=1% Lilac";"25GS03LD030103";"2026.10.09";"1";"15";"g";"2026.06.03";"18:00";"KOWALSKA ANNA"
```

### Zapytanie SQL (przykład dla systemu Kamsoft / podobnych)

Plik `sql cannabis.txt` zawiera przykładowe zapytanie SQL generujące odpowiedni eksport:

```sql
select s.nrsrc, t.nazwa, k.seria, k.datwz, s.ilosp, s.mnzlr, s.jdnlr,
       s.datsp, s.gdzsp, p.nazwu
from sprz s, kzak k, towr t, pers p
where s.id<>0 and s.bufor=0
  and t.nazwa LIKE 'Cann%'
  and s.id_spr=p.id and s.idfirm=p.idfirm
  and s.idkzak=k.id and s.idfirm=k.idfirm
  and s.wskus=0
  and s.idtowr=t.id and s.idfirm=t.idfirm
  and s.datsp between :DATAOD and :DATADO
order by s.datsp desc
```

---

## Szablon protokołu (SZABLON.odt)

Plik `SZABLON.odt` to szablon LibreOffice Writer z markerami w formacie `{NAZWA_MARKERA}`.
Przed pierwszym użyciem należy otworzyć go w LibreOffice i uzupełnić dane apteki
w miejscu `[NAZWA APTEKI]` i `[ADRES APTEKI]`.

### Markery globalne (jeden na protokół)

| Marker | Źródło |
|---|---|
| `{NR_PROTOKOLU}` | Kolumna `NRSRC` |
| `{DATA_SPORZADZENIA}` | Kolumna `DATSP` (format: DD.MM.YYYY) |
| `{GODZINA_SPORZADZENIA}` | Kolumna `GDZSP` |
| `{WYKONAWCA}` | Kolumna `NAZWU` |
| `{WAGA_CALKOWITA}` | Suma wag wszystkich składników (g) |

### Markery składników (i = 1 … 5)

| Marker | Zawartość |
|---|---|
| `{NAZWA_i}` | Czysta nazwa produktu (bez producenta i THC) |
| `{PRODUCENT_i}` | Producent |
| `{THC_i}` | Zawartość THC, np. `22%` |
| `{SERIA_i}` | Numer serii / partii |
| `{DATA_WAZNOSCI_i}` | Data ważności (DD.MM.YYYY) |
| `{WAGA_i}` | Waga składnika w gramach |

---

## Gdzie szukać pomocy

W razie problemów skontaktuj się z osobą, która przygotowała program.
