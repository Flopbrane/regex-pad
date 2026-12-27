"""Keep worker waits cancellable and refuse results for a stale document."""

import time
from collections.abc import Callable

from PySide6.QtCore import QEventLoop, Qt
from PySide6.QtWidgets import QApplication, QProgressDialog, QWidget
from shiboken6 import isValid

from editor.text_editor import TextEditor
from localization.translator import Translator


class DocumentOperationGuard:
    def __init__(
        self, parent: QWidget, editor: TextEditor, translator: Translator, *,
        current_editor: Callable[[], TextEditor | None] | None = None,
    ) -> None:
        self.editor = editor
        self.document = editor.document()
        self.revision = self.document.revision()
        self.read_only = editor.isReadOnly()
        self.current_editor = current_editor or (lambda: editor)
        self.started = time.monotonic()
        self.visible = False
        self.dialog = QProgressDialog(translator.text("search.operation_running"),
                                      translator.text("search.operation_cancel"), 0, 0, parent)
        self.dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.dialog.setAutoClose(False)
        self.dialog.setAutoReset(False)
        self.dialog.setMinimumDuration(250)

    def cancelled(self) -> bool:
        if time.monotonic() - self.started >= 0.25 and not self.visible:
            self.visible = True
            self.dialog.show()
        flags = QEventLoop.ProcessEventsFlag.AllEvents if self.visible else QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
        QApplication.processEvents(flags)
        return (not isValid(self.dialog) or self.dialog.wasCanceled() or not isValid(self.editor) or not isValid(self.document)
                or self.current_editor() is not self.editor or self.editor.isReadOnly() != self.read_only
                or self.editor.document() is not self.document or self.document.revision() != self.revision)

    def close(self) -> None:
        if isValid(self.dialog):
            self.dialog.close()
            self.dialog.deleteLater()
