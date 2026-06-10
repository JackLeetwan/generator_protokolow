import csv
import html
import json
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
import zipfile
from tkinter import filedialog, messagebox, ttk

# ---------------------------------------------------------------------------
# Data layer
# ---------------------------------------------------------------------------

REQUIRED_COLUMNS = {'NRSRC', 'NAZWA', 'SERIA', 'DATWZ', 'ILOSP', 'MNZLR', 'DATSP', 'GDZSP', 'NAZWU'}
MAX_INGREDIENTS = 5


def get_dict_path():
    base = os.path.dirname(sys.executable if getattr(sys, 'frozen', False)
                           else os.path.abspath(__file__))
    return os.path.join(base, 'slowniczek.json')


def load_strain_dict(path):
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    return {}


def save_strain_dict(path, data):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def detect_encoding(path):
    with open(path, 'rb') as f:
        raw = f.read()
    try:
        raw.decode('utf-8')
        return 'utf-8'
    except UnicodeDecodeError:
        return 'cp1250'


def load_csv(path):
    enc = detect_encoding(path)
    rows = []
    header = None
    with open(path, newline='', encoding=enc) as f:
        reader = csv.reader(f, delimiter=';', quotechar='"')
        for row in reader:
            if not row or not row[0].strip():
                continue
            if header is None:
                header = [col.strip().strip('"') for col in row]
                missing = REQUIRED_COLUMNS - set(header)
                if missing:
                    raise ValueError(f'Brakujące kolumny w CSV: {", ".join(sorted(missing))}')
                continue
            if len(row) < len(header):
                continue
            rows.append({header[i]: row[i].strip().strip('"') for i in range(len(header))})
    return rows


def filter_and_group(rows):
    # Collect all rows by NRSRC (including negatives — needed for storno detection)
    all_groups = {}
    for row in rows:
        all_groups.setdefault(row['NRSRC'], []).append(row)

    valid = {}
    for nrsrc, group_rows in all_groups.items():
        # Aggregate ILOSP per (NAZWA, SERIA) pair to handle partial stornos correctly.
        # A naïve group-level sum would pass storno'd ingredients when other items in
        # the same NRSRC still have net-positive quantity.
        ingredient_data = {}
        for row in group_rows:
            key = (row['NAZWA'], row['SERIA'])
            if key not in ingredient_data:
                ingredient_data[key] = {'net_ilosp': 0.0, 'row': row}
            ingredient_data[key]['net_ilosp'] += float(row['ILOSP'])

        surviving = []
        for data in ingredient_data.values():
            if data['net_ilosp'] > 0:
                effective = dict(data['row'])
                effective['ILOSP'] = str(data['net_ilosp'])
                surviving.append(effective)

        if surviving:
            valid[nrsrc] = surviving

    return valid


def format_weight(w):
    rounded = round(w, 1)
    if rounded % 1 == 0:
        return str(int(rounded))
    return f'{rounded:.1f}'


def convert_date(s):
    parts = s.split('.')
    if len(parts) == 3:
        return f'{parts[2]}.{parts[1]}.{parts[0]}'
    return s


def get_initials(nazwu):
    return ''.join(p[0] for p in nazwu.strip().split() if p)


