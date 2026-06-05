#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Bonus Formula Simulator
=======================

会社業績・業務成果・業務態度などの変数を入力し、複数の賞与計算式に対する
想定ボーナスを一覧表示するGUIツールです。

特徴:
- 標準ライブラリのみで動作: tkinter / json / ast
- 計算式の追加・編集・削除・複製が可能
- 計算式と変数をJSONで保存/読込可能
- eval()を直接使わず、ASTベースの安全な式評価器を使用
- 変数の追加・削除にも対応

使い方:
    python bonus_formula_simulator.py

式で使える主な変数:
    base_bonus             基準賞与額
    operating_profit       対象期営業利益
    base_operating_profit  基準営業利益
    gross_profit           対象期総利益
    base_gross_profit      基準総利益
    performance            業務成果スコア
    attitude               業務態度スコア
    adjustment_factor      調整係数
    basic_salary           基本給
    base_months            基準支給月数
    company_factor         会社業績係数

式で使える関数:
    min, max, abs, round, floor, ceil, sqrt, log, exp, pow, clamp, iif
"""

from __future__ import annotations

import ast
import json
import math
import operator
import tkinter as tk
from dataclasses import asdict, dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Callable, Dict, List, Optional


APP_TITLE = "賞与計算式シミュレーター"
CONFIG_VERSION = 1


@dataclass
class Formula:
    name: str
    expression: str
    description: str = ""
    enabled: bool = True


DEFAULT_VARIABLES: Dict[str, float] = {
    "base_bonus": 1320000.0,
    "operating_profit": 3217.0,
    "base_operating_profit": 3833.0,
    "gross_profit": 5689.0,
    "base_gross_profit": 6222.0,
    "performance": 3.4,
    "attitude": 3.625,
    "adjustment_factor": 1.0,
    "basic_salary": 350000.0,
    "base_months": 3.0,
    "company_factor": 1.0,
}

VARIABLE_LABELS: Dict[str, str] = {
    "base_bonus": "基準賞与額",
    "operating_profit": "対象期営業利益",
    "base_operating_profit": "基準営業利益",
    "gross_profit": "対象期総利益",
    "base_gross_profit": "基準総利益",
    "performance": "業務成果スコア",
    "attitude": "業務態度スコア",
    "adjustment_factor": "調整係数",
    "basic_salary": "基本給",
    "base_months": "基準支給月数",
    "company_factor": "会社業績係数",
}

DEFAULT_FORMULAS: List[Formula] = [
    Formula(
        name="最有力: 営業利益連動×成果90%態度10%×調整係数",
        expression=(
            "base_bonus * (operating_profit / base_operating_profit) * "
            "(1 + 0.7683 * (0.9 * (performance - 3.4) + 0.1 * (attitude - 3.0))) * "
            "adjustment_factor"
        ),
        description=(
            "ここまでの検討で最有力とした式。"
            "2025上期を基準に、営業利益比率・成果重視の個人評価・調整係数で算出。"
        ),
    ),
    Formula(
        name="営業利益連動×成果80%態度20%×調整係数",
        expression=(
            "base_bonus * (operating_profit / base_operating_profit) * "
            "(1 + 0.7231 * (0.8 * (performance - 3.4) + 0.2 * (attitude - 3.0))) * "
            "adjustment_factor"
        ),
        description="態度の影響をやや大きく見たモデル。",
    ),
    Formula(
        name="営業利益連動×成果100%×調整係数",
        expression=(
            "base_bonus * (operating_profit / base_operating_profit) * "
            "(1 + 0.8195 * (performance - 3.4)) * "
            "adjustment_factor"
        ),
        description="賞与はほぼ成果で決まり、態度は賞与には効きにくいと見るモデル。",
    ),
    Formula(
        name="総利益連動×成果90%態度10%×調整係数",
        expression=(
            "base_bonus * (gross_profit / base_gross_profit) * "
            "(1 + 0.7683 * (0.9 * (performance - 3.4) + 0.1 * (attitude - 3.0))) * "
            "adjustment_factor"
        ),
        description="会社業績指標を営業利益ではなく総利益にした比較用モデル。",
    ),
    Formula(
        name="日本型: 基本給×月数×会社係数×個人評価×調整係数",
        expression=(
            "basic_salary * base_months * company_factor * "
            "(1 + 0.7683 * (0.9 * (performance - 3.4) + 0.1 * (attitude - 3.0))) * "
            "adjustment_factor"
        ),
        description="基本給と支給月数から計算する汎用モデル。",
    ),
    Formula(
        name="評価係数の直接確認",
        expression=(
            "(1 + 0.7683 * (0.9 * (performance - 3.4) + 0.1 * (attitude - 3.0)))"
        ),
        description="賞与額ではなく、最有力モデルの個人評価係数のみを出力。",
    ),
]


class SafeExpressionEvaluator:
    """ASTベースの安全な数式評価器。"""

    _BIN_OPS: Dict[type, Callable[[Any, Any], Any]] = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
    }

    _UNARY_OPS: Dict[type, Callable[[Any], Any]] = {
        ast.UAdd: operator.pos,
        ast.USub: operator.neg,
        ast.Not: operator.not_,
    }

    _COMPARE_OPS: Dict[type, Callable[[Any, Any], bool]] = {
        ast.Eq: operator.eq,
        ast.NotEq: operator.ne,
        ast.Lt: operator.lt,
        ast.LtE: operator.le,
        ast.Gt: operator.gt,
        ast.GtE: operator.ge,
    }

    def __init__(self, variables: Dict[str, float]):
        self.variables = variables
        self.functions: Dict[str, Callable[..., Any]] = {
            "min": min,
            "max": max,
            "abs": abs,
            "round": round,
            "floor": math.floor,
            "ceil": math.ceil,
            "sqrt": math.sqrt,
            "log": math.log,
            "exp": math.exp,
            "pow": pow,
            "clamp": lambda x, lo, hi: max(lo, min(hi, x)),
            "iif": lambda cond, a, b: a if cond else b,
        }
        self.constants = {"pi": math.pi, "e": math.e, "True": True, "False": False}

    def evaluate(self, expression: str) -> float:
        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError as exc:
            raise ValueError(f"構文エラー: {exc.msg}") from exc

        value = self._eval_node(tree.body)
        if isinstance(value, bool):
            return float(value)
        if not isinstance(value, (int, float)):
            raise ValueError("数値以外の結果です。")
        if not math.isfinite(float(value)):
            raise ValueError("計算結果が有限値ではありません。")
        return float(value)

    def _eval_node(self, node: ast.AST) -> Any:
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float, bool)):
                return node.value
            raise ValueError("数値・真偽値以外の定数は使えません。")

        if isinstance(node, ast.Num):  # pragma: no cover
            return node.n

        if isinstance(node, ast.Name):
            if node.id in self.variables:
                return self.variables[node.id]
            if node.id in self.constants:
                return self.constants[node.id]
            raise ValueError(f"未定義の変数です: {node.id}")

        if isinstance(node, ast.BinOp):
            op_type = type(node.op)
            if op_type not in self._BIN_OPS:
                raise ValueError(f"使用できない演算子です: {op_type.__name__}")
            return self._BIN_OPS[op_type](self._eval_node(node.left), self._eval_node(node.right))

        if isinstance(node, ast.UnaryOp):
            op_type = type(node.op)
            if op_type not in self._UNARY_OPS:
                raise ValueError(f"使用できない単項演算子です: {op_type.__name__}")
            return self._UNARY_OPS[op_type](self._eval_node(node.operand))

        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise ValueError("関数呼び出しは関数名のみ使用できます。")
            func_name = node.func.id
            if func_name not in self.functions:
                raise ValueError(f"使用できない関数です: {func_name}")
            if node.keywords:
                raise ValueError("キーワード引数は使用できません。")
            args = [self._eval_node(arg) for arg in node.args]
            try:
                return self.functions[func_name](*args)
            except Exception as exc:
                raise ValueError(f"関数 {func_name} の実行エラー: {exc}") from exc

        if isinstance(node, ast.Compare):
            left = self._eval_node(node.left)
            for op, comparator in zip(node.ops, node.comparators):
                op_type = type(op)
                if op_type not in self._COMPARE_OPS:
                    raise ValueError(f"使用できない比較演算子です: {op_type.__name__}")
                right = self._eval_node(comparator)
                if not self._COMPARE_OPS[op_type](left, right):
                    return False
                left = right
            return True

        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                return all(bool(self._eval_node(value)) for value in node.values)
            if isinstance(node.op, ast.Or):
                return any(bool(self._eval_node(value)) for value in node.values)
            raise ValueError("使用できない論理演算子です。")

        raise ValueError(f"使用できない式要素です: {type(node).__name__}")


class FormulaDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, formula: Optional[Formula] = None):
        super().__init__(master)
        self.title("計算式の編集" if formula else "計算式の追加")
        self.resizable(True, True)
        self.result: Optional[Formula] = None

        self.name_var = tk.StringVar(value=formula.name if formula else "")
        self.enabled_var = tk.BooleanVar(value=formula.enabled if formula else True)

        ttk.Label(self, text="式名").grid(row=0, column=0, sticky="w", padx=10, pady=(10, 4))
        name_entry = ttk.Entry(self, textvariable=self.name_var, width=80)
        name_entry.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10)

        ttk.Checkbutton(self, text="有効", variable=self.enabled_var).grid(row=2, column=0, sticky="w", padx=10, pady=6)

        ttk.Label(self, text="計算式").grid(row=3, column=0, sticky="w", padx=10, pady=(4, 4))
        self.expression_text = tk.Text(self, height=7, width=90, wrap="word")
        self.expression_text.grid(row=4, column=0, columnspan=2, sticky="nsew", padx=10)
        if formula:
            self.expression_text.insert("1.0", formula.expression)

        ttk.Label(self, text="説明").grid(row=5, column=0, sticky="w", padx=10, pady=(8, 4))
        self.description_text = tk.Text(self, height=4, width=90, wrap="word")
        self.description_text.grid(row=6, column=0, columnspan=2, sticky="nsew", padx=10)
        if formula:
            self.description_text.insert("1.0", formula.description)

        help_text = (
            "使用可能な関数: min, max, abs, round, floor, ceil, sqrt, log, exp, pow, clamp, iif\n"
            "例: base_bonus * (operating_profit / base_operating_profit) * adjustment_factor"
        )
        ttk.Label(self, text=help_text, foreground="#555").grid(row=7, column=0, columnspan=2, sticky="w", padx=10, pady=8)

        button_frame = ttk.Frame(self)
        button_frame.grid(row=8, column=0, columnspan=2, sticky="e", padx=10, pady=10)
        ttk.Button(button_frame, text="キャンセル", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(button_frame, text="OK", command=self._ok).pack(side="right", padx=4)

        self.columnconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)
        self.rowconfigure(6, weight=1)

        name_entry.focus_set()
        self.transient(master)
        self.grab_set()

    def _ok(self) -> None:
        name = self.name_var.get().strip()
        expression = self.expression_text.get("1.0", "end").strip()
        description = self.description_text.get("1.0", "end").strip()

        if not name:
            messagebox.showerror("入力エラー", "式名を入力してください。", parent=self)
            return
        if not expression:
            messagebox.showerror("入力エラー", "計算式を入力してください。", parent=self)
            return

        self.result = Formula(name=name, expression=expression, description=description, enabled=self.enabled_var.get())
        self.destroy()


class ScrollableFrame(ttk.Frame):
    def __init__(self, master: tk.Misc):
        super().__init__(master)
        self.canvas = tk.Canvas(self, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.inner.bind("<Configure>", lambda _event: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.window_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas.bind("<Configure>", self._resize_inner)

    def _resize_inner(self, event: tk.Event) -> None:
        self.canvas.itemconfigure(self.window_id, width=event.width)


class BonusSimulatorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1250x780")
        self.minsize(1050, 650)

        self.variables: Dict[str, tk.StringVar] = {
            key: tk.StringVar(value=self._format_number(value)) for key, value in DEFAULT_VARIABLES.items()
        }
        self.formulas: List[Formula] = [Formula(**asdict(f)) for f in DEFAULT_FORMULAS]
        self.last_results: List[Dict[str, Any]] = []

        self._build_ui()
        self.calculate_all()

    @staticmethod
    def _format_number(value: float) -> str:
        if float(value).is_integer():
            return str(int(value))
        return str(value)

    def _build_ui(self) -> None:
        main = ttk.PanedWindow(self, orient="horizontal")
        main.pack(fill="both", expand=True, padx=8, pady=8)

        left = ttk.Frame(main, width=360)
        right = ttk.Frame(main)
        main.add(left, weight=0)
        main.add(right, weight=1)

        self._build_variable_panel(left)
        self._build_formula_panel(right)
        self._build_menu()

    def _build_menu(self) -> None:
        menubar = tk.Menu(self)
        file_menu = tk.Menu(menubar, tearoff=False)
        file_menu.add_command(label="設定を保存...", command=self.save_config)
        file_menu.add_command(label="設定を読み込み...", command=self.load_config)
        file_menu.add_separator()
        file_menu.add_command(label="結果をCSV保存...", command=self.export_results_csv)
        file_menu.add_separator()
        file_menu.add_command(label="終了", command=self.destroy)
        menubar.add_cascade(label="ファイル", menu=file_menu)

        help_menu = tk.Menu(menubar, tearoff=False)
        help_menu.add_command(label="使える変数/関数", command=self.show_help)
        help_menu.add_command(label="初期値に戻す", command=self.reset_defaults)
        menubar.add_cascade(label="ヘルプ", menu=help_menu)
        self.config(menu=menubar)

    def _build_variable_panel(self, parent: ttk.Frame) -> None:
        header = ttk.Frame(parent)
        header.pack(fill="x")
        ttk.Label(header, text="入力変数", font=("", 13, "bold")).pack(side="left", pady=(0, 6))
        ttk.Button(header, text="計算", command=self.calculate_all).pack(side="right", padx=2)
        ttk.Button(header, text="変数追加", command=self.add_variable).pack(side="right", padx=2)

        self.variable_frame = ScrollableFrame(parent)
        self.variable_frame.pack(fill="both", expand=True)
        self._refresh_variable_entries()

        note = (
            "単位は任意ですが、営業利益・総利益は同じ単位で入力してください。\n"
            "例: 3833億円を基準にするなら対象期も億円で入力。"
        )
        ttk.Label(parent, text=note, foreground="#555", wraplength=330).pack(fill="x", pady=6)

    def _refresh_variable_entries(self) -> None:
        for child in self.variable_frame.inner.winfo_children():
            child.destroy()

        for row, key in enumerate(self.variables.keys()):
            label_text = VARIABLE_LABELS.get(key, key)
            ttk.Label(self.variable_frame.inner, text=f"{label_text}\n({key})").grid(row=row, column=0, sticky="w", padx=4, pady=4)
            entry = ttk.Entry(self.variable_frame.inner, textvariable=self.variables[key], width=20)
            entry.grid(row=row, column=1, sticky="ew", padx=4, pady=4)
            entry.bind("<Return>", lambda _event: self.calculate_all())

            if key not in DEFAULT_VARIABLES:
                ttk.Button(self.variable_frame.inner, text="削除", command=lambda k=key: self.remove_variable(k)).grid(
                    row=row, column=2, sticky="e", padx=4, pady=4
                )

        self.variable_frame.inner.columnconfigure(1, weight=1)

    def _build_formula_panel(self, parent: ttk.Frame) -> None:
        top = ttk.Frame(parent)
        top.pack(fill="x")
        ttk.Label(top, text="計算式と結果", font=("", 13, "bold")).pack(side="left")
        ttk.Button(top, text="追加", command=self.add_formula).pack(side="right", padx=2)
        ttk.Button(top, text="編集", command=self.edit_selected_formula).pack(side="right", padx=2)
        ttk.Button(top, text="複製", command=self.duplicate_selected_formula).pack(side="right", padx=2)
        ttk.Button(top, text="削除", command=self.delete_selected_formula).pack(side="right", padx=2)

        tree_frame = ttk.Frame(parent)
        tree_frame.pack(fill="both", expand=True, pady=8)
        columns = ("enabled", "name", "result", "error")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=15)
        self.tree.heading("enabled", text="有効")
        self.tree.heading("name", text="計算式名")
        self.tree.heading("result", text="想定ボーナス/結果")
        self.tree.heading("error", text="エラー")
        self.tree.column("enabled", width=55, anchor="center", stretch=False)
        self.tree.column("name", width=360)
        self.tree.column("result", width=180, anchor="e")
        self.tree.column("error", width=420)
        yscroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _event: self.edit_selected_formula())
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self.show_selected_formula_detail())

        bottom = ttk.PanedWindow(parent, orient="vertical")
        bottom.pack(fill="both", expand=True)
        detail_frame = ttk.LabelFrame(bottom, text="選択中の計算式")
        bottom.add(detail_frame, weight=1)
        self.detail_text = tk.Text(detail_frame, height=9, wrap="word")
        self.detail_text.pack(fill="both", expand=True, padx=6, pady=6)
        self.detail_text.configure(state="disabled")

        summary_frame = ttk.LabelFrame(bottom, text="結果サマリー")
        bottom.add(summary_frame, weight=1)
        self.summary_text = tk.Text(summary_frame, height=8, wrap="word")
        self.summary_text.pack(fill="both", expand=True, padx=6, pady=6)
        self.summary_text.configure(state="disabled")

    def _get_variables_as_float(self) -> Dict[str, float]:
        values: Dict[str, float] = {}
        errors: List[str] = []
        for key, var in self.variables.items():
            raw = var.get().strip().replace(",", "")
            try:
                values[key] = float(raw)
            except ValueError:
                errors.append(f"{key} = {var.get()}")
        if errors:
            raise ValueError("数値に変換できない変数があります:\n" + "\n".join(errors))
        return values

    def calculate_all(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.last_results = []
        try:
            values = self._get_variables_as_float()
        except ValueError as exc:
            messagebox.showerror("入力エラー", str(exc), parent=self)
            return
        evaluator = SafeExpressionEvaluator(values)
        for idx, formula in enumerate(self.formulas):
            enabled_mark = "○" if formula.enabled else "—"
            result_text = ""
            error_text = ""
            result_value: Optional[float] = None
            if formula.enabled:
                try:
                    result_value = evaluator.evaluate(formula.expression)
                    result_text = self._format_result(result_value)
                except Exception as exc:
                    error_text = str(exc)
            else:
                result_text = "無効"
            self.tree.insert("", "end", iid=str(idx), values=(enabled_mark, formula.name, result_text, error_text))
            self.last_results.append(
                {
                    "enabled": formula.enabled,
                    "name": formula.name,
                    "expression": formula.expression,
                    "description": formula.description,
                    "result": result_value,
                    "error": error_text,
                }
            )
        self.update_summary()
        if self.formulas:
            self.tree.selection_set("0")
            self.show_selected_formula_detail()

    @staticmethod
    def _format_result(value: float) -> str:
        if abs(value) >= 1000:
            return f"{value:,.0f}"
        return f"{value:,.6g}"

    def update_summary(self) -> None:
        enabled_success = [r for r in self.last_results if r["enabled"] and r["result"] is not None and not r["error"]]
        lines: List[str] = []
        if not enabled_success:
            lines.append("正常に計算できた式がありません。")
        else:
            bonus_like = [r for r in enabled_success if abs(float(r["result"])) >= 1000]
            target = bonus_like if bonus_like else enabled_success
            values = [float(r["result"]) for r in target]
            large = max(map(abs, values)) >= 1000
            fmt = (lambda v: f"{v:,.0f}") if large else (lambda v: f"{v:.6g}")
            lines.append(f"正常計算: {len(enabled_success)}件")
            lines.append(f"最小値: {fmt(min(values))}")
            lines.append(f"最大値: {fmt(max(values))}")
            lines.append(f"平均値: {fmt(sum(values) / len(values))}")
            lines.append("")
            lines.append("計算結果:")
            for r in enabled_success:
                lines.append(f"- {r['name']}: {self._format_result(float(r['result']))}")
        self.summary_text.configure(state="normal")
        self.summary_text.delete("1.0", "end")
        self.summary_text.insert("1.0", "\n".join(lines))
        self.summary_text.configure(state="disabled")

    def show_selected_formula_detail(self) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        idx = int(selection[0])
        if idx < 0 or idx >= len(self.formulas):
            return
        formula = self.formulas[idx]
        result = self.last_results[idx] if idx < len(self.last_results) else {}
        lines = [
            f"式名: {formula.name}",
            f"有効: {'はい' if formula.enabled else 'いいえ'}",
            "",
            "計算式:",
            formula.expression,
            "",
            "説明:",
            formula.description or "(なし)",
        ]
        if result:
            lines.extend(["", "直近の結果:", self._format_result(result["result"]) if result.get("result") is not None else "(なし)"])
            if result.get("error"):
                lines.extend(["", "エラー:", result["error"]])
        self.detail_text.configure(state="normal")
        self.detail_text.delete("1.0", "end")
        self.detail_text.insert("1.0", "\n".join(lines))
        self.detail_text.configure(state="disabled")

    def add_formula(self) -> None:
        dialog = FormulaDialog(self)
        self.wait_window(dialog)
        if dialog.result:
            self.formulas.append(dialog.result)
            self.calculate_all()

    def edit_selected_formula(self) -> None:
        idx = self._selected_formula_index()
        if idx is None:
            return
        dialog = FormulaDialog(self, self.formulas[idx])
        self.wait_window(dialog)
        if dialog.result:
            self.formulas[idx] = dialog.result
            self.calculate_all()
            self.tree.selection_set(str(idx))

    def duplicate_selected_formula(self) -> None:
        idx = self._selected_formula_index()
        if idx is None:
            return
        original = self.formulas[idx]
        copied = Formula(
            name=original.name + " コピー",
            expression=original.expression,
            description=original.description,
            enabled=original.enabled,
        )
        self.formulas.insert(idx + 1, copied)
        self.calculate_all()
        self.tree.selection_set(str(idx + 1))

    def delete_selected_formula(self) -> None:
        idx = self._selected_formula_index()
        if idx is None:
            return
        if not messagebox.askyesno("確認", "選択した計算式を削除しますか？", parent=self):
            return
        del self.formulas[idx]
        self.calculate_all()

    def _selected_formula_index(self) -> Optional[int]:
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("選択してください", "計算式を選択してください。", parent=self)
            return None
        return int(selection[0])

    def add_variable(self) -> None:
        name = simpledialog.askstring(
            "変数追加",
            "追加する変数名を入力してください。\n例: department_factor\n半角英数字とアンダースコアのみ推奨です。",
            parent=self,
        )
        if not name:
            return
        name = name.strip()
        if not name.isidentifier():
            messagebox.showerror("入力エラー", "Python識別子として有効な変数名にしてください。", parent=self)
            return
        if name in self.variables:
            messagebox.showerror("入力エラー", "同名の変数が既に存在します。", parent=self)
            return
        value = simpledialog.askfloat("初期値", f"{name} の初期値を入力してください。", parent=self)
        if value is None:
            return
        self.variables[name] = tk.StringVar(value=self._format_number(value))
        self._refresh_variable_entries()

    def remove_variable(self, key: str) -> None:
        if key in DEFAULT_VARIABLES:
            messagebox.showinfo("削除不可", "初期変数は削除できません。", parent=self)
            return
        if not messagebox.askyesno("確認", f"変数 {key} を削除しますか？", parent=self):
            return
        self.variables.pop(key, None)
        self._refresh_variable_entries()
        self.calculate_all()

    def save_config(self) -> None:
        try:
            variables = self._get_variables_as_float()
        except ValueError as exc:
            messagebox.showerror("入力エラー", str(exc), parent=self)
            return
        path = filedialog.asksaveasfilename(
            title="設定を保存",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        data = {"version": CONFIG_VERSION, "variables": variables, "formulas": [asdict(f) for f in self.formulas]}
        try:
            Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            messagebox.showerror("保存エラー", str(exc), parent=self)
            return
        messagebox.showinfo("保存完了", f"設定を保存しました:\n{path}", parent=self)

    def load_config(self) -> None:
        path = filedialog.askopenfilename(
            title="設定を読み込み",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            variables = data.get("variables", {})
            formulas = data.get("formulas", [])
            if not isinstance(variables, dict) or not isinstance(formulas, list):
                raise ValueError("JSON形式が不正です。")
            self.variables = {key: tk.StringVar(value=self._format_number(float(value))) for key, value in variables.items()}
            for key, value in DEFAULT_VARIABLES.items():
                self.variables.setdefault(key, tk.StringVar(value=self._format_number(value)))
            self.formulas = [Formula(**item) for item in formulas]
        except Exception as exc:
            messagebox.showerror("読込エラー", str(exc), parent=self)
            return
        self._refresh_variable_entries()
        self.calculate_all()
        messagebox.showinfo("読込完了", f"設定を読み込みました:\n{path}", parent=self)

    def export_results_csv(self) -> None:
        if not self.last_results:
            self.calculate_all()
        path = filedialog.asksaveasfilename(
            title="結果をCSV保存",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return

        def csv_escape(value: Any) -> str:
            text = "" if value is None else str(value)
            text = text.replace('"', '""')
            return f'"{text}"'

        lines = [",".join(["enabled", "name", "result", "error", "expression", "description"])]
        for r in self.last_results:
            lines.append(
                ",".join(
                    [
                        csv_escape(r["enabled"]),
                        csv_escape(r["name"]),
                        csv_escape("" if r["result"] is None else r["result"]),
                        csv_escape(r["error"]),
                        csv_escape(r["expression"]),
                        csv_escape(r["description"]),
                    ]
                )
            )
        try:
            Path(path).write_text("\n".join(lines), encoding="utf-8-sig")
        except Exception as exc:
            messagebox.showerror("保存エラー", str(exc), parent=self)
            return
        messagebox.showinfo("保存完了", f"結果をCSV保存しました:\n{path}", parent=self)

    def show_help(self) -> None:
        try:
            values = self._get_variables_as_float()
        except ValueError:
            values = {key: 0.0 for key in self.variables.keys()}
        variable_lines = [
            f"{key}: {VARIABLE_LABELS.get(key, key)} = {self._format_result(value)}" for key, value in values.items()
        ]
        help_message = (
            "【使用可能な変数】\n"
            + "\n".join(variable_lines)
            + "\n\n【使用可能な関数】\n"
            "min, max, abs, round, floor, ceil, sqrt, log, exp, pow, clamp, iif\n\n"
            "【例】\n"
            "base_bonus * (operating_profit / base_operating_profit) * adjustment_factor\n\n"
            "【条件分岐例】\n"
            "iif(operating_profit / base_operating_profit >= 0.8, base_bonus, 0)\n\n"
            "【上限下限例】\n"
            "base_bonus * clamp(company_factor, 0.6, 1.2)"
        )
        messagebox.showinfo("ヘルプ", help_message, parent=self)

    def reset_defaults(self) -> None:
        if not messagebox.askyesno("確認", "変数と計算式を初期値に戻しますか？", parent=self):
            return
        self.variables = {key: tk.StringVar(value=self._format_number(value)) for key, value in DEFAULT_VARIABLES.items()}
        self.formulas = [Formula(**asdict(f)) for f in DEFAULT_FORMULAS]
        self._refresh_variable_entries()
        self.calculate_all()


def main() -> None:
    app = BonusSimulatorApp()
    app.mainloop()


if __name__ == "__main__":
    main()
