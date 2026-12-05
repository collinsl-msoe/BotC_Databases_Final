"""
Blood on the Clocktower - Storyteller's Grimoire
A Tkinter GUI for recording games and browsing statistics.

Requirements:  pip install mysql-connector-python
Run:           python botc_gui.py
"""

import csv
import datetime
import queue
import re
import sys
import threading
import tkinter as tk
from decimal import Decimal
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

import mysql.connector

# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------

DB_CONFIG = dict(
    host="100.92.151.114",
    port=3306,
    user="partner",
    password="botc",
    database="botc",
    connection_timeout=8,
)


def connect():
    """Open a new connection using the settings above."""
    return mysql.connector.connect(**DB_CONFIG)


def fetch(sql, params=None):
    """Run a SELECT and return (column_names, rows)."""
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        cols = [d[0] for d in cur.description]
        return cols, cur.fetchall()
    finally:
        conn.close()


def save_game_to_db(game):
    """
    Save one complete game in a single transaction and return its game_id.
    Raises on any database error (after rolling back).

    game = {
        "date": "YYYY-MM-DD", "script": str, "storyteller": str, "winning_team": "good"/"evil", "notes": str,
        "players": [{"name", "role", "team", "ability", "seat", "alignment", "ended"}, ...],
        "rounds":  [{"actions": [{"actor", "target", "target2", "result", "notes"}, ...],
                     "deaths": [(player, cause, note), ...]}, ...],
        "role_info": {lower-case role name: (team, ability)},
    }
    """
    conn = connect()
    cur = conn.cursor()
    role_cache = {}

    def role_id_for(name):
        """Reuse an existing role row (roles.name is UNIQUE) or create it."""
        key = name.lower()
        if key in role_cache:
            return role_cache[key]
        cur.execute("SELECT role_id FROM roles WHERE name = %s", (name,))
        row = cur.fetchone()
        if row:
            rid = row[0]
        else:
            team, ability = game["role_info"][key]
            cur.execute("INSERT INTO roles (name, team, ability_text) VALUES (%s, %s, %s)",
                        (name, team, ability))
            rid = cur.lastrowid
        role_cache[key] = rid
        return rid

    def player_id_for(name):
        """Reuse an existing player row or create it."""
        cur.execute("SELECT player_id FROM players WHERE display_name = %s", (name,))
        row = cur.fetchone()
        if row:
            return row[0]
        cur.execute("INSERT INTO players (display_name) VALUES (%s)", (name,))
        return cur.lastrowid

    try:
        # games.storyteller_id references players.player_id, so the storyteller is a player row too.
        cur.execute(
            """INSERT INTO games (script_name, storyteller_id, played_at, winning_team, notes)
               VALUES (%s, %s, %s, %s, %s)""",
            (game["script"], player_id_for(game["storyteller"]), f'{game["date"]} 00:00:00',
             game["winning_team"], game["notes"]),
        )
        game_id = cur.lastrowid
        game_player_ids, role_ids = {}, {}

        for p in game["players"]:
            player_id = player_id_for(p["name"])
            role_id = role_id_for(p["role"])
            ending_id = role_id_for(p["ended"]) if p["ended"] else None
            cur.execute(
                """INSERT INTO game_players
                       (game_id, player_id, seat_position, starting_role_id, ending_role_id, alignment)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (game_id, player_id, p["seat"], role_id, ending_id, p["alignment"]),
            )
            game_player_ids[p["name"]] = cur.lastrowid
            role_ids[p["name"]] = role_id

        for number, rnd in enumerate(game["rounds"], start=1):
            cur.execute(
                "INSERT INTO rounds (game_id, round_number, phase) VALUES (%s, %s, %s)",
                (game_id, number, "night"),
            )
            round_id = cur.lastrowid
            for a in rnd["actions"]:
                cur.execute(
                    """INSERT INTO round_actions
                           (round_id, actor_id, role_id, target_id, target2_id, result_text, notes)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (round_id, game_player_ids[a["actor"]], role_ids[a["actor"]],
                     game_player_ids[a["target"]] if a["target"] else None,
                     game_player_ids[a["target2"]] if a["target2"] else None,
                     a["result"], a["notes"] or None),
                )
            for dead, cause, note in rnd["deaths"]:
                cur.execute(
                    "INSERT INTO deaths (game_player_id, round_id, cause, notes) VALUES (%s, %s, %s, %s)",
                    (game_player_ids[dead], round_id, cause, note or None),
                )

        conn.commit()
        return game_id
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


# --------------------------------------------------------------------------
# Example queries (from ExampleQueries.sql)
#   chart = (label column, value column, suffix) draws a bar chart under the table
#   needs_game = True shows a game picker and passes the chosen game_id as %s
# --------------------------------------------------------------------------

QUERIES = [
    dict(
        title="Most player wins",
        blurb="Every player ranked by win percentage across all games they've played.",
        chart=("display_name", "win_percentage", "%"),
        sql="""
SELECT
    p.display_name,
    COUNT(*) AS games_played,
    SUM(gp.alignment = g.winning_team) AS wins,
    SUM(gp.alignment <> g.winning_team) AS losses,
    ROUND(100.0 * SUM(gp.alignment = g.winning_team) / COUNT(*), 1) AS win_percentage
FROM game_players gp
JOIN players p ON p.player_id = gp.player_id
JOIN games g ON g.game_id = gp.game_id
GROUP BY p.player_id, p.display_name
ORDER BY win_percentage DESC, games_played DESC""",
    ),
    dict(
        title="Longest survival",
        blurb="Which players are hardest to kill? Share of games each player was still alive at the end.",
        chart=("display_name", "survival_percentage", "%"),
        sql="""
SELECT
    p.display_name,
    COUNT(*) AS games_played,
    SUM(d.death_id IS NULL) AS games_survived,
    SUM(d.death_id IS NOT NULL) AS deaths,
    ROUND(100.0 * SUM(d.death_id IS NULL) / COUNT(*), 1) AS survival_percentage
FROM game_players gp
JOIN players p ON p.player_id = gp.player_id
LEFT JOIN deaths d ON d.game_player_id = gp.game_player_id
GROUP BY p.player_id, p.display_name
ORDER BY survival_percentage DESC, games_played DESC""",
    ),
    dict(
        title="Highest role win rate",
        blurb="Which roles win most often for their side?",
        chart=("role", "win_percentage", "%"),
        sql="""
SELECT
    r.name AS role,
    r.team,
    COUNT(*) AS times_played,
    SUM(gp.alignment = g.winning_team) AS wins,
    ROUND(100.0 * SUM(gp.alignment = g.winning_team) / COUNT(*), 1) AS win_percentage
FROM game_players gp
JOIN roles r ON r.role_id = gp.starting_role_id
JOIN games g ON g.game_id = gp.game_id
GROUP BY r.role_id, r.name, r.team
ORDER BY win_percentage DESC, times_played DESC""",
    ),
    dict(
        title="Highest role death rate",
        blurb="Which starting roles tend to end up dead?",
        chart=("starting_role", "death_percentage", "%"),
        sql="""
SELECT
    r.name AS starting_role,
    COUNT(*) AS times_played,
    COUNT(d.death_id) AS deaths,
    ROUND(100.0 * COUNT(d.death_id) / COUNT(*), 1) AS death_percentage
FROM game_players gp
JOIN roles r ON r.role_id = gp.starting_role_id
LEFT JOIN deaths d ON d.game_player_id = gp.game_player_id
GROUP BY r.role_id, r.name
ORDER BY death_percentage DESC, times_played DESC""",
    ),
    dict(
        title="Most targeted player",
        blurb="Who do night abilities pick on the most?",
        chart=("targeted_player", "times_targeted", ""),
        sql="""
SELECT
    p.display_name AS targeted_player,
    COUNT(*) AS times_targeted
FROM round_actions ra
JOIN game_players target ON target.game_player_id = ra.target_id
JOIN players p ON p.player_id = target.player_id
GROUP BY p.player_id, p.display_name
ORDER BY times_targeted DESC""",
    ),
    dict(
        title="Most ability uses",
        blurb="Who has recorded the most night actions, and with how many different roles?",
        chart=("display_name", "recorded_actions", ""),
        sql="""
SELECT
    p.display_name,
    COUNT(*) AS recorded_actions,
    COUNT(DISTINCT ra.role_id) AS different_roles_used
FROM round_actions ra
JOIN game_players gp ON gp.game_player_id = ra.actor_id
JOIN players p ON p.player_id = gp.player_id
GROUP BY p.player_id, p.display_name
ORDER BY recorded_actions DESC""",
    ),
    dict(
        title="Ability log (one game)",
        blurb="Every recorded night action in a single game, round by round. Pick a game below.",
        chart=None,
        needs_game=True,
        sql="""
SELECT
    rd.round_number,
    rd.phase,
    actor_p.display_name AS actor,
    r.name AS ability,
    target_p.display_name AS target,
    target2_p.display_name AS second_target,
    ra.result_text,
    ra.notes
FROM round_actions ra
JOIN rounds rd ON rd.round_id = ra.round_id
JOIN roles r ON r.role_id = ra.role_id
JOIN game_players actor ON actor.game_player_id = ra.actor_id
JOIN players actor_p ON actor_p.player_id = actor.player_id
LEFT JOIN game_players target ON target.game_player_id = ra.target_id
LEFT JOIN players target_p ON target_p.player_id = target.player_id
LEFT JOIN game_players target2 ON target2.game_player_id = ra.target2_id
LEFT JOIN players target2_p ON target2_p.player_id = target2.player_id
WHERE rd.game_id = %s
ORDER BY rd.round_number, rd.phase""",
    ),
    dict(
        title="Game length",
        blurb="Every game with its script, winner, player count and number of rounds, shortest first.",
        chart=None,
        sql="""
SELECT
    g.game_id,
    g.script_name,
    g.winning_team,
    COUNT(DISTINCT gp.game_player_id) AS player_count,
    MAX(rd.round_number) AS rounds_played
FROM games g
JOIN game_players gp ON gp.game_id = g.game_id
LEFT JOIN rounds rd ON rd.game_id = g.game_id
GROUP BY g.game_id, g.script_name, g.winning_team
ORDER BY rounds_played ASC""",
    ),
    dict(
        title="What causes the most deaths",
        blurb="Executions, demon kills, abilities and everything else, ranked.",
        chart=("cause", "total_deaths", ""),
        sql="""
SELECT
    d.cause,
    COUNT(*) AS total_deaths,
    COUNT(DISTINCT d.game_player_id) AS different_players_killed
FROM deaths d
GROUP BY d.cause
ORDER BY total_deaths DESC""",
    ),
    dict(
        title="Storyteller record",
        blurb="Who has run the most games, and how often did evil win under each storyteller?",
        chart=("storyteller", "games_run", ""),
        sql="""
SELECT
    p.display_name AS storyteller,
    COUNT(*) AS games_run,
    SUM(g.winning_team = 'good') AS good_wins,
    SUM(g.winning_team = 'evil') AS evil_wins,
    ROUND(100.0 * SUM(g.winning_team = 'evil') / COUNT(*), 1) AS evil_win_percentage
FROM games g
JOIN players p ON p.player_id = g.storyteller_id
GROUP BY p.player_id, p.display_name
ORDER BY games_run DESC, evil_win_percentage DESC""",
    ),
    dict(
        title="Role changes",
        blurb="Players who ended a game as a different role than they started with.",
        chart=None,
        sql="""
SELECT
    p.display_name,
    r1.name AS starting_role,
    r2.name AS ending_role,
    COUNT(*) AS times_this_change_occurred
FROM game_players gp
JOIN players p ON p.player_id = gp.player_id
JOIN roles r1 ON r1.role_id = gp.starting_role_id
JOIN roles r2 ON r2.role_id = gp.ending_role_id
WHERE gp.ending_role_id IS NOT NULL
GROUP BY p.player_id, p.display_name, r1.role_id, r1.name, r2.role_id, r2.name
ORDER BY times_this_change_occurred DESC""",
    ),
]

