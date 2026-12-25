"""A window for marking what a model should find in each screenshot of a folder."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ghostcrawler.geometry import Area
from ghostcrawler.gui.image_display import ImageDisplay
from ghostcrawler.gui.window import application
from ghostcrawler.gui.window_fit import open_within_screen
from ghostcrawler.image_file import ImageFileError, open_image
from ghostcrawler.test_set import (
    IMAGE_TYPES,
    MarkedImage,
    Question,
    TestSet,
    TestSetError,
    images_in,
    keep_out_of_git,
    load_test_set,
    save_test_set,
)

SMALLEST_BOX = 4
"""In pixels. A smaller one is a click that slipped."""

HINT = (
    'Say what to find, such as "the Search button", then draw a box around it with the mouse. '
    "Draw more boxes if several things match. Everything is saved as you go."
)


def open_marking(folder: Path) -> int:
    """Open the window, and return once it is closed. Raises TestSetError, and OSError."""
    app = application()
    window = MarkingWindow(folder)
    window.showMaximized()
    return app.exec()


class MarkingWindow(QWidget):
    """Raises TestSetError if the folder has no images or cannot be used, and OSError."""

    def __init__(self, folder: Path) -> None:
        super().__init__()
        self._folder = folder
        self._load()
        # Also marked ones that are gone, so that their marks can be removed.
        self._files = sorted({*images_in(folder), *self._questions})
        if not self._files:
            kinds = ", ".join(sorted(IMAGE_TYPES))
            raise TestSetError(f"There are no images in {folder}. It can use {kinds}")
        keep_out_of_git(folder)
        self._at = 0
        self.setWindowTitle(f"Mark what to find - {folder.resolve().name}")

        self._previous = _button("Previous", lambda: self._go(-1))
        self._next = _button("Next", lambda: self._go(1))
        self._which = _label("which image")
        self._message = _label("message")
        self._message.setWordWrap(True)
        self._description = QLineEdit()
        self._description.setAccessibleName("What to find")
        self._description.setPlaceholderText("the Search button")
        self._description.textChanged.connect(self._show_boxes)
        self._absent = _button("Not in this image", self._mark_absent)
        self._list = QListWidget()
        self._list.setAccessibleName("Marked in this image")
        self._list.currentRowChanged.connect(self._choose)
        self._remove = _button("Remove", self._remove_chosen)
        self._display = ImageDisplay(draws_boxes=True)
        self._display.box_drawn.connect(self._add_box)

        side = QVBoxLayout()
        label = QLabel("&What to find")
        label.setBuddy(self._description)
        listed = QLabel("&Marked in this image")
        listed.setBuddy(self._list)
        for each in (label, self._description, self._absent, listed, self._list, self._remove):
            side.addWidget(each)
        images = QHBoxLayout()
        for each in (self._previous, self._next, self._which):
            images.addWidget(each)
        images.addStretch()
        main = QVBoxLayout()
        main.addLayout(images)
        main.addWidget(self._message)
        main.addWidget(self._display, stretch=1)
        layout = QHBoxLayout(self)
        layout.addLayout(main, stretch=4)
        layout.addLayout(side, stretch=1)
        open_within_screen(self, 1200, 800)
        self._go(0)

    def _load(self) -> None:
        self._saved = load_test_set(self._folder)
        """What was in the file when it was last read or written."""
        # Windows can change only the capitals of a name, and it is still the same file.
        now = {file.lower(): file for file in images_in(self._folder)}
        self._questions = {
            now.get(marked.file.lower(), marked.file): list(marked.questions)
            for marked in self._saved.images
        }

    @property
    def _file(self) -> str:
        return self._files[self._at]

    @property
    def _here(self) -> list[Question]:
        return self._questions.setdefault(self._file, [])

    def _go(self, step: int) -> None:
        self._at += step
        self._previous.setEnabled(self._at > 0)
        self._next.setEnabled(self._at < len(self._files) - 1)
        self._which.setText(f"{self._file}, {self._at + 1} of {len(self._files)}")
        self._description.clear()
        self._message.setText(HINT)
        try:
            self._display.show_image(open_image(self._folder / self._file))
            self._display.setEnabled(True)
        except ImageFileError as broken:
            self._display.setEnabled(False)
            self._message.setText(str(broken))
        for each in (self._description, self._absent):
            each.setEnabled(self._display.isEnabled())
        self._list_questions()
        self._description.setFocus()

    def _list_questions(self) -> None:
        self._list.blockSignals(True)
        self._list.clear()
        words = {"missing": "not in this image", "one": "1 box"}
        for each in self._here:
            boxes = words.get(each.kind, f"{len(each.boxes)} boxes")
            self._list.addItem(f"{each.description}: {boxes}")
        self._list.setCurrentRow(self._chosen())
        self._list.blockSignals(False)
        self._show_boxes()

    def _chosen(self) -> int:
        """The row of the description in the field, or -1 if it is not marked yet."""
        typed = self._description.text().strip()
        return next((at for at, each in enumerate(self._here) if each.description == typed), -1)

    def _show_boxes(self) -> None:
        at = self._chosen()
        self._display.show_boxes(self._here[at].boxes if at >= 0 else ())
        self._remove.setEnabled(at >= 0)
        self._list.blockSignals(True)
        self._list.setCurrentRow(at)
        self._list.blockSignals(False)

    def _choose(self, row: int) -> None:
        if row >= 0:
            self._description.setText(self._here[row].description)

    def _add_box(self, box: Area) -> None:
        if min(box.width, box.height) < SMALLEST_BOX:
            self._message.setText("That box is too small. Drag from one corner to the other")
            return
        at = self._chosen()
        self._mark((*self._here[at].boxes, box) if at >= 0 else (box,))

    def _mark_absent(self) -> None:
        at = self._chosen()
        if at >= 0 and self._here[at].boxes:
            self._message.setText("It has boxes in this image. Remove it first")
            return
        self._mark(())

    def _mark(self, boxes: tuple[Area, ...]) -> None:
        description = self._description.text().strip()
        if not description:
            self._message.setText("First say what to find")
            self._description.setFocus()
            return
        at = self._chosen()
        question = Question(description=description, boxes=boxes)
        if at < 0:
            self._save([*self._here, question])
        else:
            self._save([*self._here[:at], question, *self._here[at + 1 :]])

    def _remove_chosen(self) -> None:
        at = self._chosen()
        self._save([*self._here[:at], *self._here[at + 1 :]])

    def _save(self, here: list[Question]) -> None:
        """Keep the change only if it could be saved, so that what is shown is what is there."""
        questions = self._questions | {self._file: here}
        images = tuple(
            MarkedImage(file=file, questions=tuple(each))
            for file, each in questions.items()
            if each
        )
        try:
            if load_test_set(self._folder) != self._saved:
                self._load()
                self._list_questions()
                self._message.setText(
                    "The marks were changed somewhere else. They are shown now, so try again"
                )
                return
            test_set = TestSet(images=images)
            save_test_set(self._folder, test_set)
        except (TestSetError, OSError) as failure:
            self._message.setText(f"Could not save: {failure}")
            return
        self._saved = test_set
        self._questions = questions
        self._message.setText(HINT)
        self._list_questions()


def _button(text: str, action: Callable[[], None]) -> QPushButton:
    button = QPushButton(text)
    button.clicked.connect(lambda: action())
    return button


def _label(name: str) -> QLabel:
    label = QLabel()
    label.setAccessibleName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)  # File names can look like HTML.
    return label
