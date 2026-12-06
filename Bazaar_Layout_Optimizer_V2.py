import csv
import json
import math
import platform
import random
import tkinter as tk
from dataclasses import asdict, dataclass
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional, Set, Tuple


# ==============================================================================
# 1. DATA MODELS (OOP & Dataclasses)
# ==============================================================================
@dataclass
class Booth:
    booth_id: str
    name: str
    category: str
    needs_electricity: bool
    expected_visitors: int  # Bebas (jumlah estimasi pengunjung, misal 20, 150, 500)


class Grid:
    """Merepresentasikan denah bazar berbasis grid dengan dimensi fisik (m/cm)."""

    def __init__(self, rows: int, cols: int):
        self.rows = rows
        self.cols = cols
        self.cells: Dict[Tuple[int, int], Optional[Booth]] = {
            (r, c): None for r in range(rows) for c in range(cols)
        }
        self.power_outlets: Set[Tuple[int, int]] = set()
        self.entrances: Set[Tuple[int, int]] = set()
        self.blocked_cells: Set[Tuple[int, int]] = set()

    def clear_booths(self):
        for pos in self.cells:
            self.cells[pos] = None

    def set_default_facilities(self):
        """Menempatkan titik stop kontak dan pintu masuk standar pada denah."""
        self.power_outlets = {
            (0, 0),
            (0, self.cols - 1),
            (self.rows - 1, 0),
            (self.rows - 1, self.cols - 1),
        }
        mid_row = self.rows // 2
        mid_col = self.cols // 2
        self.entrances = {
            (mid_row, 0),
            (self.rows - 1, mid_col),
        }
        self.blocked_cells = set()

    def get_available_positions(self) -> List[Tuple[int, int]]:
        """Sel yang valid untuk ditempati booth (bukan area terlarang & bukan pintu masuk)."""
        return [
            pos
            for pos in self.cells.keys()
            if pos not in self.blocked_cells and pos not in self.entrances
        ]

    def place_booths_randomly(self, booths: List[Booth]):
        self.clear_booths()
        valid_positions = self.get_available_positions()
        if len(booths) > len(valid_positions):
            raise ValueError(
                f"Jumlah booth ({len(booths)}) melebihi kapasitas sel tersedia ({len(valid_positions)})!"
            )
        chosen_positions = random.sample(valid_positions, len(booths))
        for pos, booth in zip(chosen_positions, booths):
            self.cells[pos] = booth

    def clone(self) -> "Grid":
        new_grid = Grid(self.rows, self.cols)
        new_grid.cells = dict(self.cells)
        new_grid.power_outlets = set(self.power_outlets)
        new_grid.entrances = set(self.entrances)
        new_grid.blocked_cells = set(self.blocked_cells)
        return new_grid

    def get_occupied_positions(self) -> List[Tuple[int, int]]:
        return [pos for pos, booth in self.cells.items() if booth is not None]

    def get_empty_positions(self) -> List[Tuple[int, int]]:
        return [
            pos
            for pos, booth in self.cells.items()
            if booth is None
            and pos not in self.blocked_cells
            and pos not in self.entrances
        ]


# ==============================================================================
# 2. SCORING SYSTEM (Sistem Penilaian Layout)
# ==============================================================================
class LayoutScorer:
    """Menghitung skor kualitas denah berdasarkan aturan penalti dan bonus."""

    DEFAULT_WEIGHTS = {
        "same_category": 25.0,
        "electricity": 10.0,
        "crowd_entrance": 15.0,
        "spread_bonus": 8.0,
    }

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

        max_visitors = max(grid.cells[pos].expected_visitors for pos in occupied)
        max_visitors = max(max_visitors, 1)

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

        # Aturan 3: Penalti kemacetan jika booth ramai dekat pintu masuk
        if grid.entrances:
            for pos in occupied:
                booth = grid.cells[pos]
                min_ent_dist = min(
                    self.manhattan_dist(pos, ent) for ent in grid.entrances
                )
                if min_ent_dist <= 2:
                    crowd_factor = booth.expected_visitors / max_visitors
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
# 4. HELPER: HEATMAP COLOR & SCROLLABLE FRAME
# ==============================================================================
def get_heatmap_color(visitors: int, min_v: int, max_v: int) -> str:
    """Gradasi halus Hijau -> Kuning -> Merah berdasarkan normalisasi Min-Max."""
    if max_v == min_v:
        t = 0.5
    else:
        t = (visitors - min_v) / (max_v - min_v)
    t = max(0.0, min(1.0, t))

    # Hijau (64, 192, 87) -> Kuning (255, 212, 59) -> Merah (224, 49, 49)
    if t < 0.5:
        ratio = t / 0.5
        r = int(64 + (255 - 64) * ratio)
        g = int(192 + (212 - 192) * ratio)
        b = int(87 + (59 - 87) * ratio)
    else:
        ratio = (t - 0.5) / 0.5
        r = int(255 + (224 - 255) * ratio)
        g = int(212 + (49 - 212) * ratio)
        b = int(59 + (49 - 59) * ratio)

    return f"#{r:02x}{g:02x}{b:02x}"


