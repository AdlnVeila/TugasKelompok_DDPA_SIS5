import csv
import json
import math
import random
import tkinter as tk
from dataclasses import asdict, dataclass
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional, Tuple


# ==============================================================================
# 1. DATA MODELS (OOP & Dataclasses)
# ==============================================================================
@dataclass
class Booth:
    booth_id: str
    name: str
    category: str
    needs_electricity: bool
    expected_visitors: int  # Skala 1 - 100 (estimasi tingkat keramaian)


class Grid:
    """Merepresentasikan denah bazar berbasis grid persegi dengan ukuran booth 1x1."""

    def __init__(self, rows: int, cols: int):
        self.rows = rows
        self.cols = cols
        self.cells: Dict[Tuple[int, int], Optional[Booth]] = {
            (r, c): None for r in range(rows) for c in range(cols)
        }
        self.power_outlets: List[Tuple[int, int]] = []
        self.entrances: List[Tuple[int, int]] = []

    def clear_booths(self):
        for pos in self.cells:
            self.cells[pos] = None

    def set_default_facilities(self):
        """Menempatkan titik stop kontak dan pintu masuk standar pada denah."""
        self.power_outlets = [
            (0, 0),
            (0, self.cols - 1),
            (self.rows - 1, 0),
            (self.rows - 1, self.cols - 1),
        ]
        mid_row = self.rows // 2
        mid_col = self.cols // 2
        self.entrances = [
            (mid_row, 0),
            (self.rows - 1, mid_col),
        ]

    def place_booths_randomly(self, booths: List[Booth]):
        self.clear_booths()
        all_positions = list(self.cells.keys())
        if len(booths) > len(all_positions):
            raise ValueError("Jumlah booth melebihi kapasitas sel grid!")
        chosen_positions = random.sample(all_positions, len(booths))
        for pos, booth in zip(chosen_positions, booths):
            self.cells[pos] = booth

    def clone(self) -> "Grid":
        new_grid = Grid(self.rows, self.cols)
        new_grid.cells = dict(self.cells)
        new_grid.power_outlets = list(self.power_outlets)
        new_grid.entrances = list(self.entrances)
        return new_grid

    def get_occupied_positions(self) -> List[Tuple[int, int]]:
        return [pos for pos, booth in self.cells.items() if booth is not None]

    def get_empty_positions(self) -> List[Tuple[int, int]]:
        return [pos for pos, booth in self.cells.items() if booth is None]