# --------------------------------------------------------------------------
# Look and feel
# --------------------------------------------------------------------------

NIGHT = "#0f0c16"      # header / deepest background
BG = "#17131f"         # window background
PANEL = "#241d31"      # cards
ENTRY = "#30284a"      # an ability use / death inside a round card
PARCH = "#eadfc2"      # parchment: text on dark, fields
PARCH_DK = "#d8cba6"   # alternate table rows
INK = "#2b2118"        # text on parchment
BLOOD = "#8c1c1c"      # primary accent
BLOOD_HI = "#ad2626"
GOLD = "#c9a24b"       # secondary accent
MUTED = "#a99f88"
GOOD = "#4a7fb8"
EVIL = "#b03030"

SERIF = "Georgia"
F_BODY = (SERIF, 11)
F_SMALL = (SERIF, 9, "italic")
F_HEAD = (SERIF, 15, "bold")
F_CARD = (SERIF, 12, "bold")

TEAMS = ["townsfolk", "outsider", "minion", "demon", "traveler"]
CAUSES = ["execution", "demon", "ability", "other"]


def apply_theme(root):
    root.configure(bg=BG)
    s = ttk.Style(root)
    s.theme_use("clam")

    s.configure(".", background=BG, foreground=PARCH, font=F_BODY, bordercolor=GOLD,
                lightcolor=BG, darkcolor=BG, troughcolor=NIGHT)
    s.configure("TFrame", background=BG)
    s.configure("Card.TFrame", background=PANEL, relief="solid", borderwidth=1, bordercolor="#4a3d5e")
    s.configure("Flat.TFrame", background=PANEL)
    s.configure("Entry.TFrame", background=ENTRY, relief="solid", borderwidth=1, bordercolor="#5a4b75")
    s.configure("Entry.TLabel", background=ENTRY, foreground=PARCH)
    s.configure("EntryMuted.TLabel", background=ENTRY, foreground=MUTED, font=F_SMALL)
    s.configure("ActionTag.TLabel", background=ENTRY, foreground=GOLD, font=(SERIF, 11, "bold"))
    s.configure("DeathTag.TLabel", background=ENTRY, foreground="#e07a7a", font=(SERIF, 11, "bold"))

    s.configure("TLabel", background=BG, foreground=PARCH)
    s.configure("Head.TLabel", background=BG, foreground=GOLD, font=F_HEAD)
    s.configure("Muted.TLabel", background=BG, foreground=MUTED, font=F_SMALL)
    s.configure("Card.TLabel", background=PANEL, foreground=PARCH)
    s.configure("CardHead.TLabel", background=PANEL, foreground=GOLD, font=F_CARD)
    s.configure("CardMuted.TLabel", background=PANEL, foreground=MUTED, font=F_SMALL)
    s.configure("Status.TLabel", background=NIGHT, foreground=MUTED, font=F_SMALL, padding=(10, 4))

    s.configure("TButton", background=BLOOD, foreground=PARCH, bordercolor=GOLD,
                padding=(14, 6), font=(SERIF, 11, "bold"), focuscolor=BLOOD)
    s.map("TButton", background=[("active", BLOOD_HI), ("disabled", "#4a3a3a")],
          foreground=[("disabled", "#8a7f6a")])
    s.configure("Quiet.TButton", background=PANEL, foreground=PARCH, bordercolor="#6b5d82",
                padding=(10, 4), font=F_BODY, focuscolor=PANEL)
    s.map("Quiet.TButton", background=[("active", "#33294a")])

    s.configure("TEntry", fieldbackground=PARCH, foreground=INK, insertcolor=INK,
                bordercolor="#6b5d82", padding=4)
    s.configure("TCombobox", fieldbackground=PARCH, background=PANEL, foreground=INK,
                arrowcolor=BLOOD, bordercolor="#6b5d82", padding=4)
    s.map("TCombobox", fieldbackground=[("readonly", PARCH)], foreground=[("readonly", INK)],
          selectbackground=[("readonly", PARCH)], selectforeground=[("readonly", INK)])
    root.option_add("*TCombobox*Listbox.background", PARCH)
    root.option_add("*TCombobox*Listbox.foreground", INK)
    root.option_add("*TCombobox*Listbox.selectBackground", BLOOD)
    root.option_add("*TCombobox*Listbox.selectForeground", PARCH)
    root.option_add("*TCombobox*Listbox.font", F_BODY)

    s.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 6, 0, 0))
    s.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(22, 9),
                font=(SERIF, 12, "bold"), bordercolor="#4a3d5e")
    s.map("TNotebook.Tab", background=[("selected", BLOOD)], foreground=[("selected", PARCH)])
    s.configure("Sub.TNotebook", background=BG, borderwidth=0, tabmargins=(0, 4, 0, 0))
    s.configure("Sub.TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(16, 6),
                font=(SERIF, 11, "bold"), bordercolor="#4a3d5e")
    s.map("Sub.TNotebook.Tab", background=[("selected", "#4a3d5e")], foreground=[("selected", GOLD)])

    line = tkfont.Font(root=root, font=F_BODY).metrics("linespace")
    s.configure("Treeview", background=PARCH, fieldbackground=PARCH, foreground=INK,
                rowheight=line + 14, font=F_BODY, bordercolor=GOLD)
    s.map("Treeview", background=[("selected", BLOOD)], foreground=[("selected", PARCH)])
    s.configure("Treeview.Heading", background=PANEL, foreground=GOLD, font=(SERIF, 11, "bold"),
                padding=(8, 6), relief="flat")
    s.map("Treeview.Heading", background=[("active", "#33294a")])
    s.configure("Vertical.TScrollbar", background=PANEL, arrowcolor=GOLD, bordercolor=PANEL)
    s.configure("Horizontal.TScrollbar", background=PANEL, arrowcolor=GOLD, bordercolor=PANEL)


def fmt(v):
    """Friendly display of a database value."""
    if v is None:
        return "-"
    if isinstance(v, Decimal):
        v = float(v)
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


# --------------------------------------------------------------------------
# Small reusable widgets
# --------------------------------------------------------------------------

class Worker:
    """Runs database work off the UI thread and delivers results back on it."""

    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        root.after(80, self._poll)

    def run(self, fn, on_ok, on_err):
        def work():
            try:
                self.q.put((on_ok, fn()))
            except Exception as exc:  # noqa: BLE001 - shown to the user
                self.q.put((on_err, exc))
        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                cb, payload = self.q.get_nowait()
                cb(payload)
        except queue.Empty:
            pass
        self.root.after(80, self._poll)