def create_scrollable_frame(parent) -> ttk.Frame:
    """Membuat panel yang bisa di-scroll menggunakan mousewheel (macOS/Windows/Linux)."""
    canvas = tk.Canvas(parent, highlightthickness=0)
    scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
    scrollable_frame = ttk.Frame(canvas, padding=(0, 0, 6, 0))

    scrollable_frame.bind(
        "<Configure>",
        lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
    )

    window_id = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)

    canvas.bind(
        "<Configure>",
        lambda e: canvas.itemconfig(window_id, width=e.width),
    )

    def _on_mousewheel(event):
        if platform.system() == "Darwin":  # macOS
            canvas.yview_scroll(int(-1 * event.delta), "units")
        else:  # Windows
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _bind_mousewheel(event):
        canvas.bind_all("<MouseWheel>", _on_mousewheel)
        canvas.bind_all("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
        canvas.bind_all("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))

    def _unbind_mousewheel(event):
        canvas.unbind_all("<MouseWheel>")
        canvas.unbind_all("<Button-4>")
        canvas.unbind_all("<Button-5>")

    canvas.bind("<Enter>", _bind_mousewheel)
    canvas.bind("<Leave>", _unbind_mousewheel)

    canvas.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")
    return scrollable_frame


# ==============================================================================
# 5. TKINTER GUI APPLICATION (V2)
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
        self.root.title("Bazaar Layout Optimizer V2 - Kelompok 5 DDP1")
        self.root.geometry("1220x760")
        self.root.minsize(1050, 650)

        # Variabel dimensi fisik (meter / cm)
        self.unit_var = tk.StringVar(value="m")
        self.area_length_var = tk.DoubleVar(value=18.0)  # Panjang (Baris)
        self.area_width_var = tk.DoubleVar(value=18.0)   # Lebar (Kolom)
        self.booth_length_var = tk.DoubleVar(value=3.0)
        self.booth_width_var = tk.DoubleVar(value=3.0)

        # Variabel jumlah stop kontak cepat
        self.outlet_count_var = tk.IntVar(value=4)

        # Variabel mode klik & tampilan
        self.click_mode_var = tk.StringVar(value="inspect")
        self.view_mode_var = tk.StringVar(value="category")

        # Variabel optimasi & bobot
        self.algo_var = tk.StringVar(value="Simulated Annealing")
        self.iter_var = tk.IntVar(value=1500)
        self.custom_weight_var = tk.BooleanVar(value=False)

        self.w_cat_var = tk.DoubleVar(value=LayoutScorer.DEFAULT_WEIGHTS["same_category"])
        self.w_elec_var = tk.DoubleVar(value=LayoutScorer.DEFAULT_WEIGHTS["electricity"])
        self.w_crowd_var = tk.DoubleVar(value=LayoutScorer.DEFAULT_WEIGHTS["crowd_entrance"])
        self.w_spread_var = tk.DoubleVar(value=LayoutScorer.DEFAULT_WEIGHTS["spread_bonus"])

        self.booths: List[Booth] = []
        self.grid_model = Grid(6, 6)
        self.grid_model.set_default_facilities()
        self.scorer = LayoutScorer()

        self._build_ui()
        self.load_sample_data()

    def _build_ui(self):
        main_pane = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        left_container = ttk.Frame(main_pane, width=385)
        right_frame = ttk.Frame(main_pane)
        main_pane.add(left_container, weight=1)
        main_pane.add(right_frame, weight=3)

        # Panel Kiri Scrollable
        left_frame = create_scrollable_frame(left_container)

        # --- 1. DATA BOOTH & FILE I/O ---
        file_box = ttk.LabelFrame(left_frame, text="1. Data Booth & File I/O", padding=8)
        file_box.pack(fill=tk.X, pady=(0, 8))

        btn_row1 = ttk.Frame(file_box)
        btn_row1.pack(fill=tk.X, pady=2)
        ttk.Button(btn_row1, text="Kelola / Input Booth", command=self.open_booth_manager).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 3)
        )
        ttk.Button(btn_row1, text="Load Sample", command=self.load_sample_data).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=(3, 0)
        )

        btn_row2 = ttk.Frame(file_box)
        btn_row2.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(btn_row2, text="Import CSV/JSON", command=self.import_file).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 3)
        )
        ttk.Button(btn_row2, text="Export JSON", command=self.export_json).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=(3, 0)
        )

        ttk.Button(file_box, text="Acak Penempatan Booth", command=self.randomize_layout).pack(
            fill=tk.X, pady=(4, 0)
        )

        tk.Button(
            file_box, text = "Clean all booth", 
            bg="#DA3D3D",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief=tk.FLAT,
            pady=4,
            cursor="hand2",
            command=self.clear_all_booths).pack(fill=tk.X, pady=(4, 0))

        self.booth_count_lbl = ttk.Label(
            file_box, text="Total Booth Dimuat: 0", foreground="#495057"
        )
        self.booth_count_lbl.pack(anchor=tk.W, pady=(6, 0))

        # --- 2. DIMENSI AREA & BOOTH (METER / CM) ---
        dim_box = ttk.LabelFrame(left_frame, text="2. Ukuran Area & Booth (m / cm)", padding=8)
        dim_box.pack(fill=tk.X, pady=(0, 8))

        unit_row = ttk.Frame(dim_box)
        unit_row.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(unit_row, text="Satuan:").pack(side=tk.LEFT)
        ttk.Radiobutton(unit_row, text="Meter (m)", variable=self.unit_var, value="m").pack(
            side=tk.LEFT, padx=(8, 6)
        )
        ttk.Radiobutton(unit_row, text="Sentimeter (cm)", variable=self.unit_var, value="cm").pack(
            side=tk.LEFT
        )

        area_row = ttk.Frame(dim_box)
        area_row.pack(fill=tk.X, pady=2)
        ttk.Label(area_row, text="Area (P x L):", width=13).pack(side=tk.LEFT)
        ttk.Entry(area_row, textvariable=self.area_length_var, width=7).pack(side=tk.LEFT)
        ttk.Label(area_row, text=" x ").pack(side=tk.LEFT)
        ttk.Entry(area_row, textvariable=self.area_width_var, width=7).pack(side=tk.LEFT)

        booth_row = ttk.Frame(dim_box)
        booth_row.pack(fill=tk.X, pady=2)
        ttk.Label(booth_row, text="Booth (P x L):", width=13).pack(side=tk.LEFT)
        ttk.Entry(booth_row, textvariable=self.booth_length_var, width=7).pack(side=tk.LEFT)
        ttk.Label(booth_row, text=" x ").pack(side=tk.LEFT)
        ttk.Entry(booth_row, textvariable=self.booth_width_var, width=7).pack(side=tk.LEFT)

        ttk.Button(dim_box, text="Terapkan Ukuran ke Grid", command=self.apply_dimensions).pack(
            fill=tk.X, pady=(6, 2)
        )
        self.grid_info_lbl = ttk.Label(
            dim_box,
            text="Grid Aktif: 6 x 6 (36 sel)",
            foreground="#1864AB",
            font=("Segoe UI", 8, "bold"),
        )
        self.grid_info_lbl.pack(anchor=tk.W)

        # --- 3. EDITOR FASILITAS & AREA TERLARANG ---
        edit_box = ttk.LabelFrame(left_frame, text="3. Edit Denah (Klik Kotak di Kanan)", padding=8)
        edit_box.pack(fill=tk.X, pady=(0, 8))

        modes = [
            ("Inspeksi Detail Sel", "inspect"),
            ("Pasang/Hapus Pintu Masuk (🚪)", "entrance"),
            ("Pasang/Hapus Stop Kontak (⚡)", "outlet"),
            ("Tandai Area Kosong / Terlarang (🚫)", "blocked"),
        ]
        for text, val in modes:
            ttk.Radiobutton(edit_box, text=text, variable=self.click_mode_var, value=val).pack(
                anchor=tk.W, pady=1
            )

        outlet_row = ttk.Frame(edit_box)
        outlet_row.pack(fill=tk.X, pady=(6, 0))
        ttk.Label(outlet_row, text="Acak Jml Stop Kontak:").pack(side=tk.LEFT)
        ttk.Spinbox(outlet_row, from_=0, to=50, textvariable=self.outlet_count_var, width=5).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Button(outlet_row, text="Set", width=5, command=self.randomize_outlets).pack(
            side=tk.RIGHT
        )

        # --- 4. BOBOT ATURAN (OPSIONAL / DEFAULT) ---
        weight_box = ttk.LabelFrame(left_frame, text="4. Bobot Penilaian", padding=8)
        weight_box.pack(fill=tk.X, pady=(0, 8))

        chk_row = ttk.Frame(weight_box)
        chk_row.pack(fill=tk.X)
        ttk.Checkbutton(
            chk_row,
            text="Atur Bobot Manual (Opsional)",
            variable=self.custom_weight_var,
            command=self._toggle_weight_sliders,
        ).pack(side=tk.LEFT)
        ttk.Button(chk_row, text="Default", width=8, command=self.reset_default_weights).pack(
            side=tk.RIGHT
        )

        self.slider_container = ttk.Frame(weight_box)
        self.slider_val_labels = []
        self._add_slider(self.slider_container, "Penalti Sejenis:", self.w_cat_var, 0, 50)
        self._add_slider(self.slider_container, "Penalti Listrik:", self.w_elec_var, 0, 30)
        self._add_slider(self.slider_container, "Penalti Pintu:", self.w_crowd_var, 0, 40)
        self._add_slider(self.slider_container, "Bonus Sebaran:", self.w_spread_var, 0, 25)

        # --- 5. MESIN OPTIMASI ---
        opt_box = ttk.LabelFrame(left_frame, text="5. Mesin Optimasi", padding=8)
        opt_box.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(opt_box, text="Algoritma:").pack(anchor=tk.W)
        ttk.Combobox(
            opt_box,
            textvariable=self.algo_var,
            values=["Simulated Annealing", "Hill Climbing"],
            state="readonly",
        ).pack(fill=tk.X, pady=(2, 6))

        iter_row = ttk.Frame(opt_box)
        iter_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(iter_row, text="Iterasi:").pack(side=tk.LEFT)
        ttk.Spinbox(
            iter_row, from_=100, to=10000, increment=200, textvariable=self.iter_var, width=10
        ).pack(side=tk.RIGHT)

        tk.Button(
            opt_box,
            text="▶ JALANKAN OPTIMASI",
            bg="#2B8A3E",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief=tk.FLAT,
            pady=6,
            cursor="hand2",
            command=self.run_optimization,
        ).pack(fill=tk.X)

        # --- 6. SKOR KUALITAS DENAH ---
        score_box = ttk.LabelFrame(left_frame, text="6. Skor Kualitas Denah", padding=8)
        score_box.pack(fill=tk.X, pady=(0, 8))

        self.total_score_lbl = ttk.Label(
            score_box,
            text="Skor Total: 0.00",
            font=("Segoe UI", 12, "bold"),
            foreground="#1864AB",
        )
        self.total_score_lbl.pack(anchor=tk.W, pady=(0, 4))

        self.breakdown_lbl = ttk.Label(
            score_box, text="", font=("Segoe UI", 9), justify=tk.LEFT
        )
        self.breakdown_lbl.pack(anchor=tk.W)

        # ================= PANEL KANAN =================
        top_bar = ttk.Frame(right_frame)
        top_bar.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(
            top_bar,
            text="Visualisasi Denah Bazar",
            font=("Segoe UI", 11, "bold"),
        ).pack(side=tk.LEFT)

        # Toggle Tampilan: Kategori vs Heatmap
        view_frame = ttk.Frame(top_bar)
        view_frame.pack(side=tk.RIGHT)
        ttk.Label(view_frame, text="Tampilan:", font=("Segoe UI", 9, "bold")).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Radiobutton(
            view_frame,
            text="Jenis Toko (Kategori)",
            variable=self.view_mode_var,
            value="category",
            command=self._on_view_mode_change,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Radiobutton(
            view_frame,
            text="Heatmap Pengunjung",
            variable=self.view_mode_var,
            value="heatmap",
            command=self._on_view_mode_change,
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

        detail_box = ttk.LabelFrame(right_frame, text="Inspeksi Sel Terpilih", padding=8)
        detail_box.pack(fill=tk.X, pady=(8, 0))
        self.cell_detail_lbl = ttk.Label(
            detail_box,
            text="Klik salah satu kotak pada denah untuk melihat detail atau mengedit fasilitas.",
            font=("Segoe UI", 9),
        )
        self.cell_detail_lbl.pack(anchor=tk.W)

    def _toggle_weight_sliders(self):
        if self.custom_weight_var.get():
            self.slider_container.pack(fill=tk.X, pady=(6, 0))
        else:
            self.slider_container.pack_forget()

    def reset_default_weights(self):
        self.w_cat_var.set(LayoutScorer.DEFAULT_WEIGHTS["same_category"])
        self.w_elec_var.set(LayoutScorer.DEFAULT_WEIGHTS["electricity"])
        self.w_crowd_var.set(LayoutScorer.DEFAULT_WEIGHTS["crowd_entrance"])
        self.w_spread_var.set(LayoutScorer.DEFAULT_WEIGHTS["spread_bonus"])
        for lbl, var in self.slider_val_labels:
            lbl.config(text=f"{var.get():.0f}")
        self.recalculate_and_draw()

    def _add_slider(self, parent, label_text, var, min_val, max_val):
        frame = ttk.Frame(parent)
        frame.pack(fill=tk.X, pady=2)
        ttk.Label(frame, text=label_text, width=16).pack(side=tk.LEFT)

        val_lbl = ttk.Label(frame, text=f"{var.get():.0f}", width=4)
        val_lbl.pack(side=tk.RIGHT)
        self.slider_val_labels.append((val_lbl, var))

        def on_slide(v):
            val_lbl.config(text=f"{float(v):.0f}")
            self.recalculate_and_draw()

        ttk.Scale(
            frame,
            from_=min_val,
            to=max_val,
            variable=var,
            orient=tk.HORIZONTAL,
            command=on_slide,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)

    def _on_view_mode_change(self):
        self._build_legend()
        self.draw_grid()

    def _build_legend(self):
        for widget in self.legend_frame.winfo_children():
            widget.destroy()

        if self.view_mode_var.get() == "category":
            for cat, color in self.CATEGORY_COLORS.items():
                item = ttk.Frame(self.legend_frame)
                item.pack(side=tk.LEFT, padx=(0, 8))
                swatch = tk.Canvas(item, width=14, height=14, highlightthickness=1)
                swatch.create_rectangle(0, 0, 14, 14, fill=color, outline="#495057")
                swatch.pack(side=tk.LEFT, padx=(0, 3))
                ttk.Label(item, text=cat, font=("Segoe UI", 8)).pack(side=tk.LEFT)
        else:
            ttk.Label(
                self.legend_frame, text="Kepadatan Pengunjung:  Sepi ", font=("Segoe UI", 8, "bold")
            ).pack(side=tk.LEFT)
            grad = tk.Canvas(self.legend_frame, width=140, height=14, highlightthickness=1)
            grad.pack(side=tk.LEFT, padx=4)
            steps = 20
            step_w = 140 / steps
            for i in range(steps):
                col = get_heatmap_color(i, 0, steps - 1)
                grad.create_rectangle(i * step_w, 0, (i + 1) * step_w, 14, fill=col, outline="")
            ttk.Label(
                self.legend_frame, text=" Padat (Relatif Min-Max)", font=("Segoe UI", 8, "bold")
            ).pack(side=tk.LEFT)

        ttk.Label(
            self.legend_frame,
            text="  |  ⚡ Stop Kontak   🚪 Pintu Masuk   🚫 Terlarang",
            font=("Segoe UI", 8, "bold"),
            foreground="#495057",
        ).pack(side=tk.LEFT, padx=(6, 0))

    # --- POPUP KELOLA / INPUT BOOTH MANUAL (DENGAN CEK LIMIT REAL-TIME) ---
    def open_booth_manager(self):
        win = tk.Toplevel(self.root)
        win.title("Kelola & Input Data Booth")
        win.geometry("680x490")
        win.transient(self.root)
        win.grab_set()

        max_capacity = len(self.grid_model.get_available_positions())

        # Indikator Kapasitas di bagian atas
        cap_lbl = ttk.Label(win, text="", font=("Segoe UI", 9, "bold"))
        cap_lbl.pack(anchor=tk.W, padx=12, pady=(10, 0))

        form = ttk.LabelFrame(win, text="Tambah Booth Baru", padding=10)
        form.pack(fill=tk.X, padx=10, pady=8)

        name_var = tk.StringVar()
        cat_var = tk.StringVar(value="Makanan")
        elec_var = tk.BooleanVar(value=False)
        vis_var = tk.IntVar(value=50)

        row1 = ttk.Frame(form)
        row1.pack(fill=tk.X, pady=2)
        ttk.Label(row1, text="Nama Booth:", width=12).pack(side=tk.LEFT)
        ttk.Entry(row1, textvariable=name_var, width=24).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Label(row1, text="Kategori:").pack(side=tk.LEFT)
        ttk.Combobox(
            row1,
            textvariable=cat_var,
            values=list(self.CATEGORY_COLORS.keys()),
            width=15,
        ).pack(side=tk.LEFT, padx=(4, 0))

        row2 = ttk.Frame(form)
        row2.pack(fill=tk.X, pady=(6, 2))
        ttk.Label(row2, text="Est. Pengunjung:", width=14).pack(side=tk.LEFT)
        ttk.Spinbox(row2, from_=1, to=100000, textvariable=vis_var, width=10).pack(
            side=tk.LEFT, padx=(0, 14)
        )
        ttk.Checkbutton(row2, text="Butuh Listrik (⚡)", variable=elec_var).pack(side=tk.LEFT)

        add_btn = ttk.Button(row2, text="+ Tambah Booth")
        add_btn.pack(side=tk.RIGHT)

        # Tabel daftar booth
        tree_frame = ttk.Frame(win)
        tree_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        cols = ("id", "name", "category", "elec", "visitors")
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=10)
        tree.heading("id", text="ID")
        tree.heading("name", text="Nama Booth")
        tree.heading("category", text="Kategori")
        tree.heading("elec", text="Listrik")
        tree.heading("visitors", text="Est. Pengunjung")

        tree.column("id", width=55, anchor=tk.CENTER)
        tree.column("name", width=210)
        tree.column("category", width=110, anchor=tk.CENTER)
        tree.column("elec", width=70, anchor=tk.CENTER)
        tree.column("visitors", width=110, anchor=tk.CENTER)

        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        def refresh_tree():
            for item in tree.get_children():
                tree.delete(item)
            for b in self.booths:
                tree.insert(
                    "",
                    tk.END,
                    values=(
                        b.booth_id,
                        b.name,
                        b.category,
                        "Ya" if b.needs_electricity else "Tidak",
                        b.expected_visitors,
                    ),
                )
            self.booth_count_lbl.config(text=f"Total Booth Dimuat: {len(self.booths)} booth")

            # Update indikator kapasitas & status tombol Tambah
            if len(self.booths) >= max_capacity:
                cap_lbl.config(
                    text=f"⚠️ Kapasitas Denah Penuh: {len(self.booths)} / {max_capacity} slot (Hapus booth atau perbesar area untuk menambah lagi)",
                    foreground="#C92A2A",
                )
                add_btn.config(state=tk.DISABLED)
            else:
                cap_lbl.config(
                    text=f"Kapasitas Denah Terpakai: {len(self.booths)} / {max_capacity} slot tersedia",
                    foreground="#2B8A3E",
                )
                add_btn.config(state=tk.NORMAL)

        def add_booth():
            if len(self.booths) >= max_capacity:
                messagebox.showwarning(
                    "Batas Kapasitas Tercapai",
                    f"Tidak bisa menambah booth lagi!\nKapasitas maksimal denah saat ini adalah {max_capacity} booth.",
                    parent=win,
                )
                return

            name = name_var.get().strip()
            if not name:
                messagebox.showwarning("Input Kosong", "Nama booth wajib diisi!", parent=win)
                return
            try:
                vis = int(vis_var.get())
                if vis < 0:
                    raise ValueError
            except ValueError:
                messagebox.showwarning(
                    "Input Salah", "Perkiraan pengunjung harus angka >= 0.", parent=win
                )
                return

            new_id = f"B{len(self.booths) + 1:02d}"
            self.booths.append(
                Booth(new_id, name, cat_var.get().strip() or "Lainnya", elec_var.get(), vis)
            )
            name_var.set("")
            refresh_tree()

            if len(self.booths) >= max_capacity:
                messagebox.showinfo(
                    "Kapasitas Penuh",
                    f"Booth berhasil ditambahkan. Kapasitas denah kini sudah penuh ({max_capacity}/{max_capacity} slot).",
                    parent=win,
                )

        def delete_selected():
            sel = tree.selection()
            if not sel:
                return
            idx = tree.index(sel[0])
            del self.booths[idx]
            refresh_tree()

        def delete_all():
            if not self.booths:
                return
            if messagebox.askyesno(
                "Hapus Semua Booth",
                f"Hapus semua {len(self.booths)} booth dari daftar?",
                icon="warning",
                parent=win,
            ):
                self.booths.clear()
                refresh_tree()

        def save_and_close():
            try:
                self.randomize_layout()
            except ValueError as e:
                messagebox.showwarning("Kapasitas Penuh", str(e), parent=win)
                return
            win.destroy()

        add_btn.config(command=add_booth)

        bottom_bar = ttk.Frame(win)
        bottom_bar.pack(fill=tk.X, padx=10, pady=(0, 10))
        ttk.Button(bottom_bar, text="Hapus Terpilih", command=delete_selected).pack(side=tk.LEFT)
        ttk.Button(bottom_bar, text="Hapus Semua", command=delete_all).pack(
            side=tk.LEFT, padx=(6, 0)
        )
        ttk.Button(bottom_bar, text="Simpan & Terapkan ke Denah", command=save_and_close).pack(
            side=tk.RIGHT
        )

        refresh_tree()

    def apply_dimensions(self):
        try:
            a_len = float(self.area_length_var.get())
            a_wid = float(self.area_width_var.get())
            b_len = float(self.booth_length_var.get())
            b_wid = float(self.booth_width_var.get())
            if min(a_len, a_wid, b_len, b_wid) <= 0:
                raise ValueError("Semua ukuran harus lebih besar dari 0.")
        except ValueError:
            messagebox.showerror("Input Tidak Valid", "Masukkan angka positif untuk semua ukuran.")
            return

        rows = int(a_len // b_len)
        cols = int(a_wid // b_wid)

        if rows < 2 or cols < 2:
            messagebox.showwarning(
                "Ukuran Terlalu Kecil",
                f"Hasil grid hanya {rows}x{cols}. Pastikan ukuran area minimal 2x ukuran booth.",
            )
            return
        if rows > 20 or cols > 20:
            messagebox.showwarning(
                "Ukuran Terlalu Besar",
                f"Hasil grid {rows}x{cols} terlalu besar (maksimal 20x20 agar tetap jelas).",
            )
            return

        new_grid = Grid(rows, cols)
        new_grid.set_default_facilities()
        if len(self.booths) > len(new_grid.get_available_positions()):
            messagebox.showwarning(
                "Kapasitas Tidak Cukup",
                f"Grid {rows}x{cols} hanya punya {len(new_grid.get_available_positions())} sel valid, "
                f"sedangkan jumlah booth ada {len(self.booths)}.",
            )
            return

        self.grid_model = new_grid
        unit = self.unit_var.get()
        self.grid_info_lbl.config(
            text=f"Grid Aktif: {rows} x {cols} ({rows*cols} sel) | Booth {b_len:g}x{b_wid:g} {unit}"
        )
        self.randomize_layout()

    def randomize_outlets(self):
        n = self.outlet_count_var.get()
        all_cells = list(self.grid_model.cells.keys())
        n = max(0, min(n, len(all_cells)))
        self.grid_model.power_outlets = set(random.sample(all_cells, n))
        self.recalculate_and_draw()

    def load_sample_data(self):
        self.booths = [
            Booth("B01", "Kopi Kenangan", "Minuman", True, 180),
            Booth("B02", "Es Teh Nusantara", "Minuman", False, 140),
            Booth("B03", "Matcha Bar", "Minuman", True, 110),
            Booth("B04", "Jus Segar UI", "Minuman", True, 85),
            Booth("B05", "Sate Padang", "Makanan", True, 200),
            Booth("B06", "Dimsum Mentai", "Makanan", True, 190),
            Booth("B07", "Takoyaki Express", "Makanan", True, 130),
            Booth("B08", "Roti Bakar 88", "Makanan", False, 95),
            Booth("B09", "Thrift Studio", "Fashion", False, 105),
            Booth("B10", "Batik Modern", "Fashion", False, 65),
            Booth("B11", "Totebag Lukis", "Fashion", False, 55),
            Booth("B12", "Gelang Rajut", "Kerajinan", False, 45),
            Booth("B13", "Keramik Mini", "Kerajinan", False, 35),
            Booth("B14", "Photo Booth 360", "Teknologi", True, 175),
            Booth("B15", "Cetak Stiker", "Teknologi", True, 75),
            Booth("B16", "Jasa Karikatur", "Jasa", False, 60),
        ]
        self.booth_count_lbl.config(text=f"Total Booth Dimuat: {len(self.booths)} booth")
        self.randomize_layout()

    def clear_all_booths(self):
        if not self.booths:
            messagebox.showinfo("Info", "Tidak ada booth yang perlu dibersihkan.")
            return

        confirm = messagebox.askyesno(
            "Konfirmasi Bersihkan Booth",
            f"Anda akan menghapus semua {len(self.booths)} booth dari denah dan daftar.\n\n"
            "Pintu masuk, stop kontak, dan area terlarang tetap dipertahankan.\n"
            "Lanjutkan?",
            icon="warning",
        )
        if not confirm:
            return

        self.booths = []
        self.grid_model.clear_booths()
        self.booth_count_lbl.config(text="Total Booth Dimuat: 0 booth")
        self.cell_detail_lbl.config(
            text="Semua booth telah dibersihkan. Gunakan 'Kelola / Input Booth' atau 'Import' untuk mulai dari nol."
        )
        self.recalculate_and_draw()
    
    def randomize_layout(self):
        if not self.booths:
            self.grid_model.clear_booths()
            self.recalculate_and_draw()
            return
        try:
            self.grid_model.place_booths_randomly(self.booths)
        except ValueError as e:
            messagebox.showwarning("Kapasitas Tidak Cukup", str(e))
            return
        self.recalculate_and_draw()

    def run_optimization(self):
        if not self.booths:
            messagebox.showinfo("Info", "Muat atau tambahkan data booth terlebih dahulu.")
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

        if not self.grid_model.get_occupied_positions():
            self.breakdown_lbl.config(text="• Belum ada booth di denah.")
        else:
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
        pad = 20
        cell_w = (w - 2 * pad) / cols
        cell_h = (h - 2 * pad) / rows
        self._cell_geometry = (pad, cell_w, cell_h)

        # Hitung Min-Max pengunjung untuk Heatmap
        occupied_booths = [b for b in self.grid_model.cells.values() if b is not None]
        if occupied_booths:
            min_v = min(b.expected_visitors for b in occupied_booths)
            max_v = max(b.expected_visitors for b in occupied_booths)
        else:
            min_v, max_v = 0, 1

        is_heatmap = self.view_mode_var.get() == "heatmap"

        for r in range(rows):
            for c in range(cols):
                x1 = pad + c * cell_w
                y1 = pad + r * cell_h
                x2 = x1 + cell_w
                y2 = y1 + cell_h

                pos = (r, c)
                booth = self.grid_model.cells[pos]
                is_outlet = pos in self.grid_model.power_outlets
                is_entrance = pos in self.grid_model.entrances
                is_blocked = pos in self.grid_model.blocked_cells

                if is_blocked:
                    fill_color = "#DEE2E6"
                elif booth:
                    if is_heatmap:
                        fill_color = get_heatmap_color(booth.expected_visitors, min_v, max_v)
                    else:
                        fill_color = self.CATEGORY_COLORS.get(
                            booth.category, self.DEFAULT_COLOR
                        )
                else:
                    fill_color = "#FFFFFF"

                outline_color = "#2B8A3E" if is_entrance else ("#495057" if is_blocked else "#868E96")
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
                    x1 + 6,
                    y1 + 6,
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
                if is_blocked:
                    badges += "🚫"
                if badges:
                    self.canvas.create_text(
                        x2 - 6,
                        y1 + 6,
                        text=badges,
                        anchor=tk.NE,
                        font=("Segoe UI", 9),
                    )

                if is_blocked:
                    self.canvas.create_text(
                        (x1 + x2) / 2,
                        (y1 + y2) / 2,
                        text="Area Kosong\n(Terlarang)",
                        font=("Segoe UI", 7, "italic"),
                        fill="#495057",
                        justify=tk.CENTER,
                    )
                elif booth:
                    elec_mark = " [⚡]" if booth.needs_electricity else ""
                    self.canvas.create_text(
                        (x1 + x2) / 2,
                        (y1 + y2) / 2 - 4,
                        text=f"{booth.name}\n({booth.category}){elec_mark}",
                        font=("Segoe UI", 8, "bold"),
                        fill="#212529",
                        justify=tk.CENTER,
                        width=max(cell_w - 12, 30),
                    )
                    self.canvas.create_text(
                        (x1 + x2) / 2,
                        y2 - 10,
                        text=f"Est: {booth.expected_visitors} org",
                        font=("Segoe UI", 7, "bold" if is_heatmap else "normal"),
                        fill="#212529",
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

    def _relocate_booth_if_needed(self, pos: Tuple[int, int]):
        """Pindahkan booth jika selnya diubah menjadi pintu masuk atau area terlarang."""
        booth = self.grid_model.cells[pos]
        if booth is not None:
            empty = self.grid_model.get_empty_positions()
            if empty:
                new_pos = random.choice(empty)
                self.grid_model.cells[new_pos] = booth
                self.grid_model.cells[pos] = None
            else:
                messagebox.showwarning(
                    "Tidak Ada Slot Kosong",
                    "Tidak ada sel kosong untuk memindahkan booth dari sel ini.",
                )
                return False
        return True

    def on_canvas_click(self, event):
        if not hasattr(self, "_cell_geometry"):
            return
        pad, cell_w, cell_h = self._cell_geometry
        c = int((event.x - pad) // cell_w)
        r = int((event.y - pad) // cell_h)

        if not (0 <= r < self.grid_model.rows and 0 <= c < self.grid_model.cols):
            return

        pos = (r, c)
        mode = self.click_mode_var.get()

        if mode == "outlet":
            if pos in self.grid_model.power_outlets:
                self.grid_model.power_outlets.remove(pos)
            else:
                self.grid_model.power_outlets.add(pos)
            self.outlet_count_var.set(len(self.grid_model.power_outlets))
            self.recalculate_and_draw()
            return

        elif mode == "entrance":
            if pos in self.grid_model.entrances:
                self.grid_model.entrances.remove(pos)
            else:
                if not self._relocate_booth_if_needed(pos):
                    return
                self.grid_model.blocked_cells.discard(pos)
                self.grid_model.entrances.add(pos)
            self.recalculate_and_draw()
            return

        elif mode == "blocked":
            if pos in self.grid_model.blocked_cells:
                self.grid_model.blocked_cells.remove(pos)
            else:
                if not self._relocate_booth_if_needed(pos):
                    return
                self.grid_model.entrances.discard(pos)
                self.grid_model.blocked_cells.add(pos)
            self.recalculate_and_draw()
            return

        # Mode Inspeksi
        booth = self.grid_model.cells[pos]
        fasilitas = []
        if pos in self.grid_model.power_outlets:
            fasilitas.append("Stop Kontak (⚡)")
        if pos in self.grid_model.entrances:
            fasilitas.append("Pintu Masuk (🚪)")
        if pos in self.grid_model.blocked_cells:
            fasilitas.append("Area Terlarang (🚫)")
        fas_str = ", ".join(fasilitas) if fasilitas else "Tidak ada"

        if booth:
            if self.grid_model.power_outlets:
                dist_outlet = min(
                    LayoutScorer.manhattan_dist(pos, o) for o in self.grid_model.power_outlets
                )
                dist_str = f"{dist_outlet} sel"
            else:
                dist_str = "Tidak ada stop kontak"

            self.cell_detail_lbl.config(
                text=(
                    f"Sel ({r},{c}) | Booth: {booth.name} [{booth.booth_id}] | "
                    f"Kategori: {booth.category} | Listrik: {'Ya' if booth.needs_electricity else 'Tidak'} "
                    f"(Jarak: {dist_str}) | Est. Pengunjung: {booth.expected_visitors} org | "
                    f"Fasilitas: {fas_str}"
                )
            )
        else:
            status = "Area Terlarang" if pos in self.grid_model.blocked_cells else "Kosong"
            self.cell_detail_lbl.config(
                text=f"Sel ({r},{c}) | Status: {status} | Fasilitas: {fas_str}"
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
            self.booth_count_lbl.config(text=f"Total Booth Dimuat: {len(self.booths)} booth")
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
            initialfile="optimized_bazaar_layout_v2.json",
        )
        if not filepath:
            return

        score, breakdown = self.scorer.evaluate(self.grid_model)
        placements = [
            {"row": r, "col": c, "booth": asdict(booth)}
            for (r, c), booth in self.grid_model.cells.items()
            if booth is not None
        ]

        output_data = {
            "unit": self.unit_var.get(),
            "area_dimensions": {
                "length": self.area_length_var.get(),
                "width": self.area_width_var.get(),
            },
            "booth_dimensions": {
                "length": self.booth_length_var.get(),
                "width": self.booth_width_var.get(),
            },
            "grid_size": {"rows": self.grid_model.rows, "cols": self.grid_model.cols},
            "power_outlets": list(self.grid_model.power_outlets),
            "entrances": list(self.grid_model.entrances),
            "blocked_cells": list(self.grid_model.blocked_cells),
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