def parse_product_info(nazwa, strain_dict=None):
    """Extract manufacturer, THC%, and clean product name from NAZWA column."""
    # Producent: tekst między "Cannabis Flos" a "THC"
    mfr_match = re.match(r'Cannabis [Ff]los\s+(.+?)\s+THC', nazwa, re.IGNORECASE)
    if mfr_match:
        manufacturer = mfr_match.group(1).strip()
    elif re.search(r'\bFOUR\b', nazwa, re.IGNORECASE):
        manufacturer = 'Four 20 Pharma GmbH'
    else:
        manufacturer = ''

    # Normalizacja: Canopy Gr. / Canopy Growth → Canopy Growth
    if manufacturer.lower().startswith('canopy'):
        manufacturer = 'Canopy Growth'

    # THC: normalizacja przecinka → kropka dziesiętna
    thc_match = re.search(r'THC\s*(\d+[,.]?\d*)%', nazwa, re.IGNORECASE)
    thc = thc_match.group(1).replace(',', '.') + '%' if thc_match else ''

    # Czysta nazwa — usuwanie tokenów krok po kroku
    clean = nazwa

    # Usuń producenta między "Cannabis Flos" a następnym słowem
    if mfr_match:
        clean = re.sub(
            r'(Cannabis\s+[Ff]los)\s+' + re.escape(mfr_match.group(1)) + r'\s+',
            r'\1 ', clean, count=1, flags=re.IGNORECASE
        )

    # Usuń token "THC xx[,.]xx%"
    clean = re.sub(r'THC\s*\d+[,.]?\d*%\s*', '', clean, count=1, flags=re.IGNORECASE)

    # Usuń CBD tylko gdy ma znak porównania lub % (np. CBD<=1%, CBD<1%, CBD=1%)
    # NIE usuwa: "CBD 15g", "CBD15g", "CBD Big"
    clean = re.sub(r',?\s*CBD\s*[<>=]+\s*\d+[,.]?\d*\s*%\s*', ' ', clean, flags=re.IGNORECASE)

    # Dla produktów FOUR: usuń słowo kluczowe "FOUR"
    if manufacturer == 'Four 20 Pharma GmbH':
        clean = re.sub(r'\bFOUR\b\s*', '', clean, flags=re.IGNORECASE)

    # Normalizacja białych znaków i "Cannabis flos" → "Cannabis Flos"
    clean = re.sub(r'\s+', ' ', clean).strip()
    clean = re.sub(r'^Cannabis\s+[Ff]los\s*', 'Cannabis Flos ', clean).strip()

    # Słowniczek: podmiana słów kluczowych (najdłuższe wpisy pierwsze, żeby unikać konfliktów)
    if strain_dict:
        for short, full in sorted(strain_dict.items(), key=lambda x: -len(x[0])):
            clean = re.sub(r'\b' + re.escape(short) + r'\b', full, clean, flags=re.IGNORECASE)

    return manufacturer, thc, clean


def build_replacements(nrsrc, group, strain_dict=None):
    first = group[0]
    weights = [round(float(r['ILOSP']) * float(r['MNZLR']), 1) for r in group]
    total = format_weight(sum(weights))

    replacements = {
        '{NR_PROTOKOLU}': nrsrc,
        '{DATA_SPORZADZENIA}': convert_date(first['DATSP']),
        '{GODZINA_SPORZADZENIA}': first['GDZSP'],
        '{WYKONAWCA}': first['NAZWU'],
        '{WAGA_CALKOWITA}': total,
    }

    for i in range(1, MAX_INGREDIENTS + 1):
        if i <= len(group):
            r = group[i - 1]
            manufacturer, thc, clean_nazwa = parse_product_info(r['NAZWA'], strain_dict)
            replacements[f'{{NAZWA_{i}}}']         = clean_nazwa
            replacements[f'{{PRODUCENT_{i}}}']     = manufacturer
            replacements[f'{{THC_{i}}}']           = thc
            replacements[f'{{SERIA_{i}}}']         = r['SERIA']
            replacements[f'{{DATA_WAZNOSCI_{i}}}'] = convert_date(r['DATWZ'])
            replacements[f'{{WAGA_{i}}}']          = format_weight(weights[i - 1])
        else:
            replacements[f'{{NAZWA_{i}}}']         = ''
            replacements[f'{{PRODUCENT_{i}}}']     = ''
            replacements[f'{{THC_{i}}}']           = ''
            replacements[f'{{SERIA_{i}}}']         = ''
            replacements[f'{{DATA_WAZNOSCI_{i}}}'] = ''
            replacements[f'{{WAGA_{i}}}']          = ''

    return replacements


# ---------------------------------------------------------------------------
# ODT layer
# ---------------------------------------------------------------------------

