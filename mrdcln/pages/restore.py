"""Restore page: list, create and manage system restore points. Restore points are never deleted by the app."""
from __future__ import annotations

import customtkinter as ctk

from .. import restore_points, system
from ..i18n import N_, t
from ..widgets import Item

NAME = N_("Restore")
GLYPH = "\uE777"

def _w(app, text: str, minimum: int = 100) -> int:
    """Button width that fits the (translated) text."""
    return max(minimum, int(app.fonts["button"].measure(text) * 1.35) + 44)


TYPE_LABELS = {0: N_("Application install"), 1: N_("Application uninstall"), 10: N_("Device driver install"),
               12: N_("Modify settings"), 13: N_("Cancelled operation")}


class _RestorePage:
    def __init__(self, app, f):
        self.app = app
        self._build(f)

    # ------------------------------------------------------------------ layout
    def _build(self, f):
        a = self.app
        a.page_header(f, t("System restore points"),
                      t("Windows can roll system changes back to a restore point. mrd cleaner never deletes "
                        "restore points; manage them in System Protection."))
        top = a.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.count = a.stat(top, "Restore")
        self.count.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.title = a.label(top, t("Not loaded yet"), size=16, weight="bold")
        self.title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.sub = a._auto_wrap(a.label(top, t("Click «Refresh» to list the restore points of this PC."),
                                        role="sub", size=12, wraplength=600))
        self.sub.grid(row=1, column=1, sticky="ew", pady=(0, 14))
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=2, column=0, columnspan=3, sticky="w", padx=20, pady=(0, 14))
        self.btn_refresh = a.button(btns, t("Refresh"), self.refresh, width=_w(a, t("Refresh"), 110))
        self.btn_refresh.pack(side="left")
        self.btn_create = a.button(btns, t("Create restore point"), self.create, kind="secondary",
                                   width=_w(a, t("Create restore point"), 190))
        self.btn_create.pack(side="left", padx=(8, 0))
        self.btn_protect = a.button(btns, t("Open System Protection"), self.open_protection, kind="secondary",
                                    width=_w(a, t("Open System Protection"), 210))
        self.btn_protect.pack(side="left", padx=(8, 0))
        self.bar = a.styled(ctk.CTkProgressBar, top, "progress", height=6, corner_radius=3)
        self.bar.set(0)

        self.list = a.make_list(f)
        self.list.grid(row=2, column=0, sticky="nsew", pady=10)
        self.list.set_items([Item("hint", "text", t("Click «Refresh» to list the restore points of this PC."),
                                  tone="muted")])
        card, self.box, self.out = a.make_log(f, height=110)
        card.grid(row=3, column=0, sticky="nsew")
        f.grid_rowconfigure(2, weight=4)
        f.grid_rowconfigure(3, weight=1)

    def _working(self, on: bool):
        if on:
            self.bar.grid(row=3, column=0, columnspan=3, sticky="ew", padx=20, pady=(0, 14))
            self.bar.configure(mode="indeterminate")
            self.bar.start()
        else:
            self.bar.stop()
            self.bar.grid_forget()
        for b in (self.btn_refresh, self.btn_create):
            b.configure(state="disabled" if on else "normal")

    def _status(self, count: str, title: str, sub: str, tone: str = "accent"):
        p = self.app.pal
        self.count.configure(text=count, text_color={"good": p["good"], "warn": p["warn"]}.get(tone, p["accent_text"]))
        self.title.configure(text=title)
        self.sub.configure(text=sub)

    # ------------------------------------------------------------------ list
    def refresh(self):
        a = self.app
        if a.busy:
            a.warn(t("Another task is still running, please wait."))
            return
        if not system.is_admin():
            self._show_message(t("Listing restore points requires administrator rights. Click «Refresh» to "
                                 "restart the app as administrator."))
            a.need_admin(t("Listing restore points"))
            return
        holder: dict = {}

        def work():
            a.ui(self.out, "» Get-ComputerRestorePoint")
            holder["res"] = restore_points.list_restore_points()

        self._working(True)
        self._status("…", t("Loading…"), t("Asking Windows for the restore points, this may take a moment."))
        a.run_bg(work, done=lambda: self._render(holder.get("res")))

    def _show_message(self, text: str, tone: str = "warn"):
        self.list.set_items([Item("msg", "text", text, tone=tone)])

    def _render(self, res):
        self._working(False)
        if res is None or res.status != "ok":
            msg = res.message if res else "?"
            if res is not None and res.status == "admin":
                text = t("Listing restore points requires administrator rights. Click «Refresh» to restart the app "
                         "as administrator.")
            else:
                text = t("Couldn't read the restore points: {error}", error=msg)
            self._status("!", t("Couldn't load"), text, tone="warn")
            self._show_message(text)
            self.out("[ERROR] " + msg)
            return
        pts = res.points
        if not pts:
            self._status(GLYPH, t("No restore points"), t("System Protection may be turned off."), tone="warn")
            self._show_message(t("No restore points found. System Protection may be turned off: click «Open System "
                                 "Protection», pick the system drive, press Configure and turn it on."))
            self.out("0 restore points.")
            return
        newest = next((p.created for p in pts if p.created), None)
        self._status(str(len(pts)), t("Restore points: {n}", n=len(pts)),
                     t("Newest: {date}", date=newest.strftime("%Y-%m-%d %H:%M")) if newest else "", tone="good")
        items = []
        for p in pts:
            kind = TYPE_LABELS.get(p.type_code, N_("Restore point"))
            items.append(Item(f"rp{p.sequence}", "action", p.description or t("Restore point"),
                              sub=t(kind), right=p.created.strftime("%Y-%m-%d %H:%M") if p.created else ""))
        self.list.set_items(items)
        self.out(f"{len(pts)} restore points.")

    # ------------------------------------------------------------------ create
    def create(self):
        a = self.app
        name = restore_points.DEFAULT_NAME
        if a.settings["dry_run"]:
            self.out(t("[DRY RUN] A restore point named «{name}» would be created.", name=name))
            return
        if a.busy:
            a.warn(t("Another task is still running, please wait."))
            return
        if not a.need_admin(t("Creating a restore point")):
            return
        if not a.ask(t("Create a restore point now?\n\nWindows may take a minute. Your files are not changed.")):
            return
        holder: dict = {}

        def work():
            holder["res"] = restore_points.create_restore_point(name)

        self._working(True)
        self._status("…", t("Creating restore point…"), t("Windows is saving the restore point, please wait."))
        a.run_bg(work, done=lambda: self._created(holder.get("res"), name))

    def _created(self, res, name: str):
        self._working(False)
        if res is None or res.status == "failed":
            err = res.message if res else "?"
            self._status("!", t("Couldn't create it"), t("Could not create a restore point: {error}", error=err),
                         tone="warn")
            self.out("[ERROR] " + t("Could not create a restore point: {error}", error=err))
            return
        if res.status == "recent":
            msg = t("A restore point from the last {minutes} minutes already exists; Windows allows one per 24 hours "
                    "by default.", minutes=res.minutes)
            self._status("✔", t("Nothing new was created"), msg, tone="good")
            self.out(msg)
        else:
            self._status("✔", t("Restore point created: {name}", name=name), "", tone="good")
            self.out(t("Restore point created: {name}", name=name))
        self.refresh()

    def open_protection(self):
        self.out(t("Opening System Protection…"))
        restore_points.open_system_protection()


def build(app, f):
    app._restore_page = _RestorePage(app, f)


