import sys
import os
import json
import heapq
from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget, QDialog, QLabel, QPushButton, QVBoxLayout
from PyQt6.QtGui import QPainter, QPixmap, QPen, QColor, QGuiApplication, QCursor
from PyQt6.QtCore import Qt, QTimer, QElapsedTimer
from PyQt6.QtGui import QImageReader
import sqlite3
import uuid
import platform
from datetime import datetime, timezone
from PyQt6.QtWidgets import QMessageBox


def resource_path(relative_path):
    if hasattr(sys, "_MEIPASS"):
        base_path = sys._MEIPASS
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))

    return os.path.join(base_path, relative_path)

# НАСТРОЙКИ
GRID_CONFIG = {"tile_size": 25, "offset_x": 28, "offset_y": 28}
PLAYER_START = (20, 3)
BOT_ROUTES = {
    "bot_1": [
        (2,24),(2,25),(2,26),(2,27),(2,28),(2,29),(2,30),(2,31),
        (2,32),(2,33),(2,34),(2,35),(2,36),(2,37),(2,38),(2,39)
    ],
    "bot_2": [(4,34),(4,35),(4,36),(4,37),(5,37),(6,37)]
}


class GameLogger:
    def __init__(self):
        app_data = os.environ.get(
            "APPDATA",
            os.path.expanduser("~")
        )
        log_folder = os.path.join(app_data, "CyberRunnerAI")
        os.makedirs(log_folder, exist_ok=True)
        self.log_path = os.path.join(log_folder, "game_log.txt")

    def write(self, message):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with open(self.log_path, "a", encoding="utf-8") as file:
            file.write(f"[{timestamp}] {message}\n")