class ScrollFrame(ttk.Frame):
    """A vertically scrolling container. Put children in `.inner`."""

    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=vsb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.inner.bind("<Configure>",
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.winfo_toplevel().bind_all(seq, self._wheel, add="+")

    def scroll_to_end(self):
        self.update_idletasks()
        self.canvas.yview_moveto(1.0)

    def _inside(self, widget):
        while widget is not None:
            if widget is self:
                return True
            widget = getattr(widget, "master", None)
        return False

    def _wheel(self, e):
        w = self.winfo_containing(e.x_root, e.y_root)
        if not self._inside(w):
            return
        if e.num == 4:
            step = -1
        elif e.num == 5:
            step = 1
        elif sys.platform == "darwin":
            step = -e.delta
        else:
            step = -1 if e.delta > 0 else 1
        self.canvas.yview_scroll(step, "units")


class BarChart(tk.Canvas):
    """Simple horizontal bar chart."""

    MAX_BARS = 8
    ROW = 26

    def __init__(self, parent):
        super().__init__(parent, bg=PANEL, highlightthickness=1, highlightbackground="#4a3d5e")
        self.data, self.suffix = [], ""
        self.bind("<Configure>", lambda e: self.redraw())

    def set_data(self, data, suffix=""):
        self.data, self.suffix = data[: self.MAX_BARS], suffix
        self.configure(height=self.ROW * max(len(self.data), 1) + 20)
        self.redraw()

    def redraw(self):
        self.delete("all")
        if not self.data:
            return
        w = self.winfo_width()
        label_w, value_w = 170, 70
        top = max(v for _, v in self.data)
        top = 100.0 if self.suffix == "%" else (top or 1)
        for i, (label, value) in enumerate(self.data):
            y = 12 + i * self.ROW
            self.create_text(12, y + 9, text=label, anchor="w", fill=PARCH, font=F_BODY)
            span = max(w - label_w - value_w, 20)
            bar = span * (value / top)
            self.create_rectangle(label_w, y, label_w + span, y + 18, fill=NIGHT, outline="")
            self.create_rectangle(label_w, y, label_w + max(bar, 2), y + 18, fill=BLOOD, outline=GOLD)
            self.create_text(label_w + span + 10, y + 9, anchor="w", fill=GOLD, font=F_BODY,
                             text=f"{fmt(value)}{self.suffix}")


class Banner(tk.Canvas):
    """Night-sky header with a clock tower."""

    def __init__(self, parent):
        super().__init__(parent, height=96, bg=NIGHT, highlightthickness=0)
        self.bind("<Configure>", self.draw)

    def draw(self, _e=None):
        self.delete("all")
        w = self.winfo_width()
        for sx, sy in [(0.30, 14), (0.38, 60), (0.46, 24), (0.55, 70), (0.62, 18), (0.70, 52),
                       (0.78, 12), (0.84, 66), (0.93, 30), (0.52, 40), (0.66, 76)]:
            x = int(w * sx)
            self.create_oval(x, sy, x + 2, sy + 2, fill=PARCH, outline="")
        # moon (crescent)
        mx = w - 200
        self.create_oval(mx, 16, mx + 34, 50, fill=PARCH, outline="")
        self.create_oval(mx + 12, 12, mx + 44, 46, fill=NIGHT, outline="")
        # tower
        tx = w - 120
        self.create_rectangle(tx, 34, tx + 44, 96, fill="#07050b", outline="#2c2340")
        self.create_polygon(tx - 6, 34, tx + 22, 4, tx + 50, 34, fill="#07050b", outline="#2c2340")
        self.create_oval(tx + 9, 40, tx + 35, 66, fill=PARCH, outline=GOLD, width=2)
        self.create_line(tx + 22, 53, tx + 22, 44, fill=INK, width=2)
        self.create_line(tx + 22, 53, tx + 29, 56, fill=BLOOD, width=2)
        self.create_rectangle(tx + 18, 76, tx + 26, 96, fill="#1d1730", outline="")
        # title
        self.create_text(26, 38, anchor="w", text="Blood on the Clocktower", fill=PARCH,
                         font=(SERIF, 28, "bold"))
        self.create_text(28, 70, anchor="w", text="The Storyteller's Grimoire: record games, read the omens",
                         fill=GOLD, font=(SERIF, 12, "italic"))
        self.create_line(0, 94, w, 94, fill=BLOOD, width=3)


# --------------------------------------------------------------------------
# Statistics tab
# --------------------------------------------------------------------------

class StatsTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=14)
        self.app = app
        self.current = None
        self.cols, self.rows = [], []
        self.sort_col, self.sort_desc = None, False
        self.games_loaded = False

        # --- left: query list
        left = ttk.Frame(self, style="Card.TFrame", padding=12)
        left.pack(side="left", fill="y", padx=(0, 14))
        ttk.Label(left, text="Chronicles", style="CardHead.TLabel").pack(anchor="w", pady=(0, 8))
        self.listbox = tk.Listbox(
            left, width=30, height=len(QUERIES), exportselection=False, activestyle="none",
            bg=PANEL, fg=PARCH, selectbackground=BLOOD, selectforeground=PARCH,
            font=(SERIF, 12), borderwidth=0, highlightthickness=0, relief="flat")
        for q in QUERIES:
            self.listbox.insert("end", "  " + q["title"])
        self.listbox.pack(fill="y", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self.on_select)

        # --- right: results
        right = ttk.Frame(self)
        right.pack(side="left", fill="both", expand=True)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(4, weight=1)

        self.title = ttk.Label(right, text="Choose a chronicle", style="Head.TLabel")
        self.title.grid(row=0, column=0, sticky="w")
        self.blurb = ttk.Label(right, text="Pick a question on the left to see the answer from your recorded games.",
                               style="Muted.TLabel", wraplength=760, justify="left")
        self.blurb.grid(row=1, column=0, sticky="w", pady=(2, 10))

        controls = ttk.Frame(right)
        controls.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        self.game_var = tk.StringVar()
        self.game_label = ttk.Label(controls, text="Game:")
        self.game_combo = ttk.Combobox(controls, textvariable=self.game_var, width=44)
        self.run_btn = ttk.Button(controls, text="Run query", command=self.run)
        self.csv_btn = ttk.Button(controls, text="Save as CSV", style="Quiet.TButton",
                                  command=self.export_csv, state="disabled")
        self.run_btn.pack(side="left")
        self.csv_btn.pack(side="left", padx=8)
        self.controls = controls

        self.count = ttk.Label(right, text="", style="Muted.TLabel")
        self.count.grid(row=3, column=0, sticky="w", pady=(0, 4))

        table = ttk.Frame(right)
        table.grid(row=4, column=0, sticky="nsew")
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, show="headings", selectmode="browse")
        vsb = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        self.tree.tag_configure("odd", background=PARCH_DK)

        self.detail = tk.Text(right, height=5, wrap="word", bg=PANEL, fg=PARCH, relief="flat",
                              font=F_BODY, padx=12, pady=8, state="disabled", cursor="arrow",
                              highlightthickness=1, highlightbackground="#4a3d5e")
        self.detail.tag_configure("field", foreground=GOLD, font=(SERIF, 11, "bold"))
        self.detail.tag_configure("hint", foreground=MUTED, font=F_SMALL)
        self.detail.grid(row=5, column=0, sticky="ew", pady=(8, 0))
        self.tree.bind("<<TreeviewSelect>>", self.show_detail)
        self.set_detail_hint()

        self.chart = BarChart(right)
        self.chart.grid(row=6, column=0, sticky="ew", pady=(12, 0))
        self.chart.grid_remove()

    # ----- selection / running
    def on_select(self, _e=None):
        sel = self.listbox.curselection()
        if not sel:
            return
        self.current = QUERIES[sel[0]]
        self.title.configure(text=self.current["title"])
        self.blurb.configure(text=self.current["blurb"])
        self.clear_results()

        if self.current.get("needs_game"):
            self.game_label.pack(side="left", padx=(0, 6), before=self.run_btn)
            self.game_combo.pack(side="left", padx=(0, 10), before=self.run_btn)
            self.load_games()
        else:
            self.game_label.pack_forget()
            self.game_combo.pack_forget()
            self.run()

    def load_games(self):
        def done(result):
            _cols, rows = result
            values = [f"{r[0]} - {r[1]} ({str(r[2])[:10]})" for r in rows]
            self.game_combo.configure(values=values)
            if values and not self.game_var.get():
                self.game_var.set(values[-1])
            self.app.set_status("Games loaded.", ok=True)
        self.app.db.run(
            lambda: fetch("SELECT game_id, script_name, played_at FROM games ORDER BY game_id"),
            done, self.on_error)

    def run(self):
        if not self.current:
            return
        params = None
        if self.current.get("needs_game"):
            m = re.match(r"\s*(\d+)", self.game_var.get())
            if not m:
                messagebox.showinfo("Pick a game", "Choose a game from the list (or type its game ID).")
                return
            params = (int(m.group(1)),)
        sql, query = self.current["sql"], self.current
        self.run_btn.configure(state="disabled")
        self.app.set_status("Consulting the grimoire...")
        self.app.db.run(lambda: fetch(sql, params), lambda res: self.show(query, res), self.on_error)

    def on_error(self, exc):
        self.run_btn.configure(state="normal")
        self.app.set_status("Couldn't reach the database.", ok=False)
        messagebox.showerror(
            "Database error",
            f"{exc}\n\nCheck that the server is running, you're on the right network/VPN, "
            "and the DB_CONFIG settings at the top of the file are correct.")

    # ----- display
    def clear_results(self):
        self.tree.delete(*self.tree.get_children())
        self.tree["columns"] = []
        self.cols, self.rows = [], []
        self.count.configure(text="")
        self.chart.grid_remove()
        self.csv_btn.configure(state="disabled")
        self.set_detail_hint()

    def show(self, query, result):
        if query is not self.current:  # user moved on while this was loading
            return
        self.run_btn.configure(state="normal")
        self.cols, self.rows = result
        self.sort_col, self.sort_desc = None, False
        self.populate()
        n = len(self.rows)
        if n == 0:
            self.count.configure(text="Nothing recorded yet for this question. Record more games and try again.")
        else:
            self.count.configure(text=f"{n} {'row' if n == 1 else 'rows'}. Click a column heading to sort.")
        self.csv_btn.configure(state="normal" if n else "disabled")
        self.draw_chart(query)
        self.app.set_status("Done.", ok=True)

    def populate(self):
        self.tree.delete(*self.tree.get_children())
        self.tree["columns"] = self.cols
        body = tkfont.Font(font=F_BODY)
        head = tkfont.Font(font=(SERIF, 11, "bold"))
        cap = body.measure("0") * 60  # very long text is cut here; the box below the table shows all of it
        last = len(self.cols) - 1
        for i, c in enumerate(self.cols):
            title = c.replace("_", " ").title()
            arrow = ("  v" if self.sort_desc else "  ^") if c == self.sort_col else ""
            self.tree.heading(c, text=title + arrow, command=lambda col=i: self.sort_by(col))
            width = head.measure(title + "  ^") + 32
            for r in self.rows[:300]:
                width = max(width, body.measure(fmt(r[i])) + 28)
            width = min(width, cap)
            self.tree.column(c, width=width, minwidth=width, anchor="w", stretch=(i == last))
        for n, row in enumerate(self.rows):
            self.tree.insert("", "end", values=[fmt(v) for v in row], tags=("odd",) if n % 2 else ())
        self.set_detail_hint()

    def set_detail_hint(self, text="Click a row to read all of its text here."):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("end", text, "hint")
        self.detail.configure(state="disabled")

    def show_detail(self, _e=None):
        sel = self.tree.selection()
        if not sel:
            return
        row = self.rows[self.tree.index(sel[0])]
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        for col, val in zip(self.cols, row):
            self.detail.insert("end", col.replace("_", " ").title() + ": ", "field")
            self.detail.insert("end", fmt(val) + "\n")
        self.detail.configure(state="disabled")

    def sort_by(self, idx):
        name = self.cols[idx]
        self.sort_desc = (not self.sort_desc) if self.sort_col == name else False
        self.sort_col = name

        def key(r):
            v = r[idx]
            if v is None:
                return (2, 0, "")
            if isinstance(v, (int, float, Decimal)):
                return (0, float(v), "")
            return (1, 0, str(v).lower())

        self.rows.sort(key=key, reverse=self.sort_desc)
        self.populate()

    def draw_chart(self, query):
        spec = query.get("chart")
        if not spec or not self.rows:
            self.chart.grid_remove()
            return
        label_col, value_col, suffix = spec
        try:
            li, vi = self.cols.index(label_col), self.cols.index(value_col)
            data = [(str(r[li]), float(r[vi])) for r in self.rows if r[vi] is not None]
        except (ValueError, TypeError):
            self.chart.grid_remove()
            return
        self.chart.grid()
        self.chart.set_data(data, suffix)

    def export_csv(self):
        if not self.rows:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV file", "*.csv")],
            initialfile=re.sub(r"\W+", "_", self.current["title"].lower()) + ".csv")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(self.cols)
            w.writerows([[fmt(v) for v in r] for r in self.rows])
        self.app.set_status(f"Saved {path}", ok=True)