# ==============================================================================
# 2. SCORING SYSTEM (Sistem Penilaian Layout)
# ==============================================================================
class LayoutScorer:
    """Menghitung skor kualitas denah berdasarkan aturan penalti dan bonus."""

    def __init__(
        self,
        w_same_category: float = 25.0,
        w_electricity: float = 10.0,
        w_crowd_entrance: float = 15.0,
        w_spread_bonus: float = 8.0,
    ):
        self.w_same_category = w_same_category
        self.w_electricity = w_electricity
        self.w_crowd_entrance = w_crowd_entrance
        self.w_spread_bonus = w_spread_bonus

    @staticmethod
    def manhattan_dist(p1: Tuple[int, int], p2: Tuple[int, int]) -> int:
        return abs(p1[0] - p2[0]) + abs(p1[1] - p2[1])

    def evaluate(self, grid: Grid) -> Tuple[float, Dict[str, float]]:
        base_score = 1000.0
        penalty_category = 0.0
        penalty_electricity = 0.0
        penalty_crowd = 0.0
        bonus_spread = 0.0

        occupied = grid.get_occupied_positions()
        if not occupied:
            return 0.0, {
                "total": 0.0,
                "category_penalty": 0.0,
                "electricity_penalty": 0.0,
                "crowd_penalty": 0.0,
                "spread_bonus": 0.0,
            }

        # Aturan 1: Penalti jika booth kategori sejenis bersebelahan
        checked_pairs = set()
        for r, c in occupied:
            booth_a = grid.cells[(r, c)]
            neighbors = [(r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)]
            for nr, nc in neighbors:
                if (nr, nc) in grid.cells and grid.cells[(nr, nc)] is not None:
                    pair = tuple(sorted([(r, c), (nr, nc)]))
                    if pair not in checked_pairs:
                        checked_pairs.add(pair)
                        booth_b = grid.cells[(nr, nc)]
                        if booth_a.category.lower() == booth_b.category.lower():
                            penalty_category += self.w_same_category

        # Aturan 2: Penalti jarak ke stop kontak bagi booth yang butuh listrik
        if grid.power_outlets:
            for pos in occupied:
                booth = grid.cells[pos]
                if booth.needs_electricity:
                    min_dist = min(
                        self.manhattan_dist(pos, outlet)
                        for outlet in grid.power_outlets
                    )
                    penalty_electricity += min_dist * self.w_electricity

        # Aturan 3: Penalti kemacetan jika booth ramai dekat pintu masuk / jalur utama
        if grid.entrances:
            for pos in occupied:
                booth = grid.cells[pos]
                min_ent_dist = min(
                    self.manhattan_dist(pos, ent) for ent in grid.entrances
                )
                if min_ent_dist <= 2:
                    crowd_factor = booth.expected_visitors / 100.0
                    proximity_factor = 3 - min_ent_dist
                    penalty_crowd += (
                        crowd_factor * proximity_factor * self.w_crowd_entrance
                    )

        # Aturan 4 (Bonus): Persebaran booth merata (rata-rata jarak antarbooth)
        if len(occupied) > 1:
            total_pair_dist = 0
            pair_count = 0
            for i in range(len(occupied)):
                for j in range(i + 1, len(occupied)):
                    total_pair_dist += self.manhattan_dist(occupied[i], occupied[j])
                    pair_count += 1
            avg_dist = total_pair_dist / pair_count
            bonus_spread = avg_dist * self.w_spread_bonus

        total_score = (
            base_score
            - penalty_category
            - penalty_electricity
            - penalty_crowd
            + bonus_spread
        )

        breakdown = {
            "total": round(total_score, 2),
            "category_penalty": round(penalty_category, 2),
            "electricity_penalty": round(penalty_electricity, 2),
            "crowd_penalty": round(penalty_crowd, 2),
            "spread_bonus": round(bonus_spread, 2),
        }
        return round(total_score, 2), breakdown


# ==============================================================================
# 3. OPTIMIZER ENGINE (Hill Climbing & Simulated Annealing)
# ==============================================================================
class LayoutOptimizer:
    """Mengoptimalkan penempatan booth menggunakan Hill Climbing atau Simulated Annealing."""

    def __init__(self, scorer: LayoutScorer):
        self.scorer = scorer

    def _propose_neighbor(self, grid: Grid) -> Grid:
        candidate = grid.clone()
        occupied = candidate.get_occupied_positions()
        empty = candidate.get_empty_positions()

        if not occupied:
            return candidate

        # 50% peluang memindahkan booth ke slot kosong, 50% menukar posisi 2 booth
        if empty and (len(occupied) < 2 or random.random() < 0.5):
            src = random.choice(occupied)
            dst = random.choice(empty)
            candidate.cells[dst] = candidate.cells[src]
            candidate.cells[src] = None
        elif len(occupied) >= 2:
            pos1, pos2 = random.sample(occupied, 2)
            candidate.cells[pos1], candidate.cells[pos2] = (
                candidate.cells[pos2],
                candidate.cells[pos1],
            )
        return candidate

    def optimize_hill_climbing(
        self, initial_grid: Grid, iterations: int = 1000
    ) -> Tuple[Grid, List[float]]:
        current_grid = initial_grid.clone()
        current_score, _ = self.scorer.evaluate(current_grid)
        history = [current_score]

        for _ in range(iterations):
            neighbor = self._propose_neighbor(current_grid)
            neighbor_score, _ = self.scorer.evaluate(neighbor)

            if neighbor_score >= current_score:
                current_grid = neighbor
                current_score = neighbor_score
            history.append(current_score)

        return current_grid, history

    def optimize_simulated_annealing(
        self,
        initial_grid: Grid,
        iterations: int = 1500,
        initial_temp: float = 100.0,
        cooling_rate: float = 0.995,
    ) -> Tuple[Grid, List[float]]:
        current_grid = initial_grid.clone()
        current_score, _ = self.scorer.evaluate(current_grid)

        best_grid = current_grid.clone()
        best_score = current_score
        temp = initial_temp
        history = [best_score]

        for _ in range(iterations):
            neighbor = self._propose_neighbor(current_grid)
            neighbor_score, _ = self.scorer.evaluate(neighbor)
            delta = neighbor_score - current_score

            if delta > 0 or random.random() < math.exp(delta / max(temp, 1e-6)):
                current_grid = neighbor
                current_score = neighbor_score

                if current_score > best_score:
                    best_grid = current_grid.clone()
                    best_score = current_score

            temp *= cooling_rate
            history.append(best_score)

        return best_grid, history