class DatabaseManager:
    def __init__(self, db_path=None):

        if db_path is None:
            app_data = os.environ.get(
                "APPDATA",
                os.path.expanduser("~")
            )

            db_folder = os.path.join(
                app_data,
                "CyberRunnerAI"
            )

            os.makedirs(db_folder, exist_ok=True)

            db_path = os.path.join(
                db_folder,
                "cyberrunner.db"
            )

        self.db_path = db_path
        self.connection = sqlite3.connect(self.db_path)
        print('БАЗА ПОДКЛЮЧЕНА!')
        self.connection.row_factory = sqlite3.Row

        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.execute("PRAGMA busy_timeout = 5000")

        self.create_tables()
        self.player_id = self.get_or_create_player()
        self.session_id = self.start_session()

        print("ИГровой сеанс созданЖ", self.session_id)
        print("что то непонятное(айди игрока(", self.player_id)

    @staticmethod
    def get_time():
        return datetime.now(timezone.utc).isoformat()

    def create_tables(self):
        with self.connection:

            self.connection.executescript("""
                CREATE TABLE IF NOT EXISTS players (
                    player_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    os_name TEXT,
                    os_version TEXT,
                    python_version TEXT,
                    game_version TEXT
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    player_id TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    FOREIGN KEY (player_id)
                        REFERENCES players(player_id)
                );

                CREATE TABLE IF NOT EXISTS attempts (
                    attempt_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    duration_seconds REAL,
                    clicks INTEGER DEFAULT 0,
                    collisions INTEGER DEFAULT 0,
                    result TEXT,
                    FOREIGN KEY (session_id)
                        REFERENCES sessions(session_id)
                );

                CREATE TABLE IF NOT EXISTS events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    attempt_id TEXT,
                    event_type TEXT NOT NULL,
                    event_time TEXT NOT NULL,
                    details TEXT,
                    FOREIGN KEY (session_id)
                        REFERENCES sessions(session_id),
                    FOREIGN KEY (attempt_id)
                        REFERENCES attempts(attempt_id)
                );
            """)

    def get_or_create_player(self):
        row = self.connection.execute(
            "SELECT player_id FROM players LIMIT 1"
        ).fetchone()

        if row:
            return row["player_id"]

        player_id = str(uuid.uuid4())

        with self.connection:
            self.connection.execute("""
                INSERT INTO players
                (player_id, created_at, os_name, os_version,
                 python_version, game_version)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                player_id,
                self.get_time(),
                platform.system(),
                platform.release(),
                platform.python_version(),
                "1.0"
            ))

        return player_id

    def start_session(self):
        session_id = str(uuid.uuid4())

        with self.connection:
            self.connection.execute("""
                INSERT INTO sessions
                (session_id, player_id, started_at)
                VALUES (?, ?, ?)
            """, (
                session_id,
                self.player_id,
                self.get_time()
            ))

        return session_id

    def start_attempt(self):
        attempt_id = str(uuid.uuid4())

        with self.connection:
            self.connection.execute("""
                INSERT INTO attempts
                (attempt_id, session_id, started_at)
                VALUES (?, ?, ?)
            """, (
                attempt_id,
                self.session_id,
                self.get_time()
            ))

        self.log_event("attempt_started", attempt_id=attempt_id)
        return attempt_id

    def log_event(self, event_type, details=None, attempt_id=None):
        with self.connection:
            self.connection.execute("""
                INSERT INTO events
                (session_id, attempt_id, event_type, event_time, details)
                VALUES (?, ?, ?, ?, ?)
            """, (
                self.session_id,
                attempt_id,
                event_type,
                self.get_time(),
                details
            ))

    def finish_attempt(self, attempt_id, result, clicks, collisions=0):
        row = self.connection.execute("""
            SELECT started_at FROM attempts
            WHERE attempt_id = ?
        """, (attempt_id,)).fetchone()

        if not row:
            return

        start = datetime.fromisoformat(row["started_at"])
        end = datetime.now(timezone.utc)
        duration = (end - start).total_seconds()

        with self.connection:
            self.connection.execute("""
                UPDATE attempts
                SET ended_at = ?, duration_seconds = ?,
                    clicks = ?, collisions = ?, result = ?
                WHERE attempt_id = ?
            """, (
                end.isoformat(),
                duration,
                clicks,
                collisions,
                result,
                attempt_id
            ))

        self.log_event(
            "attempt_finished",
            details=result,
            attempt_id=attempt_id
        )

    def close(self):
        with self.connection:
            self.connection.execute("""
                UPDATE sessions
                SET ended_at = ?
                WHERE session_id = ?
            """, (self.get_time(), self.session_id))

        self.connection.close()



# ПОИСК ПУТИ A*
class Pathfinder:
    @staticmethod
    def get_path(matrix, start, goal):
        if start == goal:
            return []
        rows = len(matrix)
        cols = len(matrix[0]) if rows else 0
        if not (0 <= start[0] < rows and 0 <= start[1] < cols):
            return []
        if not (0 <= goal[0] < rows and 0 <= goal[1] < cols):
            return []
        if matrix[goal[0]][goal[1]] in ("#", "D"):
            return []
        open_set = []
        G = {start: 0}
        parent = {}
        start_h = abs(start[0]-goal[0]) + abs(start[1]-goal[1])
        heapq.heappush(open_set, (start_h, start))
        while open_set:
            current_f, current = heapq.heappop(open_set)
            if current == goal:
                path = []
                while current in parent:
                    path.append(current)
                    current = parent[current]
                return path[::-1]
            r, c = current
            for dr, dc in [(-1,0),(1,0),(0,-1),(0,1)]:
                neighbor = (r+dr, c+dc)
                nr, nc = neighbor
                if 0 <= nr < rows and 0 <= nc < cols:
                    if matrix[nr][nc] in ("#", "D"):
                        continue
                    new_g = G[current] + 1
                    if new_g < G.get(neighbor, float("inf")):
                        parent[neighbor] = current
                        G[neighbor] = new_g
                        h = abs(nr-goal[0]) + abs(nc-goal[1])
                        heapq.heappush(open_set, (new_g+h, neighbor))
        return []

# БАЗОВЫЙ КЛАСС ПЕРСОНАЖЕЙ
class BaseEntity:
    def __init__(self, r, c, color_hex, speed=3):
        self.row = r
        self.col = c
        self.color = QColor(color_hex)
        self.speed = speed
        self.x = GRID_CONFIG["offset_x"] + c*GRID_CONFIG["tile_size"] + GRID_CONFIG["tile_size"]//2
        self.y = GRID_CONFIG["offset_y"] + r*GRID_CONFIG["tile_size"] + GRID_CONFIG["tile_size"]//2

    def draw(self, painter):
        painter.setBrush(self.color)
        painter.setPen(QPen(Qt.GlobalColor.white, 1))
        radius = 9
        painter.drawEllipse(int(self.x-radius), int(self.y-radius), radius*2, radius*2)

# ПАТРУЛЬНЫЕ БОТЫ
class PatrolBot(BaseEntity):
    def __init__(self, route_points, color_hex="#ff2846", speed=2):
        if route_points:
            start_r, start_c = route_points[0]
        else:
            start_r, start_c = 20, 10
        super().__init__(start_r, start_c, color_hex, speed)
        self.base_route = list(route_points)
        self.path = list(self.base_route)

    def move_along_path(self):
        if not self.path:
            self.base_route = self.base_route[::-1]
            self.path = list(self.base_route)
            return
        target_row, target_col = self.path[0]
        target_x = GRID_CONFIG["offset_x"] + target_col*GRID_CONFIG["tile_size"] + GRID_CONFIG["tile_size"]//2
        target_y = GRID_CONFIG["offset_y"] + target_row*GRID_CONFIG["tile_size"] + GRID_CONFIG["tile_size"]//2
        if self.x < target_x:
            self.x = min(self.x+self.speed, target_x)
        elif self.x > target_x:
            self.x = max(self.x-self.speed, target_x)
        if self.y < target_y:
            self.y = min(self.y+self.speed, target_y)
        elif self.y > target_y:
            self.y = max(self.y-self.speed, target_y)
        if self.x == target_x and self.y == target_y:
            self.row = target_row
            self.col = target_col
            self.path.pop(0)

# РОБОТ ИГРОКА
class RobotPlayer(BaseEntity):
    def __init__(self, r, c):
        super().__init__(r, c, "#00d2ff", 3)
        self.path = []
        self.direction = "front"
        self.load_sprites()

    # def draw(self, painter):
    #     if not self.sprites or self.sprites[self.direction].isNull():
    #         super().draw(painter)
    #         return
    #
    #     sprite = self.sprites[self.direction].scaled(
    #         25, 25,
    #         Qt.AspectRatioMode.KeepAspectRatio,
    #         Qt.TransformationMode.SmoothTransformation
    #     )
    #
    #
    #     painter.drawPixmap(
    #         int(self.x - sprite.width() / 2),
    #         int(self.y - sprite.height() / 2),
    #         sprite
    #     )

    def load_sprites(self):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        sprite_path = os.path.join(base_dir, "assets", "sprites.png")
        sheet = QPixmap(sprite_path)

        if sheet.isNull():
            print("ОШИБКА: Не удалось загрузить assets/sprites.png!")
            self.sprites = {}
            self.direction = "front"
            return

        print("Спрайты успешно загружены!")

        self.sprites = {
            "front": sheet.copy(165, 332, 255, 403),
            "back": sheet.copy(519, 332, 251, 403),
            "left": sheet.copy(883, 332, 225, 403),
            "right": sheet.copy(1234, 332, 219, 403)
        }

        self.direction = "front"

        for name, sprite in self.sprites.items():
            print(name, sprite.width(), sprite.height(),
                  "Пустой:", sprite.isNull())


    def draw(self, painter):
        if not self.sprites:
            super().draw(painter)
            return
        sprite = self.sprites.get(self.direction, self.sprites["front"])
        tile_size = GRID_CONFIG["tile_size"]
        sprite = sprite.scaled(
            tile_size, tile_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        )
        draw_x = int(self.x - sprite.width()/2)
        draw_y = int(self.y - sprite.height()/2)
        painter.drawPixmap(draw_x, draw_y, sprite)

    def move_along_path(self):
        if not self.path:
            return
        target_row, target_col = self.path[0]
        target_x = GRID_CONFIG["offset_x"] + target_col*GRID_CONFIG["tile_size"] + GRID_CONFIG["tile_size"]//2
        target_y = GRID_CONFIG["offset_y"] + target_row*GRID_CONFIG["tile_size"] + GRID_CONFIG["tile_size"]//2

        if target_x > self.x:
            self.direction = "right"
        elif target_x < self.x:
            self.direction = "left"
        elif target_y < self.y:
            self.direction = "back"
        elif target_y > self.y:
            self.direction = "front"

        # Выбираем спрайт по направлению движения.
        dx = target_x - self.x
        dy = target_y - self.y
        if abs(dx) > abs(dy):
            self.direction = "right" if dx > 0 else "left"
        elif abs(dy) > 0:
            self.direction = "back" if dy < 0 else "front"

        if self.x < target_x:
            self.x = min(self.x+self.speed, target_x)
        elif self.x > target_x:
            self.x = max(self.x-self.speed, target_x)
        if self.y < target_y:
            self.y = min(self.y+self.speed, target_y)
        elif self.y > target_y:
            self.y = max(self.y-self.speed, target_y)
        if self.x == target_x and self.y == target_y:
            self.row = target_row
            self.col = target_col
            self.path.pop(0)

# ОКНО ПОБЕДЫ
class FinishDialog(QDialog):
    def __init__(self, elapsed_time, clicks, restart_callback):
        super().__init__()
        self.setWindowTitle("CyberRunner AI — Победа!")
        self.setFixedSize(380, 280)
        self.setStyleSheet("""
            QDialog {background-color: #171b29;}
            QLabel {color: white; font-size: 15px;}
            QPushButton {background-color: #087e9b; color: white; font-size: 16px; font-weight: bold; padding: 12px; border-radius: 8px;}
            QPushButton:hover {background-color: #00a9d4;}
        """)
        layout = QVBoxLayout(self)
        title = QLabel("ПОЗДРАВЛЯЕМ!")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 27px; font-weight: bold; color: #00d2ff;")
        subtitle = QLabel("Вы успешно достигли финиша!")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        time_label = QLabel(f"Время прохождения: {elapsed_time}")
        time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        clicks_label = QLabel(f"Количество кликов: {clicks}")
        clicks_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        restart_button = QPushButton("НАЧАТЬ ЗАНОВО")
        restart_button.clicked.connect(lambda: self.restart(restart_callback))
        layout.addStretch()
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(15)
        layout.addWidget(time_label)
        layout.addWidget(clicks_label)
        layout.addSpacing(15)
        layout.addWidget(restart_button)
        layout.addStretch()

    def restart(self, callback):
        self.accept()
        callback()

# ОКНО ПОРАЖЕНИЯ
class LoseDialog(QDialog):
    def __init__(self, restart_callback):
        super().__init__()
        self.setWindowTitle("CyberRunner AI — Поражение!")
        self.setFixedSize(380, 230)
        self.setStyleSheet("""
            QDialog {background-color: #171b29;}
            QLabel {color: white; font-size: 15px;}
            QPushButton {background-color: #a82038; color: white; font-size: 16px; font-weight: bold; padding: 12px; border-radius: 8px;}
            QPushButton:hover {background-color: #e02d4d;}
        """)
        layout = QVBoxLayout(self)
        title = QLabel("ТЫ ПРОИГРАЛ!")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 27px; font-weight: bold; color: #ff2846;")
        subtitle = QLabel("Тебя обнаружил вражеский робот!")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        restart_button = QPushButton("ПЕРЕЗАПУСТИТЬ УРОВЕНЬ")
        restart_button.clicked.connect(lambda: self.restart(restart_callback))
        layout.addStretch()
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(20)
        layout.addWidget(restart_button)
        layout.addStretch()

    def restart(self, callback):
        self.accept()
        callback()

# ОСНОВНАЯ КАРТА
class GameMapWidget(QWidget):
    def __init__(self, image_path, json_path):
        super().__init__()
        self.logger = GameLogger()
        self.logger.write("Игра запущена")

        self.db = DatabaseManager()
        self.logger.write("Подключение к базе данных успешно")
        self.setFixedSize(1200, 675)
        self.bg_pixmap = QPixmap(image_path) if os.path.exists(image_path) else None
        if self.bg_pixmap and self.bg_pixmap.isNull():
            self.bg_pixmap = None
        with open(json_path, "r", encoding="utf-8") as f:
            raw_data = json.load(f)
        self.matrix = [list(row) for row in raw_data["graveyard"]]
        self.rows = len(self.matrix)
        self.cols = len(self.matrix[0]) if self.rows else 0
        if not self.rows or not self.cols:
            raise ValueError("Карта не загружена или пуста!")
        if any(len(row) != self.cols for row in self.matrix):
            raise ValueError("Строки карты имеют разную длину!")
        finish_positions = []
        for r in range(self.rows):
            for c in range(self.cols):
                if self.matrix[r][c] == "F":
                    finish_positions.append((r, c))
        if not finish_positions:
            raise ValueError("На карте не найдена клетка финиша F!")
        self.finish_cells = set(finish_positions)
        print(f"Найдено клеток финиша: {len(self.finish_cells)}")
        sr, sc = PLAYER_START
        if not (0 <= sr < self.rows and 0 <= sc < self.cols):
            raise ValueError("Стартовая позиция игрока вне карты!")
        if self.matrix[sr][sc] in ("#", "D"):
            raise ValueError("Стартовая позиция игрока заблокирована!")
        self.robot = RobotPlayer(*PLAYER_START)
        self.bots = [
            PatrolBot(BOT_ROUTES["bot_1"], speed=2),
            PatrolBot(BOT_ROUTES["bot_2"], speed=1)
        ]
        self.click_count = 0
        self.game_finished = False
        self.elapsed_timer = QElapsedTimer()
        self.elapsed_timer.start()
        self.game_timer = QTimer(self)
        self.game_timer.timeout.connect(self.update_game_state)
        self.game_timer.start(16)

    def paintEvent(self, event):
        painter = QPainter(self)
        if self.bg_pixmap:
            painter.drawPixmap(0, 0, self.width(), self.height(), self.bg_pixmap)
        # print("ОТРИСОВКА РОБОТА:", self.robot.x, self.robot.y)
        self.robot.draw(painter)
        for bot in self.bots:
            bot.draw(painter)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.game_finished:
            return
        self.click_count += 1
        col = (int(event.position().x())-GRID_CONFIG["offset_x"]) // GRID_CONFIG["tile_size"]
        row = (int(event.position().y())-GRID_CONFIG["offset_y"]) // GRID_CONFIG["tile_size"]
        if 0 <= row < self.rows and 0 <= col < self.cols:
            if self.matrix[row][col] not in ("#", "D"):
                calculated_path = Pathfinder.get_path(
                    self.matrix, (self.robot.row, self.robot.col), (row, col)
                )
                self.robot.path = calculated_path
                print(f"Путь рассчитан алгоритмом A*! Длина маршрута: {len(calculated_path)} шагов.")

    # Проверка столкновений: клетка игрока или соседняя по вертикали/горизонтали
    def check_collision(self):
        player_row, player_col = self.robot.row, self.robot.col
        for bot in self.bots:
            row_distance = abs(player_row-bot.row)
            col_distance = abs(player_col-bot.col)
            if row_distance + col_distance <= 1:
                self.game_over()
                return True
        return False

    def game_over(self):
        if self.game_finished:
            return
        self.game_finished = True
        self.game_timer.stop()
        print("ИГРОК ПОЙМАН! ПОРАЖЕНИЕ!")
        LoseDialog(self.restart_game).exec()

    # Проверка любой клетки финишной зоны F
    def check_finish(self):
        if self.game_finished:
            return
        if (self.robot.row, self.robot.col) in self.finish_cells:
            self.game_finished = True
            self.game_timer.stop()
            total_seconds = self.elapsed_timer.elapsed() // 1000
            minutes, seconds = divmod(total_seconds, 60)
            elapsed_time = f"{minutes:02d}:{seconds:02d}"
            print("УРОВЕНЬ ПРОЙДЕН!")
            FinishDialog(elapsed_time, self.click_count, self.restart_game).exec()

    def restart_game(self):
        print("Перезапуск уровня...")
        self.robot = RobotPlayer(*PLAYER_START)
        self.bots = [
            PatrolBot(BOT_ROUTES["bot_1"], speed=2),
            PatrolBot(BOT_ROUTES["bot_2"], speed=1)
        ]
        self.click_count = 0
        self.game_finished = False
        self.elapsed_timer.restart()
        self.game_timer.start(16)
        self.update()
        print("Игра успешно перезапущена!")

    # ИГРОВОЙ ЦИКЛ — исходная логика движения сохранена
    def update_game_state(self):
        if self.game_finished:
            return
        self.robot.move_along_path()
        for bot in self.bots:
            bot.move_along_path()
        if self.check_collision():
            self.update()
            return
        self.check_finish()
        self.update()

# ГЛАВНОЕ ОКНО
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CyberRunner AI")

        self.game_surface = GameMapWidget(
            resource_path("assets/graveyard_1.png"),
            resource_path("maps.json")
        )
        self.setCentralWidget(self.game_surface)

        # СТРОКА СОСТОЯНИЯ
        self.statusBar().showMessage("Игра запущена")

    def closeEvent(self, event):
        reply = QMessageBox.question(
            self,
            "Выход из CyberRunner AI",
            "Ты действительно хочешь выйти из игры?",
            QMessageBox.StandardButton.Yes |
            QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes:
            event.accept()
        else:
            event.ignore()

    def showEvent(self, event):
        super().showEvent(event)
        window_geometry = self.frameGeometry()
        screen = QGuiApplication.screenAt(QCursor.pos())

        if not screen:
            screen = QGuiApplication.primaryScreen()

        window_geometry.moveCenter(screen.geometry().center())
        self.move(window_geometry.topLeft())

# ЗАПУСК ПРИЛОЖЕНИЯ
if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())

