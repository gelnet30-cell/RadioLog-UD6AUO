# Передача задачи: кликабельность точек на карте

Документ для агента, который будет дорабатывать карту. Здесь описано,
как задача «все точки в окне “Карта и расстояние” должны нажиматься
кликом мыши» решена сейчас, какие подходы не работают и как проверять
результат. Основано на реальном разборе: до исправления 7 из 25 точек
выбирали чужой QSO, 5 были недостижимы вовсе.

## Где это находится

- Файл: `radio_log.py`
- Класс: `MapWindow` (окно «Карта и расстояние»)
- Точки хранятся в `self._map_markers: list[dict]`, каждая запись:
  `{"id": <canvas item id>, "bbox": (x, y, r), "qso": <dict>}`.
  `bbox` — историческое поле, для попадания **не используется**:
  актуальные координаты берутся из `canvas.coords(id)`.
- Маркер своей станции имеет `qso` без ключа `id` — это важно при
  выборе и двойном клике.
- Привязки событий — в `MapWindow._build()`.

## Требуемое поведение (это и есть «надо было делать так»)

1. **Одиночный клик левой или правой кнопкой** по точке:
   - выбирает соответствующее QSO в таблице журнала;
   - показывает рядом подпись: позывной, дата/время, диапазон/мода,
     локатор.
2. **Клик мимо точек** ничего не делает.
3. **Перетаскивание левой кнопкой** сдвигает карту и **не считается
   кликом**. Порог — 3 px.
4. **Двойной клик** по точке открывает запись на редактирование.
5. Точка своей станции («Вы») не открывает редактор; если она совпала
   по координатам с QSO, клик должен выбирать **QSO**, а не «Вы».
6. **Колесо мыши** — масштаб 25/50/100/200/400 %, работает и
   уменьшение, и увеличение.
7. Курсоры — только поддерживаемые Tk (`fleur` при перетаскивании,
   `hand2` при зуме). `grab`/`grabbing` на Windows вызывают
   `TclError: bad cursor spec`.
8. Подпись о QSO не должна исчезать сразу после клика.

## Ключевое правило: искать ближайшую точку, а не первую подходящую

Нельзя идти по `_map_markers` и брать первый маркер, попавший в
квадрат допуска. В плотной группе (например, Европа) это выбирает
соседнюю точку, а некоторые точки становятся недостижимыми в принципе.

Правильно — вычислить расстояние до всех маркеров и выбрать минимум:

```python
def _marker_at(self, event):
    """Возвращает ближайший маркер и его центр в координатах canvas."""
    canvas_x = self.canvas.canvasx(event.x)
    canvas_y = self.canvas.canvasy(event.y)
    best_key = None
    best_marker = None
    best_center = (canvas_x, canvas_y)
    for order, marker in enumerate(self._map_markers):
        try:
            coords = self.canvas.coords(marker["id"])
        except (tk.TclError, IndexError):
            continue
        if not coords or len(coords) < 4:
            continue
        cx = (coords[0] + coords[2]) / 2
        cy = (coords[1] + coords[3]) / 2
        radius = max((coords[2] - coords[0]) / 2,
                     (coords[3] - coords[1]) / 2)
        tolerance = max(8.0, radius + 4.0)
        distance = math.hypot(canvas_x - cx, canvas_y - cy)
        if distance > tolerance:
            continue
        # при равенстве: сначала QSO, затем нарисованная позже (верхняя)
        is_own = 1 if marker["qso"].get("id") is None else 0
        key = (round(distance, 3), is_own, -order)
        if best_key is None or key < best_key:
            best_key = key
            best_marker = marker
            best_center = (cx, cy)
    return best_marker, best_center
```

Почему именно так:

- `canvasx/canvasy` обязательны: после перетаскивания (`scan_dragto`)
  координаты экрана и canvas различаются. Без них клики «уезжают».
- `canvas.scale()` меняет координаты самих элементов, поэтому
  `canvas.coords()` уже возвращает актуальные (масштабированные)
  координаты — дополнительно их преобразовывать не нужно.
- Допуск привязан к размеру точки (`max(8, radius + 4)`), а не к
  `radius * 8` в виде квадрата. Большой квадрат — причина ложных
  срабатываний по соседям.
- `round(distance, 3)` убирает дрожание float, `is_own` гарантирует
  приоритет записи журнала над маркером «Вы», `-order` — приоритет
  верхней точки.

## Обработчики

```python
def _on_map_button_press(self, event):
    self._is_panning = True
    self._pan_moved = False
    self._pan_origin = (int(event.x), int(event.y))
    self.canvas.scan_mark(int(event.x), int(event.y))  # только int!
    self.canvas.configure(cursor="fleur")

def _on_map_drag(self, event):
    if self._is_panning:
        dx = abs(event.x - self._pan_origin[0])
        dy = abs(event.y - self._pan_origin[1])
        if max(dx, dy) > 3:
            self._pan_moved = True
        self.canvas.scan_dragto(int(event.x), int(event.y), gain=1)

def _on_map_button_release(self, event):
    self._is_panning = False
    self._pan_origin = None
    self._update_map_cursor()
    if not self._pan_moved:          # короткий клик, а не перетаскивание
        self._on_map_click(event)
    self._pan_moved = False

def _on_map_click(self, event):
    marker, center = self._marker_at(event)
    if marker is None:
        return
    qso_id = marker["qso"].get("id")
    if qso_id is not None:
        for item in self.app.tree.get_children():
            qso = self.app.rows_by_id.get(int(item))
            if qso and qso.get("id") == qso_id:
                self.app.tree.selection_set(item)
                self.app.tree.see(item)
                self.app._on_select()   # может перерисовать карту!
                break
    # подпись создаём ПОСЛЕ выбора, иначе её сотрёт redraw
    self._show_qso_info_on_map(center[0], center[1], marker["qso"])

def _on_map_double_click(self, event):
    marker, _ = self._marker_at(event)
    if marker is None:
        return
    qso_id = marker["qso"].get("id")
    if qso_id is not None:              # у «Вы» id нет — ничего не делаем
        self.app.edit_qso_with_id(qso_id)
```

