"""Disk page: where the disk space goes. STRICTLY READ-ONLY, nothing is ever deleted here."""
from __future__ import annotations

import os
import threading

import customtkinter as ctk

from .. import cleaner, diskscan
from ..i18n import N_, t
from ..widgets import Item

NAME = N_("Disk")
GLYPH = "\uEDA2"


def _w(app, text: str, minimum: int = 100) -> int:
    """Button width that fits the (translated) text."""
    return max(minimum, int(app.fonts["button"].measure(text) * 1.35) + 44)


class _DiskPage:
    def __init__(self, app, f):
        self.app = app
        self.cancel = threading.Event()
        self.scanning = False
        self.drives = diskscan.fixed_drives()
        self.root = diskscan.system_drive(self.drives)
        self.cur = self.root
        self._build(f)
        self._show_drive()

    # ------------------------------------------------------------------ layout
    def _build(self, f):
        a = self.app
        a.page_header(f, t("Disk usage"), t("See which folders take the most space. Read-only: nothing is deleted here."))
        top = a.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.count = a.stat(top, "Disk")
        self.count.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.title = a.label(top, t("Not scanned yet"), size=16, weight="bold")
        self.title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.sub = a._auto_wrap(a.label(top, t("Pick a drive and click «Scan» to see where the space goes."),
                                        role="sub", size=12, wraplength=400))
        self.sub.grid(row=1, column=1, sticky="ew", pady=(0, 14))
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        self.btn_scan = a.button(btns, t("Scan"), self.scan, width=_w(a, t("Scan")))
        self.btn_scan.pack(side="right")
        self.btn_cancel = a.button(btns, t("Cancel"), self.cancel_scan, kind="secondary",
                                    width=_w(a, t("Cancel")))
        self._cancel_parent = btns
        family = a.fonts["body"].cget("family")
        self.menu = a.styled(ctk.CTkOptionMenu, btns, "option", values=self.drives or ["-"], command=self._on_drive,
                             width=84, height=38, dynamic_resizing=False, font=(family, 13),
                             dropdown_font=(family, 13))
        self.menu.set(self.root or "-")
        self.menu.pack(side="right", padx=(0, 8))
        self.bar = a.styled(ctk.CTkProgressBar, top, "progress", height=6, corner_radius=3)
        self.bar.set(0)

        nav = a.card(f)
        nav.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        nav.grid_columnconfigure(1, weight=1)
        self.btn_up = a.button(nav, t("Up"), self.up, kind="secondary", width=_w(a, t("Up"), 70), height=30)
        self.btn_up.grid(row=0, column=0, padx=(14, 10), pady=10)
        self.path = a._auto_wrap(a.label(nav, "", role="text", size=12, wraplength=400))
        self.path.grid(row=0, column=1, sticky="ew")
        self.btn_open = a.button(nav, t("Open in Explorer"), self.open_explorer, kind="secondary",
                                 width=_w(a, t("Open in Explorer"), 150), height=30)
        self.btn_open.grid(row=0, column=2, padx=14, pady=10)

        self.list = a.make_list(f)
        self.list.grid(row=3, column=0, sticky="nsew", pady=10)
        self.list.set_items([Item("hint", "text", t("Pick a drive and click «Scan» to see where the space goes."),
                                  tone="muted")])
        card, self.box, self.out = a.make_log(f, height=90)
        card.grid(row=4, column=0, sticky="nsew")
        f.grid_rowconfigure(3, weight=4)
        f.grid_rowconfigure(4, weight=1)

    # ------------------------------------------------------------------ state
    def _show_drive(self):
        """Used/free of the picked drive and the navigation row (before any scan)."""
        if not self.drives:
            self.title.configure(text=t("No fixed drives found."))
            self.sub.configure(text="")
            self.btn_scan.configure(state="disabled")
        else:
            usage = diskscan.drive_usage(self.root)
            if usage:
                total, used, free = usage
                self.sub.configure(text=t("{used} used of {total}  ·  {free} free", used=cleaner.human_size(used),
                                          total=cleaner.human_size(total), free=cleaner.human_size(free)))
        self._nav()

    def _nav(self):
        self.path.configure(text=self.cur or "")
        can_up = bool(self.cur) and diskscan.parent_within(self.cur, self.root) is not None
        busy = self.scanning
        self.btn_up.configure(state="normal" if can_up and not busy else "disabled")
        self.btn_open.configure(state="normal" if self.cur and not busy else "disabled")

    def _progress_bar(self, on: bool):
        if on:
            self.bar.grid(row=2, column=0, columnspan=3, sticky="ew", padx=20, pady=(0, 14))
            self.bar.configure(mode="indeterminate")
            self.bar.start()
        else:
            self.bar.stop()
            self.bar.grid_forget()

    def _set_scanning(self, on: bool):
        self.scanning = on
        self._progress_bar(on)
        if on:
            self.btn_cancel.pack(side="right", padx=(0, 8), before=self.menu)
        else:
            self.btn_cancel.pack_forget()
        self.btn_scan.configure(state="disabled" if on or not self.drives else "normal")
        self.menu.configure(state="disabled" if on else "normal")
        self._nav()

    # ------------------------------------------------------------------ actions
    def _on_drive(self, root: str):
        if self.scanning or root == "-":
            return
        self.root = self.cur = root
        self.title.configure(text=t("Not scanned yet"))
        self.count.configure(text=GLYPH)
        self.list.set_items([Item("hint", "text", t("Pick a drive and click «Scan» to see where the space goes."),
                                  tone="muted")])
        self._show_drive()

    def up(self):
        parent = diskscan.parent_within(self.cur, self.root)
        if parent:
            self.scan(parent)

    def open_explorer(self):
        if not diskscan.open_in_explorer(self.cur):
            self.app.warn(t("Folder not found: {path}", path=self.cur))

    def cancel_scan(self):
        self.cancel.set()
        self.btn_cancel.configure(state="disabled")

    def scan(self, path=None):
        a = self.app
        if isinstance(path, str) and path:
            self.cur = path
        if not self.cur:
            return
        if a.busy or self.scanning:
            a.warn(t("Another task is still running, please wait."))
            return
        target = self.cur
        self.cancel.clear()
        self.btn_cancel.configure(state="normal")
        self.title.configure(text=t("Scanning {path}…", path=target))
        self.sub.configure(text=t("{n} files, {size} seen", n="0", size=cleaner.human_size(0)))
        self._set_scanning(True)
        holder: dict = {}

        def work():
            a.ui(self.out, f"» {target}")
            holder["res"] = diskscan.scan_folder(
                target, self.cancel, lambda n, b: a.ui(self._progress, n, b))

        a.run_bg(work, done=lambda: self._render(holder.get("res"), target))

    def _progress(self, files: int, size: int):
        if self.scanning:
            self.sub.configure(text=t("{n} files, {size} seen", n=f"{files:,}", size=cleaner.human_size(size)))

    # ------------------------------------------------------------------ result
    def _render(self, res, target: str):
        self._set_scanning(False)
        if res is None:
            self.title.configure(text=t("Could not read this folder: {error}", error=target))
            return
        if res.cancelled:
            self.title.configure(text=t("Scan cancelled"))
            self.sub.configure(text=t("Click «Scan» to try again."))
            self.out("[CANCELLED]")
            return
        self.cur = target
        self.count.configure(text=cleaner.human_size(res.total))
        self.title.configure(text=t("{size} in {path}", size=cleaner.human_size(res.total), path=target))
        sub = t("{n} files", n=f"{res.files:,}")
        if res.errors:
            sub += "  ·  " + t("{n} items could not be read", n=res.errors)
        self.sub.configure(text=sub)
        self.out(t("Scan finished in {seconds:.1f} s.", seconds=res.seconds))
        self._nav()

        items: list[Item] = []
        total = res.total or 1
        if res.dirs:
            items.append(Item("hdr_dirs", "header", t("Folders ({n})", n=len(res.dirs))))
        for c in res.dirs:
            frac = c.size / total
            pct = "<1%" if 0 < frac < 0.01 else f"{frac * 100:.0f}%"
            items.append(Item(f"d:{c.path}", "action", c.name,
                              sub=f"{diskscan.bar(frac)}  {pct}  ·  " + t("{n} files", n=f"{c.files:,}"),
                              right=cleaner.human_size(c.size), action=t("Open"),
                              callback=lambda it, p=c.path: self.scan(p)))
        if res.loose_files:
            items.append(Item("loose", "action", t("Files directly in this folder"),
                              sub=t("{n} files", n=f"{res.loose_files:,}"), right=cleaner.human_size(res.loose_size),
                              tone="muted"))
        if not res.dirs and not res.loose_files:
            items.append(Item("empty", "text", t("No access to this folder.") if res.errors
                              else t("This folder is empty."), tone="warn" if res.errors else "muted"))
        if res.top_files:
            items.append(Item("hdr_files", "header", t("Largest files ({n})", n=len(res.top_files))))
            for i, (size, p) in enumerate(res.top_files):
                items.append(Item(f"f:{i}", "action", os.path.basename(p), sub=os.path.dirname(p),
                                  right=cleaner.human_size(size)))
        self.list.set_items(items)