def read_odt_template(path):
    files = {}
    with zipfile.ZipFile(path, 'r') as z:
        if 'content.xml' not in z.namelist():
            raise ValueError('Plik ODT nie zawiera content.xml — upewnij się, że to prawidłowy dokument ODT.')
        for name in z.namelist():
            files[name] = z.read(name)
    return files


def normalize_xml_markers(xml):
    # LibreOffice wraps digits (and sometimes `{`) in <text:span> elements when
    # text formatting differs, breaking markers like {NAZWA_2} into
    # {NAZWA_<text:span...>2</text:span>}.  Collapse both known split patterns.

    # Case 1: digit wrapped in span → {MARKER_N}
    xml = re.sub(
        r'\{([A-Z][A-Z_]*_)<text:span\b[^>]*>(\d+)</text:span>\}',
        r'{\1\2}',
        xml,
    )
    # Case 2: opening brace also wrapped → <span...>{</span>MARKER_<span...>N</span>}
    xml = re.sub(
        r'<text:span\b[^>]*>\{</text:span>([A-Z][A-Z_]*_)<text:span\b[^>]*>(\d+)</text:span>\}',
        r'{\1\2}',
        xml,
    )
    return xml


def remove_unused_ingredient_rows(xml, unused_indices):
    for i in unused_indices:
        # Try multiple markers in case LibreOffice split one across text runs.
        # Stop as soon as one marker successfully identifies and removes the row.
        markers = [
            f'{{NAZWA_{i}}}',
            f'{{PRODUCENT_{i}}}',
            f'{{THC_{i}}}',
            f'{{SERIA_{i}}}',
            f'{{WAGA_{i}}}',
            f'{{DATA_WAZNOSCI_{i}}}',
        ]
        for marker in markers:
            pattern = (
                r'<table:table-row\b[^>]*>(?:(?!</table:table-row>).)*'
                + re.escape(marker)
                + r'.*?</table:table-row>'
            )
            new_xml = re.sub(pattern, '', xml, flags=re.DOTALL)
            if new_xml != xml:
                xml = new_xml
                break
    return xml


def apply_replacements(xml, replacements):
    for placeholder, value in replacements.items():
        xml = xml.replace(placeholder, html.escape(str(value), quote=False))
    return xml


def write_odt(template_files, modified, output_path):
    with zipfile.ZipFile(output_path, 'w') as zout:
        # ODT spec: mimetype must be first entry, uncompressed
        mi = zipfile.ZipInfo('mimetype')
        mimetype = template_files.get('mimetype', b'application/vnd.oasis.opendocument.text')
        zout.writestr(mi, mimetype, zipfile.ZIP_STORED)
        for fname, data in template_files.items():
            if fname == 'mimetype':
                continue
            out_data = modified.get(fname, data)
            zout.writestr(fname, out_data, zipfile.ZIP_DEFLATED)


# ---------------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------------

