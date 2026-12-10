"""Separate analyses ("New analysis"): each one keeps its own data, results, figures and project file, so a finished piece of
work never mixes with the next one. The earlier analyses stay open and can be switched back to from the toolbar."""
from __future__ import annotations

import numpy as np
import pandas as pd
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMenu,
                               QRadioButton, QToolButton, QVBoxLayout, QInputDialog, QMessageBox)

from ..core.settings import SETTINGS

WS_KEYS = ("df", "df_full", "dataset_name", "entries", "png_cache", "project_path", "current_fig")


def T(en, ar):
    return ar if SETTINGS.language == "ar" else en


class NewAnalysisDialog(QDialog):
    def __init__(self, parent, default_name, has_work):
        super().__init__(parent)
        self.setWindowTitle(T("New analysis", "تحليل جديد"))
        v = QVBoxLayout(self)
        hint = QLabel(T("A new, empty workspace: its results, figures and exports are kept apart from the current work. "
                        "The current analysis stays open; switch back to it any time from the 📁 button on the toolbar.",
                        "مساحة عمل جديدة فارغة: نتائجها ورسومها وملفات التصدير منفصلة تمامًا عن الشغل الحالي. "
                        "التحليل الحالي يبقى مفتوحًا، وتقدر ترجع له في أي وقت من زر 📁 في شريط الأدوات."))
        hint.setWordWrap(True); hint.setObjectName("hint"); v.addWidget(hint)
        f = QFormLayout(); self.name = QLineEdit(default_name); f.addRow(T("Name", "الاسم"), self.name); v.addLayout(f)
        self.grp = QButtonGroup(self)
        opts = [("open", T("Open a data file (Excel, CSV, SPSS…)", "افتح ملف بيانات (Excel أو CSV أو SPSS…)")),
                ("blank", T("Start with an empty data table", "ابدأ بجدول بيانات فارغ")),
                ("same", T("Use the same data as now (new results only)", "استخدم نفس البيانات الحالية (نتائج جديدة فقط)"))]
        for i, (key, text) in enumerate(opts):
            r = QRadioButton(text); r.setProperty("key", key); r.setChecked(i == 0); self.grp.addButton(r); v.addWidget(r)
        self.save_first = QCheckBox(T("Save the current analysis as a project (.msx) first", "احفظ التحليل الحالي كمشروع (.msx) أولًا"))
        self.save_first.setEnabled(has_work); v.addWidget(self.save_first)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject); v.addWidget(bb)

    def values(self):
        return self.name.text().strip(), self.grp.checkedButton().property("key"), self.save_first.isChecked()