def build(app, f):
    app._disk_page = _DiskPage(app, f)


STRINGS: dict = {'Another task is still running, please wait.': {'de': 'Eine andere Aufgabe läuft noch, bitte warten.',
                                                 'es': 'Otra tarea sigue en curso, espera un momento.',
                                                 'fr': 'Une autre tâche est encore en cours, veuillez patienter.',
                                                 'it': "Un'altra attività è ancora in corso, attendi.",
                                                 'ja': '別の処理が実行中です。しばらくお待ちください。',
                                                 'ko': '다른 작업이 아직 실행 중입니다. 잠시 기다려 주세요.',
                                                 'pl': 'Inne zadanie jeszcze trwa, poczekaj.',
                                                 'pt': 'Outra tarefa ainda está em execução, aguarde.',
                                                 'ru': 'Другая задача ещё выполняется, подождите.',
                                                 'tr': 'Başka bir görev hâlâ çalışıyor, lütfen bekleyin.',
                                                 'zh': '另一项任务仍在运行，请稍候。'},
 'Cancel': {'de': 'Abbrechen',
            'es': 'Cancelar',
            'fr': 'Annuler',
            'it': 'Annulla',
            'ja': 'キャンセル',
            'ko': '취소',
            'pl': 'Anuluj',
            'pt': 'Cancelar',
            'ru': 'Отмена',
            'tr': 'İptal',
            'zh': '取消'},
 'Click «Scan» to try again.': {'de': 'Klicke auf «Scannen», um es erneut zu versuchen.',
                                'es': 'Haz clic en «Analizar» para volver a intentarlo.',
                                'fr': 'Cliquez sur «Analyser» pour réessayer.',
                                'it': 'Fai clic su «Scansiona» per riprovare.',
                                'ja': '«スキャン» をクリックして再試行します。',
                                'ko': '«검사»를 눌러 다시 시도하세요.',
                                'pl': 'Kliknij «Skanuj», aby spróbować ponownie.',
                                'pt': 'Clique em «Examinar» para tentar novamente.',
                                'ru': 'Нажмите «Сканировать», чтобы повторить.',
                                'tr': 'Tekrar denemek için «Tara»ya tıkla.',
                                'zh': '点击«扫描»重试。'},
 'Could not read this folder: {error}': {'de': 'Dieser Ordner konnte nicht gelesen werden: {error}',
                                         'es': 'No se pudo leer esta carpeta: {error}',
                                         'fr': 'Impossible de lire ce dossier : {error}',
                                         'it': 'Impossibile leggere questa cartella: {error}',
                                         'ja': 'このフォルダーを読み取れませんでした: {error}',
                                         'ko': '이 폴더를 읽을 수 없습니다: {error}',
                                         'pl': 'Nie można odczytać tego folderu: {error}',
                                         'pt': 'Não foi possível ler esta pasta: {error}',
                                         'ru': 'Не удалось прочитать эту папку: {error}',
                                         'tr': 'Bu klasör okunamadı: {error}',
                                         'zh': '无法读取此文件夹：{error}'},
 'Disk': {'de': 'Datenträger',
          'es': 'Disco',
          'fr': 'Disque',
          'it': 'Disco',
          'ja': 'ディスク',
          'ko': '디스크',
          'pl': 'Dysk',
          'pt': 'Disco',
          'ru': 'Диск',
          'tr': 'Disk',
          'zh': '磁盘'},
 'Disk usage': {'de': 'Speicherbelegung',
                'es': 'Uso del disco',
                'fr': 'Utilisation du disque',
                'it': 'Utilizzo del disco',
                'ja': 'ディスク使用量',
                'ko': '디스크 사용량',
                'pl': 'Użycie dysku',
                'pt': 'Uso do disco',
                'ru': 'Использование диска',
                'tr': 'Disk kullanımı',
                'zh': '磁盘使用情况'},
 'Files directly in this folder': {'de': 'Dateien direkt in diesem Ordner',
                                   'es': 'Archivos directamente en esta carpeta',
                                   'fr': 'Fichiers directement dans ce dossier',
                                   'it': 'File direttamente in questa cartella',
                                   'ja': 'このフォルダー直下のファイル',
                                   'ko': '이 폴더 바로 아래의 파일',
                                   'pl': 'Pliki bezpośrednio w tym folderze',
                                   'pt': 'Arquivos diretamente nesta pasta',
                                   'ru': 'Файлы непосредственно в этой папке',
                                   'tr': 'Bu klasördeki doğrudan dosyalar',
                                   'zh': '此文件夹中的直接文件'},
 'Folder not found: {path}': {'de': 'Ordner nicht gefunden: {path}',
                              'es': 'Carpeta no encontrada: {path}',
                              'fr': 'Dossier introuvable : {path}',
                              'it': 'Cartella non trovata: {path}',
                              'ja': 'フォルダーが見つかりません: {path}',
                              'ko': '폴더를 찾을 수 없습니다: {path}',
                              'pl': 'Nie znaleziono folderu: {path}',
                              'pt': 'Pasta não encontrada: {path}',
                              'ru': 'Папка не найдена: {path}',
                              'tr': 'Klasör bulunamadı: {path}',
                              'zh': '找不到文件夹：{path}'},
 'Folders ({n})': {'de': 'Ordner ({n})',
                   'es': 'Carpetas ({n})',
                   'fr': 'Dossiers ({n})',
                   'it': 'Cartelle ({n})',
                   'ja': 'フォルダー ({n})',
                   'ko': '폴더 ({n})',
                   'pl': 'Foldery ({n})',
                   'pt': 'Pastas ({n})',
                   'ru': 'Папки ({n})',
                   'tr': 'Klasörler ({n})',
                   'zh': '文件夹 ({n})'},
 'Largest files ({n})': {'de': 'Größte Dateien ({n})',
                         'es': 'Archivos más grandes ({n})',
                         'fr': 'Plus gros fichiers ({n})',
                         'it': 'File più grandi ({n})',
                         'ja': '大きいファイル ({n})',
                         'ko': '가장 큰 파일 ({n})',
                         'pl': 'Największe pliki ({n})',
                         'pt': 'Maiores arquivos ({n})',
                         'ru': 'Самые большие файлы ({n})',
                         'tr': 'En büyük dosyalar ({n})',
                         'zh': '最大的文件 ({n})'},
 'No access to this folder.': {'de': 'Kein Zugriff auf diesen Ordner.',
                               'es': 'Sin acceso a esta carpeta.',
                               'fr': 'Accès à ce dossier refusé.',
                               'it': 'Nessun accesso a questa cartella.',
                               'ja': 'このフォルダーにアクセスできません。',
                               'ko': '이 폴더에 접근할 수 없습니다.',
                               'pl': 'Brak dostępu do tego folderu.',
                               'pt': 'Sem acesso a esta pasta.',
                               'ru': 'Нет доступа к этой папке.',
                               'tr': 'Bu klasöre erişim yok.',
                               'zh': '无权访问此文件夹。'},
 'No fixed drives found.': {'de': 'Keine festen Laufwerke gefunden.',
                            'es': 'No se encontraron unidades fijas.',
                            'fr': 'Aucun disque fixe trouvé.',
                            'it': 'Nessuna unità fissa trovata.',
                            'ja': '固定ドライブが見つかりません。',
                            'ko': '고정 드라이브를 찾을 수 없습니다.',
                            'pl': 'Nie znaleziono dysków stałych.',
                            'pt': 'Nenhuma unidade fixa encontrada.',
                            'ru': 'Локальные диски не найдены.',
                            'tr': 'Sabit sürücü bulunamadı.',
                            'zh': '未找到固定驱动器。'},
 'Not scanned yet': {'de': 'Noch nicht gescannt',
                     'es': 'Aún sin analizar',
                     'fr': 'Pas encore analysé',
                     'it': 'Non ancora scansionato',
                     'ja': 'まだスキャンしていません',
                     'ko': '아직 검사하지 않음',
                     'pl': 'Jeszcze nie skanowano',
                     'pt': 'Ainda não examinado',
                     'ru': 'Ещё не сканировалось',
                     'tr': 'Henüz taranmadı',
                     'zh': '尚未扫描'},
 'Open': {'de': 'Öffnen',
          'es': 'Abrir',
          'fr': 'Ouvrir',
          'it': 'Apri',
          'ja': '開く',
          'ko': '열기',
          'pl': 'Otwórz',
          'pt': 'Abrir',
          'ru': 'Открыть',
          'tr': 'Aç',
          'zh': '打开'},
 'Open in Explorer': {'de': 'Im Explorer öffnen',
                      'es': 'Abrir en el Explorador',
                      'fr': "Ouvrir dans l'Explorateur",
                      'it': 'Apri in Esplora risorse',
                      'ja': 'エクスプローラーで開く',
                      'ko': '탐색기에서 열기',
                      'pl': 'Otwórz w Eksploratorze',
                      'pt': 'Abrir no Explorador',
                      'ru': 'Открыть в проводнике',
                      'tr': "Gezgin'de aç",
                      'zh': '在资源管理器中打开'},
 'Pick a drive and click «Scan» to see where the space goes.': {'de': 'Wähle ein Laufwerk und klicke auf «Scannen», '
                                                                      'um zu sehen, wohin der Speicher geht.',
                                                                'es': 'Elige una unidad y haz clic en «Analizar» '
                                                                      'para ver adónde va el espacio.',
                                                                'fr': 'Choisissez un disque et cliquez sur '
                                                                      "«Analyser» pour voir où va l'espace.",
                                                                'it': "Scegli un'unità e fai clic su «Scansiona» per "
                                                                      'vedere dove va lo spazio.',
                                                                'ja': 'ドライブを選んで «スキャン» をクリックすると、容量の使い道を確認できます。',
                                                                'ko': '드라이브를 선택하고 «검사»를 눌러 공간이 어디에 쓰이는지 확인하세요.',
                                                                'pl': 'Wybierz dysk i kliknij «Skanuj», aby '
                                                                      'zobaczyć, gdzie znika miejsce.',
                                                                'pt': 'Escolha uma unidade e clique em «Examinar» '
                                                                      'para ver para onde vai o espaço.',
                                                                'ru': 'Выберите диск и нажмите «Сканировать», чтобы '
                                                                      'увидеть, куда уходит место.',
                                                                'tr': 'Bir sürücü seç ve alanın nereye gittiğini '
                                                                      'görmek için «Tara»ya tıkla.',
                                                                'zh': '选择一个驱动器并点击«扫描»，查看空间用在了哪里。'},
 'Scan': {'de': 'Scannen',
          'es': 'Analizar',
          'fr': 'Analyser',
          'it': 'Scansiona',
          'ja': 'スキャン',
          'ko': '검사',
          'pl': 'Skanuj',
          'pt': 'Examinar',
          'ru': 'Сканировать',
          'tr': 'Tara',
          'zh': '扫描'},
 'Scan cancelled': {'de': 'Scan abgebrochen',
                    'es': 'Análisis cancelado',
                    'fr': 'Analyse annulée',
                    'it': 'Scansione annullata',
                    'ja': 'スキャンをキャンセルしました',
                    'ko': '검사가 취소되었습니다',
                    'pl': 'Skanowanie anulowane',
                    'pt': 'Exame cancelado',
                    'ru': 'Сканирование отменено',
                    'tr': 'Tarama iptal edildi',
                    'zh': '扫描已取消'},
 'Scan finished in {seconds:.1f} s.': {'de': 'Scan in {seconds:.1f} s abgeschlossen.',
                                       'es': 'Análisis terminado en {seconds:.1f} s.',
                                       'fr': 'Analyse terminée en {seconds:.1f} s.',
                                       'it': 'Scansione completata in {seconds:.1f} s.',
                                       'ja': 'スキャンが {seconds:.1f} 秒で完了しました。',
                                       'ko': '검사가 {seconds:.1f}초 만에 완료되었습니다.',
                                       'pl': 'Skanowanie zakończone w {seconds:.1f} s.',
                                       'pt': 'Exame concluído em {seconds:.1f} s.',
                                       'ru': 'Сканирование завершено за {seconds:.1f} с.',
                                       'tr': 'Tarama {seconds:.1f} sn içinde bitti.',
                                       'zh': '扫描在 {seconds:.1f} 秒内完成。'},
 'Scanning {path}…': {'de': '{path} wird gescannt…',
                      'es': 'Analizando {path}…',
                      'fr': 'Analyse de {path}…',
                      'it': 'Scansione di {path}…',
                      'ja': '{path} をスキャン中…',
                      'ko': '{path} 검사 중…',
                      'pl': 'Skanowanie {path}…',
                      'pt': 'Examinando {path}…',
                      'ru': 'Сканирование {path}…',
                      'tr': '{path} taranıyor…',
                      'zh': '正在扫描 {path}…'},
 'See which folders take the most space. Read-only: nothing is deleted here.': {'de': 'Sieh, welche Ordner am '
                                                                                      'meisten Platz belegen. Nur '
                                                                                      'lesend: hier wird nichts '
                                                                                      'gelöscht.',
                                                                                'es': 'Mira qué carpetas ocupan más '
                                                                                      'espacio. Solo lectura: aquí '
                                                                                      'no se elimina nada.',
                                                                                'fr': 'Voyez quels dossiers prennent '
                                                                                      'le plus de place. Lecture '
                                                                                      "seule : rien n'est supprimé "
                                                                                      'ici.',
                                                                                'it': 'Vedi quali cartelle occupano '
                                                                                      'più spazio. Sola lettura: qui '
                                                                                      'non viene eliminato nulla.',
                                                                                'ja': 'どのフォルダーが多くの容量を使っているか確認できます。読み取り専用で、ここでは何も削除されません。',
                                                                                'ko': '어떤 폴더가 공간을 가장 많이 차지하는지 확인합니다. '
                                                                                      '읽기 전용이며 여기서는 아무것도 삭제되지 않습니다.',
                                                                                'pl': 'Zobacz, które foldery zajmują '
                                                                                      'najwięcej miejsca. Tylko '
                                                                                      'odczyt: nic tu nie jest '
                                                                                      'usuwane.',
                                                                                'pt': 'Veja quais pastas ocupam mais '
                                                                                      'espaço. Somente leitura: nada '
                                                                                      'é excluído aqui.',
                                                                                'ru': 'Посмотрите, какие папки '
                                                                                      'занимают больше всего места. '
                                                                                      'Только чтение: здесь ничего '
                                                                                      'не удаляется.',
                                                                                'tr': 'En çok yer kaplayan '
                                                                                      'klasörleri gör. Salt okunur: '
                                                                                      'burada hiçbir şey silinmez.',
                                                                                'zh': '查看哪些文件夹占用空间最多。只读：此处不会删除任何内容。'},
 'This folder is empty.': {'de': 'Dieser Ordner ist leer.',
                           'es': 'Esta carpeta está vacía.',
                           'fr': 'Ce dossier est vide.',
                           'it': 'Questa cartella è vuota.',
                           'ja': 'このフォルダーは空です。',
                           'ko': '이 폴더는 비어 있습니다.',
                           'pl': 'Ten folder jest pusty.',
                           'pt': 'Esta pasta está vazia.',
                           'ru': 'Эта папка пуста.',
                           'tr': 'Bu klasör boş.',
                           'zh': '此文件夹为空。'},
 'Up': {'de': 'Hoch',
        'es': 'Subir',
        'fr': 'Haut',
        'it': 'Su',
        'ja': '上へ',
        'ko': '위로',
        'pl': 'W górę',
        'pt': 'Subir',
        'ru': 'Вверх',
        'tr': 'Yukarı',
        'zh': '上一级'},
 '{n} files': {'de': '{n} Dateien',
               'es': '{n} archivos',
               'fr': '{n} fichiers',
               'it': '{n} file',
               'ja': '{n} 個のファイル',
               'ko': '파일 {n}개',
               'pl': 'Pliki: {n}',
               'pt': '{n} arquivos',
               'ru': 'файлов: {n}',
               'tr': '{n} dosya',
               'zh': '{n} 个文件'},
 '{n} files, {size} seen': {'de': '{n} Dateien, {size} erfasst',
                            'es': '{n} archivos, {size} vistos',
                            'fr': '{n} fichiers, {size} vus',
                            'it': '{n} file, {size} rilevati',
                            'ja': '{n} 個のファイル、{size}',
                            'ko': '파일 {n}개, {size}',
                            'pl': 'Plików: {n}, {size}',
                            'pt': '{n} arquivos, {size} vistos',
                            'ru': 'Файлов: {n}, объём: {size}',
                            'tr': '{n} dosya, {size} görüldü',
                            'zh': '已检查 {n} 个文件，{size}'},
 '{n} items could not be read': {'de': '{n} Elemente konnten nicht gelesen werden',
                                 'es': 'No se pudieron leer {n} elementos',
                                 'fr': '{n} éléments illisibles',
                                 'it': '{n} elementi non leggibili',
                                 'ja': '{n} 個の項目を読み取れませんでした',
                                 'ko': '{n}개 항목을 읽을 수 없습니다',
                                 'pl': 'Nie udało się odczytać elementów: {n}',
                                 'pt': 'Não foi possível ler {n} itens',
                                 'ru': 'Не удалось прочитать элементов: {n}',
                                 'tr': '{n} öğe okunamadı',
                                 'zh': '有 {n} 项无法读取'},
 '{size} in {path}': {'de': '{size} in {path}',
                      'es': '{size} en {path}',
                      'fr': '{size} dans {path}',
                      'it': '{size} in {path}',
                      'ja': '{path} 内の {size}',
                      'ko': '{path}: {size}',
                      'pl': '{size} w {path}',
                      'pt': '{size} em {path}',
                      'ru': '{size} в {path}',
                      'tr': '{path} içinde {size}',
                      'zh': '{path} 中共 {size}'},
 '{used} used of {total}  ·  {free} free': {'de': '{used} von {total} belegt  ·  {free} frei',
                                            'es': '{used} usados de {total}  ·  {free} libres',
                                            'fr': '{used} utilisés sur {total}  ·  {free} libres',
                                            'it': '{used} usati su {total}  ·  {free} liberi',
                                            'ja': '{total} 中 {used} 使用  ·  空き {free}',
                                            'ko': '{total} 중 {used} 사용  ·  {free} 남음',
                                            'pl': 'Użyto {used} z {total}  ·  wolne {free}',
                                            'pt': '{used} usados de {total}  ·  {free} livres',
                                            'ru': 'Занято {used} из {total}  ·  свободно {free}',
                                            'tr': '{total} içinden {used} kullanıldı  ·  {free} boş',
                                            'zh': '已用 {used}，共 {total}  ·  可用 {free}'}}