def generate_protocols(csv_path, template_path, status_callback):
    rows = load_csv(csv_path)
    groups = filter_and_group(rows)
    template_files = read_odt_template(template_path)
    strain_dict = load_strain_dict(get_dict_path())

    for xml_key in ('content.xml', 'styles.xml'):
        if xml_key in template_files:
            xml = template_files[xml_key].decode('utf-8')
            template_files[xml_key] = normalize_xml_markers(xml).encode('utf-8')

    output_dir = os.path.join(os.path.dirname(csv_path), 'Wygenerowane_Protokoly')
    os.makedirs(output_dir, exist_ok=True)

    total = len(groups)
    ok = 0
    warnings = []

    for idx, (nrsrc, group) in enumerate(groups.items(), 1):
        try:
            if len(group) > MAX_INGREDIENTS:
                warnings.append(
                    f'NRSRC {nrsrc}: {len(group)} składników (użyto pierwszych {MAX_INGREDIENTS})'
                )
                group = group[:MAX_INGREDIENTS]

            replacements = build_replacements(nrsrc, group, strain_dict)
            unused_indices = list(range(len(group) + 1, MAX_INGREDIENTS + 1))

            modified = {}
            for xml_key in ('content.xml', 'styles.xml'):
                if xml_key not in template_files:
                    continue
                xml = template_files[xml_key].decode('utf-8')
                xml = apply_replacements(xml, replacements)
                modified[xml_key] = xml.encode('utf-8')

            initials = get_initials(group[0]['NAZWU'])
            filename = f'{initials}_{nrsrc}.odt'
            output_path = os.path.join(output_dir, filename)
            write_odt(template_files, modified, output_path)
            ok += 1
        except Exception as exc:
            warnings.append(f'NRSRC {nrsrc}: błąd — {exc}')

        status_callback(f'Generuję {idx}/{total}: {nrsrc}')

    return ok, total, warnings


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def find_template(csv_path):
    folder = os.path.dirname(os.path.abspath(csv_path))
    try:
        for fname in os.listdir(folder):
            if fname.lower() == 'szablon.odt':
                return os.path.join(folder, fname)
    except OSError:
        pass
    return None


def open_folder(path):
    try:
        if sys.platform == 'win32':
            os.startfile(path)
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', path])
        else:
            subprocess.Popen(['xdg-open', path])
    except Exception:
        pass


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

class DictionaryDialog(tk.Toplevel):
    def __init__(self, parent, dict_path):
        super().__init__(parent)
        self.title('Słowniczek odmian')
        self.resizable(False, False)
        self.dict_path = dict_path
        self._data = load_strain_dict(dict_path)
        self._build_ui()
        self.grab_set()

    def _build_ui(self):
        pad = {'padx': 6, 'pady': 4}

        frame = tk.Frame(self)
        frame.grid(row=0, column=0, columnspan=3, padx=6, pady=6)

        self._tree = ttk.Treeview(frame, columns=('skrot', 'pelna'), show='headings', height=12)
        self._tree.heading('skrot', text='Skrót / Słowo kluczowe')
        self._tree.heading('pelna', text='Pełna nazwa odmiany')
        self._tree.column('skrot', width=180)
        self._tree.column('pelna', width=280)

        scrollbar = ttk.Scrollbar(frame, orient='vertical', command=self._tree.yview)
        self._tree.configure(yscrollcommand=scrollbar.set)
        self._tree.pack(side='left')
        scrollbar.pack(side='right', fill='y')

        for short, full in sorted(self._data.items()):
            self._tree.insert('', 'end', values=(short, full))

        tk.Label(self, text='Skrót:').grid(row=1, column=0, sticky='e', **pad)
        self._skrot_var = tk.StringVar()
        tk.Entry(self, textvariable=self._skrot_var, width=22).grid(row=1, column=1, **pad)

        tk.Label(self, text='Pełna nazwa:').grid(row=2, column=0, sticky='e', **pad)
        self._pelna_var = tk.StringVar()
        tk.Entry(self, textvariable=self._pelna_var, width=32).grid(row=2, column=1, **pad)

        tk.Button(self, text='Dodaj', command=self._add).grid(
            row=1, column=2, rowspan=2, padx=6, sticky='ns')

        tk.Button(self, text='Usuń zaznaczone', command=self._delete).grid(
            row=3, column=0, columnspan=2, **pad)

        tk.Button(self, text='Zapisz i zamknij', command=self._save_close,
                  bg='#2a7d2a', fg='white', font=('', 10, 'bold'), padx=8).grid(
            row=3, column=2, **pad)

    def _add(self):
        short = self._skrot_var.get().strip()
        full = self._pelna_var.get().strip()
        if not short or not full:
            return
        self._data[short] = full
        self._tree.insert('', 'end', values=(short, full))
        self._skrot_var.set('')
        self._pelna_var.set('')

    def _delete(self):
        for item in self._tree.selection():
            short = self._tree.item(item, 'values')[0]
            self._data.pop(short, None)
            self._tree.delete(item)

    def _save_close(self):
        save_strain_dict(self.dict_path, self._data)
        self.destroy()


class AptekaApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Generator Protokołów Recepturowych')
        self.resizable(False, False)

        self.csv_path = tk.StringVar()
        self.status_text = tk.StringVar(value='Wybierz plik CSV i kliknij Generuj.\nSZABLON.odt zostanie wykryty automatycznie.')
        self._queue = queue.Queue()
        self._generating = False

        self._build_ui()

    def _build_ui(self):
        pad = {'padx': 8, 'pady': 6}

        tk.Label(self, text='Plik CSV:').grid(row=0, column=0, sticky='e', **pad)
        tk.Entry(self, textvariable=self.csv_path, width=50).grid(row=0, column=1, **pad)
        tk.Button(self, text='Przeglądaj…', command=self._browse_csv).grid(row=0, column=2, **pad)

        self._gen_btn = tk.Button(self, text='Generuj protokoły', command=self._start_generation,
                                  bg='#2a7d2a', fg='white', font=('', 11, 'bold'), padx=12, pady=4)
        self._gen_btn.grid(row=1, column=0, columnspan=3, pady=12)

        tk.Button(self, text='Słowniczek odmian…', command=self._open_dict).grid(
            row=2, column=0, columnspan=3, pady=(0, 8))

        tk.Label(self, textvariable=self.status_text, wraplength=480, justify='center').grid(
            row=3, column=0, columnspan=3, **pad)

    def _open_dict(self):
        DictionaryDialog(self, get_dict_path())

    def _browse_csv(self):
        path = filedialog.askopenfilename(
            title='Wybierz plik CSV',
            filetypes=[('CSV', '*.csv *.CSV'), ('Wszystkie pliki', '*.*')],
        )
        if path:
            self.csv_path.set(path)

    def _start_generation(self):
        csv = self.csv_path.get().strip()
        if not csv or not os.path.isfile(csv):
            messagebox.showerror('Błąd', 'Wskaż prawidłowy plik CSV.')
            return

        self._gen_btn.config(state='disabled')
        self._generating = True
        self.status_text.set('Przetwarzanie…')

        threading.Thread(target=self._run, args=(csv,), daemon=True).start()
        self.after(100, self._poll)

    def _run(self, csv_path):
        try:
            template_path = find_template(csv_path)
            if template_path is None:
                raise FileNotFoundError(
                    'Nie znaleziono pliku SZABLON.odt w folderze z plikiem CSV.\n\n'
                    'Umieść plik SZABLON.odt w tym samym folderze co plik CSV i spróbuj ponownie.'
                )
            result = generate_protocols(csv_path, template_path, self._queue.put)
            self._queue.put(('done', result))
        except Exception as exc:
            self._queue.put(('error', exc))

    def _poll(self):
        try:
            msg = self._queue.get_nowait()
        except queue.Empty:
            msg = None

        if msg is None:
            pass
        elif isinstance(msg, str):
            self.status_text.set(msg)
        elif isinstance(msg, tuple) and msg[0] == 'done':
            ok, total, warnings = msg[1]
            self._gen_btn.config(state='normal')
            self._generating = False
            self.status_text.set(f'Gotowe! Wygenerowano {ok}/{total} protokołów.')
            if warnings:
                messagebox.showwarning('Uwagi', '\n'.join(warnings))
            output_dir = os.path.join(
                os.path.dirname(os.path.abspath(self.csv_path.get())),
                'Wygenerowane_Protokoly',
            )
            open_folder(output_dir)
            return
        elif isinstance(msg, tuple) and msg[0] == 'error':
            self._gen_btn.config(state='normal')
            self._generating = False
            self.status_text.set('Wystąpił błąd.')
            messagebox.showerror('Błąd', str(msg[1]))
            return

        if self._generating:
            self.after(100, self._poll)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    app = AptekaApp()
    app.mainloop()