# --------------------------------------------------------------------------
# Built-in role catalog (so dropdowns are never empty, even on a fresh database)
# Ability text is condensed from the official scripts; edit freely.
# --------------------------------------------------------------------------

# Games dated before this are rejected. Public/retail history is fuzzy: the publisher was
# founded and the Kickstarter ran in 2019, with retail release in 2021-22. Change if needed.
EARLIEST_GAME_DATE = datetime.date(2019, 1, 1)


def _roles(team, pairs):
    return [(name, team, ability) for name, ability in pairs]


SCRIPT_ROLES = {
    "Trouble Brewing": (
        _roles("townsfolk", [
            ("Washerwoman", "You start knowing that 1 of 2 players is a particular Townsfolk."),
            ("Librarian", "You start knowing that 1 of 2 players is a particular Outsider. (Or that zero are in play.)"),
            ("Investigator", "You start knowing that 1 of 2 players is a particular Minion."),
            ("Chef", "You start knowing how many pairs of evil players there are."),
            ("Empath", "Each night, you learn how many of your 2 alive neighbours are evil."),
            ("Fortune Teller", "Each night, choose 2 players: you learn if either is a Demon. There is a good player that registers as a Demon to you."),
            ("Undertaker", "Each night*, you learn which character died by execution today."),
            ("Monk", "Each night*, choose a player (not yourself): they are safe from the Demon tonight."),
            ("Ravenkeeper", "If you die at night, you are woken to choose a player: you learn their character."),
            ("Virgin", "The 1st time you are nominated, if the nominator is a Townsfolk, they are executed immediately."),
            ("Slayer", "Once per game, during the day, publicly choose a player: if they are the Demon, they die."),
            ("Soldier", "You are safe from the Demon."),
            ("Mayor", "If only 3 players live & no execution occurs, your team wins. If you die at night, another player might die instead."),
        ]) + _roles("outsider", [
            ("Butler", "Each night, choose a player (not yourself): tomorrow, you may only vote if they are voting too."),
            ("Drunk", "You do not know you are the Drunk. You think you are a Townsfolk character, but you are not."),
            ("Recluse", "You might register as evil & as a Minion or Demon, even if dead."),
            ("Saint", "If you die by execution, your team loses."),
        ]) + _roles("minion", [
            ("Poisoner", "Each night, choose a player: they are poisoned tonight and tomorrow day."),
            ("Spy", "Each night, you see the Grimoire. You might register as good & as a Townsfolk or Outsider, even if dead."),
            ("Scarlet Woman", "If there are 5 or more players alive & the Demon dies, you become the Demon. (Travellers don't count)"),
            ("Baron", "There are extra Outsiders in play. [+2 Outsiders]"),
        ]) + _roles("demon", [
            ("Imp", "Each night*, choose a player: they die. If you kill yourself this way, a Minion becomes the Imp."),
        ])
    ),
    "Bad Moon Rising": (
        _roles("townsfolk", [
            ("Grandmother", "You start knowing a good player & their character. If the Demon kills them, you die too."),
            ("Sailor", "Each night, choose an alive player: either you or they are drunk until dusk. You can't die."),
            ("Chambermaid", "Each night, choose 2 alive players (not yourself): you learn how many woke tonight due to their ability."),
            ("Exorcist", "Each night*, choose a player (different to last night): the Demon, if chosen, learns who you are then doesn't wake tonight."),
            ("Innkeeper", "Each night*, choose 2 players: they can't die tonight, but 1 is drunk until dusk."),
            ("Gambler", "Each night*, choose a player & guess their character: if you guess wrong, you die."),
            ("Gossip", "Each day, you may make a public statement. Tonight, if it was true, a player dies."),
            ("Courtier", "Once per game, at night, choose a character: they are drunk for 3 nights & 3 days."),
            ("Professor", "Once per game, at night*, choose a dead player: if they are a Townsfolk, they are resurrected."),
            ("Minstrel", "When a Minion dies by execution, all other players (except Travellers) are drunk until dusk tomorrow."),
            ("Tea Lady", "If both your alive neighbours are good, they can't die."),
            ("Pacifist", "Executed good players might not die."),
            ("Fool", "The 1st time you die, you don't."),
        ]) + _roles("outsider", [
            ("Tinker", "You might die at any time."),
            ("Moonchild", "When you learn that you died, publicly choose 1 alive player. Tonight, if it was a good player, they die."),
            ("Goon", "Each night, the 1st player to choose you with their ability is drunk until dusk. You become their alignment."),
            ("Lunatic", "You think you are a Demon, but you are not. The Demon knows who you are & who you choose at night."),
        ]) + _roles("minion", [
            ("Godfather", "You start knowing which Outsiders are in play. If 1 died today, choose a player tonight: they die. [-1 or +1 Outsider]"),
            ("Devil's Advocate", "Each night, choose a living player (different to last night): if executed tomorrow, they don't die."),
            ("Assassin", "Once per game, at night*, choose a player: they die, even if for some reason they could not."),
            ("Mastermind", "If the Demon dies by execution (ending the game), play for 1 more day. If a player is then executed, their team loses."),
        ]) + _roles("demon", [
            ("Zombuul", "Each night*, if no-one died today, choose a player: they die. The 1st time you die, you live but register as dead."),
            ("Pukka", "Each night, choose a player: they are poisoned. The previously poisoned player dies then becomes healthy."),
            ("Shabaloth", "Each night*, choose 2 players: they die. A dead player you chose last night might be regurgitated."),
            ("Po", "Each night*, you may choose a player: they die. If your last choice was no-one, choose 3 players tonight."),
        ])
    ),
    "Sects & Violets": (
        _roles("townsfolk", [
            ("Clockmaker", "You start knowing how many steps from the Demon to its nearest Minion."),
            ("Dreamer", "Each night, choose a player (not yourself or Travellers): you learn 1 good & 1 evil character, 1 of which is correct."),
            ("Snake Charmer", "Each night, choose an alive player: a chosen Demon swaps characters & alignments with you & is then poisoned."),
            ("Mathematician", "Each night, you learn how many players' abilities worked abnormally (since dawn) due to another character's ability."),
            ("Flowergirl", "Each night*, you learn if a Demon voted today."),
            ("Town Crier", "Each night*, you learn if a Minion nominated today."),
            ("Oracle", "Each night*, you learn how many dead players are evil."),
            ("Savant", "Each day, you may visit the Storyteller to learn 2 things in private: 1 is true & 1 is false."),
            ("Seamstress", "Once per game, at night, choose 2 players (not yourself): you learn if they are the same alignment."),
            ("Philosopher", "Once per game, at night, choose a good character: gain that ability. If this character is in play, they are drunk."),
            ("Artist", "Once per game, during the day, privately ask the Storyteller any yes/no question."),
            ("Juggler", "On your 1st day, publicly guess up to 5 players' characters. That night, you learn how many you got correct."),
            ("Sage", "If the Demon kills you, you learn that it is 1 of 2 players."),
        ]) + _roles("outsider", [
            ("Mutant", "If you are \"mad\" about being an Outsider, you might be executed."),
            ("Sweetheart", "When you die, 1 player is drunk from now on."),
            ("Barber", "If you died today or tonight, the Demon may choose 2 players (not another Demon) to swap characters."),
            ("Klutz", "When you learn that you died, publicly choose 1 alive player: if they are evil, your team loses."),
        ]) + _roles("minion", [
            ("Evil Twin", "You & an opposing player know each other. If the good player is executed, evil wins. Good can't win if you both live."),
            ("Witch", "Each night, choose a player: if they nominate tomorrow, they die. If just 3 players live, you lose this ability."),
            ("Cerenovus", "Each night, choose a player & a good character: they are \"mad\" they are this character tomorrow, or might be executed."),
            ("Pit-Hag", "Each night*, choose a player & a character they become (if not in play). If a Demon is made, deaths tonight are arbitrary."),
        ]) + _roles("demon", [
            ("Fang Gu", "Each night*, choose a player: they die. The 1st Outsider this kills becomes an evil Fang Gu & you die instead. [+1 Outsider]"),
            ("Vigormortis", "Each night*, choose a player: they die. Minions you kill keep their ability & poison 1 Townsfolk neighbour. [-1 Outsider]"),
            ("No Dashii", "Each night*, choose a player: they die. Your 2 Townsfolk neighbours are poisoned."),
            ("Vortox", "Each night*, choose a player: they die. Townsfolk abilities yield false info. Each day, if no-one is executed, evil wins."),
        ])
    ),
}

