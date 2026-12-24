"""The View for changing the saved settings."""

from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, wait
from typing import Literal, get_args, get_origin

from pydantic.fields import FieldInfo
from PySide6.QtCore import QCoreApplication, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QImage,
    QPainter,
    QPaintEvent,
    QPen,
    QPolygonF,
    QResizeEvent,
    QShowEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ghostcrawler import settings_file
from ghostcrawler.figures import FIGURE_CHOICES
from ghostcrawler.geometry import Point
from ghostcrawler.gui.shared import Shared
from ghostcrawler.preview import SAMPLES, TIME_MARKS, sample_paths
from ghostcrawler.settings import FigureName, MouseSettings
from ghostcrawler.settings_file import SettingsFileError, ShownSetting

RESET = "Reset every setting..."
FORM_WIDTH = 380
START, TARGET = Point(0, 0), Point(400, 0)
"""The Move in the picture. It has to be the same one each time, as does the seed."""
SEED = 1
MARGIN_PX = 10
LOOK_EVERY_MS = 15
CAPTION = (
    f"{SAMPLES} samples of a Move of {TARGET.x} pixels, "
    f"marked every {100 // TIME_MARKS}% of the time. Smaller than they are if they do not fit."
)


class SettingsView(QWidget):
    title = "Settings"

    def __init__(self, shared: Shared) -> None:
        super().__init__()
        self._window = shared.window
        self._settings = settings_file.SettingsFile()
        """What was last read from the file."""
        self._rows: dict[str, _Row] = {}
        self._failure = _message()
        """What is wrong with the file, rather than with one value."""
        self._picture = _Picture()
        self._caption = QLabel(CAPTION)
        self._caption.setWordWrap(True)
        self._caption.setAlignment(Qt.AlignmentFlag.AlignTop)
        # Room for either text, so that the picture keeps its size when the other one shows.
        self._caption.setFixedHeight(3 * self._caption.fontMetrics().lineSpacing())
        self._form = QWidget()
        sections = QVBoxLayout(self._form)
        for section, group in self._settings:
            sections.addWidget(self._section(section, type(group).model_fields))
        sections.addStretch()

        scroll = QScrollArea()
        scroll.setFixedWidth(FORM_WIDTH)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self._form)
        self._save_button = QPushButton("&Save")
        self._save_button.clicked.connect(self._save)
        reset_button = QPushButton(f"&{RESET}")
        reset_button.clicked.connect(self._reset)
        buttons = QHBoxLayout()
        buttons.addWidget(self._save_button)
        buttons.addWidget(reset_button)
        buttons.addStretch()

        beside = QVBoxLayout()
        beside.addWidget(self._picture, 1)
        beside.addWidget(self._caption)
        middle = QHBoxLayout()
        middle.addWidget(scroll)
        middle.addLayout(beside, 1)
        layout = QVBoxLayout(self)
        layout.addWidget(self._failure)
        layout.addLayout(middle, 1)
        layout.addLayout(buttons)
        self._show_settings(keep_changes=False)  # The defaults, in case the file is damaged.
        self._read(keep_changes=False)

    @property
    def widget(self) -> QWidget:
        return self

    @property
    def has_unsaved_changes(self) -> bool:
        return bool(self._changes())

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._read(keep_changes=True)  # The command line may have changed them meanwhile.

    def _section(self, section: str, fields: dict[str, FieldInfo]) -> QGroupBox:
        box = QGroupBox(section.capitalize())
        grid = QGridLayout(box)
        grid.setColumnStretch(1, 1)
        for field, info in fields.items():
            name = f"{section}.{field}"
            row = self._rows[name] = _Row(name, info, self._edited)
            label = QLabel(field)
            label.setBuddy(row.editor)
            line = grid.rowCount()
            grid.addWidget(label, line, 0)
            grid.addWidget(row.editor, line, 1)
            grid.addWidget(row.state, line, 2)
            grid.addWidget(row.problem, line + 1, 1, 1, 2)
        return box

    def _changes(self) -> dict[str, str]:
        """What has been entered and not saved yet, by the names of the settings."""
        return {name: row.text for name, row in self._rows.items() if row.is_changed}

    def _read(self, keep_changes: bool) -> None:
        """Show what the file has now, except where there are changes to keep."""
        try:
            self._settings = settings_file.read_settings()
        except SettingsFileError as failure:
            self._explain(f'{failure}. "{RESET}" below forgets everything in the file.')
            self._set_usable(False)
            return
        self._explain("")
        self._set_usable(True)
        self._show_settings(keep_changes)

    def _show_settings(self, keep_changes: bool) -> None:
        for setting in settings_file.list_settings(self._settings):
            self._rows[setting.name].show_setting(setting, keep_changes)
        self._edited()

    def _set_usable(self, usable: bool) -> None:
        self._form.setEnabled(usable)
        self._save_button.setEnabled(usable)

    def _edited(self) -> None:
        changes = self._changes()
        try:
            settings_file.with_changes(self._settings, changes)
        except SettingsFileError as refusal:
            self._show_problems(refusal)
        else:
            self._show_problems(None)
        # On its own, so that a mistake elsewhere does not hold up the picture.
        mouse_changes = {name: new for name, new in changes.items() if name.startswith("mouse.")}
        try:
            mouse = settings_file.with_changes(self._settings, mouse_changes).mouse
        except SettingsFileError:
            self._caption.setText("The picture waits until the mistake in the mouse settings is gone.")
        else:
            self._caption.setText(CAPTION)
            self._picture.show_paths(mouse)

    def _show_problems(self, refusal: SettingsFileError | None) -> None:
        problems = refusal.problems if refusal else {}
        for name, row in self._rows.items():
            row.refresh(problems.get(name, ""))

    def _save(self) -> None:
        try:
            settings_file.save_settings(self._changes())
        except SettingsFileError as refusal:
            self._read(keep_changes=True)  # Which explains it if the file is damaged.
            wrong = [name for name in refusal.problems if name in self._rows]
            if wrong:
                self._rows[wrong[0]].editor.setFocus()  # Which also scrolls to it.
            elif self._form.isEnabled():
                self._explain(str(refusal))
        else:
            self._read(keep_changes=False)

    def _reset(self) -> None:
        sections = " and ".join(section for section, _ in self._settings)
        question = f"This forgets every saved setting in every section: {sections}."
        if self._changes():
            question += " The changes that are not saved yet are lost as well."
        answer = QMessageBox.question(
            self._window.dialog_parent,
            "Reset every setting",
            f"{question} Go back to the defaults?",
            QMessageBox.StandardButton.Reset | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Reset:
            return
        try:
            settings_file.reset_settings()
        except SettingsFileError as failure:
            self._explain(str(failure))
        else:
            self._read(keep_changes=False)

    def _explain(self, failure: str) -> None:
        self._failure.setText(failure)
        self._failure.setVisible(bool(failure))


class _Picture(QWidget):
    """Sample paths, drawn on another thread because a big Figure can take a while."""

    def __init__(self) -> None:
        super().__init__()
        self.setAccessibleName("Sample paths")
        self.setMinimumSize(200, 200)
        self._image: QImage | None = None
        self._settings = MouseSettings()
        self._outdated = False
        self._drawer = ThreadPoolExecutor(1)
        self._drawing: Future[QImage] | None = None
        # Looking for the finished image, rather than being told by the other thread, means that
        # nothing can arrive once this widget is gone.
        self._look = QTimer(self, interval=LOOK_EVERY_MS)
        self._look.timeout.connect(self._take_finished)
        app = QCoreApplication.instance()
        assert app
        app.aboutToQuit.connect(self._wait_for_drawing)

    def show_paths(self, settings: MouseSettings) -> None:
        self._settings = settings
        self._redraw()

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._redraw()

    def paintEvent(self, event: QPaintEvent) -> None:
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), Qt.GlobalColor.white)
            if self._image:
                painter.drawImage(0, 0, self._image)

    def _wait_for_drawing(self) -> None:
        """The GUI is ending, and no thread may go on working after it."""
        if self._drawing:
            wait([self._drawing])

    def _redraw(self) -> None:
        """Draw the latest settings, after what is being drawn now. Any in between are skipped."""
        self._outdated = True
        if self._drawing is None and self.isVisible():
            self._begin()

    def showEvent(self, event: QShowEvent) -> None:
        self._redraw()

    def _begin(self) -> None:
        self._outdated = False
        scaling = self.devicePixelRatioF()
        self._drawing = self._drawer.submit(_draw, self._settings, self.size() * scaling, scaling)
        self._look.start()

    def _take_finished(self) -> None:
        if self._drawing is None or not self._drawing.done():
            return
        finished, self._drawing = self._drawing, None
        self._look.stop()
        if self._outdated:
            self._begin()
        self._image = finished.result()
        self.update()