Перетаскивание и клик делятся по факту движения, а не по кнопке:
левая кнопка одновременно и панорамирует, и выбирает.

## Ловушки, на которых уже спотыкались

1. **`_on_select()` перерисовывает карту.** Выбор QSO вызывает
   `map_window.set_qso()` → `reload()` → `redraw()` → `delete("all")`.
   Поэтому:
   - подпись создавать после `_on_select()`;
   - в тестах либо подменять `app._on_select`, либо заново брать
     `_map_markers` после каждого клика — старые `id` уже невалидны.
2. **Клик только правой кнопкой** (`<Button-3>`) — пользователь жмёт
   левой и не видит ничего. Нужен `ButtonRelease-1`.
3. **`return` на первом маркере без `id`** в двойном клике блокирует
   открытие соседнего QSO. Сначала найти ближайший маркер, потом
   проверить `id`.
4. **`cursor="grab"` / `"grabbing"`** — невалидные курсоры для Windows.
   Также не ставить `grab` просто при `zoom > 1`.
5. **Масштаб только при `_zoom_factor > 1.0`** — тогда 25 % и 50 % не
   работают. Правильно: `if abs(self._zoom_factor - 1.0) > 0.001`.
6. **Метка масштаба** создаётся в `redraw()` заново. Если в
   `_create_zoom_label()` жёстко написано `"100%"`, после зума метка
   врёт. Текст должен браться из `self._zoom_factor`.
7. **`scan_mark/scan_dragto` принимают только целые.** Дробные
   координаты дают `TclError: expected integer`.
8. **`after()` от `reload`/`redraw` после закрытия окна** сыплют
   `invalid command name ...`. Сохраняйте id задач и отменяйте их в
   `destroy()`.

## Как проверять (обязательно автоматически)

Ручная проверка мышью нужна, но недостаточна: глаз не отличит
«выбрался соседний QSO» от правильного. Минимальный сценарий:

```python
# 1. Приложение на временной БД, 20+ QSO с разными локаторами,
#    плюс одна точка на локаторе своей станции.
app.settings.my_grid = "KO85"
app.db.add_many([...])          # grid: FN31, PM95, IO91, QF56, ...
app.refresh()
app.tree.selection_set(str(db.query()[0]["id"]))
app._on_select()
app.show_map()
win = app.map_window
win.geometry("900x700"); win.update(); win.reload(); win.update()

# 2. Отключить побочную перерисовку и записывать, что показано.
shown = []
win._show_qso_info_on_map = lambda x, y, qso: shown.append(qso["callsign"])
app._on_select = lambda *a, **k: None

# 3. Для каждой точки: клик в её центр → показан именно её позывной.
for marker in win._map_markers:
    coords = win.canvas.coords(marker["id"])
    x, y = (coords[0] + coords[2]) / 2, (coords[1] + coords[3]) / 2
    shown.clear()
    win._on_map_click(types.SimpleNamespace(x=x, y=y))
    assert shown == [marker["qso"]["callsign"]]

# 4. Повторить для projection = "aeqd" и "world",
#    для _zoom_factor = 0.25, 0.5, 1.0, 2.0, 4.0.
```

Дополнительно стоит проверить:

- клик в 2–3 px от центра;
- две точки рядом: сдвинуть один маркер через `canvas.move` на 12 px и
  убедиться, что клик в центр целевой выбирает её, а не соседнюю;
- панорамирование: `scan_dragto`, затем клик по экранной позиции точки
  (учесть `canvas.canvasx(0)` / `canvasy(0)`);
- двойной клик по QSO и по маркеру «Вы»;
- реальные события Tk (`canvas.event_generate("<ButtonPress-1>")`) с
  перехватом `root.report_callback_exception` — там не должно быть
  исключений.

## Особенности тестового окружения

- Корень Tk в тестах обычно `withdraw()`; canvas может иметь размер
  1×1. Это не мешает: `redraw()` подставляет резервные 640×480,
  координаты элементов валидны.
- `canvas.coords(удалённый_id)` возвращает `[]`, `bbox` — `None`.
  После `redraw()` все старые id недействительны.
- Tk не переиспользует id элементов внутри одного canvas.
- `root.after`-колбэки выполняются в `update()`, поэтому в тестах
  порядок «redraw → update → читать маркеры» важен.

## Критерии приёмки

- Все точки QSO в обеих проекциях и на всех масштабах кликаются в свой
  QSO (в тестовом наборе 24/24; «Вы» может быть перекрыта QSO — это
  допустимо).
- Двойной клик открывает ровно тот QSO (0 ошибок).
- После перетаскивания карты попадание не хуже, чем до него.
- `report_callback_exception` пуст при кликах и наведении.
- Зум 25 % и 50 % визуально меняет карту.
- Подпись о QSO остаётся видимой после выбора записи.

## Команды

```bat
python -m unittest discover -s tests -v
python radio_log.py
```

На момент передачи: 102 теста, все проходят; 6 тестов карты находятся
в `tests/test_radio_log.py` (класс `G90GuiTests`, имена
`test_map_*`).