TRAVELLER_ROLES = _roles("traveler", [
    ("Bureaucrat", "Each night, choose a player (not yourself): their vote counts as 3 votes tomorrow."),
    ("Thief", "Each night, choose a player (not yourself): their vote counts negatively tomorrow."),
    ("Gunslinger", "Each day, after the 1st vote has been tallied, you may choose a player that voted: they die."),
    ("Scapegoat", "If a player of your alignment is executed, you might be executed instead."),
    ("Beggar", "You must use a vote token to vote. If a dead player gives you theirs, you learn their alignment. You are sober & healthy."),
])

ROLE_CATALOG = {}  # lower-case name -> (name, team, ability)
for _script_roles in list(SCRIPT_ROLES.values()) + [TRAVELLER_ROLES]:
    for _r in _script_roles:
        ROLE_CATALOG[_r[0].lower()] = _r

DEFAULT_ALIGNMENT = {"townsfolk": "good", "outsider": "good", "minion": "evil", "demon": "evil"}
NONE_CHOICE = "(none)"


# --------------------------------------------------------------------------
# Record-a-game tab
# --------------------------------------------------------------------------

def label(parent, text, style="CardMuted.TLabel"):
    return ttk.Label(parent, text=text, style=style)


CSV_COLUMNS = ["record", "date", "script", "storyteller", "winning_team", "name", "role", "team", "seat", "alignment",
               "ended_as", "ability", "round", "actor", "target", "target2", "result", "notes",
               "death_player", "cause"]


def parse_game_csv(path, role_lookup):
    """
    Read a game CSV into the same shape the form uses. Raises ValueError naming the bad line.

    One row per fact, first column says what kind of row it is:
      game    -> date, script, winning_team, and storyteller (can also be typed into the form)
      player  -> name, role, seat, and optionally team, alignment, ability, ended_as
                 (team / alignment / ability are filled in automatically for known roles)
      action  -> round, actor, optionally target and target2, result, optionally notes
      death   -> round, death_player, cause (execution/demon/ability/other), optionally notes
      round   -> round (only needed for a round with no actions and no deaths)
    Lines starting with # are ignored.
    """
    game, players, rounds = {}, [], {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        headers = [h.strip().lower() for h in (reader.fieldnames or []) if h]
        if "record" not in headers:
            raise ValueError('The first row must be a header row that includes a "record" column.')
        for raw in reader:
            row = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k and isinstance(v, (str, type(None)))}
            kind = row.get("record", "").lower()
            if not kind or kind.startswith("#"):
                continue
            where = f"Line {reader.line_num}"

            def need(col):
                if not row.get(col):
                    raise ValueError(f"{where}: '{col}' is required for a {kind} row.")
                return row[col]

            if kind == "game":
                if game:
                    raise ValueError(f"{where}: only one game row is allowed.")
                game = dict(date=need("date"), script=need("script"), winning_team=need("winning_team").lower(),
                            storyteller=row.get("storyteller", ""))
            elif kind == "player":
                name, role = need("name"), need("role")
                info = role_lookup(role)
                team = (row.get("team") or (info[1] if info else "")).lower()
                if team not in TEAMS:
                    raise ValueError(f"{where}: couldn't work out the team for '{role}'. "
                                     f"Fill the team column with one of: {', '.join(TEAMS)}.")
                ability = row.get("ability") or (info[2] if info else "")
                if not ability:
                    raise ValueError(f"{where}: '{role}' isn't a known role, so the ability column is required.")
                align = (row.get("alignment") or DEFAULT_ALIGNMENT.get(team, "")).lower()
                if align not in ("good", "evil"):
                    raise ValueError(f"{where}: alignment must be good or evil.")
                seat = row.get("seat", "")
                if seat and not seat.isdigit():
                    raise ValueError(f"{where}: seat must be a whole number.")
                players.append(dict(name=name, role=role, team=team, ability=ability,
                                    seat=int(seat) if seat else None, alignment=align,
                                    ended=row.get("ended_as", "")))
            elif kind in ("round", "action", "death"):
                number = row.get("round", "")
                if not number.isdigit() or int(number) < 1:
                    raise ValueError(f"{where}: 'round' must be a whole number starting at 1.")
                rnd = rounds.setdefault(int(number), dict(actions=[], deaths=[]))
                if kind == "action":
                    rnd["actions"].append(dict(actor=need("actor"), target=row.get("target", ""),
                                               target2=row.get("target2", ""), result=need("result"),
                                               notes=row.get("notes", "")))
                elif kind == "death":
                    cause = (row.get("cause") or "other").lower()
                    if cause not in CAUSES:
                        raise ValueError(f"{where}: cause must be one of: {', '.join(CAUSES)}.")
                    rnd["deaths"].append((need("death_player"), cause, row.get("notes", "")))
            else:
                raise ValueError(f"{where}: unknown record type '{kind}'. Use game, player, round, action or death.")

    if not game:
        raise ValueError("The file has no 'game' row.")
    if not players:
        raise ValueError("The file has no 'player' rows.")
    game["players"] = players
    last = max(rounds) if rounds else 0
    game["rounds"] = [rounds.get(n, dict(actions=[], deaths=[])) for n in range(1, last + 1)]
    return game


class EntryCard(ttk.Frame):
    """
    One ability use or one death inside a round. It has a coloured edge, a numbered tag
    (gold "Ability use 2", red "Death 1") and a live one-line summary, so entries are easy to tell apart.
    """
    ACCENT, TAG_STYLE = GOLD, "ActionTag.TLabel"

    def __init__(self, parent, card):
        super().__init__(parent, style="Flat.TFrame")
        self.card, self.tab = card, card.tab
        tk.Frame(self, width=6, bg=self.ACCENT).pack(side="left", fill="y")
        body = ttk.Frame(self, style="Entry.TFrame", padding=(10, 8))
        body.pack(side="left", fill="x", expand=True)
        head = ttk.Frame(body, style="Entry.TFrame")
        head.pack(fill="x")
        self.tag = ttk.Label(head, style=self.TAG_STYLE)
        self.tag.pack(side="left")
        self.summary = ttk.Label(head, style="Entry.TLabel")
        self.summary.pack(side="left", padx=(12, 0))
        ttk.Button(head, text="Remove", style="Quiet.TButton", command=self.remove).pack(side="right")
        self.fields = ttk.Frame(body, style="Entry.TFrame")
        self.fields.pack(fill="x", pady=(6, 0))

    def set_number(self, n):
        self.tag.configure(text=f"{self.NAME} {n}")