def _draw(settings: MouseSettings, size: QSize, scaling: float) -> QImage:
    """The samples in the middle of an image of that many physical pixels, at actual size if
    they fit. The colours are those of `mouse preview`."""
    samples = [
        QPolygonF([QPointF(x, y) for x, y in sample])
        for sample in sample_paths(START, TARGET, settings, SEED)
    ]
    bounds = QRectF()
    for sample in samples:
        bounds = bounds.united(sample.boundingRect())
    room = QRectF(0, 0, size.width(), size.height()).adjusted(
        MARGIN_PX, MARGIN_PX, -MARGIN_PX, -MARGIN_PX
    )
    scale = min(1.0, room.width() / bounds.width(), room.height() / max(bounds.height(), 1))

    image = QImage(size, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    with QPainter(image) as painter:  # Ends it whatever happens. Otherwise Qt ends the program.
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(room.center())
        painter.scale(scale, scale)
        painter.translate(-bounds.center())
        for sample in samples:
            _draw_sample(painter, sample, scale)
    image.setDevicePixelRatio(scaling)
    return image


def _draw_sample(painter: QPainter, sample: QPolygonF, scale: float) -> None:
    def dot(where: QPointF, colour: str, radius: float) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colour))
        painter.drawEllipse(where, radius / scale, radius / scale)

    points = sample.toList()
    painter.setPen(QPen(QColor("#c4c4c4"), 1 / scale))
    painter.drawLine(points[0], points[-1])
    painter.setPen(QPen(QColor("#0a4fd0"), 2 / scale))
    painter.drawPolyline(sample)
    for mark in points[:: (len(points) - 1) // TIME_MARKS]:
        dot(mark, "black", 2)
    dot(points[0], "#1a7f37", 4)
    dot(points[-1], "#cf222e", 4)


class _Row:
    """The controls for one setting."""

    def __init__(self, name: str, field: FieldInfo, edited: Callable[[], None]) -> None:
        choices = _choices(field)
        self._is_number = field.annotation in (int, float)
        self.editor: QLineEdit | _Choice
        if choices:
            self.editor = _Choice()
            self.editor.addItems(choices)
            self.editor.currentTextChanged.connect(edited)
        else:
            self.editor = QLineEdit()
            self.editor.textChanged.connect(edited)
        self.editor.setAccessibleName(name)
        self.state = QLabel()
        self.problem = _message()
        self._setting = ShownSetting(name, self.text, saved=False)

    @property
    def text(self) -> str:
        if isinstance(self.editor, QLineEdit):
            return self.editor.text()
        return self.editor.currentText()

    @property
    def is_changed(self) -> bool:
        if self._is_number:
            try:
                return float(self.text) != float(self._setting.value)  # 0.50 is still 0.5.
            except ValueError:
                pass
        return self.text != self._setting.value

    def show_setting(self, setting: ShownSetting, keep_change: bool) -> None:
        keep = keep_change and self.is_changed
        self._setting = setting
        if not keep:
            # Whoever calls this looks at all of the rows once every one is up to date.
            self.editor.blockSignals(True)
            if isinstance(self.editor, QLineEdit):
                self.editor.setText(setting.value)
            else:
                self.editor.setCurrentText(setting.value)
            self.editor.blockSignals(False)

    def refresh(self, problem: str) -> None:
        """Say whether the value is saved, and what is wrong with it, if anything."""
        saved = "saved" if self._setting.saved else "default"
        self.state.setText("not saved yet" if self.is_changed else saved)
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self.editor.setAccessibleDescription(problem or self.state.text())


class _Choice(QComboBox):
    """A choice that the mouse wheel does not change by accident while scrolling past it."""

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()


def _message() -> QLabel:
    """Room for something that went wrong, hidden until there is."""
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    label.hide()
    return label


def _choices(field: FieldInfo) -> Sequence[str]:
    """The only values a setting can have, if they can be listed."""
    # Pydantic keeps what comes after the type in an Annotated, here the check for a Figure.
    if get_args(FigureName)[1] in field.metadata:
        return FIGURE_CHOICES
    if field.annotation is bool:
        return ("True", "False")
    if get_origin(field.annotation) is Literal:
        return [str(choice) for choice in get_args(field.annotation)]
    return ()