class WorkspaceMixin:
    """Mixed into MainWindow. self.workspaces holds every analysis; the current one lives in the window's attributes."""

    def _init_workspaces(self):
        self.workspaces = [{"name": T("Analysis 1", "تحليل 1")}]
        self.ws_idx = 0

    @property
    def ws_name(self):
        return self.workspaces[self.ws_idx]["name"]

    def _ws_snapshot(self):
        d = {"name": self.ws_name}
        for k in WS_KEYS:
            d[k] = getattr(self, k, None)
        return d

    def _ws_restore(self, d):
        self.df = d.get("df") if d.get("df") is not None else pd.DataFrame()
        self.df_full = d.get("df_full")
        self.dataset_name = d.get("dataset_name") or ""
        self.entries = d.get("entries") or []
        self.png_cache = d.get("png_cache") or {}
        self.project_path = d.get("project_path")
        self.current_fig = None
        self.model.set_df(self.df)
        self.refresh_vars()
        self.refresh_output(scroll_end=False)
        self.refresh_fig_list()
        self._ws_refresh_ui()

    def _ws_refresh_ui(self):
        from ..core.result import APP_NAME, APP_VERSION
        from .i18n import tr
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION} — {self.ws_name}  ·  {tr('app_tagline')}")
        btn = getattr(self, "ws_btn", None)
        if btn is not None:
            btn.setText("📁  " + self.ws_name + (f"  ({len(self.workspaces)})" if len(self.workspaces) > 1 else ""))
            btn.setMenu(self._ws_menu(btn))

    def _ws_button(self):
        self.ws_btn = QToolButton(); self.ws_btn.setPopupMode(QToolButton.InstantPopup)
        self.ws_btn.setToolTip(T("Your separate analyses: switch, rename or close", "تحليلاتك المنفصلة: تبديل، إعادة تسمية، إغلاق"))
        self._ws_refresh_ui()
        return self.ws_btn

    def _ws_menu(self, parent):
        m = QMenu(parent)
        m.addAction(self.a_new_analysis)
        m.addSeparator()
        for i, w in enumerate(self.workspaces):
            n = len(w.get("entries") or []) if i != self.ws_idx else len(self.entries)
            a = m.addAction(f"{w['name']}   —   {n} " + T("results", "نتيجة"), lambda i=i: self.switch_analysis(i))
            a.setCheckable(True); a.setChecked(i == self.ws_idx)
        m.addSeparator()
        m.addAction(T("Rename this analysis…", "إعادة تسمية هذا التحليل…"), self.rename_analysis)
        a = m.addAction(T("Close this analysis", "إغلاق هذا التحليل"), self.close_analysis)
        a.setEnabled(len(self.workspaces) > 1)
        return m

    def new_analysis(self, name=None, data="ask", save_first=False):
        """Start a separate analysis. data: 'open' | 'blank' | 'same' | a DataFrame | 'ask' (dialog)."""
        if isinstance(data, str) and data == "ask":
            dlg = NewAnalysisDialog(self, T(f"Analysis {len(self.workspaces) + 1}", f"تحليل {len(self.workspaces) + 1}"),
                                    bool(self.entries))
            if not dlg.exec():
                return False
            name, data, save_first = dlg.values()
        if save_first and self.entries:
            self.save_project()
        new_df = None
        if isinstance(data, pd.DataFrame):
            new_df, ds_name = data, T("Data", "بيانات")
        elif data == "same":
            new_df, ds_name = self.df.copy(), self.dataset_name
        elif data == "blank":
            new_df, ds_name = pd.DataFrame({"V1": [np.nan] * 20, "V2": [np.nan] * 20}), "Untitled"
        self.workspaces[self.ws_idx] = self._ws_snapshot()
        self.workspaces.append({"name": name or T(f"Analysis {len(self.workspaces) + 1}", f"تحليل {len(self.workspaces) + 1}")})
        self.ws_idx = len(self.workspaces) - 1
        self._ws_restore({"df": new_df if new_df is not None else pd.DataFrame(), "dataset_name": ds_name if new_df is not None else ""})
        self.tabs.setCurrentIndex(0)
        if isinstance(data, str) and data == "open":
            self.open_file()
        self.statusBar().showMessage(T(f"New analysis: {self.ws_name}", f"تحليل جديد: {self.ws_name}"), 6000)
        return True

    def switch_analysis(self, i):
        if i == self.ws_idx or not (0 <= i < len(self.workspaces)):
            self._ws_refresh_ui(); return
        self.workspaces[self.ws_idx] = self._ws_snapshot()
        self.ws_idx = i
        self._ws_restore(self.workspaces[i])
        self.tabs.setCurrentIndex(2 if self.entries else 0)

    def rename_analysis(self):
        name, ok = QInputDialog.getText(self, "MedStatix", T("Analysis name", "اسم التحليل"), text=self.ws_name)
        if ok and name.strip():
            self.workspaces[self.ws_idx]["name"] = name.strip()
            self._ws_refresh_ui()

    def close_analysis(self, confirm=True):
        if len(self.workspaces) < 2:
            return
        if confirm and self.entries and QMessageBox.question(
                self, "MedStatix", T(f"Close “{self.ws_name}”? Its results are removed (save it as a project first if needed).",
                                     f"إغلاق «{self.ws_name}»؟ ستُحذف نتائجه (احفظه كمشروع أولًا لو محتاجه).")) != QMessageBox.Yes:
            return
        del self.workspaces[self.ws_idx]
        self.ws_idx = max(0, self.ws_idx - 1)
        self._ws_restore(self.workspaces[self.ws_idx])