STRINGS: dict = {'A restore point from the last {minutes} minutes already exists; Windows allows one per 24 hours by default.': {'de': 'Es '
                                                                                                                       'gibt '
                                                                                                                       'bereits '
                                                                                                                       'einen '
                                                                                                                       'Wiederherstellungspunkt '
                                                                                                                       'aus '
                                                                                                                       'den '
                                                                                                                       'letzten '
                                                                                                                       '{minutes} '
                                                                                                                       'Minuten; '
                                                                                                                       'Windows '
                                                                                                                       'erlaubt '
                                                                                                                       'standardmäßig '
                                                                                                                       'einen '
                                                                                                                       'pro '
                                                                                                                       '24 '
                                                                                                                       'Stunden.',
                                                                                                                 'es': 'Ya '
                                                                                                                       'existe '
                                                                                                                       'un '
                                                                                                                       'punto '
                                                                                                                       'de '
                                                                                                                       'restauración '
                                                                                                                       'de '
                                                                                                                       'hace '
                                                                                                                       '{minutes} '
                                                                                                                       'minutos; '
                                                                                                                       'Windows '
                                                                                                                       'permite '
                                                                                                                       'uno '
                                                                                                                       'cada '
                                                                                                                       '24 '
                                                                                                                       'horas '
                                                                                                                       'de '
                                                                                                                       'forma '
                                                                                                                       'predeterminada.',
                                                                                                                 'fr': 'Un '
                                                                                                                       'point '
                                                                                                                       'de '
                                                                                                                       'restauration '
                                                                                                                       'créé '
                                                                                                                       'il '
                                                                                                                       'y '
                                                                                                                       'a '
                                                                                                                       '{minutes} '
                                                                                                                       'minutes '
                                                                                                                       'existe '
                                                                                                                       'déjà '
                                                                                                                       '; '
                                                                                                                       'Windows '
                                                                                                                       "n'en "
                                                                                                                       'autorise '
                                                                                                                       "qu'un "
                                                                                                                       'toutes '
                                                                                                                       'les '
                                                                                                                       '24 '
                                                                                                                       'heures '
                                                                                                                       'par '
                                                                                                                       'défaut.',
                                                                                                                 'it': 'Esiste '
                                                                                                                       'già '
                                                                                                                       'un '
                                                                                                                       'punto '
                                                                                                                       'di '
                                                                                                                       'ripristino '
                                                                                                                       'di '
                                                                                                                       '{minutes} '
                                                                                                                       'minuti '
                                                                                                                       'fa; '
                                                                                                                       'per '
                                                                                                                       'impostazione '
                                                                                                                       'predefinita '
                                                                                                                       'Windows '
                                                                                                                       'ne '
                                                                                                                       'consente '
                                                                                                                       'uno '
                                                                                                                       'ogni '
                                                                                                                       '24 '
                                                                                                                       'ore.',
                                                                                                                 'ja': '{minutes} '
                                                                                                                       '分前の復元ポイントが既にあります。Windows '
                                                                                                                       'は既定で '
                                                                                                                       '24 '
                                                                                                                       '時間に '
                                                                                                                       '1 '
                                                                                                                       'つしか作成できません。',
                                                                                                                 'ko': '{minutes}분 '
                                                                                                                       '전에 '
                                                                                                                       '만든 '
                                                                                                                       '복원 '
                                                                                                                       '지점이 '
                                                                                                                       '이미 '
                                                                                                                       '있습니다. '
                                                                                                                       'Windows는 '
                                                                                                                       '기본적으로 '
                                                                                                                       '24시간에 '
                                                                                                                       '하나만 '
                                                                                                                       '허용합니다.',
                                                                                                                 'pl': 'Punkt '
                                                                                                                       'przywracania '
                                                                                                                       'sprzed '
                                                                                                                       '{minutes} '
                                                                                                                       'min '
                                                                                                                       'już '
                                                                                                                       'istnieje; '
                                                                                                                       'domyślnie '
                                                                                                                       'system '
                                                                                                                       'Windows '
                                                                                                                       'zezwala '
                                                                                                                       'na '
                                                                                                                       'jeden '
                                                                                                                       'na '
                                                                                                                       '24 '
                                                                                                                       'godziny.',
                                                                                                                 'pt': 'Já '
                                                                                                                       'existe '
                                                                                                                       'um '
                                                                                                                       'ponto '
                                                                                                                       'de '
                                                                                                                       'restauração '
                                                                                                                       'de '
                                                                                                                       '{minutes} '
                                                                                                                       'minutos '
                                                                                                                       'atrás; '
                                                                                                                       'o '
                                                                                                                       'Windows '
                                                                                                                       'permite '
                                                                                                                       'um '
                                                                                                                       'a '
                                                                                                                       'cada '
                                                                                                                       '24 '
                                                                                                                       'horas '
                                                                                                                       'por '
                                                                                                                       'padrão.',
                                                                                                                 'ru': 'Точка '
                                                                                                                       'восстановления, '
                                                                                                                       'созданная '
                                                                                                                       '{minutes} '
                                                                                                                       'мин. '
                                                                                                                       'назад, '
                                                                                                                       'уже '
                                                                                                                       'существует; '
                                                                                                                       'по '
                                                                                                                       'умолчанию '
                                                                                                                       'Windows '
                                                                                                                       'разрешает '
                                                                                                                       'одну '
                                                                                                                       'в '
                                                                                                                       '24 '
                                                                                                                       'часа.',
                                                                                                                 'tr': 'Son '
                                                                                                                       '{minutes} '
                                                                                                                       'dakikada '
                                                                                                                       'oluşturulmuş '
                                                                                                                       'bir '
                                                                                                                       'geri '
                                                                                                                       'yükleme '
                                                                                                                       'noktası '
                                                                                                                       'zaten '
                                                                                                                       'var; '
                                                                                                                       'Windows '
                                                                                                                       'varsayılan '
                                                                                                                       'olarak '
                                                                                                                       '24 '
                                                                                                                       'saatte '
                                                                                                                       'bir '
                                                                                                                       'tane '
                                                                                                                       'oluşturmaya '
                                                                                                                       'izin '
                                                                                                                       'verir.',
                                                                                                                 'zh': '已存在 '
                                                                                                                       '{minutes} '
                                                                                                                       '分钟前创建的还原点；Windows '
                                                                                                                       '默认每 '
                                                                                                                       '24 '
                                                                                                                       '小时只允许创建一个。'},
 'Another task is still running, please wait.': {'de': 'Eine andere Aufgabe läuft noch, bitte warten.',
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
 'Application install': {'de': 'Anwendungsinstallation',
                         'es': 'Instalación de aplicación',
                         'fr': "Installation d'application",
                         'it': 'Installazione di applicazione',
                         'ja': 'アプリのインストール',
                         'ko': '응용 프로그램 설치',
                         'pl': 'Instalacja aplikacji',
                         'pt': 'Instalação de aplicativo',
                         'ru': 'Установка приложения',
                         'tr': 'Uygulama kurulumu',
                         'zh': '应用程序安装'},
 'Application uninstall': {'de': 'Anwendungsdeinstallation',
                           'es': 'Desinstalación de aplicación',
                           'fr': "Désinstallation d'application",
                           'it': 'Disinstallazione di applicazione',
                           'ja': 'アプリのアンインストール',
                           'ko': '응용 프로그램 제거',
                           'pl': 'Odinstalowanie aplikacji',
                           'pt': 'Desinstalação de aplicativo',
                           'ru': 'Удаление приложения',
                           'tr': 'Uygulama kaldırma',
                           'zh': '应用程序卸载'},
 'Asking Windows for the restore points, this may take a moment.': {'de': 'Wiederherstellungspunkte werden von '
                                                                          'Windows abgefragt, das kann einen Moment '
                                                                          'dauern.',
                                                                    'es': 'Pidiendo los puntos de restauración a '
                                                                          'Windows; puede tardar un momento.',
                                                                    'fr': 'Demande des points de restauration à '
                                                                          'Windows, cela peut prendre un moment.',
                                                                    'it': 'Richiesta dei punti di ripristino a '
                                                                          'Windows, può richiedere un momento.',
                                                                    'ja': 'Windows から復元ポイントを取得しています。しばらくかかる場合があります。',
                                                                    'ko': 'Windows에서 복원 지점을 가져오는 중입니다. 잠시 걸릴 수 있습니다.',
                                                                    'pl': 'Pobieranie punktów przywracania z systemu '
                                                                          'Windows, może to chwilę potrwać.',
                                                                    'pt': 'Pedindo os pontos de restauração ao '
                                                                          'Windows; isso pode levar um momento.',
                                                                    'ru': 'Запрашиваем точки восстановления у '
                                                                          'Windows, это может занять некоторое '
                                                                          'время.',
                                                                    'tr': "Geri yükleme noktaları Windows'tan "
                                                                          'isteniyor, bu biraz sürebilir.',
                                                                    'zh': '正在向 Windows 请求还原点，可能需要一点时间。'},
 'Cancelled operation': {'de': 'Abgebrochener Vorgang',
                         'es': 'Operación cancelada',
                         'fr': 'Opération annulée',
                         'it': 'Operazione annullata',
                         'ja': 'キャンセルされた操作',
                         'ko': '취소된 작업',
                         'pl': 'Anulowana operacja',
                         'pt': 'Operação cancelada',
                         'ru': 'Отменённая операция',
                         'tr': 'İptal edilen işlem',
                         'zh': '已取消的操作'},
 'Click «Refresh» to list the restore points of this PC.': {'de': 'Klicke auf «Aktualisieren», um die '
                                                                  'Wiederherstellungspunkte dieses PCs aufzulisten.',
                                                            'es': 'Haz clic en «Actualizar» para listar los puntos '
                                                                  'de restauración de este equipo.',
                                                            'fr': 'Cliquez sur «Actualiser» pour lister les points '
                                                                  'de restauration de ce PC.',
                                                            'it': 'Fai clic su «Aggiorna» per elencare i punti di '
                                                                  'ripristino di questo PC.',
                                                            'ja': '«更新» をクリックすると、この PC の復元ポイントを一覧表示します。',
                                                            'ko': '«새로 고침»을 눌러 이 PC의 복원 지점을 표시하세요.',
                                                            'pl': 'Kliknij «Odśwież», aby wyświetlić punkty '
                                                                  'przywracania tego komputera.',
                                                            'pt': 'Clique em «Atualizar» para listar os pontos de '
                                                                  'restauração deste PC.',
                                                            'ru': 'Нажмите «Обновить», чтобы показать точки '
                                                                  'восстановления этого ПК.',
                                                            'tr': 'Bu bilgisayarın geri yükleme noktalarını '
                                                                  'listelemek için «Yenile»ye tıkla.',
                                                            'zh': '点击«刷新»列出此电脑的还原点。'},
 'Could not create a restore point: {error}': {'de': 'Wiederherstellungspunkt konnte nicht erstellt werden: {error}',
                                               'es': 'No se pudo crear el punto de restauración: {error}',
                                               'fr': 'Impossible de créer un point de restauration : {error}',
                                               'it': 'Impossibile creare il punto di ripristino: {error}',
                                               'ja': '復元ポイントを作成できませんでした: {error}',
                                               'ko': '복원 지점을 만들 수 없습니다: {error}',
                                               'pl': 'Nie można utworzyć punktu przywracania: {error}',
                                               'pt': 'Não foi possível criar o ponto de restauração: {error}',
                                               'ru': 'Не удалось создать точку восстановления: {error}',
                                               'tr': 'Geri yükleme noktası oluşturulamadı: {error}',
                                               'zh': '无法创建还原点：{error}'},
 "Couldn't create it": {'de': 'Erstellen fehlgeschlagen',
                        'es': 'No se pudo crear',
                        'fr': 'Création impossible',
                        'it': 'Creazione non riuscita',
                        'ja': '作成できませんでした',
                        'ko': '만들지 못했습니다',
                        'pl': 'Nie udało się utworzyć',
                        'pt': 'Não foi possível criar',
                        'ru': 'Не удалось создать',
                        'tr': 'Oluşturulamadı',
                        'zh': '创建失败'},
 "Couldn't load": {'de': 'Laden fehlgeschlagen',
                   'es': 'No se pudo cargar',
                   'fr': 'Chargement impossible',
                   'it': 'Caricamento non riuscito',
                   'ja': '読み込めませんでした',
                   'ko': '불러오지 못했습니다',
                   'pl': 'Nie udało się wczytać',
                   'pt': 'Não foi possível carregar',
                   'ru': 'Не удалось загрузить',
                   'tr': 'Yüklenemedi',
                   'zh': '加载失败'},
 "Couldn't read the restore points: {error}": {'de': 'Wiederherstellungspunkte konnten nicht gelesen werden: {error}',
                                               'es': 'No se pudieron leer los puntos de restauración: {error}',
                                               'fr': 'Impossible de lire les points de restauration : {error}',
                                               'it': 'Impossibile leggere i punti di ripristino: {error}',
                                               'ja': '復元ポイントを読み取れませんでした: {error}',
                                               'ko': '복원 지점을 읽을 수 없습니다: {error}',
                                               'pl': 'Nie można odczytać punktów przywracania: {error}',
                                               'pt': 'Não foi possível ler os pontos de restauração: {error}',
                                               'ru': 'Не удалось прочитать точки восстановления: {error}',
                                               'tr': 'Geri yükleme noktaları okunamadı: {error}',
                                               'zh': '无法读取还原点：{error}'},
 'Create a restore point now?\n\nWindows may take a minute. Your files are not changed.': {'de': 'Jetzt einen '
                                                                                                 'Wiederherstellungspunkt '
                                                                                                 'erstellen?\n'
                                                                                                 '\n'
                                                                                                 'Windows braucht '
                                                                                                 'eventuell eine '
                                                                                                 'Minute. Deine '
                                                                                                 'Dateien werden '
                                                                                                 'nicht verändert.',
                                                                                           'es': '¿Crear un punto de '
                                                                                                 'restauración '
                                                                                                 'ahora?\n'
                                                                                                 '\n'
                                                                                                 'Windows puede '
                                                                                                 'tardar un minuto. '
                                                                                                 'Tus archivos no se '
                                                                                                 'modifican.',
                                                                                           'fr': 'Créer un point de '
                                                                                                 'restauration '
                                                                                                 'maintenant ?\n'
                                                                                                 '\n'
                                                                                                 'Windows peut '
                                                                                                 'prendre une '
                                                                                                 'minute. Vos '
                                                                                                 'fichiers ne sont '
                                                                                                 'pas modifiés.',
                                                                                           'it': 'Creare ora un '
                                                                                                 'punto di '
                                                                                                 'ripristino?\n'
                                                                                                 '\n'
                                                                                                 'Windows potrebbe '
                                                                                                 'impiegare un '
                                                                                                 'minuto. I tuoi '
                                                                                                 'file non vengono '
                                                                                                 'modificati.',
                                                                                           'ja': '今すぐ復元ポイントを作成しますか?\n'
                                                                                                 '\n'
                                                                                                 'Windows の処理に 1 '
                                                                                                 '分ほどかかる場合があります。ファイルは変更されません。',
                                                                                           'ko': '지금 복원 지점을 만들까요?\n'
                                                                                                 '\n'
                                                                                                 'Windows에서 1분 정도 걸릴 '
                                                                                                 '수 있습니다. 파일은 변경되지 '
                                                                                                 '않습니다.',
                                                                                           'pl': 'Utworzyć teraz '
                                                                                                 'punkt '
                                                                                                 'przywracania?\n'
                                                                                                 '\n'
                                                                                                 'System Windows '
                                                                                                 'może potrzebować '
                                                                                                 'minuty. Twoje '
                                                                                                 'pliki nie są '
                                                                                                 'zmieniane.',
                                                                                           'pt': 'Criar um ponto de '
                                                                                                 'restauração '
                                                                                                 'agora?\n'
                                                                                                 '\n'
                                                                                                 'O Windows pode '
                                                                                                 'levar um minuto. '
                                                                                                 'Seus arquivos não '
                                                                                                 'são alterados.',
                                                                                           'ru': 'Создать точку '
                                                                                                 'восстановления '
                                                                                                 'сейчас?\n'
                                                                                                 '\n'
                                                                                                 'Windows может '
                                                                                                 'потребоваться '
                                                                                                 'минута. Ваши файлы '
                                                                                                 'не изменяются.',
                                                                                           'tr': 'Şimdi bir geri '
                                                                                                 'yükleme noktası '
                                                                                                 'oluşturulsun mu?\n'
                                                                                                 '\n'
                                                                                                 'Windows bir dakika '
                                                                                                 'sürebilir. '
                                                                                                 'Dosyalarına '
                                                                                                 'dokunulmaz.',
                                                                                           'zh': '现在创建还原点吗？\n'
                                                                                                 '\n'
                                                                                                 'Windows '
                                                                                                 '可能需要一分钟。你的文件不会被更改。'},
 'Create restore point': {'de': 'Wiederherstellungspunkt erstellen',
                          'es': 'Crear punto de restauración',
                          'fr': 'Créer un point de restauration',
                          'it': 'Crea punto di ripristino',
                          'ja': '復元ポイントを作成',
                          'ko': '복원 지점 만들기',
                          'pl': 'Utwórz punkt przywracania',
                          'pt': 'Criar ponto de restauração',
                          'ru': 'Создать точку восстановления',
                          'tr': 'Geri yükleme noktası oluştur',
                          'zh': '创建还原点'},
 'Creating a restore point': {'de': 'Das Erstellen eines Wiederherstellungspunkts',
                              'es': 'Crear un punto de restauración',
                              'fr': "La création d'un point de restauration",
                              'it': 'La creazione di un punto di ripristino',
                              'ja': '復元ポイントの作成',
                              'ko': '복원 지점 만들기',
                              'pl': 'Tworzenie punktu przywracania',
                              'pt': 'Criar um ponto de restauração',
                              'ru': 'Создание точки восстановления',
                              'tr': 'Geri yükleme noktası oluşturma',
                              'zh': '创建还原点'},
 'Creating restore point…': {'de': 'Wiederherstellungspunkt wird erstellt…',
                             'es': 'Creando punto de restauración…',
                             'fr': 'Création du point de restauration…',
                             'it': 'Creazione del punto di ripristino…',
                             'ja': '復元ポイントを作成中…',
                             'ko': '복원 지점을 만드는 중…',
                             'pl': 'Tworzenie punktu przywracania…',
                             'pt': 'Criando ponto de restauração…',
                             'ru': 'Создание точки восстановления…',
                             'tr': 'Geri yükleme noktası oluşturuluyor…',
                             'zh': '正在创建还原点…'},
 'Device driver install': {'de': 'Gerätetreiberinstallation',
                           'es': 'Instalación de controlador',
                           'fr': 'Installation de pilote',
                           'it': 'Installazione driver',
                           'ja': 'デバイス ドライバーのインストール',
                           'ko': '장치 드라이버 설치',
                           'pl': 'Instalacja sterownika',
                           'pt': 'Instalação de driver',
                           'ru': 'Установка драйвера',
                           'tr': 'Aygıt sürücüsü kurulumu',
                           'zh': '设备驱动程序安装'},
 'Listing restore points': {'de': 'Das Auflisten von Wiederherstellungspunkten',
                            'es': 'Listar los puntos de restauración',
                            'fr': 'Le listage des points de restauration',
                            'it': "L'elenco dei punti di ripristino",
                            'ja': '復元ポイントの一覧表示',
                            'ko': '복원 지점 나열',
                            'pl': 'Wyświetlanie punktów przywracania',
                            'pt': 'Listar os pontos de restauração',
                            'ru': 'Просмотр точек восстановления',
                            'tr': 'Geri yükleme noktalarını listelemek',
                            'zh': '列出还原点'},
 'Listing restore points requires administrator rights. Click «Refresh» to restart the app as administrator.': {'de': 'Das '
                                                                                                                      'Auflisten '
                                                                                                                      'von '
                                                                                                                      'Wiederherstellungspunkten '
                                                                                                                      'erfordert '
                                                                                                                      'Administratorrechte. '
                                                                                                                      'Klicke '
                                                                                                                      'auf '
                                                                                                                      '«Aktualisieren», '
                                                                                                                      'um '
                                                                                                                      'die '
                                                                                                                      'App '
                                                                                                                      'als '
                                                                                                                      'Administrator '
                                                                                                                      'neu '
                                                                                                                      'zu '
                                                                                                                      'starten.',
                                                                                                                'es': 'Listar '
                                                                                                                      'los '
                                                                                                                      'puntos '
                                                                                                                      'de '
                                                                                                                      'restauración '
                                                                                                                      'requiere '
                                                                                                                      'permisos '
                                                                                                                      'de '
                                                                                                                      'administrador. '
                                                                                                                      'Haz '
                                                                                                                      'clic '
                                                                                                                      'en '
                                                                                                                      '«Actualizar» '
                                                                                                                      'para '
                                                                                                                      'reiniciar '
                                                                                                                      'la '
                                                                                                                      'aplicación '
                                                                                                                      'como '
                                                                                                                      'administrador.',
                                                                                                                'fr': 'Le '
                                                                                                                      'listage '
                                                                                                                      'des '
                                                                                                                      'points '
                                                                                                                      'de '
                                                                                                                      'restauration '
                                                                                                                      'nécessite '
                                                                                                                      'des '
                                                                                                                      'droits '
                                                                                                                      "d'administrateur. "
                                                                                                                      'Cliquez '
                                                                                                                      'sur '
                                                                                                                      '«Actualiser» '
                                                                                                                      'pour '
                                                                                                                      'redémarrer '
                                                                                                                      "l'application "
                                                                                                                      'en '
                                                                                                                      'tant '
                                                                                                                      "qu'administrateur.",
                                                                                                                'it': "L'elenco "
                                                                                                                      'dei '
                                                                                                                      'punti '
                                                                                                                      'di '
                                                                                                                      'ripristino '
                                                                                                                      'richiede '
                                                                                                                      'i '
                                                                                                                      'diritti '
                                                                                                                      'di '
                                                                                                                      'amministratore. '
                                                                                                                      'Fai '
                                                                                                                      'clic '
                                                                                                                      'su '
                                                                                                                      '«Aggiorna» '
                                                                                                                      'per '
                                                                                                                      'riavviare '
                                                                                                                      "l'app "
                                                                                                                      'come '
                                                                                                                      'amministratore.',
                                                                                                                'ja': '復元ポイントの一覧表示には管理者権限が必要です。«更新» '
                                                                                                                      'をクリックすると、アプリを管理者として再起動します。',
                                                                                                                'ko': '복원 '
                                                                                                                      '지점을 '
                                                                                                                      '나열하려면 '
                                                                                                                      '관리자 '
                                                                                                                      '권한이 '
                                                                                                                      '필요합니다. '
                                                                                                                      '«새로 '
                                                                                                                      '고침»을 '
                                                                                                                      '누르면 '
                                                                                                                      '앱이 '
                                                                                                                      '관리자 '
                                                                                                                      '권한으로 '
                                                                                                                      '다시 '
                                                                                                                      '시작됩니다.',
                                                                                                                'pl': 'Wyświetlanie '
                                                                                                                      'punktów '
                                                                                                                      'przywracania '
                                                                                                                      'wymaga '
                                                                                                                      'uprawnień '
                                                                                                                      'administratora. '
                                                                                                                      'Kliknij '
                                                                                                                      '«Odśwież», '
                                                                                                                      'aby '
                                                                                                                      'uruchomić '
                                                                                                                      'aplikację '
                                                                                                                      'ponownie '
                                                                                                                      'jako '
                                                                                                                      'administrator.',
                                                                                                                'pt': 'Listar '
                                                                                                                      'os '
                                                                                                                      'pontos '
                                                                                                                      'de '
                                                                                                                      'restauração '
                                                                                                                      'exige '
                                                                                                                      'direitos '
                                                                                                                      'de '
                                                                                                                      'administrador. '
                                                                                                                      'Clique '
                                                                                                                      'em '
                                                                                                                      '«Atualizar» '
                                                                                                                      'para '
                                                                                                                      'reiniciar '
                                                                                                                      'o '
                                                                                                                      'aplicativo '
                                                                                                                      'como '
                                                                                                                      'administrador.',
                                                                                                                'ru': 'Для '
                                                                                                                      'просмотра '
                                                                                                                      'точек '
                                                                                                                      'восстановления '
                                                                                                                      'нужны '
                                                                                                                      'права '
                                                                                                                      'администратора. '
                                                                                                                      'Нажмите '
                                                                                                                      '«Обновить», '
                                                                                                                      'чтобы '
                                                                                                                      'перезапустить '
                                                                                                                      'приложение '
                                                                                                                      'от '
                                                                                                                      'имени '
                                                                                                                      'администратора.',
                                                                                                                'tr': 'Geri '
                                                                                                                      'yükleme '
                                                                                                                      'noktalarını '
                                                                                                                      'listelemek '
                                                                                                                      'yönetici '
                                                                                                                      'hakları '
                                                                                                                      'gerektirir. '
                                                                                                                      'Uygulamayı '
                                                                                                                      'yönetici '
                                                                                                                      'olarak '
                                                                                                                      'yeniden '
                                                                                                                      'başlatmak '
                                                                                                                      'için '
                                                                                                                      '«Yenile»ye '
                                                                                                                      'tıkla.',
                                                                                                                'zh': '列出还原点需要管理员权限。点击«刷新»以管理员身份重新启动应用。'},
 'Loading…': {'de': 'Wird geladen…',
              'es': 'Cargando…',
              'fr': 'Chargement…',
              'it': 'Caricamento…',
              'ja': '読み込み中…',
              'ko': '불러오는 중…',
              'pl': 'Wczytywanie…',
              'pt': 'Carregando…',
              'ru': 'Загрузка…',
              'tr': 'Yükleniyor…',
              'zh': '正在加载…'},
 'Modify settings': {'de': 'Einstellungen ändern',
                     'es': 'Modificación de configuración',
                     'fr': 'Modification des paramètres',
                     'it': 'Modifica impostazioni',
                     'ja': '設定の変更',
                     'ko': '설정 변경',
                     'pl': 'Zmiana ustawień',
                     'pt': 'Modificação de configurações',
                     'ru': 'Изменение параметров',
                     'tr': 'Ayar değişikliği',
                     'zh': '修改设置'},
 'Newest: {date}': {'de': 'Neuester: {date}',
                    'es': 'Más reciente: {date}',
                    'fr': 'Plus récent : {date}',
                    'it': 'Più recente: {date}',
                    'ja': '最新: {date}',
                    'ko': '최신: {date}',
                    'pl': 'Najnowszy: {date}',
                    'pt': 'Mais recente: {date}',
                    'ru': 'Последняя: {date}',
                    'tr': 'En yeni: {date}',
                    'zh': '最新：{date}'},
 'No restore points': {'de': 'Keine Wiederherstellungspunkte',
                       'es': 'Sin puntos de restauración',
                       'fr': 'Aucun point de restauration',
                       'it': 'Nessun punto di ripristino',
                       'ja': '復元ポイントなし',
                       'ko': '복원 지점 없음',
                       'pl': 'Brak punktów przywracania',
                       'pt': 'Nenhum ponto de restauração',
                       'ru': 'Нет точек восстановления',
                       'tr': 'Geri yükleme noktası yok',
                       'zh': '没有还原点'},
 'No restore points found. System Protection may be turned off: click «Open System Protection», pick the system drive, press Configure and turn it on.': {'de': 'Keine '
                                                                                                                                                                'Wiederherstellungspunkte '
                                                                                                                                                                'gefunden. '
                                                                                                                                                                'Der '
                                                                                                                                                                'Computerschutz '
                                                                                                                                                                'ist '
                                                                                                                                                                'möglicherweise '
                                                                                                                                                                'ausgeschaltet: '
                                                                                                                                                                'Klicke '
                                                                                                                                                                'auf '
                                                                                                                                                                '«Computerschutz '
                                                                                                                                                                'öffnen», '
                                                                                                                                                                'wähle '
                                                                                                                                                                'das '
                                                                                                                                                                'Systemlaufwerk, '
                                                                                                                                                                'klicke '
                                                                                                                                                                'auf '
                                                                                                                                                                'Konfigurieren '
                                                                                                                                                                'und '
                                                                                                                                                                'schalte '
                                                                                                                                                                'ihn '
                                                                                                                                                                'ein.',
                                                                                                                                                          'es': 'No '
                                                                                                                                                                'se '
                                                                                                                                                                'encontraron '
                                                                                                                                                                'puntos '
                                                                                                                                                                'de '
                                                                                                                                                                'restauración. '
                                                                                                                                                                'Es '
                                                                                                                                                                'posible '
                                                                                                                                                                'que '
                                                                                                                                                                'la '
                                                                                                                                                                'protección '
                                                                                                                                                                'del '
                                                                                                                                                                'sistema '
                                                                                                                                                                'esté '
                                                                                                                                                                'desactivada: '
                                                                                                                                                                'haz '
                                                                                                                                                                'clic '
                                                                                                                                                                'en '
                                                                                                                                                                '«Abrir '
                                                                                                                                                                'Protección '
                                                                                                                                                                'del '
                                                                                                                                                                'sistema», '
                                                                                                                                                                'elige '
                                                                                                                                                                'la '
                                                                                                                                                                'unidad '
                                                                                                                                                                'del '
                                                                                                                                                                'sistema, '
                                                                                                                                                                'pulsa '
                                                                                                                                                                'Configurar '
                                                                                                                                                                'y '
                                                                                                                                                                'actívala.',
                                                                                                                                                          'fr': 'Aucun '
                                                                                                                                                                'point '
                                                                                                                                                                'de '
                                                                                                                                                                'restauration '
                                                                                                                                                                'trouvé. '
                                                                                                                                                                'La '
                                                                                                                                                                'protection '
                                                                                                                                                                'du '
                                                                                                                                                                'système '
                                                                                                                                                                'est '
                                                                                                                                                                'peut-être '
                                                                                                                                                                'désactivée '
                                                                                                                                                                ': '
                                                                                                                                                                'cliquez '
                                                                                                                                                                'sur '
                                                                                                                                                                '«Ouvrir '
                                                                                                                                                                'la '
                                                                                                                                                                'protection '
                                                                                                                                                                'du '
                                                                                                                                                                'système», '
                                                                                                                                                                'choisissez '
                                                                                                                                                                'le '
                                                                                                                                                                'lecteur '
                                                                                                                                                                'système, '
                                                                                                                                                                'appuyez '
                                                                                                                                                                'sur '
                                                                                                                                                                'Configurer '
                                                                                                                                                                'et '
                                                                                                                                                                'activez-la.',
                                                                                                                                                          'it': 'Nessun '
                                                                                                                                                                'punto '
                                                                                                                                                                'di '
                                                                                                                                                                'ripristino '
                                                                                                                                                                'trovato. '
                                                                                                                                                                'La '
                                                                                                                                                                'protezione '
                                                                                                                                                                'del '
                                                                                                                                                                'sistema '
                                                                                                                                                                'potrebbe '
                                                                                                                                                                'essere '
                                                                                                                                                                'disattivata: '
                                                                                                                                                                'fai '
                                                                                                                                                                'clic '
                                                                                                                                                                'su '
                                                                                                                                                                '«Apri '
                                                                                                                                                                'Protezione '
                                                                                                                                                                'sistema», '
                                                                                                                                                                'scegli '
                                                                                                                                                                "l'unità "
                                                                                                                                                                'di '
                                                                                                                                                                'sistema, '
                                                                                                                                                                'premi '
                                                                                                                                                                'Configura '
                                                                                                                                                                'e '
                                                                                                                                                                'attivala.',
                                                                                                                                                          'ja': '復元ポイントが見つかりません。システムの保護がオフの可能性があります。«システムの保護を開く» '
                                                                                                                                                                'をクリックし、システム '
                                                                                                                                                                'ドライブを選んで '
                                                                                                                                                                '[構成] '
                                                                                                                                                                'を押し、オンにしてください。',
                                                                                                                                                          'ko': '복원 '
                                                                                                                                                                '지점을 '
                                                                                                                                                                '찾을 '
                                                                                                                                                                '수 '
                                                                                                                                                                '없습니다. '
                                                                                                                                                                '시스템 '
                                                                                                                                                                '보호가 '
                                                                                                                                                                '꺼져 '
                                                                                                                                                                '있을 '
                                                                                                                                                                '수 '
                                                                                                                                                                '있습니다. '
                                                                                                                                                                '«시스템 '
                                                                                                                                                                '보호 '
                                                                                                                                                                '열기»를 '
                                                                                                                                                                '눌러 '
                                                                                                                                                                '시스템 '
                                                                                                                                                                '드라이브를 '
                                                                                                                                                                '선택하고 '
                                                                                                                                                                '구성을 '
                                                                                                                                                                '눌러 '
                                                                                                                                                                '켜세요.',
                                                                                                                                                          'pl': 'Nie '
                                                                                                                                                                'znaleziono '
                                                                                                                                                                'punktów '
                                                                                                                                                                'przywracania. '
                                                                                                                                                                'Ochrona '
                                                                                                                                                                'systemu '
                                                                                                                                                                'może '
                                                                                                                                                                'być '
                                                                                                                                                                'wyłączona: '
                                                                                                                                                                'kliknij '
                                                                                                                                                                '«Otwórz '
                                                                                                                                                                'ochronę '
                                                                                                                                                                'systemu», '
                                                                                                                                                                'wybierz '
                                                                                                                                                                'dysk '
                                                                                                                                                                'systemowy, '
                                                                                                                                                                'naciśnij '
                                                                                                                                                                'Konfiguruj '
                                                                                                                                                                'i '
                                                                                                                                                                'włącz '
                                                                                                                                                                'ją.',
                                                                                                                                                          'pt': 'Nenhum '
                                                                                                                                                                'ponto '
                                                                                                                                                                'de '
                                                                                                                                                                'restauração '
                                                                                                                                                                'encontrado. '
                                                                                                                                                                'A '
                                                                                                                                                                'Proteção '
                                                                                                                                                                'do '
                                                                                                                                                                'Sistema '
                                                                                                                                                                'pode '
                                                                                                                                                                'estar '
                                                                                                                                                                'desativada: '
                                                                                                                                                                'clique '
                                                                                                                                                                'em '
                                                                                                                                                                '«Abrir '
                                                                                                                                                                'Proteção '
                                                                                                                                                                'do '
                                                                                                                                                                'Sistema», '
                                                                                                                                                                'escolha '
                                                                                                                                                                'a '
                                                                                                                                                                'unidade '
                                                                                                                                                                'do '
                                                                                                                                                                'sistema, '
                                                                                                                                                                'pressione '
                                                                                                                                                                'Configurar '
                                                                                                                                                                'e '
                                                                                                                                                                'ative-a.',
                                                                                                                                                          'ru': 'Точки '
                                                                                                                                                                'восстановления '
                                                                                                                                                                'не '
                                                                                                                                                                'найдены. '
                                                                                                                                                                'Возможно, '
                                                                                                                                                                'защита '
                                                                                                                                                                'системы '
                                                                                                                                                                'отключена: '
                                                                                                                                                                'нажмите '
                                                                                                                                                                '«Открыть '
                                                                                                                                                                'защиту '
                                                                                                                                                                'системы», '
                                                                                                                                                                'выберите '
                                                                                                                                                                'системный '
                                                                                                                                                                'диск, '
                                                                                                                                                                'нажмите '
                                                                                                                                                                '«Настроить» '
                                                                                                                                                                'и '
                                                                                                                                                                'включите '
                                                                                                                                                                'её.',
                                                                                                                                                          'tr': 'Geri '
                                                                                                                                                                'yükleme '
                                                                                                                                                                'noktası '
                                                                                                                                                                'bulunamadı. '
                                                                                                                                                                'Sistem '
                                                                                                                                                                'Koruması '
                                                                                                                                                                'kapalı '
                                                                                                                                                                'olabilir: '
                                                                                                                                                                '«Sistem '
                                                                                                                                                                'Korumasını '
                                                                                                                                                                'Aç»a '
                                                                                                                                                                'tıkla, '
                                                                                                                                                                'sistem '
                                                                                                                                                                'sürücüsünü '
                                                                                                                                                                'seç, '
                                                                                                                                                                "Yapılandır'a "
                                                                                                                                                                'bas '
                                                                                                                                                                've '
                                                                                                                                                                'aç.',
                                                                                                                                                          'zh': '未找到还原点。系统保护可能已关闭：点击«打开系统保护»，选择系统驱动器，点击“配置”并将其打开。'},
 'Not loaded yet': {'de': 'Noch nicht geladen',
                    'es': 'Aún sin cargar',
                    'fr': 'Pas encore chargé',
                    'it': 'Non ancora caricato',
                    'ja': 'まだ読み込んでいません',
                    'ko': '아직 불러오지 않음',
                    'pl': 'Jeszcze nie wczytano',
                    'pt': 'Ainda não carregado',
                    'ru': 'Ещё не загружено',
                    'tr': 'Henüz yüklenmedi',
                    'zh': '尚未加载'},
 'Nothing new was created': {'de': 'Es wurde nichts Neues erstellt',
                             'es': 'No se creó nada nuevo',
                             'fr': "Rien de nouveau n'a été créé",
                             'it': 'Non è stato creato nulla di nuovo',
                             'ja': '新しいものは作成されませんでした',
                             'ko': '새로 만든 항목이 없습니다',
                             'pl': 'Nic nowego nie utworzono',
                             'pt': 'Nada novo foi criado',
                             'ru': 'Ничего нового не создано',
                             'tr': 'Yeni bir şey oluşturulmadı',
                             'zh': '未创建新的还原点'},
 'Open System Protection': {'de': 'Computerschutz öffnen',
                            'es': 'Abrir Protección del sistema',
                            'fr': 'Ouvrir la protection du système',
                            'it': 'Apri Protezione sistema',
                            'ja': 'システムの保護を開く',
                            'ko': '시스템 보호 열기',
                            'pl': 'Otwórz ochronę systemu',
                            'pt': 'Abrir Proteção do Sistema',
                            'ru': 'Открыть защиту системы',
                            'tr': 'Sistem Korumasını Aç',
                            'zh': '打开系统保护'},
 'Opening System Protection…': {'de': 'Computerschutz wird geöffnet…',
                                'es': 'Abriendo Protección del sistema…',
                                'fr': 'Ouverture de la protection du système…',
                                'it': 'Apertura di Protezione sistema…',
                                'ja': 'システムの保護を開いています…',
                                'ko': '시스템 보호를 여는 중…',
                                'pl': 'Otwieranie ochrony systemu…',
                                'pt': 'Abrindo Proteção do Sistema…',
                                'ru': 'Открываем защиту системы…',
                                'tr': 'Sistem Koruması açılıyor…',
                                'zh': '正在打开系统保护…'},
 'Refresh': {'de': 'Aktualisieren',
             'es': 'Actualizar',
             'fr': 'Actualiser',
             'it': 'Aggiorna',
             'ja': '更新',
             'ko': '새로 고침',
             'pl': 'Odśwież',
             'pt': 'Atualizar',
             'ru': 'Обновить',
             'tr': 'Yenile',
             'zh': '刷新'},
 'Restore': {'de': 'Wiederherstellen',
             'es': 'Restaurar',
             'fr': 'Restauration',
             'it': 'Ripristino',
             'ja': '復元',
             'ko': '복원',
             'pl': 'Przywracanie',
             'pt': 'Restaurar',
             'ru': 'Точки отката',
             'tr': 'Geri yükle',
             'zh': '还原'},
 'Restore point': {'de': 'Wiederherstellungspunkt',
                   'es': 'Punto de restauración',
                   'fr': 'Point de restauration',
                   'it': 'Punto di ripristino',
                   'ja': '復元ポイント',
                   'ko': '복원 지점',
                   'pl': 'Punkt przywracania',
                   'pt': 'Ponto de restauração',
                   'ru': 'Точка восстановления',
                   'tr': 'Geri yükleme noktası',
                   'zh': '还原点'},
 'Restore point created: {name}': {'de': 'Wiederherstellungspunkt erstellt: {name}',
                                   'es': 'Punto de restauración creado: {name}',
                                   'fr': 'Point de restauration créé : {name}',
                                   'it': 'Punto di ripristino creato: {name}',
                                   'ja': '復元ポイントを作成しました: {name}',
                                   'ko': '복원 지점을 만들었습니다: {name}',
                                   'pl': 'Utworzono punkt przywracania: {name}',
                                   'pt': 'Ponto de restauração criado: {name}',
                                   'ru': 'Точка восстановления создана: {name}',
                                   'tr': 'Geri yükleme noktası oluşturuldu: {name}',
                                   'zh': '已创建还原点：{name}'},
 'Restore points: {n}': {'de': 'Wiederherstellungspunkte: {n}',
                         'es': 'Puntos de restauración: {n}',
                         'fr': 'Points de restauration : {n}',
                         'it': 'Punti di ripristino: {n}',
                         'ja': '復元ポイント: {n}',
                         'ko': '복원 지점: {n}',
                         'pl': 'Punkty przywracania: {n}',
                         'pt': 'Pontos de restauração: {n}',
                         'ru': 'Точек восстановления: {n}',
                         'tr': 'Geri yükleme noktaları: {n}',
                         'zh': '还原点：{n}'},
 'System Protection may be turned off.': {'de': 'Der Computerschutz ist möglicherweise ausgeschaltet.',
                                          'es': 'La protección del sistema puede estar desactivada.',
                                          'fr': 'La protection du système est peut-être désactivée.',
                                          'it': 'La protezione del sistema potrebbe essere disattivata.',
                                          'ja': 'システムの保護がオフの可能性があります。',
                                          'ko': '시스템 보호가 꺼져 있을 수 있습니다.',
                                          'pl': 'Ochrona systemu może być wyłączona.',
                                          'pt': 'A Proteção do Sistema pode estar desativada.',
                                          'ru': 'Возможно, защита системы отключена.',
                                          'tr': 'Sistem Koruması kapalı olabilir.',
                                          'zh': '系统保护可能已关闭。'},
 'System restore points': {'de': 'Systemwiederherstellungspunkte',
                           'es': 'Puntos de restauración del sistema',
                           'fr': 'Points de restauration du système',
                           'it': 'Punti di ripristino del sistema',
                           'ja': 'システムの復元ポイント',
                           'ko': '시스템 복원 지점',
                           'pl': 'Punkty przywracania systemu',
                           'pt': 'Pontos de restauração do sistema',
                           'ru': 'Точки восстановления системы',
                           'tr': 'Sistem geri yükleme noktaları',
                           'zh': '系统还原点'},
 'Windows can roll system changes back to a restore point. mrd cleaner never deletes restore points; manage them in System Protection.': {'de': 'Windows '
                                                                                                                                                'kann '
                                                                                                                                                'Systemänderungen '
                                                                                                                                                'auf '
                                                                                                                                                'einen '
                                                                                                                                                'Wiederherstellungspunkt '
                                                                                                                                                'zurücksetzen. '
                                                                                                                                                'mrd '
                                                                                                                                                'cleaner '
                                                                                                                                                'löscht '
                                                                                                                                                'nie '
                                                                                                                                                'Wiederherstellungspunkte; '
                                                                                                                                                'verwalte '
                                                                                                                                                'sie '
                                                                                                                                                'im '
                                                                                                                                                'Computerschutz.',
                                                                                                                                          'es': 'Windows '
                                                                                                                                                'puede '
                                                                                                                                                'revertir '
                                                                                                                                                'los '
                                                                                                                                                'cambios '
                                                                                                                                                'del '
                                                                                                                                                'sistema '
                                                                                                                                                'a '
                                                                                                                                                'un '
                                                                                                                                                'punto '
                                                                                                                                                'de '
                                                                                                                                                'restauración. '
                                                                                                                                                'mrd '
                                                                                                                                                'cleaner '
                                                                                                                                                'nunca '
                                                                                                                                                'elimina '
                                                                                                                                                'puntos '
                                                                                                                                                'de '
                                                                                                                                                'restauración; '
                                                                                                                                                'adminístralos '
                                                                                                                                                'en '
                                                                                                                                                'Protección '
                                                                                                                                                'del '
                                                                                                                                                'sistema.',
                                                                                                                                          'fr': 'Windows '
                                                                                                                                                'peut '
                                                                                                                                                'annuler '
                                                                                                                                                'les '
                                                                                                                                                'modifications '
                                                                                                                                                'du '
                                                                                                                                                'système '
                                                                                                                                                "jusqu'à "
                                                                                                                                                'un '
                                                                                                                                                'point '
                                                                                                                                                'de '
                                                                                                                                                'restauration. '
                                                                                                                                                'mrd '
                                                                                                                                                'cleaner '
                                                                                                                                                'ne '
                                                                                                                                                'supprime '
                                                                                                                                                'jamais '
                                                                                                                                                'de '
                                                                                                                                                'points '
                                                                                                                                                'de '
                                                                                                                                                'restauration '
                                                                                                                                                '; '
                                                                                                                                                'gérez-les '
                                                                                                                                                'dans '
                                                                                                                                                'la '
                                                                                                                                                'protection '
                                                                                                                                                'du '
                                                                                                                                                'système.',
                                                                                                                                          'it': 'Windows '
                                                                                                                                                'può '
                                                                                                                                                'riportare '
                                                                                                                                                'le '
                                                                                                                                                'modifiche '
                                                                                                                                                'di '
                                                                                                                                                'sistema '
                                                                                                                                                'a '
                                                                                                                                                'un '
                                                                                                                                                'punto '
                                                                                                                                                'di '
                                                                                                                                                'ripristino. '
                                                                                                                                                'mrd '
                                                                                                                                                'cleaner '
                                                                                                                                                'non '
                                                                                                                                                'elimina '
                                                                                                                                                'mai '
                                                                                                                                                'i '
                                                                                                                                                'punti '
                                                                                                                                                'di '
                                                                                                                                                'ripristino; '
                                                                                                                                                'gestiscili '
                                                                                                                                                'in '
                                                                                                                                                'Protezione '
                                                                                                                                                'sistema.',
                                                                                                                                          'ja': 'Windows '
                                                                                                                                                'はシステムの変更を復元ポイントまで戻せます。mrd '
                                                                                                                                                'cleaner '
                                                                                                                                                'は復元ポイントを削除しません。管理は「システムの保護」で行ってください。',
                                                                                                                                          'ko': 'Windows는 '
                                                                                                                                                '시스템 '
                                                                                                                                                '변경 '
                                                                                                                                                '사항을 '
                                                                                                                                                '복원 '
                                                                                                                                                '지점으로 '
                                                                                                                                                '되돌릴 '
                                                                                                                                                '수 '
                                                                                                                                                '있습니다. '
                                                                                                                                                'mrd '
                                                                                                                                                'cleaner는 '
                                                                                                                                                '복원 '
                                                                                                                                                '지점을 '
                                                                                                                                                '삭제하지 '
                                                                                                                                                '않으며, '
                                                                                                                                                '시스템 '
                                                                                                                                                '보호에서 '
                                                                                                                                                '관리하세요.',
                                                                                                                                          'pl': 'System '
                                                                                                                                                'Windows '
                                                                                                                                                'może '
                                                                                                                                                'cofnąć '
                                                                                                                                                'zmiany '
                                                                                                                                                'w '
                                                                                                                                                'systemie '
                                                                                                                                                'do '
                                                                                                                                                'punktu '
                                                                                                                                                'przywracania. '
                                                                                                                                                'mrd '
                                                                                                                                                'cleaner '
                                                                                                                                                'nigdy '
                                                                                                                                                'nie '
                                                                                                                                                'usuwa '
                                                                                                                                                'punktów '
                                                                                                                                                'przywracania; '
                                                                                                                                                'zarządzaj '
                                                                                                                                                'nimi '
                                                                                                                                                'w '
                                                                                                                                                'ochronie '
                                                                                                                                                'systemu.',
                                                                                                                                          'pt': 'O '
                                                                                                                                                'Windows '
                                                                                                                                                'pode '
                                                                                                                                                'reverter '
                                                                                                                                                'alterações '
                                                                                                                                                'do '
                                                                                                                                                'sistema '
                                                                                                                                                'para '
                                                                                                                                                'um '
                                                                                                                                                'ponto '
                                                                                                                                                'de '
                                                                                                                                                'restauração. '
                                                                                                                                                'O '
                                                                                                                                                'mrd '
                                                                                                                                                'cleaner '
                                                                                                                                                'nunca '
                                                                                                                                                'exclui '
                                                                                                                                                'pontos '
                                                                                                                                                'de '
                                                                                                                                                'restauração; '
                                                                                                                                                'gerencie-os '
                                                                                                                                                'na '
                                                                                                                                                'Proteção '
                                                                                                                                                'do '
                                                                                                                                                'Sistema.',
                                                                                                                                          'ru': 'Windows '
                                                                                                                                                'может '
                                                                                                                                                'откатить '
                                                                                                                                                'изменения '
                                                                                                                                                'системы '
                                                                                                                                                'до '
                                                                                                                                                'точки '
                                                                                                                                                'восстановления. '
                                                                                                                                                'mrd '
                                                                                                                                                'cleaner '
                                                                                                                                                'никогда '
                                                                                                                                                'не '
                                                                                                                                                'удаляет '
                                                                                                                                                'точки '
                                                                                                                                                'восстановления; '
                                                                                                                                                'управляйте '
                                                                                                                                                'ими '
                                                                                                                                                'в '
                                                                                                                                                'разделе '
                                                                                                                                                'защиты '
                                                                                                                                                'системы.',
                                                                                                                                          'tr': 'Windows, '
                                                                                                                                                'sistem '
                                                                                                                                                'değişikliklerini '
                                                                                                                                                'bir '
                                                                                                                                                'geri '
                                                                                                                                                'yükleme '
                                                                                                                                                'noktasına '
                                                                                                                                                'geri '
                                                                                                                                                'alabilir. '
                                                                                                                                                'mrd '
                                                                                                                                                'cleaner '
                                                                                                                                                'geri '
                                                                                                                                                'yükleme '
                                                                                                                                                'noktalarını '
                                                                                                                                                'asla '
                                                                                                                                                'silmez; '
                                                                                                                                                'bunları '
                                                                                                                                                'Sistem '
                                                                                                                                                "Koruması'ndan "
                                                                                                                                                'yönet.',
                                                                                                                                          'zh': 'Windows '
                                                                                                                                                '可以将系统更改回滚到某个还原点。mrd '
                                                                                                                                                'cleaner '
                                                                                                                                                '绝不会删除还原点；请在“系统保护”中管理它们。'},
 'Windows is saving the restore point, please wait.': {'de': 'Windows speichert den Wiederherstellungspunkt, bitte '
                                                             'warten.',
                                                       'es': 'Windows está guardando el punto de restauración, '
                                                             'espera un momento.',
                                                       'fr': 'Windows enregistre le point de restauration, veuillez '
                                                             'patienter.',
                                                       'it': 'Windows sta salvando il punto di ripristino, attendi.',
                                                       'ja': 'Windows が復元ポイントを保存しています。しばらくお待ちください。',
                                                       'ko': 'Windows에서 복원 지점을 저장하는 중입니다. 잠시 기다려 주세요.',
                                                       'pl': 'System Windows zapisuje punkt przywracania, poczekaj.',
                                                       'pt': 'O Windows está salvando o ponto de restauração, '
                                                             'aguarde.',
                                                       'ru': 'Windows сохраняет точку восстановления, подождите.',
                                                       'tr': 'Windows geri yükleme noktasını kaydediyor, lütfen '
                                                             'bekle.',
                                                       'zh': 'Windows 正在保存还原点，请稍候。'},
 '[DRY RUN] A restore point named «{name}» would be created.': {'de': '[DRY RUN] Ein Wiederherstellungspunkt namens '
                                                                      '«{name}» würde erstellt.',
                                                                'es': '[DRY RUN] Se crearía un punto de restauración '
                                                                      'llamado «{name}».',
                                                                'fr': '[DRY RUN] Un point de restauration nommé '
                                                                      '«{name}» serait créé.',
                                                                'it': '[DRY RUN] Verrebbe creato un punto di '
                                                                      'ripristino chiamato «{name}».',
                                                                'ja': '[DRY RUN] «{name}» という復元ポイントが作成されます。',
                                                                'ko': '[DRY RUN] «{name}» 이름의 복원 지점이 만들어집니다.',
                                                                'pl': '[DRY RUN] Zostałby utworzony punkt '
                                                                      'przywracania «{name}».',
                                                                'pt': '[DRY RUN] Um ponto de restauração chamado '
                                                                      '«{name}» seria criado.',
                                                                'ru': '[DRY RUN] Была бы создана точка '
                                                                      'восстановления «{name}».',
                                                                'tr': '[DRY RUN] «{name}» adlı bir geri yükleme '
                                                                      'noktası oluşturulurdu.',
                                                                'zh': '[DRY RUN] 将创建名为«{name}»的还原点。'}}