class DeathRow(EntryCard):
    ACCENT, TAG_STYLE, NAME = "#c04040", "DeathTag.TLabel", "Death"

    def __init__(self, parent, card):
        super().__init__(parent, card)
        self.player, self.cause, self.note = tk.StringVar(), tk.StringVar(value=CAUSES[0]), tk.StringVar()
        f = self.fields
        label(f, "Who died", "EntryMuted.TLabel").grid(row=0, column=0, sticky="w", padx=4)
        label(f, "Cause", "EntryMuted.TLabel").grid(row=0, column=1, sticky="w", padx=4)
        label(f, "Notes (optional, max 255 characters)", "EntryMuted.TLabel").grid(row=0, column=2, sticky="w", padx=4)
        who = ttk.Combobox(f, textvariable=self.player, state="readonly", width=26)
        who.configure(postcommand=lambda: who.configure(values=self.tab.living_names(self)))
        who.grid(row=1, column=0, padx=4)
        ttk.Combobox(f, textvariable=self.cause, values=CAUSES, state="readonly", width=12).grid(
            row=1, column=1, padx=4)
        ttk.Entry(f, textvariable=self.note, width=34).grid(row=1, column=2, padx=4, sticky="ew")
        f.columnconfigure(2, weight=1)
        for var in (self.player, self.cause):
            var.trace_add("write", self.refresh)
        self.refresh()

    def refresh(self, *_):
        who = self.player.get().strip()
        self.summary.configure(text=f"{who} died ({self.cause.get()})" if who else "Choose who died")

    def remove(self):
        self.card.death_rows.remove(self)
        self.destroy()
        self.card.renumber_entries()


class ActionRow(EntryCard):
    """One player's night ability use. A round can have as many as needed."""
    ACCENT, TAG_STYLE, NAME = GOLD, "ActionTag.TLabel", "Ability use"

    def __init__(self, parent, card):
        super().__init__(parent, card)
        self.actor, self.target, self.target2 = tk.StringVar(), tk.StringVar(value=NONE_CHOICE), tk.StringVar(value=NONE_CHOICE)
        self.result, self.notes = tk.StringVar(), tk.StringVar()
        f = self.fields

        label(f, "Who used it", "EntryMuted.TLabel").grid(row=0, column=0, sticky="w", padx=4)
        label(f, "Chose", "EntryMuted.TLabel").grid(row=0, column=1, sticky="w", padx=4)
        label(f, "Second choice", "EntryMuted.TLabel").grid(row=0, column=2, sticky="w", padx=4)
        actor = ttk.Combobox(f, textvariable=self.actor, state="readonly", width=26)
        actor.configure(postcommand=lambda: actor.configure(values=self.tab.player_labels()))
        actor.grid(row=1, column=0, padx=4)
        for col, var in ((1, self.target), (2, self.target2)):
            cb = ttk.Combobox(f, textvariable=var, state="readonly", width=26)
            cb.configure(postcommand=lambda cb=cb: cb.configure(values=[NONE_CHOICE] + self.tab.player_labels()))
            cb.grid(row=1, column=col, padx=4)

        label(f, "What happened (max 255 characters)", "EntryMuted.TLabel").grid(
            row=2, column=0, columnspan=2, sticky="w", padx=4, pady=(6, 0))
        label(f, "Notes (optional)", "EntryMuted.TLabel").grid(row=2, column=2, sticky="w", padx=4, pady=(6, 0))
        ttk.Entry(f, textvariable=self.result).grid(row=3, column=0, columnspan=2, sticky="ew", padx=4)
        ttk.Entry(f, textvariable=self.notes).grid(row=3, column=2, sticky="ew", padx=4)
        f.columnconfigure(1, weight=1)
        f.columnconfigure(2, weight=1)
        for var in (self.actor, self.target, self.target2):
            var.trace_add("write", self.refresh)
        self.refresh()

    def refresh(self, *_):
        actor = self.actor.get().strip()
        if not actor:
            self.summary.configure(text="Choose who used their ability")
            return
        picks = [v.get().strip() for v in (self.target, self.target2) if v.get().strip() not in ("", NONE_CHOICE)]
        text = f"{actor} used their ability"
        if picks:
            text = f"{actor} chose {' and '.join(picks)}"
        self.summary.configure(text=text)

    def remove(self):
        self.card.action_rows.remove(self)
        self.destroy()
        self.card.renumber_entries()


class RoundCard(ttk.Frame):
    def __init__(self, tab):
        super().__init__(tab.rounds_box, style="Card.TFrame", padding=10)
        self.tab = tab
        self.action_rows, self.death_rows = [], []

        head = ttk.Frame(self, style="Flat.TFrame")
        head.pack(fill="x")
        self.title = ttk.Label(head, style="CardHead.TLabel")
        self.title.pack(side="left")
        ttk.Button(head, text="Remove round", style="Quiet.TButton", command=self.remove).pack(side="right")
        ttk.Button(head, text="Add death", style="Quiet.TButton", command=self.add_death).pack(side="right", padx=6)
        ttk.Button(head, text="Add ability use", style="Quiet.TButton", command=self.add_action).pack(side="right")

        self.actions_box = ttk.Frame(self, style="Flat.TFrame")
        self.actions_box.pack(fill="x", pady=(6, 0))
        self.deaths_box = ttk.Frame(self, style="Flat.TFrame")
        self.deaths_box.pack(fill="x")

    def add_action(self):
        row = ActionRow(self.actions_box, self)
        row.pack(fill="x", pady=(10, 2))
        self.action_rows.append(row)
        self.renumber_entries()

    def add_death(self):
        row = DeathRow(self.deaths_box, self)
        row.pack(fill="x", pady=(10, 2))
        self.death_rows.append(row)
        self.renumber_entries()

    def renumber_entries(self):
        for i, row in enumerate(self.action_rows, start=1):
            row.set_number(i)
        for i, row in enumerate(self.death_rows, start=1):
            row.set_number(i)

    def remove(self):
        self.tab.round_cards.remove(self)
        self.destroy()
        self.tab.renumber_rounds()


class PlayerRow(ttk.Frame):
    def __init__(self, tab, seat):
        super().__init__(tab.players_box, style="Card.TFrame", padding=10)
        self.tab = tab
        self.name, self.role, self.team = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.seat, self.align, self.ability = tk.StringVar(value=str(seat)), tk.StringVar(), tk.StringVar()
        self.ended = tk.StringVar()

        for col, text in enumerate(["Player", "Role", "Team", "Seat", "Alignment", "Ended as (if role changed)"]):
            label(self, text).grid(row=0, column=col, sticky="w", padx=4)
        self.name_cb = ttk.Combobox(self, textvariable=self.name, width=18)
        self.name_cb.configure(postcommand=lambda: self.name_cb.configure(values=self.tab.app.known_players))
        self.name_cb.grid(row=1, column=0, padx=4)

        role = ttk.Combobox(self, textvariable=self.role, width=18)
        role.configure(postcommand=lambda: role.configure(values=self.tab.role_choices()))
        role.grid(row=1, column=1, padx=4)
        role.bind("<<ComboboxSelected>>", lambda e: self.autofill(force=True))
        role.bind("<FocusOut>", lambda e: self.autofill(force=False))

        ttk.Combobox(self, textvariable=self.team, values=TEAMS, state="readonly", width=10).grid(
            row=1, column=2, padx=4)
        seat_cb = ttk.Combobox(self, textvariable=self.seat, state="readonly", width=4)
        seat_cb.configure(postcommand=lambda: seat_cb.configure(values=self.tab.free_seats(self)))
        seat_cb.grid(row=1, column=3, padx=4)
        ttk.Combobox(self, textvariable=self.align, values=["good", "evil"], state="readonly",
                     width=7).grid(row=1, column=4, padx=4)
        ended = ttk.Combobox(self, textvariable=self.ended, width=18)
        ended.configure(postcommand=lambda: ended.configure(values=[""] + self.tab.all_role_names()))
        ended.grid(row=1, column=5, padx=4)
        ttk.Button(self, text="Remove", style="Quiet.TButton", command=self.remove).grid(
            row=1, column=6, padx=(10, 0))

        label(self, "What this role does (filled in automatically for known roles)").grid(
            row=2, column=0, columnspan=6, sticky="w", padx=4, pady=(8, 0))
        ttk.Entry(self, textvariable=self.ability).grid(row=3, column=0, columnspan=7, sticky="ew",
                                                         padx=4, pady=(0, 2))
        self.columnconfigure(6, weight=1)

    def autofill(self, force):
        info = self.tab.role_info(self.role.get().strip())
        if not info:
            return
        _name, team, ability = info
        if force or not self.team.get():
            self.team.set(team)
        if force or not self.ability.get():
            self.ability.set(ability)
        if (force or not self.align.get()) and team in DEFAULT_ALIGNMENT:
            self.align.set(DEFAULT_ALIGNMENT[team])

    def remove(self):
        self.tab.player_rows.remove(self)
        self.destroy()


class RecordTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.player_rows, self.round_cards = [], []

        # Save bar is always visible at the bottom, whichever step you're on.
        bar = ttk.Frame(self)
        bar.pack(side="bottom", fill="x", padx=14, pady=(0, 12))
        ttk.Button(bar, text="Save game", command=self.save).pack(side="left")
        ttk.Button(bar, text="Clear form", style="Quiet.TButton", command=self.reset).pack(side="left", padx=10)
        ttk.Button(bar, text="Load from CSV", style="Quiet.TButton", command=self.import_csv).pack(side="left")
        ttk.Label(bar, text="Fill in the steps above (or load a CSV), then save. Nothing is written until you do.",
                  style="Muted.TLabel").pack(side="left", padx=10)

        self.steps = ttk.Notebook(self, style="Sub.TNotebook")
        self.steps.pack(fill="both", expand=True, padx=14, pady=(6, 10))

        # ---- step 1: game
        game = ttk.Frame(self.steps, padding=14)
        self.steps.add(game, text="1. Game")
        ttk.Label(game, text="The game", style="Head.TLabel").pack(anchor="w")
        d = ttk.Frame(game, style="Card.TFrame", padding=12)
        d.pack(fill="x", pady=(6, 0))
        self.date = tk.StringVar()
        self.script = tk.StringVar()
        self.storyteller = tk.StringVar()
        self.winner = tk.StringVar()
        label(d, "Date played (YYYY-MM-DD)").grid(row=0, column=0, sticky="w", padx=4)
        label(d, "Script (base script)").grid(row=0, column=1, sticky="w", padx=4)
        label(d, "Storyteller").grid(row=0, column=2, sticky="w", padx=4)
        label(d, "Winning team").grid(row=0, column=3, sticky="w", padx=4)
        ttk.Entry(d, textvariable=self.date, width=14).grid(row=1, column=0, padx=4, sticky="w")
        script_cb = ttk.Combobox(d, textvariable=self.script, width=30)
        script_cb.configure(postcommand=lambda: script_cb.configure(values=self.script_choices()))
        script_cb.grid(row=1, column=1, padx=4)
        st_cb = ttk.Combobox(d, textvariable=self.storyteller, width=22)
        st_cb.configure(postcommand=lambda: st_cb.configure(values=self.app.known_players))
        st_cb.grid(row=1, column=2, padx=4)
        ttk.Combobox(d, textvariable=self.winner, values=["good", "evil"], state="readonly",
                     width=10).grid(row=1, column=3, padx=4)
        ttk.Label(game, text="The date can't be in the future or before "
                  f"{EARLIEST_GAME_DATE.isoformat()}. Picking a script narrows the role lists on the next step.",
                  style="Muted.TLabel", wraplength=800, justify="left").pack(anchor="w", pady=(8, 0))

        # ---- step 2: players (toolbar stays put; only the rows scroll)
        players = ttk.Frame(self.steps, padding=14)
        self.steps.add(players, text="2. Players")
        tb = ttk.Frame(players)
        tb.pack(fill="x", pady=(0, 6))
        ttk.Label(tb, text="The players", style="Head.TLabel").pack(side="left")
        ttk.Button(tb, text="Add player", command=self.add_player).pack(side="right")
        self.player_sf = ScrollFrame(players)
        self.player_sf.pack(fill="both", expand=True)
        self.players_box = self.player_sf.inner
        self.players_box.columnconfigure(0, weight=1)

        # ---- step 3: nights
        nights = ttk.Frame(self.steps, padding=14)
        self.steps.add(nights, text="3. Nights")
        tb = ttk.Frame(nights)
        tb.pack(fill="x", pady=(0, 6))
        ttk.Label(tb, text="The nights", style="Head.TLabel").pack(side="left")
        ttk.Button(tb, text="Add round", command=self.add_round).pack(side="right")
        self.round_sf = ScrollFrame(nights)
        self.round_sf.pack(fill="both", expand=True)
        self.rounds_box = self.round_sf.inner
        self.rounds_box.columnconfigure(0, weight=1)

        self.reset()

    # ----- lookups for dropdowns
    def script_choices(self):
        seen, out = set(), []
        for s in list(SCRIPT_ROLES) + list(self.app.known_scripts):
            if s.lower() not in seen:
                seen.add(s.lower())
                out.append(s)
        return sorted(out, key=str.lower)

    def role_info(self, name):
        key = name.strip().lower()
        return ROLE_CATALOG.get(key) or self.app.known_roles.get(key)

    def role_choices(self):
        """Roles for the dropdown: the chosen script's roles + travellers, else everything."""
        scripts = {k.lower(): v for k, v in SCRIPT_ROLES.items()}
        chosen = scripts.get(self.script.get().strip().lower())
        pool = list(chosen) + TRAVELLER_ROLES if chosen else list(ROLE_CATALOG.values())
        names = {r[0].lower() for r in pool}
        for key, info in self.app.known_roles.items():  # custom/homebrew roles from past games
            if key not in names and key not in ROLE_CATALOG:
                pool.append(info)
        pool.sort(key=lambda r: r[0].lower())
        return [r[0] for r in pool]

    def all_role_names(self):
        names = {r[0] for r in ROLE_CATALOG.values()}
        names.update(i[0] for i in self.app.known_roles.values())
        names.update(p.role.get().strip() for p in self.player_rows if p.role.get().strip())
        return sorted(names, key=str.lower)

    def free_seats(self, current_row):
        used = {p.seat.get() for p in self.player_rows if p is not current_row}
        return [str(n) for n in range(1, len(self.player_rows) + 1) if str(n) not in used]

    def player_names(self):
        return [p.name.get().strip() for p in self.player_rows if p.name.get().strip()]

    def player_label(self, row):
        """How a player appears in ability/death dropdowns: 'Nick (Monk)'."""
        name, role = row.name.get().strip(), row.role.get().strip()
        return f"{name} ({role})" if role else name

    def player_labels(self):
        rows = [p for p in self.player_rows if p.name.get().strip()]
        return [self.player_label(p) for p in sorted(rows, key=lambda p: p.name.get().strip().lower())]

    def label_for(self, name):
        for p in self.player_rows:
            if p.name.get().strip() == name:
                return self.player_label(p)
        return name

    def resolve_player(self, text):
        """Turn a dropdown label back into a player name (even if the role was edited since)."""
        text, best = text.strip(), None
        for n in self.player_names():
            if text == n or text.startswith(n + " ("):
                if best is None or len(n) > len(best):
                    best = n
        return best

    def living_names(self, current_row):
        """Dropdown labels for players not already chosen as dead elsewhere in the form."""
        taken = {self.resolve_player(dr.player.get()) for card in self.round_cards for dr in card.death_rows
                 if dr is not current_row and dr.player.get()}
        rows = [p for p in self.player_rows if p.name.get().strip() and p.name.get().strip() not in taken]
        return [self.player_label(p) for p in sorted(rows, key=lambda p: p.name.get().strip().lower())]

    # ----- adding / removing
    def add_player(self):
        used = {p.seat.get() for p in self.player_rows}
        seat = next(n for n in range(1, len(self.player_rows) + 2) if str(n) not in used)
        row = PlayerRow(self, seat)
        row.pack(fill="x", pady=4)
        self.player_rows.append(row)
        row.name_cb.focus_set()
        self.after_idle(self.player_sf.scroll_to_end)

    def add_round(self, default_action=True):
        card = RoundCard(self)
        card.pack(fill="x", pady=4)
        if default_action:
            card.add_action()
        self.round_cards.append(card)
        self.renumber_rounds()
        self.after_idle(self.round_sf.scroll_to_end)

    def renumber_rounds(self):
        for i, c in enumerate(self.round_cards, start=1):
            c.title.configure(text=f"Round {i}")

    def clear_form(self):
        for w in self.player_rows + self.round_cards:
            w.destroy()
        self.player_rows, self.round_cards = [], []
        self.script.set("")
        self.storyteller.set("")
        self.winner.set("")
        self.date.set(datetime.date.today().isoformat())

    def reset(self):
        self.clear_form()
        self.add_player()
        self.add_round()
        self.steps.select(0)

    # ----- CSV import
    def import_csv(self):
        path = filedialog.askopenfilename(title="Load a game from CSV",
                                          filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if not path:
            return
        try:
            game = parse_game_csv(path, self.role_info)
        except ValueError as exc:
            messagebox.showerror("Couldn't read that CSV", str(exc))
            return
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            messagebox.showerror("Couldn't open that file", str(exc))
            return
        self.load_data(game)
        messagebox.showinfo(
            "CSV loaded",
            f"Loaded {len(game['players'])} players and {len(game['rounds'])} rounds into the form.\n\n"
            "Look it over, then press Save game to write it to the database.")

    def load_data(self, g):
        self.clear_form()
        self.date.set(g["date"])
        self.script.set(g["script"])
        self.storyteller.set(g.get("storyteller", ""))
        self.winner.set(g["winning_team"])
        used = {p["seat"] for p in g["players"] if p["seat"]}
        free = iter(n for n in range(1, len(g["players"]) + 1) if n not in used)
        for p in g["players"]:
            seat = p["seat"] or next(free, 0)
            row = PlayerRow(self, seat)
            row.pack(fill="x", pady=4)
            self.player_rows.append(row)
            row.name.set(p["name"])
            row.role.set(p["role"])
            row.team.set(p["team"])
            row.seat.set(str(seat))
            row.align.set(p["alignment"])
            row.ability.set(p["ability"])
            row.ended.set(p["ended"])
        for r in g["rounds"]:
            card = RoundCard(self)
            card.pack(fill="x", pady=4)
            self.round_cards.append(card)
            for a in r["actions"]:
                card.add_action()
                row = card.action_rows[-1]
                row.actor.set(self.label_for(a["actor"]))
                row.target.set(self.label_for(a["target"]) if a["target"] else NONE_CHOICE)
                row.target2.set(self.label_for(a["target2"]) if a["target2"] else NONE_CHOICE)
                row.result.set(a["result"])
                row.notes.set(a["notes"])
            for who, cause, note in r["deaths"]:
                card.add_death()
                dr = card.death_rows[-1]
                dr.player.set(self.label_for(who))
                dr.cause.set(cause)
                dr.note.set(note)
        self.renumber_rounds()
        self.steps.select(0)

    # ----- validation -> dict
    def collect(self):
        try:
            d = datetime.datetime.strptime(self.date.get().strip(), "%Y-%m-%d").date()
        except ValueError:
            raise ValueError("The date must look like 2026-03-14 (year-month-day).")
        today = datetime.date.today()
        if d > today:
            raise ValueError(f"That date is in the future. Use {today.isoformat()} or earlier.")
        if d < EARLIEST_GAME_DATE:
            raise ValueError(f"Blood on the Clocktower didn't exist before {EARLIEST_GAME_DATE.isoformat()}. "
                             "Use a later date.")
        date = d.isoformat()

        script = self.script.get().strip()
        if not script or len(script) > 100:
            raise ValueError("Enter the script name (up to 100 characters).")
        storyteller = self.storyteller.get().strip()
        if not storyteller or len(storyteller) > 100:
            raise ValueError("Enter the storyteller's name (up to 100 characters).")
        winner = self.winner.get()
        if winner not in ("good", "evil"):
            raise ValueError("Choose which team won.")

        if not self.player_rows:
            raise ValueError("Add at least one player.")
        count = len(self.player_rows)
        players, names, seats, lowered = [], set(), set(), set()
        role_info = {k: (v[1], v[2]) for k, v in ROLE_CATALOG.items()}
        role_info.update({k: (v[1], v[2]) for k, v in self.app.known_roles.items()})
        for i, p in enumerate(self.player_rows, start=1):
            name, role = p.name.get().strip(), p.role.get().strip()
            ability, team, align = p.ability.get().strip(), p.team.get(), p.align.get()
            if not name or len(name) > 100:
                raise ValueError(f"Player {i}: enter a name (up to 100 characters).")
            if name.lower() in lowered:
                raise ValueError(f'"{name}" is listed twice. Player names must be unique within a game '
                                 '(capital letters don\'t count as different).')
            lowered.add(name.lower())
            names.add(name)
            if not role or len(role) > 100:
                raise ValueError(f"{name}: enter a role (up to 100 characters).")
            if team not in TEAMS:
                raise ValueError(f"{name}: choose a team.")
            if not ability:
                raise ValueError(f"{name}: describe what the role does.")
            try:
                seat = int(p.seat.get())
            except ValueError:
                raise ValueError(f"{name}: choose a seat.")
            if not 1 <= seat <= count:
                raise ValueError(f"{name}: seat must be between 1 and {count} (the number of players).")
            if seat in seats:
                raise ValueError(f"Seat {seat} is used by more than one player.")
            seats.add(seat)
            if align not in ("good", "evil"):
                raise ValueError(f"{name}: choose good or evil alignment.")
            role_info[role.lower()] = (team, ability)
            players.append(dict(name=name, role=role, team=team, ability=ability, seat=seat,
                                alignment=align, ended=p.ended.get().strip()))
        if storyteller.lower() in lowered:
            raise ValueError(f"{storyteller} is listed as a player. The storyteller can't also play in the same game.")
        for p in players:
            if p["ended"] and p["ended"].lower() not in role_info:
                raise ValueError(f'{p["name"]}: "{p["ended"]}" isn\'t a known role. Pick one from the '
                                 '"Ended as" list or give it to a player first so its team is known.')

        if not self.round_cards:
            raise ValueError("Add at least one round.")
        rounds, dead = [], set()
        for i, c in enumerate(self.round_cards, start=1):
            actions = []
            for a in c.action_rows:
                actor = self.resolve_player(a.actor.get())
                if actor is None:
                    raise ValueError(f"Round {i}: choose who used their ability, or remove the empty ability use.")
                result = a.result.get().strip()
                if not result or len(result) > 255:
                    raise ValueError(f"Round {i}, {actor}: describe what happened (1-255 characters).")
                picks = []
                for var in (a.target, a.target2):
                    v = var.get().strip()
                    if v in (NONE_CHOICE, ""):
                        picks.append(None)
                        continue
                    chosen = self.resolve_player(v)
                    if chosen is None:
                        raise ValueError(f"Round {i}, {actor}: \"{v}\" isn't one of the players.")
                    picks.append(chosen)
                actions.append(dict(actor=actor, target=picks[0], target2=picks[1],
                                    result=result, notes=a.notes.get().strip()))
            deaths = []
            for dr in c.death_rows:
                who = self.resolve_player(dr.player.get())
                if who is None:
                    raise ValueError(f"Round {i}: choose who died, or remove the empty death.")
                if who in dead:
                    raise ValueError(f"Round {i}: {who} is already recorded as dead.")
                dead.add(who)
                death_note = dr.note.get().strip()
                if len(death_note) > 255:
                    raise ValueError(f"Round {i}: the note for {who}'s death is over 255 characters.")
                deaths.append((who, dr.cause.get(), death_note))
            rounds.append(dict(actions=actions, deaths=deaths))

        return dict(date=date, script=script, storyteller=storyteller, winning_team=winner, notes=f"{winner.upper()} team wins",
                    players=players, rounds=rounds, role_info=role_info)

    def save(self):
        try:
            game = self.collect()
        except ValueError as exc:
            messagebox.showwarning("Almost there", str(exc))
            return
        self.app.set_status("Writing to the grimoire...")

        def ok(game_id):
            self.app.set_status(f"Saved game #{game_id}.", ok=True)
            messagebox.showinfo("Game saved", f"Game #{game_id} has been recorded.")
            self.reset()
            self.app.refresh_lookups()

        def err(exc):
            self.app.set_status("Save failed. Nothing was written.", ok=False)
            messagebox.showerror("Couldn't save the game",
                                 f"{exc}\n\nNothing was written to the database. Your form is still filled in.")

        self.app.db.run(lambda: save_game_to_db(game), ok, err)


# --------------------------------------------------------------------------
# Application
# --------------------------------------------------------------------------

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Blood on the Clocktower - Grimoire")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(1320, int(sw * 0.92)), min(880, int(sh * 0.85))
        self.geometry(f"{w}x{h}+{(sw - w) // 2}+{max((sh - h) // 2 - 30, 0)}")
        self.minsize(min(980, w), min(640, h))
        apply_theme(self)

        self.db = Worker(self)
        self.known_players, self.known_scripts = [], []
        self.known_roles = {}  # lower-case name -> (name, team, ability)

        Banner(self).pack(fill="x")
        self.status = ttk.Label(self, text="", style="Status.TLabel", anchor="w")
        self.status.pack(side="bottom", fill="x")

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=12, pady=(4, 8))
        self.stats = StatsTab(nb, self)
        self.record = RecordTab(nb, self)
        nb.add(self.stats, text="Statistics")
        nb.add(self.record, text="Record a game")

        self.set_status("Connecting...")
        self.refresh_lookups()

    def set_status(self, text, ok=None):
        self.status.configure(text=text, foreground=MUTED if ok is None else (GOLD if ok else "#e06060"))

    def refresh_lookups(self):
        """Load known players, roles and scripts so the form can autocomplete."""
        def work():
            _, players = fetch("SELECT display_name FROM players ORDER BY display_name")
            _, roles = fetch("SELECT name, team, ability_text FROM roles ORDER BY name")
            _, scripts = fetch("SELECT DISTINCT script_name FROM games ORDER BY script_name")
            return players, roles, scripts

        def ok(res):
            players, roles, scripts = res
            self.known_players = sorted((r[0] for r in players), key=str.lower)
            self.known_roles = {r[0].lower(): (r[0], r[1], r[2] or "") for r in roles}
            self.known_scripts = [r[0] for r in scripts]
            self.set_status(f"Connected to {DB_CONFIG['database']} on {DB_CONFIG['host']}.", ok=True)

        def err(exc):
            self.set_status(f"Not connected: {exc}", ok=False)

        self.db.run(work, ok, err)


if __name__ == "__main__":
    App().mainloop()