# ==============================================================================
# 4. TKINTER GUI APPLICATION
# ==============================================================================
class BazaarOptimizerApp:
    CATEGORY_COLORS = {
        "Minuman": "#74C0FC",
        "Makanan": "#FFA94D",
        "Fashion": "#F783AC",
        "Kerajinan": "#63E6BE",
        "Teknologi": "#B197FC",
        "Jasa": "#FFE066",
    }
    DEFAULT_COLOR = "#CED4DA"

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Bazaar Layout Optimizer - Kelompok 5 DDP1")
        self.root.geometry("1150x720")
        self.root.minsize(1000, 650)

        self.rows_var = tk.IntVar(value=6)
        self.cols_var = tk.IntVar(value=6)
        self.algo_var = tk.StringVar(value="Simulated Annealing")
        self.iter_var = tk.IntVar(value=1500)

        self.w_cat_var = tk.DoubleVar(value=25.0)
        self.w_elec_var = tk.DoubleVar(value=10.0)
        self.w_crowd_var = tk.DoubleVar(value=15.0)
        self.w_spread_var = tk.DoubleVar(value=8.0)

        self.booths: List[Booth] = []
        self.grid_model = Grid(self.rows_var.get(), self.cols_var.get())
        self.grid_model.set_default_facilities()
        self.scorer = LayoutScorer()

        self._build_ui()
        self.load_sample_data()

    def _build_ui(self):
        main_pane = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        left_frame = ttk.Frame(main_pane, width=360)
        right_frame = ttk.Frame(main_pane)
        main_pane.add(left_frame, weight=1)
        main_pane.add(right_frame, weight=3)

        # --- PANEL KIRI ---
        file_box = ttk.LabelFrame(left_frame, text="1. Data Booth & File I/O", padding=10)
        file_box.pack(fill=tk.X, pady=(0, 8))

        btn_row1 = ttk.Frame(file_box)
        btn_row1.pack(fill=tk.X, pady=2)
        ttk.Button(btn_row1, text="Load Sample", command=self.load_sample_data).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 3)
        )
        ttk.Button(btn_row1, text="Import CSV/JSON", command=self.import_file).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=(3, 0)
        )

        btn_row2 = ttk.Frame(file_box)
        btn_row2.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(btn_row2, text="Export Layout JSON", command=self.export_json).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 3)
        )
        ttk.Button(
            btn_row2, text="Acak Penempatan", command=self.randomize_layout
        ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(3, 0))

        self.booth_count_lbl = ttk.Label(
            file_box, text="Total Booth Dimuat: 0", foreground="#495057"
        )
        self.booth_count_lbl.pack(anchor=tk.W, pady=(6, 0))

        grid_box = ttk.LabelFrame(left_frame, text="2. Konfigurasi Denah Grid", padding=10)
        grid_box.pack(fill=tk.X, pady=(0, 8))

        dim_frame = ttk.Frame(grid_box)
        dim_frame.pack(fill=tk.X)
        ttk.Label(dim_frame, text="Baris:").pack(side=tk.LEFT)
        ttk.Spinbox(
            dim_frame, from_=4, to=12, textvariable=self.rows_var, width=5
        ).pack(side=tk.LEFT, padx=(4, 12))
        ttk.Label(dim_frame, text="Kolom:").pack(side=tk.LEFT)
        ttk.Spinbox(
            dim_frame, from_=4, to=12, textvariable=self.cols_var, width=5
        ).pack(side=tk.LEFT, padx=(4, 12))
        ttk.Button(dim_frame, text="Terapkan", command=self.resize_grid).pack(
            side=tk.RIGHT
        )

        weight_box = ttk.LabelFrame(
            left_frame, text="3. Bobot Aturan Penilaian", padding=10
        )
        weight_box.pack(fill=tk.X, pady=(0, 8))

        self._add_slider(weight_box, "Penalti Kategori Sejenis:", self.w_cat_var, 0, 50)
        self._add_slider(weight_box, "Penalti Jarak Listrik:", self.w_elec_var, 0, 30)
        self._add_slider(weight_box, "Penalti Macet Pintu Masuk:", self.w_crowd_var, 0, 40)
        self._add_slider(weight_box, "Bonus Persebaran Merata:", self.w_spread_var, 0, 25)

        opt_box = ttk.LabelFrame(left_frame, text="4. Mesin Optimasi", padding=10)
        opt_box.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(opt_box, text="Algoritma:").pack(anchor=tk.W)
        algo_combo = ttk.Combobox(
            opt_box,
            textvariable=self.algo_var,
            values=["Simulated Annealing", "Hill Climbing"],
            state="readonly",
        )
        algo_combo.pack(fill=tk.X, pady=(2, 6))

        iter_row = ttk.Frame(opt_box)
        iter_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(iter_row, text="Iterasi:").pack(side=tk.LEFT)
        ttk.Spinbox(
            iter_row,
            from_=100,
            to=10000,
            increment=200,
            textvariable=self.iter_var,
            width=10,
        ).pack(side=tk.RIGHT)

        run_btn = tk.Button(
            opt_box,
            text="▶ JALANKAN OPTIMASI",
            bg="#2B8A3E",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief=tk.FLAT,
            pady=6,
            cursor="hand2",
            command=self.run_optimization,
        )
        run_btn.pack(fill=tk.X)

        score_box = ttk.LabelFrame(left_frame, text="5. Skor Kualitas Denah", padding=10)
        score_box.pack(fill=tk.BOTH, expand=True)

        self.total_score_lbl = ttk.Label(
            score_box,
            text="Skor Total: 0.00",
            font=("Segoe UI", 13, "bold"),
            foreground="#1864AB",
        )
        self.total_score_lbl.pack(anchor=tk.W, pady=(0, 4))

        self.breakdown_lbl = ttk.Label(
            score_box, text="", font=("Segoe UI", 9), justify=tk.LEFT
        )
        self.breakdown_lbl.pack(anchor=tk.W)

        # --- PANEL KANAN ---
        top_info = ttk.Frame(right_frame)
        top_info.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(
            top_info,
            text="Visualisasi Denah Bazar (Klik sel untuk detail)",
            font=("Segoe UI", 11, "bold"),
        ).pack(side=tk.LEFT)

        self.legend_frame = ttk.Frame(right_frame)
        self.legend_frame.pack(fill=tk.X, pady=(0, 6))
        self._build_legend()

        canvas_container = ttk.Frame(right_frame, relief=tk.SUNKEN, borderwidth=1)
        canvas_container.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(canvas_container, bg="#F8F9FA", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<Configure>", lambda e: self.draw_grid())
        self.canvas.bind("<Button-1>", self.on_canvas_click)

        detail_box = ttk.LabelFrame(
            right_frame, text="Inspeksi Sel Terpilih", padding=8
        )
        detail_box.pack(fill=tk.X, pady=(8, 0))
        self.cell_detail_lbl = ttk.Label(
            detail_box,
            text="Klik salah satu kotak pada denah untuk melihat detail booth & fasilitas.",
            font=("Segoe UI", 9),
        )
        self.cell_detail_lbl.pack(anchor=tk.W)

    def _add_slider(self, parent, label_text, var, min_val, max_val):
        frame = ttk.Frame(parent)
        frame.pack(fill=tk.X, pady=2)
        lbl = ttk.Label(frame, text=label_text, width=23)
        lbl.pack(side=tk.LEFT)

        val_lbl = ttk.Label(frame, text=f"{var.get():.0f}", width=4)
        val_lbl.pack(side=tk.RIGHT)

        def on_slide(v):
            val_lbl.config(text=f"{float(v):.0f}")
            self.recalculate_and_draw()

        scale = ttk.Scale(
            frame,
            from_=min_val,
            to=max_val,
            variable=var,
            orient=tk.HORIZONTAL,
            command=on_slide,
        )
        scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)

    def _build_legend(self):
        for widget in self.legend_frame.winfo_children():
            widget.destroy()

        for cat, color in self.CATEGORY_COLORS.items():
            item = ttk.Frame(self.legend_frame)
            item.pack(side=tk.LEFT, padx=(0, 10))
            swatch = tk.Canvas(item, width=14, height=14, highlightthickness=1)
            swatch.create_rectangle(0, 0, 14, 14, fill=color, outline="#495057")
            swatch.pack(side=tk.LEFT, padx=(0, 4))
            ttk.Label(item, text=cat, font=("Segoe UI", 8)).pack(side=tk.LEFT)

        ttk.Label(
            self.legend_frame,
            text=" |  ⚡ = Stop Kontak   🚪 = Pintu Masuk",
            font=("Segoe UI", 8, "bold"),
            foreground="#495057",
        ).pack(side=tk.LEFT, padx=(6, 0))

    def load_sample_data(self):
        sample_booths = [
            Booth("B01", "Kopi Kenangan", "Minuman", True, 90),
            Booth("B02", "Es Teh Nusantara", "Minuman", False, 75),
            Booth("B03", "Matcha Bar", "Minuman", True, 65),
            Booth("B04", "Jus Segar UI", "Minuman", True, 50),
            Booth("B05", "Ayam Geprek Mas", "Makanan", True, 95),
            Booth("B06", "Dimsum Mentai", "Makanan", True, 85),
            Booth("B07", "Takoyaki Express", "Makanan", True, 70),
            Booth("B08", "Roti Bakar 88", "Makanan", False, 55),
            Booth("B09", "Thrift Studio", "Fashion", False, 60),
            Booth("B10", "Batik Modern", "Fashion", False, 40),
            Booth("B11", "Totebag Lukis", "Fashion", False, 35),
            Booth("B12", "Gelang Rajut", "Kerajinan", False, 30),
            Booth("B13", "Keramik Mini", "Kerajinan", False, 25),
            Booth("B14", "Photo Booth 360", "Teknologi", True, 88),
            Booth("B15", "Cetak Stiker", "Teknologi", True, 45),
            Booth("B16", "Jasa Karikatur", "Jasa", False, 40),
        ]
        self.booths = sample_booths
        self.booth_count_lbl.config(
            text=f"Total Booth Dimuat: {len(self.booths)} booth"
        )
        self.randomize_layout()

    def resize_grid(self):
        r, c = self.rows_var.get(), self.cols_var.get()
        if len(self.booths) > r * c:
            messagebox.showwarning(
                "Kapasitas Tidak Cukup",
                f"Ukuran grid {r}x{c} ({r*c} sel) lebih kecil dari jumlah booth ({len(self.booths)}).",
            )
            return
        self.grid_model = Grid(r, c)
        self.grid_model.set_default_facilities()
        self.randomize_layout()

    def randomize_layout(self):
        if not self.booths:
            return
        if len(self.booths) > self.grid_model.rows * self.grid_model.cols:
            side = math.ceil(math.sqrt(len(self.booths) + 4))
            self.rows_var.set(side)
            self.cols_var.set(side)
            self.grid_model = Grid(side, side)
            self.grid_model.set_default_facilities()

        self.grid_model.place_booths_randomly(self.booths)
        self.recalculate_and_draw()

    def run_optimization(self):
        if not self.booths:
            messagebox.showinfo("Info", "Muat data booth terlebih dahulu.")
            return

        self._sync_scorer_weights()
        optimizer = LayoutOptimizer(self.scorer)
        iters = self.iter_var.get()
        algo = self.algo_var.get()

        if algo == "Hill Climbing":
            optimized_grid, _ = optimizer.optimize_hill_climbing(
                self.grid_model, iterations=iters
            )
        else:
            optimized_grid, _ = optimizer.optimize_simulated_annealing(
                self.grid_model, iterations=iters
            )

        self.grid_model = optimized_grid
        self.recalculate_and_draw()

    def _sync_scorer_weights(self):
        self.scorer.w_same_category = self.w_cat_var.get()
        self.scorer.w_electricity = self.w_elec_var.get()
        self.scorer.w_crowd_entrance = self.w_crowd_var.get()
        self.scorer.w_spread_bonus = self.w_spread_var.get()

    def recalculate_and_draw(self):
        self._sync_scorer_weights()
        score, detail = self.scorer.evaluate(self.grid_model)
        self.total_score_lbl.config(text=f"Skor Total: {score:.2f}")
        self.breakdown_lbl.config(
            text=(
                f"• Skor Dasar: +1000.00\n"
                f"• Penalti Sejenis: -{detail['category_penalty']:.2f}\n"
                f"• Penalti Listrik: -{detail['electricity_penalty']:.2f}\n"
                f"• Penalti Kemacetan: -{detail['crowd_penalty']:.2f}\n"
                f"• Bonus Persebaran: +{detail['spread_bonus']:.2f}"
            )
        )
        self.draw_grid()

    def draw_grid(self):
        self.canvas.delete("all")
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        if w < 50 or h < 50:
            return

        rows, cols = self.grid_model.rows, self.grid_model.cols
        pad = 24
        cell_w = (w - 2 * pad) / cols
        cell_h = (h - 2 * pad) / rows

        self._cell_geometry = (pad, cell_w, cell_h)

        for r in range(rows):
            for c in range(cols):
                x1 = pad + c * cell_w
                y1 = pad + r * cell_h
                x2 = x1 + cell_w
                y2 = y1 + cell_h

                booth = self.grid_model.cells[(r, c)]
                is_outlet = (r, c) in self.grid_model.power_outlets
                is_entrance = (r, c) in self.grid_model.entrances

                if booth:
                    fill_color = self.CATEGORY_COLORS.get(
                        booth.category, self.DEFAULT_COLOR
                    )
                else:
                    fill_color = "#FFFFFF"

                outline_color = "#2B8A3E" if is_entrance else "#868E96"
                outline_width = 3 if is_entrance else 1

                self.canvas.create_rectangle(
                    x1 + 2,
                    y1 + 2,
                    x2 - 2,
                    y2 - 2,
                    fill=fill_color,
                    outline=outline_color,
                    width=outline_width,
                )

                self.canvas.create_text(
                    x1 + 8,
                    y1 + 8,
                    text=f"({r},{c})",
                    anchor=tk.NW,
                    font=("Segoe UI", 7),
                    fill="#495057",
                )

                badges = ""
                if is_outlet:
                    badges += "⚡"
                if is_entrance:
                    badges += "🚪"
                if badges:
                    self.canvas.create_text(
                        x2 - 8,
                        y1 + 8,
                        text=badges,
                        anchor=tk.NE,
                        font=("Segoe UI", 9),
                    )

                if booth:
                    elec_mark = " [⚡]" if booth.needs_electricity else ""
                    self.canvas.create_text(
                        (x1 + x2) / 2,
                        (y1 + y2) / 2 - 4,
                        text=f"{booth.name}\n({booth.category}){elec_mark}",
                        font=("Segoe UI", 8, "bold"),
                        fill="#212529",
                        justify=tk.CENTER,
                        width=max(cell_w - 14, 30),
                    )
                    self.canvas.create_text(
                        (x1 + x2) / 2,
                        y2 - 10,
                        text=f"Pengunjung: {booth.expected_visitors}",
                        font=("Segoe UI", 7),
                        fill="#343A40",
                    )
                else:
                    label_kosong = "Pintu Masuk" if is_entrance else "Kosong"
                    self.canvas.create_text(
                        (x1 + x2) / 2,
                        (y1 + y2) / 2,
                        text=label_kosong,
                        font=("Segoe UI", 8, "italic"),
                        fill="#ADB5BD",
                    )

    def on_canvas_click(self, event):
        if not hasattr(self, "_cell_geometry"):
            return
        pad, cell_w, cell_h = self._cell_geometry
        c = int((event.x - pad) // cell_w)
        r = int((event.y - pad) // cell_h)

        if 0 <= r < self.grid_model.rows and 0 <= c < self.grid_model.cols:
            booth = self.grid_model.cells[(r, c)]
            is_outlet = (r, c) in self.grid_model.power_outlets
            is_entrance = (r, c) in self.grid_model.entrances

            fasilitas = []
            if is_outlet:
                fasilitas.append("Stop Kontak (⚡)")
            if is_entrance:
                fasilitas.append("Pintu Masuk / Jalur Utama (🚪)")
            fas_str = ", ".join(fasilitas) if fasilitas else "Tidak ada"

            if booth:
                dist_outlet = min(
                    LayoutScorer.manhattan_dist((r, c), o)
                    for o in self.grid_model.power_outlets
                )
                self.cell_detail_lbl.config(
                    text=(
                        f"Sel ({r},{c}) | Booth: {booth.name} [{booth.booth_id}] | "
                        f"Kategori: {booth.category} | Butuh Listrik: {'Ya' if booth.needs_electricity else 'Tidak'} "
                        f"(Jarak ke stop kontak: {dist_outlet} sel) | Estimasi Pengunjung: {booth.expected_visitors}/100 | "
                        f"Fasilitas Sel: {fas_str}"
                    )
                )
            else:
                self.cell_detail_lbl.config(
                    text=f"Sel ({r},{c}) | Status: Kosong | Fasilitas Sel: {fas_str}"
                )

    def import_file(self):
        filepath = filedialog.askopenfilename(
            title="Pilih File Daftar Booth (CSV atau JSON)",
            filetypes=[("Supported Files", "*.csv *.json"), ("CSV", "*.csv"), ("JSON", "*.json")],
        )
        if not filepath:
            return

        try:
            loaded_booths = []
            if filepath.lower().endswith(".csv"):
                with open(filepath, mode="r", encoding="utf-8-sig") as f:
                    reader = csv.DictReader(f)
                    for idx, row in enumerate(reader, start=1):
                        loaded_booths.append(
                            Booth(
                                booth_id=row.get("booth_id", f"B{idx:02d}"),
                                name=row["name"],
                                category=row["category"],
                                needs_electricity=str(row["needs_electricity"]).strip().lower()
                                in ("true", "1", "ya", "yes"),
                                expected_visitors=int(row["expected_visitors"]),
                            )
                        )
            elif filepath.lower().endswith(".json"):
                with open(filepath, mode="r", encoding="utf-8") as f:
                    data = json.load(f)
                    items = data.get("booths", data) if isinstance(data, dict) else data
                    for idx, item in enumerate(items, start=1):
                        loaded_booths.append(
                            Booth(
                                booth_id=item.get("booth_id", f"B{idx:02d}"),
                                name=item["name"],
                                category=item["category"],
                                needs_electricity=bool(item["needs_electricity"]),
                                expected_visitors=int(item["expected_visitors"]),
                            )
                        )

            if not loaded_booths:
                raise ValueError("File tidak berisi data booth.")

            self.booths = loaded_booths
            self.booth_count_lbl.config(
                text=f"Total Booth Dimuat: {len(self.booths)} booth"
            )
            self.randomize_layout()
            messagebox.showinfo(
                "Berhasil", f"Berhasil memuat {len(self.booths)} booth dari file."
            )
        except Exception as e:
            messagebox.showerror("Gagal Memuat File", f"Terjadi kesalahan:\n{e}")

    def export_json(self):
        filepath = filedialog.asksaveasfilename(
            title="Simpan Hasil Layout ke JSON",
            defaultextension=".json",
            filetypes=[("JSON File", "*.json")],
            initialfile="optimized_bazaar_layout.json",
        )
        if not filepath:
            return

        score, breakdown = self.scorer.evaluate(self.grid_model)
        placements = []
        for (r, c), booth in self.grid_model.cells.items():
            if booth is not None:
                placements.append(
                    {
                        "row": r,
                        "col": c,
                        "booth": asdict(booth),
                    }
                )

        output_data = {
            "grid_size": {"rows": self.grid_model.rows, "cols": self.grid_model.cols},
            "power_outlets": self.grid_model.power_outlets,
            "entrances": self.grid_model.entrances,
            "score_summary": breakdown,
            "placements": placements,
        }

        try:
            with open(filepath, mode="w", encoding="utf-8") as f:
                json.dump(output_data, f, indent=2, ensure_ascii=False)
            messagebox.showinfo("Tersimpan", f"Layout berhasil disimpan ke:\n{filepath}")
        except Exception as e:
            messagebox.showerror("Gagal Menyimpan", f"Terjadi kesalahan:\n{e}")


if __name__ == "__main__":
    root = tk.Tk()
    app = BazaarOptimizerApp(root)
    root.mainloop()